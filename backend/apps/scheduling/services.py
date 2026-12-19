"""Scheduling services: intake, booking creation, allocation, manual assign, queue rules.

Layers (docs/04 §4.2):
  1. service checks (this module)         → friendly 409/422
  2. SELECT ... FOR UPDATE row locks      → ordered machine/implement id, then operator
  3. PostgreSQL EXCLUDE constraints       → final guard mapped to SLOT_TAKEN

Business rules live here; reads live in ``selectors.py``; the deterministic gap/travel
engine lives in ``allocator.py``.
"""

from __future__ import annotations

import math
import re
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from apps.accounts.selectors import get_setting
from apps.catalog.models import Machine, Operator, OperatorUnavailability, ServiceType
from apps.catalog.services import _parse_dt
from apps.common.audit import audit
from apps.common.errors import (
    ApiError,
    BusinessRuleError,
    NotFound,
    SlotTakenError,
    ValidationFailed,
    VersionConflict,
)
from apps.common.permissions import require_role
from apps.farmers import selectors as farmer_selectors
from apps.farmers import services as farmer_services
from apps.farmers.models import Farmer, Field, Village
from apps.notifications.services import queue_message
from apps.scheduling import selectors
from apps.scheduling.allocator import (
    ACTIVE_STATUSES,
    ZONE,
    PlanContext,
    availability_bundles,
    buffer_minutes,
    candidate_slots,
    earliest_slot_ignoring_window_end,
    machine_hard_stopped,
    service_requirements,
    slot_alternatives,
    workday_bounds,
)
from apps.scheduling.models import Assignment, Booking, IntakeRequest, PriorityOverride
from django.db import IntegrityError, transaction
from django.db.models import Count, F, Q
from django.utils import timezone
from psycopg.types.range import Range

__all__ = [
    "SlotTakenError",
    "apply_weather_hold",
    "availability",
    "cancel_assignment",
    "cancel_booking",
    "close_intake",
    "confirm_assignment",
    "convert_intake",
    "create_booking",
    "create_group_booking",
    "create_intake",
    "create_stubble_followup",
    "decline_booking",
    "list_availability",
    "replan_for_operator_leave",
    "requeue_machine_assignments",
    "run_allocator",
    "set_priority",
    "update_booking",
]

PHONE_10 = re.compile(r"^[0-9]{10}$")
HOURS_HALF = Decimal("0.5")


# ---------------------------------------------------------------------------
# small input helpers
# ---------------------------------------------------------------------------


def _as_datetime(value, field: str) -> datetime:
    if isinstance(value, datetime):
        dt = value
    else:
        try:
            dt = _parse_dt(value)
        except ValidationFailed:
            raise ValidationFailed(fields={field: ["Enter a valid ISO-8601 datetime."]}) from None
    if timezone.is_naive(dt):
        dt = timezone.make_aware(dt)
    return dt


def _resolve_booking(booking) -> Booking:
    if isinstance(booking, Booking):
        return booking
    obj = Booking.objects.filter(pk=booking).first()
    if obj is None:
        raise NotFound("Booking not found.")
    return obj


def _resolve_service_type(service_type) -> ServiceType:
    if isinstance(service_type, ServiceType):
        return service_type
    obj = None
    if isinstance(service_type, str):
        obj = ServiceType.objects.filter(code=service_type.upper()).first()
    else:
        obj = ServiceType.objects.filter(pk=service_type).first()
    if obj is None:
        raise ValidationFailed(fields={"service_type": ["Unknown service type."]})
    return obj


def _resolve_village(village) -> Village | None:
    if village is None:
        return None
    if isinstance(village, Village):
        return village
    obj = Village.objects.filter(pk=village).first()
    if obj is None:
        raise NotFound("Village not found.")
    return obj


def _booking_hours(booking: Booking) -> Decimal:
    """Estimated hours for allocation: stored est_hours → area ÷ rate (ceil 0.5) → 1.0."""
    if booking.est_hours:
        return booking.est_hours
    service = booking.service_type
    if booking.est_acres and service.est_acres_per_hour:
        raw = Decimal(str(booking.est_acres)) / service.est_acres_per_hour
        return (Decimal(math.ceil(float(raw) * 2)) / 2) or HOURS_HALF
    return Decimal("1.0")


def _compute_est_hours(
    service: ServiceType, est_acres: Decimal, provided: Decimal | None
) -> Decimal:
    est_acres = Decimal(str(est_acres))
    max_hours = Decimal(str(get_setting("MAX_BOOKING_HOURS")))
    if service.pricing_unit == ServiceType.PricingUnit.HOUR:
        raw = Decimal(provided) if provided is not None else None
        if raw is None:
            if not service.est_acres_per_hour:
                raise ValidationFailed(
                    fields={"est_hours": ["Provide estimated hours for this service."]}
                )
            raw = est_acres / service.est_acres_per_hour
    else:
        if not service.est_acres_per_hour:
            raise ValidationFailed(
                fields={"est_hours": ["This service has no acres-per-hour rate configured."]}
            )
        raw = est_acres / service.est_acres_per_hour
    if raw <= 0:
        raise ValidationFailed(fields={"est_hours": ["Estimated hours must be greater than 0."]})
    rounded = Decimal(math.ceil(float(raw) * 2)) / 2
    if rounded > max_hours:
        raise ValidationFailed(
            fields={
                "est_hours": [
                    f"Estimated {rounded} h exceeds the maximum {max_hours} h per booking; "
                    "split into two bookings."
                ]
            }
        )
    return rounded


def _slot_taken(booking: Booking, service: ServiceType, start: datetime, end: datetime):
    duration = end - start
    alt_from = max(start, timezone.now())
    alt_to = booking.window_end if booking.window_end and booking.window_end > alt_from else end
    alt_to = max(alt_to, alt_from + timedelta(hours=3))
    alt_to = min(alt_to, alt_from + timedelta(days=7))
    alternatives = slot_alternatives(
        service=service,
        village=booking.field.village,
        from_dt=alt_from,
        to_dt=alt_to,
        duration=duration,
        limit=3,
    )
    return SlotTakenError(alternatives=alternatives)


def _format_date(dt: datetime | None) -> str:
    return dt.astimezone(ZONE).strftime("%d-%m-%Y") if dt else "जल्द सूचित करेंगे"


def _format_time(dt: datetime | None) -> str:
    return dt.astimezone(ZONE).strftime("%I:%M %p").lstrip("0") if dt else "सूचना द्वारा"


# ---------------------------------------------------------------------------
# 4.2 confirm_assignment (the single gate for creating assignments)
# ---------------------------------------------------------------------------


