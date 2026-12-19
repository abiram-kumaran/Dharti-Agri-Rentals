"""Tests for PE Phase 5: F1 Claimed-vs-Measured Area Ledger."""

from __future__ import annotations

import io
import uuid
from datetime import datetime, time, timedelta
from decimal import Decimal

import pytest
from apps.accounts.models import Role, User
from apps.billing.models import Invoice
from apps.catalog.models import Machine, Operator, ServiceType
from apps.farmers.models import Farmer, Field, Village
from apps.notifications.models import Outbox
from apps.operations.area_ledger import evaluate_area_reconciliation
from apps.operations.models import Job
from apps.operations.services import confirm_job, finish_job, resolve_job, start_job
from apps.scheduling.allocator import ZONE
from apps.scheduling.models import Booking
from apps.scheduling.services import confirm_assignment
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from PIL import Image


def _png(name="p.png"):
    buf = io.BytesIO()
    Image.new("RGB", (32, 32), (15, 60, 101)).save(buf, format="PNG")
    return SimpleUploadedFile(name, buf.getvalue(), content_type="image/png")


@pytest.fixture
def area_data(db):
    owner = User.objects.create_user(phone="9876544001", name="Area Owner", role=Role.OWNER)
    op_user = User.objects.create_user(phone="9876544002", name="Area Op", role=Role.OPERATOR)
    v = Village.objects.create(name="AreaVille", district="Indore", bigha_acres=Decimal("0.2500"))
    farmer = Farmer.objects.create(name="Area Kisan", phone="9876544003", village=v)
    field = Field.objects.create(farmer=farmer, village=v, label="A1", area_acres=Decimal("3.00"))
    svc = ServiceType.objects.create(
        code=ServiceType.Code.SEED_DRILL,
        name="Seed Drill",
        name_hi="सीड ड्रिल",
        pricing_unit=ServiceType.PricingUnit.ACRE,
        base_rate=Decimal("900.00"),
        implement_type=ServiceType.ImplementType.SEED_DRILL,
        est_acres_per_hour=Decimal("3.000"),
    )
    t = Machine.objects.create(
        asset_code="AR-T1",
        kind=Machine.Kind.POWER_UNIT,
        machine_type=Machine.MachineType.TRACTOR,
        home_village=v,
    )
    imp = Machine.objects.create(
        asset_code="AR-S1",
        kind=Machine.Kind.IMPLEMENT,
        machine_type=Machine.MachineType.SEED_DRILL,
        home_village=v,
    )
    op = Operator.objects.create(
        user=op_user, name="Op Area", hourly_wage=Decimal("100.00"), home_village=v
    )
    day = (timezone.now().astimezone(ZONE) + timedelta(days=1)).date()
    ws = datetime.combine(day, time(8, 0), tzinfo=ZONE)
    we = ws + timedelta(hours=4)
    b = Booking.objects.create(
        farmer=farmer,
        field=field,
        service_type=svc,
        window_start=ws,
        window_end=we,
        est_acres=Decimal("3.00"),
        est_hours=Decimal("1.0"),
    )
    a = confirm_assignment(
        booking=b,
        machine=t,
        implement=imp,
        operator=op,
        work_start=ws,
        work_end=ws + timedelta(hours=1),
        actor=owner,
    )
    return {"owner": owner, "op_user": op_user, "village": v, "assignment": a, "ws": ws}


