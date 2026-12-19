"""Billing API: invoices/payments/receivables/reminders/operator pay + role access (T10)."""

from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta
from decimal import Decimal

import pytest
from apps.accounts.models import Role, User
from apps.billing import services
from apps.billing.models import Invoice, Reminder
from apps.farmers.models import Farmer, Field, Village
from apps.notifications.models import Outbox
from apps.operations.models import Job
from django.utils import timezone
from rest_framework.test import APIClient

pytestmark = pytest.mark.django_db


@pytest.fixture
def manager_client(manager):
    client = APIClient()
    client.force_authenticate(user=manager)
    return client


@pytest.fixture
def operator_client(operator_user):
    client = APIClient()
    client.force_authenticate(user=operator_user)
    return client


_SEQ = {"n": 0}


def _assignment(assignment_factory, booking_factory, *, day_offset=None, farmer=None, field=None):
    _SEQ["n"] += 1
    offset = _SEQ["n"] if day_offset is None else day_offset
    start = timezone.make_aware(datetime(2026, 12, 22, 6, 0)) + timedelta(days=offset)
    overrides = {}
    if farmer is not None:
        overrides["farmer"] = farmer
    if field is not None:
        overrides["field"] = field
    booking = booking_factory(
        window_start=start, window_end=start + timedelta(hours=6), **overrides
    )
    return assignment_factory(booking=booking, start=start, end=start + timedelta(hours=3))


def _job(assignment_factory, booking_factory, *, hours="2.50", started_at=None, ended_at=None):
    assignment = _assignment(assignment_factory, booking_factory)
    moment = started_at or timezone.now()
    return Job.objects.create(
        assignment=assignment,
        client_uuid=uuid.uuid4(),
        started_at=moment,
        ended_at=ended_at if ended_at is not None else moment,
        start_hour_meter=Decimal("100.00"),
        end_hour_meter=Decimal("100.00") + Decimal(hours),
    )


def _invoice(assignment_factory, booking_factory, farmer, owner, **kwargs):
    job = _job(assignment_factory, booking_factory, hours=kwargs.pop("hours", "2.50"))
    return services.create_invoice_for_job(job, actor=owner, **kwargs)


def test_payment_api_flow_replay_and_errors(
    manager_client, owner, assignment_factory, booking_factory, farmer
):
    invoice = _invoice(assignment_factory, booking_factory, farmer, owner)
    payload = {
        "invoice_id": invoice.pk,
        "amount": "1000.00",
        "method": "CASH",
        "idempotency_key": str(uuid.uuid4()),
    }
    resp = manager_client.post("/api/v1/payments", payload, format="json")
    assert resp.status_code == 201
    body = resp.json()
    assert body["payment"]["amount"] == "1000.00"
    assert body["payment"]["method"] == "CASH"
    assert body["payment"]["received_by"]["id"] == manager_client.handler._force_user.pk
    assert body["invoice"]["status"] == "PARTIAL"
    assert body["invoice"]["balance_due"] == "1500.00"

    replay = manager_client.post("/api/v1/payments", payload, format="json")
    assert replay.status_code == 201
    assert replay.json()["payment"]["id"] == body["payment"]["id"]

    over = manager_client.post(
        "/api/v1/payments",
        {
            "invoice_id": invoice.pk,
            "amount": "2000.00",
            "method": "CASH",
            "idempotency_key": str(uuid.uuid4()),
        },
        format="json",
    )
    assert over.status_code == 422
    assert over.json()["error"]["code"] == "BUSINESS_RULE"
    assert over.json()["error"]["rule"] == "OVERPAYMENT"

    upi_missing = manager_client.post(
        "/api/v1/payments",
        {
            "invoice_id": invoice.pk,
            "amount": "500.00",
            "method": "UPI",
            "idempotency_key": str(uuid.uuid4()),
        },
        format="json",
    )
    assert upi_missing.status_code == 400
    assert upi_missing.json()["error"]["code"] == "VALIDATION_ERROR"
    assert "reference" in upi_missing.json()["error"]["fields"]

    deposit_method = manager_client.post(
        "/api/v1/payments",
        {
            "invoice_id": invoice.pk,
            "amount": "500.00",
            "method": "DEPOSIT",
            "idempotency_key": str(uuid.uuid4()),
        },
        format="json",
    )
    assert deposit_method.status_code == 400
    assert "method" in deposit_method.json()["error"]["fields"]

    missing_invoice = manager_client.post(
        "/api/v1/payments",
        {
            "invoice_id": 999999,
            "amount": "100.00",
            "method": "CASH",
            "idempotency_key": str(uuid.uuid4()),
        },
        format="json",
    )
    assert missing_invoice.status_code == 404


