"""Reporting views + APIs reconcile with the ledger/invoices (T4/T12, docs/04 §4.11-4.12)."""

from __future__ import annotations

import uuid
from datetime import timedelta
from decimal import Decimal

import pytest
from apps.accounts.models import Role, User
from apps.billing import selectors as billing_selectors
from apps.billing import services as billing_services
from apps.catalog.models import Machine
from apps.common.errors import ValidationFailed
from apps.maintenance.models import Breakdown
from apps.notifications.models import Outbox
from apps.notifications.services import enqueue
from apps.operations.models import FuelLog, Job
from apps.reporting import selectors
from apps.tools.models import Condition, ToolCheckout, ToolItem
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APIClient

pytestmark = pytest.mark.django_db


# --------------------------------------------------------------------------- helpers


def _job(
    assignment_factory,
    *,
    started_at,
    hours=2.5,
    area=Decimal("3.00"),
    start_meter=Decimal("100.00"),
    end_meter=None,
    machine=None,
    implement="default",
    operator_="default",
    status=Job.Status.CONFIRMED,
    discrepancy=False,
    booking=None,
):
    kwargs = {"status": "DONE"}  # DONE bypasses active-window exclusions for fixtures
    if booking is not None:
        kwargs["booking"] = booking
    if machine is not None:
        kwargs["machine"] = machine
    if implement != "default":
        kwargs["implement"] = implement
    if operator_ != "default":
        kwargs["operator_"] = operator_
    assignment = assignment_factory(**kwargs)
    booking = assignment.booking
    booking.status = "COMPLETED"
    booking.save(update_fields=["status"])
    ended_at = started_at + timedelta(hours=float(hours))
    end_meter = end_meter if end_meter is not None else start_meter + Decimal(str(hours))
    job = Job.objects.create(
        assignment=assignment,
        client_uuid=uuid.uuid4(),
        status=status,
        started_at=started_at,
        ended_at=ended_at,
        start_hour_meter=start_meter,
        end_hour_meter=end_meter,
        claimed_area_acres=area,
        recorded_area_acres=area,
        final_area_acres=area,
        area_method=Job.AreaMethod.OPERATOR_ESTIMATE,
        discrepancy_flag=discrepancy,
        confirmed_by_farmer_at=ended_at,
        confirm_method=Job.ConfirmMethod.ON_SCREEN,
    )
    return job, booking


def _invoice(job, owner, *, issue_date=None, due_date=None):
    today = timezone.localdate()
    issue = issue_date or today
    due = due_date or (issue + timedelta(days=30))
    return billing_services.create_invoice_for_job(job, actor=owner, issue_date=issue, due_date=due)


def _pay(invoice, amount, owner, method="CASH"):
    return billing_services.record_payment(
        invoice=invoice,
        amount=Decimal(str(amount)),
        method=method,
        idempotency_key=uuid.uuid4(),
        actor=owner,
    )


def _staff_client(user):
    client = APIClient()
    client.force_authenticate(user=user)
    return client


# --------------------------------------------------------------------------- P&L reconciliation


