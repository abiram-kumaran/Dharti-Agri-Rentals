"""Billing services used by PB (operations/tools).

C owns the billing slice; this module is a minimal, DB-transactional implementation of the
agreed cross-app contract so PB flows (job confirmation, tool settlement) can be built and
tested before C's pricing/payment engine lands:

  * ``price_job(job) -> dict`` (pure calculation, docs/04 §4.7)
  * ``create_invoice_for_job(job, actor=None)`` (one invoice per job, DUES ledger +total)
  * ``create_invoice_for_checkout(checkout, ...)`` + deposit ledger helpers (§4.8)
  * ``record_operator_time(job, actor=None)`` (wall-clock hours rounded to 0.25)
  * ``farmer_dues_balance(farmer)`` (DUES account balance)

All money is Decimal/ROUND_HALF_UP; invoice numbers come from the ``invoice_no_seq`` DB
sequence. C may extend/replace the internals while keeping these signatures.
"""

from __future__ import annotations

import uuid
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from apps.accounts.selectors import get_setting
from apps.billing import selectors
from apps.billing.models import (
    Invoice,
    InvoiceLine,
    LedgerAccount,
    LedgerEntry,
    LedgerEntryType,
    OperatorTimeEntry,
    Payment,
)
from apps.catalog.models import ServiceType
from apps.common.audit import audit
from apps.common.errors import ValidationFailed
from apps.common.money import ZERO, quantize_money, to_decimal
from apps.scheduling.allocator import ZONE
from django.db import IntegrityError, connection, transaction
from django.db.models import Sum
from django.utils import timezone

UNIT_LABELS = {"HOUR": "घंटे", "ACRE": "एकड़", "DAY": "दिन", "FLAT": ""}


def _round_to_step(value: Decimal, step: Decimal) -> Decimal:
    if step <= 0:
        return value
    units = (value / step).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    return units * step


def _job_date(job) -> date:
    moment = job.ended_at or job.started_at
    if moment is None:
        return timezone.localdate()
    return moment.astimezone(ZONE).date()


def price_job(job, *, final_area_acres=None, idle_events=None) -> dict:
    """Pure pricing calculation for one job (docs/04 §4.7).

    HOUR: ``qty = max(round((end_meter - start_meter) - non_billable_idle_hours, 0.25),
    MIN_BILLABLE_HOURS)`` · ACRE: ``qty = final_area_acres or recorded_area_acres``.
    One service line plus a ₹0 idle transparency line when idle events exist.
    """
    booking = job.assignment.booking
    service = booking.service_type
    farmer = booking.farmer
    on_date = _job_date(job)
    rate, rate_source = selectors.resolve_rate(farmer, service, on_date, group=booking.group)
    rate = quantize_money(rate)
    events = list(idle_events) if idle_events is not None else list(job.idle_events.all())
    total_idle_minutes = sum(ev.minutes for ev in events)
    non_billable_minutes = sum(ev.minutes for ev in events if ev.billable is False)
    non_billable_hours = Decimal(non_billable_minutes) / Decimal(60)

    lines: list[dict] = []
    if service.pricing_unit == ServiceType.PricingUnit.HOUR:
        if job.end_hour_meter is None:
            raise ValidationFailed(fields={"end_hour_meter": ["Finish the job before billing."]})
        meter_hours = to_decimal(job.end_hour_meter) - to_decimal(job.start_hour_meter)
        step = Decimal(str(get_setting("HOUR_ROUNDING")))
        min_hours = Decimal(str(get_setting("MIN_BILLABLE_HOURS")))
        raw_hours = meter_hours - non_billable_hours
        qty = max(_round_to_step(raw_hours, step), min_hours)
        qty = qty.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
        unit = InvoiceLine.Unit.HOUR
        amount = quantize_money(qty * rate)
        lines.append(
            {
                "description": service.name,
                "quantity": qty,
                "unit": unit,
                "rate": rate,
                "amount": amount,
            }
        )
    elif service.pricing_unit == ServiceType.PricingUnit.ACRE:
        area = final_area_acres if final_area_acres is not None else job.final_area_acres
        if area is None:
            area = job.recorded_area_acres
        if area is None:
            raise ValidationFailed(
                fields={"recorded_area_acres": ["Recorded area is required for acre billing."]}
            )
        qty = to_decimal(area).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
        unit = InvoiceLine.Unit.ACRE
        amount = quantize_money(qty * rate)
        lines.append(
            {
                "description": service.name,
                "quantity": qty,
                "unit": unit,
                "rate": rate,
                "amount": amount,
            }
        )
    else:
        qty = Decimal("1.0000")
        unit = InvoiceLine.Unit.FLAT
        amount = quantize_money(qty * rate)
        lines.append(
            {
                "description": service.name,
                "quantity": qty,
                "unit": unit,
                "rate": rate,
                "amount": amount,
            }
        )

    if total_idle_minutes:
        idle_qty = non_billable_hours.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
        lines.append(
            {
                "description": (
                    f"Idle time: {total_idle_minutes} min ({non_billable_minutes} min non-billable)"
                ),
                "quantity": idle_qty,
                "unit": InvoiceLine.Unit.HOUR,
                "rate": Decimal("0.00"),
                "amount": Decimal("0.00"),
            }
        )

    total = quantize_money(sum((line["amount"] for line in lines), ZERO))
    unit_label = UNIT_LABELS.get(unit, unit)
    qty_text = f"{qty} {unit_label}".strip()
    return {
        "rate": rate,
        "rate_source": rate_source,
        "pricing_unit": service.pricing_unit,
        "primary_quantity": qty,
        "primary_unit": unit,
        "primary_amount": amount,
        "lines": lines,
        "total": total,
        "service_name": service.name,
        "service_name_hi": service.name_hi or service.name,
        "qty_text": qty_text,
        "rate_display": str(rate),
        "total_idle_minutes": total_idle_minutes,
        "non_billable_idle_minutes": non_billable_minutes,
    }