@pytest.mark.django_db
def test_tolerance_edge_cases(area_data):
    v = area_data["village"]
    # 12 bigha * 0.25 = 3.00 ac; measured 3.30 ac is EXACTLY 10% -> no dispute, billed=measured.
    exact = evaluate_area_reconciliation(
        village=v,
        claimed_area_value=Decimal("12"),
        claimed_unit="BIGHA",
        measured_area_acres=Decimal("3.30"),
        area_source="gps",
        tolerance_override=Decimal("10"),
    )
    assert exact["claimed_area_acres"] == Decimal("3.00")
    assert exact["area_dispute"] is False
    assert exact["billed_area_acres"] == Decimal("3.30")
    assert exact["tolerance_band"] is not None

    # 3.31 ac is 10.33% > 10% -> dispute!
    over = evaluate_area_reconciliation(
        village=v,
        claimed_area_value=Decimal("12"),
        claimed_unit="BIGHA",
        measured_area_acres=Decimal("3.31"),
        area_source="gps",
        tolerance_override=Decimal("10"),
    )
    assert over["area_dispute"] is True
    assert over["billed_area_acres"] is None

    # Missing measured -> no dispute, no crash.
    missing = evaluate_area_reconciliation(
        village=v,
        existing_claimed_acres=Decimal("3.00"),
        measured_area_acres=None,
    )
    assert missing["area_dispute"] is False


@pytest.mark.django_db
def test_flag_off_old_payload_bills_identically(area_data, settings):
    settings.FEATURE_AREA_LEDGER = False
    job = start_job(
        assignment=area_data["assignment"],
        client_uuid=uuid.uuid4(),
        start_hour_meter=Decimal("10.00"),
        client_recorded_at=area_data["ws"],
        actor=area_data["op_user"],
    )
    job = finish_job(
        job=job,
        end_hour_meter=Decimal("11.00"),
        recorded_area_acres=Decimal("4.50"),
        ended_at=area_data["ws"] + timedelta(hours=1),
        finish_photo=_png(),
        actor=area_data["op_user"],
    )
    assert job.area_dispute is False
    job = confirm_job(
        job=job,
        method=Job.ConfirmMethod.STAFF_OVERRIDE,
        reason="Flag off backward compatibility check",
        actor=area_data["owner"],
    )
    assert job.status == Job.Status.BILLED
    inv = Invoice.objects.get(job=job)
    assert inv.total == Decimal("4050.00")


@pytest.mark.django_db
def test_flag_on_dispute_holds_bill_until_resolved(api_client, area_data, settings):
    settings.FEATURE_AREA_LEDGER = True
    job = start_job(
        assignment=area_data["assignment"],
        client_uuid=uuid.uuid4(),
        start_hour_meter=Decimal("10.00"),
        client_recorded_at=area_data["ws"],
        actor=area_data["op_user"],
    )
    job = finish_job(
        job=job,
        end_hour_meter=Decimal("11.00"),
        recorded_area_acres=Decimal("4.00"),
        ended_at=area_data["ws"] + timedelta(hours=1),
        finish_photo=_png(),
        claimed_area_value=Decimal("12"),
        claimed_unit="BIGHA",
        measured_area_acres=Decimal("4.00"),
        area_source="gps",
        gps_track_summary={"points": 24, "length_m": 820, "width_m": 2.1},
        payload_version=2,
        actor=area_data["op_user"],
    )
    assert job.area_dispute is True
    assert Outbox.objects.filter(template_code="AREA_DISPUTE").count() == 1

    # Confirming holds job in DISPUTED (no invoice yet!).
    job = confirm_job(job=job, method=Job.ConfirmMethod.ON_SCREEN, actor=area_data["op_user"])
    assert job.status == Job.Status.DISPUTED
    assert not Invoice.objects.filter(job=job).exists()

    # Dispute list endpoint exposes it.
    api_client.force_authenticate(user=area_data["owner"])
    resp = api_client.get("/api/v1/area-ledger/disputes")
    assert resp.status_code == 200
    assert resp.json()["count"] == 1

    # Manager resolves with final_area_acres -> posts invoice via existing ledger path!
    job = resolve_job(
        job=job,
        final_area_acres=Decimal("3.50"),
        reason="Verified jointly with farmer and patwari boundary",
        actor=area_data["owner"],
    )
    assert job.status == Job.Status.BILLED
    assert job.billed_area_acres == Decimal("3.50")
    inv = Invoice.objects.get(job=job)
    assert inv.total == Decimal("3150.00")
