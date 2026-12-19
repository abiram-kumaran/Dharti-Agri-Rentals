"""Deterministic demo seed (docs/07). P0 covers reference data only:

    villages · travel times · unit conversions · users · service types · fleet · operators · tools

Farmers, groups, history and named demo scenarios are added by PA/PC on top of this
command (call :func:`seed_reference_data` from their code or extend ``handle``).
Everything is idempotent (get_or_create / update_or_create) and goes through the ORM.
"""

from __future__ import annotations

import math
import random
from datetime import date, timedelta
from decimal import Decimal

from apps.accounts.defaults import DEFAULT_SETTINGS
from apps.accounts.models import AppSetting, Role, User
from apps.catalog.models import (
    Machine,
    Operator,
    ServiceType,
)
from apps.farmers.models import FromUnit, TravelTime, UnitConversion, Village
from apps.tools.models import ToolItem
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

SEED = 2612
INDORE_CENTRE = (22.7196, 75.8577)

VILLAGE_NAMES = [
    "Sanwer",
    "Depalpur",
    "Hatod",
    "Betma",
    "Gautampura",
    "Mhow",
    "Simrol",
    "Kampel",
    "Palda",
    "Nainod",
    "Tillor",
    "Rangwasa",
    "Bangarda",
    "Limbodi",
    "Barlai",
    "Bicholi",
    "Machal",
    "Chorral",
    "Piwdai",
    "Ralamandal",
    "Bhawrasla",
    "Manpur",
    "Rau",
    "Pithampur",
    "Raslai",
    "Kumedi",
    "Kanadia",
    "Umrikheda",
    "Barkhedi",
    "Baghana",
    "Kishanganj",
    "Nipania",
    "Balwada",
    "Jamli",
    "Surasa",
    "Mangaliya",
    "Bijalpur",
    "Nawda",
    "Lasudia",
    "Mundla",
]

# Per-village bigha override (docs/07: 3 villages with overrides 0.31, 0.20, 0.25).
BIGHA_OVERRIDES = {"Sanwer": Decimal("0.31"), "Depalpur": Decimal("0.20"), "Mhow": Decimal("0.25")}

DEMO_PASSWORD = "demo1234"  # noqa: S105 - documented demo password (docs/07)

SERVICE_TYPES = [
    {
        "code": "TRACTOR_ROTAVATOR",
        "name": "Tractor + Rotavator",
        "name_hi": "ट्रैक्टर + रोटावेटर",
        "pricing_unit": "HOUR",
        "base_rate": Decimal("1000.00"),
        "needs_power_unit": True,
        "implement_type": "ROTAVATOR",
        "needs_operator": True,
        "est_acres_per_hour": Decimal("1.000"),
    },
    {
        "code": "SEED_DRILL",
        "name": "Seed Drill",
        "name_hi": "सीड ड्रिल",
        "pricing_unit": "ACRE",
        "base_rate": Decimal("900.00"),
        "needs_power_unit": True,
        "implement_type": "SEED_DRILL",
        "needs_operator": True,
        "est_acres_per_hour": Decimal("3.000"),
    },
    {
        "code": "COMBINE",
        "name": "Combine Harvester",
        "name_hi": "कंबाइन हार्वेस्टर",
        "pricing_unit": "ACRE",
        "base_rate": Decimal("2000.00"),
        "needs_power_unit": False,
        "implement_type": None,
        "needs_operator": True,
        "est_acres_per_hour": Decimal("2.500"),
    },
    {
        "code": "STRAW_REAPER",
        "name": "Straw Reaper",
        "name_hi": "पराली कटाई (स्ट्रॉ रीपर)",
        "pricing_unit": "ACRE",
        "base_rate": Decimal("700.00"),
        "needs_power_unit": True,
        "implement_type": "REAPER",
        "needs_operator": True,
        "est_acres_per_hour": Decimal("2.000"),
    },
    {
        "code": "SMALL_TOOL",
        "name": "Small Tool",
        "name_hi": "छोटा औज़ार",
        "pricing_unit": "DAY",
        "base_rate": Decimal("300.00"),
        "needs_power_unit": False,
        "implement_type": None,
        "needs_operator": False,
        "est_acres_per_hour": None,
    },
]