def test_invoice_list_detail_and_farmer_object_access(
    owner, manager, assignment_factory, booking_factory, farmer, field
):
    invoice = _invoice(assignment_factory, booking_factory, farmer, owner)

    other_village = Village.objects.create(name="Mhow", district="Indore")
    other_farmer = Farmer.objects.create(
        name="Dusra Kisan", phone="9000000002", village=other_village
    )
    other_field = Field.objects.create(
        farmer=other_farmer, village=other_village, label="South", area_acres=Decimal("2.00")
    )
    service_type = assignment_factory().booking.service_type
    other_start = timezone.make_aware(datetime(2026, 12, 29, 6, 0))
    other_booking = booking_factory(
        farmer=other_farmer,
        field=other_field,
        service_type=service_type,
        window_start=other_start,
        window_end=other_start + timedelta(hours=3),
        status="CONFIRMED",
    )
    other_assignment = assignment_factory(
        booking=other_booking, start=other_start, end=other_start + timedelta(hours=3)
    )
    other_job = Job.objects.create(
        assignment=other_assignment,
        client_uuid=uuid.uuid4(),
        started_at=timezone.now(),
        ended_at=timezone.now(),
        start_hour_meter=Decimal("10.00"),
        end_hour_meter=Decimal("12.50"),
    )
    other_invoice = services.create_invoice_for_job(other_job, actor=owner)

    staff_client = APIClient()
    staff_client.force_authenticate(user=manager)
    listing = staff_client.get("/api/v1/invoices")
    assert listing.status_code == 200
    assert listing.json()["count"] == 2
    dto = staff_client.get(f"/api/v1/invoices/{invoice.pk}").json()
    assert dto["invoice_no"] == invoice.invoice_no
    assert dto["lines"][0]["unit"] == "HOUR"
    assert dto["payments"] == []
    assert staff_client.get("/api/v1/invoices?status=PAID").json()["count"] == 0
    assert staff_client.get("/api/v1/invoices?status=NOPE").status_code == 400

    farmer_user = User.objects.create_user(
        phone="9000000001",
        name="Kisan Ram",
        password="demo1234",  # noqa: S106
        role=Role.FARMER,
    )
    farmer.user = farmer_user
    farmer.save(update_fields=["user"])
    farmer_client = APIClient()
    farmer_client.force_authenticate(user=farmer_user)
    own = farmer_client.get("/api/v1/invoices")
    assert own.status_code == 200
    assert [row["id"] for row in own.json()["results"]] == [invoice.pk]
    assert farmer_client.get(f"/api/v1/invoices/{invoice.pk}").status_code == 200
    forbidden = farmer_client.get(f"/api/v1/invoices/{other_invoice.pk}")
    assert forbidden.status_code == 403
    assert forbidden.json()["error"]["code"] == "FORBIDDEN"
    assert farmer_client.post("/api/v1/payments", {}, format="json").status_code == 403

    operator = User.objects.create_user(
        phone="9876500111",
        name="Op",
        password="demo1234",  # noqa: S106
        role=Role.OPERATOR,
    )
    operator_client = APIClient()
    operator_client.force_authenticate(user=operator)
    assert operator_client.get("/api/v1/invoices").status_code == 403
    assert APIClient().get("/api/v1/invoices").status_code == 401