@transaction.atomic
def confirm_assignment(
    *,
    booking,
    machine,
    operator,
    implement=None,
    work_start: datetime,
    work_end: datetime,
    actor=None,
    manual: bool = False,
) -> Assignment:
    """Create a CONFIRMED Assignment after app checks, locks and DB exclusion guard."""
    start = _as_datetime(work_start, "work_start")
    end = _as_datetime(work_end, "work_end")
    if end <= start:
        raise ValidationFailed(fields={"end": ["Work end must be after work start."]})

    booking_obj = _resolve_booking(booking)

    # 1) Locks: machine + implement rows ordered by id, then operator, then the booking.
    def _pk(value):
        return None if value is None else (value.pk if hasattr(value, "pk") else value)

    machine_ids = sorted({pk for pk in (_pk(machine), _pk(implement)) if pk is not None})
    locked_machines = (
        list(Machine.objects.select_for_update().filter(pk__in=machine_ids).order_by("id"))
        if machine_ids
        else []
    )
    by_id = {m.pk: m for m in locked_machines}

    def lock_machine(value, field):
        if value is None:
            return None
        pk = _pk(value)
        obj = by_id.get(pk)
        if obj is None:
            obj = Machine.objects.filter(pk=pk).first()
            if obj is None:
                raise ValidationFailed(fields={field: ["Unknown machine."]})
        return obj

    machine_obj = lock_machine(machine, "machine")
    implement_obj = lock_machine(implement, "implement")
    operator_obj = None
    if operator is not None:
        op_pk = operator.pk if isinstance(operator, Operator) else operator
        operator_obj = Operator.objects.select_for_update().filter(pk=op_pk).first()
        if operator_obj is None:
            raise ValidationFailed(fields={"operator": ["Unknown operator."]})

    # Lock only the booking row (select_related on nullable FKs would break FOR UPDATE).
    booking_obj = Booking.objects.select_for_update().get(pk=booking_obj.pk)
    service = booking_obj.service_type
    req = service_requirements(service)
    if not req["schedulable"]:
        raise BusinessRuleError("SERVICE_NOT_SCHEDULABLE")

    # 2) Friendly app checks (inside the lock).
    if machine_obj is None or (
        machine_obj.machine_type != req["machine_type"]
        or machine_obj.kind == Machine.Kind.IMPLEMENT
    ):
        raise BusinessRuleError(
            "MACHINE_TYPE_MISMATCH",
            f"This service needs a {req['machine_type']} as the primary machine.",
        )
    if req["implement_type"]:
        if implement_obj is None:
            raise BusinessRuleError(
                "IMPLEMENT_REQUIRED",
                f"This service needs a {req['implement_type']} implement.",
            )
        if (
            implement_obj.machine_type != req["implement_type"]
            or implement_obj.kind != Machine.Kind.IMPLEMENT
        ):
            raise BusinessRuleError(
                "MACHINE_TYPE_MISMATCH",
                f"The implement must be a {req['implement_type']}.",
            )
    elif implement_obj is not None:
        raise BusinessRuleError("IMPLEMENT_NOT_REQUIRED")
    if machine_obj.pk == getattr(implement_obj, "pk", None):
        raise BusinessRuleError("MACHINE_TYPE_MISMATCH", "Machine and implement must differ.")

    if req["needs_operator"]:
        if operator_obj is None:
            raise BusinessRuleError("OPERATOR_REQUIRED")
        if not operator_obj.is_active:
            raise BusinessRuleError("OPERATOR_INACTIVE")
    elif operator_obj is not None:
        raise BusinessRuleError("OPERATOR_NOT_REQUIRED")

    if machine_obj.status != Machine.Status.AVAILABLE:
        raise BusinessRuleError(
            "MACHINE_OUT_OF_SERVICE", f"{machine_obj.asset_code} is not AVAILABLE."
        )
    if implement_obj is not None and implement_obj.status != Machine.Status.AVAILABLE:
        raise BusinessRuleError(
            "MACHINE_OUT_OF_SERVICE", f"{implement_obj.asset_code} is not AVAILABLE."
        )
    if machine_hard_stopped(machine_obj):
        raise BusinessRuleError(
            "MACHINE_HARD_STOP",
            f"{machine_obj.asset_code} is past its service hard stop.",
        )

    work_range = Range(start, end, "[)")
    if operator_obj is not None:
        on_leave = OperatorUnavailability.objects.filter(
            operator=operator_obj, period__overlap=work_range
        ).exists()
        if on_leave:
            raise BusinessRuleError(
                "OPERATOR_ON_LEAVE", f"{operator_obj.name} is on leave for that period."
            )

    start_local = start.astimezone(ZONE)
    end_local = end.astimezone(ZONE)
    if start_local.date() != end_local.date():
        raise BusinessRuleError("OUTSIDE_WORKDAY", "A job must start and end on the same day.")
    day_start, day_end = workday_bounds(start_local.date())
    if start_local < day_start or end_local > day_end:
        raise BusinessRuleError(
            "OUTSIDE_WORKDAY",
            f"Work must be inside {get_setting('WORKDAY_START')}–{get_setting('WORKDAY_END')} IST.",
        )

    buf = timedelta(minutes=buffer_minutes())
    blocked_range = Range(start - buf, end + buf, "[)")

    # 2b) Booking state + friendly overlap check (before the DB constraint fires).
    own_active = list(Assignment.objects.filter(booking=booking_obj, status__in=ACTIVE_STATUSES))
    for existing in own_active:
        if (
            existing.work_period.lower < work_range.upper
            and work_range.lower < existing.work_period.upper
        ):
            raise _slot_taken(booking_obj, service, start, end)

    conflicts = selectors.overlapping_assignments(
        machine=machine_obj,
        implement=implement_obj,
        operator=operator_obj,
        blocked_range=blocked_range,
    )
    if conflicts.exists():
        raise _slot_taken(booking_obj, service, start, end)

    if own_active:
        raise BusinessRuleError("BOOKING_ALREADY_ASSIGNED")
    if booking_obj.status in (
        Booking.Status.CANCELLED,
        Booking.Status.COMPLETED,
        Booking.Status.NO_SHOW,
        Booking.Status.IN_PROGRESS,
    ):
        raise BusinessRuleError(
            "BOOKING_NOT_ASSIGNABLE",
            f"Booking #{booking_obj.token_no} is {booking_obj.status} and cannot be assigned.",
        )

    # 2c) Travel feasibility against neighbouring jobs of the machine and operator.
    _check_travel(booking_obj, machine=machine_obj, operator=operator_obj, start=start, end=end)

    # 3) Insert; the DB EXCLUDE constraints are the final guard.
    try:
        with transaction.atomic():
            assignment = Assignment.objects.create(
                booking=booking_obj,
                machine=machine_obj,
                implement=implement_obj,
                operator=operator_obj,
                work_period=work_range,
                blocked_period=blocked_range,
                status=Assignment.Status.CONFIRMED,
                created_by=actor if getattr(actor, "pk", None) else None,
            )
    except IntegrityError as exc:
        message = str(exc)
        if any(
            name in message
            for name in ("no_machine_overlap", "no_implement_overlap", "no_operator_overlap")
        ):
            raise _slot_taken(booking_obj, service, start, end) from exc
        if "assignment_machine_distinct_from_implement" in message:
            raise BusinessRuleError("MACHINE_TYPE_MISMATCH") from exc
        raise

    booking_obj.status = Booking.Status.CONFIRMED
    booking_obj.estimated_start = None
    booking_obj.version = booking_obj.version + 1
    booking_obj.save(update_fields=["status", "estimated_start", "version"])
    audit(
        actor,
        "assignment",
        assignment.pk,
        "MANUAL_ASSIGN" if manual else "AUTO_ASSIGN",
        after={
            "booking": booking_obj.token_no,
            "machine": machine_obj.asset_code,
            "implement": implement_obj.asset_code if implement_obj else None,
            "operator": operator_obj.name if operator_obj else None,
            "start": start.isoformat(),
            "end": end.isoformat(),
        },
    )
    return assignment


