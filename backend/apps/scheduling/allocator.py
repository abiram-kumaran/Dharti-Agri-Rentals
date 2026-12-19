"""Allocation engine helpers: workday, travel, free gaps, bundles, candidate slots.

Pure(ish) read-side computation over the current DB state; all writes happen in
``scheduling.services`` (``confirm_assignment`` is the single gate that locks + inserts).
Deterministic: every ordering has a total tie-break (asset_code, operator id).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from apps.accounts.selectors import get_setting
from apps.catalog.models import Machine, Operator, OperatorUnavailability, ServiceType
from apps.farmers.models import TravelTime, Village
from apps.scheduling.models import Assignment
from django.conf import settings
from django.utils import timezone
from psycopg.types.range import Range

ZONE = ZoneInfo(settings.TIME_ZONE)
ACTIVE_STATUSES = ["HELD", "CONFIRMED", "IN_PROGRESS"]
IMPLEMENT_MACHINE_TYPE = {"REAPER": "STRAW_REAPER"}


def parse_hhmm(value: str) -> time:
    hour, minute = str(value).split(":")
    return time(int(hour), int(minute))


def local_dt(day: date, at: time) -> datetime:
    return datetime.combine(day, at, tzinfo=ZONE)


@dataclass(frozen=True)
class ScheduleSettings:
    """AppSetting snapshot loaded once per allocator/availability computation.

    Reading AppSetting inside an atomic block bypasses the cache (so uncommitted edits are
    seen), which is correct but too slow when called per bundle; load once instead.
    """

    workday_start: time
    workday_end: time
    buffer_min: int
    travel_speed: float
    travel_pad: int
    hard_stop_extra: Decimal


def load_schedule_settings() -> ScheduleSettings:
    return ScheduleSettings(
        workday_start=parse_hhmm(get_setting("WORKDAY_START")),
        workday_end=parse_hhmm(get_setting("WORKDAY_END")),
        buffer_min=int(get_setting("HANDLING_BUFFER_MIN")),
        travel_speed=float(get_setting("TRAVEL_SPEED_KMPH")),
        travel_pad=int(get_setting("TRAVEL_PAD_MIN")),
        hard_stop_extra=Decimal(str(get_setting("SERVICE_HARD_STOP_EXTRA_HOURS"))),
    )


def workday_bounds(day: date) -> tuple[datetime, datetime]:
    cfg = load_schedule_settings()
    return local_dt(day, cfg.workday_start), local_dt(day, cfg.workday_end)


def buffer_minutes() -> int:
    return load_schedule_settings().buffer_min


def service_requirements(service: ServiceType) -> dict:
    """Map a ServiceType to what a bundle must contain (docs/04 §4.3)."""
    if (
        service.code == ServiceType.Code.SMALL_TOOL
        or service.pricing_unit == ServiceType.PricingUnit.DAY
        or (not service.needs_power_unit and not service.needs_operator)
    ):
        return {"schedulable": False}
    machine_type = (
        Machine.MachineType.TRACTOR if service.needs_power_unit else Machine.MachineType.COMBINE
    )
    impl_type = None
    if service.implement_type:
        impl_type = IMPLEMENT_MACHINE_TYPE.get(service.implement_type, service.implement_type)
    return {
        "schedulable": True,
        "machine_type": machine_type,
        "implement_type": impl_type,
        "needs_operator": bool(service.needs_operator),
    }


def implement_machine_type(service: ServiceType) -> str | None:
    if not service.implement_type:
        return None
    return IMPLEMENT_MACHINE_TYPE.get(service.implement_type, service.implement_type)


def machine_hard_stopped(machine: Machine, extra=None) -> bool:
    if machine.service_interval_hours is None:
        return False
    if extra is None:
        extra = Decimal(str(get_setting("SERVICE_HARD_STOP_EXTRA_HOURS")))
    return (machine.engine_hours - machine.last_service_hours) >= (
        machine.service_interval_hours + extra
    )


def haversine_km(a: tuple[float, float], b: tuple[float, float]) -> float:
    lat1, lon1 = a
    lat2, lon2 = b
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    h = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(h))


class TravelLookup:
    """Travel minutes: TravelTime table → haversine/speed + pad → conservative fallback."""

    def __init__(self, *, speed=None, pad=None, buffer_min=None) -> None:
        self._rows: dict[tuple[int, int], int] | None = None
        cfg = None
        if speed is None or pad is None or buffer_min is None:
            cfg = load_schedule_settings()
        self.speed = speed if speed is not None else cfg.travel_speed
        self.pad = pad if pad is not None else cfg.travel_pad
        self.buffer_min = buffer_min if buffer_min is not None else cfg.buffer_min

    def _load(self) -> dict[tuple[int, int], int]:
        if self._rows is None:
            self._rows = {
                (a, b): m
                for a, b, m in TravelTime.objects.values_list(
                    "from_village_id", "to_village_id", "minutes"
                )
            }
        return self._rows

    def minutes(self, from_village: Village | None, to_village: Village | None) -> int:
        if from_village is None or to_village is None:
            return 2 * self.buffer_min
        if from_village.pk == to_village.pk:
            return 0
        row = self._load().get((from_village.pk, to_village.pk))
        if row is not None:
            return row
        if None not in (from_village.lat, from_village.lng, to_village.lat, to_village.lng):
            km = haversine_km(
                (from_village.lat, from_village.lng), (to_village.lat, to_village.lng)
            )
            return max(1, round(km / self.speed * 60 + self.pad))
        return 60


@dataclass(frozen=True)
class BusyJob:
    work_start: datetime
    work_end: datetime
    village: Village | None


@dataclass
class PlanContext:
    """Snapshot of busy resources within a horizon (loaded in 3 queries)."""

    horizon_start: datetime
    horizon_end: datetime
    not_before: datetime
    travel: TravelLookup
    jobs_by_machine: dict[int, list[BusyJob]]
    jobs_by_implement: dict[int, list[BusyJob]]
    jobs_by_operator: dict[int, list[BusyJob]]
    leaves_by_operator: dict[int, list[tuple[datetime, datetime]]]
    workday_start: time
    workday_end: time
    buffer_min: int
    hard_stop_extra: Decimal

    @classmethod
    def load(
        cls, horizon_start: datetime, horizon_end: datetime, not_before: datetime | None = None
    ):
        cfg = load_schedule_settings()
        travel = TravelLookup(speed=cfg.travel_speed, pad=cfg.travel_pad, buffer_min=cfg.buffer_min)
        pad = timedelta(days=1)
        assignments = list(
            Assignment.objects.filter(
                status__in=ACTIVE_STATUSES,
                work_period__overlap=Range(horizon_start - pad, horizon_end + pad, "[)"),
            )
            .select_related("booking__field__village")
            .order_by("work_period")
        )
        jobs_m: dict[int, list[BusyJob]] = {}
        jobs_i: dict[int, list[BusyJob]] = {}
        jobs_o: dict[int, list[BusyJob]] = {}
        for a in assignments:
            job = BusyJob(
                work_start=a.work_period.lower,
                work_end=a.work_period.upper,
                village=a.booking.field.village,
            )
            if a.machine_id:
                jobs_m.setdefault(a.machine_id, []).append(job)
            if a.implement_id:
                jobs_i.setdefault(a.implement_id, []).append(job)
            if a.operator_id:
                jobs_o.setdefault(a.operator_id, []).append(job)
        leaves: dict[int, list[tuple[datetime, datetime]]] = {}
        for leave in OperatorUnavailability.objects.filter(
            period__overlap=Range(horizon_start - pad, horizon_end + pad, "[)")
        ):
            lower, upper = leave.period.lower, leave.period.upper
            if lower and upper:
                leaves.setdefault(leave.operator_id, []).append((lower, upper))
        return cls(
            horizon_start=horizon_start,
            horizon_end=horizon_end,
            not_before=not_before or horizon_start,
            travel=travel,
            jobs_by_machine=jobs_m,
            jobs_by_implement=jobs_i,
            jobs_by_operator=jobs_o,
            leaves_by_operator=leaves,
            workday_start=cfg.workday_start,
            workday_end=cfg.workday_end,
            buffer_min=cfg.buffer_min,
            hard_stop_extra=cfg.hard_stop_extra,
        )

    def machine_jobs(self, machine_id: int) -> list[BusyJob]:
        return self.jobs_by_machine.get(machine_id, [])

    def implement_jobs(self, machine_id: int) -> list[BusyJob]:
        return self.jobs_by_implement.get(machine_id, [])

    def operator_jobs(self, operator_id: int) -> list[BusyJob]:
        return self.jobs_by_operator.get(operator_id, [])

    def operator_leaves(self, operator_id: int) -> list[tuple[datetime, datetime]]:
        return self.leaves_by_operator.get(operator_id, [])


@dataclass(frozen=True)
class Slot:
    start: datetime
    end: datetime
    machine: Machine
    implement: Machine | None
    operator: Operator | None
    added_travel: int
    operator_distance: float

    def sort_key(self) -> tuple:
        return (
            self.start,
            self.added_travel,
            self.operator_distance,
            self.machine.asset_code,
            self.implement.asset_code if self.implement else "",
            self.operator.pk if self.operator else 0,
        )


def ceil_to_step(dt: datetime, minutes: int = 15) -> datetime:
    """Round up to the next step boundary (:00/:15/:30/:45 in local time)."""
    local = dt.astimezone(ZONE)
    discard = timedelta(
        minutes=local.minute % minutes, seconds=local.second, microseconds=local.microsecond
    )
    if discard == timedelta(0):
        return local
    return local + (timedelta(minutes=minutes) - discard)


def _forbidden_for_bundle(
    ctx: PlanContext,
    *,
    machine: Machine,
    implement: Machine | None,
    operator: Operator | None,
    village: Village | None,
) -> list[tuple[datetime, datetime]]:
    """Intervals in which the bundle's work may NOT overlap: buffered jobs + travel + leave.

    For a neighbour job N: our work [s, e] is allowed only if it is before N's buffered zone
    (e <= N.start - max(2*buffer, travel(ours -> N))) or after it
    (s >= N.end + max(2*buffer, travel(N -> ours))). We encode that as a forbidden open
    interval; touching its edges is legal (back-to-back outside buffers).
    """
    buf = timedelta(minutes=ctx.buffer_min)
    travel = ctx.travel
    forbidden: list[tuple[datetime, datetime]] = []

    def add_jobs(jobs: list[BusyJob], apply_travel: bool) -> None:
        for job in jobs:
            if apply_travel:
                # Before a neighbour: travel ours -> neighbour. After it: neighbour -> ours.
                before = timedelta(minutes=travel.minutes(village, job.village))
                after = timedelta(minutes=travel.minutes(job.village, village))
            else:
                before = after = timedelta(0)
            left = 2 * buf if before < 2 * buf else before
            right = 2 * buf if after < 2 * buf else after
            forbidden.append((job.work_start - left, job.work_end + right))

    add_jobs(ctx.machine_jobs(machine.pk), True)
    if implement is not None:
        add_jobs(ctx.implement_jobs(implement.pk), False)
    if operator is not None:
        add_jobs(ctx.operator_jobs(operator.pk), True)
        for leave_start, leave_end in ctx.operator_leaves(operator.pk):
            forbidden.append((leave_start, leave_end))
    return forbidden


def _free_gaps(
    forbidden: list[tuple[datetime, datetime]], lo: datetime, hi: datetime
) -> list[tuple[datetime, datetime]]:
    if hi <= lo:
        return []
    gaps: list[tuple[datetime, datetime]] = []
    cursor = lo
    for f0, f1 in sorted(forbidden):
        if f1 <= cursor:
            continue
        if f0 >= hi:
            break
        if f0 > cursor:
            gaps.append((cursor, min(f0, hi)))
        if f1 > cursor:
            cursor = f1
        if cursor >= hi:
            break
    if cursor < hi:
        gaps.append((cursor, hi))
    return [(g0, g1) for g0, g1 in gaps if g1 > g0]


def _added_travel(
    ctx: PlanContext,
    machine: Machine,
    operator: Operator | None,
    start: datetime,
    end: datetime,
    village,
) -> int:
    jobs = list(ctx.machine_jobs(machine.pk))
    if operator is not None:
        jobs += ctx.operator_jobs(operator.pk)
    total = 0
    prev = [j for j in jobs if j.work_end <= start]
    if prev:
        nearest = max(prev, key=lambda j: j.work_end)
        total += ctx.travel.minutes(nearest.village, village)
    nxt = [j for j in jobs if j.work_start >= end]
    if nxt:
        nearest = min(nxt, key=lambda j: j.work_start)
        total += ctx.travel.minutes(village, nearest.village)
    return total


def _operator_distance(operator: Operator | None, village: Village | None) -> float:
    if operator is None:
        return 0.0
    home = operator.home_village
    if home is None or village is None:
        return 999.0
    if home.pk == village.pk:
        return 0.0
    if None in (home.lat, home.lng, village.lat, village.lng):
        return 999.0
    return round(haversine_km((home.lat, home.lng), (village.lat, village.lng)), 3)


def bundle_day_gaps(
    ctx: PlanContext,
    *,
    machine: Machine,
    implement: Machine | None,
    operator: Operator | None,
    day: date,
    duration: timedelta,
    window_start: datetime,
    window_end: datetime,
    village: Village | None,
    list_all: bool = False,
) -> list[tuple[datetime, datetime]]:
    """Free work gaps on ``day`` for one bundle, clipped to the window & not-before-now.

    With ``list_all=False`` returns at most the earliest gap of length >= duration
    (aligned to a 15-minute boundary). With ``list_all=True`` returns every free gap
    (used by the availability endpoint; duration may be zero).
    """
    w0, w1 = local_dt(day, ctx.workday_start), local_dt(day, ctx.workday_end)
    lo = max(w0, window_start.astimezone(ZONE), ctx.not_before.astimezone(ZONE))
    hi = min(w1, window_end.astimezone(ZONE))
    if hi <= lo:
        return []
    forbidden = _forbidden_for_bundle(
        ctx, machine=machine, implement=implement, operator=operator, village=village
    )
    raw_gaps = _free_gaps(forbidden, lo, hi)
    out: list[tuple[datetime, datetime]] = []
    for g0, g1 in raw_gaps:
        if list_all:
            if duration <= timedelta(0) or (g1 - g0) >= duration:
                out.append((g0, g1))
            continue
        start = ceil_to_step(g0)
        if start + duration <= g1:
            out.append((start, start + duration))
            break
    return out


def day_range(start: datetime, end: datetime) -> list[date]:
    first = start.astimezone(ZONE).date()
    last = end.astimezone(ZONE).date()
    days: list[date] = []
    d = first
    while d <= last:
        days.append(d)
        d += timedelta(days=1)
    return days


def candidate_bundles(
    service: ServiceType, *, hard_stop_extra=None
) -> tuple[list[Machine], list[Machine], list[Operator | None]]:
    req = service_requirements(service)
    if not req["schedulable"]:
        return [], [], []
    if hard_stop_extra is None:
        from apps.accounts.selectors import get_setting

        hard_stop_extra = Decimal(str(get_setting("SERVICE_HARD_STOP_EXTRA_HOURS")))
    machines = [
        m
        for m in Machine.objects.filter(
            kind__in=[Machine.Kind.POWER_UNIT, Machine.Kind.SELF_PROPELLED],
            machine_type=req["machine_type"],
            status=Machine.Status.AVAILABLE,
        )
        .select_related("home_village")
        .order_by("asset_code")
        if not machine_hard_stopped(m, extra=hard_stop_extra)
    ]
    if req["implement_type"]:
        implements = list(
            Machine.objects.filter(
                kind=Machine.Kind.IMPLEMENT,
                machine_type=req["implement_type"],
                status=Machine.Status.AVAILABLE,
            )
            .select_related("home_village")
            .order_by("asset_code")
        )
    else:
        implements = [None]
    if req["needs_operator"]:
        operators: list[Operator | None] = list(
            Operator.objects.filter(is_active=True)
            .select_related("home_village")
            .order_by("name", "id")
        )
    else:
        operators = [None]
    return machines, implements, operators


def candidate_slots(
    ctx: PlanContext,
    *,
    service: ServiceType,
    village: Village | None,
    window_start: datetime,
    window_end: datetime,
    duration: timedelta,
    limit: int | None = None,
) -> list[Slot]:
    """All bundles' earliest feasible slot inside the window, sorted deterministically."""
    machines, implements, operators = candidate_bundles(
        service, hard_stop_extra=ctx.hard_stop_extra
    )
    days = day_range(window_start, window_end)
    slots: list[Slot] = []
    for machine in machines:
        for implement in implements:
            for operator in operators:
                for day in days:
                    gaps = bundle_day_gaps(
                        ctx,
                        machine=machine,
                        implement=implement,
                        operator=operator,
                        day=day,
                        duration=duration,
                        window_start=window_start,
                        window_end=window_end,
                        village=village,
                    )
                    if gaps:
                        start, end = gaps[0]
                        slots.append(
                            Slot(
                                start=start,
                                end=end,
                                machine=machine,
                                implement=implement,
                                operator=operator,
                                added_travel=_added_travel(
                                    ctx, machine, operator, start, end, village
                                ),
                                operator_distance=_operator_distance(operator, village),
                            )
                        )
                        break
    slots.sort(key=lambda s: s.sort_key())
    return slots[:limit] if limit else slots


