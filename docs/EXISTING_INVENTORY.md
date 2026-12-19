# EXISTING_INVENTORY.md — Dharti Agri Rentals Baseline

Generated in **PE Phase 0** (read-only discovery) on 2026-12-20 02:06 IST.
Branch at snapshot: `qa-autofix` @ `eb525a0`.

> Unrelated uncommitted changes present at snapshot (not touched except fixing an accidental
> leading-indent syntax error on line 1 of `backend/config/settings/base.py`):
> `backend/config/settings/base.py`, `prompts/PD_frontend.md`, `qa/DEMO_SCRIPT.md`, `UI reference/`.

---

## 1. PROTECTED LIST (DO NOT break, rename, drop, or repurpose)

1. **Booking conflict rejection (DB-enforced)**:
   - `scheduling_assignment` GiST `EXCLUDE` constraints: `no_machine_overlap`, `no_implement_overlap`, `no_operator_overlap` on `(resource =, blocked_period &&)` for `status IN ('HELD','CONFIRMED','IN_PROGRESS')`.
   - `scheduling_assignment` CHECKs: `assignment_blocked_contains_work`, `assignment_machine_distinct_from_implement`.
   - `catalog_operatorunavailability` GiST `EXCLUDE`: `no_operator_unavailability_overlap`.
   - Single write gate: `apps.scheduling.services.confirm_assignment` (ordered `SELECT ... FOR UPDATE`, `IntegrityError` → 409 `SLOT_TAKEN` + ≤3 alternatives).
   - Reserved statuses `HELD` / `EXPIRED` stay unused.
2. **Queue order & fairness**:
   - Waiting/queue order: `(priority_tier, queue_ts, field__village__name, token_no)`.
   - Single source: `apps.scheduling.selectors.queue` and `waitlist_position`.
   - Group parent container bookings excluded from queue (`child_count=0`).
   - Public `/api/v1/queue` and `/api/v1/queue/log` expose NO phone or full name.
3. **Job completion → bill → ledger → outbox (single atomic transaction)**:
   - `operations.services.confirm_job` / `resolve_job` → `_finalize_confirmation`: updates primary `Machine.engine_hours`, writes `OperatorTimeEntry`, calls `billing.services.create_invoice_for_job`, queues `BILL` outbox, triggers combine stubble follow-up (`scheduling.create_stubble_followup`), sets assignment `DONE`, booking `COMPLETED`, job `BILLED`.
   - One invoice per job (`Invoice.job` OneToOne) and per checkout (`Invoice.checkout` OneToOne).
   - Invoice numbering via DB sequence `invoice_no_seq` (`DAR-YYYY-NNNNNN`).
   - Replay-safe operator POSTs via `client_uuid` (start/idle/fuel) and natural idempotency (finish/confirm/resolve).
4. **Ledger semantics (append-only)**:
   - Two accounts only: `DUES` (+ farmer owes) and `DEPOSIT` (+ we hold for farmer).
   - PostgreSQL trigger `ledger_immutable` on `billing_ledgerentry` blocks `UPDATE` and `DELETE`.
   - Corrections are reversing `ADJUSTMENT` inserts via `billing.services.record_ledger_adjustment`.
   - `billing.services.record_payment` locks invoice `FOR UPDATE`, enforces `idempotency_key` UUID replay, rejects `OVERPAYMENT` (422) and `method=DEPOSIT`.
   - No GST line on agricultural hire (SAC 9986 exempt).
5. **Bigha conversion per village**:
   - `farmers.services.resolve_factor` / `convert` / `to_acres`: village `bigha_acres` overrides district `UnitConversion`.
   - Fields store `area_acres` plus entered audit fields (`entered_value`, `entered_unit`, `factor_used`).
6. **Service hard-stop (+100 h)**:
   - `SERVICE_HARD_STOP_EXTRA_HOURS` default `100` (so the 80 h-overdue demo combine still runs).
   - `maintenance.selectors.due_status_for_machine` + `scheduling.allocator.machine_hard_stopped`.
7. **Income attributed to primary machine**:
   - Reporting SQL views attribute revenue to the primary machine (tractor or combine), implements shown as usage.
