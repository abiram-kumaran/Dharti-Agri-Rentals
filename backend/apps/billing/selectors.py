"""Billing read side: rate resolution, invoices, ledger statement, receivables and pay."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from apps.billing.models import (
    Invoice,
    LedgerAccount,
    LedgerEntry,
    OperatorTimeEntry,
)
from apps.catalog.models import GroupRate, ServiceType
from apps.common.money import ZERO, quantize_money, to_decimal
from apps.scheduling.allocator import ZONE
from django.db.models import Q, QuerySet, Sum

UNPAID_STATUSES = (Invoice.Status.UNPAID, Invoice.Status.PARTIAL)


def resolve_rate(
    farmer, service_type: ServiceType, on_date: date | None = None, group=None
) -> tuple[object, str]:
    """Group-rate hook (docs/04 §4.1): group rate valid on the job date else base rate.

    Returns ``(rate, source)`` where source is ``"group"`` or ``"base"``. A group rate is
    valid when ``valid_from <= on_date`` and ``(valid_to is NULL or valid_to >= on_date)``;
    the latest ``valid_from`` wins. When ``group`` is not given, the farmer's memberships
    are checked in id order.
    """
    on_date = on_date or date.today()
    if group is not None:
        groups = [group]
    else:
        groups = [
            membership.group
            for membership in farmer.group_memberships.select_related("group").order_by("id")
        ]
    for candidate in groups:
        row = (
            GroupRate.objects.filter(
                group=candidate, service_type=service_type, valid_from__lte=on_date
            )
            .filter(Q(valid_to__isnull=True) | Q(valid_to__gte=on_date))
            .order_by("-valid_from")
            .first()
        )
        if row is not None:
            return quantize_money(row.rate), "group"
    return quantize_money(service_type.base_rate), "base"


# --------------------------------------------------------------------------- invoices


def get_invoice(invoice_id) -> Invoice | None:
    return (
        Invoice.objects.select_related(
            "farmer__village",
            "job__assignment__booking__service_type",
            "job__assignment__machine",
            "checkout__tool",
        )
        .prefetch_related("lines", "payments__received_by", "reminders")
        .filter(pk=invoice_id)
        .first()
    )


def list_invoices(
    *,
    status: str | None = None,
    farmer=None,
    farmer_id: int | None = None,
    overdue: bool = False,
    due_before: date | None = None,
) -> QuerySet[Invoice]:
    qs = Invoice.objects.select_related("farmer__village", "job", "checkout").prefetch_related(
        "lines", "payments"
    )
    if status:
        qs = qs.filter(status=status)
    if farmer is not None:
        qs = qs.filter(farmer=farmer)
    if farmer_id:
        qs = qs.filter(farmer_id=farmer_id)
    if overdue:
        qs = qs.filter(status__in=UNPAID_STATUSES, due_date__lt=date.today())
    if due_before:
        qs = qs.filter(due_date__lte=due_before, status__in=UNPAID_STATUSES)
    return qs.order_by("-issue_date", "-id")


def prefetched_paid_total(invoice: Invoice) -> Decimal:
    """Sum payments without a query when ``payments`` is prefetched."""
    if "payments" in getattr(invoice, "_prefetched_objects_cache", {}):
        rows = invoice.payments.all()
        return quantize_money(sum((to_decimal(p.amount) for p in rows), ZERO))
    total = invoice.payments.aggregate(s=Sum("amount"))["s"] or ZERO
    return quantize_money(total)


def invoice_balance(invoice: Invoice) -> Decimal:
    return quantize_money(to_decimal(invoice.total) - prefetched_paid_total(invoice))


def next_reminder_level(invoice: Invoice) -> int | None:
    sent = set(invoice.reminders.values_list("level", flat=True))
    for level in (1, 2, 3):
        if level not in sent:
            return level
    return None


# --------------------------------------------------------------------------- ledger statement


def farmer_statement(farmer) -> dict:
    """Farmer khata: ledger entries in chronological order + DUES/DEPOSIT balances."""
    entries = list(
        LedgerEntry.objects.filter(farmer=farmer)
        .select_related("created_by")
        .order_by("created_at", "id")
    )
    balances: dict[str, Decimal] = {}
    for account in LedgerAccount.values:
        total = sum((to_decimal(e.amount) for e in entries if e.account == account), ZERO)
        balances[account] = quantize_money(total)
    return {"farmer": farmer, "entries": entries, "balances": balances}


# --------------------------------------------------------------------------- receivables


def _bucket_for_age(age_days: int) -> str:
    if age_days <= 30:
        return "bucket_0_30"
    if age_days <= 60:
        return "bucket_31_60"
    return "bucket_60_plus"


def receivables(*, group_by: str = "village", as_of: date | None = None) -> dict:
    """Outstanding dues grouped by village or farmer, with aging buckets by issue date."""
    today = as_of or date.today()
    rows = (
        Invoice.objects.filter(status__in=UNPAID_STATUSES)
        .select_related("farmer__village")
        .prefetch_related("payments")
    )
    buckets: dict[tuple, dict] = {}
    grand_total = quantize_money(0)
    for invoice in rows:
        due_amt = invoice_balance(invoice)
        if due_amt <= 0:
            continue
        age = max(0, (today - invoice.issue_date).days)
        bucket = _bucket_for_age(age)
        if group_by == "farmer":
            key = invoice.farmer_id
            if key not in buckets:
                buckets[key] = {
                    "farmer_id": invoice.farmer_id,
                    "farmer": invoice.farmer.name,
                    "village": invoice.farmer.village.name,
                    "bucket_0_30": ZERO,
                    "bucket_31_60": ZERO,
                    "bucket_60_plus": ZERO,
                    "total": ZERO,
                }
        else:
            key = invoice.farmer.village_id
            if key not in buckets:
                buckets[key] = {
                    "village_id": invoice.farmer.village_id,
                    "village": invoice.farmer.village.name,
                    "bucket_0_30": ZERO,
                    "bucket_31_60": ZERO,
                    "bucket_60_plus": ZERO,
                    "total": ZERO,
                }
        buckets[key][bucket] = quantize_money(buckets[key][bucket] + due_amt)
        buckets[key]["total"] = quantize_money(buckets[key]["total"] + due_amt)
        grand_total = quantize_money(grand_total + due_amt)
    ordered = sorted(buckets.values(), key=lambda row: (-row["total"], row.get("village", "")))
    return {
        "group_by": group_by,
        "as_of": today.isoformat(),
        "results": ordered,
        "total": grand_total,
    }


# --------------------------------------------------------------------------- operator pay


def operator_pay(operator, period: str) -> dict:
    entries = list(
        OperatorTimeEntry.objects.filter(operator=operator, pay_period=period)
        .select_related("job__assignment__booking__service_type")
        .order_by("job__started_at", "id")
    )
    total_hours = quantize_money(sum((to_decimal(e.hours) for e in entries), ZERO))
    total_amount = quantize_money(sum((to_decimal(e.amount) for e in entries), ZERO))
    unpaid_amount = quantize_money(
        sum((to_decimal(e.amount) for e in entries if e.paid_on is None), ZERO)
    )
    return {
        "operator": operator,
        "period": period,
        "entries": entries,
        "total_hours": total_hours,
        "total_amount": total_amount,
        "unpaid_amount": unpaid_amount,
    }


def operator_pay_periods(operator) -> list[str]:
    return list(
        OperatorTimeEntry.objects.filter(operator=operator)
        .values_list("pay_period", flat=True)
        .distinct()
        .order_by("-pay_period")
    )


# --------------------------------------------------------------------------- reminders helper


def invoices_due_for_reminders(now=None) -> QuerySet[Invoice]:
    """Unpaid/partial invoices whose due date has arrived (reminder scan candidates)."""
    today = now.astimezone(ZONE).date() if now is not None else date.today()
    return (
        Invoice.objects.filter(status__in=UNPAID_STATUSES, due_date__lte=today)
        .select_related("farmer")
        .prefetch_related("payments", "reminders")
        .order_by("due_date", "id")
    )


def reminder_days() -> list[int]:
    from apps.accounts.selectors import get_setting

    return [int(v) for v in get_setting("REMINDER_DAYS")]


__all__ = [
    "UNPAID_STATUSES",
    "farmer_statement",
    "get_invoice",
    "invoice_balance",
    "invoices_due_for_reminders",
    "list_invoices",
    "next_reminder_level",
    "operator_pay",
    "operator_pay_periods",
    "prefetched_paid_total",
    "receivables",
    "reminder_days",
    "resolve_rate",
]
