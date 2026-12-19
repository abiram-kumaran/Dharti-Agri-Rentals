"""T7 maintenance: service-due thresholds, service records, breakdown re-queue & notices,
spare parts atomic stock control under concurrency, and the maintenance API."""

from __future__ import annotations

import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal

import pytest
from apps.accounts.models import AuditLog, Role, User
from apps.catalog.models import Machine
from apps.common.errors import BusinessRuleError, ValidationFailed
from apps.maintenance import selectors, services
from apps.maintenance.models import (
    Breakdown,
    Loan,
    PartUsage,
    ServiceRecord,
    SparePart,
)
from apps.notifications import templates
from apps.notifications.models import Outbox
from apps.operations import services as ops
from apps.operations.models import Job
from apps.scheduling import services as scheduling
from apps.scheduling.allocator import candidate_bundles, workday_bounds
from apps.scheduling.models import Assignment, Booking
from django.db import connection
from django.utils import timezone
from rest_framework.test import APIClient

pytestmark = pytest.mark.django_db


def _future_day(days: int = 3):
    return timezone.localdate() + timedelta(days=days)


def _confirm_on(booking_factory, machine, implement, operator, day, **booking_overrides):
    start = workday_bounds(day)[0]
    booking = booking_factory(
        window_start=start,
        window_end=start + timedelta(hours=3),
        **booking_overrides,
    )
    assignment = scheduling.confirm_assignment(
        booking=booking,
        machine=machine,
        implement=implement,
        operator=operator,
        work_start=start,
        work_end=start + timedelta(hours=3),
    )
    return booking, assignment


@pytest.fixture
def mechanic(db) -> User:
    return User.objects.create_user(
        phone="9876500003",
        name="Suresh Kumar",
        role=Role.MECHANIC,
    )


@pytest.fixture
def mechanic_client(mechanic):
    client = APIClient()
    client.force_authenticate(user=mechanic)
    return client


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


# --------------------------------------------------------------------------- due thresholds


def test_due_status_thresholds(tractor, tractor_b):
    tractor.engine_hours = Decimal("1000.00")
    tractor.service_interval_hours = Decimal("250.00")

    tractor.last_service_hours = Decimal("900.00")  # 100 h since service
    assert selectors.due_status_for_machine(tractor)["status"] == selectors.OK

    tractor.last_service_hours = Decimal("770.00")  # 230 h = interval - DUE_SOON(20)
    row = selectors.due_status_for_machine(tractor)
    assert row["status"] == selectors.DUE_SOON
    assert row["remaining_hours"] == "20.00"

    tractor.last_service_hours = Decimal("750.00")  # 250 h = interval
    assert selectors.due_status_for_machine(tractor)["status"] == selectors.OVERDUE

    tractor.last_service_hours = Decimal("650.00")  # 350 h = interval + HARD_STOP(100)
    assert selectors.due_status_for_machine(tractor)["status"] == selectors.HARD_STOP

    tractor.machine_type = Machine.MachineType.COMBINE
    assert selectors.due_status_for_machine(tractor)["pre_season_service_reminder"] is True
    assert selectors.due_status_for_machine(tractor_b)["pre_season_service_reminder"] is False


def test_allocator_excludes_hard_stopped_machines(tractor, tractor_b, service_types):
    tractor.engine_hours = Decimal("1000.00")
    tractor.service_interval_hours = Decimal("250.00")
    tractor.last_service_hours = Decimal("650.00")  # hard stop
    tractor.save(update_fields=["engine_hours", "service_interval_hours", "last_service_hours"])

    tractor_b.engine_hours = Decimal("1000.00")
    tractor_b.service_interval_hours = Decimal("250.00")
    tractor_b.last_service_hours = Decimal("900.00")
    tractor_b.save(update_fields=["engine_hours", "service_interval_hours", "last_service_hours"])
    machines, _, _ = candidate_bundles(service_types["TRACTOR_ROTAVATOR"])
    codes = {m.asset_code for m in machines}
    assert "TRC-01" not in codes
    assert "TRC-02" in codes