8. **Tool checkout integrity**:
   - Partial unique `one_open_checkout_per_tool` (`in_at IS NULL`).
   - Deposit held via `AppSetting.TOOL_DEPOSIT` (`DEPOSIT_RECEIVED` ledger); return settles single invoice idempotently.
9. **Outbox & worker**:
   - `notifications.services.enqueue` runs inside business tx (rollback leaves no row); `dedupe_key` UNIQUE.
   - `notifications.worker.process_outbox_batch` claims via `SELECT ... FOR UPDATE SKIP LOCKED`.
   - Existing 12 template codes and Hindi/English placeholders remain intact.
10. **Existing API contracts, frontend routes, and Dexie schema `dharti-op` v1**:
    - Existing request payloads accepted unchanged (old clients & offline queue keep working).

---

## 2. Database Models & Key Constraints

| App | Table | Key Columns & DB Constraints |
|---|---|---|
| `accounts` | `accounts_user` | `phone` UNIQUE (`^[6-9][0-9]{9}$`), `role` CHECK, `name` min 2 chars, Argon2 password |
| `accounts` | `accounts_auditlog` | `actor`, `entity`, `entity_id`, `action`, `before`/`after` JSON, `reason`, `request_id`, `at` (no DB immutability trigger yet) |
| `accounts` | `accounts_appsetting` | PK `key`, `value` JSON, `description`; 25 default keys seeded in `accounts.0002` + `post_migrate` |
| `farmers` | `farmers_village` | UNIQUE `(name, district)`, CHECK `bigha_acres > 0 OR NULL` |
| `farmers` | `farmers_traveltime` | UNIQUE `(from_village, to_village)`, CHECK `from != to` |
| `farmers` | `farmers_unitconversion` | UNIQUE `(district, from_unit)`, CHECK `acres_per_unit > 0` |
| `farmers` | `farmers_farmer` | `phone` UNIQUE, `village` FK PROTECT, `language` default `hi` |
| `farmers` | `farmers_field` | UNIQUE `(farmer, label)`, CHECK `0 < area_acres <= 500`, audit snapshot cols |
| `farmers` | `farmers_farmergroup`, `farmers_groupmember` | UNIQUE `(group, farmer)` |
| `farmers` | `farmers_farmerconsent` | purpose, text_version, method, given_at |
| `catalog` | `catalog_servicetype` | `code` UNIQUE, CHECK `base_rate >= 0`, `est_acres_per_hour > 0 OR NULL` |
| `catalog` | `catalog_grouprate` | UNIQUE `(group, service_type, valid_from)`, CHECK `valid_to >= valid_from OR NULL` |
| `catalog` | `catalog_machine` | `asset_code` UNIQUE, `kind`, `machine_type`, `status`, `engine_hours`, `service_interval_hours`, `last_service_hours` |
| `catalog` | `catalog_operator` | `user` OneToOne, `hourly_wage >= 0`, `home_village`, `is_active` |
| `catalog` | `catalog_operatorunavailability` | **EXCLUDE `no_operator_unavailability_overlap`** |
| `scheduling` | `scheduling_booking` | PK `token_no` (BigAutoField), CHECK `window_end > window_start`, `priority_tier IN 1..3`, `est_acres > 0`, `est_hours > 0`, `queue_ts`, `estimated_start`, `version` |
| `scheduling` | `scheduling_intakerequest` | CHECK 10-digit phone, `channel`, `status`, optional `booking` FK |
| `scheduling` | `scheduling_priorityoverride` | CHECK `reason` min 10 non-whitespace, `from_tier != to_tier`, `from/to IN 1..3` |
| `scheduling` | `scheduling_assignment` | **EXCLUDE `no_machine_overlap`, `no_implement_overlap`, `no_operator_overlap`**, CHECK `blocked_period @> work_period`, `machine IS DISTINCT FROM implement` |
| `operations` | `operations_job` | OneToOne `assignment`, `client_uuid` UNIQUE, CHECK `end_hour_meter >= start_hour_meter`, `ended_at >= started_at`, `recorded_area_acres > 0`, `final_area_acres > 0`; already has `claimed_area_acres`, `recorded_area_acres`, `final_area_acres`, `area_method`, `discrepancy_flag`, `meter_gap_flag` |
| `operations` | `operations_idleevent` | `client_uuid` UNIQUE, CHECK `minutes > 0`, nullable `billable` |
| `operations` | `operations_fuellog` | `client_uuid` UNIQUE (nullable), CHECK `litres > 0`, `cost >= 0`, `hour_meter_at_fill >= 0` |
| `tools` | `tools_toolitem` | `asset_code` UNIQUE, `deposit >= 0`, `replacement_value >= 0 OR NULL` |
| `tools` | `tools_toolcheckout` | **Partial UNIQUE `one_open_checkout_per_tool`** (`in_at IS NULL`), CHECK `due_at > out_at`, `in_at >= out_at OR NULL` |
| `maintenance` | `maintenance_servicerecord` | `kind` (SCHEDULED/REPAIR), `done_at_hours >= 0`, `cost >= 0` |
| `maintenance` | `maintenance_breakdown` | `machine`, optional `job`, `required_part`, `status`, `reported_at`, `resolved_at` |
| `maintenance` | `maintenance_sparepart` | `part_no` UNIQUE, CHECK `qty_on_hand >= 0`, `reorder_level >= 0` |
| `maintenance` | `maintenance_partusage` | CHECK `qty > 0` |
| `maintenance` | `maintenance_subsidyclaim` | CHECK `percent 0..100`, `eligible_cost >= 0`, `claim_amount >= 0` |
| `maintenance` | `maintenance_loan` | CHECK `emi_amount >= 0`, `due_day 1..28` |
| `maintenance` | `maintenance_checklistrun` | UNIQUE `(machine, run_date)` |
| `billing` | `billing_invoice` | `invoice_no` UNIQUE (`DAR-YYYY-NNNNNN`), OneToOne `job`, OneToOne `checkout`, CHECK `job IS NOT NULL OR checkout IS NOT NULL`, `total >= 0` |
| `billing` | `billing_invoiceline` | CHECK `quantity/rate/amount >= 0`, units HOUR/ACRE/DAY/FLAT |
| `billing` | `billing_payment` | `idempotency_key` UNIQUE, CHECK `amount > 0` |
| `billing` | `billing_ledgerentry` | **TRIGGER `ledger_immutable`** blocks UPDATE/DELETE; accounts `DUES`/`DEPOSIT` |
| `billing` | `billing_reminder` | UNIQUE `(invoice, level)`, CHECK `level IN 1..3` |
| `billing` | `billing_operatortimeentry` | OneToOne `job`, `pay_period` regex `YYYY-MM` |
| `billing` | `billing_expense` | CHECK `amount >= 0` |
| `notifications` | `notifications_outbox` | PK `message_id`, `dedupe_key` UNIQUE, `outbox_pending_idx` partial index |
| `reporting` | SQL Views (`0002`, `0003`) | `v_daily_machine_work`, `v_machine_pnl`, `v_implement_usage`, `v_utilization`, `v_dues_by_village`, `v_fuel_anomalies`, `v_alerts` (IST date aware) |

