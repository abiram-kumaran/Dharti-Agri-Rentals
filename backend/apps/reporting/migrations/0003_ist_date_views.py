"""Use IST (Asia/Kolkata) calendar date in reporting SQL views instead of UTC CURRENT_DATE."""

from django.db import migrations

IST_TODAY = "(NOW() AT TIME ZONE 'Asia/Kolkata')::date"

SQL_UP = f"""
CREATE OR REPLACE VIEW v_daily_machine_work AS
WITH bounds AS (
    SELECT LEAST(
        COALESCE(
            (SELECT MIN((started_at AT TIME ZONE 'Asia/Kolkata')::date) FROM operations_job),
            {IST_TODAY}
        ),
        {IST_TODAY} - 30
    ) AS start_day
),
days AS (
    SELECT gs::date AS day
    FROM generate_series((SELECT start_day FROM bounds), {IST_TODAY}, interval '1 day') AS gs
),
machines AS (
    SELECT id, asset_code, machine_type, status FROM catalog_machine
),
work AS (
    SELECT
        a.machine_id,
        (j.started_at AT TIME ZONE 'Asia/Kolkata')::date AS day,
        SUM(EXTRACT(EPOCH FROM (j.ended_at - j.started_at)) / 3600.0) AS worked_hours
    FROM operations_job j
    JOIN scheduling_assignment a ON a.id = j.assignment_id
    WHERE j.status IN ('CONFIRMED', 'BILLED')
      AND j.ended_at IS NOT NULL
      AND j.ended_at >= j.started_at
      AND a.machine_id IS NOT NULL
    GROUP BY 1, 2
),
breakdown_days AS (
    SELECT DISTINCT b.machine_id, d.day
    FROM maintenance_breakdown b
    CROSS JOIN LATERAL (
        SELECT gs::date AS day
        FROM generate_series(
            (b.reported_at AT TIME ZONE 'Asia/Kolkata')::date,
            COALESCE((b.resolved_at AT TIME ZONE 'Asia/Kolkata')::date, {IST_TODAY}),
            interval '1 day'
        ) AS gs
    ) d
    WHERE (b.reported_at AT TIME ZONE 'Asia/Kolkata')::date <= {IST_TODAY}
),
workday AS (
    SELECT EXTRACT(EPOCH FROM (
        (SELECT (value #>> '{{}}')::time FROM accounts_appsetting WHERE key = 'WORKDAY_END')
        - (SELECT (value #>> '{{}}')::time FROM accounts_appsetting WHERE key = 'WORKDAY_START')
    )) / 3600.0 AS hours
)
SELECT
    d.day,
    m.id AS machine_id,
    m.asset_code,
    COALESCE(w.worked_hours, 0)::numeric(12,2) AS worked_hours,
    (CASE WHEN bd.machine_id IS NOT NULL THEN 0.0 ELSE wd.hours END)::numeric(12,2)
        AS available_hours
FROM days d
CROSS JOIN machines m
CROSS JOIN workday wd
LEFT JOIN work w ON w.machine_id = m.id AND w.day = d.day
LEFT JOIN breakdown_days bd ON bd.machine_id = m.id AND bd.day = d.day
WHERE d.day <= {IST_TODAY};

CREATE OR REPLACE VIEW v_dues_by_village AS
WITH inv AS (
    SELECT
        f.village_id,
        v.name AS village,
        i.issue_date,
        (i.total - COALESCE(
            (SELECT SUM(p.amount) FROM billing_payment p WHERE p.invoice_id = i.id), 0
        )) AS outstanding
    FROM billing_invoice i
    JOIN farmers_farmer f ON f.id = i.farmer_id
    JOIN farmers_village v ON v.id = f.village_id
    WHERE i.status IN ('UNPAID', 'PARTIAL')
),
aged AS (
    SELECT
        village_id,
        village,
        outstanding,
        GREATEST({IST_TODAY} - issue_date, 0) AS age
    FROM inv
    WHERE outstanding > 0
)
SELECT
    village_id,
    village,
    COALESCE(SUM(CASE WHEN age <= 30 THEN outstanding ELSE 0 END), 0)::numeric(12,2)
        AS bucket_0_30,
    COALESCE(SUM(CASE WHEN age BETWEEN 31 AND 60 THEN outstanding ELSE 0 END), 0)::numeric(12,2)
        AS bucket_31_60,
    COALESCE(SUM(CASE WHEN age > 60 THEN outstanding ELSE 0 END), 0)::numeric(12,2)
        AS bucket_60_plus,
    COALESCE(SUM(outstanding), 0)::numeric(12,2) AS total
FROM aged
GROUP BY village_id, village;
"""

