"""Real reporting SQL views (docs/03, docs/04 §4.11/§4.12).

The six documented views keep their P0 column shapes. Period-sensitive reports use the
extra daily views (`v_daily_machine_work`, `v_machine_pnl_daily`, `v_implement_usage_daily`)
so the dashboard can filter today / week / season without view parameters.
"""

from django.db import migrations

HELPER_VIEWS = [
    "v_daily_machine_work",
    "v_machine_pnl_daily",
    "v_implement_usage_daily",
]
DOC_VIEWS = [
    "v_machine_pnl",
    "v_implement_usage",
    "v_utilization",
    "v_dues_by_village",
    "v_fuel_anomalies",
    "v_alerts",
]

CREATE_VIEWS = """
DROP VIEW IF EXISTS v_alerts;
DROP VIEW IF EXISTS v_fuel_anomalies;
DROP VIEW IF EXISTS v_dues_by_village;
DROP VIEW IF EXISTS v_utilization;
DROP VIEW IF EXISTS v_implement_usage;
DROP VIEW IF EXISTS v_machine_pnl;
DROP VIEW IF EXISTS v_implement_usage_daily;
DROP VIEW IF EXISTS v_machine_pnl_daily;
DROP VIEW IF EXISTS v_daily_machine_work;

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

CREATE OR REPLACE VIEW v_machine_pnl_daily AS
WITH inc AS (
    SELECT
        a.machine_id,
        (j.started_at AT TIME ZONE 'Asia/Kolkata')::date AS day,
        SUM(i.total) AS income
    FROM billing_invoice i
    JOIN operations_job j ON j.id = i.job_id
    JOIN scheduling_assignment a ON a.id = j.assignment_id
    WHERE j.status IN ('CONFIRMED', 'BILLED')
      AND a.machine_id IS NOT NULL
    GROUP BY 1, 2
),
fuel AS (
    SELECT
        machine_id,
        (filled_at AT TIME ZONE 'Asia/Kolkata')::date AS day,
        SUM(cost) AS cost
    FROM operations_fuellog
    GROUP BY 1, 2
),
serv AS (
    SELECT machine_id, done_on AS day, SUM(cost) AS cost
    FROM maintenance_servicerecord
    GROUP BY 1, 2
),
parts AS (
    SELECT
        pu.machine_id,
        pu.used_on AS day,
        SUM(COALESCE(sp.unit_cost, 0)) AS cost
    FROM maintenance_partusage pu
    JOIN maintenance_sparepart sp ON sp.id = pu.part_id
    GROUP BY 1, 2
),
wages AS (
    SELECT
        a.machine_id,
        (j.started_at AT TIME ZONE 'Asia/Kolkata')::date AS day,
        SUM(ote.amount) AS cost
    FROM billing_operatortimeentry ote
    JOIN operations_job j ON j.id = ote.job_id
    JOIN scheduling_assignment a ON a.id = j.assignment_id
    WHERE a.machine_id IS NOT NULL
    GROUP BY 1, 2
),
emi AS (
    SELECT machine_id, SUM(emi_amount) / 30.0 AS cost
    FROM maintenance_loan
    GROUP BY machine_id
),
base AS (
    SELECT
        w.day,
        w.machine_id,
        w.asset_code,
        COALESCE(inc.income, 0) AS income,
        COALESCE(fuel.cost, 0) AS fuel_cost,
        COALESCE(serv.cost, 0) AS service_cost,
        COALESCE(parts.cost, 0) AS parts_cost,
        COALESCE(wages.cost, 0) AS wages_cost,
        COALESCE(e.cost, 0) AS emi_cost
    FROM v_daily_machine_work w
    LEFT JOIN inc ON inc.machine_id = w.machine_id AND inc.day = w.day
    LEFT JOIN fuel ON fuel.machine_id = w.machine_id AND fuel.day = w.day
    LEFT JOIN serv ON serv.machine_id = w.machine_id AND serv.day = w.day
    LEFT JOIN parts ON parts.machine_id = w.machine_id AND parts.day = w.day
    LEFT JOIN wages ON wages.machine_id = w.machine_id AND wages.day = w.day
    LEFT JOIN emi e ON e.machine_id = w.machine_id
)
SELECT
    day,
    machine_id,
    asset_code,
    income::numeric(12,2) AS income,
    fuel_cost::numeric(12,2) AS fuel_cost,
    service_cost::numeric(12,2) AS service_cost,
    parts_cost::numeric(12,2) AS parts_cost,
    wages_cost::numeric(12,2) AS wages_cost,
    emi_cost::numeric(12,2) AS emi_cost,
    (fuel_cost + service_cost + parts_cost + wages_cost + emi_cost)::numeric(12,2) AS cost,
    (income - (fuel_cost + service_cost + parts_cost + wages_cost + emi_cost))::numeric(12,2)
        AS profit
FROM base;

CREATE OR REPLACE VIEW v_implement_usage_daily AS
SELECT
    (j.started_at AT TIME ZONE 'Asia/Kolkata')::date AS day,
    a.implement_id AS machine_id,
    m.asset_code,
    COUNT(*)::bigint AS jobs,
    SUM(EXTRACT(EPOCH FROM (j.ended_at - j.started_at)) / 3600.0)::numeric(12,2) AS hours,
    SUM(COALESCE(j.final_area_acres, j.recorded_area_acres, 0))::numeric(12,2) AS acres
FROM operations_job j
JOIN scheduling_assignment a ON a.id = j.assignment_id
JOIN catalog_machine m ON m.id = a.implement_id
WHERE j.status IN ('CONFIRMED', 'BILLED')
  AND j.ended_at IS NOT NULL
GROUP BY 1, 2, 3;

CREATE OR REPLACE VIEW v_machine_pnl AS
SELECT
    machine_id,
    asset_code,
    SUM(income)::numeric(12,2) AS income,
    SUM(cost)::numeric(12,2) AS cost,
    SUM(profit)::numeric(12,2) AS profit
FROM v_machine_pnl_daily
GROUP BY machine_id, asset_code;

CREATE OR REPLACE VIEW v_implement_usage AS
SELECT
    m.id AS machine_id,
    m.asset_code,
    COALESCE(SUM(d.jobs), 0)::bigint AS jobs,
    COALESCE(SUM(d.hours), 0)::numeric(12,2) AS hours,
    COALESCE(SUM(d.acres), 0)::numeric(12,2) AS acres
FROM catalog_machine m
LEFT JOIN v_implement_usage_daily d ON d.machine_id = m.id
WHERE m.kind = 'IMPLEMENT'
GROUP BY m.id, m.asset_code;

CREATE OR REPLACE VIEW v_utilization AS
SELECT
    machine_id,
    asset_code,
    SUM(worked_hours)::numeric(12,2) AS worked_hours,
    SUM(available_hours)::numeric(12,2) AS available_hours,
    (CASE WHEN SUM(available_hours) > 0
          THEN ROUND(SUM(worked_hours) / SUM(available_hours) * 100, 2)
          ELSE 0 END)::numeric(6,2) AS utilization_pct
FROM v_daily_machine_work
GROUP BY machine_id, asset_code;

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

CREATE OR REPLACE VIEW v_fuel_anomalies AS
WITH ordered AS (
    SELECT
        fl.id AS fuel_log_id,
        fl.machine_id,
        m.asset_code,
        fl.filled_at,
        fl.litres,
        fl.job_id,
        fl.hour_meter_at_fill,
        LAG(fl.hour_meter_at_fill) OVER (
            PARTITION BY fl.machine_id ORDER BY fl.filled_at, fl.id
        ) AS prev_meter
    FROM operations_fuellog fl
    JOIN catalog_machine m ON m.id = fl.machine_id
),
calc AS (
    SELECT *, (hour_meter_at_fill - prev_meter) AS hrs FROM ordered
),
rates AS (
    SELECT
        *,
        CASE WHEN hrs IS NOT NULL AND hrs > 0 THEN ROUND(litres / hrs, 4) END AS lph
    FROM calc
),
med AS (
    SELECT machine_id, PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY lph) AS median_lph
    FROM rates
    WHERE lph IS NOT NULL
    GROUP BY machine_id
)
SELECT
    r.fuel_log_id,
    r.machine_id,
    r.asset_code,
    r.filled_at,
    r.litres::numeric(8,2) AS litres,
    r.hrs::numeric(10,2) AS hours_since_prev_fill,
    r.lph::numeric(10,2) AS litres_per_hour,
    (r.job_id IS NULL) AS flag_no_job,
    (r.lph IS NOT NULL AND m.median_lph IS NOT NULL AND r.lph > 1.5 * m.median_lph)
        AS flag_high_consumption
FROM rates r
LEFT JOIN med m ON m.machine_id = r.machine_id;

CREATE OR REPLACE VIEW v_alerts AS
WITH params AS (
    SELECT
        (SELECT (value #>> '{}')::numeric FROM accounts_appsetting
         WHERE key = 'SERVICE_DUE_SOON_HOURS') AS due_soon,
        (SELECT (value #>> '{}')::numeric FROM accounts_appsetting
         WHERE key = 'SERVICE_HARD_STOP_EXTRA_HOURS') AS hard_extra
),
svc AS (
    SELECT
        m.id,
        m.asset_code,
        m.engine_hours - m.last_service_hours AS hrs_since,
        m.service_interval_hours AS interval_h,
        CASE
            WHEN m.engine_hours - m.last_service_hours
                 >= m.service_interval_hours + p.hard_extra THEN 'HARD_STOP'
            WHEN m.engine_hours - m.last_service_hours >= m.service_interval_hours THEN 'OVERDUE'
            WHEN m.engine_hours - m.last_service_hours
                 >= m.service_interval_hours - p.due_soon THEN 'DUE_SOON'
        END AS level
    FROM catalog_machine m
    CROSS JOIN params p
    WHERE m.service_interval_hours IS NOT NULL
)
SELECT
    'SERVICE_' || s.level AS kind,
    CASE s.level WHEN 'HARD_STOP' THEN 'CRITICAL' WHEN 'OVERDUE' THEN 'HIGH'
        ELSE 'WARNING' END AS severity,
    'machine' AS entity,
    s.id::text AS entity_id,
    s.asset_code || ' service ' || s.level || ': ' || ROUND(s.hrs_since, 1)::text
        || ' h since service (interval ' || ROUND(s.interval_h, 0)::text || ' h)' AS message
FROM svc s
WHERE s.level IS NOT NULL
UNION ALL
SELECT
    'TOOL_OVERDUE' AS kind,
    'WARNING' AS severity,
    'tool_checkout' AS entity,
    tc.id::text AS entity_id,
    'Tool ' || t.asset_code || ' with ' || f.name || ' is overdue since '
        || TO_CHAR(tc.due_at AT TIME ZONE 'Asia/Kolkata', 'DD-MM-YYYY') AS message
FROM tools_toolcheckout tc
JOIN tools_toolitem t ON t.id = tc.tool_id
JOIN farmers_farmer f ON f.id = tc.farmer_id
WHERE tc.in_at IS NULL AND tc.due_at < NOW()
UNION ALL
SELECT
    'BREAKDOWN_OPEN' AS kind,
    'HIGH' AS severity,
    'breakdown' AS entity,
    b.id::text AS entity_id,
    m.asset_code || ' breakdown (' || b.status || '): '
        || LEFT(b.description, 80) AS message
FROM maintenance_breakdown b
JOIN catalog_machine m ON m.id = b.machine_id
WHERE b.status <> 'RESOLVED'
UNION ALL
SELECT
    'JOB_DISCREPANCY' AS kind,
    'WARNING' AS severity,
    'job' AS entity,
    j.id::text AS entity_id,
    'Job #' || j.id::text || ' flagged: recorded '
        || COALESCE(j.recorded_area_acres::text, '?') || ' ac vs claimed '
        || COALESCE(j.claimed_area_acres::text, '?') || ' ac' AS message
FROM operations_job j
WHERE j.discrepancy_flag = TRUE OR j.status = 'DISPUTED'
UNION ALL
SELECT
    'OUTBOX_DEAD' AS kind,
    'HIGH' AS severity,
    'outbox' AS entity,
    o.message_id::text AS entity_id,
    'Message ' || o.template_code || ' to ' || o.phone || ' failed after '
        || o.attempts::text || ' attempts' AS message
FROM notifications_outbox o
WHERE o.status = 'DEAD';
"""

