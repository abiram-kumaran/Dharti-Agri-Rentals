"""Billing: invoices, lines, payments, append-only ledger, reminders, pay, expenses.

The ledger is append-only at the database level: migration 0002 installs a trigger that
raises on UPDATE or DELETE (docs/03 Triggers). Corrections are reversing entries.
"""

from __future__ import annotations

from decimal import Decimal

from django.conf import settings
from django.db import models
from django.db.models import F, Q


class Invoice(models.Model):
    class Status(models.TextChoices):
        UNPAID = "UNPAID", "Unpaid"
        PARTIAL = "PARTIAL", "Partially paid"
        PAID = "PAID", "Paid"
        VOID = "VOID", "Void"

    invoice_no = models.CharField(max_length=20, unique=True)
    farmer = models.ForeignKey("farmers.Farmer", on_delete=models.PROTECT, related_name="invoices")
    # One invoice per confirmed job (UNIQUE via OneToOneField).
    job = models.OneToOneField(
        "operations.Job", null=True, blank=True, on_delete=models.PROTECT, related_name="invoice"
    )
    checkout = models.OneToOneField(
        "tools.ToolCheckout",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="invoice",
    )
    issue_date = models.DateField()
    due_date = models.DateField()
    total = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.UNPAID)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "billing_invoice"
        constraints = [
            models.CheckConstraint(
                condition=Q(job__isnull=False) | Q(checkout__isnull=False),
                name="invoice_has_source",
            ),
            models.CheckConstraint(condition=Q(total__gte=0), name="invoice_total_gte_0"),
            models.CheckConstraint(
                condition=Q(invoice_no__regex=r"^DAR-[0-9]{4}-[0-9]{6}$"), name="invoice_no_format"
            ),
        ]
        indexes = [
            models.Index(fields=["farmer", "status"], name="invoice_farmer_status_idx"),
            models.Index(fields=["due_date"], name="invoice_due_date_idx"),
        ]

    def __str__(self) -> str:
        return self.invoice_no

    @property
    def paid_total(self) -> Decimal:
        return self.payments.aggregate(s=models.Sum("amount"))["s"] or Decimal("0.00")

    @property
    def balance_due(self) -> Decimal:
        return self.total - self.paid_total


class InvoiceLine(models.Model):
    class Unit(models.TextChoices):
        HOUR = "HOUR", "Hour"
        ACRE = "ACRE", "Acre"
        DAY = "DAY", "Day"
        FLAT = "FLAT", "Flat"

    invoice = models.ForeignKey(Invoice, on_delete=models.CASCADE, related_name="lines")
    description = models.CharField(max_length=255)
    quantity = models.DecimalField(max_digits=12, decimal_places=4)
    unit = models.CharField(max_length=8, choices=Unit.choices)
    rate = models.DecimalField(max_digits=12, decimal_places=2)
    amount = models.DecimalField(max_digits=12, decimal_places=2)

    class Meta:
        db_table = "billing_invoiceline"
        constraints = [
            models.CheckConstraint(condition=Q(quantity__gte=0), name="invoiceline_quantity_gte_0"),
            models.CheckConstraint(condition=Q(rate__gte=0), name="invoiceline_rate_gte_0"),
            models.CheckConstraint(condition=Q(amount__gte=0), name="invoiceline_amount_gte_0"),
        ]

    def __str__(self) -> str:
        return f"{self._meta.label}:{self.pk}"


