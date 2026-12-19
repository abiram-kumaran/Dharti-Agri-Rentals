"""Maintenance services: engine-hour service records, breakdowns, spare parts (docs/04 §4.9).

All cross-app writes go through the owning app's services:
  * machine status / last_service_hours are catalog/maintenance master data (allowed here),
  * assignment/booking re-queue is ``scheduling.services.requeue_machine_assignments``,
  * an interrupted job is cancelled via ``operations.services.cancel_job_for_breakdown``,
  * notifications are queued with ``notifications.services.enqueue`` inside the transaction.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from apps.accounts.models import Role, User
from apps.catalog.models import Machine
from apps.common.audit import audit
from apps.common.errors import BusinessRuleError, NotFound, ValidationFailed
from apps.common.money import quantize_money, to_decimal
from apps.maintenance.models import (
    Breakdown,
    PartUsage,
    ServiceRecord,
    SparePart,
    SubsidyClaim,
)
from apps.notifications.services import enqueue
from apps.scheduling import selectors as scheduling_selectors
from apps.scheduling import services as scheduling_services
from apps.scheduling.allocator import ZONE
from django.db import IntegrityError, transaction
from django.db.models import F
from django.utils import timezone

_UNSET = object()


# --------------------------------------------------------------------------- helpers


def _as_datetime(value, field: str = "reported_at") -> datetime:
    if isinstance(value, datetime):
        dt = value
    else:
        from django.utils.dateparse import parse_datetime

        dt = parse_datetime(str(value)) if value not in (None, "") else None
        if dt is None:
            raise ValidationFailed(fields={field: ["Enter a valid ISO-8601 datetime."]})
    return timezone.make_aware(dt) if timezone.is_naive(dt) else dt


def _as_date(value, field: str) -> date:
    if isinstance(value, datetime):
        return value.astimezone(ZONE).date()
    if isinstance(value, date):
        return value
    from django.utils.dateparse import parse_date

    parsed = parse_date(str(value)) if value not in (None, "") else None
    if parsed is None:
        raise ValidationFailed(fields={field: ["Enter a valid date (YYYY-MM-DD)."]})
    return parsed


def _resolve_machine(machine, field: str = "machine") -> Machine:
    if isinstance(machine, Machine):
        return machine
    obj = Machine.objects.filter(pk=machine).first()
    if obj is None:
        raise ValidationFailed(fields={field: ["Unknown machine."]})
    return obj


def _resolve_part(part, field: str = "required_part") -> SparePart | None:
    if part is None or part == "":
        return None
    if isinstance(part, SparePart):
        return part
    obj = SparePart.objects.filter(pk=part).first()
    if obj is None:
        raise ValidationFailed(fields={field: ["Unknown spare part."]})
    return obj


def _resolve_user(user, field: str = "mechanic") -> User | None:
    if user is None or user == "":
        return None
    if isinstance(user, User):
        return user
    obj = User.objects.filter(pk=user).first()
    if obj is None:
        raise ValidationFailed(fields={field: ["Unknown user."]})
    return obj


def _format_date(dt: datetime | None) -> str:
    return dt.astimezone(ZONE).strftime("%d-%m-%Y") if dt else "जल्द"


def _alert_recipient(actor) -> User | None:
    """Mechanic alert recipient: reporting mechanic, else first active mechanic/staff."""
    role = getattr(actor, "role", None)
    if role == Role.MECHANIC:
        return actor
    mechanic = User.objects.filter(role=Role.MECHANIC, is_active=True).order_by("id").first()
    if mechanic is not None:
        return mechanic
    if actor is not None and getattr(actor, "pk", None):
        return actor
    return (
        User.objects.filter(role__in=[Role.MANAGER, Role.OWNER], is_active=True)
        .order_by("id")
        .first()
    )


def _booking_eta(booking) -> datetime | None:
    """New ETA for a re-queued booking: confirmed slot start, else waitlist ETA/window."""
    active = scheduling_selectors.active_assignments_for_booking(booking)
    if active:
        return active[0].work_period.lower
    if booking.estimated_start is not None:
        return booking.estimated_start
    return booking.window_start


# --------------------------------------------------------------------------- service records


@transaction.atomic
def record_service(
    machine,
    *,
    kind,
    done_at_hours,
    done_on,
    cost,
    notes: str = "",
    mechanic=None,
    actor=None,
) -> ServiceRecord:
    """Log a service/repair; a SCHEDULED service advances ``Machine.last_service_hours``."""
    if kind not in ServiceRecord.Kind.values:
        raise ValidationFailed(fields={"kind": ["Invalid service kind."]})
    machine_pk = getattr(machine, "pk", machine)
    machine_obj = Machine.objects.select_for_update().filter(pk=machine_pk).first()
    if machine_obj is None:
        raise ValidationFailed(fields={"machine_id": ["Unknown machine."]})
    hours = to_decimal(done_at_hours)
    if hours < 0:
        raise ValidationFailed(fields={"done_at_hours": ["Hours cannot be negative."]})
    cost_dec = quantize_money(to_decimal(cost))
    if cost_dec < 0:
        raise ValidationFailed(fields={"cost": ["Cost cannot be negative."]})
    done_day = _as_date(done_on, "done_on")
    mechanic_obj = _resolve_user(mechanic if mechanic is not None else actor, "mechanic_id")
    record = ServiceRecord.objects.create(
        machine=machine_obj,
        kind=kind,
        done_at_hours=hours,
        done_on=done_day,
        cost=cost_dec,
        notes=(notes or "").strip(),
        mechanic=mechanic_obj,
    )
    before_last = machine_obj.last_service_hours
    if kind == ServiceRecord.Kind.SCHEDULED and hours > machine_obj.last_service_hours:
        machine_obj.last_service_hours = hours
        machine_obj.save(update_fields=["last_service_hours"])
    audit(
        actor,
        "service_record",
        record.pk,
        "CREATE",
        before={"last_service_hours": str(before_last)},
        after={
            "machine": machine_obj.asset_code,
            "kind": kind,
            "done_at_hours": str(hours),
            "cost": str(cost_dec),
            "last_service_hours": str(machine_obj.last_service_hours),
        },
    )
    record._machine = machine_obj  # type: ignore[attr-defined]
    return record


# --------------------------------------------------------------------------- breakdowns


def _lock_breakdown(breakdown) -> Breakdown:
    pk = getattr(breakdown, "pk", breakdown)
    obj = Breakdown.objects.select_for_update().filter(pk=pk).first()
    if obj is None:
        raise NotFound("Breakdown not found.")
    return obj


@transaction.atomic
def report_breakdown(
    machine,
    description,
    *,
    actor=None,
    job=None,
    required_part=None,
    reported_at=None,
) -> Breakdown:
    """Report a breakdown in ONE transaction (docs/04 §4.9).

    Creates the Breakdown (PART_WAITING when the required part has zero stock), puts the
    machine OUT_OF_SERVICE, cancels an in-progress job (operations service), re-queues all
    active assignments via the scheduling service (keeping ``queue_ts``) and re-runs the
    allocator, then queues ``MECHANIC_ALERT`` and one ``BREAKDOWN_DELAY`` per affected farmer.
    """
    machine_pk = getattr(machine, "pk", machine)
    machine_obj = Machine.objects.select_for_update().filter(pk=machine_pk).first()
    if machine_obj is None:
        raise ValidationFailed(fields={"machine_id": ["Unknown machine."]})
    if machine_obj.status == Machine.Status.RETIRED:
        raise BusinessRuleError("MACHINE_RETIRED", f"{machine_obj.asset_code} is retired.")
    active = Breakdown.objects.filter(machine=machine_obj).exclude(status=Breakdown.Status.RESOLVED)
    if active.exists():
        raise BusinessRuleError(
            "BREAKDOWN_ALREADY_OPEN",
            f"{machine_obj.asset_code} already has an open breakdown.",
        )
    clean_description = (description or "").strip()
    if not clean_description:
        raise ValidationFailed(fields={"description": ["Describe the breakdown."]})

    job_obj = None
    if job is not None:
        from apps.operations.models import Job

        job_obj = (
            Job.objects.select_related("assignment").filter(pk=getattr(job, "pk", job)).first()
        )
        if job_obj is None:
            raise ValidationFailed(fields={"job_id": ["Unknown job."]})
        assignment = job_obj.assignment
        if machine_obj.pk not in (assignment.machine_id, assignment.implement_id):
            raise ValidationFailed(
                fields={"job_id": ["This job does not use the selected machine."]}
            )
    part_obj = _resolve_part(required_part)
    when = _as_datetime(reported_at or timezone.now(), "reported_at")
    if actor is None:
        raise ValidationFailed(fields={"reported_by": ["Authentication is required."]})
    status = Breakdown.Status.OPEN
    if part_obj is not None and part_obj.qty_on_hand <= 0:
        status = Breakdown.Status.PART_WAITING
    breakdown = Breakdown.objects.create(
        machine=machine_obj,
        job=job_obj,
        reported_by=actor,
        reported_at=when,
        description=clean_description,
        required_part=part_obj,
        status=status,
    )
    before_status = machine_obj.status
    if machine_obj.status == Machine.Status.AVAILABLE:
        machine_obj.status = Machine.Status.OUT_OF_SERVICE
        machine_obj.save(update_fields=["status"])
    audit(
        actor,
        "breakdown",
        breakdown.pk,
        "REPORT",
        before={"machine_status": before_status},
        after={
            "machine": machine_obj.asset_code,
            "machine_status": machine_obj.status,
            "status": status,
            "description": clean_description,
            "required_part": part_obj.part_no if part_obj else None,
        },
    )

    # Interrupted in-progress jobs are cancelled through the operations service.
    from apps.operations import selectors as operations_selectors
    from apps.operations import services as operations_services

    cancelled_jobs: list[int] = []
    for active_job in operations_selectors.in_progress_jobs_for_machine(machine_obj):
        operations_services.cancel_job_for_breakdown(
            job=active_job,
            actor=actor,
            note=f"Interrupted by breakdown of {machine_obj.asset_code}: {clean_description}",
        )
        cancelled_jobs.append(active_job.pk)
    if job_obj is not None and job_obj.pk not in cancelled_jobs:
        job_obj.refresh_from_db()
        if job_obj.status == "STARTED":
            operations_services.cancel_job_for_breakdown(
                job=job_obj,
                actor=actor,
                note=f"Interrupted by breakdown of {machine_obj.asset_code}: {clean_description}",
            )
            cancelled_jobs.append(job_obj.pk)

    # Scheduling owns assignment/booking transitions + allocator rerun.
    replan = scheduling_services.requeue_machine_assignments(
        machine_obj, actor=actor, reason="MACHINE_BREAKDOWN"
    )
    booking_ids = replan["booking_ids"]

    # Affected farmers get a delay message with the new ETA.
    from apps.scheduling.models import Booking

    affected_rows: list[dict] = []
    if booking_ids:
        bookings = (
            Booking.objects.select_related("farmer").filter(pk__in=booking_ids).order_by("token_no")
        )
        for booking in bookings:
            eta = _booking_eta(booking)
            active = scheduling_selectors.active_assignments_for_booking(booking)
            date_text = _format_date(eta)
            enqueue(
                "BREAKDOWN_DELAY",
                farmer=booking.farmer,
                payload={
                    "farmer_name": booking.farmer.name,
                    "token_no": booking.token_no,
                    "date": date_text,
                },
                dedupe_key=f"breakdown-delay:{breakdown.pk}:{booking.token_no}",
                phone=booking.farmer.phone,
            )
            affected_rows.append(
                {
                    "booking_id": booking.token_no,
                    "farmer_id": booking.farmer_id,
                    "status": booking.status,
                    "estimated_start": (
                        booking.estimated_start.isoformat() if booking.estimated_start else None
                    ),
                    "new_assignment_id": active[0].pk if active else None,
                    "new_machine": active[0].machine.asset_code
                    if active and active[0].machine
                    else None,
                    "eta_date": date_text,
                }
            )

    village = machine_obj.home_village.name if machine_obj.home_village_id else "—"
    recipient = _alert_recipient(actor)
    if recipient is not None:
        enqueue(
            "MECHANIC_ALERT",
            farmer=None,
            payload={
                "machine": machine_obj.asset_code,
                "description": clean_description,
                "village": village,
            },
            dedupe_key=f"mechanic-alert:breakdown:{breakdown.pk}",
            phone=recipient.phone,
        )

    breakdown._affected = affected_rows  # type: ignore[attr-defined]
    breakdown._cancelled_jobs = cancelled_jobs  # type: ignore[attr-defined]
    breakdown._replan = replan  # type: ignore[attr-defined]
    return breakdown


@transaction.atomic
def resolve_breakdown(breakdown, *, note: str = "", actor=None) -> Breakdown:
    """Mark a breakdown RESOLVED, put the machine back AVAILABLE and re-run the allocator."""
    obj = _lock_breakdown(breakdown)
    if obj.status == Breakdown.Status.RESOLVED:
        return obj
    machine = Machine.objects.select_for_update().filter(pk=obj.machine_id).first()
    if machine is None:
        raise NotFound("Machine not found.")
    before = {"status": obj.status, "machine_status": machine.status}
    obj.status = Breakdown.Status.RESOLVED
    obj.resolved_at = timezone.now()
    obj.save(update_fields=["status", "resolved_at"])
    if machine.status == Machine.Status.OUT_OF_SERVICE:
        machine.status = Machine.Status.AVAILABLE
        machine.save(update_fields=["status"])
    audit(
        actor,
        "breakdown",
        obj.pk,
        "RESOLVE",
        before=before,
        after={
            "status": obj.status,
            "machine_status": machine.status,
            "resolved_at": obj.resolved_at.isoformat(),
        },
        reason=(note or "").strip(),
    )
    replan = scheduling_services.run_allocator(actor=actor)
    obj._replan = replan  # type: ignore[attr-defined]
    obj._machine = machine  # type: ignore[attr-defined]
    return obj


@transaction.atomic
def update_breakdown(
    breakdown,
    *,
    status=None,
    description=None,
    required_part=_UNSET,
    note: str = "",
    actor=None,
) -> Breakdown:
    """PATCH a breakdown: progress status, description/part, or RESOLVED (via resolve flow)."""
    obj = _lock_breakdown(breakdown)
    if status is not None and status not in Breakdown.Status.values:
        raise ValidationFailed(fields={"status": ["Invalid breakdown status."]})
    if obj.status == Breakdown.Status.RESOLVED:
        if status in (None, Breakdown.Status.RESOLVED):
            return obj
        raise BusinessRuleError(
            "BREAKDOWN_ALREADY_RESOLVED", "Resolved breakdowns cannot be re-opened."
        )
    changes: dict = {}
    if description is not None:
        clean = (description or "").strip()
        if not clean:
            raise ValidationFailed(fields={"description": ["Describe the breakdown."]})
        changes["description"] = clean
    if required_part is not _UNSET:
        part_obj = _resolve_part(required_part)
        changes["required_part"] = part_obj
    if changes:
        for field, value in changes.items():
            setattr(obj, field, value)
        obj.save(update_fields=list(changes))
        audit(
            actor,
            "breakdown",
            obj.pk,
            "UPDATE",
            before={},
            after={k: (v.part_no if isinstance(v, SparePart) else v) for k, v in changes.items()},
        )
    if status == Breakdown.Status.RESOLVED:
        return resolve_breakdown(obj.pk, note=note, actor=actor)
    if status is not None and status != obj.status:
        before = obj.status
        obj.status = status
        obj.save(update_fields=["status"])
        audit(
            actor,
            "breakdown",
            obj.pk,
            "UPDATE",
            before={"status": before},
            after={"status": obj.status},
            reason=(note or "").strip(),
        )
    return obj


# --------------------------------------------------------------------------- parts


@transaction.atomic
def create_part(
    *,
    name,
    part_no,
    qty_on_hand: int = 0,
    reorder_level: int = 0,
    unit_cost=None,
    actor=None,
) -> SparePart:
    clean_name = (name or "").strip()
    clean_no = (part_no or "").strip()
    if not clean_name:
        raise ValidationFailed(fields={"name": ["Part name is required."]})
    if not clean_no:
        raise ValidationFailed(fields={"part_no": ["Part number is required."]})
    try:
        qty = int(qty_on_hand)
        reorder = int(reorder_level)
    except (TypeError, ValueError):
        raise ValidationFailed(
            fields={
                "qty_on_hand": ["Enter a whole number."],
                "reorder_level": ["Enter a whole number."],
            }
        ) from None
    if qty < 0:
        raise ValidationFailed(fields={"qty_on_hand": ["Stock cannot be negative."]})
    if reorder < 0:
        raise ValidationFailed(fields={"reorder_level": ["Reorder level cannot be negative."]})
    cost = None
    if unit_cost is not None and unit_cost != "":
        cost = quantize_money(to_decimal(unit_cost))
        if cost < 0:
            raise ValidationFailed(fields={"unit_cost": ["Cost cannot be negative."]})
    if SparePart.objects.filter(part_no=clean_no).exists():
        raise ValidationFailed(fields={"part_no": ["A part with this number already exists."]})
    try:
        with transaction.atomic():
            part = SparePart.objects.create(
                name=clean_name,
                part_no=clean_no,
                qty_on_hand=qty,
                reorder_level=reorder,
                unit_cost=cost,
            )
    except IntegrityError:
        raise ValidationFailed(
            fields={"part_no": ["A part with this number already exists."]}
        ) from None
    audit(
        actor,
        "spare_part",
        part.pk,
        "CREATE",
        after={
            "name": clean_name,
            "part_no": clean_no,
            "qty_on_hand": qty,
            "reorder_level": reorder,
        },
    )
    return part


@transaction.atomic
def update_part(
    part,
    *,
    name=None,
    part_no=None,
    qty_on_hand=None,
    reorder_level=None,
    unit_cost=_UNSET,
    actor=None,
) -> SparePart:
    pk = getattr(part, "pk", part)
    obj = SparePart.objects.select_for_update().filter(pk=pk).first()
    if obj is None:
        raise NotFound("Spare part not found.")
    changes: dict = {}
    if name is not None:
        clean_name = name.strip()
        if not clean_name:
            raise ValidationFailed(fields={"name": ["Part name is required."]})
        changes["name"] = clean_name
    if part_no is not None:
        clean_no = part_no.strip()
        if not clean_no:
            raise ValidationFailed(fields={"part_no": ["Part number is required."]})
        if SparePart.objects.filter(part_no=clean_no).exclude(pk=obj.pk).exists():
            raise ValidationFailed(fields={"part_no": ["A part with this number already exists."]})
        changes["part_no"] = clean_no
    if qty_on_hand is not None:
        try:
            qty = int(qty_on_hand)
        except (TypeError, ValueError):
            raise ValidationFailed(fields={"qty_on_hand": ["Enter a whole number."]}) from None
        if qty < 0:
            raise ValidationFailed(fields={"qty_on_hand": ["Stock cannot be negative."]})
        changes["qty_on_hand"] = qty
    if reorder_level is not None:
        try:
            reorder = int(reorder_level)
        except (TypeError, ValueError):
            raise ValidationFailed(fields={"reorder_level": ["Enter a whole number."]}) from None
        if reorder < 0:
            raise ValidationFailed(fields={"reorder_level": ["Reorder level cannot be negative."]})
        changes["reorder_level"] = reorder
    if unit_cost is not _UNSET:
        if unit_cost is None or unit_cost == "":
            changes["unit_cost"] = None
        else:
            cost = quantize_money(to_decimal(unit_cost))
            if cost < 0:
                raise ValidationFailed(fields={"unit_cost": ["Cost cannot be negative."]})
            changes["unit_cost"] = cost
    if not changes:
        return obj
    before = {
        k: (
            str(getattr(obj, k))
            if k in {"unit_cost"} and getattr(obj, k) is not None
            else getattr(obj, k)
        )
        for k in changes
    }
    for field, value in changes.items():
        setattr(obj, field, value)
    try:
        obj.save(update_fields=list(changes))
    except IntegrityError:
        raise ValidationFailed(
            fields={"part_no": ["A part with this number already exists."]}
        ) from None
    audit(
        actor,
        "spare_part",
        obj.pk,
        "UPDATE",
        before=before,
        after={k: (str(v) if isinstance(v, Decimal) else v) for k, v in changes.items()},
    )
    return obj


@transaction.atomic
def delete_part(part, *, actor=None) -> None:
    pk = getattr(part, "pk", part)
    obj = SparePart.objects.select_for_update().filter(pk=pk).first()
    if obj is None:
        raise NotFound("Spare part not found.")
    if (
        PartUsage.objects.filter(part=obj).exists()
        or Breakdown.objects.filter(required_part=obj).exists()
    ):
        raise BusinessRuleError(
            "PART_IN_USE", "This part is referenced by usage or breakdown history."
        )
    snapshot = {"name": obj.name, "part_no": obj.part_no, "qty_on_hand": obj.qty_on_hand}
    obj.delete()
    audit(actor, "spare_part", pk, "DELETE", before=snapshot)


@transaction.atomic
def use_part(
    part,
    machine,
    qty,
    *,
    breakdown=None,
    used_on=None,
    actor=None,
) -> PartUsage:
    """Consume spare-part stock with an atomic conditional decrement (never negative)."""
    try:
        qty_int = int(qty)
    except (TypeError, ValueError):
        raise ValidationFailed(fields={"qty": ["Enter a whole number."]}) from None
    if qty_int <= 0:
        raise ValidationFailed(fields={"qty": ["Quantity must be greater than zero."]})
    part_pk = getattr(part, "pk", part)
    machine_obj = _resolve_machine(machine)
    breakdown_obj = None
    if breakdown is not None:
        breakdown_obj = Breakdown.objects.filter(pk=getattr(breakdown, "pk", breakdown)).first()
        if breakdown_obj is None:
            raise ValidationFailed(fields={"breakdown_id": ["Unknown breakdown."]})
        if breakdown_obj.machine_id != machine_obj.pk:
            raise ValidationFailed(
                fields={"breakdown_id": ["Breakdown belongs to a different machine."]}
            )
    day = _as_date(used_on or timezone.localdate(), "used_on")

    updated = SparePart.objects.filter(pk=part_pk, qty_on_hand__gte=qty_int).update(
        qty_on_hand=F("qty_on_hand") - qty_int
    )
    if updated == 0:
        if not SparePart.objects.filter(pk=part_pk).exists():
            raise NotFound("Spare part not found.")
        raise BusinessRuleError("INSUFFICIENT_STOCK", "Not enough stock on hand for this part.")
    part_obj = SparePart.objects.get(pk=part_pk)
    usage = PartUsage.objects.create(
        part=part_obj,
        machine=machine_obj,
        qty=qty_int,
        breakdown=breakdown_obj,
        used_on=day,
    )
    audit(
        actor,
        "part_usage",
        usage.pk,
        "CREATE",
        after={
            "part": part_obj.part_no,
            "machine": machine_obj.asset_code,
            "qty": qty_int,
            "qty_on_hand": part_obj.qty_on_hand,
            "breakdown": breakdown_obj.pk if breakdown_obj else None,
        },
    )
    usage._part = part_obj  # type: ignore[attr-defined]
    return usage


# --------------------------------------------------------------------------- subsidy / loans (P2)


@transaction.atomic
def create_subsidy_claim(
    machine,
    *,
    scheme,
    eligible_cost,
    percent=Decimal("40"),
    claim_amount=None,
    cap_note: str = "",
    actor=None,
) -> SubsidyClaim:
    machine_obj = _resolve_machine(machine, "machine_id")
    clean_scheme = (scheme or "").strip()
    if not clean_scheme:
        raise ValidationFailed(fields={"scheme": ["Scheme name is required."]})
    percent_dec = to_decimal(percent)
    if percent_dec < 0 or percent_dec > 100:
        raise ValidationFailed(fields={"percent": ["Percent must be between 0 and 100."]})
    eligible = quantize_money(to_decimal(eligible_cost))
    if eligible < 0:
        raise ValidationFailed(fields={"eligible_cost": ["Cost cannot be negative."]})
    if claim_amount is None or claim_amount == "":
        amount = quantize_money(eligible * percent_dec / Decimal("100"))
    else:
        amount = quantize_money(to_decimal(claim_amount))
        if amount < 0:
            raise ValidationFailed(fields={"claim_amount": ["Amount cannot be negative."]})
    claim = SubsidyClaim.objects.create(
        machine=machine_obj,
        scheme=clean_scheme,
        percent=percent_dec,
        eligible_cost=eligible,
        claim_amount=amount,
        cap_note=(cap_note or "").strip(),
    )
    audit(
        actor,
        "subsidy_claim",
        claim.pk,
        "CREATE",
        after={
            "machine": machine_obj.asset_code,
            "scheme": clean_scheme,
            "eligible_cost": str(eligible),
            "claim_amount": str(amount),
        },
    )
    return claim


__all__ = [
    "create_part",
    "create_subsidy_claim",
    "delete_part",
    "record_service",
    "report_breakdown",
    "resolve_breakdown",
    "update_breakdown",
    "update_part",
    "use_part",
]