def _next_invoice_no(issue_date: date) -> str:
    with connection.cursor() as cursor:
        cursor.execute("SELECT nextval('invoice_no_seq')")
        seq = cursor.fetchone()[0]
    return f"DAR-{issue_date.year}-{int(seq):06d}"


def _invoice_for_job_locked(job) -> Invoice | None:
    return Invoice.objects.filter(job_id=job.pk).first()


def get_invoice_for_job(job):
    """Return the invoice for a job (or None), with lines/payments prefetched."""
    return (
        Invoice.objects.select_related("farmer")
        .prefetch_related("lines", "payments")
        .filter(job_id=job.pk)
        .first()
    )


def get_invoice_for_checkout(checkout):
    return (
        Invoice.objects.select_related("farmer")
        .prefetch_related("lines", "payments")
        .filter(checkout_id=checkout.pk)
        .first()
    )


def create_invoice_for_job(job, *, actor=None, issue_date: date | None = None) -> Invoice:
    """Create (or return the existing) invoice + lines + DUES ledger row for a job."""
    with transaction.atomic():
        existing = _invoice_for_job_locked(job)
        if existing is not None:
            return existing
        issue_date = issue_date or timezone.localdate()
        pricing = price_job(job)
        due_days = int(get_setting("INVOICE_DUE_DAYS"))
        from datetime import timedelta

        due_date = issue_date + timedelta(days=due_days)
        invoice_no = _next_invoice_no(issue_date)
        booking = job.assignment.booking
        try:
            with transaction.atomic():
                invoice = Invoice.objects.create(
                    invoice_no=invoice_no,
                    farmer=booking.farmer,
                    job=job,
                    issue_date=issue_date,
                    due_date=due_date,
                    total=pricing["total"],
                    status=Invoice.Status.UNPAID,
                )
        except IntegrityError:
            existing = _invoice_for_job_locked(job)
            if existing is not None:
                return existing
            raise
        for line in pricing["lines"]:
            InvoiceLine.objects.create(
                invoice=invoice,
                description=line["description"],
                quantity=line["quantity"],
                unit=line["unit"],
                rate=line["rate"],
                amount=line["amount"],
            )
        LedgerEntry.objects.create(
            farmer=booking.farmer,
            account=LedgerAccount.DUES,
            entry_type=LedgerEntryType.INVOICE,
            amount=invoice.total,
            ref_type="invoice",
            ref_id=str(invoice.pk),
            created_by=actor if getattr(actor, "pk", None) else None,
        )
        audit(
            actor,
            "invoice",
            invoice.pk,
            "CREATE",
            after={
                "invoice_no": invoice.invoice_no,
                "job_id": job.pk,
                "total": str(invoice.total),
            },
        )
        return invoice