class Payment(models.Model):
    class Method(models.TextChoices):
        CASH = "CASH", "Cash"
        UPI = "UPI", "UPI"
        BANK = "BANK", "Bank transfer"
        AFTER_HARVEST_SETTLEMENT = "AFTER_HARVEST_SETTLEMENT", "After harvest settlement"
        DEPOSIT = "DEPOSIT", "Tool deposit applied"

    invoice = models.ForeignKey(Invoice, on_delete=models.PROTECT, related_name="payments")
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    method = models.CharField(max_length=24, choices=Method.choices)
    reference = models.CharField(max_length=120, blank=True, default="")
    paid_at = models.DateTimeField()
    received_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="received_payments",
    )
    idempotency_key = models.UUIDField(unique=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "billing_payment"
        constraints = [
            models.CheckConstraint(condition=Q(amount__gt=0), name="payment_amount_gt_0"),
        ]
        indexes = [models.Index(fields=["invoice"], name="payment_invoice_idx")]

    def __str__(self) -> str:
        return f"{self._meta.label}:{self.pk}"


class LedgerAccount(models.TextChoices):
    DUES = "DUES", "Dues (farmer owes us)"
    DEPOSIT = "DEPOSIT", "Deposit (we hold for farmer)"


class LedgerEntryType(models.TextChoices):
    INVOICE = "INVOICE", "Invoice"
    PAYMENT = "PAYMENT", "Payment"
    DEPOSIT_RECEIVED = "DEPOSIT_RECEIVED", "Deposit received"
    DEPOSIT_APPLIED = "DEPOSIT_APPLIED", "Deposit applied"
    DEPOSIT_REFUNDED = "DEPOSIT_REFUNDED", "Deposit refunded"
    ADJUSTMENT = "ADJUSTMENT", "Adjustment"


class LedgerEntry(models.Model):
    """Append-only. Sign convention: DUES + = farmer owes; DEPOSIT + = we hold for farmer."""

    farmer = models.ForeignKey(
        "farmers.Farmer", on_delete=models.PROTECT, related_name="ledger_entries"
    )
    account = models.CharField(max_length=10, choices=LedgerAccount.choices)
    entry_type = models.CharField(max_length=20, choices=LedgerEntryType.choices)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    ref_type = models.CharField(max_length=32, blank=True, default="")
    ref_id = models.CharField(max_length=64, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="ledger_entries",
    )

    class Meta:
        db_table = "billing_ledgerentry"
        indexes = [
            models.Index(fields=["farmer", "created_at"], name="ledger_farmer_created_idx"),
            models.Index(fields=["farmer", "account"], name="ledger_farmer_account_idx"),
        ]

    def __str__(self) -> str:
        return f"{self._meta.label}:{self.pk}"


class Reminder(models.Model):
    invoice = models.ForeignKey(Invoice, on_delete=models.CASCADE, related_name="reminders")
    level = models.SmallIntegerField()
    sent_at = models.DateTimeField()

    class Meta:
        db_table = "billing_reminder"
        constraints = [
            models.UniqueConstraint(
                fields=["invoice", "level"], name="reminder_invoice_level_unique"
            ),
            models.CheckConstraint(
                condition=Q(level__gte=1) & Q(level__lte=3), name="reminder_level_range"
            ),
        ]

    def __str__(self) -> str:
        return f"{self._meta.label}:{self.pk}"


class OperatorTimeEntry(models.Model):
    operator = models.ForeignKey(
        "catalog.Operator", on_delete=models.PROTECT, related_name="time_entries"
    )
    job = models.OneToOneField(
        "operations.Job", on_delete=models.PROTECT, related_name="time_entry"
    )
    hours = models.DecimalField(max_digits=6, decimal_places=2)
    rate = models.DecimalField(max_digits=10, decimal_places=2)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    pay_period = models.CharField(max_length=7)
    paid_on = models.DateField(null=True, blank=True)

    class Meta:
        db_table = "billing_operatortimeentry"
        constraints = [
            models.CheckConstraint(condition=Q(hours__gt=0), name="operatortimeentry_hours_gt_0"),
            models.CheckConstraint(condition=Q(rate__gte=0), name="operatortimeentry_rate_gte_0"),
            models.CheckConstraint(
                condition=Q(amount__gte=0), name="operatortimeentry_amount_gte_0"
            ),
            models.CheckConstraint(
                condition=Q(pay_period__regex=r"^[0-9]{4}-(0[1-9]|1[0-2])$"),
                name="operatortimeentry_pay_period_format",
            ),
        ]

    def __str__(self) -> str:
        return f"{self._meta.label}:{self.pk}"


class Expense(models.Model):
    class Category(models.TextChoices):
        FUEL = "FUEL", "Fuel"
        SERVICE = "SERVICE", "Service"
        PARTS = "PARTS", "Parts"
        EMI = "EMI", "EMI"
        WAGES = "WAGES", "Wages"
        OTHER = "OTHER", "Other"

    machine = models.ForeignKey(
        "catalog.Machine", null=True, blank=True, on_delete=models.SET_NULL, related_name="expenses"
    )
    category = models.CharField(max_length=12, choices=Category.choices)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    incurred_on = models.DateField()
    ref_type = models.CharField(max_length=32, blank=True, default="")
    ref_id = models.CharField(max_length=64, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "billing_expense"
        constraints = [
            models.CheckConstraint(condition=Q(amount__gte=0), name="expense_amount_gte_0")
        ]
        indexes = [models.Index(fields=["machine", "incurred_on"], name="expense_machine_date_idx")]

    def __str__(self) -> str:
        return f"{self._meta.label}:{self.pk}"


__all__ = ["Expense", "Invoice", "InvoiceLine", "LedgerEntry", "Payment", "Reminder", "F"]
