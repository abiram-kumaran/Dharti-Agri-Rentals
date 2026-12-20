"""Read side for scheduling: bookings, intake, queue, override log, schedule board."""

from __future__ import annotations

from datetime import datetime

from apps.catalog.models import OperatorUnavailability
from apps.scheduling.allocator import ACTIVE_STATUSES, ZONE
from apps.scheduling.models import Assignment, Booking, IntakeRequest, PriorityOverride
from django.db.models import Count, Q

WAITING_STATUSES = [Booking.Status.REQUESTED, Booking.Status.WAITLISTED]
QUEUE_STATUSES = [
    Booking.Status.REQUESTED,
    Booking.Status.WAITLISTED,
    Booking.Status.CONFIRMED,
]


def get_booking(token_no) -> Booking | None:
    return (
        Booking.objects.select_related(
            "farmer__village", "field__village", "service_type", "group", "parent"
        )
        .filter(token_no=token_no)
        .first()
    )


def list_bookings(
    *,
    status: str | None = None,
    service: str | None = None,
    farmer_id: int | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
):
    qs = Booking.objects.select_related(
        "farmer__village", "field__village", "service_type", "group", "parent"
    ).all()
    if status:
        qs = qs.filter(status=status)
    if service:
        qs = qs.filter(service_type__code=service)
    if farmer_id:
        qs = qs.filter(farmer_id=farmer_id)
    if date_from:
        qs = qs.filter(window_end__gte=date_from)
    if date_to:
        qs = qs.filter(window_start__lte=date_to)
    return qs.order_by("-created_at", "-token_no")


def get_intake(pk) -> IntakeRequest | None:
    return IntakeRequest.objects.select_related("booking", "handled_by").filter(pk=pk).first()


def list_intake(*, status: str | None = None):
    qs = IntakeRequest.objects.select_related("booking", "handled_by").all()
    if status:
        qs = qs.filter(status=status)
    return qs.order_by("-received_at", "-id")


def active_assignments_for_booking(booking) -> list[Assignment]:
    return list(
        Assignment.objects.filter(booking=booking, status__in=ACTIVE_STATUSES).select_related(
            "machine", "implement", "operator"
        )
    )


def get_assignment(pk) -> Assignment | None:
    return (
        Assignment.objects.select_related(
            "booking__farmer",
            "booking__field__village",
            "booking__service_type",
            "machine",
            "implement",
            "operator",
        )
        .filter(pk=pk)
        .first()
    )


def overlapping_assignments(*, machine=None, implement=None, operator=None, blocked_range):
    """Active assignments conflicting with any of the bundle resources' blocked period."""
    condition = Q()
    if machine is not None:
        condition |= Q(machine=machine)
    if implement is not None:
        condition |= Q(implement=implement)
    if operator is not None:
        condition |= Q(operator=operator)
    if not condition:
        return Assignment.objects.none()
    return Assignment.objects.filter(
        condition, status__in=ACTIVE_STATUSES, blocked_period__overlap=blocked_range
    )


def queue(service: str | None = None, limit: int | None = None) -> list[dict]:
    """Public fair queue: (priority_tier, queue_ts, village, token). No phone/full name."""
    qs = (
        Booking.objects.filter(status__in=QUEUE_STATUSES)
        .annotate(child_count=Count("children"))
        .filter(child_count=0)
        .select_related("farmer", "field__village", "service_type", "group")
    )
    if service:
        qs = qs.filter(service_type__code=service.upper())
    qs = qs.order_by("priority_tier", "queue_ts", "field__village__name", "token_no")
    if limit:
        qs = qs[:limit]
    rows = list(qs)
    out: list[dict] = []
    wait_rank = 0
    for idx, b in enumerate(rows, start=1):
        waitlist_position = None
        if b.status in WAITING_STATUSES:
            wait_rank += 1
            waitlist_position = wait_rank
        out.append(
            {
                "token_no": b.token_no,
                "first_name": (b.farmer.name or "").split(" ")[0],
                "village": b.field.village.name,
                "service": {"code": b.service_type.code, "name": b.service_type.name},
                "position": idx,
                "waitlist_position": waitlist_position,
                "status": b.status,
                "estimated_start": b.estimated_start.isoformat() if b.estimated_start else None,
                "priority_tier": b.priority_tier,
                "window_start": b.window_start.isoformat(),
                "window_end": b.window_end.isoformat(),
                "window_start_local": b.window_start.astimezone(ZONE).isoformat(),
                "window_end_local": b.window_end.astimezone(ZONE).isoformat(),
            }
        )
    return out


