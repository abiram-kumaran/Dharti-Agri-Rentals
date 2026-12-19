"""Operations services: operator proof-of-work, farmer confirmation and disputes.

State machine (docs/04 §4.6)::

    STARTED → AWAITING_CONFIRMATION → CONFIRMED → BILLED
    AWAITING_CONFIRMATION → DISPUTED → (OWNER/MANAGER resolves) → BILLED

Every write is safe to replay: ``start_job``/``record_idle``/``record_fuel`` are keyed on a
unique ``client_uuid`` and the job transitions are naturally idempotent (a replay returns
the already-transitioned job/invoice instead of duplicating rows).
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import datetime, timedelta
from decimal import Decimal

from apps.accounts.selectors import get_setting
from apps.billing import services as billing_services
from apps.billing.models import Invoice
from apps.catalog.models import Machine
from apps.common.audit import audit
from apps.common.errors import BusinessRuleError, Forbidden, NotFound, ValidationFailed
from apps.common.money import quantize_money, to_decimal
from apps.notifications.services import enqueue
from apps.operations.models import FuelLog, IdleEvent, Job
from apps.operations.validators import validate_photo
from apps.scheduling import services as scheduling_services
from apps.scheduling.allocator import ZONE
from apps.scheduling.models import Assignment, Booking
from django.conf import settings
from django.core.files.base import ContentFile
from django.db import IntegrityError, transaction
from django.utils import timezone

DEFAULT_IDLE_BILLABLE = {
    IdleEvent.Reason.STUCK_IN_SOIL: False,
    IdleEvent.Reason.BREAKDOWN: False,
    IdleEvent.Reason.WEATHER: False,
    IdleEvent.Reason.FARMER_DELAY: True,
    IdleEvent.Reason.OTHER: True,
}


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------


def _role(actor) -> str | None:
    return getattr(actor, "role", None)


def _is_staff(actor) -> bool:
    return _role(actor) in {"OWNER", "MANAGER"}


def _as_datetime(value, field: str) -> datetime:
    if isinstance(value, datetime):
        dt = value
    else:
        from django.utils.dateparse import parse_datetime

        dt = parse_datetime(str(value)) if value not in (None, "") else None
        if dt is None:
            raise ValidationFailed(fields={field: ["Enter a valid ISO-8601 datetime."]})
    return timezone.make_aware(dt) if timezone.is_naive(dt) else dt


def _require_reason(value: str | None, field: str = "reason") -> str:
    cleaned = (value or "").strip()
    if len(cleaned) < 10:
        raise ValidationFailed(fields={field: ["Reason must be at least 10 characters."]})
    return cleaned


def _format_date(dt: datetime | None) -> str:
    return dt.astimezone(ZONE).strftime("%d-%m-%Y") if dt else ""


def _primary_machine(assignment: Assignment) -> Machine | None:
    return assignment.machine or assignment.implement


def _ensure_operator_owns(actor, assignment: Assignment) -> None:
    """Operators may only touch their own assignment; staff may touch any."""
    if actor is None:
        return
    role = _role(actor)
    if role in {"OWNER", "MANAGER"}:
        return
    if role != "OPERATOR":
        raise Forbidden()
    operator = assignment.operator
    if operator is None or operator.user_id != getattr(actor, "pk", None):
        raise Forbidden("Operators can only access their own assignments.")


def _serialize_idle(ev: IdleEvent) -> dict:
    return {
        "id": ev.pk,
        "client_uuid": str(ev.client_uuid),
        "minutes": ev.minutes,
        "reason": ev.reason,
        "billable": ev.billable,
        "decided_by": ev.decided_by_id,
        "note": ev.note,
    }


def _hash_otp(job: Job, otp: str) -> str:
    key = settings.SECRET_KEY.encode()
    message = f"job-otp:{job.pk}:{otp}".encode()
    return hmac.new(key, message, hashlib.sha256).hexdigest()


def _check_otp(job: Job, otp: str | None) -> bool:
    if not job.otp_hash or not job.otp_expires_at or not otp:
        return False
    if job.otp_expires_at <= timezone.now():
        return False
    expected = _hash_otp(job, str(otp).strip())
    return hmac.compare_digest(job.otp_hash, expected)


# ---------------------------------------------------------------------------
# start / idle / fuel / finish
# ---------------------------------------------------------------------------


@transaction.atomic
def start_job(
    *,
    assignment,
    client_uuid,
    start_hour_meter,
    client_recorded_at=None,
    started_at=None,
    lat=None,
    lng=None,
    start_meter_photo=None,
    actor=None,
) -> Job:
    """Start a confirmed assignment; idempotent on the job's ``client_uuid``."""
    if not client_uuid:
        raise ValidationFailed(fields={"client_uuid": ["This field is required."]})
    existing = Job.objects.filter(client_uuid=client_uuid).first()
    if existing is not None:
        return existing

    assignment_id = assignment.pk if isinstance(assignment, Assignment) else assignment
    # Lock the assignment row only (nullable FKs would make SELECT FOR UPDATE an outer join).
    assignment_obj = Assignment.objects.select_for_update().filter(pk=assignment_id).first()
    if assignment_obj is None:
        raise NotFound("Assignment not found.")
    _ensure_operator_owns(actor, assignment_obj)

    if hasattr(assignment_obj, "job"):
        existing = Job.objects.filter(assignment=assignment_obj).first()
        if existing is not None:
            if existing.client_uuid == client_uuid:
                return existing
            raise BusinessRuleError(
                "JOB_ALREADY_STARTED", "A job has already been started for this assignment."
            )

    if assignment_obj.status != Assignment.Status.CONFIRMED:
        raise BusinessRuleError(
            "ASSIGNMENT_NOT_CONFIRMED",
            f"Assignment is {assignment_obj.status}; only CONFIRMED assignments can start.",
        )

    start_meter = to_decimal(start_hour_meter)
    if start_meter < 0:
        raise ValidationFailed(fields={"start_hour_meter": ["Meter reading cannot be negative."]})
    machine = _primary_machine(assignment_obj)
    gap_limit = Decimal(str(get_setting("METER_GAP_HOURS")))
    meter_gap = False
    if machine is not None:
        meter_gap = abs(start_meter - to_decimal(machine.engine_hours)) > gap_limit

    when = client_recorded_at or started_at or timezone.now()
    when = _as_datetime(when, "client_recorded_at")
    booking = assignment_obj.booking

    photo_name = None
    if start_meter_photo is not None:
        data, filename = validate_photo(start_meter_photo, field="start_meter_photo")
        photo_name = filename
    else:
        data = None

    try:
        with transaction.atomic():
            job = Job.objects.create(
                assignment=assignment_obj,
                client_uuid=client_uuid,
                status=Job.Status.STARTED,
                started_at=when,
                start_hour_meter=start_meter,
                claimed_area_acres=booking.field.area_acres,
                start_lat=lat,
                start_lng=lng,
                meter_gap_flag=meter_gap,
            )
            if data is not None and photo_name:
                job.start_meter_photo.save(photo_name, ContentFile(data), save=False)
                job.save(update_fields=["start_meter_photo"])
    except IntegrityError as exc:
        existing = Job.objects.filter(client_uuid=client_uuid).first()
        if existing is not None:
            return existing
        raise BusinessRuleError(
            "JOB_ALREADY_STARTED", "A job has already been started for this assignment."
        ) from exc

    assignment_obj.status = Assignment.Status.IN_PROGRESS
    assignment_obj.save(update_fields=["status"])
    booking.status = Booking.Status.IN_PROGRESS
    booking.version = booking.version + 1
    booking.save(update_fields=["status", "version"])
    audit(
        actor,
        "job",
        job.pk,
        "START",
        after={
            "assignment": assignment_obj.pk,
            "start_hour_meter": str(start_meter),
            "meter_gap_flag": meter_gap,
            "started_at": when.isoformat(),
        },
    )
    return job


