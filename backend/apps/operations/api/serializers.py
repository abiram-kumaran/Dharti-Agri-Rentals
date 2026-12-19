"""Operations request serializers and response payload builders."""

from __future__ import annotations

from decimal import Decimal

from apps.operations.models import FuelLog, IdleEvent, Job
from rest_framework import serializers

# --------------------------------------------------------------------------- requests


class JobStartSerializer(serializers.Serializer):
    client_uuid = serializers.UUIDField()
    assignment_id = serializers.IntegerField()
    start_hour_meter = serializers.DecimalField(
        max_digits=10, decimal_places=2, min_value=Decimal("0")
    )
    client_recorded_at = serializers.DateTimeField(required=False, allow_null=True)
    lat = serializers.FloatField(required=False, allow_null=True)
    lng = serializers.FloatField(required=False, allow_null=True)
    start_meter_photo = serializers.FileField(required=False, allow_null=True)


class IdleCreateSerializer(serializers.Serializer):
    client_uuid = serializers.UUIDField()
    minutes = serializers.IntegerField(min_value=1)
    reason = serializers.ChoiceField(choices=IdleEvent.Reason.choices)
    billable = serializers.BooleanField(required=False, allow_null=True)
    note = serializers.CharField(required=False, allow_blank=True, default="")
    override_reason = serializers.CharField(required=False, allow_blank=True, default="")


class FuelCreateSerializer(serializers.Serializer):
    client_uuid = serializers.UUIDField(required=False, allow_null=True)
    machine_id = serializers.IntegerField(required=False, allow_null=True)
    job_id = serializers.IntegerField(required=False, allow_null=True)
    litres = serializers.DecimalField(max_digits=8, decimal_places=2, min_value=Decimal("0.01"))
    cost = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0"))
    hour_meter_at_fill = serializers.DecimalField(
        max_digits=10, decimal_places=2, required=False, allow_null=True, min_value=Decimal("0")
    )
    filled_at = serializers.DateTimeField(required=False, allow_null=True)
    client_recorded_at = serializers.DateTimeField(required=False, allow_null=True)


class JobFinishSerializer(serializers.Serializer):
    end_hour_meter = serializers.DecimalField(
        max_digits=10, decimal_places=2, min_value=Decimal("0")
    )
    recorded_area_acres = serializers.DecimalField(
        max_digits=10, decimal_places=2, min_value=Decimal("0.01")
    )
    area_method = serializers.ChoiceField(choices=Job.AreaMethod.choices, required=False)
    ended_at = serializers.DateTimeField(required=False, allow_null=True)
    finish_photo = serializers.FileField()
    end_lat = serializers.FloatField(required=False, allow_null=True)
    end_lng = serializers.FloatField(required=False, allow_null=True)
    request_otp = serializers.BooleanField(required=False, default=False)
    # Optional additive F1 Area Ledger fields (accepted or omitted freely by old clients)
    claimed_area_value = serializers.DecimalField(
        max_digits=10, decimal_places=4, min_value=Decimal("0.01"), required=False, allow_null=True
    )
    claimed_unit = serializers.CharField(
        max_length=10, required=False, allow_blank=True, allow_null=True
    )
    measured_area_acres = serializers.DecimalField(
        max_digits=10, decimal_places=2, min_value=Decimal("0.01"), required=False, allow_null=True
    )
    area_source = serializers.ChoiceField(
        choices=["manual", "gps", "estimate"], required=False, allow_null=True
    )
    gps_track_summary = serializers.JSONField(required=False, allow_null=True)
    payload_version = serializers.IntegerField(min_value=1, required=False, default=1)


class ConfirmSerializer(serializers.Serializer):
    method = serializers.ChoiceField(choices=Job.ConfirmMethod.choices)
    otp = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    reason = serializers.CharField(required=False, allow_blank=True, allow_null=True)


class DisputeSerializer(serializers.Serializer):
    reason = serializers.CharField(required=False, allow_blank=True)
    dispute_note = serializers.CharField(required=False, allow_blank=True)


class IdleOverrideSerializer(serializers.Serializer):
    id = serializers.IntegerField(required=False)
    idle_event_id = serializers.IntegerField(required=False)
    billable = serializers.BooleanField(required=False)


class ResolveSerializer(serializers.Serializer):
    reason = serializers.CharField()
    final_area_acres = serializers.DecimalField(
        max_digits=10, decimal_places=2, required=False, allow_null=True, min_value=Decimal("0.01")
    )
    idle_overrides = IdleOverrideSerializer(many=True, required=False, default=list)