---

## 3. Core Services & Selectors to Reuse

- **Availability / Allocator** (`apps/scheduling/allocator.py`): `load_schedule_settings`, `workday_bounds`, `buffer_minutes`, `service_requirements`, `machine_hard_stopped`, `TravelLookup`, `PlanContext`, `candidate_bundles`, `candidate_slots`, `slot_alternatives`, `availability_bundles`.
- **Queue & Scheduling** (`apps/scheduling/selectors.py`, `services.py`): `queue`, `waitlist_position`, `queue_log`, `schedule_board`, `confirm_assignment`, `create_booking`, `update_booking`, `cancel_assignment`, `cancel_booking`, `set_priority`, `apply_weather_hold`, `requeue_machine_assignments`, `run_allocator`, `availability`.
- **Operations** (`apps/operations/services.py`, `selectors.py`): `start_job`, `record_idle`, `record_fuel`, `finish_job`, `request_otp`, `confirm_job`, `dispute_job`, `resolve_job`, `cancel_job_for_breakdown`.
- **Billing & Ledger** (`apps/billing/services.py`, `selectors.py`): `resolve_rate`, `price_job`, `create_invoice_for_job`, `create_invoice_for_checkout`, `record_payment`, `record_ledger_entry`, `record_ledger_adjustment`, `farmer_balance`, `farmer_dues_balance`, `farmer_deposit_balance`, `apply_deposit_to_invoice`, `record_operator_time`, `send_invoice_reminder`, `run_invoice_reminder_scan`.
- **Maintenance** (`apps/maintenance/selectors.py`, `services.py`): `due_status_for_machine`, `list_due_machines`, `record_service`, `report_breakdown`, `resolve_breakdown`, `update_breakdown`, `use_part`.
- **Tools** (`apps/tools/services.py`, `selectors.py`): `checkout_tool`, `return_tool`, `send_overdue_reminders`, `overdue_board`.
- **Farmers** (`apps/farmers/services.py`): `resolve_factor`, `convert`, `to_acres`, `create_field`, `update_village_bigha`.
- **Notifications** (`apps/notifications/services.py`, `templates.py`, `worker.py`): `enqueue`, `queue_message`, `mark_outbox_sent`, `retry_outbox`, `render`, `process_outbox_batch`, `run_hourly_scans`.
- **Audit** (`apps/common/audit.py`): `audit(actor, entity, entity_id, action, before, after, reason, request_id)` → writes `accounts_auditlog`.

