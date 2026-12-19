"""Tools request serializers and payload builders."""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

from apps.tools.models import Condition, ToolCheckout, ToolItem
from apps.tools.services import days_late_between, rental_days_between, settlement_for
from django.utils import timezone
from rest_framework import serializers


class ToolCheckoutCreateSerializer(serializers.Serializer):
    farmer_id = serializers.IntegerField()
    due_at = serializers.DateTimeField(required=False)
    out_at = serializers.DateTimeField(required=False, allow_null=True)
    days = serializers.IntegerField(required=False, min_value=1, max_value=60)
    out_condition = serializers.ChoiceField(
        choices=Condition.choices, required=False, default=Condition.GOOD
    )
    condition_notes = serializers.CharField(required=False, allow_blank=True, default="")
    override_reason = serializers.CharField(required=False, allow_blank=True, allow_null=True)

    def validate(self, attrs):
        if not attrs.get("due_at") and not attrs.get("days"):
            raise serializers.ValidationError(
                {"due_at": ["Provide due_at or days for the rental period."]}
            )
        out_at = attrs.get("out_at") or timezone.now()
        if not attrs.get("due_at") and attrs.get("days"):
            attrs["due_at"] = out_at + timedelta(days=attrs["days"])
        return attrs


class ToolReturnSerializer(serializers.Serializer):
    in_condition = serializers.ChoiceField(choices=Condition.choices)
    in_at = serializers.DateTimeField(required=False, allow_null=True)
    condition_notes = serializers.CharField(required=False, allow_blank=True, default="")
    damage_charge = serializers.DecimalField(
        max_digits=12, decimal_places=2, required=False, allow_null=True, min_value=Decimal("0")
    )


def tool_payload(tool: ToolItem) -> dict:
    return {
        "id": tool.pk,
        "asset_code": tool.asset_code,
        "tool_type": tool.tool_type,
        "tool_type_label": tool.get_tool_type_display(),
        "status": tool.status,
        "deposit": str(tool.deposit),
        "replacement_value": (
            str(tool.replacement_value) if tool.replacement_value is not None else None
        ),
    }


def _invoice_payload(invoice) -> dict | None:
    if invoice is None:
        return None
    return {
        "id": invoice.pk,
        "invoice_no": invoice.invoice_no,
        "issue_date": invoice.issue_date.isoformat(),
        "due_date": invoice.due_date.isoformat(),
        "total": str(invoice.total),
        "status": invoice.status,
        "balance_due": str(invoice.balance_due),
        "lines": [
            {
                "description": line.description,
                "quantity": str(line.quantity),
                "unit": line.unit,
                "rate": str(line.rate),
                "amount": str(line.amount),
            }
            for line in invoice.lines.all()
        ],
    }


def checkout_payload(checkout: ToolCheckout, *, now=None) -> dict:
    moment = now or timezone.now()
    is_open = checkout.in_at is None
    if is_open:
        days_late = days_late_between(checkout.due_at, moment)
    else:
        days_late = checkout.days_late or 0
    overdue = is_open and checkout.due_at < moment
    invoice = getattr(checkout, "invoice", None)
    rental_days = rental_days_between(checkout.out_at, checkout.due_at)
    payload = {
        "id": checkout.pk,
        "tool": {
            "id": checkout.tool_id,
            "asset_code": checkout.tool.asset_code,
            "tool_type": checkout.tool.tool_type,
        },
        "farmer": {
            "id": checkout.farmer_id,
            "name": checkout.farmer.name,
            "phone": checkout.farmer.phone,
            "village": (checkout.farmer.village.name if checkout.farmer.village_id else None),
        },
        "out_at": checkout.out_at.isoformat(),
        "due_at": checkout.due_at.isoformat(),
        "in_at": checkout.in_at.isoformat() if checkout.in_at else None,
        "out_condition": checkout.out_condition,
        "in_condition": checkout.in_condition,
        "condition_notes": checkout.condition_notes,
        "deposit_held": str(checkout.deposit_held),
        "rental_days": rental_days,
        "days_late": days_late,
        "overdue": overdue,
        "late_fee": str(checkout.late_fee) if checkout.late_fee is not None else None,
        "damage_charge": (
            str(checkout.damage_charge) if checkout.damage_charge is not None else None
        ),
        "refund_amount": (
            str(checkout.refund_amount) if checkout.refund_amount is not None else None
        ),
        "checked_out_by": checkout.checked_out_by_id,
        "checked_in_by": checkout.checked_in_by_id,
        "created_at": checkout.created_at.isoformat() if checkout.created_at else None,
        "invoice": _invoice_payload(invoice),
    }
    if not is_open:
        payload["settlement"] = settlement_for(checkout)
    return payload


__all__ = [
    "ToolCheckoutCreateSerializer",
    "ToolReturnSerializer",
    "checkout_payload",
    "tool_payload",
]