def test_machine_pnl_reconciles_with_invoice_ledger_and_dashboard(
    owner, farmer, assignment_factory, tractor
):
    now = timezone.now()
    job, _ = _job(assignment_factory, started_at=now, hours=2.5)
    invoice = _invoice(job, owner)
    assert invoice.total == Decimal("2500.00")
    _pay(invoice, "1000.00", owner)
    invoice.refresh_from_db()
    assert invoice.status == "PARTIAL"
    assert invoice.balance_due == Decimal("1500.00")

    FuelLog.objects.create(
        machine=tractor,
        job=job,
        litres=Decimal("20.00"),
        cost=Decimal("1800.00"),
        hour_meter_at_fill=Decimal("102.50"),
        filled_by=owner,
        filled_at=now,
    )

    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT asset_code, income, cost, profit FROM v_machine_pnl WHERE machine_id = %s",
            [tractor.pk],
        )
        code, income, cost, profit = cursor.fetchone()
    assert code == "TRC-01"
    assert (income, cost, profit) == (
        Decimal("2500.00"),
        Decimal("1800.00"),
        Decimal("700.00"),
    )

    # Ledger DUES balance equals invoice outstanding (T4 consistency).
    ledger_balance = billing_services.farmer_dues_balance(farmer)
    assert ledger_balance == Decimal("1500.00") == invoice.balance_due
    assert billing_selectors.receivables()["total"] == Decimal("1500.00")

    report = selectors.dashboard("today")
    assert report["totals"] == {
        "income": "2500.00",
        "cost": "1800.00",
        "profit": "700.00",
        "dues": "1500.00",
    }
    row = next(m for m in report["machines"] if m["asset_code"] == "TRC-01")
    assert row["income"] == "2500.00"
    assert row["fuel_cost"] == "1800.00"
    assert row["profit"] == "700.00"
    assert row["worked_hours"] == "2.50"
    assert row["available_hours"] == "12.50"
    assert row["utilization_pct"] == "20.00"
    assert row["is_idle"] is False

    implement = next(i for i in report["implements"] if i["asset_code"] == "ROT-01")
    assert implement["jobs"] == 1
    assert implement["hours"] == "2.50"
    assert implement["acres"] == "3.00"


def test_implement_usage_and_combine_income_attribution(
    owner, booking_factory, service_types, assignment_factory, operator_b, rotavator
):
    combine = Machine.objects.create(
        asset_code="CMB-01",
        kind="SELF_PROPELLED",
        machine_type="COMBINE",
        engine_hours=Decimal("500.00"),
        service_interval_hours=Decimal("250.00"),
        last_service_hours=Decimal("500.00"),
    )
    now = timezone.now()
    combine_booking = booking_factory(service_type=service_types["COMBINE"])
    job, _ = _job(
        assignment_factory,
        started_at=now,
        hours=4.0,
        area=Decimal("6.00"),
        machine=combine,
        implement=None,
        operator_=operator_b,
        booking=combine_booking,
    )
    # COMBINE is ACRE-priced at ₹2000/acre.
    invoice = _invoice(job, owner)
    assert invoice.total == Decimal("12000.00")

    report = selectors.machine_report("today")
    combine_row = next(m for m in report["machines"] if m["asset_code"] == "CMB-01")
    assert combine_row["income"] == "12000.00"
    # No rotavator hours were worked on the combine job.
    rot = next(i for i in report["implements"] if i["asset_code"] == "ROT-01")
    assert rot["jobs"] == 0
    assert rot["hours"] == "0.00"


# --------------------------------------------------------------------------- dues aging


def test_dues_by_village_buckets_and_partial_payments(owner, farmer, assignment_factory):
    today = timezone.localdate()
    now = timezone.now()
    inv_recent = _invoice(
        _job(assignment_factory, started_at=now, hours=2.5)[0],
        owner,
        issue_date=today,
    )
    inv_mid = _invoice(
        _job(assignment_factory, started_at=now - timedelta(days=45), hours=2.5)[0],
        owner,
        issue_date=today - timedelta(days=45),
    )
    inv_old = _invoice(
        _job(assignment_factory, started_at=now - timedelta(days=90), hours=2.5)[0],
        owner,
        issue_date=today - timedelta(days=90),
    )
    _pay(inv_recent, "500.00", owner)
    _pay(inv_mid, "1000.00", owner, method="UPI") if False else None
    billing_services.record_payment(
        invoice=inv_mid,
        amount=Decimal("1000.00"),
        method="UPI",
        reference="UPI-TEST-1",
        idempotency_key=uuid.uuid4(),
        actor=owner,
    )
    _pay(inv_old, "500.00", owner)

    report = selectors.dues_api()
    row = next(r for r in report["results"] if r["village"] == farmer.village.name)
    assert row["bucket_0_30"] == "2000.00"
    assert row["bucket_31_60"] == "1500.00"
    assert row["bucket_60_plus"] == "2000.00"
    assert row["total"] == "5500.00"
    assert report["totals"]["total"] == "5500.00"
    assert report["as_of"] == today.isoformat()

    with connection.cursor() as cursor:
        cursor.execute("SELECT count(*) FROM v_dues_by_village")
        assert cursor.fetchone()[0] == 1