def record_operator_time(job, *, actor=None) -> OperatorTimeEntry | None:
    """Wall-clock time entry for the operator (paid for stuck time too), rounded to 0.25."""
    with transaction.atomic():
        existing = OperatorTimeEntry.objects.filter(job_id=job.pk).first()
        if existing is not None:
            return existing
        assignment = job.assignment
        operator = assignment.operator
        if operator is None:
            return None
        if job.ended_at is None:
            raise ValidationFailed(fields={"ended_at": ["Finish the job before confirmation."]})
        elapsed_seconds = Decimal(int((job.ended_at - job.started_at).total_seconds()))
        raw_hours = elapsed_seconds / Decimal(3600)
        step = Decimal(str(get_setting("HOUR_ROUNDING")))
        hours = _round_to_step(raw_hours, step)
        if hours <= 0:
            hours = step
        hours = hours.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        rate = to_decimal(operator.hourly_wage)
        amount = quantize_money(hours * rate)
        pay_period = job.ended_at.astimezone(ZONE).strftime("%Y-%m")
        entry = OperatorTimeEntry.objects.create(
            operator=operator,
            job=job,
            hours=hours,
            rate=rate,
            amount=amount,
            pay_period=pay_period,
        )
        audit(
            actor,
            "operator_time_entry",
            entry.pk,
            "CREATE",
            after={"job_id": job.pk, "hours": str(hours), "amount": str(amount)},
        )
        return entry


def farmer_balance(farmer, account: str = LedgerAccount.DUES) -> Decimal:
    rows = LedgerEntry.objects.filter(farmer=farmer, account=account).values_list(
        "amount", flat=True
    )
    return quantize_money(sum((to_decimal(a) for a in rows), ZERO))


def farmer_dues_balance(farmer) -> Decimal:
    return farmer_balance(farmer, LedgerAccount.DUES)


def farmer_deposit_balance(farmer) -> Decimal:
    return farmer_balance(farmer, LedgerAccount.DEPOSIT)


def record_deposit_received(checkout, *, actor=None) -> LedgerEntry:
    return LedgerEntry.objects.create(
        farmer=checkout.farmer,
        account=LedgerAccount.DEPOSIT,
        entry_type=LedgerEntryType.DEPOSIT_RECEIVED,
        amount=quantize_money(checkout.deposit_held),
        ref_type="tool_checkout",
        ref_id=str(checkout.pk),
        created_by=actor if getattr(actor, "pk", None) else None,
    )


def _tool_invoice_lines(
    *, rental_days: int, days_late: int, late_fee: Decimal, damage_charge: Decimal
) -> list[dict]:
    rental_rate = quantize_money(get_setting("TOOL_DAILY_RATE"))
    rental_amount = quantize_money(Decimal(rental_days) * rental_rate)
    lines = [
        {
            "description": f"Tool rental ({rental_days} day{'s' if rental_days != 1 else ''})",
            "quantity": Decimal(rental_days),
            "unit": InvoiceLine.Unit.DAY,
            "rate": rental_rate,
            "amount": rental_amount,
        }
    ]
    if days_late > 0:
        late_rate = quantize_money(get_setting("TOOL_LATE_FEE_PER_DAY"))
        lines.append(
            {
                "description": f"Late fee ({days_late} day{'s' if days_late != 1 else ''})",
                "quantity": Decimal(days_late),
                "unit": InvoiceLine.Unit.DAY,
                "rate": late_rate,
                "amount": quantize_money(late_fee),
            }
        )
    if damage_charge > 0:
        lines.append(
            {
                "description": "Damage / replacement charge",
                "quantity": Decimal("1.0000"),
                "unit": InvoiceLine.Unit.FLAT,
                "rate": quantize_money(damage_charge),
                "amount": quantize_money(damage_charge),
            }
        )
    return lines


