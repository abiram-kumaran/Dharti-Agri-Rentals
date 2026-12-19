"""T9 job flow: idempotent start, meter rules, discrepancy at 15%, one invoice, disputes.

Covers docs/04 §4.6, §4.9 stubble follow-up, §4.11 fuel fields and docs/08 T9.
"""

from __future__ import annotations

import re
from datetime import timedelta
from decimal import Decimal
from io import BytesIO

import pytest
from apps.accounts.models import AuditLog
from apps.billing.models import Invoice, LedgerAccount, LedgerEntry, OperatorTimeEntry
from apps.catalog.models import Machine
from apps.common.errors import BusinessRuleError, Forbidden, ValidationFailed
from apps.notifications.models import Outbox
from apps.operations import services as ops
from apps.operations.models import FuelLog, IdleEvent, Job
from apps.operations.validators import MAX_PHOTO_BYTES, validate_photo
from apps.scheduling import services as scheduling
from apps.scheduling.allocator import workday_bounds
from apps.scheduling.models import Assignment, Booking
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from PIL import Image
from rest_framework.test import APIClient

pytestmark = pytest.mark.django_db


def _jpeg_bytes(color="green") -> bytes:
    buf = BytesIO()
    Image.new("RGB", (8, 8), color).save(buf, format="JPEG")
    return buf.getvalue()


def _png_bytes() -> bytes:
    buf = BytesIO()
    Image.new("RGB", (8, 8), "blue").save(buf, format="PNG")
    return buf.getvalue()


def _upload(name="proof.jpg", data=None, content_type="image/jpeg"):
    return SimpleUploadedFile(name, data if data is not None else _jpeg_bytes(), content_type)


def _future_day(days: int = 3):
    return timezone.localdate() + timedelta(days=days)


@pytest.fixture
def confirmed_assignment(booking_factory, tractor, rotavator, operator):
    def make(
        *,
        days: int = 3,
        service=None,
        machine=None,
        implement="__default__",
        operator_=None,
        booking=None,
    ):
        day = _future_day(days)
        start = workday_bounds(day)[0]
        booking = booking or booking_factory(
            window_start=start,
            window_end=start + timedelta(hours=3),
            **({"service_type": service} if service is not None else {}),
        )
        return scheduling.confirm_assignment(
            booking=booking,
            machine=machine or tractor,
            implement=rotavator if implement == "__default__" else implement,
            operator=operator if operator_ is None else operator_,
            work_start=start,
            work_end=start + timedelta(hours=3),
        )

    return make


@pytest.fixture
def started_job(confirmed_assignment, operator_user):
    def make(*, start_meter=Decimal("1000.00"), days=3, assignment=None, **kwargs):
        assignment = assignment or confirmed_assignment(days=days, **kwargs)
        started_at = timezone.now() - timedelta(hours=3, minutes=10)
        job = ops.start_job(
            assignment=assignment,
            client_uuid=__import__("uuid").uuid4(),
            start_hour_meter=start_meter,
            client_recorded_at=started_at,
            actor=operator_user,
        )
        return job

    return make


def _finish(job, operator_user, *, end_meter=Decimal("1003.00"), area=Decimal("3.00"), **kw):
    return ops.finish_job(
        job=job,
        end_hour_meter=end_meter,
        recorded_area_acres=area,
        finish_photo=_upload(),
        ended_at=timezone.now(),
        actor=operator_user,
        **kw,
    )


def test_start_is_idempotent_and_updates_statuses(confirmed_assignment, operator_user):
    assignment = confirmed_assignment()
    client_uuid = __import__("uuid").uuid4()
    first = ops.start_job(
        assignment=assignment,
        client_uuid=client_uuid,
        start_hour_meter=Decimal("1000.00"),
        actor=operator_user,
    )
    second = ops.start_job(
        assignment=assignment,
        client_uuid=client_uuid,
        start_hour_meter=Decimal("1000.00"),
        actor=operator_user,
    )
    assert first.pk == second.pk
    assert Job.objects.count() == 1
    assignment.refresh_from_db()
    booking = Booking.objects.get(pk=assignment.booking_id)
    assert assignment.status == Assignment.Status.IN_PROGRESS
    assert booking.status == Booking.Status.IN_PROGRESS
    assert first.claimed_area_acres == booking.field.area_acres
    assert first.meter_gap_flag is False