@transaction.atomic
def record_idle(
    *,
    job,
    client_uuid,
    minutes,
    reason,
    billable=None,
    note: str = "",
    override_reason: str = "",
    actor=None,
) -> IdleEvent:
    """Record an idle interval; idempotent on ``client_uuid`` (docs/04 §4.7)."""
    if not client_uuid:
        raise ValidationFailed(fields={"client_uuid": ["This field is required."]})
    existing = IdleEvent.objects.filter(client_uuid=client_uuid).first()
    if existing is not None:
        return existing

    job_obj = _lock_job(job)
    _ensure_operator_owns(actor, job_obj.assignment)
    if job_obj.status != Job.Status.STARTED:
        raise BusinessRuleError(
            "JOB_NOT_IN_PROGRESS",
            f"Idle time can only be recorded while the job is STARTED (it is {job_obj.status}).",
        )
    if reason not in IdleEvent.Reason.values:
        raise ValidationFailed(fields={"reason": ["Invalid idle reason."]})
    try:
        minutes_int = int(minutes)
    except (TypeError, ValueError):
        raise ValidationFailed(fields={"minutes": ["Enter a whole number of minutes."]}) from None
    if minutes_int <= 0:
        raise ValidationFailed(fields={"minutes": ["Minutes must be greater than zero."]})

    default_billable = DEFAULT_IDLE_BILLABLE[reason]
    decided_by = None
    final_billable = default_billable
    if billable is not None and bool(billable) != default_billable:
        if not _is_staff(actor):
            raise ValidationFailed(
                fields={"billable": ["Only staff can override idle billability."]}
            )
        cleaned_reason = _require_reason(override_reason, "override_reason")
        final_billable = bool(billable)
        decided_by = actor
    else:
        cleaned_reason = ""

    try:
        with transaction.atomic():
            event = IdleEvent.objects.create(
                job=job_obj,
                client_uuid=client_uuid,
                minutes=minutes_int,
                reason=reason,
                billable=final_billable,
                decided_by=decided_by,
                note=(note or "").strip(),
            )
    except IntegrityError:
        existing = IdleEvent.objects.filter(client_uuid=client_uuid).first()
        if existing is not None:
            return existing
        raise
    if decided_by is not None:
        audit(
            actor,
            "idle_event",
            event.pk,
            "OVERRIDE",
            before={"billable": default_billable},
            after={"billable": event.billable, "job": job_obj.pk},
            reason=cleaned_reason,
        )
    return event


