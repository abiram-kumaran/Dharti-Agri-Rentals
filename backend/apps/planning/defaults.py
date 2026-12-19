"""Default placeholder OperationWindow values (re-seeded idempotently on post_migrate)."""

from __future__ import annotations

from decimal import Decimal

PLACEHOLDER_WINDOWS = [
    (
        "SOYBEAN",
        "Land Prep (Rotavator)",
        "TRACTOR",
        23,
        27,
        Decimal("1.000"),
        "Placeholder — see docs/12 X6",
    ),
    (
        "SOYBEAN",
        "Sowing (Seed Drill)",
        "SEED_DRILL",
        25,
        29,
        Decimal("0.333"),
        "Placeholder — see docs/12 X6",
    ),
    (
        "SOYBEAN",
        "Harvest (Combine)",
        "COMBINE",
        40,
        44,
        Decimal("0.400"),
        "Placeholder — see docs/12 X6",
    ),
    (
        "WHEAT",
        "Land Prep (Rotavator)",
        "TRACTOR",
        44,
        48,
        Decimal("1.000"),
        "Placeholder — see docs/12 X6",
    ),
    (
        "WHEAT",
        "Sowing (Seed Drill)",
        "SEED_DRILL",
        45,
        51,
        Decimal("0.333"),
        "Placeholder — see docs/12 X6",
    ),
    (
        "WHEAT",
        "Harvest (Combine)",
        "COMBINE",
        11,
        15,
        Decimal("0.400"),
        "Placeholder — see docs/12 X6",
    ),
    (
        "WHEAT",
        "Stubble Reaping",
        "STRAW_REAPER",
        12,
        16,
        Decimal("0.500"),
        "Placeholder — see docs/12 X6",
    ),
]


def seed_operation_windows() -> int:
    from apps.planning.models import OperationWindow

    created = 0
    for crop, op, mtype, sw, ew, hpa, notes in PLACEHOLDER_WINDOWS:
        _, was_created = OperationWindow.objects.get_or_create(
            crop=crop,
            operation=op,
            machine_type=mtype,
            defaults={
                "start_week": sw,
                "end_week": ew,
                "hours_per_acre": hpa,
                "is_placeholder": True,
                "notes": notes,
            },
        )
        created += int(was_created)
    return created