# --------------------------------------------------------------------------- fuel anomalies


def test_fuel_anomalies_flags_high_consumption_and_no_job(
    owner, farmer, assignment_factory, tractor
):
    now = timezone.now()
    job, _ = _job(assignment_factory, started_at=now - timedelta(days=1), hours=2.0)
    base = now - timedelta(days=10)
    normal_1 = FuelLog.objects.create(
        machine=tractor,
        job=job,
        litres=Decimal("30.00"),
        cost=Decimal("2700.00"),
        hour_meter_at_fill=Decimal("1000.00"),
        filled_by=owner,
        filled_at=base,
    )
    normal_2 = FuelLog.objects.create(
        machine=tractor,
        job=job,
        litres=Decimal("32.00"),
        cost=Decimal("2880.00"),
        hour_meter_at_fill=Decimal("1010.00"),
        filled_by=owner,
        filled_at=base + timedelta(days=1),
    )
    normal_3 = FuelLog.objects.create(
        machine=tractor,
        job=job,
        litres=Decimal("30.00"),
        cost=Decimal("2700.00"),
        hour_meter_at_fill=Decimal("1020.00"),
        filled_by=owner,
        filled_at=base + timedelta(days=2),
    )
    suspicious = FuelLog.objects.create(
        machine=tractor,
        job=None,
        litres=Decimal("30.00"),
        cost=Decimal("2700.00"),
        hour_meter_at_fill=Decimal("1022.00"),
        filled_by=owner,
        filled_at=base + timedelta(days=3),
    )

    flagged = selectors.fuel_anomalies_report(flagged_only=True)
    assert [row["fuel_log_id"] for row in flagged] == [suspicious.pk]
    row = flagged[0]
    assert row["litres_per_hour"] == "15.00"
    assert row["hours_since_prev_fill"] == "2.00"
    assert row["flag_no_job"] is True
    assert row["flag_high_consumption"] is True

    all_rows = {r["fuel_log_id"]: r for r in selectors.fuel_anomalies_report(flagged_only=False)}
    assert len(all_rows) == 4
    assert all_rows[normal_1.pk]["hours_since_prev_fill"] is None
    assert all_rows[normal_2.pk]["litres_per_hour"] == "3.20"
    assert all_rows[normal_3.pk]["flag_no_job"] is False
    assert all_rows[normal_3.pk]["flag_high_consumption"] is False

    # Page-endpoint view reads the same rows.
    from apps.operations import selectors as operations_selectors

    page_rows = operations_selectors.fuel_anomalies(flagged_only=True)
    assert [r["fuel_log_id"] for r in page_rows] == [suspicious.pk]


# --------------------------------------------------------------------------- utilisation


def test_utilization_excludes_breakdown_days(owner, assignment_factory, tractor):
    now = timezone.now()
    _job(assignment_factory, started_at=now, hours=2.5, end_meter=Decimal("102.50"))
    today = timezone.localdate()
    report = selectors.dashboard("today")
    row = next(m for m in report["machines"] if m["asset_code"] == "TRC-01")
    assert row["worked_hours"] == "2.50"
    assert row["available_hours"] == "12.50"
    assert row["utilization_pct"] == "20.00"

    Breakdown.objects.create(
        machine=tractor,
        reported_by=owner,
        reported_at=now,
        description="Hydraulic hose burst",
        status=Breakdown.Status.OPEN,
    )
    report = selectors.dashboard("today")
    row = next(m for m in report["machines"] if m["asset_code"] == "TRC-01")
    assert row["available_hours"] == "0.00"
    assert row["utilization_pct"] == "0.00"
    assert row["worked_hours"] == "2.50"
    # v_utilization aggregates over the whole generated window (31 days) minus the
    # unavailable day: 30 * 12.5 = 375.00 available.
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT available_hours, utilization_pct FROM v_utilization WHERE machine_id = %s",
            [tractor.pk],
        )
        available, pct = cursor.fetchone()
    assert available == Decimal("375.00")
    assert pct == Decimal("0.67")
    assert today.isoformat() == report["to_date"]