def test_receivables_aging_by_village_and_farmer(
    manager_client, owner, assignment_factory, booking_factory, farmer, village, field
):
    today = timezone.localdate()
    # Village 1: 40 days old (31-60 bucket) and 5 days old (0-30).
    inv_old = _invoice(
        assignment_factory,
        booking_factory,
        farmer,
        owner,
        issue_date=today - timedelta(days=40),
        due_date=today - timedelta(days=10),
    )
    services.record_payment(
        invoice=inv_old,
        amount=Decimal("500.00"),
        method="CASH",
        idempotency_key=uuid.uuid4(),
        actor=owner,
    )  # 2500 - 500 = 2000 outstanding
    inv_new = _invoice(
        assignment_factory,
        booking_factory,
        farmer,
        owner,
        issue_date=today - timedelta(days=5),
    )
    # Village 2: 75 days old (60+ bucket).
    village_b = Village.objects.create(name="Mhow", district="Indore")
    farmer_b = Farmer.objects.create(name="Dusra Kisan", phone="9000000003", village=village_b)
    field_b = Field.objects.create(
        farmer=farmer_b, village=village_b, label="West", area_acres=Decimal("2.00")
    )
    job_b = Job.objects.create(
        assignment=_assignment(assignment_factory, booking_factory, farmer=farmer_b, field=field_b),
        client_uuid=uuid.uuid4(),
        started_at=timezone.now(),
        ended_at=timezone.now(),
        start_hour_meter=Decimal("0.00"),
        end_hour_meter=Decimal("2.50"),
    )
    inv_b = services.create_invoice_for_job(
        job_b, actor=owner, issue_date=today - timedelta(days=75)
    )

    resp = manager_client.get("/api/v1/receivables?group_by=village")
    assert resp.status_code == 200
    body = resp.json()
    assert body["group_by"] == "village"
    assert body["total"] == "7000.00"
    by_village = {row["village"]: row for row in body["results"]}
    assert by_village["Sanwer"]["bucket_0_30"] == "2500.00"
    assert by_village["Sanwer"]["bucket_31_60"] == "2000.00"
    assert by_village["Sanwer"]["bucket_60_plus"] == "0.00"
    assert by_village["Sanwer"]["total"] == "4500.00"
    assert by_village["Mhow"]["bucket_60_plus"] == "2500.00"
    assert by_village["Mhow"]["bucket_0_30"] == "0.00"

    by_farmer = manager_client.get("/api/v1/receivables?group_by=farmer").json()
    assert by_farmer["total"] == "7000.00"
    assert {row["farmer"] for row in by_farmer["results"]} == {"Kisan Ram", "Dusra Kisan"}
    assert manager_client.get("/api/v1/receivables?group_by=week").status_code == 400
    # Overdue filter on invoices.
    overdue = manager_client.get("/api/v1/invoices?overdue=true").json()
    assert {row["id"] for row in overdue["results"]} == {inv_old.pk, inv_b.pk}
    assert inv_new.status == Invoice.Status.UNPAID