DROP_VIEWS = """
DROP VIEW IF EXISTS v_alerts;
DROP VIEW IF EXISTS v_fuel_anomalies;
DROP VIEW IF EXISTS v_dues_by_village;
DROP VIEW IF EXISTS v_utilization;
DROP VIEW IF EXISTS v_implement_usage;
DROP VIEW IF EXISTS v_machine_pnl;
DROP VIEW IF EXISTS v_implement_usage_daily;
DROP VIEW IF EXISTS v_machine_pnl_daily;
DROP VIEW IF EXISTS v_daily_machine_work;
"""

STUB_VIEWS = """
CREATE OR REPLACE VIEW v_machine_pnl AS
SELECT NULL::bigint AS machine_id, NULL::text AS asset_code, 0::numeric(12,2) AS income,
       0::numeric(12,2) AS cost, 0::numeric(12,2) AS profit WHERE false;
CREATE OR REPLACE VIEW v_implement_usage AS
SELECT NULL::bigint AS machine_id, NULL::text AS asset_code, 0::bigint AS jobs,
       0::numeric(12,2) AS hours, 0::numeric(12,2) AS acres WHERE false;
CREATE OR REPLACE VIEW v_utilization AS
SELECT NULL::bigint AS machine_id, NULL::text AS asset_code, 0::numeric(12,2) AS worked_hours,
       0::numeric(12,2) AS available_hours, 0::numeric(6,2) AS utilization_pct WHERE false;
CREATE OR REPLACE VIEW v_dues_by_village AS
SELECT NULL::bigint AS village_id, NULL::text AS village, 0::numeric(12,2) AS bucket_0_30,
       0::numeric(12,2) AS bucket_31_60, 0::numeric(12,2) AS bucket_60_plus,
       0::numeric(12,2) AS total WHERE false;
CREATE OR REPLACE VIEW v_fuel_anomalies AS
SELECT NULL::bigint AS fuel_log_id, NULL::bigint AS machine_id, NULL::text AS asset_code,
       NULL::timestamptz AS filled_at, 0::numeric(8,2) AS litres,
       0::numeric(10,2) AS hours_since_prev_fill, 0::numeric(10,2) AS litres_per_hour,
       false AS flag_no_job, false AS flag_high_consumption WHERE false;
CREATE OR REPLACE VIEW v_alerts AS
SELECT NULL::text AS kind, NULL::text AS severity, NULL::text AS entity,
       NULL::text AS entity_id, NULL::text AS message WHERE false;
"""

REVERSE = DROP_VIEWS + STUB_VIEWS


class Migration(migrations.Migration):
    dependencies = [
        ("reporting", "0001_initial_views"),
        ("accounts", "0002_appsetting_defaults"),
        ("catalog", "0001_initial"),
        ("farmers", "0001_initial"),
        ("scheduling", "0002_booking_estimated_start"),
        ("operations", "0001_initial"),
        ("tools", "0001_initial"),
        ("maintenance", "0001_initial"),
        ("billing", "0002_ledger_immutable_and_sequence"),
        ("notifications", "0001_initial"),
    ]

    operations = [
        migrations.RunSQL(CREATE_VIEWS, REVERSE),
    ]