def earliest_slot_ignoring_window_end(
    *,
    service: ServiceType,
    village: Village | None,
    after: datetime,
    duration: timedelta,
    horizon_days: int = 14,
) -> Slot | None:
    """ETA for waitlisted bookings: search day by day after ``after`` ignoring window end."""
    ctx = PlanContext.load(after, after + timedelta(days=horizon_days), not_before=after)
    day = after.astimezone(ZONE).date()
    end = local_dt(day, ctx.workday_end)
    for _ in range(horizon_days + 1):
        slots = candidate_slots(
            ctx,
            service=service,
            village=village,
            window_start=after,
            window_end=end,
            duration=duration,
            limit=1,
        )
        if slots:
            return slots[0]
        day += timedelta(days=1)
        after = local_dt(day, ctx.workday_start)
        end = local_dt(day, ctx.workday_end)
    return None


def slot_alternatives(
    *,
    service: ServiceType,
    village: Village | None,
    from_dt: datetime,
    to_dt: datetime,
    duration: timedelta,
    limit: int = 3,
) -> list[dict]:
    """Up to ``limit`` alternative slots for 409 SLOT_TAKEN responses."""
    ctx = PlanContext.load(from_dt, to_dt, not_before=timezone.now())
    slots = candidate_slots(
        ctx,
        service=service,
        village=village,
        window_start=from_dt,
        window_end=to_dt,
        duration=duration,
        limit=limit,
    )
    return [
        {
            "machine": s.machine.asset_code,
            "implement": s.implement.asset_code if s.implement else None,
            "operator": s.operator.name if s.operator else None,
            "start": s.start.isoformat(),
            "end": s.end.isoformat(),
        }
        for s in slots
    ]