# --------------------------------------------------------------------------- payloads


def _s(value) -> str | None:
    if value is None:
        return None
    return str(value)


def _file_url(field_file) -> str | None:
    if not field_file:
        return None
    try:
        url = field_file.url
    except ValueError:
        return None
    request = getattr(field_file, "_request", None)
    if request is not None:
        return request.build_absolute_uri(url)
    return url


def idle_event_payload(ev: IdleEvent) -> dict:
    return {
        "id": ev.pk,
        "client_uuid": str(ev.client_uuid),
        "minutes": ev.minutes,
        "reason": ev.reason,
        "billable": ev.billable,
        "decided_by": ev.decided_by_id,
        "note": ev.note,
        "created_at": ev.created_at.isoformat() if ev.created_at else None,
    }


def invoice_payload(invoice) -> dict | None:
    if invoice is None:
        return None
    lines = []
    for line in invoice.lines.all():
        lines.append(
            {
                "description": line.description,
                "quantity": str(line.quantity),
                "unit": line.unit,
                "rate": str(line.rate),
                "amount": str(line.amount),
            }
        )
    return {
        "id": invoice.pk,
        "invoice_no": invoice.invoice_no,
        "issue_date": invoice.issue_date.isoformat(),
        "due_date": invoice.due_date.isoformat(),
        "total": str(invoice.total),
        "status": invoice.status,
        "balance_due": str(invoice.balance_due),
        "lines": lines,
    }


def fuel_payload(log: FuelLog) -> dict:
    job = log.job
    return {
        "id": log.pk,
        "client_uuid": str(log.client_uuid) if log.client_uuid else None,
        "machine": {"id": log.machine_id, "asset_code": log.machine.asset_code},
        "job_id": log.job_id,
        "booking_id": job.assignment.booking_id if job is not None else None,
        "litres": str(log.litres),
        "cost": str(log.cost),
        "hour_meter_at_fill": _s(log.hour_meter_at_fill),
        "filled_by": {
            "id": log.filled_by_id,
            "name": log.filled_by.name,
            "role": log.filled_by.role,
        },
        "filled_at": log.filled_at.isoformat(),
    }


def job_payload(job: Job) -> dict:
    assignment = job.assignment
    booking = assignment.booking
    farmer = booking.farmer
    field = booking.field
    service = booking.service_type
    machine = assignment.machine or assignment.implement
    warnings: list[str] = []
    if (
        job.recorded_area_acres is not None
        and job.claimed_area_acres is not None
        and job.claimed_area_acres > 0
        and job.recorded_area_acres > job.claimed_area_acres * Decimal("1.2")
    ):
        warnings.append("Recorded area is more than 120% of the claimed area.")
    invoice = getattr(job, "invoice", None)
    payload = {
        "id": job.pk,
        "client_uuid": str(job.client_uuid),
        "status": job.status,
        "status_label": job.get_status_display(),
        "assignment_id": assignment.pk,
        "booking_id": booking.token_no,
        "farmer": {"id": farmer.pk, "name": farmer.name, "phone": farmer.phone},
        "field": {
            "id": field.pk,
            "label": field.label,
            "village": field.village.name if field.village_id else None,
            "area_acres": str(field.area_acres),
            "entered_value": _s(field.entered_value),
            "entered_unit": field.entered_unit,
        },
        "service": {
            "code": service.code,
            "name": service.name,
            "name_hi": service.name_hi,
            "pricing_unit": service.pricing_unit,
        },
        "machine": (
            {
                "id": machine.pk,
                "asset_code": machine.asset_code,
                "machine_type": machine.machine_type,
                "kind": machine.kind,
            }
            if machine
            else None
        ),
        "implement": (
            {"id": assignment.implement.pk, "asset_code": assignment.implement.asset_code}
            if assignment.implement
            else None
        ),
        "operator": (
            {
                "id": assignment.operator.pk,
                "name": assignment.operator.name,
            }
            if assignment.operator
            else None
        ),
        "started_at": job.started_at.isoformat(),
        "ended_at": job.ended_at.isoformat() if job.ended_at else None,
        "start_hour_meter": str(job.start_hour_meter),
        "end_hour_meter": _s(job.end_hour_meter),
        "claimed_area_acres": _s(job.claimed_area_acres),
        "recorded_area_acres": _s(job.recorded_area_acres),
        "final_area_acres": _s(job.final_area_acres),
        "area_method": job.area_method,
        # Additive F1 Area Ledger fields (null/default when flag OFF)
        "claimed_area_value": _s(job.claimed_area_value),
        "claimed_unit": job.claimed_unit,
        "measured_area_acres": _s(job.measured_area_acres),
        "area_source": job.area_source,
        "tolerance_pct": _s(job.tolerance_pct),
        "billed_area_acres": _s(job.billed_area_acres),
        "area_dispute": job.area_dispute,
        "gps_track_summary": job.gps_track_summary,
        "payload_version": job.payload_version,
        "start_lat": job.start_lat,
        "start_lng": job.start_lng,
        "end_lat": job.end_lat,
        "end_lng": job.end_lng,
        "start_meter_photo": _file_url(job.start_meter_photo),
        "finish_photo": _file_url(job.finish_photo),
        "confirmed_by_farmer_at": (
            job.confirmed_by_farmer_at.isoformat() if job.confirmed_by_farmer_at else None
        ),
        "confirm_method": job.confirm_method,
        "discrepancy_flag": job.discrepancy_flag,
        "meter_gap_flag": job.meter_gap_flag,
        "otp_expires_at": job.otp_expires_at.isoformat() if job.otp_expires_at else None,
        "dispute_note": job.dispute_note,
        "resolution_note": job.resolution_note,
        "resolved_by": job.resolved_by_id,
        "idle_events": [idle_event_payload(ev) for ev in job.idle_events.all()],
        "invoice": (
            {
                "id": invoice.pk,
                "invoice_no": invoice.invoice_no,
                "total": str(invoice.total),
                "status": invoice.status,
            }
            if invoice is not None
            else None
        ),
        "warnings": warnings,
        "created_at": job.created_at.isoformat() if job.created_at else None,
    }
    if hasattr(job, "_reaper_booking"):
        reaper = job._reaper_booking  # type: ignore[attr-defined]
        payload["reaper_booking"] = (
            {"id": reaper.pk, "status": reaper.status, "service": "STRAW_REAPER"}
            if reaper is not None
            else None
        )
    if hasattr(job, "_service_due"):
        payload["service_due"] = job._service_due  # type: ignore[attr-defined]
    return payload


