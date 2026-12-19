"""Shared pytest fixtures. Tests run against real PostgreSQL (constraints are the proof)."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from apps.accounts.models import Role, User
from apps.catalog.models import Machine, Operator, ServiceType
from apps.farmers.models import Farmer, Field, Village
from apps.scheduling.models import Assignment, Booking
from django.utils import timezone
from psycopg.types.range import Range
from rest_framework.test import APIClient


def rng(start: datetime, end: datetime) -> Range:
    """Half-open [start, end) tz-aware range for PostgreSQL range columns."""
    return Range(start, end, bounds="[)")


def local_dt(year: int, month: int, day: int, hour: int = 6, minute: int = 0) -> datetime:
    """Timezone-aware datetime in the project's local zone (Asia/Kolkata)."""
    return timezone.make_aware(datetime(year, month, day, hour, minute))


@pytest.fixture(autouse=True)
def _clear_cache():
    """Throttle counters live in the cache; isolate tests from each other."""
    from django.core.cache import cache

    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def api_client() -> APIClient:
    return APIClient()


DEMO_PASSWORD = "demo1234"  # noqa: S105 - documented demo password (docs/07)


@pytest.fixture
def owner(db) -> User:
    return User.objects.create_user(
        phone="9876500001",
        name="Rajesh Patidar",
        password=DEMO_PASSWORD,  # noqa: S106
        role=Role.OWNER,
    )


@pytest.fixture
def manager(db) -> User:
    return User.objects.create_user(
        phone="9876500002",
        name="Meena Sharma",
        password=DEMO_PASSWORD,  # noqa: S106
        role=Role.MANAGER,
    )


@pytest.fixture
def operator_user(db) -> User:
    return User.objects.create_user(
        phone="9876500101",
        name="Ravi Verma",
        password=DEMO_PASSWORD,  # noqa: S106
        role=Role.OPERATOR,
    )


@pytest.fixture
def village(db) -> Village:
    return Village.objects.create(name="Sanwer", district="Indore", lat=22.97, lng=75.85)


@pytest.fixture
def village_b(db) -> Village:
    return Village.objects.create(name="Mhow", district="Indore", lat=22.55, lng=75.76)


@pytest.fixture
def service_types(db) -> dict[str, ServiceType]:
    specs = {
        "TRACTOR_ROTAVATOR": ("HOUR", "1000.00", True, "ROTAVATOR", True, "1.000"),
        "SEED_DRILL": ("ACRE", "900.00", True, "SEED_DRILL", True, "3.000"),
        "COMBINE": ("ACRE", "2000.00", False, None, True, "2.500"),
        "STRAW_REAPER": ("ACRE", "700.00", True, "REAPER", True, "2.000"),
        "SMALL_TOOL": ("DAY", "300.00", False, None, False, None),
    }
    out = {}
    for code, (unit, rate, power, impl, needs_op, est) in specs.items():
        out[code] = ServiceType.objects.create(
            code=code,
            name=code.replace("_", " ").title(),
            name_hi=code,
            pricing_unit=unit,
            base_rate=rate,
            needs_power_unit=power,
            implement_type=impl,
            needs_operator=needs_op,
            est_acres_per_hour=est,
        )
    return out


@pytest.fixture
def tractor(db, village) -> Machine:
    return Machine.objects.create(
        asset_code="TRC-01",
        kind="POWER_UNIT",
        machine_type="TRACTOR",
        engine_hours="1000.00",
        service_interval_hours="250.00",
        last_service_hours="900.00",
        home_village=village,
    )


@pytest.fixture
def tractor_b(db, village) -> Machine:
    return Machine.objects.create(
        asset_code="TRC-02",
        kind="POWER_UNIT",
        machine_type="TRACTOR",
        engine_hours="1100.00",
        service_interval_hours="250.00",
        last_service_hours="1000.00",
        home_village=village,
    )


@pytest.fixture
def rotavator(db, village) -> Machine:
    return Machine.objects.create(
        asset_code="ROT-01", kind="IMPLEMENT", machine_type="ROTAVATOR", home_village=village
    )


@pytest.fixture
def operator(db, operator_user, village) -> Operator:
    return Operator.objects.create(
        user=operator_user, name="Ravi Verma", hourly_wage="150.00", home_village=village
    )


@pytest.fixture
def operator_b(db, village) -> Operator:
    return Operator.objects.create(name="Mohan Yadav", hourly_wage="150.00", home_village=village)


@pytest.fixture
def farmer(db, village) -> Farmer:
    return Farmer.objects.create(name="Kisan Ram", phone="9000000001", village=village)


@pytest.fixture
def field(db, farmer, village) -> Field:
    return Field.objects.create(
        farmer=farmer,
        village=village,
        label="North field",
        area_acres="3.00",
        entered_value="12",
        entered_unit="BIGHA",
        factor_used="0.250000",
    )


@pytest.fixture
def booking_factory(db, farmer, field, service_types):
    counter = {"n": 0}

    def make(**overrides) -> Booking:
        counter["n"] += 1
        start = overrides.pop("window_start", local_dt(2026, 12, 22, 6, 0))
        end = overrides.pop("window_end", start + timedelta(hours=3))
        defaults = {
            "farmer": farmer,
            "field": field,
            "service_type": service_types["TRACTOR_ROTAVATOR"],
            "window_start": start,
            "window_end": end,
            "status": "REQUESTED",
            "notes": f"booking {counter['n']}",
        }
        defaults.update(overrides)
        return Booking.objects.create(**defaults)

    return make


_UNSET = object()


@pytest.fixture
def assignment_factory(db, booking_factory, tractor, rotavator, operator):
    """Build an Assignment directly (bypassing services) to test DB constraints.

    Pass ``machine=None`` / ``implement=None`` / ``operator_=None`` explicitly to omit a
    resource; omitting the argument uses the fixture defaults.
    """
    buffer_min = 30

    def make(
        *,
        booking=None,
        start=None,
        end=None,
        machine=_UNSET,
        implement=_UNSET,
        operator_=_UNSET,
        status="CONFIRMED",
    ):
        booking = booking or booking_factory()
        start = start or local_dt(2026, 12, 22, 6, 0)
        end = end or start + timedelta(hours=3)
        pad = timedelta(minutes=buffer_min)
        return Assignment.objects.create(
            booking=booking,
            machine=tractor if machine is _UNSET else machine,
            implement=rotavator if implement is _UNSET else implement,
            operator=operator if operator_ is _UNSET else operator_,
            work_period=rng(start, end),
            blocked_period=rng(start - pad, end + pad),
            status=status,
        )

    make.buffer_min = buffer_min
    return make
