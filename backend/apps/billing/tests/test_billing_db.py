"""T4/T8 DB-level guarantees: ledger immutability, invoice/payment constraints."""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal

import pytest
from apps.billing.models import Invoice, LedgerEntry, Payment
from django.db import DatabaseError, IntegrityError, connection, transaction
from django.utils import timezone

pytestmark = pytest.mark.django_db


def make_invoice(farmer, invoice_no="DAR-2026-000001", **overrides) -> Invoice:
    defaults = {
        "invoice_no": invoice_no,
        "farmer": farmer,
        "issue_date": date(2026, 12, 19),
        "due_date": date(2027, 1, 18),
        "total": Decimal("3000.00"),
        "status": "UNPAID",
    }
    defaults.update(overrides)
    return Invoice.objects.create(**defaults)


@pytest.fixture
def job_factory(assignment_factory):
    """Each call makes a fresh Job (a Job can have at most one invoice)."""
    import uuid as _uuid

    from apps.operations.models import Job

    def make():
        assignment = assignment_factory()
        return Job.objects.create(
            assignment=assignment,
            client_uuid=_uuid.uuid4(),
            started_at=timezone.now(),
            start_hour_meter=Decimal("100.00"),
        )

    return make


class TestInvoiceConstraints:
    def test_invoice_requires_job_or_checkout(self, farmer):
        with pytest.raises(IntegrityError) as excinfo, transaction.atomic():
            make_invoice(farmer)
        assert "invoice_has_source" in str(excinfo.value)

    def test_invoice_no_format_enforced(self, farmer, job_factory):
        with pytest.raises(IntegrityError) as excinfo, transaction.atomic():
            make_invoice(farmer, invoice_no="INV-1", job=job_factory())
        assert "invoice_no_format" in str(excinfo.value)

    def test_invoice_total_non_negative(self, farmer, job_factory):
        with pytest.raises(IntegrityError) as excinfo, transaction.atomic():
            make_invoice(farmer, total=Decimal("-1.00"), job=job_factory())
        assert "invoice_total_gte_0" in str(excinfo.value)

    def test_invoice_no_is_unique(self, farmer, job_factory):
        inv = make_invoice(farmer, job=job_factory())
        with pytest.raises(IntegrityError), transaction.atomic():
            make_invoice(farmer, invoice_no=inv.invoice_no, job=job_factory())

    def test_one_invoice_per_job(self, farmer, booking_factory, assignment_factory):
        from apps.operations.models import Job

        assignment = assignment_factory()
        job = Job.objects.create(
            assignment=assignment,
            client_uuid=uuid.uuid4(),
            started_at=timezone.now(),
            start_hour_meter=Decimal("100.00"),
        )
        make_invoice(farmer, invoice_no="DAR-2026-000001", job=job)
        with pytest.raises(IntegrityError), transaction.atomic():
            make_invoice(farmer, invoice_no="DAR-2026-000002", job=job)

    def test_invoice_number_sequence_exists_and_allocates(self):
        with connection.cursor() as cursor:
            cursor.execute("SELECT nextval('invoice_no_seq')")
            first = cursor.fetchone()[0]
            cursor.execute("SELECT nextval('invoice_no_seq')")
            second = cursor.fetchone()[0]
        assert second == first + 1
        invoice_no = f"DAR-{2026}-{first:06d}"
        assert Invoice._meta.get_field("invoice_no").max_length >= len(invoice_no)


class TestLedgerAppendOnly:
    def test_update_raises(self, farmer):
        row = LedgerEntry.objects.create(
            farmer=farmer, account="DUES", entry_type="INVOICE", amount=Decimal("1000.00")
        )
        with pytest.raises(DatabaseError) as excinfo, transaction.atomic():
            LedgerEntry.objects.filter(pk=row.pk).update(amount=Decimal("1.00"))
        assert "ledger is append-only" in str(excinfo.value)

    def test_delete_raises(self, farmer):
        row = LedgerEntry.objects.create(
            farmer=farmer, account="DUES", entry_type="INVOICE", amount=Decimal("1000.00")
        )
        with pytest.raises(DatabaseError) as excinfo, transaction.atomic():
            LedgerEntry.objects.filter(pk=row.pk).delete()
        assert "ledger is append-only" in str(excinfo.value)

    def test_instance_save_on_existing_row_raises(self, farmer):
        row = LedgerEntry.objects.create(
            farmer=farmer, account="DUES", entry_type="INVOICE", amount=Decimal("1000.00")
        )
        row.amount = Decimal("5.00")
        with pytest.raises(DatabaseError), transaction.atomic():
            row.save()

    def test_reversing_insert_is_allowed(self, farmer):
        LedgerEntry.objects.create(
            farmer=farmer, account="DUES", entry_type="INVOICE", amount=Decimal("1000.00")
        )
        LedgerEntry.objects.create(
            farmer=farmer,
            account="DUES",
            entry_type="ADJUSTMENT",
            amount=Decimal("-1000.00"),
            ref_type="correction",
            ref_id="1",
        )
        balance = sum(e.amount for e in LedgerEntry.objects.filter(farmer=farmer, account="DUES"))
        assert balance == Decimal("0.00")

    def test_raw_sql_update_raises(self, farmer):
        row = LedgerEntry.objects.create(
            farmer=farmer,
            account="DEPOSIT",
            entry_type="DEPOSIT_RECEIVED",
            amount=Decimal("1000.00"),
        )
        with pytest.raises(DatabaseError), transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute("UPDATE billing_ledgerentry SET amount = 0 WHERE id = %s", [row.pk])


class TestPaymentConstraints:
    def test_idempotency_key_unique_and_amount_positive(self, farmer, assignment_factory):
        from apps.operations.models import Job

        assignment = assignment_factory()
        job = Job.objects.create(
            assignment=assignment,
            client_uuid=uuid.uuid4(),
            started_at=timezone.now(),
            start_hour_meter=Decimal("100.00"),
        )
        inv = make_invoice(farmer, invoice_no="DAR-2026-000010", job=job)
        key = uuid.uuid4()
        Payment.objects.create(
            invoice=inv,
            amount=Decimal("500.00"),
            method="CASH",
            paid_at=timezone.now(),
            idempotency_key=key,
        )
        with pytest.raises(IntegrityError), transaction.atomic():
            Payment.objects.create(
                invoice=inv,
                amount=Decimal("500.00"),
                method="CASH",
                paid_at=timezone.now(),
                idempotency_key=key,
            )
        with pytest.raises(IntegrityError) as excinfo, transaction.atomic():
            Payment.objects.create(
                invoice=inv,
                amount=Decimal("0.00"),
                method="CASH",
                paid_at=timezone.now(),
                idempotency_key=uuid.uuid4(),
            )
        assert "payment_amount_gt_0" in str(excinfo.value)