def test_start_flags_meter_gap(confirmed_assignment, operator_user):
    assignment = confirmed_assignment()
    job = ops.start_job(
        assignment=assignment,
        client_uuid=__import__("uuid").uuid4(),
        start_hour_meter=Decimal("1005.00"),
        actor=operator_user,
    )
    assert job.meter_gap_flag is True


def test_operator_cannot_start_another_operators_assignment(confirmed_assignment, operator_user):
    from apps.accounts.models import Role, User

    other = User.objects.create_user(phone="9876500199", name="Other Op", role=Role.OPERATOR)
    assignment = confirmed_assignment()
    with pytest.raises(Forbidden):
        ops.start_job(
            assignment=assignment,
            client_uuid=__import__("uuid").uuid4(),
            start_hour_meter=Decimal("1000.00"),
            actor=other,
        )


def test_finish_meter_validation(started_job, operator_user):
    job = started_job()
    with pytest.raises(ValidationFailed) as excinfo:
        _finish(job, operator_user, end_meter=Decimal("999.00"))
    assert "end_hour_meter" in excinfo.value.fields

    with pytest.raises(ValidationFailed) as excinfo:
        _finish(job, operator_user, end_meter=Decimal("1020.00"))
    assert "end_hour_meter" in excinfo.value.fields

    with pytest.raises(ValidationFailed) as excinfo:
        _finish(job, operator_user, area=Decimal("0"))
    assert "recorded_area_acres" in excinfo.value.fields


def test_discrepancy_flag_only_above_15_percent(confirmed_assignment, operator_user):
    # 3.45 vs 3.00 is exactly 15% -> NOT flagged.
    job_a = ops.start_job(
        assignment=confirmed_assignment(days=3),
        client_uuid=__import__("uuid").uuid4(),
        start_hour_meter=Decimal("1000.00"),
        actor=operator_user,
    )
    job_a = _finish(job_a, operator_user, area=Decimal("3.45"))
    assert job_a.discrepancy_flag is False
    assert job_a.status == Job.Status.AWAITING_CONFIRMATION

    # 3.46 vs 3.00 is 15.33% -> flagged.
    job_b = ops.start_job(
        assignment=confirmed_assignment(days=4),
        client_uuid=__import__("uuid").uuid4(),
        start_hour_meter=Decimal("1000.00"),
        actor=operator_user,
    )
    job_b = _finish(job_b, operator_user, area=Decimal("3.46"))
    assert job_b.discrepancy_flag is True


def test_photo_validation_rejects_bad_files():
    text = _upload("fake.jpg", b"not an image", "image/jpeg")
    with pytest.raises(ValidationFailed) as excinfo:
        validate_photo(text)
    assert "finish_photo" in excinfo.value.fields

    huge = _upload("big.jpg", b"\x00" * (MAX_PHOTO_BYTES + 1), "image/jpeg")
    with pytest.raises(ValidationFailed) as excinfo:
        validate_photo(huge)
    assert "finish_photo" in excinfo.value.fields

    data, filename = validate_photo(_upload("ok.png", _png_bytes(), "image/png"))
    assert data and filename.endswith(".png")


def test_idle_defaults_and_staff_override(started_job, operator_user, manager):
    job = started_job()
    stuck = ops.record_idle(
        job=job,
        client_uuid=__import__("uuid").uuid4(),
        minutes=30,
        reason=IdleEvent.Reason.STUCK_IN_SOIL,
        actor=operator_user,
    )
    assert stuck.billable is False
    farmer_delay = ops.record_idle(
        job=job,
        client_uuid=__import__("uuid").uuid4(),
        minutes=20,
        reason=IdleEvent.Reason.FARMER_DELAY,
        actor=operator_user,
    )
    assert farmer_delay.billable is True

    # Idempotent replay on client_uuid keeps one row.
    replay = ops.record_idle(
        job=job,
        client_uuid=stuck.client_uuid,
        minutes=30,
        reason=IdleEvent.Reason.STUCK_IN_SOIL,
        actor=operator_user,
    )
    assert replay.pk == stuck.pk
    assert IdleEvent.objects.filter(job=job).count() == 2

    # Operator cannot override; staff can with a logged reason.
    with pytest.raises(ValidationFailed):
        ops.record_idle(
            job=job,
            client_uuid=__import__("uuid").uuid4(),
            minutes=10,
            reason=IdleEvent.Reason.WEATHER,
            billable=True,
            override_reason="farmer agreed to pay",
            actor=operator_user,
        )
    with pytest.raises(ValidationFailed):
        ops.record_idle(
            job=job,
            client_uuid=__import__("uuid").uuid4(),
            minutes=10,
            reason=IdleEvent.Reason.WEATHER,
            billable=True,
            override_reason="short",
            actor=manager,
        )
    overridden = ops.record_idle(
        job=job,
        client_uuid=__import__("uuid").uuid4(),
        minutes=10,
        reason=IdleEvent.Reason.WEATHER,
        billable=True,
        override_reason="Farmer requested we keep working",
        actor=manager,
    )
    assert overridden.billable is True
    assert AuditLog.objects.filter(entity="idle_event", action="OVERRIDE").exists()


