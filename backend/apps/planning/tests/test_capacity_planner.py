"""Tests for PE Phase 2: F3 Season Capacity Planner."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from decimal import Decimal

import pytest
from apps.accounts.models import Role, User
from apps.catalog.models import Machine, Operator, ServiceType
from apps.farmers.models import Farmer, Field, Village
from apps.planning.capacity import village_batching_suggestions, weekly_capacity_plan
from apps.planning.models import OperationWindow
from apps.scheduling.allocator import ZONE
from apps.scheduling.models import Booking
from django.db import connection
from django.test.utils import CaptureQueriesContext


@pytest.fixture
def planner_data(db):
    from apps.planning.defaults import seed_operation_windows

    seed_operation_windows()
    owner = User.objects.create_user(phone="9876511001", name="Plan Owner", role=Role.OWNER)
    v = Village.objects.create(name="SanwerPlan", district="Indore", bigha_acres=Decimal("0.2500"))
    f1 = Farmer.objects.create(name="Kisan A", phone="9876511002", village=v)
    f2 = Farmer.objects.create(name="Kisan B", phone="9876511003", village=v)
    fld1 = Field.objects.create(farmer=f1, village=v, label="F1", area_acres=Decimal("100.00"))
    fld2 = Field.objects.create(farmer=f2, village=v, label="F2", area_acres=Decimal("80.00"))
    svc = ServiceType.objects.create(
        code=ServiceType.Code.TRACTOR_ROTAVATOR,
        name="Tractor + Rotavator",
        name_hi="ट्रैक्टर + रोटावेटर",
        pricing_unit=ServiceType.PricingUnit.HOUR,
        base_rate=Decimal("1000.00"),
        implement_type=ServiceType.ImplementType.ROTAVATOR,
        est_acres_per_hour=Decimal("1.000"),
    )
    Machine.objects.create(
        asset_code="PT-1",
        kind=Machine.Kind.POWER_UNIT,
        machine_type=Machine.MachineType.TRACTOR,
        engine_hours=Decimal("240.00"),
        service_interval_hours=Decimal("250.00"),
        last_service_hours=Decimal("0.00"),
        home_village=v,
    )
    Operator.objects.create(name="Op 1", hourly_wage=Decimal("100.00"), home_village=v)
    return {
        "owner": owner,
        "village": v,
        "f1": f1,
        "f2": f2,
        "fld1": fld1,
        "fld2": fld2,
        "svc": svc,
    }


@pytest.mark.django_db
def test_capacity_planner_flag_off_returns_403(api_client, planner_data, settings):
    settings.FEATURE_CAPACITY_PLANNER = False
    api_client.force_authenticate(user=planner_data["owner"])
    resp = api_client.get("/api/v1/planning/capacity")
    assert resp.status_code == 403
    assert api_client.get("/api/v1/planning/batching").status_code == 403
    assert api_client.get("/api/v1/planning/operation-windows").status_code == 403


@pytest.mark.django_db
def test_capacity_planner_detects_shortage_and_is_read_only(planner_data, settings):
    settings.FEATURE_CAPACITY_PLANNER = True
    # Week 46 (Nov wheat land prep): 180 acres * 1.0 h/ac / 5 weeks = 36 h,
    # force a deliberate shortage by setting high hours_per_acre.
    OperationWindow.objects.filter(crop="WHEAT", machine_type="TRACTOR").update(
        hours_per_acre=Decimal("5.000")
    )
    with CaptureQueriesContext(connection) as ctx:
        plan = weekly_capacity_plan(
            date_from=date(2026, 11, 9), date_to=date(2026, 11, 22), machine_type="TRACTOR"
        )
    # Must execute zero write queries (INSERT/UPDATE/DELETE)
    write_sql = [
        q["sql"]
        for q in ctx.captured_queries
        if q["sql"].lstrip().upper().startswith(("INSERT", "UPDATE", "DELETE"))
    ]
    assert write_sql == [], f"Unexpected write queries: {write_sql}"
    assert plan["is_placeholder_forecast"] is True
    assert len(plan["weeks"]) >= 2
    assert any(w["status"] == "SHORTAGE" for w in plan["weeks"])
    assert all(Decimal(w["service_downtime_hours"]) >= 0 for w in plan["weeks"])


@pytest.mark.django_db
def test_batching_suggestions_group_same_village_and_day(planner_data):
    day = date(2026, 12, 22)
    ws = datetime.combine(day, time(8, 0), tzinfo=ZONE)
    we = ws + timedelta(hours=4)
    Booking.objects.create(
        farmer=planner_data["f1"],
        field=planner_data["fld1"],
        service_type=planner_data["svc"],
        window_start=ws,
        window_end=we,
        est_acres=Decimal("5.00"),
        est_hours=Decimal("5.00"),
    )
    Booking.objects.create(
        farmer=planner_data["f2"],
        field=planner_data["fld2"],
        service_type=planner_data["svc"],
        window_start=ws + timedelta(hours=1),
        window_end=we + timedelta(hours=1),
        est_acres=Decimal("4.00"),
        est_hours=Decimal("4.00"),
    )
    res = village_batching_suggestions(date_from=day, date_to=day)
    assert res["read_only"] is True
    assert res["count"] == 1
    assert res["suggestions"][0]["booking_count"] == 2
    assert res["suggestions"][0]["village"] == "SanwerPlan"


@pytest.mark.django_db
def test_weekly_demand_sql_view_and_api_when_flag_on(api_client, planner_data, settings):
    settings.FEATURE_CAPACITY_PLANNER = True
    with connection.cursor() as cur:
        cur.execute("SELECT COUNT(*) FROM v_weekly_operation_demand WHERE iso_week = 46")
        assert cur.fetchone()[0] >= 1

    api_client.force_authenticate(user=planner_data["owner"])
    resp = api_client.get("/api/v1/planning/capacity?from=2026-11-09&to=2026-11-22")
    assert resp.status_code == 200
    assert len(resp.json()["weeks"]) >= 2

    win_resp = api_client.get("/api/v1/planning/operation-windows")
    assert win_resp.status_code == 200
    win_id = win_resp.json()["results"][0]["id"]
    patch = api_client.patch(
        f"/api/v1/planning/operation-windows/{win_id}",
        {"hours_per_acre": "1.250", "is_placeholder": False},
        format="json",
    )
    assert patch.status_code == 200
    assert patch.json()["hours_per_acre"] == "1.250"