---

## 4. Existing API Endpoints (`/api/v1/`)

- **accounts**: `health`, `auth/login`, `auth/refresh`, `auth/me`, `settings`, `audit-log`.
- **farmers**: `farmers`, `farmers/lookup`, `farmers/<id>`, `farmers/<id>/fields`, `farmers/<id>/statement`, `villages`, `villages/<id>`, `units/convert`, `groups`, `groups/<id>/members`, `groups/<id>/rates`.
- **catalog**: `service-types`, `machines`, `machines/<id>`, `operators`, `operators/<id>`, `operators/<id>/unavailability`.
- **scheduling**: `intake`, `intake/<id>/convert`, `intake/<id>/close`, `bookings`, `bookings/group`, `bookings/<id>`, `bookings/<id>/cancel`, `bookings/<id>/decline`, `bookings/<id>/priority`, `queue`, `queue/log`, `schedule`, `availability`, `assignments`, `assignments/<id>/cancel`, `scheduling/weather-holds`, `scheduling/rerun`.
- **operations**: `operators/me/assignments`, `jobs`, `jobs/start`, `jobs/<id>`, `jobs/<id>/{idle,fuel,finish,request-otp,confirm,dispute,resolve}`, `fuel-logs`.
- **tools**: `tools`, `tools/<id>/checkout`, `tool-checkouts`, `tool-checkouts/overdue`, `tool-checkouts/<id>/return`.
- **maintenance**: `maintenance/due`, `maintenance/service-records`, `breakdowns`, `breakdowns/<id>`, `parts`, `parts/low-stock`, `parts/<id>`, `parts/<id>/use`, `subsidy-claims`, `loans`.
- **billing**: `invoices`, `invoices/<id>`, `invoices/<id>/send-reminder`, `payments`, `receivables`, `operators/<id>/pay`, `operators/<id>/pay/mark-paid`.
- **notifications**: `outbox`, `outbox/<id>/mark-sent`, `outbox/<id>/retry`.
- **reporting**: `reports/dashboard`, `reports/machines`, `reports/dues`, `reports/export`, `reports/fuel-anomalies`, `reports/alerts`.
- **schema**: `schema/`, `docs/`.

---

## 5. Frontend Routes, Shared Components & Dexie Schema

- **Routes** (`frontend/src/App.tsx`):
  - Public: `/login`, `/queue`
  - Staff (`/app`, OWNER/MANAGER/MECHANIC per role guard): `/` (`DashboardPage`), `intake`, `bookings`, `bookings/new`, `schedule`, `farmers`, `fleet`, `fuel`, `jobs`, `tools`, `maintenance`, `billing`, `messages`, `settings`
  - Operator (`/op`): `OperatorDashboardPage`