def test_fuel_log_idempotent_and_fields(started_job, operator_user):
    job = started_job()
    client_uuid = __import__("uuid").uuid4()
    log = ops.record_fuel(
        machine=job.assignment.machine,
        job=job,
        client_uuid=client_uuid,
        litres=Decimal("25.50"),
        cost=Decimal("2287.50"),
        hour_meter_at_fill=Decimal("1001.00"),
        actor=operator_user,
    )
    replay = ops.record_fuel(
        machine=job.assignment.machine,
        job=job,
        client_uuid=client_uuid,
        litres=Decimal("25.50"),
        cost=Decimal("2287.50"),
        hour_meter_at_fill=Decimal("1001.00"),
        actor=operator_user,
    )
    assert log.pk == replay.pk
    assert FuelLog.objects.count() == 1
    assert log.litres == Decimal("25.50")
    assert log.cost == Decimal("2287.50")
    assert log.hour_meter_at_fill == Decimal("1001.00")
    assert log.filled_by_id == operator_user.pk
    assert log.machine_id == job.assignment.machine_id


def test_confirm_creates_one_invoice_and_replay_is_safe(started_job, operator_user, manager):
    job = started_job()
    job = _finish(job, operator_user)
    ops.confirm_job(job=job, method=Job.ConfirmMethod.ON_SCREEN, actor=operator_user)
    first_invoice = Invoice.objects.get(job=job)
    assert first_invoice.total == Decimal("3000.00")
    assert first_invoice.lines.count() == 1

    # Replay confirmation -> same job/invoice, no duplicates.
    ops.confirm_job(job=job, method=Job.ConfirmMethod.ON_SCREEN, actor=operator_user)
    assert Invoice.objects.filter(job=job).count() == 1
    assert Outbox.objects.filter(template_code="BILL").count() == 1
    assert OperatorTimeEntry.objects.filter(job=job).count() == 1
    assert (
        LedgerEntry.objects.filter(farmer=first_invoice.farmer, account=LedgerAccount.DUES).count()
        == 1
    )
    job.refresh_from_db()
    assert job.status == Job.Status.BILLED
    assert job.confirm_method == Job.ConfirmMethod.ON_SCREEN
    assert job.assignment.status == Assignment.Status.DONE
    assert job.assignment.booking.status == Booking.Status.COMPLETED
    machine = Machine.objects.get(pk=job.assignment.machine_id)
    assert machine.engine_hours == Decimal("1003.00")
    entry = OperatorTimeEntry.objects.get(job=job)
    assert entry.hours == Decimal("3.25")
    bill = Outbox.objects.get(template_code="BILL")
    assert first_invoice.invoice_no in bill.rendered_text
    assert "3000.00" in bill.rendered_text


def test_otp_confirm_and_invalid_code(started_job, operator_user):
    job = started_job()
    job = _finish(job, operator_user)
    job = ops.request_otp(job, actor=operator_user)
    assert job.otp_hash and job.otp_expires_at
    outbox = Outbox.objects.get(template_code="JOB_OTP")
    match = re.search(r"(\d{6})", outbox.rendered_text)
    assert match is not None
    otp = match.group(1)
    assert otp not in job.otp_hash  # stored hashed, never plaintext

    # Replaying request_otp reuses the live code (no duplicate message).
    job = ops.request_otp(job, actor=operator_user)
    assert Outbox.objects.filter(template_code="JOB_OTP").count() == 1

    with pytest.raises(BusinessRuleError) as excinfo:
        ops.confirm_job(job=job, method=Job.ConfirmMethod.OTP, otp="000000", actor=operator_user)
    assert excinfo.value.extra.get("rule") == "OTP_INVALID"

    ops.confirm_job(job=job, method=Job.ConfirmMethod.OTP, otp=otp, actor=operator_user)
    job.refresh_from_db()
    assert job.status == Job.Status.BILLED
    assert job.confirm_method == Job.ConfirmMethod.OTP


