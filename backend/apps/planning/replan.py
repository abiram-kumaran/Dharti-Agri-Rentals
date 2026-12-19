"""F5 Rain-out & Breakdown Re-plan: dry-run propose() then transactional apply().

Rules:
- Never auto-applies.
- Never modifies existing Booking/Assignment/Outbox rows during propose().
- apply() goes through existing scheduling services (cancel_assignment + confirm_assignment)
  so GiST EXCLUDE constraints, row locks, travel checks, and hard-stop rules still enforce.
- Partial failure inside apply() rolls back the entire transaction atomically.
- Never uses reserved HELD/EXPIRED statuses.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from psycopg.types.range import Range

from apps.catalog.models import Machine
from apps.common.audit import audit
from apps.common.errors import BusinessRuleError, NotFound, ValidationFailed
from apps.common.permissions import require_role
from apps.farmers.models import Village
from apps.notifications.services import enqueue
from apps.planning.models import Disruption, ReplanProposal
from apps.scheduling import services as scheduling_services
from apps.scheduling.allocator import ZONE, BusyJob, PlanContext, candidate_slots
from apps.scheduling.models import Assignment, Booking


def _as_dt(value, field: str) -> datetime:
    if isinstance(value, datetime):
        dt = value
    else:
        dt = parse_datetime(str(value or ""))
        if dt is None:
            raise ValidationFailed(fields={field: ["Enter a valid ISO-8601 datetime."]})
    return timezone.make_aware(dt) if timezone.is_naive(dt) else dt


def _fmt_date(dt: datetime | None) -> str:
    return dt.astimezone(ZONE).strftime("%d-%m-%Y") if dt else "जल्द सूचित करेंगे"


def _fmt_time(dt: datetime | None) -> str:
    return dt.astimezone(ZONE).strftime("%I:%M %p").lstrip("0") if dt else "सूचना द्वारा"


@transaction.atomic
def propose(
    *,
    disruption_type: str,
    window_start,
    window_end,
    reason: str,
    village_id: int | None = None,
    machine_id: int | None = None,
    actor=None,
) -> ReplanProposal:
    """Create a DRAFT Disruption and dry-run ReplanProposal diff (zero booking mutations)."""
    require_role(actor, "OWNER", "MANAGER")
    dtype = (disruption_type or "").upper()
    if dtype not in Disruption.Type.values:
        raise ValidationFailed(fields={"disruption_type": ["Must be RAIN or BREAKDOWN."]})
    clean_reason = (reason or "").strip()
    if len(clean_reason) < 3:
        raise ValidationFailed(fields={"reason": ["Provide a short reason (min 3 characters)."]})
    ws = _as_dt(window_start, "window_start")
    we = _as_dt(window_end, "window_end")
    if we <= ws:
        raise ValidationFailed(fields={"window_end": ["End must be after start."]})
    if not village_id and not machine_id:
        raise ValidationFailed(
            fields={"scope": ["Specify either village_id (RAIN) or machine_id (BREAKDOWN)."]}
        )

    village = None
    if village_id:
        village = Village.objects.filter(pk=village_id).first()
        if village is None:
            raise NotFound("Village not found.")
    machine = None
    if machine_id:
        machine = Machine.objects.filter(pk=machine_id).first()
        if machine is None:
            raise NotFound("Machine not found.")

    disruption = Disruption.objects.create(
        disruption_type=dtype,
        village=village,
        machine=machine,
        window_start=ws,
        window_end=we,
        reason=clean_reason,
        status=Disruption.Status.DRAFT,
        created_by=actor if getattr(actor, "pk", None) else None,
    )

    qs = (
        Assignment.objects.filter(
            status=Assignment.Status.CONFIRMED,
            work_period__overlap=Range(ws, we, "[)"),
        )
        .select_related(
            "booking__farmer",
            "booking__field__village",
            "booking__service_type",
            "machine",
            "implement",
            "operator",
        )
        .order_by(
            "booking__priority_tier",
            "booking__queue_ts",
            "booking__field__village__name",
            "booking__token_no",
        )
    )
    if village:
        qs = qs.filter(booking__field__village=village)
    if machine:
        qs = qs.filter(machine=machine) | qs.filter(implement=machine)

    affected = [a for a in qs.distinct() if a.booking.status != Booking.Status.IN_PROGRESS]
    diff: list[dict] = []
    # Reuse the real allocator PlanContext and reserve proposed slots in memory so
    # multiple affected bookings don't collide in the dry-run proposal.
    search_from = max(we, timezone.now())
    search_to = search_from + timedelta(days=7)
    ctx = PlanContext.load(search_from, search_to, not_before=search_from)
    proposed_count = 0
    waitlist_count = 0

    for a in affected:
        duration = a.work_period.upper - a.work_period.lower
        slots = candidate_slots(
            ctx,
            service=a.booking.service_type,
            village=a.booking.field.village,
            window_start=search_from,
            window_end=search_to,
            duration=duration,
            limit=3,
        )
        chosen = slots[0] if slots else None
        if chosen is not None:
            busy = BusyJob(
                work_start=chosen.start,
                work_end=chosen.end,
                village=a.booking.field.village,
            )
            if chosen.machine:
                ctx.jobs_by_machine.setdefault(chosen.machine.pk, []).append(busy)
            if chosen.implement:
                ctx.jobs_by_implement.setdefault(chosen.implement.pk, []).append(busy)
            if chosen.operator:
                ctx.jobs_by_operator.setdefault(chosen.operator.pk, []).append(busy)

        before_slot = {
            "assignment_id": a.pk,
            "machine_id": a.machine_id,
            "machine_code": a.machine.asset_code if a.machine else None,
            "implement_id": a.implement_id,
            "operator_id": a.operator_id,
            "operator_name": a.operator.name if a.operator else None,
            "start": a.work_period.lower.isoformat(),
            "end": a.work_period.upper.isoformat(),
        }
        if chosen is not None:
            proposed_count += 1
            after_slot = {
                "action": "RESCHEDULE",
                "machine_id": chosen.machine.pk,
                "machine_code": chosen.machine.asset_code,
                "implement_id": chosen.implement.pk if chosen.implement else None,
                "operator_id": chosen.operator.pk if chosen.operator else None,
                "operator_name": chosen.operator.name if chosen.operator else None,
                "start": chosen.start.isoformat(),
                "end": chosen.end.isoformat(),
            }
        else:
            waitlist_count += 1
            after_slot = {
                "action": "WAITLIST",
                "machine_id": None,
                "implement_id": None,
                "operator_id": None,
                "start": None,
                "end": None,
            }

        diff.append(
            {
                "token_no": a.booking.token_no,
                "first_name": (a.booking.farmer.name or "").split(" ")[0],
                "village": a.booking.field.village.name,
                "service_code": a.booking.service_type.code,
                "service_name": a.booking.service_type.name,
                "queue_ts": a.booking.queue_ts.isoformat(),
                "before": before_slot,
                "after": after_slot,
            }
        )

    proposal = ReplanProposal.objects.create(
        disruption=disruption,
        diff=diff,
        summary={
            "affected_count": len(diff),
            "rescheduled_count": proposed_count,
            "waitlisted_count": waitlist_count,
            "dry_run": True,
        },
        status=ReplanProposal.Status.PROPOSED,
        created_by=actor if getattr(actor, "pk", None) else None,
    )
    return proposal


@transaction.atomic
def apply(proposal_id: int, *, actor=None) -> ReplanProposal:
    """Atomically apply a ReplanProposal via existing scheduling services (all-or-nothing)."""
    require_role(actor, "OWNER", "MANAGER")
    proposal = (
        ReplanProposal.objects.select_for_update()
        .select_related("disruption")
        .filter(pk=proposal_id)
        .first()
    )
    if proposal is None:
        raise NotFound("Re-plan proposal not found.")
    if proposal.status != ReplanProposal.Status.PROPOSED:
        raise BusinessRuleError("PROPOSAL_NOT_PENDING", f"Proposal is already {proposal.status}.")

    disruption = proposal.disruption
    cancel_reason = "WEATHER" if disruption.disruption_type == Disruption.Type.RAIN else "BREAKDOWN"

    applied_count = 0
    waitlisted_count = 0

    for item in proposal.diff:
        before = item["before"]
        after = item["after"]
        assignment = (
            Assignment.objects.select_for_update()
            .select_related("booking__farmer", "booking__service_type", "booking__field__village")
            .filter(pk=before["assignment_id"])
            .first()
        )
        if assignment is None or assignment.status != Assignment.Status.CONFIRMED:
            raise BusinessRuleError(
                "STALE_PROPOSAL",
                f"Assignment #{before['assignment_id']} changed since proposal; "
                "generate a new proposal.",
            )
        booking = assignment.booking
        # Cancel old assignment without auto-reallocating (preserving queue_ts!).
        scheduling_services.cancel_assignment(
            assignment, reason=cancel_reason, actor=actor, rerun=False
        )

        new_start_dt: datetime | None = None
        if after["action"] == "RESCHEDULE":
            new_start_dt = _as_dt(after["start"], "start")
            new_end_dt = _as_dt(after["end"], "end")
            # Keep queue_ts unchanged; only ensure window covers the new slot.
            if new_end_dt > booking.window_end or new_start_dt < booking.window_start:
                booking.window_start = min(booking.window_start, new_start_dt)
                booking.window_end = max(booking.window_end, new_end_dt)
                booking.save(update_fields=["window_start", "window_end"])
            # Goes through confirm_assignment -> locks + GiST EXCLUDE constraints still enforce!
            scheduling_services.confirm_assignment(
                booking=booking,
                machine=after["machine_id"],
                implement=after.get("implement_id"),
                operator=after["operator_id"],
                work_start=new_start_dt,
                work_end=new_end_dt,
                actor=actor,
            )
            applied_count += 1
        else:
            waitlisted_count += 1

        enqueue(
            "REPLAN_APPLIED",
            farmer=booking.farmer,
            payload={
                "farmer_name": booking.farmer.name,
                "reason": disruption.reason,
                "token_no": booking.token_no,
                "service_name": booking.service_type.name_hi or booking.service_type.name,
                "date": _fmt_date(new_start_dt),
                "time": _fmt_time(new_start_dt) if new_start_dt else "सूचना द्वारा",
            },
            dedupe_key=f"replan:{proposal.pk}:{booking.token_no}",
            phone=booking.farmer.phone,
        )

    proposal.status = ReplanProposal.Status.APPLIED
    proposal.applied_by = actor if getattr(actor, "pk", None) else None
    proposal.applied_at = timezone.now()
    proposal.summary = {
        **proposal.summary,
        "dry_run": False,
        "applied_rescheduled": applied_count,
        "applied_waitlisted": waitlisted_count,
    }
    proposal.save(update_fields=["status", "applied_by", "applied_at", "summary"])

    disruption.status = Disruption.Status.APPLIED
    disruption.save(update_fields=["status"])

    audit(
        actor,
        "replan_proposal",
        proposal.pk,
        "REPLAN_APPLY",
        after={
            "disruption_id": disruption.pk,
            "rescheduled": applied_count,
            "waitlisted": waitlisted_count,
        },
        reason=disruption.reason,
    )
    return proposal
