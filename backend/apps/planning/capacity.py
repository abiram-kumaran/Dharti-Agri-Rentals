"""Read-only selectors for F3 Season Capacity Planner (never writes to existing tables)."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, time, timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.db.models import Sum

from apps.catalog.models import Machine, Operator, OperatorUnavailability
from apps.farmers.models import Field
from apps.maintenance.selectors import due_status_for_machine
from apps.planning.models import OperationWindow
from apps.scheduling.allocator import ZONE, load_schedule_settings, machine_hard_stopped
from apps.scheduling.models import Booking

WEEK_DAYS = 7
SERVICE_DOWNTIME_HOURS_PER_OVERDUE = Decimal("4.00")  # Estimated placeholder service bay time


def _week_start(d: date) -> date:
    """Return Monday of the ISO week containing ``d``."""
    return d - timedelta(days=d.weekday())


def _week_overlaps(start_week: int, end_week: int, week_num: int) -> bool:
    """Handle both normal windows (e.g. 24-28) and year-wrap windows (e.g. 46-4)."""
    if start_week <= end_week:
        return start_week <= week_num <= end_week
    return week_num >= start_week or week_num <= end_week


def _quantize(val: Decimal) -> Decimal:
    return val.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def weekly_capacity_plan(
    *,
    date_from: date,
    date_to: date,
    machine_type: str | None = None,
) -> dict:
    """Compute forward weekly machine-hour demand vs fleet capacity (read-only).

    Reuses ``load_schedule_settings``, ``machine_hard_stopped`` and ``due_status_for_machine``.
    Never executes any write query.
    """
    settings_snap = load_schedule_settings()
    ws = settings_snap.workday_start
    we = settings_snap.workday_end
    daily_hours = Decimal(
        str(
            (datetime.combine(date_from, we) - datetime.combine(date_from, ws)).total_seconds()
            / 3600.0
        )
    )
    if daily_hours <= 0:
        daily_hours = Decimal("12.00")

    windows_qs = OperationWindow.objects.all().order_by("machine_type", "start_week", "crop")
    if machine_type:
        windows_qs = windows_qs.filter(machine_type=machine_type.upper())
    windows = list(windows_qs)

    machines_qs = Machine.objects.exclude(status=Machine.Status.RETIRED).select_related(
        "home_village"
    )
    if machine_type:
        machines_qs = machines_qs.filter(machine_type=machine_type.upper())
    else:
        win_types = {w.machine_type for w in windows}
        if win_types:
            machines_qs = machines_qs.filter(machine_type__in=win_types)
    machines = list(machines_qs)

    # Active fleet availability & service downtime from existing maintenance selectors.
    active_machines = [
        m for m in machines if m.status == Machine.Status.AVAILABLE and not machine_hard_stopped(m)
    ]
    service_due_downtime_by_type: dict[str, Decimal] = defaultdict(lambda: Decimal("0.00"))
    for m in active_machines:
        due = due_status_for_machine(m)
        if due.get("status") in {"DUE_SOON", "OVERDUE"}:
            service_due_downtime_by_type[m.machine_type] += SERVICE_DOWNTIME_HOURS_PER_OVERDUE

    total_fleet_by_type: dict[str, int] = defaultdict(int)
    for m in active_machines:
        total_fleet_by_type[m.machine_type] += 1

    active_operators = Operator.objects.filter(is_active=True).count()

    # Total registered acreage (real DB data) + open booking acreage per crop/type.
    total_acres = Field.objects.aggregate(s=Sum("area_acres"))["s"] or Decimal("0.00")
    total_acres = Decimal(str(total_acres))

    # Build weeks between date_from and date_to.
    cur = _week_start(date_from)
    end_monday = _week_start(date_to)
    weeks: list[dict] = []

    unavail_qs = OperatorUnavailability.objects.filter(
        period__overlap=(
            datetime.combine(cur, time.min, tzinfo=ZONE),
            datetime.combine(end_monday + timedelta(days=WEEK_DAYS), time.min, tzinfo=ZONE),
        )
    )
    unavail_list = list(unavail_qs)

    while cur <= end_monday:
        wk_end = cur + timedelta(days=6)
        iso_year, iso_week, _ = cur.isocalendar()
        wk_start_dt = datetime.combine(cur, time.min, tzinfo=ZONE)
        wk_end_dt = datetime.combine(cur + timedelta(days=WEEK_DAYS), time.min, tzinfo=ZONE)

        # Operator leave hours in this week
        leave_hours = Decimal("0.00")
        for u in unavail_list:
            ov_start = max(u.period.lower, wk_start_dt)
            ov_end = min(u.period.upper, wk_end_dt)
            if ov_end > ov_start:
                secs = (ov_end - ov_start).total_seconds()
                leave_hours += min(
                    Decimal(str(secs / 3600.0)),
                    daily_hours * WEEK_DAYS,
                )

        # Open bookings whose window overlaps this week (real forward bookings).
        open_bookings = list(
            Booking.objects.filter(
                status__in=[
                    Booking.Status.REQUESTED,
                    Booking.Status.WAITLISTED,
                    Booking.Status.CONFIRMED,
                ],
                window_start__lt=wk_end_dt,
                window_end__gt=wk_start_dt,
            ).select_related("service_type", "field")
        )

        # Group by machine_type covered by operation windows.
        matching_windows = [
            w for w in windows if _week_overlaps(w.start_week, w.end_week, iso_week)
        ]
        mtypes = sorted({w.machine_type for w in matching_windows})
        if machine_type:
            mtypes = [machine_type.upper()]

        # Demand: registered field acres spread across active window length + booked hours.
        demand_hours = Decimal("0.00")
        booked_hours = Decimal("0.00")
        capacity_hours = Decimal("0.00")
        service_downtime = Decimal("0.00")
        active_window_labels: list[str] = []

        for w in matching_windows:
            if w.start_week <= w.end_week:
                span = max(w.end_week - w.start_week + 1, 1)
            else:
                span = max((53 - w.start_week + 1) + w.end_week, 1)
            seasonal_share = (total_acres * w.hours_per_acre) / Decimal(span)
            demand_hours += seasonal_share
            active_window_labels.append(f"{w.crop}: {w.operation} (placeholder)")

        # Include actual open bookings overlapping this week (if matching machine_type filter).
        for b in open_bookings:
            svc_code = b.service_type.code
            if machine_type and machine_type.upper() not in svc_code:
                # COMBINE -> COMBINE, TRACTOR_ROTAVATOR -> TRACTOR/ROTAVATOR, etc.
                if not (
                    machine_type.upper() == "TRACTOR" and svc_code in {"SEED_DRILL", "STRAW_REAPER"}
                ):
                    continue
            if b.est_hours:
                booked_hours += Decimal(str(b.est_hours))
            elif b.est_acres and b.service_type.est_acres_per_hour:
                booked_hours += Decimal(str(b.est_acres)) / Decimal(
                    str(b.service_type.est_acres_per_hour)
                )

        # Effective demand takes the greater of seasonal forecast or booked demand.
        demand_hours = _quantize(max(demand_hours, booked_hours))

        # Fleet capacity bounded by active operator shifts.
        fleet_count = sum(
            total_fleet_by_type.get(mt, 0) for mt in (mtypes or total_fleet_by_type.keys())
        )
        if not fleet_count and not machine_type:
            fleet_count = len(active_machines)
        effective_units = min(fleet_count, active_operators) if active_operators else fleet_count
        gross_capacity = daily_hours * Decimal(WEEK_DAYS) * Decimal(effective_units)
        for mt in mtypes or list(service_due_downtime_by_type.keys()):
            service_downtime += service_due_downtime_by_type.get(mt, Decimal("0.00"))
        # Apply leave + service bay downtime once on the week total (never below 0).
        capacity_hours = _quantize(
            max(gross_capacity - leave_hours - service_downtime, Decimal("0.00"))
        )

        gap = _quantize(capacity_hours - demand_hours)
        util_pct = (
            _quantize((demand_hours / capacity_hours) * Decimal("100"))
            if capacity_hours > 0
            else (Decimal("100.00") if demand_hours > 0 else Decimal("0.00"))
        )
        status = "SHORTAGE" if gap < 0 else ("TIGHT" if util_pct >= Decimal("80") else "SURPLUS")

        weeks.append(
            {
                "week": f"{iso_year}-W{iso_week:02d}",
                "week_start": cur.isoformat(),
                "week_end": wk_end.isoformat(),
                "machine_type": machine_type.upper() if machine_type else "ALL",
                "demand_hours": str(demand_hours),
                "booked_hours": str(_quantize(booked_hours)),
                "capacity_hours": str(capacity_hours),
                "service_downtime_hours": str(_quantize(service_downtime)),
                "operator_leave_hours": str(_quantize(leave_hours)),
                "gap_hours": str(gap),
                "utilization_pct": str(util_pct),
                "status": status,
                "active_windows": active_window_labels,
                "fleet_count": fleet_count,
                "operator_count": active_operators,
            }
        )
        cur += timedelta(days=WEEK_DAYS)

    return {
        "from": date_from.isoformat(),
        "to": date_to.isoformat(),
        "machine_type": machine_type.upper() if machine_type else "ALL",
        "is_placeholder_forecast": any(w.is_placeholder for w in windows),
        "assumptions_note": (
            "Operation windows and hours_per_acre defaults are editable placeholders "
            "(see docs/12). Capacity uses workday settings, active fleet minus hard-stopped "
            "machines, operator leave, and estimated service-bay downtime."
        ),
        "weeks": weeks,
    }


def village_batching_suggestions(
    *,
    date_from: date | None = None,
    date_to: date | None = None,
) -> dict:
    """Read-only batching suggestions: open bookings grouped by village, service, and day."""
    qs = (
        Booking.objects.filter(
            status__in=[
                Booking.Status.REQUESTED,
                Booking.Status.WAITLISTED,
                Booking.Status.CONFIRMED,
            ]
        )
        .select_related("farmer", "field__village", "service_type")
        .order_by("window_start", "field__village__name", "token_no")
    )
    if date_from:
        qs = qs.filter(window_end__gte=datetime.combine(date_from, time.min, tzinfo=ZONE))
    if date_to:
        qs = qs.filter(
            window_start__lt=datetime.combine(date_to + timedelta(days=1), time.min, tzinfo=ZONE)
        )

    groups: dict[tuple[int, str, str], list[Booking]] = defaultdict(list)
    for b in qs:
        day_str = b.window_start.astimezone(ZONE).date().isoformat()
        key = (b.field.village_id, b.service_type.code, day_str)
        groups[key].append(b)

    suggestions: list[dict] = []
    for (_, svc_code, day_str), items in sorted(
        groups.items(), key=lambda kv: (kv[0][2], kv[0][1])
    ):
        if len(items) < 2:
            continue
        village = items[0].field.village
        total_acres = sum(
            (Decimal(str(b.est_acres or b.field.area_acres)) for b in items), Decimal("0.00")
        )
        suggestions.append(
            {
                "village_id": village.pk,
                "village": village.name,
                "service_code": svc_code,
                "service_name": items[0].service_type.name,
                "day": day_str,
                "booking_count": len(items),
                "total_acres": str(_quantize(total_acres)),
                "tokens": [b.token_no for b in items],
                "suggestion": (
                    f"Batch {len(items)} {items[0].service_type.name} bookings in "
                    f"{village.name} on {day_str} to cut deadhead travel."
                ),
            }
        )

    return {
        "count": len(suggestions),
        "suggestions": suggestions,
        "read_only": True,
    }