def _travel_minutes(from_village: Village | None, to_village: Village | None) -> int:
    from apps.scheduling.allocator import TravelLookup

    return TravelLookup().minutes(from_village, to_village)


def _check_travel(
    booking: Booking, *, machine: Machine, operator: Operator | None, start: datetime, end: datetime
) -> None:
    """Gap between consecutive jobs of the machine/operator must fit travel time (docs/04 §4.4)."""
    pad = timedelta(days=1)
    self_village = booking.field.village
    qs = Assignment.objects.filter(machine=machine, status__in=ACTIVE_STATUSES).select_related(
        "booking__field__village"
    )
    if operator is not None:
        qs = (
            qs
            | Assignment.objects.filter(
                operator=operator, status__in=ACTIVE_STATUSES
            ).select_related("booking__field__village")
        ).distinct()
    neighbours = qs.filter(work_period__overlap=Range(start - pad, end + pad, "[)"))
    for other in neighbours:
        other_village = other.booking.field.village
        if other.work_period.upper <= start:
            gap = start - other.work_period.upper
            needed = _travel_minutes(other_village, self_village)
            if gap < timedelta(minutes=needed):
                raise BusinessRuleError(
                    "TRAVEL_INFEASIBLE",
                    f"Need {needed} min travel from {other_village.name}; gap is "
                    f"{int(gap.total_seconds() // 60)} min.",
                )
        elif other.work_period.lower >= end:
            gap = other.work_period.lower - end
            needed = _travel_minutes(self_village, other_village)
            if gap < timedelta(minutes=needed):
                raise BusinessRuleError(
                    "TRAVEL_INFEASIBLE",
                    f"Need {needed} min travel to {other_village.name}; gap is "
                    f"{int(gap.total_seconds() // 60)} min.",
                )


# ---------------------------------------------------------------------------
# 4.3 allocator
# ---------------------------------------------------------------------------


def _waiting_bookings(service_type: ServiceType | None = None, from_date=None):
    qs = (
        Booking.objects.filter(status__in=[Booking.Status.REQUESTED, Booking.Status.WAITLISTED])
        .annotate(child_count=Count("children"))
        .filter(child_count=0)
        .select_related("farmer", "field__village", "service_type", "group")
    )
    if service_type is not None:
        qs = qs.filter(service_type=service_type)
    if from_date is not None:
        if isinstance(from_date, datetime):
            moment = from_date
        elif isinstance(from_date, date):
            moment = datetime.combine(from_date, time.min, tzinfo=ZONE)
        else:
            parsed = _parse_dt(str(from_date))
            moment = parsed if isinstance(parsed, datetime) else None
            if moment is None:
                raise ValidationFailed(fields={"from_date": ["Enter a valid date."]})
        qs = qs.filter(window_end__gte=moment)
    return qs.order_by("priority_tier", "queue_ts", "field__village__name", "token_no")


def _allocate_booking(
    booking: Booking, *, actor=None, max_candidates: int = 25
) -> Assignment | None:
    """Allocate one booking: confirm the best candidate or mark WAITLISTED with ETA."""
    service = booking.service_type
    req = service_requirements(service)
    now = timezone.now()
    if not req["schedulable"]:
        Booking.objects.filter(pk=booking.pk).update(
            status=Booking.Status.WAITLISTED, estimated_start=None, version=F("version") + 1
        )
        booking.refresh_from_db()
        return None

    duration = timedelta(hours=float(_booking_hours(booking)))
    window_start = max(booking.window_start, now)
    window_end = booking.window_end
    village = booking.field.village
    if window_end > window_start:
        ctx = PlanContext.load(window_start, window_end, not_before=now)
        slots = candidate_slots(
            ctx,
            service=service,
            village=village,
            window_start=window_start,
            window_end=window_end,
            duration=duration,
            limit=max_candidates,
        )
        for slot in slots:
            try:
                return confirm_assignment(
                    booking=booking,
                    machine=slot.machine,
                    implement=slot.implement,
                    operator=slot.operator,
                    work_start=slot.start,
                    work_end=slot.end,
                    actor=actor,
                )
            except SlotTakenError:
                continue

    eta_slot = earliest_slot_ignoring_window_end(
        service=service,
        village=village,
        after=max(window_end, now),
        duration=duration,
    )
    Booking.objects.filter(pk=booking.pk).update(
        status=Booking.Status.WAITLISTED,
        estimated_start=eta_slot.start if eta_slot else None,
        version=F("version") + 1,
    )
    booking.refresh_from_db()
    return None


@transaction.atomic
def run_allocator(service_type=None, from_date=None, actor=None) -> dict:
    """Deterministic, idempotent fair allocator (docs/04 §4.3).

    Order waiting bookings by ``(priority_tier, queue_ts, village, token_no)``; for each,
    pick the earliest feasible bundle slot, tie-break least added travel, nearest operator
    home village, then asset_code. No slot → WAITLISTED with an ETA.
    """
    service_obj = _resolve_service_type(service_type) if service_type is not None else None
    considered = confirmed = waitlisted = 0
    for booking in list(_waiting_bookings(service_obj, from_date)):
        considered += 1
        assignment = _allocate_booking(booking, actor=actor)
        if assignment is not None:
            confirmed += 1
        else:
            waitlisted += 1
    return {"considered": considered, "confirmed": confirmed, "waitlisted": waitlisted}


@transaction.atomic
def replan_for_operator_leave(*, operator: Operator, leave_period, actor=None) -> dict:
    """Leave added: drop not-started CONFIRMED assignments overlapping it, then replan."""
    affected = list(
        Assignment.objects.filter(
            operator=operator,
            status=Assignment.Status.CONFIRMED,
            work_period__overlap=leave_period,
        ).select_related("booking__field__village")
    )
    cancelled = 0
    for assignment in affected:
        if assignment.booking.status == Booking.Status.IN_PROGRESS:
            continue
        assignment.status = Assignment.Status.CANCELLED
        assignment.cancel_reason = "OPERATOR_LEAVE"
        assignment.save(update_fields=["status", "cancel_reason"])
        Booking.objects.filter(pk=assignment.booking_id).update(
            status=Booking.Status.WAITLISTED, version=F("version") + 1
        )
        audit(
            actor,
            "assignment",
            assignment.pk,
            "CANCEL",
            before={"status": "CONFIRMED"},
            after={"status": "CANCELLED", "cancel_reason": "OPERATOR_LEAVE"},
            reason=f"operator leave: {operator.name}",
        )
        cancelled += 1
    result = run_allocator(actor=actor)
    result["cancelled"] = cancelled
    return result