def _lock_job(job) -> Job:
    job_id = job.pk if isinstance(job, Job) else job
    # Lock the Job row only; nullable FK joins are not allowed with FOR UPDATE.
    job_obj = Job.objects.select_for_update().filter(pk=job_id).first()
    if job_obj is None:
        raise NotFound("Job not found.")
    return job_obj


@transaction.atomic
def record_fuel(
    *,
    machine=None,
    job=None,
    client_uuid=None,
    litres,
    cost,
    hour_meter_at_fill=None,
    filled_at=None,
    client_recorded_at=None,
    actor=None,
) -> FuelLog:
    """Record a diesel fill (idempotent on ``client_uuid``); feeds ``v_fuel_anomalies``."""
    if client_uuid:
        existing = FuelLog.objects.filter(client_uuid=client_uuid).first()
        if existing is not None:
            return existing
    if actor is None:
        raise ValidationFailed(fields={"filled_by": ["Authentication is required."]})

    job_obj = None
    if job is not None:
        job_obj = (
            Job.objects.select_related("assignment").filter(pk=getattr(job, "pk", job)).first()
        )
        if job_obj is None:
            raise NotFound("Job not found.")
        _ensure_operator_owns(actor, job_obj.assignment)
        if machine is None:
            machine = _primary_machine(job_obj.assignment)
    if machine is None:
        raise ValidationFailed(fields={"machine": ["This field is required."]})
    machine_obj = (
        machine if isinstance(machine, Machine) else Machine.objects.filter(pk=machine).first()
    )
    if machine_obj is None:
        raise ValidationFailed(fields={"machine": ["Unknown machine."]})
    if job_obj is not None:
        job_machine = _primary_machine(job_obj.assignment)
        if job_machine is not None and job_machine.pk != machine_obj.pk:
            raise ValidationFailed(
                fields={"machine": ["Fuel machine must match the job's machine."]}
            )
    try:
        litres_dec = to_decimal(litres)
        cost_dec = to_decimal(cost)
    except Exception:
        raise ValidationFailed(
            fields={"litres": ["Enter a valid number."], "cost": ["Enter a valid number."]}
        ) from None
    if litres_dec <= 0:
        raise ValidationFailed(fields={"litres": ["Litres must be greater than zero."]})
    if cost_dec < 0:
        raise ValidationFailed(fields={"cost": ["Cost cannot be negative."]})
    cost_dec = quantize_money(cost_dec)
    meter = None
    if hour_meter_at_fill is not None:
        meter = to_decimal(hour_meter_at_fill)
        if meter < 0:
            raise ValidationFailed(
                fields={"hour_meter_at_fill": ["Meter reading cannot be negative."]}
            )
    when = client_recorded_at or filled_at or timezone.now()
    when = _as_datetime(when, "filled_at")

    try:
        with transaction.atomic():
            log = FuelLog.objects.create(
                machine=machine_obj,
                job=job_obj,
                client_uuid=client_uuid or None,
                litres=litres_dec,
                cost=cost_dec,
                hour_meter_at_fill=meter,
                filled_by=actor,
                filled_at=when,
            )
    except IntegrityError:
        if client_uuid:
            existing = FuelLog.objects.filter(client_uuid=client_uuid).first()
            if existing is not None:
                return existing
        raise
    return log