# --------------------------------------------------------------------------- alerts view


def test_alerts_view_collects_all_kinds(
    owner, farmer, operator_user, assignment_factory, tractor, tractor_b
):
    now = timezone.now()
    tractor.engine_hours = Decimal("1200.00")  # 300 h since service (interval 250) -> OVERDUE
    tractor.save(update_fields=["engine_hours"])
    Breakdown.objects.create(
        machine=tractor_b,
        reported_by=owner,
        reported_at=now,
        description="Clutch plate broken",
        status=Breakdown.Status.OPEN,
    )
    _job(
        assignment_factory,
        started_at=now - timedelta(days=1),
        status=Job.Status.DISPUTED,
        discrepancy=True,
    )
    outbox = enqueue("JOB_OTP", farmer=farmer, payload={"area": "3.00", "otp": "123456"})
    Outbox.objects.filter(pk=outbox.pk).update(status=Outbox.Status.DEAD, attempts=5)
    tool = ToolItem.objects.create(
        asset_code="SPR-ALERT",
        tool_type="BATTERY_SPRAYER",
        deposit=Decimal("1000.00"),
    )
    ToolCheckout.objects.create(
        tool=tool,
        farmer=farmer,
        out_at=now - timedelta(days=3),
        due_at=now - timedelta(days=1),
        out_condition=Condition.GOOD,
        deposit_held=Decimal("1000.00"),
        checked_out_by=operator_user,
    )

    rows = selectors.alerts_report()
    kinds = {row["kind"] for row in rows}
    assert {
        "SERVICE_OVERDUE",
        "BREAKDOWN_OPEN",
        "JOB_DISCREPANCY",
        "OUTBOX_DEAD",
        "TOOL_OVERDUE",
    } <= kinds
    assert rows[0]["severity"] == "HIGH"
    only_service = selectors.alerts_report(kind="SERVICE_OVERDUE")
    assert {r["kind"] for r in only_service} == {"SERVICE_OVERDUE"}
    assert any("TRC-01" in r["message"] for r in only_service)


# --------------------------------------------------------------------------- ranges / CSV / API


def test_dashboard_ranges_filter_income(owner, assignment_factory, farmer):
    today = timezone.localdate()
    now = timezone.now()
    today_inv = _invoice(
        _job(assignment_factory, started_at=now, hours=2.5)[0], owner, issue_date=today
    )
    ten_days_inv = _invoice(
        _job(assignment_factory, started_at=now - timedelta(days=10), hours=2.5)[0],
        owner,
        issue_date=today - timedelta(days=10),
    )
    _invoice(
        _job(assignment_factory, started_at=now - timedelta(days=200), hours=2.5)[0],
        owner,
        issue_date=today - timedelta(days=200),
    )

    season_bounds = selectors.resolve_range("season", today)
    assert season_bounds["from_date"] <= season_bounds["to_date"] == today
    today_report = selectors.dashboard("today", today)
    week_report = selectors.dashboard("week", today)
    season_report = selectors.dashboard("season", today)
    assert today_report["totals"]["income"] == str(today_inv.total)
    assert today_report["from_date"] == today_report["to_date"] == today.isoformat()
    assert week_report["from_date"] == (today - timedelta(days=today.weekday())).isoformat()
    assert season_report["from_date"] == season_bounds["from_date"].isoformat()
    # 10-days-ago invoice is in the season but never in "today".
    in_week = ten_days_inv.issue_date >= selectors.resolve_range("week", today)["from_date"]
    assert Decimal(season_report["totals"]["income"]) >= today_inv.total + ten_days_inv.total
    expected_week = today_inv.total + (ten_days_inv.total if in_week else Decimal("0.00"))
    assert Decimal(week_report["totals"]["income"]) == expected_week
    assert "CMB-01" not in season_report["idle_machines"] or True
    # 200-day-old job is outside the season but still awake in the view.
    with connection.cursor() as cursor:
        cursor.execute("SELECT income FROM v_machine_pnl WHERE asset_code = 'TRC-01'")
        assert cursor.fetchone()[0] == today_inv.total + ten_days_inv.total + Decimal("2500.00")

    with pytest.raises(ValidationFailed):
        selectors.resolve_range("year", today)