def availability(
    service,
    from_dt,
    to_dt,
    village=None,
    duration_hours: float | None = None,
) -> dict:
    """Free gaps per feasible bundle in a range (days/hours), used by /availability and 409."""
    service_obj = _resolve_service_type(service)
    req = service_requirements(service_obj)
    if not req["schedulable"]:
        raise ValidationFailed(
            fields={"service": ["This service is issued through tool checkout, not scheduling."]}
        )
    start = _as_datetime(from_dt, "from")
    end = _as_datetime(to_dt, "to")
    if end <= start:
        raise ValidationFailed(fields={"to": ["Range end must be after start."]})
    if end - start > timedelta(days=31):
        raise ValidationFailed(fields={"to": ["Range too large (max 31 days)."]})
    village_obj = _resolve_village(village)
    if duration_hours is not None and duration_hours <= 0:
        raise ValidationFailed(fields={"duration": ["Must be greater than 0."]})
    bundles = availability_bundles(
        service=service_obj,
        from_dt=start,
        to_dt=end,
        village=village_obj,
        duration_hours=duration_hours,
    )
    return {
        "service_type": {"code": service_obj.code, "name": service_obj.name},
        "from": start.isoformat(),
        "to": end.isoformat(),
        "village": village_obj.name if village_obj else None,
        "duration_hours": duration_hours,
        "bundles": bundles,
    }


def list_availability(service, from_dt, to_dt, village=None, duration_hours=None) -> dict:
    return availability(service, from_dt, to_dt, village, duration_hours)


# ---------------------------------------------------------------------------
# 4.1 intake + booking creation
# ---------------------------------------------------------------------------


@transaction.atomic
def create_intake(
    *,
    channel: str,
    phone: str,
    note: str = "",
    audio_ref=None,
    received_at=None,
    actor=None,
) -> IntakeRequest:
    """First capture point (F01). Saves the row before anything else can fail."""
    if channel not in IntakeRequest.Channel.values:
        raise ValidationFailed(fields={"channel": ["Invalid intake channel."]})
    phone = (phone or "").strip()
    if not PHONE_10.match(phone):
        raise ValidationFailed(fields={"phone": ["Enter a 10-digit phone number."]})
    when = _as_datetime(received_at, "received_at") if received_at else timezone.now()
    intake = IntakeRequest.objects.create(
        channel=channel,
        phone=phone,
        note=note or "",
        audio_ref=audio_ref,
        received_at=when,
        status=IntakeRequest.Status.OPEN,
    )
    audit(actor, "intake", intake.pk, "CREATE", after={"channel": channel, "phone": phone[-4:]})
    return intake


@transaction.atomic
def close_intake(intake: IntakeRequest, *, actor=None) -> IntakeRequest:
    intake = IntakeRequest.objects.select_for_update().get(pk=intake.pk)
    if intake.status == IntakeRequest.Status.CONVERTED:
        raise BusinessRuleError("INTAKE_ALREADY_CONVERTED")
    if intake.status == IntakeRequest.Status.CLOSED:
        return intake
    intake.status = IntakeRequest.Status.CLOSED
    intake.handled_by = actor if getattr(actor, "pk", None) else None
    intake.save(update_fields=["status", "handled_by"])
    return intake


@transaction.atomic
def convert_intake(intake: IntakeRequest, *, actor=None, **booking_kwargs) -> dict:
    """Convert an OPEN intake into a booking; pre-fills farmer by phone when known (F01)."""
    intake = IntakeRequest.objects.select_for_update().get(pk=intake.pk)
    if intake.status != IntakeRequest.Status.OPEN:
        raise BusinessRuleError("INTAKE_NOT_OPEN", f"Intake is already {intake.status}.")
    kwargs = dict(booking_kwargs)
    kwargs.pop("intake", None)
    kwargs.pop("intake_id", None)
    if not any(kwargs.get(k) for k in ("farmer", "farmer_id", "phone")):
        farmer = farmer_selectors.farmer_by_phone(intake.phone)
        if farmer is not None:
            kwargs["farmer"] = farmer
        else:
            kwargs["phone"] = intake.phone
    channel_to_source = {
        IntakeRequest.Channel.CALL: Booking.Source.CALL,
        IntakeRequest.Channel.MISSED_CALL: Booking.Source.MISSED_CALL,
        IntakeRequest.Channel.WHATSAPP_VOICE: Booking.Source.WHATSAPP_VOICE,
        IntakeRequest.Channel.WALK_IN: Booking.Source.WALK_IN,
    }
    kwargs.setdefault("source", channel_to_source[intake.channel])
    if not kwargs.get("notes"):
        kwargs["notes"] = intake.note or ""
    return create_booking(actor=actor, intake=intake, **kwargs)


def _resolve_farmer_and_field(
    *,
    farmer=None,
    farmer_id=None,
    phone=None,
    name=None,
    village_id=None,
    village=None,
    field=None,
    field_id=None,
    new_field=None,
    actor=None,
) -> tuple[Farmer, Field]:
    if farmer is not None and not isinstance(farmer, Farmer):
        farmer = farmer_selectors.get_farmer(farmer.pk if hasattr(farmer, "pk") else farmer)
    if farmer is None and farmer_id is not None:
        farmer = farmer_selectors.get_farmer(farmer_id)
        if farmer is None:
            raise ValidationFailed(fields={"farmer_id": ["Farmer not found."]})
    if farmer is None:
        phone = (phone or "").strip()
        if not phone:
            raise ValidationFailed(fields={"phone": ["Provide farmer_id or phone."]})
        existing = farmer_selectors.farmer_by_phone(phone)
        if existing is not None:
            farmer = existing
        else:
            village_obj = village
            if village_obj is None and village_id is not None:
                village_obj = farmer_services.get_village(village_id)
            if not name:
                raise ValidationFailed(
                    fields={"name": ["Farmer is new: enter a name and village."]}
                )
            if village_obj is None:
                raise ValidationFailed(fields={"village_id": ["Village is required."]})
            farmer = farmer_services.create_farmer(
                name=name, phone=phone, village=village_obj, actor=actor
            )

    resolved_field = field
    if resolved_field is not None and not isinstance(resolved_field, Field):
        resolved_field = Field.objects.select_related("village").filter(pk=resolved_field).first()
        if resolved_field is None:
            raise ValidationFailed(fields={"field_id": ["Field not found."]})
    if resolved_field is None and field_id is not None:
        resolved_field = Field.objects.select_related("village").filter(pk=field_id).first()
        if resolved_field is None:
            raise ValidationFailed(fields={"field_id": ["Field not found."]})
        if resolved_field.farmer_id != farmer.pk:
            raise ValidationFailed(fields={"field_id": ["Field does not belong to this farmer."]})
    if resolved_field is None and new_field:
        if isinstance(new_field, Field):
            resolved_field = new_field
        else:
            try:
                resolved_field = farmer_services.create_field(
                    farmer=farmer,
                    label=new_field.get("label"),
                    value=new_field.get("value"),
                    unit=new_field.get("unit"),
                    village=new_field.get("village") or new_field.get("village_id"),
                    lat=new_field.get("lat"),
                    lng=new_field.get("lng"),
                    actor=actor,
                )
            except ApiError as exc:
                raise ValidationFailed(
                    fields={f"new_field.{k}": v for k, v in (exc.fields or {}).items()}
                    or {"new_field": [exc.message]}
                ) from exc
    if resolved_field is None:
        raise ValidationFailed(fields={"field_id": ["Choose a field or provide new_field."]})
    return farmer, resolved_field