@transaction.atomic
def finish_job(
    *,
    job,
    end_hour_meter,
    recorded_area_acres,
    area_method=None,
    ended_at=None,
    finish_photo,
    end_lat=None,
    end_lng=None,
    request_otp: bool = False,
    # Additive optional F1 Area Ledger kwargs (old callers omit these unchanged)
    claimed_area_value=None,
    claimed_unit=None,
    measured_area_acres=None,
    area_source=None,
    gps_track_summary=None,
    payload_version=1,
    actor=None,
) -> Job:
    """Finish a started job with proof; compute discrepancy and meter checks."""
    job_obj = _lock_job(job)
    _ensure_operator_owns(actor, job_obj.assignment)

    end_meter = to_decimal(end_hour_meter)
    recorded = to_decimal(recorded_area_acres)
    method = area_method or Job.AreaMethod.OPERATOR_ESTIMATE
    ended = _as_datetime(ended_at or timezone.now(), "ended_at")

    # Replay of a finished job returns the existing record when the numbers agree.
    if job_obj.status != Job.Status.STARTED:
        if (
            job_obj.end_hour_meter is not None
            and job_obj.end_hour_meter == end_meter
            and job_obj.recorded_area_acres == recorded
            and job_obj.status
            in {
                Job.Status.AWAITING_CONFIRMATION,
                Job.Status.CONFIRMED,
                Job.Status.BILLED,
                Job.Status.DISPUTED,
            }
        ):
            return job_obj
        raise BusinessRuleError(
            "JOB_NOT_IN_PROGRESS",
            f"Job is {job_obj.status} and cannot be finished again.",
        )

    if end_meter < job_obj.start_hour_meter:
        raise ValidationFailed(
            fields={"end_hour_meter": ["End meter must be at least the start meter."]}
        )
    max_hours = Decimal(str(get_setting("MAX_JOB_HOURS")))
    if end_meter - job_obj.start_hour_meter > max_hours:
        raise ValidationFailed(
            fields={"end_hour_meter": [f"Meter delta cannot exceed {max_hours} hours."]}
        )
    if recorded <= 0:
        raise ValidationFailed(fields={"recorded_area_acres": ["Recorded area must be positive."]})
    if method not in Job.AreaMethod.values:
        raise ValidationFailed(fields={"area_method": ["Invalid area method."]})
    if ended < job_obj.started_at:
        raise ValidationFailed(fields={"ended_at": ["End time cannot be before start time."]})

    data, filename = validate_photo(finish_photo, field="finish_photo")

    claimed = job_obj.claimed_area_acres
    discrepancy = False
    if claimed is not None and claimed > 0:
        pct = Decimal(str(get_setting("DISCREPANCY_PCT")))
        diff_pct = abs(recorded - to_decimal(claimed)) / to_decimal(claimed) * Decimal(100)
        discrepancy = diff_pct > pct

    job_obj.end_hour_meter = end_meter
    job_obj.ended_at = ended
    job_obj.recorded_area_acres = recorded
    job_obj.area_method = method
    job_obj.end_lat = end_lat
    job_obj.end_lng = end_lng
    job_obj.discrepancy_flag = discrepancy
    job_obj.payload_version = int(payload_version or 1)
    if gps_track_summary is not None:
        job_obj.gps_track_summary = gps_track_summary

    # F1 Claimed-vs-Measured Area Ledger (ONLY active when FEATURE_AREA_LEDGER is ON).
    from apps.accounts.features import is_feature_enabled

    if is_feature_enabled("FEATURE_AREA_LEDGER"):
        from apps.operations.area_ledger import evaluate_area_reconciliation

        recon = evaluate_area_reconciliation(
            village=job_obj.assignment.booking.field.village,
            claimed_area_value=claimed_area_value,
            claimed_unit=claimed_unit,
            existing_claimed_acres=job_obj.claimed_area_acres,
            measured_area_acres=measured_area_acres,
            recorded_area_acres=recorded,
            area_source=area_source,
        )
        job_obj.claimed_area_value = recon["claimed_area_value"]
        job_obj.claimed_unit = recon["claimed_unit"]
        if recon["claimed_area_acres"] is not None:
            job_obj.claimed_area_acres = recon["claimed_area_acres"]
        job_obj.measured_area_acres = recon["measured_area_acres"]
        job_obj.area_source = recon["area_source"]
        job_obj.tolerance_pct = recon["tolerance_pct"]
        job_obj.billed_area_acres = recon["billed_area_acres"]
        job_obj.area_dispute = recon["area_dispute"]
        if recon["area_dispute"]:
            booking = job_obj.assignment.booking
            enqueue(
                "AREA_DISPUTE",
                farmer=booking.farmer,
                payload={
                    "token_no": booking.token_no,
                    "claimed_acres": str(job_obj.claimed_area_acres),
                    "measured_acres": str(job_obj.measured_area_acres),
                    "tolerance_pct": str(recon["tolerance_pct"]),
                },
                dedupe_key=f"area-dispute:{job_obj.pk}",
                phone=booking.farmer.phone,
            )

    job_obj.status = Job.Status.AWAITING_CONFIRMATION
    job_obj.finish_photo.save(filename, ContentFile(data), save=False)
    job_obj.save()
    audit(
        actor,
        "job",
        job_obj.pk,
        "FINISH",
        after={
            "end_hour_meter": str(end_meter),
            "recorded_area_acres": str(recorded),
            "discrepancy_flag": discrepancy,
        },
    )
    if request_otp:
        return issue_otp(job_obj, actor=actor)
    return job_obj