SQL_DOWN = """
CREATE OR REPLACE VIEW v_daily_machine_work AS
WITH bounds AS (
    SELECT LEAST(
        COALESCE(
            (SELECT MIN((started_at AT TIME ZONE 'Asia/Kolkata')::date) FROM operations_job),
            CURRENT_DATE
        ),
        CURRENT_DATE - 30
    ) AS start_day
),
days AS (
    SELECT gs::date AS day
    FROM generate_series((SELECT start_day FROM bounds), CURRENT_DATE, interval '1 day') AS gs
),
machines AS (
    SELECT id, asset_code, machine_type, status FROM catalog_machine
),
work AS (
    SELECT
        a.machine_id,
        (j.started_at AT TIME ZONE 'Asia/Kolkata')::date AS day,
        SUM(EXTRACT(EPOCH FROM (j.ended_at - j.started_at)) / 3600.0) AS worked_hours
    FROM operations_job j
    JOIN scheduling_assignment a ON a.id = j.assignment_id
    WHERE j.status IN ('CONFIRMED', 'BILLED')
      AND j.ended_at IS NOT NULL
      AND j.ended_at >= j.started_at
      AND a.machine_id IS NOT NULL
    GROUP BY 1, 2
),
breakdown_days AS (
    SELECT DISTINCT b.machine_id, d.day
    FROM maintenance_breakdown b
    CROSS JOIN LATERAL (
        SELECT gs::date AS day
        FROM generate_series(
            (b.reported_at AT TIME ZONE 'Asia/Kolkata')::date,
            COALESCE((b.resolved_at AT TIME ZONE 'Asia/Kolkata')::date, CURRENT_DATE),
            interval '1 day'
        ) AS gs
    ) d
    WHERE (b.reported_at AT TIME ZONE 'Asia/Kolkata')::date <= CURRENT_DATE
),
workday AS (
    SELECT EXTRACT(EPOCH FROM (
        (SELECT (value #>> '{}')::time FROM accounts_appsetting WHERE key = 'WORKDAY_END')
        - (SELECT (value #>> '{}')::time FROM accounts_appsetting WHERE key = 'WORKDAY_START')
    )) / 3600.0 AS hours
)
SELECT
    d.day,
    m.id AS machine_id,
    m.asset_code,
    COALESCE(w.worked_hours, 0)::numeric(12,2) AS worked_hours,
    (CASE WHEN bd.machine_id IS NOT NULL THEN 0.0 ELSE wd.hours END)::numeric(12,2)
        AS available_hours
FROM days d
CROSS JOIN machines m
CROSS JOIN workday wd
LEFT JOIN work w ON w.machine_id = m.id AND w.day = d.day
LEFT JOIN breakdown_days bd ON bd.machine_id = m.id AND bd.day = d.day
WHERE d.day <= CURRENT_DATE;

CREATE OR REPLACE VIEW v_dues_by_village AS
WITH inv AS (
    SELECT
        f.village_id,
        v.name AS village,
        i.issue_date,
        (i.total - COALESCE(
            (SELECT SUM(p.amount) FROM billing_payment p WHERE p.invoice_id = i.id), 0
        )) AS outstanding
    FROM billing_invoice i
    JOIN farmers_farmer f ON f.id = i.farmer_id
    JOIN farmers_village v ON v.id = f.village_id
    WHERE i.status IN ('UNPAID', 'PARTIAL')
),
aged AS (
    SELECT
        village_id,
        village,
        outstanding,
        GREATEST(CURRENT_DATE - issue_date, 0) AS age
    FROM inv
    WHERE outstanding > 0
)
SELECT
    village_id,
    village,
    COALESCE(SUM(CASE WHEN age <= 30 THEN outstanding ELSE 0 END), 0)::numeric(12,2)
        AS bucket_0_30,
    COALESCE(SUM(CASE WHEN age BETWEEN 31 AND 60 THEN outstanding ELSE 0 END), 0)::numeric(12,2)
        AS bucket_31_60,
    COALESCE(SUM(CASE WHEN age > 60 THEN outstanding ELSE 0 END), 0)::numeric(12,2)
        AS bucket_60_plus,
    COALESCE(SUM(outstanding), 0)::numeric(12,2) AS total
FROM aged
GROUP BY village_id, village;
"""


class Migration(migrations.Migration):
    dependencies = [
        ("reporting", "0002_real_views"),
    ]

    operations = [
        migrations.RunSQL(SQL_UP, SQL_DOWN),
    ]
