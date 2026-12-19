"""T8 payments: partial, overpayment rejected, idempotent retry returns the same payment,
concurrent payments never exceed the invoice total, same-key concurrency is safe."""

from __future__ import annotations

import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

import pytest
from apps.billing import services
from apps.billing.models import Invoice, LedgerEntry, Payment
from apps.common.errors import BusinessRuleError, NotFound, ValidationFailed
from apps.operations.models import Job
from django.db import connection
from django.utils import timezone

pytestmark = pytest.mark.django_db


def _invoice(assignment_factory, farmer, owner, *, hours="2.50"):
    assignment = assignment_factory()
    job = Job.objects.create(
        assignment=assignment,
        client_uuid=uuid.uuid4(),
        started_at=timezone.now(),
        ended_at=timezone.now(),
        start_hour_meter=Decimal("100.00"),
        end_hour_meter=Decimal("100.00") + Decimal(hours),
    )
    return services.create_invoice_for_job(job, actor=owner)


def test_partial_then_full_payment_updates_status_and_ledger(assignment_factory, farmer, owner):
    invoice = _invoice(assignment_factory, farmer, owner)  # 2.5 h × 1000 = 2500
    assert invoice.total == Decimal("2500.00")

    first = services.record_payment(
        invoice=invoice,
        amount=Decimal("1000.00"),
        method="CASH",
        idempotency_key=uuid.uuid4(),
        actor=owner,
    )
    invoice.refresh_from_db()
    assert first.amount == Decimal("1000.00")
    assert invoice.status == Invoice.Status.PARTIAL
    assert invoice.paid_total == Decimal("1000.00")
    assert invoice.balance_due == Decimal("1500.00")
    assert LedgerEntry.objects.filter(entry_type="PAYMENT", amount=-1000).count() == 1
    assert first.received_by_id == owner.pk

    second = services.record_payment(
        invoice=invoice,
        amount=Decimal("1500.00"),
        method="UPI",
        reference="UTR-998877",
        idempotency_key=uuid.uuid4(),
        actor=owner,
    )
    invoice.refresh_from_db()
    assert second.reference == "UTR-998877"
    assert invoice.status == Invoice.Status.PAID
    assert invoice.balance_due == Decimal("0.00")
    assert LedgerEntry.objects.filter(entry_type="PAYMENT").count() == 2


def test_overpayment_rejected_without_side_effects(assignment_factory, farmer, owner):
    invoice = _invoice(assignment_factory, farmer, owner)
    services.record_payment(
        invoice=invoice,
        amount=Decimal("2000.00"),
        method="CASH",
        idempotency_key=uuid.uuid4(),
        actor=owner,
    )
    with pytest.raises(BusinessRuleError) as excinfo:
        services.record_payment(
            invoice=invoice,
            amount=Decimal("500.01"),
            method="CASH",
            idempotency_key=uuid.uuid4(),
            actor=owner,
        )
    assert excinfo.value.extra.get("rule") == "OVERPAYMENT"
    assert Payment.objects.filter(invoice=invoice).count() == 1
    assert LedgerEntry.objects.filter(entry_type="PAYMENT").count() == 1
    invoice.refresh_from_db()
    assert invoice.status == Invoice.Status.PARTIAL
    assert invoice.balance_due == Decimal("500.00")


def test_payment_validation_fields(assignment_factory, farmer, owner):
    invoice = _invoice(assignment_factory, farmer, owner)
    with pytest.raises(ValidationFailed) as excinfo:
        services.record_payment(
            invoice=invoice,
            amount=Decimal("0.00"),
            method="CASH",
            idempotency_key=uuid.uuid4(),
            actor=owner,
        )
    assert "amount" in excinfo.value.fields

    with pytest.raises(ValidationFailed) as excinfo:
        services.record_payment(
            invoice=invoice,
            amount=Decimal("-10.00"),
            method="CASH",
            idempotency_key=uuid.uuid4(),
            actor=owner,
        )
    assert "amount" in excinfo.value.fields

    with pytest.raises(ValidationFailed) as excinfo:
        services.record_payment(
            invoice=invoice,
            amount=Decimal("100.00"),
            method="UPI",
            reference="  ",
            idempotency_key=uuid.uuid4(),
            actor=owner,
        )
    assert "reference" in excinfo.value.fields

    with pytest.raises(ValidationFailed) as excinfo:
        services.record_payment(
            invoice=invoice,
            amount=Decimal("100.00"),
            method="DEPOSIT",
            idempotency_key=uuid.uuid4(),
            actor=owner,
        )
    assert "method" in excinfo.value.fields

    with pytest.raises(ValidationFailed) as excinfo:
        services.record_payment(
            invoice=invoice,
            amount=Decimal("100.00"),
            method="CASH",
            idempotency_key="not-a-uuid",
            actor=owner,
        )
    assert "idempotency_key" in excinfo.value.fields

    with pytest.raises(NotFound):
        services.record_payment(
            invoice=999999,
            amount=Decimal("100.00"),
            method="CASH",
            idempotency_key=uuid.uuid4(),
            actor=owner,
        )


