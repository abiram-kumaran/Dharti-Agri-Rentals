"""Tests for PE Phase 6: F4 Odoo-importable CSV exports."""

from __future__ import annotations

import csv
import io
from datetime import date, timedelta
from decimal import Decimal

import pytest
from apps.accounts.models import Role, User
from apps.billing.models import Invoice, InvoiceLine
from apps.catalog.models import Machine, ServiceType
from apps.farmers.models import Farmer, Field, Village
from apps.operations.models import Job
from apps.scheduling.models import Assignment, Booking
from django.utils import timezone
from psycopg.types.range import Range


@pytest.fixture
def export_data(db):
    owner = User.objects.create_user(phone="9876555001", name="Exp Owner", role=Role.OWNER)
    v = Village.objects.create(name="SanwerExp", district="Indore")
    farmer = Farmer.objects.create(name="Odoo Kisan", phone="9876555002", village=v, language="hi")
    field = Field.objects.create(farmer=farmer, village=v, label="E1", area_acres=Decimal("3.00"))
    svc = ServiceType.objects.create(
        code=ServiceType.Code.SEED_DRILL,
        name="Seed Drill",
        name_hi="सीड ड्रिल",
        pricing_unit=ServiceType.PricingUnit.ACRE,
        base_rate=Decimal("900.00"),
    )
    now = timezone.now()
    b = Booking.objects.create(
        farmer=farmer,
        field=field,
        service_type=svc,
        window_start=now,
        window_end=now + timedelta(hours=2),
    )
    m = Machine.objects.create(
        asset_code="EX-T1",
        kind=Machine.Kind.POWER_UNIT,
        machine_type=Machine.MachineType.TRACTOR,
        home_village=v,
    )
    a = Assignment.objects.create(
        booking=b,
        machine=m,
        work_period=Range(now, now + timedelta(hours=1)),
        blocked_period=Range(now, now + timedelta(hours=1)),
    )
    import uuid

    job = Job.objects.create(
        assignment=a,
        client_uuid=uuid.uuid4(),
        started_at=now,
        start_hour_meter=Decimal("10.00"),
        status=Job.Status.BILLED,
    )
    inv = Invoice.objects.create(
        invoice_no="DAR-2026-999001",
        farmer=farmer,
        job=job,
        issue_date=date(2026, 12, 19),
        due_date=date(2027, 1, 18),
        total=Decimal("2700.00"),
    )
    InvoiceLine.objects.create(
        invoice=inv,
        description="Seed Drill",
        quantity=Decimal("3.0000"),
        unit=InvoiceLine.Unit.ACRE,
        rate=Decimal("900.00"),
        amount=Decimal("2700.00"),
    )
    return {"owner": owner}


@pytest.mark.django_db
def test_odoo_export_flag_off_returns_403(api_client, export_data, settings):
    settings.FEATURE_ODOO_EXPORT = False
    api_client.force_authenticate(user=export_data["owner"])
    assert api_client.get("/api/v1/export/odoo/contacts").status_code == 403
    assert api_client.get("/api/v1/export/odoo/invoices").status_code == 403


@pytest.mark.django_db
def test_odoo_export_csv_headers_and_no_gst(api_client, export_data, settings):
    settings.FEATURE_ODOO_EXPORT = True
    api_client.force_authenticate(user=export_data["owner"])

    c_resp = api_client.get("/api/v1/export/odoo/contacts")
    assert c_resp.status_code == 200
    assert c_resp["X-Odoo-Import-Status"] == "unverified-against-live-odoo"
    c_rows = list(csv.reader(io.StringIO(c_resp.content.decode("utf-8"))))
    assert c_rows[0][:4] == ["id", "name", "phone", "mobile"]
    assert any(r[1] == "Odoo Kisan" for r in c_rows[1:])

    i_resp = api_client.get("/api/v1/export/odoo/invoices")
    assert i_resp.status_code == 200
    i_rows = list(csv.reader(io.StringIO(i_resp.content.decode("utf-8"))))
    assert "invoice_line_ids/tax_ids" in i_rows[0]
    assert i_rows[1][1] == "DAR-2026-999001"
    assert i_rows[1][-1] == ""  # No GST line (SAC 9986)