def test_list_due_machines_filters_and_orders(tractor, tractor_b, manager_client):
    tractor.engine_hours = Decimal("1000.00")
    tractor.service_interval_hours = Decimal("250.00")
    tractor.last_service_hours = Decimal("650.00")  # HARD_STOP
    tractor.save(update_fields=["engine_hours", "service_interval_hours", "last_service_hours"])
    tractor_b.engine_hours = Decimal("1000.00")
    tractor_b.service_interval_hours = Decimal("250.00")
    tractor_b.last_service_hours = Decimal("900.00")  # OK
    tractor_b.save(update_fields=["engine_hours", "service_interval_hours", "last_service_hours"])

    rows = selectors.list_due_machines()
    assert [r["asset_code"] for r in rows] == ["TRC-01", "TRC-02"]
    assert selectors.list_due_machines(status="HARD_STOP")[0]["asset_code"] == "TRC-01"

    resp = manager_client.get("/api/v1/maintenance/due?due=true")
    assert resp.status_code == 200
    body = resp.json()
    assert body["count"] == 1
    assert body["results"][0]["status"] == "HARD_STOP"


# --------------------------------------------------------------------------- service records


def test_record_service_updates_last_service_hours_for_scheduled_only(tractor, tractor_b, manager):
    tractor.engine_hours = Decimal("1000.00")
    tractor.last_service_hours = Decimal("700.00")
    tractor.service_interval_hours = Decimal("250.00")
    tractor.save(update_fields=["engine_hours", "last_service_hours", "service_interval_hours"])
    assert selectors.due_status_for_machine(tractor)["status"] == selectors.OVERDUE

    record = services.record_service(
        tractor,
        kind=ServiceRecord.Kind.SCHEDULED,
        done_at_hours=Decimal("1000.00"),
        done_on=timezone.localdate(),
        cost=Decimal("1800.00"),
        notes="Engine oil + filter",
        actor=manager,
    )
    tractor.refresh_from_db()
    assert tractor.last_service_hours == Decimal("1000.00")
    assert record.mechanic_id == manager.pk
    assert selectors.due_status_for_machine(tractor)["status"] == selectors.OK
    assert AuditLog.objects.filter(entity="service_record", action="CREATE").exists()

    tractor_b.engine_hours = Decimal("1000.00")
    tractor_b.last_service_hours = Decimal("800.00")
    tractor_b.save(update_fields=["engine_hours", "last_service_hours"])
    services.record_service(
        tractor_b,
        kind=ServiceRecord.Kind.REPAIR,
        done_at_hours=Decimal("990.00"),
        done_on=timezone.localdate(),
        cost=Decimal("450.00"),
        actor=manager,
    )
    tractor_b.refresh_from_db()
    assert tractor_b.last_service_hours == Decimal("800.00")  # repair does not reset service

    # A later-dated older service reading does not move last_service_hours backwards.
    services.record_service(
        tractor,
        kind=ServiceRecord.Kind.SCHEDULED,
        done_at_hours=Decimal("900.00"),
        done_on=timezone.localdate(),
        cost=Decimal("800.00"),
        actor=manager,
    )
    tractor.refresh_from_db()
    assert tractor.last_service_hours == Decimal("1000.00")