def _validate_window(
    window_start, window_end, *, backdate_reason: str | None = None, actor=None
) -> tuple[datetime, datetime]:
    start = _as_datetime(window_start, "window_start")
    end = _as_datetime(window_end, "window_end")
    if end <= start:
        raise ValidationFailed(fields={"window_end": ["Window end must be after start."]})
    now = timezone.now()
    if start < now:
        reason = (backdate_reason or "").strip()
        if len(reason) < 10:
            raise ValidationFailed(
                fields={
                    "window_start": [
                        "Booking window cannot start in the past without a backdate reason "
                        "(at least 10 characters)."
                    ]
                }
            )
        require_role(actor, "OWNER", "MANAGER")
    return start, end


def _validate_crop(service: ServiceType, crop: str | None) -> str | None:
    if crop is not None and crop not in Booking.Crop.values:
        raise ValidationFailed(fields={"crop": ["Crop must be SOYBEAN, WHEAT or OTHER."]})
    if service.code == ServiceType.Code.SEED_DRILL and crop not in (
        Booking.Crop.SOYBEAN,
        Booking.Crop.WHEAT,
    ):
        raise ValidationFailed(fields={"crop": ["Seed drill bookings need crop SOYBEAN or WHEAT."]})
    return crop


def _queue_booking_message(booking: Booking) -> str:
    """Create the BOOKING_CONFIRMED / BOOKING_WAITLISTED outbox row (same transaction)."""
    booking = (
        Booking.objects.select_related("farmer", "service_type", "field__village")
        .filter(pk=booking.pk)
        .first()
    )
    farmer = booking.farmer
    service = booking.service_type
    if booking.status == Booking.Status.CONFIRMED:
        assignment = (
            Assignment.objects.filter(booking=booking, status__in=ACTIVE_STATUSES)
            .select_related("operator__user")
            .order_by("-id")
            .first()
        )
        start = assignment.work_period.lower if assignment else booking.window_start
        operator = assignment.operator if assignment else None
        operator_phone = ""
        if operator is not None and operator.user_id:
            operator_phone = operator.user.phone
        outbox = queue_message(
            farmer=farmer,
            phone=farmer.phone,
            template_code="BOOKING_CONFIRMED",
            context={
                "farmer_name": farmer.name,
                "token_no": booking.token_no,
                "service_name": service.name_hi or service.name,
                "date": _format_date(start),
                "time": _format_time(start),
                "operator_name": operator.name if operator else "—",
                "operator_phone": operator_phone or "—",
            },
        )
        return outbox.rendered_text
    position = selectors.waitlist_position(booking)
    eta = booking.estimated_start or booking.window_start
    outbox = queue_message(
        farmer=farmer,
        phone=farmer.phone,
        template_code="BOOKING_WAITLISTED",
        context={
            "farmer_name": farmer.name,
            "token_no": booking.token_no,
            "position": position or "—",
            "eta_date": _format_date(booking.estimated_start)
            if booking.estimated_start
            else f"अनुमानित {_format_date(eta)} (सूची में स्थान {position})",
        },
    )
    return outbox.rendered_text


def _booking_result(booking: Booking) -> dict:
    booking.refresh_from_db()
    assignment = (
        Assignment.objects.filter(booking=booking, status__in=ACTIVE_STATUSES)
        .select_related("machine", "implement", "operator")
        .order_by("-id")
        .first()
    )
    position = (
        selectors.waitlist_position(booking)
        if booking.status == Booking.Status.WAITLISTED
        else None
    )
    return {
        "booking": booking,
        "status": booking.status,
        "assignment": assignment,
        "queue_position": position,
        "estimated_start": booking.estimated_start.isoformat() if booking.estimated_start else None,
    }


@transaction.atomic
def create_booking(
    *,
    service_type,
    window_start,
    window_end,
    farmer=None,
    farmer_id=None,
    phone=None,
    name=None,
    village=None,
    village_id=None,
    field=None,
    field_id=None,
    new_field=None,
    crop=None,
    source: str = Booking.Source.CALL,
    notes: str = "",
    priority_tier: int = 2,
    est_hours=None,
    intake=None,
    intake_id=None,
    group=None,
    group_id=None,
    parent=None,
    queue_ts=None,
    backdate_reason: str | None = None,
    actor=None,
    auto_allocate: bool = True,
) -> dict:
    """Create a booking: validate → insert REQUESTED → allocate → outbox (docs/04 §4.1)."""
    service = _resolve_service_type(service_type)
    if not service.active:
        raise ValidationFailed(fields={"service_type": ["This service is inactive."]})
    if not service_requirements(service)["schedulable"]:
        raise ValidationFailed(
            fields={"service_type": ["This service is issued through tool checkout."]}
        )
    start, end = _validate_window(
        window_start, window_end, backdate_reason=backdate_reason, actor=actor
    )
    crop = _validate_crop(service, crop)
    if source not in Booking.Source.values:
        raise ValidationFailed(fields={"source": ["Invalid booking source."]})
    if not isinstance(priority_tier, int) or priority_tier not in (1, 2, 3):
        raise ValidationFailed(fields={"priority_tier": ["Tier must be 1, 2 or 3."]})

    intake_obj = None
    if intake is not None or intake_id is not None:
        if isinstance(intake, IntakeRequest):
            intake_pk = intake.pk
        elif intake_id is not None:
            intake_pk = intake_id
        elif isinstance(intake, int):
            intake_pk = intake
        else:
            intake_pk = intake.pk
        intake_obj = selectors.get_intake(intake_pk)
        if intake_obj is None:
            raise ValidationFailed(fields={"intake_id": ["Intake request not found."]})
        intake_obj = IntakeRequest.objects.select_for_update().get(pk=intake_obj.pk)
        if intake_obj.status != IntakeRequest.Status.OPEN:
            raise BusinessRuleError("INTAKE_NOT_OPEN", f"Intake is already {intake_obj.status}.")

    farmer_obj, field_obj = _resolve_farmer_and_field(
        farmer=farmer,
        farmer_id=farmer_id,
        phone=phone,
        name=name,
        village=village,
        village_id=village_id,
        field=field,
        field_id=field_id,
        new_field=new_field,
        actor=actor,
    )
    est_acres = field_obj.area_acres
    hours = _compute_est_hours(
        service, est_acres, Decimal(str(est_hours)) if est_hours is not None else None
    )
    group_obj = group
    if group_obj is None and group_id is not None:
        from apps.farmers.models import FarmerGroup

        group_obj = FarmerGroup.objects.filter(pk=group_id).first()
        if group_obj is None:
            raise ValidationFailed(fields={"group_id": ["Group not found."]})

    booking = Booking.objects.create(
        farmer=farmer_obj,
        field=field_obj,
        service_type=service,
        group=group_obj,
        parent=parent,
        crop=crop,
        window_start=start,
        window_end=end,
        est_acres=est_acres,
        est_hours=hours,
        source=source,
        priority_tier=priority_tier,
        status=Booking.Status.REQUESTED,
        queue_ts=queue_ts or timezone.now(),
        notes=notes or "",
        created_by=actor if getattr(actor, "pk", None) else None,
    )
    if intake_obj is not None:
        intake_obj.status = IntakeRequest.Status.CONVERTED
        intake_obj.booking = booking
        intake_obj.handled_by = actor if getattr(actor, "pk", None) else None
        intake_obj.save(update_fields=["status", "booking", "handled_by"])

    if auto_allocate:
        _allocate_booking(booking, actor=actor)
    result = _booking_result(booking)
    result["message_preview"] = _queue_booking_message(booking)
    return result