def test_idempotent_retry_returns_same_payment_and_no_double_ledger(
    assignment_factory, farmer, owner
):
    invoice = _invoice(assignment_factory, farmer, owner)
    key = uuid.uuid4()
    first = services.record_payment(
        invoice=invoice,
        amount=Decimal("1000.00"),
        method="CASH",
        idempotency_key=key,
        actor=owner,
    )
    replay = services.record_payment(
        invoice=invoice,
        amount=Decimal("1000.00"),
        method="CASH",
        idempotency_key=key,
        actor=owner,
    )
    assert replay.pk == first.pk
    assert Payment.objects.filter(invoice=invoice).count() == 1
    assert LedgerEntry.objects.filter(entry_type="PAYMENT").count() == 1
    invoice.refresh_from_db()
    assert invoice.status == Invoice.Status.PARTIAL
    assert invoice.balance_due == Decimal("1500.00")
    # Replay after the invoice is fully paid still returns the original payment.
    services.record_payment(
        invoice=invoice,
        amount=Decimal("1500.00"),
        method="CASH",
        idempotency_key=uuid.uuid4(),
        actor=owner,
    )
    after = services.record_payment(
        invoice=invoice,
        amount=Decimal("1000.00"),
        method="CASH",
        idempotency_key=key,
        actor=owner,
    )
    assert after.pk == first.pk
    assert Payment.objects.filter(invoice=invoice).count() == 2


def test_after_harvest_settlement_and_bank_methods(assignment_factory, farmer, owner):
    invoice = _invoice(assignment_factory, farmer, owner)
    payment = services.record_payment(
        invoice=invoice,
        amount=Decimal("500.00"),
        method="AFTER_HARVEST_SETTLEMENT",
        reference="Mandi sale 15-01",
        idempotency_key=uuid.uuid4(),
        actor=owner,
    )
    assert payment.method == "AFTER_HARVEST_SETTLEMENT"
    invoice.refresh_from_db()
    assert invoice.status == Invoice.Status.PARTIAL
    bank = services.record_payment(
        invoice=invoice,
        amount=Decimal("2000.00"),
        method="BANK",
        reference="NEFT-001",
        idempotency_key=uuid.uuid4(),
        actor=owner,
    )
    assert bank.pk != payment.pk
    invoice.refresh_from_db()
    assert invoice.status == Invoice.Status.PAID


def test_concurrent_payments_cannot_exceed_total(
    transactional_db, assignment_factory, farmer, owner
):
    invoice = _invoice(assignment_factory, farmer, owner)  # total 2500
    barrier = threading.Barrier(2)
    results: list[str] = []
    lock = threading.Lock()

    def attempt():
        barrier.wait()
        try:
            services.record_payment(
                invoice=invoice.pk,
                amount=Decimal("1500.00"),
                method="CASH",
                idempotency_key=uuid.uuid4(),
            )
            outcome = "ok"
        except BusinessRuleError as exc:
            outcome = exc.extra.get("rule", "err")
        finally:
            connection.close()
        with lock:
            results.append(outcome)

    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(lambda _: attempt(), range(2)))
    assert results.count("ok") == 1
    assert results.count("OVERPAYMENT") == 1
    invoice_obj = Invoice.objects.get(pk=invoice.pk)
    paid = sum(
        (Decimal(str(p.amount)) for p in Payment.objects.filter(invoice=invoice_obj)),
        Decimal("0.00"),
    )
    assert paid == Decimal("1500.00")
    assert paid <= invoice_obj.total
    invoice_obj.refresh_from_db()
    assert invoice_obj.status == Invoice.Status.PARTIAL


def test_concurrent_exact_total_only_one_wins(transactional_db, assignment_factory, farmer, owner):
    invoice = _invoice(assignment_factory, farmer, owner)  # total 2500
    barrier = threading.Barrier(2)
    results: list[str] = []
    lock = threading.Lock()

    def attempt():
        barrier.wait()
        try:
            services.record_payment(
                invoice=invoice.pk,
                amount=Decimal("2500.00"),
                method="UPI",
                reference=f"UTR-{uuid.uuid4().hex[:8]}",
                idempotency_key=uuid.uuid4(),
            )
            outcome = "ok"
        except BusinessRuleError as exc:
            outcome = exc.extra.get("rule", "err")
        finally:
            connection.close()
        with lock:
            results.append(outcome)

    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(lambda _: attempt(), range(2)))
    assert results.count("ok") == 1
    assert results.count("OVERPAYMENT") == 1
    assert Payment.objects.filter(invoice_id=invoice.pk).count() == 1
    inv = Invoice.objects.get(pk=invoice.pk)
    assert inv.status == Invoice.Status.PAID


def test_concurrent_same_idempotency_key_creates_one_payment(
    transactional_db, assignment_factory, farmer, owner
):
    invoice = _invoice(assignment_factory, farmer, owner)
    key = uuid.uuid4()
    barrier = threading.Barrier(2)
    payment_ids: list[int] = []
    errors: list[str] = []
    lock = threading.Lock()

    def attempt():
        barrier.wait()
        try:
            payment = services.record_payment(
                invoice=invoice.pk,
                amount=Decimal("500.00"),
                method="CASH",
                idempotency_key=key,
            )
            with lock:
                payment_ids.append(payment.pk)
        except Exception as exc:  # pragma: no cover - failure diagnostic path
            with lock:
                errors.append(repr(exc))
        finally:
            connection.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(lambda _: attempt(), range(2)))
    assert errors == []
    assert len(payment_ids) == 2
    assert len(set(payment_ids)) == 1
    assert Payment.objects.filter(invoice_id=invoice.pk).count() == 1
    assert LedgerEntry.objects.filter(entry_type="PAYMENT").count() == 1
    inv = Invoice.objects.get(pk=invoice.pk)
    assert inv.balance_due == Decimal("2000.00")