def test_service_record_api_validation_and_payload(
    tractor, mechanic, mechanic_client, operator_client
):
    resp = mechanic_client.post(
        "/api/v1/maintenance/service-records",
        {
            "machine_id": tractor.pk,
            "kind": "SCHEDULED",
            "done_at_hours": "1000.00",
            "done_on": timezone.localdate().isoformat(),
            "cost": "1500.00",
            "notes": "250 h service",
        },
        format="json",
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["machine"]["asset_code"] == "TRC-01"
    assert body["due_status"]["status"] == "OK"
    assert body["due_status"]["hours_since_service"] == "0.00"
    assert body["mechanic"]["id"] == mechanic.pk

    bad = mechanic_client.post(
        "/api/v1/maintenance/service-records",
        {
            "machine_id": tractor.pk,
            "kind": "SCHEDULED",
            "done_at_hours": "1000.00",
            "done_on": timezone.localdate().isoformat(),
            "cost": "-5.00",
        },
        format="json",
    )
    assert bad.status_code == 400
    assert bad.json()["error"]["code"] == "VALIDATION_ERROR"
    assert "cost" in bad.json()["error"]["fields"]

    assert operator_client.get("/api/v1/maintenance/service-records").status_code == 403


# --------------------------------------------------------------------------- breakdowns


def test_breakdown_cancels_requeues_notifies_and_resolves(
    booking_factory, tractor, rotavator, operator, operator_user, manager
):
    b1, a1 = _confirm_on(booking_factory, tractor, rotavator, operator, _future_day(3))
    b2, a2 = _confirm_on(booking_factory, tractor, rotavator, operator, _future_day(4))
    q1 = Booking.objects.get(pk=b1.pk).queue_ts
    q2 = Booking.objects.get(pk=b2.pk).queue_ts
    job = ops.start_job(
        assignment=a1,
        client_uuid=uuid.uuid4(),
        start_hour_meter=Decimal("1000.00"),
        client_recorded_at=timezone.now() - timedelta(hours=3, minutes=10),
        actor=operator_user,
    )
    assert job.status == Job.Status.STARTED

    breakdown = services.report_breakdown(tractor, "Gearbox failure", actor=manager)
    assert breakdown.status == Breakdown.Status.OPEN
    tractor.refresh_from_db()
    assert tractor.status == Machine.Status.OUT_OF_SERVICE

    a1.refresh_from_db()
    a2.refresh_from_db()
    assert a1.status == Assignment.Status.CANCELLED
    assert a2.status == Assignment.Status.CANCELLED
    assert a1.cancel_reason == "MACHINE_BREAKDOWN"
    assert a2.cancel_reason == "MACHINE_BREAKDOWN"

    b1.refresh_from_db()
    b2.refresh_from_db()
    assert b1.status == Booking.Status.WAITLISTED
    assert b2.status == Booking.Status.WAITLISTED
    assert b1.queue_ts == q1  # original queue_ts kept
    assert b2.queue_ts == q2
    assert breakdown._cancelled_jobs == [job.pk]
    assert len(breakdown._affected) == 2

    job.refresh_from_db()
    assert job.status == Job.Status.CANCELLED
    assert "Gearbox failure" in job.resolution_note
    assert job.ended_at is not None
    assert AuditLog.objects.filter(entity="job", entity_id=str(job.pk), action="CANCEL").exists()
    assert AuditLog.objects.filter(entity="breakdown", action="REPORT").exists()

    alert = Outbox.objects.get(template_code="MECHANIC_ALERT")
    assert "TRC-01" in alert.rendered_text
    assert "Gearbox failure" in alert.rendered_text
    assert alert.phone == manager.phone  # no MECHANIC role user exists -> staff fallback
    assert alert.dedupe_key == f"mechanic-alert:breakdown:{breakdown.pk}"

    delays = Outbox.objects.filter(template_code="BREAKDOWN_DELAY").order_by("message_id")
    assert delays.count() == 2
    assert {d.payload["token_no"] for d in delays} == {b1.token_no, b2.token_no}
    for row in delays:
        assert f"#{row.payload['token_no']}" in row.rendered_text
        assert "{" not in row.rendered_text and "}" not in row.rendered_text

    with pytest.raises(BusinessRuleError) as excinfo:
        services.report_breakdown(tractor, "Second report", actor=manager)
    assert excinfo.value.extra.get("rule") == "BREAKDOWN_ALREADY_OPEN"

    resolved = services.resolve_breakdown(breakdown, note="Gearbox replaced", actor=manager)
    assert resolved.status == Breakdown.Status.RESOLVED
    assert resolved.resolved_at is not None
    tractor.refresh_from_db()
    assert tractor.status == Machine.Status.AVAILABLE
    assert AuditLog.objects.filter(entity="breakdown", action="RESOLVE").exists()
    # Resolve request is idempotent and the allocator re-plans waiting bookings.
    again = services.resolve_breakdown(breakdown, actor=manager)
    assert again.status == Breakdown.Status.RESOLVED
    b1.refresh_from_db()
    b2.refresh_from_db()
    assert b1.status == Booking.Status.CONFIRMED
    assert b2.status == Booking.Status.CONFIRMED


def test_breakdown_part_waiting_when_stock_zero_and_part_available_otherwise(
    tractor, tractor_b, manager
):
    part = SparePart.objects.create(
        name="Gearbox bearing", part_no="GB-001", qty_on_hand=0, reorder_level=2
    )
    waiting = services.report_breakdown(tractor, "Bearing noise", actor=manager, required_part=part)
    assert waiting.status == Breakdown.Status.PART_WAITING
    assert waiting.required_part_id == part.pk
    tractor.refresh_from_db()
    assert tractor.status == Machine.Status.OUT_OF_SERVICE
    services.resolve_breakdown(waiting, actor=manager)
    tractor.refresh_from_db()
    assert tractor.status == Machine.Status.AVAILABLE

    part.qty_on_hand = 2
    part.save(update_fields=["qty_on_hand"])
    ready = services.report_breakdown(tractor_b, "Belt snapped", actor=manager, required_part=part)
    assert ready.status == Breakdown.Status.OPEN

    with pytest.raises(BusinessRuleError) as excinfo:
        services.report_breakdown(
            Machine.objects.create(
                asset_code="TRC-RET",
                kind="POWER_UNIT",
                machine_type="TRACTOR",
                status=Machine.Status.RETIRED,
            ),
            "retired",
            actor=manager,
        )
    assert excinfo.value.extra.get("rule") == "MACHINE_RETIRED"


def test_breakdown_api_flow_and_patch_resolve(
    booking_factory, tractor, rotavator, operator, mechanic_client, operator_client
):
    booking, assignment = _confirm_on(booking_factory, tractor, rotavator, operator, _future_day(5))
    resp = mechanic_client.post(
        "/api/v1/breakdowns",
        {"machine_id": tractor.pk, "description": "Hydraulic leak", "job_id": None},
        format="json",
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["status"] == "OPEN"
    assert body["machine"]["status"] == "OUT_OF_SERVICE"
    assert body["affected_bookings"][0]["booking_id"] == booking.token_no
    bd_id = body["id"]
    assignment.refresh_from_db()
    assert assignment.status == Assignment.Status.CANCELLED

    # Mechanic alert goes to the reporting mechanic.
    alert = Outbox.objects.get(template_code="MECHANIC_ALERT")
    assert alert.phone == "9876500003"
    assert "Hydraulic leak" in alert.rendered_text

    # Progress status via PATCH.
    progress = mechanic_client.patch(
        f"/api/v1/breakdowns/{bd_id}",
        {"status": "MECHANIC_ASSIGNED", "note": "On the way"},
        format="json",
    )
    assert progress.status_code == 200
    assert progress.json()["status"] == "MECHANIC_ASSIGNED"

    resolved = mechanic_client.patch(
        f"/api/v1/breakdowns/{bd_id}",
        {"status": "RESOLVED", "reason": "Hose replaced"},
        format="json",
    )
    assert resolved.status_code == 200
    assert resolved.json()["status"] == "RESOLVED"
    assert resolved.json()["machine"]["status"] == "AVAILABLE"
    assert AuditLog.objects.filter(entity="breakdown", action="RESOLVE").exists()

    assert (
        mechanic_client.patch(
            f"/api/v1/breakdowns/{bd_id}", {"status": "OPEN"}, format="json"
        ).status_code
        == 422
    )
    assert operator_client.get("/api/v1/breakdowns").status_code == 403
    listing = mechanic_client.get("/api/v1/breakdowns?status=RESOLVED")
    assert listing.status_code == 200
    assert listing.json()["count"] == 1


# --------------------------------------------------------------------------- parts


def test_use_part_sequential_and_validation(tractor, manager):
    part = services.create_part(
        name="V-belt", part_no="BLT-01", qty_on_hand=5, reorder_level=2, actor=manager
    )
    usage = services.use_part(part, tractor, 2, actor=manager)
    assert usage.qty == 2
    part.refresh_from_db()
    assert part.qty_on_hand == 3
    assert PartUsage.objects.filter(part=part).count() == 1
    assert AuditLog.objects.filter(entity="part_usage", action="CREATE").exists()

    with pytest.raises(BusinessRuleError) as excinfo:
        services.use_part(part, tractor, 4, actor=manager)
    assert excinfo.value.extra.get("rule") == "INSUFFICIENT_STOCK"
    part.refresh_from_db()
    assert part.qty_on_hand == 3

    with pytest.raises(ValidationFailed) as excinfo:
        services.use_part(part, tractor, 0, actor=manager)
    assert "qty" in excinfo.value.fields

    with pytest.raises(ValidationFailed) as excinfo:
        services.create_part(name="V-belt", part_no="BLT-01", actor=manager)
    assert "part_no" in excinfo.value.fields


def test_concurrent_part_use_never_goes_negative(transactional_db, tractor, manager):
    part = SparePart.objects.create(
        name="V-belt", part_no="BLT-RACE", qty_on_hand=6, reorder_level=2
    )
    barrier = threading.Barrier(2)
    results: list[str] = []
    lock = threading.Lock()

    def attempt():
        barrier.wait()
        try:
            services.use_part(part.pk, tractor.pk, 4, actor=manager)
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
    assert results.count("INSUFFICIENT_STOCK") == 1
    part.refresh_from_db()
    assert part.qty_on_hand == 2  # never negative
    assert PartUsage.objects.filter(part=part).count() == 1


def test_parts_api_crud_low_stock_use_and_permissions(tractor, mechanic_client, operator_client):
    created = mechanic_client.post(
        "/api/v1/parts",
        {
            "name": "Seed drill tube",
            "part_no": "SDT-01",
            "qty_on_hand": 3,
            "reorder_level": 5,
            "unit_cost": "120.00",
        },
        format="json",
    )
    assert created.status_code == 201
    part = created.json()
    assert part["low_stock"] is True
    part_id = part["id"]

    dup = mechanic_client.post(
        "/api/v1/parts", {"name": "Duplicate", "part_no": "SDT-01"}, format="json"
    )
    assert dup.status_code == 400
    assert "part_no" in dup.json()["error"]["fields"]

    low = mechanic_client.get("/api/v1/parts/low-stock")
    assert low.status_code == 200
    assert low.json()["count"] == 1

    patched = mechanic_client.patch(f"/api/v1/parts/{part_id}", {"qty_on_hand": 8}, format="json")
    assert patched.status_code == 200
    assert patched.json()["low_stock"] is False
    assert mechanic_client.get("/api/v1/parts/low-stock").json()["count"] == 0

    used = mechanic_client.post(
        f"/api/v1/parts/{part_id}/use",
        {"machine_id": tractor.pk, "qty": 4, "used_on": timezone.localdate().isoformat()},
        format="json",
    )
    assert used.status_code == 201
    assert used.json()["part"]["qty_on_hand"] == 4

    too_much = mechanic_client.post(
        f"/api/v1/parts/{part_id}/use", {"machine_id": tractor.pk, "qty": 99}, format="json"
    )
    assert too_much.status_code == 422
    assert too_much.json()["error"]["rule"] == "INSUFFICIENT_STOCK"

    in_use = mechanic_client.delete(f"/api/v1/parts/{part_id}")
    assert in_use.status_code == 422
    assert in_use.json()["error"]["rule"] == "PART_IN_USE"

    other = mechanic_client.post(
        "/api/v1/parts", {"name": "Unused part", "part_no": "UNU-01"}, format="json"
    )
    assert mechanic_client.delete(f"/api/v1/parts/{other.json()['id']}").status_code == 204

    assert operator_client.get("/api/v1/parts").status_code == 403
    assert (
        operator_client.post(
            "/api/v1/parts", {"name": "Nope", "part_no": "NOPE"}, format="json"
        ).status_code
        == 403
    )


# --------------------------------------------------------------------------- subsidy & loans


def test_subsidy_claims_and_loans_api(owner, manager, tractor, mechanic_client, operator_client):
    from rest_framework.test import APIClient

    owner_client = APIClient()
    owner_client.force_authenticate(user=owner)
    manager_client = APIClient()
    manager_client.force_authenticate(user=manager)

    # Mechanic and Operator are strictly blocked from financial claims/loans.
    assert (
        mechanic_client.post(
            "/api/v1/subsidy-claims",
            {"machine_id": tractor.pk, "scheme": "SMAM", "eligible_cost": "100000.00"},
            format="json",
        ).status_code
        == 403
    )
    assert mechanic_client.get("/api/v1/subsidy-claims").status_code == 403
    assert mechanic_client.get("/api/v1/loans").status_code == 403
    assert operator_client.get("/api/v1/subsidy-claims").status_code == 403

    # Manager can view claims/loans, but only Owner can file a claim.
    assert manager_client.get("/api/v1/subsidy-claims").status_code == 200
    assert (
        manager_client.post(
            "/api/v1/subsidy-claims",
            {"machine_id": tractor.pk, "scheme": "SMAM", "eligible_cost": "100000.00"},
            format="json",
        ).status_code
        == 403
    )

    resp = owner_client.post(
        "/api/v1/subsidy-claims",
        {
            "machine_id": tractor.pk,
            "scheme": "SMAM tractor subsidy",
            "eligible_cost": "100000.00",
            "percent": "40",
            "cap_note": "Check state cap before filing",
        },
        format="json",
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["claim_amount"] == "40000.00"
    assert body["status"] == "DRAFT"
    assert body["cap_note"].startswith("Check state cap")

    listing = owner_client.get("/api/v1/subsidy-claims")
    assert listing.status_code == 200
    assert listing.json()["count"] == 1

    Loan.objects.create(
        machine=tractor, emi_amount=Decimal("12000.00"), due_day=10, remaining_emis=24
    )
    loans = owner_client.get("/api/v1/loans")
    assert loans.status_code == 200
    assert loans.json()["results"][0]["emi_amount"] == "12000.00"
    assert loans.json()["results"][0]["machine"]["asset_code"] == "TRC-01"
    assert manager_client.get("/api/v1/loans").status_code == 200
    assert mechanic_client.get("/api/v1/loans").status_code == 403
    assert operator_client.get("/api/v1/loans").status_code == 403

    # Field operator can REPORT a breakdown directly so the mechanic is alerted immediately.
    op_bd = operator_client.post(
        "/api/v1/breakdowns",
        {"machine_id": tractor.pk, "description": "Field radiator leak"},
        format="json",
    )
    assert op_bd.status_code == 201
    assert operator_client.get("/api/v1/breakdowns").status_code == 403


def test_pb_notification_templates_fill_every_placeholder():
    samples = {
        "JOB_OTP": {"area": "3.00", "otp": "123456"},
        "BILL": {
            "farmer_name": "Kisan",
            "invoice_no": "DAR-2026-000001",
            "date": "19-12-2026",
            "service_name": "Tractor",
            "qty_text": "3 घंटे",
            "rate": "1000.00",
            "total": "3000.00",
            "balance_due": "3000.00",
            "due_date": "18-01-2027",
        },
        "STUBBLE_ADVICE": {"date": "22-12-2026"},
        "TOOL_OVERDUE": {
            "farmer_name": "Kisan",
            "tool_name": "Battery sprayer (SPR-001)",
            "due_date": "18-12-2026",
            "late_fee": "300.00",
        },
        "MECHANIC_ALERT": {
            "machine": "TRC-01",
            "description": "Gearbox failure",
            "village": "Sanwer",
        },
        "BREAKDOWN_DELAY": {
            "farmer_name": "Kisan",
            "token_no": 12,
            "date": "22-12-2026",
        },
    }
    for code, context in samples.items():
        text = templates.render(code, context)
        assert text
        assert "{" not in text and "}" not in text
    with pytest.raises(ValidationFailed) as excinfo:
        templates.render("MECHANIC_ALERT", {"machine": "TRC-01"})
    assert "payload" in excinfo.value.fields