# ---------------------------------------------------------------------------
# confirmation / OTP / dispute / resolve
# ---------------------------------------------------------------------------


@transaction.atomic
def issue_otp(job, *, actor=None) -> Job:
    """Create and send a 6-digit OTP to the farmer (hashed + TTL); reuse a live OTP."""
    job_obj = _lock_job(job)
    if job_obj.status != Job.Status.AWAITING_CONFIRMATION:
        raise BusinessRuleError(
            "JOB_NOT_AWAITING_CONFIRMATION",
            f"Job is {job_obj.status}; OTP can only be requested while awaiting confirmation.",
        )
    now = timezone.now()
    if job_obj.otp_hash and job_obj.otp_expires_at and job_obj.otp_expires_at > now:
        return job_obj
    ttl = int(get_setting("OTP_TTL_MIN"))
    otp = f"{secrets.randbelow(1_000_000):06d}"
    job_obj.otp_hash = _hash_otp(job_obj, otp)
    job_obj.otp_expires_at = now + timedelta(minutes=ttl)
    job_obj.save(update_fields=["otp_hash", "otp_expires_at"])
    booking = job_obj.assignment.booking
    farmer = booking.farmer
    area = job_obj.recorded_area_acres or job_obj.claimed_area_acres or booking.field.area_acres
    enqueue(
        "JOB_OTP",
        farmer=farmer,
        payload={"area": str(area), "otp": otp},
        dedupe_key=f"job-otp:{job_obj.pk}:{job_obj.otp_expires_at.isoformat()}",
        phone=farmer.phone,
    )
    audit(
        actor,
        "job",
        job_obj.pk,
        "REQUEST_OTP",
        after={"expires_at": job_obj.otp_expires_at.isoformat()},
    )
    return job_obj


@transaction.atomic
def request_otp(job, *, actor=None) -> Job:
    job_obj = Job.objects.select_related("assignment").filter(pk=getattr(job, "pk", job)).first()
    if job_obj is None:
        raise NotFound("Job not found.")
    _ensure_operator_owns(actor, job_obj.assignment)
    return issue_otp(job, actor=actor)