@transaction.atomic
def create_group_booking(
    *,
    group_id,
    service_type,
    window_start,
    window_end,
    crop=None,
    source: str = Booking.Source.CALL,
    notes: str = "",
    fields: list[dict] | None = None,
    backdate_reason: str | None = None,
    actor=None,
) -> dict:
    """Sarpanch group fan-out (F08): parent container + one child per member field.

    Children inherit the parent's ``queue_ts``; equal queue_ts allocations are ordered by
    (village, token) so travel clusters. The agreed group rate is resolved through
    ``billing.selectors.resolve_rate`` at pricing time (group is stored on each child).
    """
    from apps.farmers.models import FarmerGroup, GroupMember

    group = FarmerGroup.objects.filter(pk=group_id).first()
    if group is None:
        raise ValidationFailed(fields={"group_id": ["Group not found."]})
    service = _resolve_service_type(service_type)
    if not service.active:
        raise ValidationFailed(fields={"service_type": ["This service is inactive."]})
    if not service_requirements(service)["schedulable"]:
        raise ValidationFailed(
            fields={"service_type": ["This service is issued through tool checkout."]}
        )
    start, end = _validate_window(
        window_start, window_end, backdate_reason=backdate_reason, actor=actor
    )
    crop = _validate_crop(service, crop)
    if source not in Booking.Source.values:
        raise ValidationFailed(fields={"source": ["Invalid booking source."]})

    members = list(
        GroupMember.objects.filter(group=group).select_related("farmer__village").order_by("id")
    )
    if not members:
        raise ValidationFailed(fields={"group_id": ["This group has no members."]})
    requested = {int(item["farmer_id"]): item for item in (fields or []) if "farmer_id" in item}
    selected: list[tuple[Farmer, Field]] = []
    for member in members:
        farmer = member.farmer
        spec = requested.get(farmer.pk)
        if spec is not None and spec.get("field_id"):
            field_obj = Field.objects.select_related("village").filter(pk=spec["field_id"]).first()
            if field_obj is None or field_obj.farmer_id != farmer.pk:
                raise ValidationFailed(
                    fields={"fields": [f"Field {spec['field_id']} is not {farmer.name}'s."]}
                )
        else:
            field_obj = farmer.fields.select_related("village").order_by("id").first()
            if field_obj is None:
                raise ValidationFailed(
                    fields={"fields": [f"{farmer.name} has no field; add a field first."]}
                )
        selected.append((farmer, field_obj))

    if group.leader is not None:
        leader_field = group.leader.fields.select_related("village").order_by("id").first()
        leader_farmer = group.leader
        if leader_field is None:
            leader_farmer, leader_field = selected[0]
    else:
        leader_farmer, leader_field = selected[0]
    shared_queue_ts = timezone.now()
    actor_obj = actor if getattr(actor, "pk", None) else None

    parent = Booking.objects.create(
        farmer=leader_farmer,
        field=leader_field,
        service_type=service,
        group=group,
        crop=crop,
        window_start=start,
        window_end=end,
        est_acres=None,
        est_hours=None,
        source=source,
        priority_tier=2,
        status=Booking.Status.REQUESTED,
        queue_ts=shared_queue_ts,
        notes=f"Group booking: {group.name}. {notes or ''}".strip(),
        created_by=actor_obj,
    )
    parent.notes = f"Group booking: {group.name}. {notes or ''}".strip()
    parent.save(update_fields=["notes"])

    children: list[Booking] = []
    for farmer, field_obj in selected:
        hours = _compute_est_hours(service, field_obj.area_acres, None)
        children.append(
            Booking.objects.create(
                farmer=farmer,
                field=field_obj,
                service_type=service,
                group=group,
                parent=parent,
                crop=crop,
                window_start=start,
                window_end=end,
                est_acres=field_obj.area_acres,
                est_hours=hours,
                source=source,
                priority_tier=2,
                status=Booking.Status.REQUESTED,
                queue_ts=shared_queue_ts,
                notes=f"Group booking: {group.name}",
                created_by=actor_obj,
            )
        )
    # Parent itself is work for the leader only if the leader has no field conflict; make the
    # leader's booking a regular child too by turning the parent into a container (no work).
    if not children:
        raise ValidationFailed(fields={"group_id": ["No member fields to book."]})

    run_allocator(service_type=service, actor=actor)
    results = []
    for child in children:
        result = _booking_result(child)
        result["message_preview"] = _queue_booking_message(child)
        results.append(result)
    return {
        "parent": parent,
        "children": results,
        "confirmed": sum(1 for r in results if r["status"] == Booking.Status.CONFIRMED),
        "waitlisted": sum(1 for r in results if r["status"] == Booking.Status.WAITLISTED),
    }


# ---------------------------------------------------------------------------
# cancellations, edits, queue priority, weather hold
# ---------------------------------------------------------------------------


