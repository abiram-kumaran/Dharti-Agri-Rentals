"""Reporting SQL views (stubs with final column shapes for P0).

Owner: Person C fills the real query logic in a later migration. Each view is a plain
SQL view over the transactional tables — no materialized caches (D13).

Additive changes only: drop/replace via a new migration; never edit this one after merge.
"""

from django.db import migrations

CREATE_VIEWS = """
CREATE OR REPLACE VIEW v_machine_pnl AS
SELECT
    NULL::bigint AS machine_id,
    NULL::text AS asset_code,
    0::numeric(12,2) AS income,
    0::numeric(12,2) AS cost,
    0::numeric(12,2) AS profit
WHERE false;

CREATE OR REPLACE VIEW v_implement_usage AS
SELECT
    NULL::bigint AS machine_id,
    NULL::text AS asset_code,
    0::bigint AS jobs,
    0::numeric(12,2) AS hours,
    0::numeric(12,2) AS acres
WHERE false;

CREATE OR REPLACE VIEW v_utilization AS
SELECT
    NULL::bigint AS machine_id,
    NULL::text AS asset_code,
    0::numeric(12,2) AS worked_hours,
    0::numeric(12,2) AS available_hours,
    0::numeric(6,2) AS utilization_pct
WHERE false;

CREATE OR REPLACE VIEW v_dues_by_village AS
SELECT
    NULL::bigint AS village_id,
    NULL::text AS village,
    0::numeric(12,2) AS bucket_0_30,
    0::numeric(12,2) AS bucket_31_60,
    0::numeric(12,2) AS bucket_60_plus,
    0::numeric(12,2) AS total
WHERE false;

CREATE OR REPLACE VIEW v_fuel_anomalies AS
SELECT
    NULL::bigint AS fuel_log_id,
    NULL::bigint AS machine_id,
    NULL::text AS asset_code,
    NULL::timestamptz AS filled_at,
    0::numeric(8,2) AS litres,
    0::numeric(10,2) AS hours_since_prev_fill,
    0::numeric(10,2) AS litres_per_hour,
    false AS flag_no_job,
    false AS flag_high_consumption
WHERE false;

CREATE OR REPLACE VIEW v_alerts AS
SELECT
    NULL::text AS kind,
    NULL::text AS severity,
    NULL::text AS entity,
    NULL::text AS entity_id,
    NULL::text AS message
WHERE false;
"""

DROP_VIEWS = """
DROP VIEW IF EXISTS v_alerts;
DROP VIEW IF EXISTS v_fuel_anomalies;
DROP VIEW IF EXISTS v_dues_by_village;
DROP VIEW IF EXISTS v_utilization;
DROP VIEW IF EXISTS v_implement_usage;
DROP VIEW IF EXISTS v_machine_pnl;
"""


class Migration(migrations.Migration):
    initial = True

    dependencies = [
        ("common", "0001_extensions"),
        ("billing", "0002_ledger_immutable_and_sequence"),
        ("catalog", "0001_initial"),
        ("operations", "0001_initial"),
        ("scheduling", "0001_initial"),
        ("tools", "0001_initial"),
        ("notifications", "0001_initial"),
    ]

    operations = [
        migrations.RunSQL(CREATE_VIEWS, DROP_VIEWS),
    ]