def availability_bundles(
    *,
    service: ServiceType,
    from_dt: datetime,
    to_dt: datetime,
    village: Village | None = None,
    duration_hours: float | None = None,
) -> list[dict]:
    """Free gaps per feasible bundle for the schedule/availability endpoint."""
    ctx = PlanContext.load(from_dt, to_dt, not_before=timezone.now())
    duration = timedelta(hours=duration_hours) if duration_hours else timedelta(0)
    machines, implements, operators = candidate_bundles(
        service, hard_stop_extra=ctx.hard_stop_extra
    )
    days = day_range(from_dt, to_dt)
    out: list[dict] = []
    for machine in machines:
        for implement in implements:
            for operator in operators:
                gaps: list[dict] = []
                for day in days:
                    for g0, g1 in bundle_day_gaps(
                        ctx,
                        machine=machine,
                        implement=implement,
                        operator=operator,
                        day=day,
                        duration=duration,
                        window_start=from_dt,
                        window_end=to_dt,
                        village=village if village is not None else machine.home_village,
                        list_all=True,
                    ):
                        gaps.append({"start": g0.isoformat(), "end": g1.isoformat()})
                if gaps:
                    out.append(
                        {
                            "machine": {
                                "id": machine.pk,
                                "asset_code": machine.asset_code,
                                "machine_type": machine.machine_type,
                            },
                            "implement": (
                                {"id": implement.pk, "asset_code": implement.asset_code}
                                if implement
                                else None
                            ),
                            "operator": (
                                {"id": operator.pk, "name": operator.name} if operator else None
                            ),
                            "gaps": gaps,
                        }
                    )
    return out


__all__ = [
    "PlanContext",
    "Slot",
    "availability_bundles",
    "buffer_minutes",
    "bundle_day_gaps",
    "candidate_bundles",
    "candidate_slots",
    "ceil_to_step",
    "day_range",
    "earliest_slot_ignoring_window_end",
    "haversine_km",
    "implement_machine_type",
    "local_dt",
    "machine_hard_stopped",
    "parse_hhmm",
    "service_requirements",
    "slot_alternatives",
    "workday_bounds",
]