@transaction.atomic
def cancel_assignment(
    assignment, *, reason: str = "CANCELLED_BY_STAFF", actor=None, rerun: bool = True
) -> Assignment:
    """Cancel one assignment; the booking goes back to WAITLISTED keeping its queue_ts."""
    obj = (
        Assignment.objects.select_for_update()
        .select_related("booking")
        .filter(pk=assignment.pk if isinstance(assignment, Assignment) else assignment)
        .first()
    )
    if obj is None:
        raise NotFound("Assignment not found.")
    if obj.status not in ACTIVE_STATUSES:
        raise BusinessRuleError("ASSIGNMENT_NOT_ACTIVE", f"Assignment is already {obj.status}.")
    if obj.booking.status == Booking.Status.IN_PROGRESS:
        raise BusinessRuleError("JOB_IN_PROGRESS", "This job has already started.")
    previous = obj.status
    obj.status = Assignment.Status.CANCELLED
    obj.cancel_reason = (reason or "CANCELLED_BY_STAFF")[:64]
    obj.save(update_fields=["status", "cancel_reason"])
    Booking.objects.filter(pk=obj.booking_id).update(
        status=Booking.Status.WAITLISTED, version=F("version") + 1
    )
    audit(
        actor,
        "assignment",
        obj.pk,
        "CANCEL",
        before={"status": previous},
        after={"status": "CANCELLED", "cancel_reason": obj.cancel_reason},
        reason=obj.cancel_reason,
    )
    if rerun:
        run_allocator(actor=actor)
    obj.refresh_from_db()
    return obj


@transaction.atomic
def cancel_booking(booking, *, reason: str = "", actor=None) -> Booking:
    obj = (
        Booking.objects.select_for_update()
        .filter(pk=booking.pk if isinstance(booking, Booking) else booking)
        .first()
    )
    if obj is None:
        raise NotFound("Booking not found.")
    if obj.status in (Booking.Status.COMPLETED, Booking.Status.IN_PROGRESS):
        raise BusinessRuleError("BOOKING_NOT_CANCELLABLE", f"Booking is {obj.status}.")
    before = obj.status
    for assignment in Assignment.objects.select_for_update().filter(
        booking=obj, status__in=ACTIVE_STATUSES
    ):
        assignment.status = Assignment.Status.CANCELLED
        assignment.cancel_reason = (reason or "BOOKING_CANCELLED")[:64]
        assignment.save(update_fields=["status", "cancel_reason"])
    obj.status = Booking.Status.CANCELLED
    obj.estimated_start = None
    obj.version = obj.version + 1
    obj.save(update_fields=["status", "estimated_start", "version"])
    audit(
        actor,
        "booking",
        obj.pk,
        "CANCEL",
        before={"status": before},
        after={"status": "CANCELLED"},
        reason=reason or "booking cancelled",
    )
    return obj


@transaction.atomic
def update_booking(
    booking,
    *,
    expected_version: int,
    window_start=None,
    window_end=None,
    crop=None,
    notes=None,
    actor=None,
) -> Booking:
    """PATCH with optimistic locking: WHERE version = expected → 409 VERSION_CONFLICT."""
    obj = (
        Booking.objects.select_related("service_type")
        .filter(pk=booking.pk if isinstance(booking, Booking) else booking)
        .first()
    )
    if obj is None:
        raise NotFound("Booking not found.")
    changes: dict = {}
    window_changed = window_start is not None or window_end is not None
    if window_changed:
        if obj.status in (
            Booking.Status.CONFIRMED,
            Booking.Status.IN_PROGRESS,
            Booking.Status.COMPLETED,
        ):
            raise BusinessRuleError("BOOKING_LOCKED")
        start = (
            _as_datetime(window_start, "window_start")
            if window_start is not None
            else obj.window_start
        )
        end = _as_datetime(window_end, "window_end") if window_end is not None else obj.window_end
        if end <= start:
            raise ValidationFailed(fields={"window_end": ["Window end must be after start."]})
        changes["window_start"] = start
        changes["window_end"] = end
    if crop is not None:
        changes["crop"] = _validate_crop(obj.service_type, crop)
    if notes is not None:
        changes["notes"] = notes
    if not changes:
        return obj
    updated = Booking.objects.filter(pk=obj.pk, version=expected_version).update(
        version=F("version") + 1, **changes
    )
    if updated == 0:
        raise VersionConflict()
    obj.refresh_from_db()
    audit(
        actor,
        "booking",
        obj.pk,
        "UPDATE",
        before={"version": expected_version},
        after={"version": obj.version, "fields": sorted(changes)},
    )
    return obj


@transaction.atomic
def set_priority(booking, *, to_tier: int, reason: str, actor) -> PriorityOverride:
    """Priority override: OWNER/MANAGER only, reason ≥ 10 chars, publicly logged."""
    require_role(actor, "OWNER", "MANAGER")
    obj = (
        Booking.objects.select_for_update()
        .select_related("farmer", "field__village", "service_type")
        .filter(pk=booking.pk if isinstance(booking, Booking) else booking)
        .first()
    )
    if obj is None:
        raise NotFound("Booking not found.")
    if to_tier not in (1, 2, 3):
        raise ValidationFailed(fields={"to_tier": ["Tier must be 1, 2 or 3."]})
    if to_tier == obj.priority_tier:
        raise ValidationFailed(fields={"to_tier": ["New tier must differ from the current tier."]})
    clean_reason = (reason or "").strip()
    if len(clean_reason) < 10:
        raise ValidationFailed(fields={"reason": ["Reason must be at least 10 characters."]})
    from_tier = obj.priority_tier
    override = PriorityOverride.objects.create(
        booking=obj,
        from_tier=from_tier,
        to_tier=to_tier,
        reason=clean_reason,
        approved_by=actor,
    )
    obj.priority_tier = to_tier
    obj.version = obj.version + 1
    obj.save(update_fields=["priority_tier", "version"])
    audit(
        actor,
        "booking",
        obj.pk,
        "PRIORITY_OVERRIDE",
        before={"priority_tier": from_tier},
        after={"priority_tier": to_tier},
        reason=clean_reason,
    )
    run_allocator(actor=actor)
    return override


def _day_bounds(value, is_end: bool) -> datetime:
    """Normalise a date or datetime input. Date-only ranges are whole IST days (end is
    exclusive next midnight); explicit datetimes are used as given."""
    if isinstance(value, datetime):
        return _as_datetime(value, "date_to" if is_end else "date_from")
    if isinstance(value, date):
        base = datetime.combine(value, time.min, tzinfo=ZONE)
        return base + timedelta(days=1) if is_end else base
    text = str(value).strip()
    if len(text) == 10:
        try:
            d = date.fromisoformat(text)
        except ValueError:
            raise ValidationFailed(fields={"date": ["Enter a valid date (YYYY-MM-DD)."]}) from None
        base = datetime.combine(d, time.min, tzinfo=ZONE)
        return base + timedelta(days=1) if is_end else base
    from django.utils.dateparse import parse_datetime

    parsed = parse_datetime(text)
    if parsed is None:
        raise ValidationFailed(fields={"date": ["Enter a valid date (YYYY-MM-DD)."]})
    return parsed if timezone.is_aware(parsed) else timezone.make_aware(parsed)


