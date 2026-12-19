"""T4 ledger: append-only trigger, Σ DUES = invoices − payments, statement and deposit
lifecycle nets to zero (with a damaged-tool deposit applied against the invoice)."""

from __future__ import annotations

import uuid
from datetime import date, timedelta
from decimal import Decimal

import pytest
from apps.accounts.models import AuditLog
from apps.billing import selectors, services
from apps.billing.models import (
    Invoice,
    LedgerAccount,
    LedgerEntry,
    Payment,
)
from apps.common.errors import ValidationFailed
from apps.common.money import quantize_money
from apps.operations.models import Job
from apps.tools import services as tool_services
from apps.tools.models import ToolItem
from django.db import DatabaseError, transaction
from django.utils import timezone

pytestmark = pytest.mark.django_db


def _job(assignment_factory, start_meter="100.00", end_meter="102.50"):
    assignment = assignment_factory()
    return Job.objects.create(
        assignment=assignment,
        client_uuid=uuid.uuid4(),
        started_at=timezone.now(),
        ended_at=timezone.now(),
        start_hour_meter=Decimal(start_meter),
        end_hour_meter=Decimal(end_meter),
    )


def _ledger_sum(farmer, account):
    rows = LedgerEntry.objects.filter(farmer=farmer, account=account).values_list(
        "amount", flat=True
    )
    return quantize_money(sum((Decimal(str(x)) for x in rows), Decimal("0.00")))


def _invoice_minus_payments(farmer):
    totals = sum(
        (Decimal(str(inv.total)) for inv in Invoice.objects.filter(farmer=farmer)),
        Decimal("0.00"),
    )
    paid = sum(
        (Decimal(str(p.amount)) for p in Payment.objects.filter(invoice__farmer=farmer)),
        Decimal("0.00"),
    )
    return quantize_money(totals - paid)


def test_dues_balance_equals_invoices_minus_payments(assignment_factory, farmer, owner):
    job = _job(assignment_factory)
    invoice = services.create_invoice_for_job(job, actor=owner)
    assert invoice.total == Decimal("2500.00")
    assert _ledger_sum(farmer, LedgerAccount.DUES) == Decimal("2500.00")
    assert _ledger_sum(farmer, LedgerAccount.DUES) == _invoice_minus_payments(farmer)

    services.record_payment(
        invoice=invoice,
        amount=Decimal("1000.00"),
        method="CASH",
        idempotency_key=uuid.uuid4(),
        actor=owner,
    )
    assert invoice.status == Invoice.Status.PARTIAL
    assert _ledger_sum(farmer, LedgerAccount.DUES) == Decimal("1500.00")
    assert _ledger_sum(farmer, LedgerAccount.DUES) == _invoice_minus_payments(farmer)

    services.record_payment(
        invoice=invoice,
        amount=Decimal("1500.00"),
        method="UPI",
        reference="UTR123456",
        idempotency_key=uuid.uuid4(),
        actor=owner,
    )
    assert invoice.status == Invoice.Status.PAID
    assert _ledger_sum(farmer, LedgerAccount.DUES) == Decimal("0.00")
    assert _ledger_sum(farmer, LedgerAccount.DUES) == _invoice_minus_payments(farmer)

    statement = selectors.farmer_statement(farmer)
    assert statement["balances"]["DUES"] == Decimal("0.00")
    assert statement["balances"]["DEPOSIT"] == Decimal("0.00")
    assert [e.entry_type for e in statement["entries"]] == ["INVOICE", "PAYMENT", "PAYMENT"]
    assert [e.amount for e in statement["entries"]] == [
        Decimal("2500.00"),
        Decimal("-1000.00"),
        Decimal("-1500.00"),
    ]


def test_ledger_adjustment_is_reversing_and_audited(farmer, manager):
    services.record_ledger_entry(
        farmer=farmer,
        account=LedgerAccount.DUES,
        entry_type="INVOICE",
        amount=Decimal("500.00"),
    )
    entry = services.record_ledger_adjustment(
        farmer,
        account=LedgerAccount.DUES,
        amount=Decimal("-200.00"),
        reason="Gave goodwill discount for late arrival",
        actor=manager,
    )
    assert entry.entry_type == "ADJUSTMENT"
    assert _ledger_sum(farmer, LedgerAccount.DUES) == Decimal("300.00")
    audit_row = AuditLog.objects.get(entity="ledger_entry", entity_id=str(entry.pk))
    assert audit_row.action == "ADJUSTMENT"
    assert "goodwill" in audit_row.reason

    with pytest.raises(ValidationFailed) as excinfo:
        services.record_ledger_adjustment(
            farmer,
            account=LedgerAccount.DUES,
            amount=Decimal("-1.00"),
            reason="short",
            actor=manager,
        )
    assert "reason" in excinfo.value.fields

    with pytest.raises(ValidationFailed) as excinfo:
        services.record_ledger_adjustment(
            farmer,
            account=LedgerAccount.DUES,
            amount=Decimal("0.00"),
            reason="Zero value adjustment entry",
            actor=manager,
        )
    assert "amount" in excinfo.value.fields