OPERATOR_NAMES = [
    "Ravi Verma",
    "Mohan Yadav",
    "Suresh Patidar",
    "Dinesh Solanki",
    "Kailash Verma",
    "Ramesh Chouhan",
    "Vijay Patel",
    "Ajay Malviya",
    "Rakesh Rathore",
    "Sanjay Meena",
]


def haversine_km(a: tuple[float, float], b: tuple[float, float]) -> float:
    lat1, lon1 = a
    lat2, lon2 = b
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    h = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(h))


def setting_value(key: str):
    row = AppSetting.objects.filter(key=key).values_list("value", flat=True).first()
    return row if row is not None else DEFAULT_SETTINGS[key][0]


def seed_users() -> dict[str, User]:
    """Owner, manager, mechanic and 10 operators (password demo1234)."""
    people = [
        ("9876500001", "Rajesh Patidar", Role.OWNER),
        ("9876500002", "Meena Sharma", Role.MANAGER),
        ("9876500003", "Suresh Kumar", Role.MECHANIC),
    ]
    people += [
        (f"98765001{idx:02d}", name, Role.OPERATOR)
        for idx, name in enumerate(OPERATOR_NAMES, start=1)
    ]
    out: dict[str, User] = {}
    for phone, name, role in people:
        user, created = User.objects.get_or_create(
            phone=phone, defaults={"name": name, "role": role}
        )
        if created:
            user.set_password(DEMO_PASSWORD)
            user.save(update_fields=["password"])
        out[phone] = user
    return out


@transaction.atomic
def seed_villages() -> list[Village]:
    rng = random.Random(SEED)  # noqa: S311 - deterministic demo data, not cryptography
    villages: list[Village] = []
    for idx, name in enumerate(VILLAGE_NAMES):
        # Deterministic synthetic coordinates in an 8-45 km ring around Indore.
        angle = rng.uniform(0, 2 * math.pi)
        radius_km = rng.uniform(8, 45)
        lat = INDORE_CENTRE[0] + (radius_km / 111.0) * math.cos(angle)
        lng = INDORE_CENTRE[1] + (
            radius_km / (111.0 * math.cos(math.radians(INDORE_CENTRE[0])))
        ) * math.sin(angle)
        village, _ = Village.objects.update_or_create(
            name=name,
            district="Indore",
            defaults={
                "lat": round(lat, 6),
                "lng": round(lng, 6),
                "bigha_acres": BIGHA_OVERRIDES.get(name),
            },
        )
        villages.append(village)
        assert idx < 40
    return villages


def seed_travel_times(villages: list[Village]) -> int:
    speed = float(setting_value("TRAVEL_SPEED_KMPH"))
    pad = float(setting_value("TRAVEL_PAD_MIN"))
    existing = set(TravelTime.objects.values_list("from_village_id", "to_village_id"))
    rows = []
    for a in villages:
        for b in villages:
            if a.pk == b.pk or (a.pk, b.pk) in existing:
                continue
            km = haversine_km((a.lat, a.lng), (b.lat, b.lng))
            minutes = max(1, round((km / speed) * 60 + pad))
            rows.append(TravelTime(from_village=a, to_village=b, minutes=minutes))
    TravelTime.objects.bulk_create(rows, batch_size=500)
    return len(rows)


def seed_unit_conversions() -> None:
    for unit, factor in [
        (FromUnit.BIGHA, Decimal("0.250000")),
        (FromUnit.ACRE, Decimal("1.000000")),
        (FromUnit.HECTARE, Decimal("2.471054")),
    ]:
        UnitConversion.objects.get_or_create(
            district="Indore", from_unit=unit, defaults={"acres_per_unit": factor}
        )