def test_staff_override_requires_staff_and_reason(started_job, operator_user, manager):
    job = started_job()
    job = _finish(job, operator_user)
    with pytest.raises(Forbidden):
        ops.confirm_job(
            job=job,
            method=Job.ConfirmMethod.STAFF_OVERRIDE,
            reason="Farmer confirmed on phone call",
            actor=operator_user,
        )
    with pytest.raises(ValidationFailed):
        ops.confirm_job(
            job=job,
            method=Job.ConfirmMethod.STAFF_OVERRIDE,
            reason="too short",
            actor=manager,
        )
    ops.confirm_job(
        job=job,
        method=Job.ConfirmMethod.STAFF_OVERRIDE,
        reason="Farmer confirmed on phone call",
        actor=manager,
    )
    job.refresh_from_db()
    assert job.confirm_method == Job.ConfirmMethod.STAFF_OVERRIDE
    assert AuditLog.objects.filter(entity="job", action="CONFIRM").exists()


def test_dispute_then_resolve_with_area_and_idle_override(started_job, operator_user, manager):
    job = started_job()
    with pytest.raises(ValidationFailed):
        ops.dispute_job(job=job, reason="short", actor=operator_user)
    ops.record_idle(
        job=job,
        client_uuid=__import__("uuid").uuid4(),
        minutes=60,
        reason=IdleEvent.Reason.FARMER_DELAY,
        actor=operator_user,
    )
    job = _finish(job, operator_user)
    ops.dispute_job(
        job=job,
        reason="Farmer says the idle hour should not be billed",
        actor=operator_user,
    )
    job.refresh_from_db()
    assert job.status == Job.Status.DISPUTED
    assert AuditLog.objects.filter(entity="job", action="DISPUTE").exists()

    with pytest.raises(Forbidden):
        ops.resolve_job(job=job, reason="Approved by manager after call", actor=operator_user)
    with pytest.raises(ValidationFailed):
        ops.resolve_job(job=job, reason="short", actor=manager)

    idle = IdleEvent.objects.get(job=job)
    ops.resolve_job(
        job=job,
        reason="Farmer confirmed; idle hour made non-billable",
        final_area_acres=Decimal("2.50"),
        idle_overrides=[{"id": idle.pk, "billable": False}],
        actor=manager,
    )
    job.refresh_from_db()
    idle.refresh_from_db()
    assert idle.billable is False
    assert idle.decided_by_id == manager.pk
    assert job.final_area_acres == Decimal("2.50")
    assert job.confirm_method == Job.ConfirmMethod.STAFF_OVERRIDE
    assert job.status == Job.Status.BILLED
    invoice = Invoice.objects.get(job=job)
    assert invoice.total == Decimal("2000.00")  # 3h - 1h non-billable = 2h * 1000
    lines = list(invoice.lines.order_by("id"))
    assert lines[0].quantity == Decimal("2.0000")
    assert lines[1].amount == Decimal("0.00")
    resolve_audit = AuditLog.objects.get(entity="job", action="RESOLVE")
    assert resolve_audit.before["status"] == "DISPUTED"
    assert resolve_audit.after["status"] == "BILLED"
    assert resolve_audit.reason == "Farmer confirmed; idle hour made non-billable"


def test_combine_confirmation_suggests_stubble_and_decline(
    booking_factory, tractor, rotavator, operator, operator_user, service_types
):
    combine = Machine.objects.create(
        asset_code="CMB-01",
        kind="SELF_PROPELLED",
        machine_type="COMBINE",
        engine_hours="500.00",
        service_interval_hours="250.00",
        last_service_hours="450.00",
    )
    day = _future_day(5)
    start = workday_bounds(day)[0]
    booking = booking_factory(
        service_type=service_types["COMBINE"],
        window_start=start,
        window_end=start + timedelta(hours=3),
    )
    assignment = scheduling.confirm_assignment(
        booking=booking,
        machine=combine,
        implement=None,
        operator=operator,
        work_start=start,
        work_end=start + timedelta(hours=3),
    )
    job = ops.start_job(
        assignment=assignment,
        client_uuid=__import__("uuid").uuid4(),
        start_hour_meter=Decimal("500.00"),
        actor=operator_user,
    )
    job = ops.finish_job(
        job=job,
        end_hour_meter=Decimal("503.00"),
        recorded_area_acres=Decimal("3.20"),
        area_method=Job.AreaMethod.OPERATOR_ESTIMATE,
        finish_photo=_upload(),
        ended_at=timezone.now(),
        actor=operator_user,
    )
    ops.confirm_job(job=job, method=Job.ConfirmMethod.ON_SCREEN, actor=operator_user)
    suggested = Booking.objects.filter(service_type__code="STRAW_REAPER").get()
    assert suggested.status == Booking.Status.REQUESTED
    assert suggested.source == Booking.Source.APP
    assert suggested.field_id == booking.field_id
    assert suggested.window_start == job.ended_at
    assert (suggested.window_end - suggested.window_start) == timedelta(days=3)
    assert Outbox.objects.filter(template_code="STUBBLE_ADVICE").count() == 1

    # Farmer declines the suggestion -> CANCELLED / DECLINED.
    client = APIClient()
    from apps.accounts.models import Role, User

    staff = User.objects.create_user(phone="9876500002", name="Mgr", role=Role.MANAGER)
    client.force_authenticate(user=staff)
    resp = client.post(f"/api/v1/bookings/{suggested.token_no}/decline", {"reason": "DECLINED"})
    assert resp.status_code == 200
    suggested.refresh_from_db()
    assert suggested.status == Booking.Status.CANCELLED


