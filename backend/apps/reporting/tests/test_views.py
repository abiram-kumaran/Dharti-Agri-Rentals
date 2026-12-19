"""Reporting SQL views exist with the documented columns (stubs in P0; C fills logic)."""

from __future__ import annotations

import pytest
from django.db import connection

pytestmark = pytest.mark.django_db

EXPECTED = {
    "v_machine_pnl": ["machine_id", "asset_code", "income", "cost", "profit"],
    "v_implement_usage": ["machine_id", "asset_code", "jobs", "hours", "acres"],
    "v_utilization": [
        "machine_id",
        "asset_code",
        "worked_hours",
        "available_hours",
        "utilization_pct",
    ],
    "v_dues_by_village": [
        "village_id",
        "village",
        "bucket_0_30",
        "bucket_31_60",
        "bucket_60_plus",
        "total",
    ],
    "v_fuel_anomalies": [
        "fuel_log_id",
        "machine_id",
        "asset_code",
        "filled_at",
        "litres",
        "hours_since_prev_fill",
        "litres_per_hour",
        "flag_no_job",
        "flag_high_consumption",
    ],
    "v_alerts": ["kind", "severity", "entity", "entity_id", "message"],
}


@pytest.mark.parametrize("view,columns", list(EXPECTED.items()))
def test_view_exists_with_expected_columns(view, columns):
    # View names come from the fixed EXPECTED constant above, never from user input.
    with connection.cursor() as cursor:
        cursor.execute(f"SELECT * FROM {view} LIMIT 0")  # noqa: S608
        assert [col.name for col in cursor.description] == columns
        cursor.execute(f"SELECT count(*) FROM {view}")  # noqa: S608
        assert cursor.fetchone()[0] == 0


def test_extensions_installed():
    with connection.cursor() as cursor:
        cursor.execute("SELECT extname FROM pg_extension")
        names = {row[0] for row in cursor.fetchall()}
    assert {"btree_gist", "pg_trgm"} <= names
