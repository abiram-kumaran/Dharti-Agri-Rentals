"""Billing request serializers and response payload builders."""

from __future__ import annotations

from apps.billing import selectors
from apps.billing.models import Invoice, OperatorTimeEntry, Payment, Reminder
from apps.common.money import ZERO, quantize_money, to_decimal
from rest_framework import serializers

PAYMENT_METHOD_CHOICES = [
    (value, label) for value, label in Payment.Method.choices if value != Payment.Method.DEPOSIT
]


class PaymentCreateSerializer(serializers.Serializer):
    invoice_id = serializers.IntegerField()
    amount = serializers.DecimalField(max_digits=12, decimal_places=2)
    method = serializers.ChoiceField(choices=PAYMENT_METHOD_CHOICES)
    reference = serializers.CharField(required=False, allow_blank=True, default="")
    idempotency_key = serializers.UUIDField()
    paid_at = serializers.DateTimeField(required=False, allow_null=True)


class SendReminderSerializer(serializers.Serializer):
    level = serializers.IntegerField(required=False, min_value=1, max_value=3)


class MarkOperatorPaidSerializer(serializers.Serializer):
    period = serializers.RegexField(r"^\d{4}-(0[1-9]|1[0-2])$")


class LedgerEntrySerializer(serializers.Serializer):
    id = serializers.IntegerField()
    account = serializers.CharField()
    entry_type = serializers.CharField()
    amount = serializers.DecimalField(max_digits=12, decimal_places=2)
    ref_type = serializers.CharField()
    ref_id = serializers.CharField()
    created_at = serializers.DateTimeField()
    created_by_name = serializers.SerializerMethodField()

    def get_created_by_name(self, obj) -> str | None:
        return obj.created_by.name if obj.created_by else None


# --------------------------------------------------------------------------- payloads


def farmer_brief(farmer) -> dict:
    return {
        "id": farmer.pk,
        "name": farmer.name,
        "phone": farmer.phone,
        "village": farmer.village.name if farmer.village_id else None,
    }


def line_payload(line) -> dict:
    return {
        "id": line.pk,
        "description": line.description,
        "quantity": str(line.quantity),
        "unit": line.unit,
        "rate": str(line.rate),
        "amount": str(line.amount),
    }


def payment_payload(payment: Payment) -> dict:
    return {
        "id": payment.pk,
        "invoice_id": payment.invoice_id,
        "amount": str(payment.amount),
        "method": payment.method,
        "reference": payment.reference,
        "paid_at": payment.paid_at.isoformat() if payment.paid_at else None,
        "received_by": (
            {"id": payment.received_by_id, "name": payment.received_by.name}
            if payment.received_by_id and getattr(payment, "received_by", None)
            else None
        ),
        "idempotency_key": str(payment.idempotency_key),
    }


def reminder_payload(reminder: Reminder) -> dict:
    return {
        "id": reminder.pk,
        "invoice_id": reminder.invoice_id,
        "level": reminder.level,
        "sent_at": reminder.sent_at.isoformat(),
    }


def invoice_payload(invoice: Invoice, *, with_lines: bool = True) -> dict:
    paid = selectors.prefetched_paid_total(invoice)
    balance = quantize_money(to_decimal(invoice.total) - paid)
    lines = sorted(invoice.lines.all(), key=lambda line: line.pk or 0)
    payments = sorted(invoice.payments.all(), key=lambda payment: payment.pk or 0)
    payload = {
        "id": invoice.pk,
        "invoice_no": invoice.invoice_no,
        "farmer": farmer_brief(invoice.farmer),
        "job_id": invoice.job_id,
        "checkout_id": invoice.checkout_id,
        "issue_date": invoice.issue_date.isoformat(),
        "due_date": invoice.due_date.isoformat(),
        "total": str(invoice.total),
        "paid_total": str(paid),
        "balance_due": str(balance),
        "status": invoice.status,
        "created_at": invoice.created_at.isoformat() if invoice.created_at else None,
    }
    if with_lines:
        payload["lines"] = [line_payload(line) for line in lines]
        payload["payments"] = [payment_payload(payment) for payment in payments]
    return payload


def operator_time_payload(entry: OperatorTimeEntry) -> dict:
    job = entry.job
    booking = job.assignment.booking
    return {
        "id": entry.pk,
        "job_id": entry.job_id,
        "hours": str(entry.hours),
        "rate": str(entry.rate),
        "amount": str(entry.amount),
        "pay_period": entry.pay_period,
        "paid_on": entry.paid_on.isoformat() if entry.paid_on else None,
        "service": booking.service_type.name,
    }


def operator_pay_payload(summary: dict) -> dict:
    operator = summary["operator"]
    return {
        "operator": {
            "id": operator.pk,
            "name": operator.name,
            "hourly_wage": str(operator.hourly_wage),
        },
        "period": summary["period"],
        "total_hours": str(summary["total_hours"]),
        "total_amount": str(summary["total_amount"]),
        "unpaid_amount": str(summary["unpaid_amount"]),
        "entries": [operator_time_payload(entry) for entry in summary["entries"]],
    }


def receivables_payload(result: dict) -> dict:
    rows = []
    for row in result["results"]:
        item = dict(row)
        for key in ("total",):
            item[key] = str(item[key])
        if "bucket_0_30" in item:
            for key in ("bucket_0_30", "bucket_31_60", "bucket_60_plus"):
                item[key] = str(item[key])
        rows.append(item)
    return {
        "group_by": result["group_by"],
        "as_of": result["as_of"],
        "total": str(result["total"]),
        "results": rows,
    }


__all__ = [
    "LedgerEntrySerializer",
    "MarkOperatorPaidSerializer",
    "PaymentCreateSerializer",
    "SendReminderSerializer",
    "farmer_brief",
    "invoice_payload",
    "line_payload",
    "operator_pay_payload",
    "payment_payload",
    "receivables_payload",
    "reminder_payload",
    "ZERO",
]
