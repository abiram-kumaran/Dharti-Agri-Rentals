"""Maintenance request serializers and response payload builders."""

from __future__ import annotations

from decimal import Decimal

from apps.maintenance.models import (
    Breakdown,
    Loan,
    PartUsage,
    ServiceRecord,
    SparePart,
    SubsidyClaim,
)
from apps.maintenance.selectors import due_status_for_machine
from rest_framework import serializers

# --------------------------------------------------------------------------- requests


class ServiceRecordCreateSerializer(serializers.Serializer):
    machine_id = serializers.IntegerField()
    kind = serializers.ChoiceField(choices=ServiceRecord.Kind.choices)
    done_at_hours = serializers.DecimalField(
        max_digits=10, decimal_places=2, min_value=Decimal("0")
    )
    done_on = serializers.DateField()
    cost = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0"))
    notes = serializers.CharField(required=False, allow_blank=True, default="")
    mechanic_id = serializers.IntegerField(required=False, allow_null=True)


class BreakdownCreateSerializer(serializers.Serializer):
    machine_id = serializers.IntegerField()
    description = serializers.CharField()
    job_id = serializers.IntegerField(required=False, allow_null=True)
    required_part_id = serializers.IntegerField(required=False, allow_null=True)
    reported_at = serializers.DateTimeField(required=False, allow_null=True)


class BreakdownUpdateSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=Breakdown.Status.choices, required=False)
    description = serializers.CharField(required=False)
    required_part_id = serializers.IntegerField(required=False, allow_null=True)
    reason = serializers.CharField(required=False, allow_blank=True, default="")
    note = serializers.CharField(required=False, allow_blank=True, default="")


class PartCreateSerializer(serializers.Serializer):
    name = serializers.CharField()
    part_no = serializers.CharField()
    qty_on_hand = serializers.IntegerField(required=False, default=0, min_value=0)
    reorder_level = serializers.IntegerField(required=False, default=0, min_value=0)
    unit_cost = serializers.DecimalField(
        max_digits=12, decimal_places=2, required=False, allow_null=True, min_value=Decimal("0")
    )


class PartUpdateSerializer(serializers.Serializer):
    name = serializers.CharField(required=False)
    part_no = serializers.CharField(required=False)
    qty_on_hand = serializers.IntegerField(required=False, min_value=0)
    reorder_level = serializers.IntegerField(required=False, min_value=0)
    unit_cost = serializers.DecimalField(
        max_digits=12, decimal_places=2, required=False, allow_null=True, min_value=Decimal("0")
    )


class PartUseSerializer(serializers.Serializer):
    machine_id = serializers.IntegerField()
    qty = serializers.IntegerField(min_value=1)
    breakdown_id = serializers.IntegerField(required=False, allow_null=True)
    used_on = serializers.DateField(required=False, allow_null=True)


class SubsidyClaimCreateSerializer(serializers.Serializer):
    machine_id = serializers.IntegerField()
    scheme = serializers.CharField()
    percent = serializers.DecimalField(
        max_digits=5,
        decimal_places=2,
        required=False,
        default=Decimal("40"),
        min_value=Decimal("0"),
        max_value=Decimal("100"),
    )
    eligible_cost = serializers.DecimalField(
        max_digits=12, decimal_places=2, min_value=Decimal("0")
    )
    claim_amount = serializers.DecimalField(
        max_digits=12, decimal_places=2, required=False, allow_null=True, min_value=Decimal("0")
    )
    cap_note = serializers.CharField(required=False, allow_blank=True, default="")


# --------------------------------------------------------------------------- payloads


def service_record_payload(record: ServiceRecord) -> dict:
    machine = getattr(record, "_machine", record.machine)
    return {
        "id": record.pk,
        "machine": {
            "id": machine.pk,
            "asset_code": machine.asset_code,
            "machine_type": machine.machine_type,
        },
        "kind": record.kind,
        "done_at_hours": str(record.done_at_hours),
        "done_on": record.done_on.isoformat(),
        "cost": str(record.cost),
        "notes": record.notes,
        "mechanic": (
            {"id": record.mechanic_id, "name": record.mechanic.name} if record.mechanic_id else None
        ),
        "due_status": due_status_for_machine(machine),
        "created_at": record.created_at.isoformat() if record.created_at else None,
    }