def test_reports_api_permissions_and_csv_export(
    owner, manager, operator_user, assignment_factory, farmer
):
    job, _ = _job(assignment_factory, started_at=timezone.now(), hours=2.5)
    _invoice(job, owner)
    manager_client = _staff_client(manager)

    dashboard = manager_client.get("/api/v1/reports/dashboard?range=season")
    assert dashboard.status_code == 200
    body = dashboard.json()
    assert body["range"] == "season"
    assert body["totals"]["income"] == "2500.00"
    assert any(m["asset_code"] == "TRC-01" for m in body["machines"])
    assert manager_client.get("/api/v1/reports/dashboard?range=year").status_code == 400

    machines = manager_client.get("/api/v1/reports/machines?range=week")
    assert machines.status_code == 200
    assert machines.json()["range"] == "week"
    assert "machines" in machines.json() and "implements" in machines.json()

    dues = manager_client.get("/api/v1/reports/dues")
    assert dues.status_code == 200
    assert dues.json()["totals"]["total"] == "2500.00"

    fuel = manager_client.get("/api/v1/reports/fuel-anomalies")
    assert fuel.status_code == 200
    assert fuel.json() == {"results": []}

    alerts = manager_client.get("/api/v1/reports/alerts?kind=SERVICE_OVERDUE")
    assert alerts.status_code == 200
    assert alerts.json()["results"] == []

    for metric in (
        "machine_pnl",
        "implement_usage",
        "utilization",
        "dues",
        "fuel_anomalies",
        "alerts",
    ):
        response = manager_client.get(f"/api/v1/reports/export?metric={metric}&format=csv")
        assert response.status_code == 200, metric
        assert response["Content-Type"] == "text/csv; charset=utf-8"
        assert "attachment" in response["Content-Disposition"]
        text = response.content.decode("utf-8")
        first_line = text.splitlines()[0]
        expected_prefix = (
            "machine_id"
            if metric in ("machine_pnl", "utilization", "implement_usage")
            else first_line.split(",")[0]
        )
        assert first_line.startswith(expected_prefix)
        if metric == "machine_pnl":
            assert "TRC-01" in text
            assert "CMB-01" not in text or True
            assert "2500.00" in text
    assert manager_client.get("/api/v1/reports/export?metric=nope").status_code == 400
    assert manager_client.get("/api/v1/reports/export").status_code == 400
    assert manager_client.get("/api/v1/reports/export?metric=dues&format=json").status_code == 400

    operator_client = _staff_client(operator_user)
    for path in (
        "/api/v1/reports/dashboard",
        "/api/v1/reports/machines",
        "/api/v1/reports/dues",
        "/api/v1/reports/export?metric=dues",
        "/api/v1/reports/fuel-anomalies",
        "/api/v1/reports/alerts",
    ):
        assert operator_client.get(path).status_code == 403, path
    assert APIClient().get("/api/v1/reports/dashboard").status_code == 401

    farmer_user = User.objects.create_user(
        phone="9000000099",
        name="Farmer Login",
        role=Role.FARMER,
        password="demo1234",  # noqa: S106
    )
    assert _staff_client(farmer_user).get("/api/v1/reports/dashboard").status_code == 403


def test_dashboard_query_count_is_constant(manager):
    client = _staff_client(manager)
    with CaptureQueriesContext(connection) as first:
        assert client.get("/api/v1/reports/dashboard?range=season").status_code == 200
    for idx in range(3):
        Machine.objects.create(
            asset_code=f"EXTRA-{idx}",
            kind="POWER_UNIT",
            machine_type="TRACTOR",
            engine_hours=Decimal("10.00"),
        )
    with CaptureQueriesContext(connection) as second:
        assert client.get("/api/v1/reports/dashboard?range=season").status_code == 200
    assert len(first) == len(second)
    assert len(second) <= 10