def _update_machine_hours(job_obj: Job) -> Machine | None:
    machine = _primary_machine(job_obj.assignment)
    if machine is None:
        return None
    locked = Machine.objects.select_for_update().filter(pk=machine.pk).first()
    if locked is not None and job_obj.end_hour_meter is not None:
        locked.engine_hours = job_obj.end_hour_meter
        locked.save(update_fields=["engine_hours"])
    return locked


def _service_due_snapshot(machine: Machine | None) -> dict | None:
    if machine is None:
        return None
    from apps.maintenance.selectors import due_status_for_machine

    return due_status_for_machine(machine)


def _queue_bill_message(job_obj: Job, invoice, actor=None) -> None:
    booking = job_obj.assignment.booking
    farmer = booking.farmer
    pricing = billing_services.price_job(job_obj)
    balance_due = billing_services.farmer_dues_balance(farmer)
    enqueue(
        "BILL",
        farmer=farmer,
        payload={
            "farmer_name": farmer.name,
            "invoice_no": invoice.invoice_no,
            "date": _format_date(job_obj.ended_at),
            "service_name": pricing["service_name_hi"],
            "qty_text": pricing["qty_text"],
            "rate": pricing["rate_display"],
            "total": str(invoice.total),
            "balance_due": str(balance_due),
            "due_date": invoice.due_date.strftime("%d-%m-%Y"),
        },
        dedupe_key=f"bill:invoice:{invoice.pk}",
        phone=farmer.phone,
    )


def _maybe_stubble_followup(job_obj: Job, actor=None):
    booking = job_obj.assignment.booking
    if booking.service_type.code != "COMBINE":
        return None
    days = int(get_setting("REAPER_FOLLOWUP_DAYS"))
    end = job_obj.ended_at or timezone.now()
    return scheduling_services.create_stubble_followup(
        farmer=booking.farmer,
        field=booking.field,
        window_start=end,
        window_end=end + timedelta(days=days),
        source=Booking.Source.APP,
        notes="Stubble reaping suggestion after combine harvest",
        actor=actor,
    )


def _finalize_confirmation(job_obj: Job, *, method: str, actor=None, reason: str = "") -> Invoice:
    """Shared confirm/resolve body; caller must hold the Job row lock (one tx)."""
    before_status = job_obj.status
    machine = _update_machine_hours(job_obj)
    billing_services.record_operator_time(job_obj, actor=actor)
    invoice = billing_services.create_invoice_for_job(job_obj, actor=actor)
    _queue_bill_message(job_obj, invoice, actor=actor)
    reaper = _maybe_stubble_followup(job_obj, actor=actor)

    assignment = job_obj.assignment
    assignment.status = Assignment.Status.DONE
    assignment.save(update_fields=["status"])
    booking = assignment.booking
    booking.status = Booking.Status.COMPLETED
    booking.version = booking.version + 1
    booking.save(update_fields=["status", "version"])

    job_obj.status = Job.Status.BILLED
    job_obj.confirmed_by_farmer_at = timezone.now()
    job_obj.confirm_method = method
    job_obj.otp_hash = ""
    job_obj.save(
        update_fields=[
            "status",
            "confirmed_by_farmer_at",
            "confirm_method",
            "otp_hash",
        ]
    )
    due = _service_due_snapshot(machine)
    job_obj._service_due = due  # type: ignore[attr-defined]
    job_obj._reaper_booking = reaper  # type: ignore[attr-defined]
    job_obj._invoice = invoice  # type: ignore[attr-defined]
    audit(
        actor,
        "job",
        job_obj.pk,
        "CONFIRM",
        before={"status": before_status},
        after={
            "status": job_obj.status,
            "confirm_method": method,
            "invoice_id": invoice.pk,
            "invoice_no": invoice.invoice_no,
            "total": str(invoice.total),
            "reaper_booking": getattr(reaper, "pk", None),
            "service_due": due.get("status") if due else None,
        },
        reason=reason or "",
    )
    return invoice


