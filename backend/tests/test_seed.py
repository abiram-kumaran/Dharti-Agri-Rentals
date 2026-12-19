"""Seed skeleton tests: deterministic, idempotent reference data (docs/07)."""

from __future__ import annotations

import pytest
from apps.accounts.models import AppSetting, User
from apps.catalog.models import Machine, Operator, ServiceType
from apps.farmers.models import TravelTime, UnitConversion, Village
from apps.tools.models import ToolItem
from django.core.management import call_command

pytestmark = pytest.mark.django_db


def test_seed_demo_small_creates_reference_data():
    call_command("seed_demo", small=True)

    assert AppSetting.objects.filter(key="WORKER_HEARTBEAT").count() == 0
    assert AppSetting.objects.get(key="SERVICE_HARD_STOP_EXTRA_HOURS").value == 100
    assert Village.objects.count() == 40
    assert TravelTime.objects.count() == 40 * 39
    from decimal import Decimal

    assert UnitConversion.objects.get(
        district="Indore", from_unit="BIGHA"
    ).acres_per_unit == Decimal("0.25")
    assert Village.objects.get(name="Sanwer").bigha_acres == Decimal("0.31")
    assert Village.objects.get(name="Depalpur").bigha_acres == Decimal("0.20")

    assert User.objects.filter(role="OWNER", phone="9876500001").exists()
    assert User.objects.filter(role="MANAGER", phone="9876500002").exists()
    assert User.objects.filter(role="MECHANIC", phone="9876500003").exists()
    assert User.objects.filter(role="OPERATOR").count() == 10

    assert ServiceType.objects.count() == 5
    assert Machine.objects.filter(machine_type="TRACTOR").count() == 8
    assert Machine.objects.filter(machine_type="ROTAVATOR").count() == 8
    assert Machine.objects.filter(machine_type="SEED_DRILL").count() == 5
    assert Machine.objects.filter(machine_type="COMBINE").count() == 2
    assert Machine.objects.filter(machine_type="STRAW_REAPER").count() == 2
    # Implements never carry a service interval; power units do.
    assert (
        Machine.objects.filter(kind="IMPLEMENT", service_interval_hours__isnull=False).count() == 0
    )
    assert (
        Machine.objects.filter(kind="POWER_UNIT", service_interval_hours__isnull=True).count() == 0
    )
    assert Operator.objects.count() == 10
    assert ToolItem.objects.filter(tool_type="BATTERY_SPRAYER").count() == 30
    assert ToolItem.objects.filter(tool_type="WATER_PUMP").count() == 10


def test_seed_demo_is_idempotent_and_deterministic():
    call_command("seed_demo", small=True)
    snapshot = {
        "villages": list(Village.objects.order_by("name").values_list("name", "lat", "lng")),
        "tractors": list(
            Machine.objects.filter(machine_type="TRACTOR")
            .order_by("asset_code")
            .values_list("asset_code", "engine_hours")
        ),
        "travel": TravelTime.objects.count(),
    }
    call_command("seed_demo", small=True)
    assert Village.objects.count() == 40
    assert TravelTime.objects.count() == 40 * 39
    assert snapshot["villages"] == list(
        Village.objects.order_by("name").values_list("name", "lat", "lng")
    )
    assert snapshot["tractors"] == list(
        Machine.objects.filter(machine_type="TRACTOR")
        .order_by("asset_code")
        .values_list("asset_code", "engine_hours")
    )


def test_demo_reset_flushes_and_reseeds():
    call_command("seed_demo", small=True)
    call_command("demo_reset", verbosity=0)
    assert Village.objects.count() == 40
    assert ToolItem.objects.count() == 40
    assert AppSetting.objects.get(key="HANDLING_BUFFER_MIN").value == 30
    # Ledger trigger survives flush and still blocks UPDATE later (checked in billing tests).
