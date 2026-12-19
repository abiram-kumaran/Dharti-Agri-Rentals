"""Billing services: pricing, invoices, payments, append-only ledger, reminders, pay.

Money is Decimal/ROUND_HALF_UP everywhere; invoice numbers come from the ``invoice_no_seq``
DB sequence. ``price_job`` is a pure calculation from the job's data (docs/04 §4.7);
``record_payment`` locks the invoice row so concurrent payments can never exceed the total
or double-pay on the same ``idempotency_key`` (docs/04 §4.10, T8). Ledger rows are insert-only
(DB trigger); corrections are reversing ``ADJUSTMENT`` entries.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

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
    Reminder,
)
from apps.catalog.models import ServiceType
from apps.common.audit import audit
from apps.common.errors import BusinessRuleError, NotFound, ValidationFailed
from apps.common.money import ZERO, quantize_money, to_decimal
from apps.notifications.services import enqueue
from apps.scheduling.allocator import ZONE
from django.db import IntegrityError, connection, transaction
from django.db.models import Sum
from django.utils import timezone
from django.utils.dateparse import parse_datetime

UNIT_LABELS = {"HOUR": "घंटे", "ACRE": "एकड़", "DAY": "दिन", "FLAT": ""}
DEFAULT_NON_BILLABLE_IDLE = {"STUCK_IN_SOIL", "BREAKDOWN", "WEATHER"}
REMINDER_LEVELS = (1, 2, 3)


# --------------------------------------------------------------------------- helpers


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


def _parse_money(value, field: str) -> Decimal:
    try:
        amount = quantize_money(to_decimal(value))
    except (InvalidOperation, TypeError, ValueError):
        raise ValidationFailed(fields={field: ["Enter a valid amount."]}) from None
    return amount


def _as_aware_datetime(value, field: str) -> datetime:
    if isinstance(value, datetime):
        dt = value
    else:
        dt = parse_datetime(str(value)) if value not in (None, "") else None
        if dt is None:
            raise ValidationFailed(fields={field: ["Enter a valid ISO-8601 datetime."]})
    return timezone.make_aware(dt) if timezone.is_naive(dt) else dt


def _is_non_billable(event) -> bool:
    billable = getattr(event, "billable", None)
    if billable is not None:
        return billable is False
    return getattr(event, "reason", None) in DEFAULT_NON_BILLABLE_IDLE


# --------------------------------------------------------------------------- pricing (T3)


def price_job(job, *, final_area_acres=None, idle_events=None) -> dict:
    """Pure pricing calculation for one job (docs/04 §4.7).

    HOUR: ``qty = max(round((end_meter - start_meter) - non_billable_idle_hours, 0.25),
    MIN_BILLABLE_HOURS)`` · ACRE: ``qty = final_area_acres or recorded_area_acres``.
    One service line (amount = round_half_up(qty × rate, 2)) plus a ₹0 idle transparency
    line when idle events exist. ``total`` is always Σ lines.
    """
    booking = job.assignment.booking
    service = booking.service_type
    farmer = booking.farmer
    on_date = _job_date(job)
    rate, rate_source = selectors.resolve_rate(farmer, service, on_date, group=booking.group)
    rate = quantize_money(rate)
    events = list(idle_events) if idle_events is not None else list(job.idle_events.all())
    total_idle_minutes = sum(ev.minutes for ev in events)
    non_billable_minutes = sum(ev.minutes for ev in events if _is_non_billable(ev))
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


# --------------------------------------------------------------------------- invoices


def _next_invoice_no(issue_date: date) -> str:
    with connection.cursor() as cursor:
        cursor.execute("SELECT nextval('invoice_no_seq')")
        seq = cursor.fetchone()[0]
    return f"DAR-{issue_date.year}-{int(seq):06d}"


def _invoice_for_job_locked(job) -> Invoice | None:
    return Invoice.objects.filter(job_id=job.pk).first()


def get_invoice_for_job(job):
    """Return the invoice for a job (or None), with lines/payments prefetched."""
    job_pk = getattr(job, "pk", job)
    return (
        Invoice.objects.select_related("farmer__village", "job", "checkout")
        .prefetch_related("lines", "payments")
        .filter(job_id=job_pk)
        .first()
    )


def get_invoice_for_checkout(checkout):
    checkout_pk = getattr(checkout, "pk", checkout)
    return (
        Invoice.objects.select_related("farmer__village", "checkout")
        .prefetch_related("lines", "payments")
        .filter(checkout_id=checkout_pk)
        .first()
    )


def _resolve_dates(issue_date: date | None, due_date: date | None) -> tuple[date, date]:
    issue = issue_date or timezone.localdate()
    if due_date is None:
        due = issue + timedelta(days=int(get_setting("INVOICE_DUE_DAYS")))
    else:
        due = due_date
    if due < issue:
        raise ValidationFailed(fields={"due_date": ["Due date cannot be before issue date."]})
    return issue, due


def create_invoice_for_job(
    job,
    *,
    actor=None,
    issue_date: date | None = None,
    due_date: date | None = None,
) -> Invoice:
    """Create (or return the existing) invoice + lines + DUES ledger row for a job."""
    with transaction.atomic():
        existing = _invoice_for_job_locked(job)
        if existing is not None:
            return existing
        issue, due = _resolve_dates(issue_date, due_date)
        pricing = price_job(job)
        invoice_no = _next_invoice_no(issue)
        booking = job.assignment.booking
        try:
            with transaction.atomic():
                invoice = Invoice.objects.create(
                    invoice_no=invoice_no,
                    farmer=booking.farmer,
                    job=job,
                    issue_date=issue,
                    due_date=due,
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
        record_ledger_entry(
            farmer=booking.farmer,
            account=LedgerAccount.DUES,
            entry_type=LedgerEntryType.INVOICE,
            amount=invoice.total,
            ref_type="invoice",
            ref_id=str(invoice.pk),
            actor=actor,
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
                "due_date": due.isoformat(),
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


# --------------------------------------------------------------------------- ledger


def record_ledger_entry(
    *,
    farmer,
    account: str,
    entry_type: str,
    amount,
    ref_type: str = "",
    ref_id: str = "",
    actor=None,
) -> LedgerEntry:
    """Insert one append-only ledger row (never updates; corrections are reversals)."""
    if account not in LedgerAccount.values:
        raise ValidationFailed(fields={"account": ["Invalid ledger account."]})
    if entry_type not in LedgerEntryType.values:
        raise ValidationFailed(fields={"entry_type": ["Invalid ledger entry type."]})
    return LedgerEntry.objects.create(
        farmer=farmer,
        account=account,
        entry_type=entry_type,
        amount=quantize_money(amount),
        ref_type=ref_type,
        ref_id=str(ref_id) if ref_id else "",
        created_by=actor if getattr(actor, "pk", None) else None,
    )


@transaction.atomic
def record_ledger_adjustment(
    farmer,
    *,
    account: str,
    amount,
    reason: str,
    ref_type: str = "adjustment",
    ref_id: str = "",
    actor=None,
) -> LedgerEntry:
    """Correct a ledger balance with a reversing ADJUSTMENT row + audit note."""
    cleaned = (reason or "").strip()
    if len(cleaned) < 10:
        raise ValidationFailed(fields={"reason": ["Reason must be at least 10 characters."]})
    value = _parse_money(amount, "amount")
    if value == 0:
        raise ValidationFailed(fields={"amount": ["Adjustment amount cannot be zero."]})
    entry = record_ledger_entry(
        farmer=farmer,
        account=account,
        entry_type=LedgerEntryType.ADJUSTMENT,
        amount=value,
        ref_type=ref_type,
        ref_id=ref_id,
        actor=actor,
    )
    audit(
        actor,
        "ledger_entry",
        entry.pk,
        "ADJUSTMENT",
        after={
            "farmer_id": farmer.pk,
            "account": account,
            "amount": str(value),
            "ref_type": ref_type,
            "ref_id": str(ref_id),
        },
        reason=cleaned,
    )
    return entry


def farmer_balance(farmer, account: str = LedgerAccount.DUES) -> Decimal:
    total = LedgerEntry.objects.filter(farmer=farmer, account=account).aggregate(s=Sum("amount"))[
        "s"
    ]
    return quantize_money(total or ZERO)


def farmer_dues_balance(farmer) -> Decimal:
    return farmer_balance(farmer, LedgerAccount.DUES)


def farmer_deposit_balance(farmer) -> Decimal:
    return farmer_balance(farmer, LedgerAccount.DEPOSIT)


def record_deposit_received(checkout, *, actor=None) -> LedgerEntry:
    return record_ledger_entry(
        farmer=checkout.farmer,
        account=LedgerAccount.DEPOSIT,
        entry_type=LedgerEntryType.DEPOSIT_RECEIVED,
        amount=checkout.deposit_held,
        ref_type="tool_checkout",
        ref_id=str(checkout.pk),
        actor=actor,
    )


# --------------------------------------------------------------------------- tool settlement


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
    due_date: date | None = None,
) -> Invoice:
    """Create the single settlement invoice for a tool checkout plus its DUES row."""
    with transaction.atomic():
        existing = Invoice.objects.filter(checkout_id=checkout.pk).first()
        if existing is not None:
            return existing
        issue, due = _resolve_dates(issue_date, due_date)
        lines = _tool_invoice_lines(
            rental_days=rental_days,
            days_late=days_late,
            late_fee=late_fee,
            damage_charge=damage_charge,
        )
        total = quantize_money(sum((line["amount"] for line in lines), ZERO))
        invoice_no = _next_invoice_no(issue)
        try:
            with transaction.atomic():
                invoice = Invoice.objects.create(
                    invoice_no=invoice_no,
                    farmer=checkout.farmer,
                    checkout=checkout,
                    issue_date=issue,
                    due_date=due,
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
        record_ledger_entry(
            farmer=checkout.farmer,
            account=LedgerAccount.DUES,
            entry_type=LedgerEntryType.INVOICE,
            amount=total,
            ref_type="invoice",
            ref_id=str(invoice.pk),
            actor=actor,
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


# --------------------------------------------------------------------------- payments (T8)


def recompute_invoice_status(invoice: Invoice) -> Invoice:
    """Recompute UNPAID → PARTIAL → PAID from payments; VOID stays VOID."""
    if invoice.status == Invoice.Status.VOID:
        return invoice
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


@transaction.atomic
def record_payment(
    *,
    invoice,
    amount,
    method,
    reference: str = "",
    idempotency_key,
    paid_at=None,
    received_by=None,
    actor=None,
) -> Payment:
    """Record a farmer payment idempotently (docs/04 §4.10, T8).

    Locks the invoice row ``FOR UPDATE``; validates ``0 < amount <= outstanding``; a UPI
    payment needs a reference; inserts ``Payment`` + ``PAYMENT`` ledger row (DUES −amount)
    and recomputes the invoice status, all in one transaction. Replaying the same
    ``idempotency_key`` returns the original payment without adding ledger rows.
    """
    try:
        key = (
            idempotency_key
            if isinstance(idempotency_key, uuid.UUID)
            else uuid.UUID(str(idempotency_key))
        )
    except (ValueError, AttributeError, TypeError):
        raise ValidationFailed(
            fields={"idempotency_key": ["Enter a valid UUID idempotency key."]}
        ) from None

    invoice_pk = getattr(invoice, "pk", invoice)

    def _existing_for_key() -> Payment | None:
        return Payment.objects.select_related("invoice").filter(idempotency_key=key).first()

    existing = _existing_for_key()
    if existing is not None:
        return existing

    inv = Invoice.objects.select_for_update().filter(pk=invoice_pk).first()
    if inv is None:
        raise NotFound("Invoice not found.")
    existing = _existing_for_key()
    if existing is not None:
        return existing

    if method not in Payment.Method.values or method == Payment.Method.DEPOSIT:
        raise ValidationFailed(
            fields={"method": ["Use CASH, UPI, BANK or AFTER_HARVEST_SETTLEMENT."]}
        )
    amount_dec = _parse_money(amount, "amount")
    if amount_dec <= 0:
        raise ValidationFailed(fields={"amount": ["Amount must be greater than zero."]})
    ref = (reference or "").strip()
    if method == Payment.Method.UPI and not ref:
        raise ValidationFailed(fields={"reference": ["UPI payment needs a reference number."]})
    when = _as_aware_datetime(paid_at, "paid_at") if paid_at is not None else timezone.now()
    if inv.status == Invoice.Status.VOID:
        raise BusinessRuleError("INVOICE_VOID", "This invoice is void.")
    paid_total = quantize_money(inv.payments.aggregate(s=Sum("amount"))["s"] or ZERO)
    outstanding = quantize_money(inv.total - paid_total)
    if amount_dec > outstanding:
        raise BusinessRuleError(
            "OVERPAYMENT",
            f"Payment ₹{amount_dec} exceeds the outstanding balance ₹{outstanding}.",
        )

    receiver = received_by if getattr(received_by, "pk", None) else actor
    try:
        with transaction.atomic():
            payment = Payment.objects.create(
                invoice=inv,
                amount=amount_dec,
                method=method,
                reference=ref,
                paid_at=when,
                received_by=receiver if getattr(receiver, "pk", None) else None,
                idempotency_key=key,
            )
    except IntegrityError:
        existing = _existing_for_key()
        if existing is not None:
            return existing
        raise

    record_ledger_entry(
        farmer=inv.farmer,
        account=LedgerAccount.DUES,
        entry_type=LedgerEntryType.PAYMENT,
        amount=-amount_dec,
        ref_type="payment",
        ref_id=str(payment.pk),
        actor=actor,
    )
    recompute_invoice_status(inv)
    if getattr(invoice, "pk", None):
        invoice.status = inv.status
    audit(
        actor,
        "payment",
        payment.pk,
        "CREATE",
        after={
            "invoice_id": inv.pk,
            "invoice_no": inv.invoice_no,
            "amount": str(amount_dec),
            "method": method,
            "reference": ref,
            "invoice_status": inv.status,
        },
    )
    payment._invoice = inv  # type: ignore[attr-defined]
    return payment


@transaction.atomic
def apply_deposit_to_invoice(invoice, checkout, *, damage_charge: Decimal, actor=None) -> dict:
    """Apply deposit to damage, refund the remainder and recompute invoice status (4.8)."""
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
        record_ledger_entry(
            farmer=checkout.farmer,
            account=LedgerAccount.DEPOSIT,
            entry_type=LedgerEntryType.DEPOSIT_APPLIED,
            amount=-applied,
            ref_type="tool_checkout",
            ref_id=ref_id,
            actor=actor,
        )
        record_ledger_entry(
            farmer=checkout.farmer,
            account=LedgerAccount.DUES,
            entry_type=LedgerEntryType.DEPOSIT_APPLIED,
            amount=-applied,
            ref_type="tool_checkout",
            ref_id=ref_id,
            actor=actor,
        )
    if refund > 0:
        record_ledger_entry(
            farmer=checkout.farmer,
            account=LedgerAccount.DEPOSIT,
            entry_type=LedgerEntryType.DEPOSIT_REFUNDED,
            amount=-refund,
            ref_type="tool_checkout",
            ref_id=ref_id,
            actor=actor,
        )
    recompute_invoice_status(invoice)
    return {"applied": applied, "refund": refund}


# --------------------------------------------------------------------------- reminders (F16)


@transaction.atomic
def send_invoice_reminder(invoice, *, level: int | None = None, actor=None, now=None) -> dict:
    """Queue a REMINDER_1/2/3 outbox row + Reminder row (idempotent per invoice+level).

    When ``level`` is omitted the next unsent level (1 → 2 → 3) is chosen. Replaying an
    already-sent level returns the existing rows without creating a duplicate message.
    """
    invoice_pk = getattr(invoice, "pk", invoice)
    inv = (
        Invoice.objects.select_for_update()
        .select_related("farmer")
        .prefetch_related("payments")
        .filter(pk=invoice_pk)
        .first()
    )
    if inv is None:
        raise NotFound("Invoice not found.")
    if inv.status == Invoice.Status.VOID:
        raise BusinessRuleError("INVOICE_VOID", "This invoice is void.")
    if inv.status == Invoice.Status.PAID:
        raise BusinessRuleError("INVOICE_ALREADY_PAID", "This invoice is already paid.")
    sent_levels = set(inv.reminders.values_list("level", flat=True))
    if level is not None:
        if level not in REMINDER_LEVELS:
            raise ValidationFailed(fields={"level": ["Reminder level must be 1, 2 or 3."]})
        chosen = int(level)
    else:
        chosen = next((lvl for lvl in REMINDER_LEVELS if lvl not in sent_levels), None)
        if chosen is None:
            raise BusinessRuleError(
                "REMINDER_LIMIT", "All three reminder levels have already been sent."
            )

    balance = quantize_money(
        to_decimal(inv.total) - sum((to_decimal(p.amount) for p in inv.payments.all()), ZERO)
    )
    moment = now or timezone.now()
    reminder = Reminder.objects.filter(invoice=inv, level=chosen).first()
    created = reminder is None
    if created:
        try:
            with transaction.atomic():
                reminder = Reminder.objects.create(invoice=inv, level=chosen, sent_at=moment)
        except IntegrityError:
            reminder = Reminder.objects.get(invoice=inv, level=chosen)
            created = False
    outbox = enqueue(
        f"REMINDER_{chosen}",
        farmer=inv.farmer,
        payload={
            "farmer_name": inv.farmer.name,
            "invoice_no": inv.invoice_no,
            "balance_due": str(balance),
            "due_date": inv.due_date.strftime("%d-%m-%Y"),
        },
        dedupe_key=f"reminder:{inv.pk}:{chosen}",
        phone=inv.farmer.phone,
    )
    if created:
        audit(
            actor,
            "invoice",
            inv.pk,
            "REMINDER",
            after={
                "invoice_no": inv.invoice_no,
                "level": chosen,
                "balance_due": str(balance),
                "outbox_id": outbox.pk,
            },
        )
    return {
        "invoice": inv,
        "reminder": reminder,
        "outbox": outbox,
        "level": chosen,
        "balance_due": balance,
        "created": created,
    }


def run_invoice_reminder_scan(*, now=None) -> int:
    """Daily reminder scan (worker): level 1 at due date, 2 at +7, 3 at +21 days."""
    moment = now or timezone.now()
    today = moment.astimezone(ZONE).date()
    offsets = selectors.reminder_days()
    created = 0
    for invoice in selectors.invoices_due_for_reminders(moment):
        sent = set(invoice.reminders.values_list("level", flat=True))
        for level in REMINDER_LEVELS:
            idx = level - 1
            offset = offsets[idx] if idx < len(offsets) else (0, 7, 21)[idx]
            target = invoice.due_date + timedelta(days=offset)
            if today >= target and level not in sent:
                result = send_invoice_reminder(invoice, level=level, now=moment)
                created += int(result["created"])
    return created


# --------------------------------------------------------------------------- operator pay (P2)


@transaction.atomic
def mark_operator_paid(operator, period: str, *, actor=None) -> dict:
    """Mark every unpaid OperatorTimeEntry for operator+period as paid today (audited)."""
    entries = list(
        OperatorTimeEntry.objects.select_for_update().filter(
            operator=operator, pay_period=period, paid_on__isnull=True
        )
    )
    today = timezone.localdate()
    for entry in entries:
        entry.paid_on = today
        entry.save(update_fields=["paid_on"])
        audit(
            actor,
            "operator_time_entry",
            entry.pk,
            "PAID",
            after={
                "operator_id": operator.pk,
                "period": period,
                "paid_on": today.isoformat(),
                "amount": str(entry.amount),
            },
        )
    return {"paid_count": len(entries), "paid_on": today}


__all__ = [
    "apply_deposit_to_invoice",
    "create_invoice_for_checkout",
    "create_invoice_for_job",
    "farmer_balance",
    "farmer_deposit_balance",
    "farmer_dues_balance",
    "get_invoice_for_checkout",
    "get_invoice_for_job",
    "mark_operator_paid",
    "price_job",
    "recompute_invoice_status",
    "record_deposit_received",
    "record_ledger_adjustment",
    "record_ledger_entry",
    "record_operator_time",
    "record_payment",
    "run_invoice_reminder_scan",
    "send_invoice_reminder",
]