@transaction.atomic
def confirm_job(*, job, method, otp=None, reason=None, actor=None) -> Job:
    """Confirm a finished job (farmer tap/OTP or staff override) in ONE transaction.

    Replaying a confirmed job returns it unchanged with the same invoice (idempotent).
    """
    job_obj = _lock_job(job)
    if method not in Job.ConfirmMethod.values:
        raise ValidationFailed(fields={"method": ["Invalid confirmation method."]})
    if job_obj.status in {Job.Status.CONFIRMED, Job.Status.BILLED}:
        return job_obj
    if job_obj.status != Job.Status.AWAITING_CONFIRMATION:
        raise BusinessRuleError(
            "JOB_NOT_AWAITING_CONFIRMATION",
            f"Job is {job_obj.status} and cannot be confirmed.",
        )

    override_reason = ""
    if method == Job.ConfirmMethod.OTP:
        if not _check_otp(job_obj, otp):
            raise BusinessRuleError("OTP_INVALID")
    elif method == Job.ConfirmMethod.STAFF_OVERRIDE:
        if not _is_staff(actor):
            raise Forbidden("Only OWNER or MANAGER can use a staff override.")
        override_reason = _require_reason(reason, "reason")
    elif method == Job.ConfirmMethod.ON_SCREEN:
        _ensure_operator_owns(actor, job_obj.assignment)

    if method == Job.ConfirmMethod.OTP:
        _ensure_operator_owns(actor, job_obj.assignment)

    # When F1 Area Ledger is ON and job has an unresolved area dispute, hold bill in draft
    # by routing to DISPUTED so a manager must review before posting the invoice.
    from apps.accounts.features import is_feature_enabled

    if is_feature_enabled("FEATURE_AREA_LEDGER") and job_obj.area_dispute:
        job_obj.status = Job.Status.DISPUTED
        if not job_obj.dispute_note:
            job_obj.dispute_note = (
                f"Area dispute: claimed {job_obj.claimed_area_acres} ac vs measured "
                f"{job_obj.measured_area_acres} ac exceeds ±{job_obj.tolerance_pct}% tolerance."
            )
        job_obj.save(update_fields=["status", "dispute_note"])
        audit(
            actor,
            "job",
            job_obj.pk,
            "AREA_DISPUTE_HOLD",
            after={
                "claimed_area_acres": str(job_obj.claimed_area_acres),
                "measured_area_acres": str(job_obj.measured_area_acres),
                "tolerance_pct": str(job_obj.tolerance_pct),
            },
            reason=job_obj.dispute_note,
        )
        return job_obj

    _finalize_confirmation(
        job_obj,
        method=method,
        actor=actor,
        reason=override_reason or (reason or ""),
    )
    return job_obj


@transaction.atomic
def dispute_job(*, job, reason=None, dispute_note=None, actor=None) -> Job:
    """Farmer/staff disputes a finished job; reason ≥ 10 chars; audited."""
    job_obj = _lock_job(job)
    _ensure_operator_owns(actor, job_obj.assignment)
    note = (dispute_note if dispute_note is not None else reason) or ""
    cleaned = _require_reason(note, "reason")
    if job_obj.status == Job.Status.DISPUTED:
        return job_obj
    if job_obj.status != Job.Status.AWAITING_CONFIRMATION:
        raise BusinessRuleError(
            "JOB_NOT_AWAITING_CONFIRMATION",
            f"Job is {job_obj.status} and cannot be disputed.",
        )
    before = {"status": job_obj.status}
    job_obj.status = Job.Status.DISPUTED
    job_obj.dispute_note = cleaned
    job_obj.save(update_fields=["status", "dispute_note"])
    audit(
        actor,
        "job",
        job_obj.pk,
        "DISPUTE",
        before=before,
        after={"status": job_obj.status, "dispute_note": cleaned},
        reason=cleaned,
    )
    return job_obj