def seed_service_types() -> dict[str, ServiceType]:
    out = {}
    for spec in SERVICE_TYPES:
        st, _ = ServiceType.objects.update_or_create(code=spec["code"], defaults=spec)
        out[st.code] = st
    return out


@transaction.atomic
def seed_fleet(villages: list[Village], users: dict[str, User]) -> dict[str, int]:
    rng = random.Random(SEED + 1)  # noqa: S311 - deterministic demo data, not cryptography
    today = timezone.localdate()
    home_cycle = villages[:10]
    machines: list[Machine] = []

    for i in range(1, 9):  # TRC-01..08
        hours = Decimal(str(round(rng.uniform(800, 2400), 2)))
        last_service = max(Decimal("0"), hours - Decimal(str(round(rng.uniform(20, 220), 2))))
        m, _ = Machine.objects.update_or_create(
            asset_code=f"TRC-{i:02d}",
            defaults={
                "kind": "POWER_UNIT",
                "machine_type": "TRACTOR",
                "status": "AVAILABLE",
                "engine_hours": hours,
                "service_interval_hours": Decimal("250.00"),
                "last_service_hours": last_service,
                "purchase_cost": Decimal("650000.00"),
                "purchased_on": date(2022, 4, 1) + timedelta(days=30 * i),
                "home_village": home_cycle[i % len(home_cycle)],
            },
        )
        machines.append(m)

    for i in range(1, 9):  # ROT-01..08
        m, _ = Machine.objects.update_or_create(
            asset_code=f"ROT-{i:02d}",
            defaults={
                "kind": "IMPLEMENT",
                "machine_type": "ROTAVATOR",
                "status": "AVAILABLE",
                "engine_hours": Decimal("0"),
                "service_interval_hours": None,
                "last_service_hours": Decimal("0"),
                "purchase_cost": Decimal("85000.00"),
                "purchased_on": date(2022, 5, 1),
                "home_village": home_cycle[i % len(home_cycle)],
            },
        )
        machines.append(m)

    for i in range(1, 6):  # SD-01..05
        m, _ = Machine.objects.update_or_create(
            asset_code=f"SD-{i:02d}",
            defaults={
                "kind": "IMPLEMENT",
                "machine_type": "SEED_DRILL",
                "status": "AVAILABLE",
                "engine_hours": Decimal("0"),
                "service_interval_hours": None,
                "last_service_hours": Decimal("0"),
                "purchase_cost": Decimal("45000.00"),
                "purchased_on": date(2023, 3, 15),
                "home_village": home_cycle[i % len(home_cycle)],
            },
        )
        machines.append(m)

    for i in range(1, 3):  # CMB-01..02
        hours = Decimal(str(round(rng.uniform(900, 1800), 2)))
        last_service = max(Decimal("0"), hours - Decimal(str(round(rng.uniform(30, 180), 2))))
        m, _ = Machine.objects.update_or_create(
            asset_code=f"CMB-{i:02d}",
            defaults={
                "kind": "SELF_PROPELLED",
                "machine_type": "COMBINE",
                "status": "AVAILABLE",
                "engine_hours": hours,
                "service_interval_hours": Decimal("250.00"),
                "last_service_hours": last_service,
                "purchase_cost": Decimal("2200000.00"),
                "purchased_on": date(2021, 10, 1),
                "home_village": home_cycle[i % len(home_cycle)],
            },
        )
        machines.append(m)

    for i in range(1, 3):  # SR-01..02 (tractor-mounted implements, assumption X2)
        m, _ = Machine.objects.update_or_create(
            asset_code=f"SR-{i:02d}",
            defaults={
                "kind": "IMPLEMENT",
                "machine_type": "STRAW_REAPER",
                "status": "AVAILABLE",
                "engine_hours": Decimal("0"),
                "service_interval_hours": None,
                "last_service_hours": Decimal("0"),
                "purchase_cost": Decimal("180000.00"),
                "purchased_on": date(2023, 10, 1),
                "home_village": home_cycle[i % len(home_cycle)],
            },
        )
        machines.append(m)

    operators = 0
    for idx, name in enumerate(OPERATOR_NAMES, start=1):
        user = users[f"98765001{idx:02d}"]
        Operator.objects.update_or_create(
            user=user,
            defaults={
                "name": name,
                "hourly_wage": Decimal("150.00"),
                "home_village": home_cycle[idx % len(home_cycle)],
                "is_active": True,
            },
        )
        operators += 1

    tools = 0
    deposit = Decimal(str(setting_value("TOOL_DEPOSIT")))
    replacement = Decimal(str(setting_value("TOOL_REPLACEMENT_VALUE")))
    for i in range(1, 31):
        ToolItem.objects.update_or_create(
            asset_code=f"SPR-{i:03d}",
            defaults={
                "tool_type": "BATTERY_SPRAYER",
                "status": "IN_STORE",
                "deposit": deposit,
                "replacement_value": replacement,
            },
        )
        tools += 1
    for i in range(1, 11):
        ToolItem.objects.update_or_create(
            asset_code=f"PMP-{i:03d}",
            defaults={
                "tool_type": "WATER_PUMP",
                "status": "IN_STORE",
                "deposit": deposit,
                "replacement_value": replacement + Decimal("1000"),
            },
        )
        tools += 1
    return {"machines": len(machines), "operators": operators, "tools": tools, "today": today}