def test_send_reminder_levels_idempotent_and_paid_guard(
    manager_client, owner, assignment_factory, booking_factory, farmer
):
    invoice = _invoice(
        assignment_factory,
        booking_factory,
        farmer,
        owner,
        issue_date=timezone.localdate() - timedelta(days=30),
        due_date=timezone.localdate(),
    )
    first = manager_client.post(f"/api/v1/invoices/{invoice.pk}/send-reminder", {}, format="json")
    assert first.status_code == 200
    body = first.json()
    assert body["reminder"]["level"] == 1
    assert body["outbox"]["template_code"] == "REMINDER_1"
    assert "2500.00" in body["outbox"]["rendered_text"]
    assert "{" not in body["outbox"]["rendered_text"]
    assert "http" not in body["outbox"]["rendered_text"].lower()

    replay = manager_client.post(
        f"/api/v1/invoices/{invoice.pk}/send-reminder", {"level": 1}, format="json"
    )
    assert replay.status_code == 200
    assert replay.json()["created"] is False
    assert replay.json()["outbox"]["message_id"] == body["outbox"]["message_id"]
    assert Reminder.objects.filter(invoice=invoice, level=1).count() == 1
    assert Outbox.objects.filter(dedupe_key=f"reminder:{invoice.pk}:1").count() == 1

    second = manager_client.post(
        f"/api/v1/invoices/{invoice.pk}/send-reminder", {}, format="json"
    ).json()
    assert second["reminder"]["level"] == 2
    assert second["outbox"]["template_code"] == "REMINDER_2"
    third = manager_client.post(
        f"/api/v1/invoices/{invoice.pk}/send-reminder", {"level": 3}, format="json"
    ).json()
    assert third["outbox"]["template_code"] == "REMINDER_3"
    exhausted = manager_client.post(
        f"/api/v1/invoices/{invoice.pk}/send-reminder", {}, format="json"
    )
    assert exhausted.status_code == 422
    assert exhausted.json()["error"]["rule"] == "REMINDER_LIMIT"

    services.record_payment(
        invoice=invoice,
        amount=Decimal("2500.00"),
        method="CASH",
        idempotency_key=uuid.uuid4(),
        actor=owner,
    )
    paid = manager_client.post(
        f"/api/v1/invoices/{invoice.pk}/send-reminder", {"level": 1}, format="json"
    )
    assert paid.status_code == 422
    assert paid.json()["error"]["rule"] == "INVOICE_ALREADY_PAID"
    assert manager_client.post("/api/v1/invoices/999999/send-reminder").status_code == 404


def test_operator_pay_endpoint_and_mark_paid(
    manager_client, operator_client, owner, operator, assignment_factory, booking_factory
):
    started = timezone.make_aware(datetime(2026, 12, 10, 6, 0))
    ended = timezone.make_aware(datetime(2026, 12, 10, 9, 10))  # 3h10 -> 3.25 h
    job = _job(
        assignment_factory, booking_factory, hours="3.00", started_at=started, ended_at=ended
    )
    entry = services.record_operator_time(job, actor=owner)
    assert entry.hours == Decimal("3.25")
    assert entry.amount == Decimal("487.50")
    assert entry.pay_period == "2026-12"

    resp = manager_client.get(f"/api/v1/operators/{operator.pk}/pay?period=2026-12")
    assert resp.status_code == 200
    body = resp.json()
    assert body["operator"]["id"] == operator.pk
    assert body["period"] == "2026-12"
    assert body["total_hours"] == "3.25"
    assert body["total_amount"] == "487.50"
    assert body["unpaid_amount"] == "487.50"
    assert body["entries"][0]["job_id"] == job.pk
    assert body["periods"] == ["2026-12"]

    empty = manager_client.get(f"/api/v1/operators/{operator.pk}/pay?period=2026-11").json()
    assert empty["entries"] == []
    assert empty["total_amount"] == "0.00"

    assert manager_client.get(f"/api/v1/operators/{operator.pk}/pay?period=bad").status_code == 400
    assert manager_client.get("/api/v1/operators/999999/pay?period=2026-12").status_code == 404
    assert (
        operator_client.get(f"/api/v1/operators/{operator.pk}/pay?period=2026-12").status_code
        == 403
    )

    # Only Owner approves payroll disbursements; Manager gets 403.
    assert (
        manager_client.post(
            f"/api/v1/operators/{operator.pk}/pay/mark-paid",
            {"period": "2026-12"},
            format="json",
        ).status_code
        == 403
    )
    owner_client = APIClient()
    owner_client.force_authenticate(user=owner)

    mark = owner_client.post(
        f"/api/v1/operators/{operator.pk}/pay/mark-paid",
        {"period": "2026-12"},
        format="json",
    )
    assert mark.status_code == 200
    assert mark.json()["paid"]["paid_count"] == 1
    assert mark.json()["unpaid_amount"] == "0.00"
    entry.refresh_from_db()
    assert entry.paid_on == timezone.localdate()
    replay = owner_client.post(
        f"/api/v1/operators/{operator.pk}/pay/mark-paid",
        {"period": "2026-12"},
        format="json",
    ).json()
    assert replay["paid"]["paid_count"] == 0
    assert date(2026, 12, 10) < timezone.localdate()