# --------------------------------------------------------------------------- API


@pytest.fixture
def staff_client(manager):
    client = APIClient()
    client.force_authenticate(user=manager)
    return client


@pytest.fixture
def operator_client(operator_user):
    client = APIClient()
    client.force_authenticate(user=operator_user)
    return client


def test_operator_assignments_only_own(confirmed_assignment, operator_client, operator_user):
    mine = confirmed_assignment(days=3)
    # Another operator's assignment
    from apps.accounts.models import Role, User
    from apps.catalog.models import Operator

    other_user = User.objects.create_user(phone="9876500198", name="Op Two", role=Role.OPERATOR)
    other_op = Operator.objects.create(user=other_user, name="Op Two", hourly_wage="150.00")
    booking = Booking.objects.create(
        farmer=mine.booking.farmer,
        field=mine.booking.field,
        service_type=mine.booking.service_type,
        window_start=workday_bounds(_future_day(6))[0],
        window_end=workday_bounds(_future_day(6))[0] + timedelta(hours=3),
    )
    scheduling.confirm_assignment(
        booking=booking,
        machine=mine.machine,
        implement=mine.implement,
        operator=other_op,
        work_start=workday_bounds(_future_day(6))[0],
        work_end=workday_bounds(_future_day(6))[0] + timedelta(hours=3),
    )
    resp = operator_client.get(
        f"/api/v1/operators/me/assignments?date={_future_day(3).isoformat()}"
    )
    assert resp.status_code == 200
    results = resp.json()["results"]
    assert [r["id"] for r in results] == [mine.pk]
    assert results[0]["farmer"]["phone"] == mine.booking.farmer.phone
    # Regression (BUG-020): default upcoming query without ?date= must not crash.
    upcoming = operator_client.get("/api/v1/operators/me/assignments")
    assert upcoming.status_code == 200
    assert [r["id"] for r in upcoming.json()["results"]] == [mine.pk]