def seed_reference_data() -> dict[str, int]:
    """Seed everything P0 owns. Idempotent; safe to call from tests or other commands."""
    from apps.accounts.defaults import seed_app_settings

    settings_created = seed_app_settings()
    users = seed_users()
    villages = seed_villages()
    travel_created = seed_travel_times(villages)
    seed_unit_conversions()
    services = seed_service_types()
    fleet = seed_fleet(villages, users)
    return {
        "settings_created": settings_created,
        "users": len(users),
        "villages": len(villages),
        "travel_times_created": travel_created,
        "service_types": len(services),
        "machines": fleet["machines"],
        "operators": fleet["operators"],
        "tools": fleet["tools"],
    }


class Command(BaseCommand):
    help = "Seed deterministic demo reference data (docs/07). Idempotent."

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--small",
            action="store_true",
            help="Fast seed for tests (P0 reference data is identical; farmers come later).",
        )

    def handle(self, *args, **options) -> None:
        from apps.common.management.commands._seed_scenarios import (
            seed_farmers_and_groups,
            seed_history,
            seed_scenarios,
        )

        summary = seed_reference_data()
        small = bool(options["small"])
        users = {u.phone: u for u in User.objects.all()}
        villages = list(Village.objects.order_by("id"))
        services = {s.code: s for s in ServiceType.objects.all()}
        farmers, fields_by_farmer, groups = seed_farmers_and_groups(
            villages, services, count=120 if small else 1200
        )
        hist = seed_history(
            owner=users["9876500001"],
            mechanic=users["9876500003"],
            farmers=farmers,
            fields_by_farmer=fields_by_farmer,
            services=services,
            job_count=60 if small else 240,
        )
        seed_scenarios(
            owner=users["9876500001"],
            manager=users["9876500002"],
            mechanic=users["9876500003"],
            farmers=farmers,
            fields_by_farmer=fields_by_farmer,
            services=services,
            groups=groups,
        )
        summary["farmers"] = len(farmers)
        summary["groups"] = len(groups)
        summary.update(hist)
        parts = ", ".join(f"{k}={v}" for k, v in summary.items())
        self.stdout.write(self.style.SUCCESS(f"seed_demo done: {parts}"))