def test_ledger_append_only_trigger_still_blocks_mutation(farmer):
    row = services.record_ledger_entry(
        farmer=farmer,
        account=LedgerAccount.DUES,
        entry_type="INVOICE",
        amount=Decimal("100.00"),
    )
    with pytest.raises(DatabaseError) as excinfo, transaction.atomic():
        LedgerEntry.objects.filter(pk=row.pk).update(amount=Decimal("1.00"))
    assert "ledger is append-only" in str(excinfo.value)
    with pytest.raises(DatabaseError), transaction.atomic():
        LedgerEntry.objects.filter(pk=row.pk).delete()


def test_deposit_lifecycle_nets_to_zero_and_dues_identity(farmer, manager):
    tool = ToolItem.objects.create(
        asset_code="SPR-T4",
        tool_type="BATTERY_SPRAYER",
        deposit=Decimal("1000.00"),
        replacement_value=Decimal("2500.00"),
    )
    t0 = timezone.now()
    checkout = tool_services.checkout_tool(
        tool=tool,
        farmer=farmer,
        out_at=t0,
        due_at=t0 + timedelta(days=1),
        actor=manager,
    )
    # Checkout holds the farmer's ₹1,000 deposit (liability), no dues yet.
    assert _ledger_sum(farmer, LedgerAccount.DEPOSIT) == Decimal("1000.00")
    assert _ledger_sum(farmer, LedgerAccount.DUES) == Decimal("0.00")

    # Returned damaged: rental 300 + damage 400 = 700 invoice; 400 applied from deposit;
    # 600 refunded -> DEPOSIT nets to zero, DUES = 300 = invoice − payment(DEPOSIT 400).
    tool_services.return_tool(
        checkout=checkout,
        in_condition="DAMAGED",
        in_at=t0 + timedelta(days=1),
        damage_charge=Decimal("400.00"),
        actor=manager,
    )
    invoice = Invoice.objects.get(checkout=checkout)
    assert invoice.total == Decimal("700.00")
    assert invoice.payments.get().method == Payment.Method.DEPOSIT
    assert invoice.payments.get().amount == Decimal("400.00")
    assert _ledger_sum(farmer, LedgerAccount.DEPOSIT) == Decimal("0.00")
    assert _ledger_sum(farmer, LedgerAccount.DUES) == Decimal("300.00")
    assert _ledger_sum(farmer, LedgerAccount.DUES) == _invoice_minus_payments(farmer)
    entries = list(
        LedgerEntry.objects.filter(farmer=farmer)
        .order_by("id")
        .values_list("account", "entry_type", "amount")
    )
    assert entries[0] == (LedgerAccount.DEPOSIT, "DEPOSIT_RECEIVED", Decimal("1000.00"))
    assert (LedgerAccount.DEPOSIT, "DEPOSIT_APPLIED", Decimal("-400.00")) in entries
    assert (LedgerAccount.DEPOSIT, "DEPOSIT_REFUNDED", Decimal("-600.00")) in entries
    assert (LedgerAccount.DUES, "DEPOSIT_APPLIED", Decimal("-400.00")) in entries


def test_farmer_statement_selector_is_chronological(farmer, owner):
    services.record_ledger_entry(
        farmer=farmer,
        account=LedgerAccount.DUES,
        entry_type="INVOICE",
        amount=Decimal("100.00"),
        actor=owner,
    )
    services.record_ledger_entry(
        farmer=farmer,
        account=LedgerAccount.DUES,
        entry_type="PAYMENT",
        amount=Decimal("-100.00"),
        actor=owner,
    )
    statement = selectors.farmer_statement(farmer)
    assert len(statement["entries"]) == 2
    assert statement["balances"] == {
        "DUES": Decimal("0.00"),
        "DEPOSIT": Decimal("0.00"),
    }
    assert statement["entries"][0].created_at <= statement["entries"][1].created_at
    # Today's date helper keeps the test independent of the system clock in CI.
    assert date.today() == timezone.localdate()