def _breakdown_machine(breakdown: Breakdown):
    return getattr(breakdown, "_machine", breakdown.machine)


def breakdown_payload(breakdown: Breakdown) -> dict:
    machine = _breakdown_machine(breakdown)
    payload = {
        "id": breakdown.pk,
        "machine": {
            "id": machine.pk,
            "asset_code": machine.asset_code,
            "machine_type": machine.machine_type,
            "status": machine.status,
        },
        "job_id": breakdown.job_id,
        "reported_by": {
            "id": breakdown.reported_by_id,
            "name": breakdown.reported_by.name,
        },
        "reported_at": breakdown.reported_at.isoformat(),
        "description": breakdown.description,
        "required_part": (
            {
                "id": breakdown.required_part.pk,
                "name": breakdown.required_part.name,
                "part_no": breakdown.required_part.part_no,
                "qty_on_hand": breakdown.required_part.qty_on_hand,
            }
            if breakdown.required_part_id
            else None
        ),
        "status": breakdown.status,
        "resolved_at": breakdown.resolved_at.isoformat() if breakdown.resolved_at else None,
        "created_at": breakdown.created_at.isoformat() if breakdown.created_at else None,
    }
    if hasattr(breakdown, "_affected"):
        payload["affected_bookings"] = breakdown._affected  # type: ignore[attr-defined]
    if hasattr(breakdown, "_cancelled_jobs"):
        payload["cancelled_jobs"] = breakdown._cancelled_jobs  # type: ignore[attr-defined]
    if hasattr(breakdown, "_replan"):
        payload["replan"] = breakdown._replan  # type: ignore[attr-defined]
    return payload


def part_payload(part: SparePart) -> dict:
    return {
        "id": part.pk,
        "name": part.name,
        "part_no": part.part_no,
        "qty_on_hand": part.qty_on_hand,
        "reorder_level": part.reorder_level,
        "unit_cost": str(part.unit_cost) if part.unit_cost is not None else None,
        "low_stock": part.qty_on_hand <= part.reorder_level,
    }


def part_usage_payload(usage: PartUsage) -> dict:
    part = getattr(usage, "_part", usage.part)
    return {
        "id": usage.pk,
        "part": {
            "id": part.pk,
            "part_no": part.part_no,
            "name": part.name,
            "qty_on_hand": part.qty_on_hand,
            "reorder_level": part.reorder_level,
        },
        "machine": {
            "id": usage.machine_id,
            "asset_code": usage.machine.asset_code,
        },
        "qty": usage.qty,
        "breakdown_id": usage.breakdown_id,
        "used_on": usage.used_on.isoformat(),
        "created_at": usage.created_at.isoformat() if usage.created_at else None,
    }


def subsidy_claim_payload(claim: SubsidyClaim) -> dict:
    return {
        "id": claim.pk,
        "machine": {
            "id": claim.machine_id,
            "asset_code": claim.machine.asset_code,
        },
        "scheme": claim.scheme,
        "percent": str(claim.percent),
        "eligible_cost": str(claim.eligible_cost),
        "claim_amount": str(claim.claim_amount),
        "cap_note": claim.cap_note,
        "status": claim.status,
        "filed_on": claim.filed_on.isoformat() if claim.filed_on else None,
        "received_on": claim.received_on.isoformat() if claim.received_on else None,
        "created_at": claim.created_at.isoformat() if claim.created_at else None,
    }


def loan_payload(loan: Loan) -> dict:
    return {
        "id": loan.pk,
        "machine": {
            "id": loan.machine_id,
            "asset_code": loan.machine.asset_code,
        },
        "emi_amount": str(loan.emi_amount),
        "due_day": loan.due_day,
        "remaining_emis": loan.remaining_emis,
    }


__all__ = [
    "BreakdownCreateSerializer",
    "BreakdownUpdateSerializer",
    "PartCreateSerializer",
    "PartUpdateSerializer",
    "PartUseSerializer",
    "ServiceRecordCreateSerializer",
    "SubsidyClaimCreateSerializer",
    "breakdown_payload",
    "loan_payload",
    "part_payload",
    "part_usage_payload",
    "service_record_payload",
    "subsidy_claim_payload",
]