def test_job_api_flow_and_replay(confirmed_assignment, operator_client, operator_user, manager):
    assignment = confirmed_assignment(days=4)
    client_uuid = str(__import__("uuid").uuid4())
    payload = {
        "client_uuid": client_uuid,
        "assignment_id": assignment.pk,
        "start_hour_meter": "1000.00",
        "client_recorded_at": (timezone.now() - timedelta(hours=3)).isoformat(),
    }
    resp = operator_client.post("/api/v1/jobs/start", payload, format="json")
    assert resp.status_code == 201
    job_id = resp.json()["id"]
    replay = operator_client.post("/api/v1/jobs/start", payload, format="json")
    assert replay.status_code == 201
    assert replay.json()["id"] == job_id

    # Idle via API, replay safe.
    idle_payload = {
        "client_uuid": str(__import__("uuid").uuid4()),
        "minutes": 15,
        "reason": "WEATHER",
    }
    r1 = operator_client.post(f"/api/v1/jobs/{job_id}/idle", idle_payload, format="json")
    r2 = operator_client.post(f"/api/v1/jobs/{job_id}/idle", idle_payload, format="json")
    assert r1.status_code == 201 and r2.status_code == 201
    assert r1.json()["id"] == r2.json()["id"]

    # Fuel via API with replay.
    fuel_payload = {
        "client_uuid": str(__import__("uuid").uuid4()),
        "litres": "10.00",
        "cost": "900.00",
        "hour_meter_at_fill": "1001.00",
    }
    f1 = operator_client.post(f"/api/v1/jobs/{job_id}/fuel", fuel_payload, format="json")
    f2 = operator_client.post(f"/api/v1/jobs/{job_id}/fuel", fuel_payload, format="json")
    assert f1.status_code == 201 and f2.status_code == 201
    assert f1.json()["id"] == f2.json()["id"]

    # Finish via multipart. Invalid photo -> field-level 400.
    finish_data = {
        "end_hour_meter": "1003.00",
        "recorded_area_acres": "3.00",
        "area_method": "OPERATOR_ESTIMATE",
        "ended_at": timezone.now().isoformat(),
        "finish_photo": _upload("bad.jpg", b"not image", "image/jpeg"),
    }
    bad = operator_client.post(f"/api/v1/jobs/{job_id}/finish", finish_data, format="multipart")
    assert bad.status_code == 400
    assert bad.json()["error"]["code"] == "VALIDATION_ERROR"
    assert "finish_photo" in bad.json()["error"]["fields"]

    finish_data["finish_photo"] = _upload()
    good = operator_client.post(f"/api/v1/jobs/{job_id}/finish", finish_data, format="multipart")
    assert good.status_code == 200
    assert good.json()["status"] == "AWAITING_CONFIRMATION"

    # Confirm via API; second call returns the same single invoice.
    c1 = operator_client.post(
        f"/api/v1/jobs/{job_id}/confirm", {"method": "ON_SCREEN"}, format="json"
    )
    c2 = operator_client.post(
        f"/api/v1/jobs/{job_id}/confirm", {"method": "ON_SCREEN"}, format="json"
    )
    assert c1.status_code == 200 and c2.status_code == 200
    assert c1.json()["invoice"]["id"] == c2.json()["invoice"]["id"]
    assert c2.json()["job"]["status"] == "BILLED"
    assert Invoice.objects.filter(job_id=job_id).count() == 1

    # Jobs list: staff sees all, operator sees own.
    listing = operator_client.get("/api/v1/jobs?status=BILLED")
    assert listing.status_code == 200
    assert listing.json()["count"] == 1
    staff_list = APIClient()
    staff_list.force_authenticate(user=manager)
    assert staff_list.get("/api/v1/jobs").json()["count"] == 1


def test_operator_cannot_start_someone_elses_assignment_api(
    booking_factory, tractor, rotavator, operator_client
):
    from apps.accounts.models import Role, User
    from apps.catalog.models import Operator

    other_user = User.objects.create_user(phone="9876500197", name="Op Three", role=Role.OPERATOR)
    other_op = Operator.objects.create(user=other_user, name="Op Three", hourly_wage="150.00")
    day = _future_day(7)
    start = workday_bounds(day)[0]
    booking = booking_factory(window_start=start, window_end=start + timedelta(hours=3))
    assignment = scheduling.confirm_assignment(
        booking=booking,
        machine=tractor,
        implement=rotavator,
        operator=other_op,
        work_start=start,
        work_end=start + timedelta(hours=3),
    )
    resp = operator_client.post(
        "/api/v1/jobs/start",
        {
            "client_uuid": str(__import__("uuid").uuid4()),
            "assignment_id": assignment.pk,
            "start_hour_meter": "1000.00",
        },
        format="json",
    )
    assert resp.status_code == 403


def test_fuel_logs_list_and_resolve_api_permissions(
    started_job, operator_user, manager, operator_client, staff_client
):
    job = started_job()
    job = _finish(job, operator_user)
    ops.dispute_job(job=job, reason="Area seems higher than my field", actor=operator_user)
    resp = operator_client.post(
        f"/api/v1/jobs/{job.pk}/resolve",
        {"reason": "Manager approved the correction"},
        format="json",
    )
    assert resp.status_code == 403

    fuel = staff_client.post(
        "/api/v1/fuel-logs",
        {
            "machine_id": job.assignment.machine_id,
            "litres": "5.00",
            "cost": "450.00",
            "hour_meter_at_fill": "1001.00",
        },
        format="json",
    )
    assert fuel.status_code == 201
    listing = staff_client.get("/api/v1/fuel-logs")
    assert listing.status_code == 200
    assert listing.json()["count"] == 1

    resolved = staff_client.post(
        f"/api/v1/jobs/{job.pk}/resolve",
        {"reason": "Manager approved the correction", "final_area_acres": "2.75"},
        format="json",
    )
    assert resolved.status_code == 200
    assert resolved.json()["job"]["status"] == "BILLED"
    assert resolved.json()["invoice"]["total"] == "3000.00"
