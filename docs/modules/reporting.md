# reporting (owner: A for P0 stubs; C for view logic + dashboard API)

**Purpose**: owner dashboard and CSV exports computed from plain SQL views over the transactional tables (D13 — correctness over caching; no materialized views at this scale).
**Tables**: none. Migration `0001_initial_views` creates 6 SQL views with final columns, currently typed empty stubs (`WHERE false`) that C replaces in a new migration:
`v_machine_pnl(machine_id, asset_code, income, cost, profit)` · `v_implement_usage(machine_id, asset_code, jobs, hours, acres)` · `v_utilization(machine_id, asset_code, worked_hours, available_hours, utilization_pct)` · `v_dues_by_village(village_id, village, bucket_0_30, bucket_31_60, bucket_60_plus, total)` · `v_fuel_anomalies(fuel_log_id, machine_id, asset_code, filled_at, litres, hours_since_prev_fill, litres_per_hour, flag_no_job, flag_high_consumption)` · `v_alerts(kind, severity, entity, entity_id, message)`.
**Key functions (C)**: real view SQL; dashboard selector/API `GET /reports/dashboard?range=today|week|season`, `/reports/machines`, `/reports/dues`, `/reports/export?metric=&format=csv`; income attributed to the primary machine (tractor/combine), implements reported as usage only.
**Locking/constraints**: read-only views, no locks; each view replacement is an additive migration (`CREATE OR REPLACE VIEW`, drop in reverse).
**How to test**: `pytest apps/reporting/tests/test_views.py` (columns exactly as above, queryable, extensions installed); dashboard/ledger reconciliation tests land with C (T4/T12).
**Judge Q&A**
- *Why SQL views instead of Python aggregation?* One source of truth in the database, easy to `EXPLAIN ANALYZE` for judges, and reports can't drift from the ledger; 1,200 farmers is tiny for plain views (growth path: read replica / materialized later).
- *Where does income of a tractor+rotavator job go?* To the primary machine (tractor); the rotavator shows hours/acres/jobs in `v_implement_usage` — an explicit modelling decision (X10) so P&L isn't double counted.
- *How is utilisation defined?* Worked wall-clock hours ÷ available hours (workday length × days in range, excluding OUT_OF_SERVICE days); idle machines are listed explicitly, not hidden in an average.