def waitlist_position(booking: Booking) -> int:
    """1-based position of a waiting booking among waiting rows of its own service."""
    if booking.status not in WAITING_STATUSES:
        return 0
    ordered = list(
        Booking.objects.filter(service_type_id=booking.service_type_id, status__in=WAITING_STATUSES)
        .annotate(child_count=Count("children"))
        .filter(child_count=0)
        .order_by("priority_tier", "queue_ts", "field__village__name", "token_no")
        .values_list("token_no", flat=True)
    )
    try:
        return ordered.index(booking.token_no) + 1
    except ValueError:
        return 0


def queue_log(limit: int = 50) -> list[dict]:
    rows = PriorityOverride.objects.select_related(
        "booking__farmer", "booking__field__village", "booking__service_type", "approved_by"
    ).order_by("-at", "-id")[:limit]
    return [
        {
            "at": r.at.isoformat(),
            "token_no": r.booking.token_no,
            "first_name": (r.booking.farmer.name or "").split(" ")[0],
            "village": r.booking.field.village.name,
            "service": r.booking.service_type.code,
            "from_tier": r.from_tier,
            "to_tier": r.to_tier,
            "reason": r.reason,
            "approved_by": r.approved_by.name if r.approved_by else None,
        }
        for r in rows
    ]


def schedule_board(
    *,
    from_dt: datetime,
    to_dt: datetime,
    machine_id: int | None = None,
    operator_id: int | None = None,
) -> dict:
    qs = (
        Assignment.objects.filter(status__in=ACTIVE_STATUSES)
        .filter(blocked_period__overlap=(from_dt, to_dt))
        .select_related(
            "booking__farmer",
            "booking__field__village",
            "booking__service_type",
            "machine",
            "implement",
            "operator",
        )
        .order_by("work_period")
    )
    if machine_id:
        qs = qs.filter(Q(machine_id=machine_id) | Q(implement_id=machine_id))
    if operator_id:
        qs = qs.filter(operator_id=operator_id)
    assignments = [
        {
            "id": a.pk,
            "token_no": a.booking.token_no,
            "status": a.status,
            "farmer": a.booking.farmer.name,
            "village": a.booking.field.village.name,
            "service": {
                "code": a.booking.service_type.code,
                "name": a.booking.service_type.name,
            },
            "machine": (
                {"id": a.machine.pk, "asset_code": a.machine.asset_code} if a.machine else None
            ),
            "implement": (
                {"id": a.implement.pk, "asset_code": a.implement.asset_code}
                if a.implement
                else None
            ),
            "operator": ({"id": a.operator.pk, "name": a.operator.name} if a.operator else None),
            "work_start": a.work_period.lower.isoformat(),
            "work_end": a.work_period.upper.isoformat(),
            "blocked_start": a.blocked_period.lower.isoformat(),
            "blocked_end": a.blocked_period.upper.isoformat(),
            "travel_time_minutes": int(
                (
                    (a.blocked_period.upper - a.work_period.upper).total_seconds()
                    + (a.work_period.lower - a.blocked_period.lower).total_seconds()
                )
                / 60
            ),
            "cancel_reason": a.cancel_reason,
        }
        for a in qs
    ]
    leave_qs = OperatorUnavailability.objects.filter(
        period__overlap=(from_dt, to_dt)
    ).select_related("operator")
    if operator_id:
        leave_qs = leave_qs.filter(operator_id=operator_id)
    unavailability = [
        {
            "operator": {"id": u.operator_id, "name": u.operator.name},
            "start": u.period.lower.isoformat(),
            "end": u.period.upper.isoformat(),
            "reason": u.reason,
        }
        for u in leave_qs.order_by("period")
    ]
    return {
        "from": from_dt.isoformat(),
        "to": to_dt.isoformat(),
        "assignments": assignments,
        "unavailability": unavailability,
    }