def create_invoice_for_checkout(
    checkout,
    *,
    rental_days: int,
    days_late: int,
    late_fee: Decimal,
    damage_charge: Decimal,
    actor=None,
    issue_date: date | None = None,
) -> Invoice:
    """Create the single settlement invoice for a tool checkout plus its DUES row."""
    with transaction.atomic():
        existing = Invoice.objects.filter(checkout_id=checkout.pk).first()
        if existing is not None:
            return existing
        issue_date = issue_date or timezone.localdate()
        due_days = int(get_setting("INVOICE_DUE_DAYS"))
        from datetime import timedelta

        due_date = issue_date + timedelta(days=due_days)
        lines = _tool_invoice_lines(
            rental_days=rental_days,
            days_late=days_late,
            late_fee=late_fee,
            damage_charge=damage_charge,
        )
        total = quantize_money(sum((line["amount"] for line in lines), ZERO))
        invoice_no = _next_invoice_no(issue_date)
        try:
            with transaction.atomic():
                invoice = Invoice.objects.create(
                    invoice_no=invoice_no,
                    farmer=checkout.farmer,
                    checkout=checkout,
                    issue_date=issue_date,
                    due_date=due_date,
                    total=total,
                    status=Invoice.Status.UNPAID,
                )
        except IntegrityError:
            existing = Invoice.objects.filter(checkout_id=checkout.pk).first()
            if existing is not None:
                return existing
            raise
        for line in lines:
            InvoiceLine.objects.create(invoice=invoice, **line)
        LedgerEntry.objects.create(
            farmer=checkout.farmer,
            account=LedgerAccount.DUES,
            entry_type=LedgerEntryType.INVOICE,
            amount=total,
            ref_type="invoice",
            ref_id=str(invoice.pk),
            created_by=actor if getattr(actor, "pk", None) else None,
        )
        audit(
            actor,
            "invoice",
            invoice.pk,
            "CREATE",
            after={
                "invoice_no": invoice.invoice_no,
                "checkout_id": checkout.pk,
                "total": str(total),
            },
        )
        return invoice


def recompute_invoice_status(invoice: Invoice) -> Invoice:
    paid = invoice.payments.aggregate(total=Sum("amount"))["total"] or ZERO
    paid = quantize_money(paid)
    if paid <= 0:
        status = Invoice.Status.UNPAID
    elif paid < invoice.total:
        status = Invoice.Status.PARTIAL
    else:
        status = Invoice.Status.PAID
    if invoice.status != status:
        invoice.status = status
        invoice.save(update_fields=["status"])
    return invoice


def apply_deposit_to_invoice(invoice, checkout, *, damage_charge: Decimal, actor=None) -> dict:
    """Apply deposit to damage, refund the remainder and recompute invoice status (4.8)."""
    with transaction.atomic():
        invoice = Invoice.objects.select_for_update().get(pk=invoice.pk)
        deposit_held = quantize_money(checkout.deposit_held)
        damage_charge = quantize_money(damage_charge)
        applied = min(deposit_held, damage_charge)
        refund = quantize_money(deposit_held - applied)
        actor_ref = actor if getattr(actor, "pk", None) else None
        ref_id = str(checkout.pk)
        if applied > 0:
            Payment.objects.create(
                invoice=invoice,
                amount=applied,
                method=Payment.Method.DEPOSIT,
                reference=f"checkout:{checkout.pk}",
                paid_at=timezone.now(),
                received_by=actor_ref,
                idempotency_key=uuid.uuid4(),
            )
            LedgerEntry.objects.create(
                farmer=checkout.farmer,
                account=LedgerAccount.DEPOSIT,
                entry_type=LedgerEntryType.DEPOSIT_APPLIED,
                amount=-applied,
                ref_type="tool_checkout",
                ref_id=ref_id,
                created_by=actor_ref,
            )
            LedgerEntry.objects.create(
                farmer=checkout.farmer,
                account=LedgerAccount.DUES,
                entry_type=LedgerEntryType.DEPOSIT_APPLIED,
                amount=-applied,
                ref_type="tool_checkout",
                ref_id=ref_id,
                created_by=actor_ref,
            )
        if refund > 0:
            LedgerEntry.objects.create(
                farmer=checkout.farmer,
                account=LedgerAccount.DEPOSIT,
                entry_type=LedgerEntryType.DEPOSIT_REFUNDED,
                amount=-refund,
                ref_type="tool_checkout",
                ref_id=ref_id,
                created_by=actor_ref,
            )
        recompute_invoice_status(invoice)
        return {"applied": applied, "refund": refund}


__all__ = [
    "apply_deposit_to_invoice",
    "create_invoice_for_checkout",
    "create_invoice_for_job",
    "farmer_balance",
    "farmer_deposit_balance",
    "farmer_dues_balance",
    "get_invoice_for_checkout",
    "get_invoice_for_job",
    "price_job",
    "recompute_invoice_status",
    "record_deposit_received",
    "record_operator_time",
]