- **Shared components**: `components/navigation/StaffNavigation.tsx`, `components/ui/DataUI.tsx`, `layouts/{StaffLayout,OperatorLayout,PublicLayout}.tsx`, `lib/{api-client,auth-context,error-mapper,i18n,query-client}.ts`.
- **Dexie offline schema** (`frontend/src/offline/db.ts`, DB name `dharti-op`, version `1`):
  - `assignments`: `id, cached_at`
  - `actions`: `client_uuid, status, client_recorded_at` (`type: 'START' | 'IDLE' | 'FUEL' | 'FINISH' | 'CONFIRM' | 'DISPUTE'`, `url`, `payload`, `client_recorded_at`, `status`, `attempts`, `error?`).
- **Settings & feature flags**:
  - `DEMO_MODE` (env), `SMS_SENDER` (`console`). No `FEATURE_*` flags yet (to be added in Phase 1, default OFF).
- **Existing `AppSetting` keys (25)**:
  `HANDLING_BUFFER_MIN`, `WORKDAY_START`, `WORKDAY_END`, `MAX_JOB_HOURS`, `MAX_BOOKING_HOURS`, `MIN_BILLABLE_HOURS`, `HOUR_ROUNDING`, `DISCREPANCY_PCT`, `GPS_TOLERANCE_PCT`, `METER_GAP_HOURS`, `SERVICE_DUE_SOON_HOURS`, `SERVICE_HARD_STOP_EXTRA_HOURS`, `TOOL_DEPOSIT`, `TOOL_DAILY_RATE`, `TOOL_LATE_FEE_PER_DAY`, `TOOL_MAX_UNPAID`, `TOOL_REPLACEMENT_VALUE`, `REMINDER_DAYS`, `INVOICE_DUE_DAYS`, `OTP_TTL_MIN`, `TRAVEL_SPEED_KMPH`, `TRAVEL_PAD_MIN`, `REAPER_FOLLOWUP_DAYS`, `DASHBOARD_SEASON_START`, `ROUNDING`.

---

## 6. Test Suite Map

- `apps/accounts/tests/test_accounts.py`
- `apps/billing/tests/{test_billing_api,test_billing_db,test_t3_pricing,test_t4_ledger,test_t8_payments}.py`
- `apps/catalog/tests/test_catalog_api.py`
- `apps/common/tests/test_common.py`
- `apps/farmers/tests/{test_farmers_api,test_farmers_db}.py`
- `apps/maintenance/tests/{test_maintenance_db,test_t7_maintenance}.py`
- `apps/notifications/tests/{test_outbox_db,test_t13_outbox_worker}.py`
- `apps/operations/tests/test_t9_jobs.py`
- `apps/reporting/tests/{test_reporting,test_views}.py`
- `apps/scheduling/tests/{test_api_and_t11,test_db_constraints,test_t2_conflicts,test_t5_allocator}.py`
- `apps/tools/tests/{test_t6_tools,test_tools_db}.py`
- `backend/tests/test_seed.py`
- Frontend: `frontend/src/lib/__tests__/error-mapper.test.ts` (`tsc --noEmit` green; `vitest` requires `jsdom` package).

---

## 7. Baseline Verification Results (2026-12-20 02:07 IST)

- **Backend pytest** (`backend/.venv/bin/python -m pytest -q`): **277 passed, 0 failed** in 25s.
- **Migrations** (`makemigrations --check --dry-run`): **No changes detected**.
- **Frontend typecheck** (`cd frontend && npm run typecheck`): **passed (0 errors)**.
- **Frontend unit tests** (`npm run test`): blocked — missing dev dependency `jsdom` (pre-existing).
- **Smoke test** (`make smoke` → `backend/scripts/smoke.py`): **ALL 6 GOLDEN FLOWS PASSED** (rolled back cleanly):
  - `create_booking`: OK
  - `confirm_assignment`: OK
  - `conflict_rejected`: OK (`SlotTakenError` raised)
  - `queue_order`: OK (exact `(priority_tier, queue_ts, village, token_no)` order)
  - `job_to_bill_ledger_outbox`: OK (invoice `DAR-YYYY-NNNNNN`, ₹2000.00, `DUES` +2000.00, `BILL` outbox created, `engine_hours` updated)
  - `ledger_immutable`: OK (`UPDATE` blocked by PostgreSQL trigger)