def assignment_payload(assignment) -> dict:
    booking = assignment.booking
    farmer = booking.farmer
    field = booking.field
    service = booking.service_type
    job = getattr(assignment, "job", None)
    return {
        "id": assignment.pk,
        "status": assignment.status,
        "work_start": assignment.work_period.lower.isoformat(),
        "work_end": assignment.work_period.upper.isoformat(),
        "booking": {
            "id": booking.token_no,
            "token_no": booking.token_no,
            "status": booking.status,
            "service": {
                "code": service.code,
                "name": service.name,
                "name_hi": service.name_hi,
                "pricing_unit": service.pricing_unit,
            },
            "crop": booking.crop,
            "notes": booking.notes,
        },
        "farmer": {
            "id": farmer.pk,
            "name": farmer.name,
            "phone": farmer.phone,
            "village": farmer.village.name if farmer.village_id else None,
        },
        "field": {
            "id": field.pk,
            "label": field.label,
            "village": field.village.name if field.village_id else None,
            "area_acres": str(field.area_acres),
            "entered_value": _s(field.entered_value),
            "entered_unit": field.entered_unit,
            "lat": field.village.lat if field.village_id else None,
            "lng": field.village.lng if field.village_id else None,
        },
        "machine": (
            {"id": assignment.machine.pk, "asset_code": assignment.machine.asset_code}
            if assignment.machine
            else None
        ),
        "implement": (
            {"id": assignment.implement.pk, "asset_code": assignment.implement.asset_code}
            if assignment.implement
            else None
        ),
        "job": (
            {
                "id": job.pk,
                "status": job.status,
                "client_uuid": str(job.client_uuid),
                "started_at": job.started_at.isoformat() if job.started_at else None,
                "ended_at": job.ended_at.isoformat() if job.ended_at else None,
                "discrepancy_flag": job.discrepancy_flag,
                "meter_gap_flag": job.meter_gap_flag,
            }
            if job is not None
            else None
        ),
        "cancel_reason": assignment.cancel_reason,
    }


__all__ = [
    "ConfirmSerializer",
    "DisputeSerializer",
    "FuelCreateSerializer",
    "IdleCreateSerializer",
    "JobFinishSerializer",
    "JobStartSerializer",
    "ResolveSerializer",
    "assignment_payload",
    "fuel_payload",
    "idle_event_payload",
    "invoice_payload",
    "job_payload",
]