@transaction.atomic
def resolve_job(
    *,
    job,
    reason,
    final_area_acres=None,
    idle_overrides=None,
    actor=None,
) -> Job:
    """OWNER/MANAGER resolves a dispute then confirms with STAFF_OVERRIDE (audited)."""
    role = _role(actor)
    if role not in {"OWNER", "MANAGER"}:
        raise Forbidden("Only OWNER or MANAGER can resolve a dispute.")
    cleaned_reason = _require_reason(reason, "reason")
    job_obj = _lock_job(job)
    if (
        job_obj.status == Job.Status.BILLED
        and job_obj.confirm_method == Job.ConfirmMethod.STAFF_OVERRIDE
    ):
        return job_obj
    if job_obj.status != Job.Status.DISPUTED:
        raise BusinessRuleError(
            "JOB_NOT_DISPUTED", f"Job is {job_obj.status}; only DISPUTED jobs can be resolved."
        )

    before = {
        "status": job_obj.status,
        "final_area_acres": str(job_obj.final_area_acres)
        if job_obj.final_area_acres is not None
        else None,
        "idle_events": [
            {"id": ev.pk, "billable": ev.billable} for ev in job_obj.idle_events.order_by("id")
        ],
    }
    update_fields = ["resolved_by", "resolution_note"]
    if final_area_acres is not None:
        area = to_decimal(final_area_acres)
        if area <= 0:
            raise ValidationFailed(fields={"final_area_acres": ["Area must be positive."]})
        job_obj.final_area_acres = area
        update_fields.append("final_area_acres")
        if job_obj.area_dispute or job_obj.measured_area_acres is not None:
            job_obj.billed_area_acres = area
            update_fields.append("billed_area_acres")
    job_obj.resolved_by = actor
    job_obj.resolution_note = cleaned_reason
    job_obj.save(update_fields=update_fields)

    overrides = idle_overrides or []
    changed: list[dict] = []
    for override in overrides:
        event_id = override.get("id") or override.get("idle_event_id")
        event = IdleEvent.objects.filter(pk=event_id, job=job_obj).first()
        if event is None:
            raise ValidationFailed(fields={"idle_overrides": ["Unknown idle event for job."]})
        new_billable = override.get("billable")
        if new_billable is None:
            new_billable = not bool(event.billable)
        before_val = event.billable
        event.billable = bool(new_billable)
        event.decided_by = actor
        event.save(update_fields=["billable", "decided_by"])
        changed.append({"id": event.pk, "before": before_val, "after": event.billable})

    invoice = _finalize_confirmation(
        job_obj, method=Job.ConfirmMethod.STAFF_OVERRIDE, actor=actor, reason=cleaned_reason
    )
    audit(
        actor,
        "job",
        job_obj.pk,
        "RESOLVE",
        before=before,
        after={
            "status": job_obj.status,
            "final_area_acres": str(job_obj.final_area_acres)
            if job_obj.final_area_acres is not None
            else None,
            "idle_overrides": changed,
            "resolution_note": cleaned_reason,
            "invoice_id": invoice.pk,
            "total": str(invoice.total),
        },
        reason=cleaned_reason,
    )
    return job_obj


@transaction.atomic
def cancel_job_for_breakdown(*, job, actor=None, note: str = "") -> Job:
    """Cancel an interrupted STARTED job when its machine breaks down (docs/04 §4.9).

    No invoice is produced; the interruption note is stored on ``resolution_note`` and an
    audit row records before/after. Replays on an already-cancelled job are safe.
    """
    job_obj = _lock_job(job)
    if job_obj.status == Job.Status.CANCELLED:
        return job_obj
    if job_obj.status not in (Job.Status.STARTED, Job.Status.AWAITING_CONFIRMATION):
        raise BusinessRuleError(
            "JOB_NOT_CANCELLABLE",
            f"Job is {job_obj.status} and cannot be cancelled for a breakdown.",
        )
    before = {"status": job_obj.status}
    cleaned = (note or "Machine breakdown interrupted the job").strip()
    job_obj.status = Job.Status.CANCELLED
    job_obj.resolution_note = cleaned
    job_obj.resolved_by = actor if getattr(actor, "pk", None) else None
    if job_obj.ended_at is None and job_obj.started_at <= timezone.now():
        job_obj.ended_at = timezone.now()
    job_obj.save(update_fields=["status", "resolution_note", "resolved_by", "ended_at"])
    audit(
        actor,
        "job",
        job_obj.pk,
        "CANCEL",
        before=before,
        after={"status": job_obj.status, "resolution_note": cleaned},
        reason=cleaned,
    )
    return job_obj


__all__ = [
    "cancel_job_for_breakdown",
    "confirm_job",
    "dispute_job",
    "finish_job",
    "issue_otp",
    "record_fuel",
    "record_idle",
    "request_otp",
    "resolve_job",
    "start_job",
]
