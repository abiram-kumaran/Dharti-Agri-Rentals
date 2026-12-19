"""Seed placeholder operation windows and create v_weekly_operation_demand SQL view."""

from decimal import Decimal

from django.db import migrations

PLACEHOLDER_WINDOWS = [
    ("SOYBEAN", "Land Prep (Rotavator)", "TRACTOR", 23, 27, Decimal("1.000"), "Placeholder — see docs/12 X6"),
    ("SOYBEAN", "Sowing (Seed Drill)", "SEED_DRILL", 25, 29, Decimal("0.333"), "Placeholder — see docs/12 X6"),
    ("SOYBEAN", "Harvest (Combine)", "COMBINE", 40, 44, Decimal("0.400"), "Placeholder — see docs/12 X6"),
    ("WHEAT", "Land Prep (Rotavator)", "TRACTOR", 44, 48, Decimal("1.000"), "Placeholder — see docs/12 X6"),
    ("WHEAT", "Sowing (Seed Drill)", "SEED_DRILL", 45, 51, Decimal("0.333"), "Placeholder — see docs/12 X6"),
    ("WHEAT", "Harvest (Combine)", "COMBINE", 11, 15, Decimal("0.400"), "Placeholder — see docs/12 X6"),
    ("WHEAT", "Stubble Reaping", "STRAW_REAPER", 12, 16, Decimal("0.500"), "Placeholder — see docs/12 X6"),
]


def seed_windows(apps, schema_editor):
    OperationWindow = apps.get_model("planning", "OperationWindow")
    for crop, op, mtype, sw, ew, hpa, notes in PLACEHOLDER_WINDOWS:
        OperationWindow.objects.get_or_create(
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


def unseed_windows(apps, schema_editor):
    OperationWindow = apps.get_model("planning", "OperationWindow")
    for crop, op, mtype, *_ in PLACEHOLDER_WINDOWS:
        OperationWindow.objects.filter(crop=crop, operation=op, machine_type=mtype).delete()


SQL_VIEW_UP = """
CREATE OR REPLACE VIEW v_weekly_operation_demand AS
WITH weeks AS (
    SELECT generate_series(1, 53) AS iso_week
),
total_area AS (
    SELECT COALESCE(SUM(area_acres), 0)::numeric(12,2) AS acres
    FROM farmers_field
),
window_spans AS (
    SELECT
        id AS window_id,
        crop,
        operation,
        machine_type,
        start_week,
        end_week,
        hours_per_acre,
        is_placeholder,
        CASE
            WHEN start_week <= end_week THEN GREATEST(end_week - start_week + 1, 1)
            ELSE GREATEST((53 - start_week + 1) + end_week, 1)
        END AS span_weeks
    FROM planning_operationwindow
)
SELECT
    w.iso_week,
    ws.machine_type,
    ws.crop,
    ws.operation,
    ws.is_placeholder,
    ta.acres AS registered_acres,
    ws.hours_per_acre,
    ROUND((ta.acres * ws.hours_per_acre) / ws.span_weeks, 2)::numeric(12,2)
        AS estimated_demand_hours
FROM weeks w
JOIN window_spans ws ON (
    (ws.start_week <= ws.end_week AND w.iso_week BETWEEN ws.start_week AND ws.end_week)
    OR (ws.start_week > ws.end_week AND (w.iso_week >= ws.start_week OR w.iso_week <= ws.end_week))
)
CROSS JOIN total_area ta
ORDER BY w.iso_week, ws.machine_type, ws.crop;

COMMENT ON VIEW v_weekly_operation_demand IS
    'F3 Season Capacity Planner: weekly derived machine-hour demand from registered field acres and editable operation windows (placeholder defaults).';
"""

SQL_VIEW_DOWN = "DROP VIEW IF EXISTS v_weekly_operation_demand;"


class Migration(migrations.Migration):
    dependencies = [
        ("planning", "0001_initial"),
        ("farmers", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(seed_windows, reverse_code=unseed_windows),
        migrations.RunSQL(SQL_VIEW_UP, SQL_VIEW_DOWN),
    ]