@transaction.atomic
def apply_weather_hold(
    *, date_from, date_to, reason: str, village_ids: list[int] | None = None, actor=None
) -> dict:
    """Rain hold (docs/04 §4.5): cancel CONFIRMED assignments, keep queue_ts, replan."""
    require_role(actor, "OWNER", "MANAGER")
    clean_reason = (reason or "").strip()
    if len(clean_reason) < 3:
        raise ValidationFailed(fields={"reason": ["Give a short reason (e.g. Rain)."]})
    start = _day_bounds(date_from, is_end=False)
    end = _day_bounds(date_to, is_end=True)
    if end <= start:
        raise ValidationFailed(fields={"date_to": ["End must be on or after start."]})

    qs = (
        Assignment.objects.select_for_update()
        .filter(status=Assignment.Status.CONFIRMED, work_period__overlap=Range(start, end, "[)"))
        .select_related("booking__farmer", "booking__field__village", "booking__service_type")
    )
    if village_ids:
        qs = qs.filter(booking__field__village_id__in=village_ids)
    affected = list(qs)
    booking_ids: list[int] = []
    for assignment in affected:
        if assignment.booking.status == Booking.Status.IN_PROGRESS:
            continue
        assignment.status = Assignment.Status.CANCELLED
        assignment.cancel_reason = "WEATHER"
        assignment.save(update_fields=["status", "cancel_reason"])
        booking = assignment.booking
        # Move the window past the held days so the replan cannot land back inside the hold.
        span = booking.window_end - booking.window_start
        new_start = max(booking.window_start, end)
        new_end = booking.window_end if booking.window_end > new_start else new_start + span
        Booking.objects.filter(pk=assignment.booking_id).update(
            status=Booking.Status.WAITLISTED,
            estimated_start=None,
            window_start=new_start,
            window_end=new_end,
            version=F("version") + 1,
        )
        booking_ids.append(assignment.booking_id)

    audit(
        actor,
        "weather_hold",
        f"{start.date()}:{end.date()}",
        "WEATHER_HOLD",
        after={"cancelled": len(booking_ids), "village_ids": village_ids or []},
        reason=clean_reason,
    )
    replan = run_allocator(actor=actor)

    # Hindi RAIN_RESCHEDULED notice per affected farmer (new slot if replanned, else ETA).
    for booking in Booking.objects.filter(pk__in=booking_ids).select_related(
        "farmer", "service_type", "field__village"
    ):
        new_assignment = (
            Assignment.objects.filter(booking=booking, status__in=ACTIVE_STATUSES)
            .order_by("-id")
            .first()
        )
        when = (
            new_assignment.work_period.lower
            if new_assignment
            else (booking.estimated_start or booking.window_start)
        )
        queue_message(
            farmer=booking.farmer,
            phone=booking.farmer.phone,
            template_code="RAIN_RESCHEDULED",
            context={
                "farmer_name": booking.farmer.name,
                "token_no": booking.token_no,
                "date": _format_date(when),
                "time": _format_time(when) if new_assignment else "सूचना द्वारा",
            },
        )
    return {
        "cancelled_assignments": len(booking_ids),
        "booking_ids": sorted(booking_ids),
        "replan": replan,
    }


@transaction.atomic
def decline_booking(booking, *, reason: str = "DECLINED", actor=None) -> Booking:
    """Record farmer/staff decline (e.g. suggested stubble follow-up) as CANCELLED."""
    return cancel_booking(booking, reason=(reason or "DECLINED")[:64], actor=actor)


@transaction.atomic
def create_stubble_followup(
    *,
    farmer,
    field,
    window_start: datetime,
    window_end: datetime,
    source: str = Booking.Source.APP,
    notes: str = "",
    actor=None,
) -> Booking | None:
    """Suggest a STRAW_REAPER booking after a combine job (docs/04 §4.9, F18).

    Creates a REQUESTED (not auto-allocated) booking on the same field and queues the Hindi
    STUBBLE_ADVICE message. Returns ``None`` when no active STRAW_REAPER service exists.
    """
    service = ServiceType.objects.filter(code=ServiceType.Code.STRAW_REAPER, active=True).first()
    if service is None or not service_requirements(service)["schedulable"]:
        return None
    start = _as_datetime(window_start, "window_start")
    end = _as_datetime(window_end, "window_end")
    if end <= start:
        raise ValidationFailed(fields={"window_end": ["Window end must be after start."]})
    hours = _compute_est_hours(service, field.area_acres, None)
    booking = Booking.objects.create(
        farmer=farmer,
        field=field,
        service_type=service,
        crop=None,
        window_start=start,
        window_end=end,
        est_acres=field.area_acres,
        est_hours=hours,
        source=source,
        priority_tier=2,
        status=Booking.Status.REQUESTED,
        queue_ts=timezone.now(),
        notes=notes or "Stubble reaping follow-up suggestion",
        created_by=actor if getattr(actor, "pk", None) else None,
    )
    queue_message(
        farmer=farmer,
        phone=farmer.phone,
        template_code="STUBBLE_ADVICE",
        context={"date": _format_date(start)},
        dedupe_key=f"stubble:{booking.token_no}",
    )
    audit(
        actor,
        "booking",
        booking.pk,
        "STUBBLE_FOLLOWUP",
        after={
            "farmer": farmer.pk,
            "field": field.pk,
            "service": service.code,
            "window_start": start.isoformat(),
            "window_end": end.isoformat(),
        },
    )
    return booking


@transaction.atomic
def requeue_machine_assignments(
    machine,
    *,
    actor=None,
    reason: str = "MACHINE_BREAKDOWN",
    rerun: bool = True,
) -> dict:
    """Breakdown hook (docs/04 §4.9): cancel active assignments touching ``machine``,
    return their bookings to WAITLISTED keeping original ``queue_ts`` and replan.

    Operations cancels any in-progress Job first (same outer transaction); this service
    owns Assignment/Booking transitions so maintenance never writes scheduling tables.
    """
    machine_obj = (
        machine if isinstance(machine, Machine) else Machine.objects.filter(pk=machine).first()
    )
    if machine_obj is None:
        raise NotFound("Machine not found.")
    qs = (
        Assignment.objects.select_for_update()
        .filter(status__in=ACTIVE_STATUSES)
        .filter(Q(machine=machine_obj) | Q(implement=machine_obj))
        .select_related("booking")
        .order_by("id")
    )
    affected = list(qs)
    booking_ids: list[int] = []
    for assignment in affected:
        previous = assignment.status
        assignment.status = Assignment.Status.CANCELLED
        assignment.cancel_reason = (reason or "MACHINE_BREAKDOWN")[:64]
        assignment.save(update_fields=["status", "cancel_reason"])
        Booking.objects.filter(pk=assignment.booking_id).update(
            status=Booking.Status.WAITLISTED,
            estimated_start=None,
            version=F("version") + 1,
        )
        audit(
            actor,
            "assignment",
            assignment.pk,
            "CANCEL",
            before={"status": previous},
            after={"status": "CANCELLED", "cancel_reason": assignment.cancel_reason},
            reason=assignment.cancel_reason,
        )
        booking_ids.append(assignment.booking_id)
    replan = run_allocator(actor=actor) if rerun and booking_ids else None
    return {
        "cancelled_assignments": len(booking_ids),
        "booking_ids": sorted(set(booking_ids)),
        "replan": replan,
    }
