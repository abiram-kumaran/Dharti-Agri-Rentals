# PROGRESS (agents update after every task)

Last updated: 2026-12-19 (PC: billing engine + notifications worker done; reporting/seed next)

## Module owners
- **A (lead)**: `common`, `accounts`, `farmers`, `catalog`, `scheduling` (allocator, race test, group/weather/priority) · `reporting`
- **B**: `operations` (jobs), `tools`, `maintenance` · operator PWA API contract
- **C**: `billing`, `notifications` (+ `run_worker`), `reporting` views/logic, seed history
- **D**: all of `frontend/` (staff console, operator PWA/offline, public queue, i18n, design)

## Done (P0 bootstrap)
- Repo: `git init -b main`, `.gitignore`, `.env.example`, pre-commit hook installed (ruff).
- Backend: Django 5.2 project `config.settings.{base,dev,test,prod}`, `DATABASE_URL`, `TIME_ZONE=Asia/Kolkata`, `USE_TZ=True`, apps under `backend/apps/` with `models/services/selectors/validators/api/tests`.
- `common`: btree_gist + pg_trgm extension migration (every app `0001` depends on it), docs/05 error envelope (`common/errors.py`), pagination, role/object permissions, `quantize_money`, `RequestIDMiddleware` (`X-Request-ID`), JSON logging with phone masking (`98XXXXXX21`), `audit()` helper.
- `accounts`: custom `User` (phone login, Argon2), `AuditLog`, `AppSetting` + 25 defaults seeded in data migration (`0002`) and re-seeded on `post_migrate`, JWT login/refresh/me (login throttled 5/min), `GET /api/v1/health`, owner-only `/settings` and `/audit-log`.
- All tables + migrations per docs/03: 3 `EXCLUDE` constraints on `Assignment` (`no_machine_overlap`, `no_implement_overlap`, `no_operator_overlap`), `no_operator_unavailability_overlap`, `one_open_checkout_per_tool` partial unique, all CHECKs, `Job`/`Invoice` uniques, `invoice_no_seq`, `ledger_immutable` trigger, `outbox_pending_idx`, 6 reporting SQL views (typed empty stubs — C fills logic).
- Seed skeleton: `manage.py seed_demo [--small]` (reference data: 40 villages, 1,560 travel times, unit conversions, 13 users, 5 service types, 25 machines, 10 operators, 40 tools; deterministic `random.Random(2612)`), `manage.py demo_reset`.
- Race skeleton: `backend/scripts/race_test.py` (50 threads → `scheduling.confirm_assignment`, prints SKELETON until PA lands) + T1/T2 DB tests green, 3 service-level tests xfail.
- Quality: `make check` green (ruff + 96 tests: 93 passed, 3 xfailed); `make migrate|seed|race|api-types|reset` work from repo root using `backend/.venv`.

## Done (PA: farmers/catalog/scheduling core, branch `feat/scheduling-core`)
- **farmers**: `to_acres`/`convert` with village→district bigha factor precedence (unknown factor → field error), farmer CRUD + phone lookup + statement, field create with acres + entered value/unit/factor snapshot, villages list/PATCH bigha, `/units/convert`, groups + members + `PUT /groups/{id}/rates` (group rate stored via catalog service).
- **catalog**: service types list, machines CRUD/validation, operators CRUD/validation, operator unavailability (overlap → field error) with atomic `scheduling.replan_for_operator_leave` rerun; operator can add only own leave.
- **scheduling**: `create_intake`/`convert_intake`/`close_intake`, `create_booking`, `confirm_assignment` (ordered `FOR UPDATE` locks, rule checks, `IntegrityError`→`SlotTakenError`+alternatives), `cancel_assignment`, `cancel_booking`, `update_booking` (optimistic locking → 409 `VERSION_CONFLICT`), `availability` (free gaps + 3 alternatives), deterministic `run_allocator` (travel feasibility, tie-breaks, ETA), group fan-out `/bookings/group`, priority override (OWNER/MANAGER, reason ≥10, public `/queue/log`), weather hold + rerun (`RAIN_RESCHEDULED` Hindi outbox, keeps `queue_ts`), public `/queue` (no phone/full name).
- **Billing/notifications hooks**: `billing.selectors.resolve_rate` (group vs base single source; `catalog.selectors.resolve_rate` delegates) and Hindi templates/outbox helper (`BOOKING_CONFIRMED`, `BOOKING_WAITLISTED`, `RAIN_RESCHEDULED`) with placeholder validation.
- **Tests**: T1 50-thread race green (1 winner + 49 × `SLOT_TAKEN`, also `make race`), T2 conflict boundaries + service rules + manual assignment API, T5 seeded rain week (20 bookings vs 8 tractors/8 drills, 2 operators on leave, deterministic rerun, idempotent waitlist, ETA, rain hold + village scope), T11 field-level validation; farmers/catalog/scheduling API + permission tests. Suite: `make check` green (ruff + 179 tests; 2 pre-existing xpasses removed/covered, remaining xfail unrelated).
- **Performance**: allocator snapshots AppSetting once (`load_schedule_settings`); rain-week test dropped from ~62s to ~2s.
- **Docs/ops**: OpenAPI schema regenerates with 0 errors (`make api-types`), `docs/explain/{availability,queue}.{sql,txt}` captured, module docs for scheduling/farmers/catalog refreshed, migration `scheduling/0002_booking_estimated_start.py` applied.

## Done (PB: operations job state machine, branch `feat/operations-jobs`)
- **operations**: `start_job` / `record_idle` / `record_fuel` / `finish_job` / `request_otp` / `confirm_job` / `dispute_job` / `resolve_job`; all operator POSTs replay-safe (`client_uuid` for start/idle/fuel, natural idempotency for finish/confirm/resolve); photo validation (Pillow JPEG/PNG ≤5 MB, random filename); `meter_gap_flag` vs `METER_GAP_HOURS`; `discrepancy_flag` strictly > `DISCREPANCY_PCT`; OTP HMAC hash + TTL + Hindi `JOB_OTP`; one-transaction confirm (machine hours, `OperatorTimeEntry` 0.25 h rounding, `price_job`, invoice+lines, DUES ledger, `BILL` outbox, service-due snapshot, combine stubble follow-up, assignment DONE/booking COMPLETED/job BILLED); `STAFF_OVERRIDE` guard + reason; dispute/resolve with before/after audit; idle staff override audited.
- **APIs**: `/operators/me/assignments`, `/jobs` (+detail), `/jobs/start`, `/jobs/{id}/{idle,fuel,finish,request-otp,confirm,dispute,resolve}`, `/fuel-logs`; `/bookings/{id}/decline`; role/ownership checks (operator sees only own).
- **Dependencies**: `billing/services.py` (C contract stub: pricing, job/checkout invoices, deposit ledger, operator time, balances) + `notifications.enqueue`; PB templates `JOB_OTP`, `BILL`, `STUBBLE_ADVICE`, `BREAKDOWN_DELAY`, `MECHANIC_ALERT`, `TOOL_OVERDUE`; `scheduling.decline_booking`, `create_stubble_followup`, `requeue_machine_assignments`; `maintenance.selectors.due_status_for_machine`.
- **Tests**: `apps/operations/tests/test_t9_jobs.py` (17 tests: T9 state machine, boundary 15%, photos, OTP, override guard, dispute→resolve reprice + audit, combine stubble + decline, API flow/permissions). Full `make check` green (196 tests).

## Done (PB: tools, branch `feat/tools-checkout`)
- **tools**: `checkout_tool` (tool row lock, IN_STORE, overdue-open + unpaid-dues block with staff override/reason/audit, configured deposit + `DEPOSIT_RECEIVED` ledger), `return_tool` (ceil late days, booked rental days, late fee, damage GOOD/MINOR_WEAR/DAMAGED/LOST, single settlement invoice, `DEPOSIT`/`DEPOSIT_APPLIED`/`REFUNDED` ledger + payment, tool status IN_STORE/UNDER_REPAIR/RETIRED, idempotent return), `send_overdue_reminders` daily `TOOL_OVERDUE` dedupe, `overdue_board` selector.
- **APIs**: `GET /tools`, `POST /tools/{id}/checkout`, `POST /tool-checkouts/{id}/return`, `GET /tool-checkouts?overdue=true`, `GET /tool-checkouts/overdue`.
- **Tests**: `apps/tools/tests/test_t6_tools.py` (17 new + existing DB tests: concurrent checkout one winner, late-only, zero late at due time, damage<deposit partial + ledger net-zero, damage>deposit shortfall, lost replacement/retire, idempotent return, overdue + dues blocking and override, overdue board/reminder dedupe, API flow/permissions). `make check` green.

## Done (PB: maintenance, branch `feat/maintenance-breakdown`)
- **maintenance**: due-status selector (OK/DUE_SOON/OVERDUE/HARD_STOP with AppSetting thresholds, combine pre-season reminder, urgency ordering, allocator excludes hard-stopped); `record_service` (SCHEDULED advances `last_service_hours` monotonically, REPAIR does not); `report_breakdown` one tx (Breakdown OPEN or PART_WAITING at zero stock, machine OUT_OF_SERVICE, interrupted STARTED job cancelled through `operations.cancel_job_for_breakdown`, active assignments/booking re-queued through `scheduling.requeue_machine_assignments` keeping original `queue_ts`, allocator rerun, `MECHANIC_ALERT` + per-farmer `BREAKDOWN_DELAY` outbox); `resolve_breakdown` (machine AVAILABLE, allocator rerun, idempotent); `update_breakdown` PATCH flow; parts CRUD with unique `part_no`, low-stock filter, delete guard `PART_IN_USE`; `use_part` atomic conditional decrement (`INSUFFICIENT_STOCK`); P2 `subsidy-claims` (40% default computed) and `loans` list.
- **APIs**: `GET /maintenance/due`, `GET/POST /maintenance/service-records`, `GET/POST /breakdowns`, `GET/PATCH /breakdowns/{id}`, `GET/POST /parts`, `GET/PATCH/DELETE /parts/{id}`, `POST /parts/{id}/use`, `GET /parts/low-stock`, `GET/POST /subsidy-claims`, `GET /loans`; roles OWNER/MANAGER/MECHANIC.
- **Fuel**: `record_fuel` writes all fields consumed by `v_fuel_anomalies`; `operations.selectors.fuel_anomalies` reader ready for C's reporting view/endpoint.
- **Tests**: `apps/maintenance/tests/test_t7_maintenance.py` (13 new tests: threshold boundaries, hard-stop exclusion, service record updates, breakdown cancel/requeue/outbox/resolve/re-plan, PART_WAITING, API flows/permissions, parts CRUD + low stock, concurrent part use one winner + stock never negative, subsidy/loans, PB template placeholders) + existing DB constraint tests. Full `make check` green (222 tests).

## Done (PC: billing engine, branch `feat/billing-engine`)
- **billing services**: replaced PB stub with full `price_job` (HOUR rounding 0.25 + min 1 h via AppSetting, ACRE/final-area precedence, flat/day, idle billable overrides + ₹0 transparency line, ROUND_HALF_UP line rounding, group resolution with inclusive validity + latest `valid_from` precedence, total = Σ lines); `create_invoice_for_job` / `create_invoice_for_checkout` (DB `invoice_no_seq` `DAR-YYYY-NNNNNN`, due date = issue + `INVOICE_DUE_DAYS`, natural idempotency, DUES ledger row); `record_payment` (idempotent UUID key replay, invoice row lock `FOR UPDATE`, `0 < amount ≤ outstanding`, UPI reference required, `OVERPAYMENT` 422, Payment + DUES −amount ledger, status UNPAID→PARTIAL→PAID); ledger services (`record_ledger_entry`, reversing `record_ledger_adjustment` with reason≥10 + audit, balances) and `farmer_statement`; deposits (`record_deposit_received`, `apply_deposit_to_invoice`, DEPOSIT ledger nets zero); `record_operator_time`, `mark_operator_paid`; `send_invoice_reminder` + `run_invoice_reminder_scan` (levels 1/2/3 at due/+7/+21, `Reminder` UNIQUE + outbox dedupe `reminder:{invoice_pk}:{level}`); `REMINDER_1/2/3` Hindi templates added.
- **selectors**: `resolve_rate` (group vs base single source), invoice list/balance helpers with prefetch, `farmer_statement`, `receivables` aging buckets (0–30/31–60/60+) by village/farmer, `operator_pay`, reminder scan selector.
- **API (`/api/v1`)**: `GET /invoices`, `GET /invoices/{id}`, `POST /invoices/{id}/send-reminder`, `POST /payments`, `GET /receivables?group_by=`, `GET /operators/{id}/pay?period=`, `POST /operators/{id}/pay/mark-paid`; farmer invoice ownership isolation (T10), OWNER/MANAGER staff guards.
- **Tests**: `test_t3_pricing.py` (T3), `test_t4_ledger.py` (T4 ledger identity + immutable trigger + deposit lifecycle), `test_t8_payments.py` (T8 partial/overpay/idempotent retry + concurrent payment threads one winner + same-key concurrency), `test_billing_api.py` (API flow, role/ownership, receivables aging, reminder levels idempotency, operator pay). Full `make check` green (247 tests); `docs/modules/billing.md` written.

## Done (PC: notifications worker, branch `feat/notifications-worker`)
- **templates**: added `REMINDER_1/2/3` Hindi and full `TEMPLATES_EN` English fallback for all 12 codes (same placeholders); `render(code, context, lang="hi")` keeps strict unknown-code/missing-placeholder/no-leftover-brace validation in both languages.
- **worker**: `senders.py` pluggable `ConsoleSender` (default, masked-phone log, no network) + `get_sender()`; `worker.py` `process_outbox_batch/process_outbox` with `SELECT … FOR UPDATE SKIP LOCKED`, attempts + 1/5/30/30 min backoff → DEAD after 5, `run_hourly_scans` (service due `MECHANIC_ALERT` dedupe per machine/level/IST-day, `tools.send_overdue_reminders`, `billing.run_invoice_reminder_scan`); `run_worker` management command (`--once`, poll, batch, scan interval, heartbeat via `record_worker_heartbeat`).
- **services/selectors/API**: `mark_outbox_sent`, `retry_outbox` (audited, replay-safe), `list_outbox`/`get_outbox`, `build_wa_url`/`wa_url_for` (`wa.me/91…?text=`), `GET /outbox?status=&template_code=&phone=`, `POST /outbox/{id}/mark-sent`, `POST /outbox/{id}/retry` (OWNER/MANAGER).
- **Tests**: `apps/notifications/tests/test_t13_outbox_worker.py` (16 new: templates both languages, rollback leaves no row, dedupe replay, backoff→DEAD, success, ConsoleSender, 2-worker SKIP LOCKED disjoint delivery, failed→retry, hourly scans idempotent across all three kinds, `run_worker --once` + heartbeat, outbox API list/filter/mark-sent/retry/permissions, wa.me encoder). Full `make check` green (262 tests); `docs/modules/notifications.md` written.

## Done (PE Differentiators Phases 0–6, all behind default-OFF flags)
- **Phase 0**: Generated `docs/EXISTING_INVENTORY.md` (models, constraints, services, API map, frontend routes, Dexie schema, PROTECTED LIST); created `backend/scripts/smoke.py` + `make smoke` (rolled-back golden flow check). Baseline: 277 backend tests green, frontend `tsc --noEmit` green, smoke 6/6 green.
- **Phase 1**: Added 5 default-OFF flags (`FEATURE_CAPACITY_PLANNER`, `FEATURE_FAIRNESS_LEDGER`, `FEATURE_REPLAN`, `FEATURE_AREA_LEDGER`, `FEATURE_ODOO_EXPORT`), `GET /api/v1/features`, `frontend/src/lib/flags.ts`, `.env.example` docs, `auditlog_immutable` DB trigger (`accounts.0003`), and 3 draft Hindi/EN templates (`QUEUE_POSITION`, `REPLAN_APPLIED`, `AREA_DISPUTE`).
- **Phase 2 (F3 Season Capacity Planner)**: Dedicated `apps.planning` app with `OperationWindow` (seeded placeholder windows), SQL view `v_weekly_operation_demand`, read-only `weekly_capacity_plan` + `village_batching_suggestions`, APIs `/api/v1/planning/{capacity,batching,operation-windows}`, frontend `/app/planner`.
- **Phase 3 (F2 Fairness Ledger)**: `scheduling.QueueOverride`, `scheduling/fairness.py` reusing `selectors.queue` & `set_priority`, deduped `QUEUE_POSITION` notices, APIs `/api/v1/fairness/{queue-board,overrides,notify-positions,bookings/<id>/override}`, frontend `/app/fairness`.
- **Phase 4 (F5 Re-plan)**: `Disruption` & `ReplanProposal` models, `planning/replan.py` dry-run `propose()` (using `PlanContext` + `candidate_slots`) and all-or-nothing `apply()` (using `cancel_assignment(rerun=False)` + `confirm_assignment`), APIs `/api/v1/planning/replan/{propose,proposals,proposals/<id>/apply}`, frontend `/app/replan`.
- **Phase 5 (F1 Area Ledger)**: Additive nullable columns on `operations_job` (`operations.0002`), `operations/area_ledger.py` tolerance evaluator (village bigha factor + inclusive ±tolerance), dispute hold on `confirm_job` when flag ON, `GET /api/v1/area-ledger/disputes`, frontend `/app/area-ledger`. (Browser GPS path capture deferred.)
- **Phase 6 (F4 Odoo Export)**: Read-only CSV exports at `/api/v1/export/odoo/{contacts,invoices}` (unverified against live Odoo, header flagged), frontend `/app/odoo-export`.

## In progress / Next
- **A (PA)**: finish PA slice commits/push on `feat/scheduling-core`; then reporting module wiring with C.
- **B (PB)**: all PB backend slices done on `feat/operations-jobs` → `feat/tools-checkout` → `feat/maintenance-breakdown`; wire C's real billing/notifications services when merged and keep `v_fuel_anomalies` in sync with C's reporting view.
- **C (PC)**: billing + notifications worker done (`feat/billing-engine`, `feat/notifications-worker`); next `feat/reporting-seed` (real SQL views, reports APIs, seed farmers/history/scenarios).
- **D (PD)**: frontend scaffold (Vite+React+TS+Tailwind+shadcn), login, layout, api client from `make api-types`, operator PWA + Dexie offline queue.
- **Everyone**: create `feat/<module>-<what>` branch off `main`, PR with review, ≥10 commits each.
- **Human**: add GitHub remote, push `main`, add `temo-odoo` as collaborator, share repo URL with team.

## Blocked
- **Human action**: add GitHub user `temo-odoo` (Tejas Modi, evaluator) as a collaborator on `https://github.com/abiram-kumaran/Dharti-Agri-Rentals`, and share the repo URL with the team.
- **Git identity**: none was configured on this machine; repo-local identity set to `Abiram Kumaran <abiram.kumaran@users.noreply.github.com>` (change with `git config user.name/email` if needed; history not rewritten).

## Pushed
- `main` pushed to `origin` = `https://github.com/abiram-kumaran/Dharti-Agri-Rentals.git` (P0 bootstrap commits).

## Known gaps / notes
- Seed P0 has **no farmers/groups/history/scenarios** yet (delegated: PA for farmers/groups, PC for history/scenarios). `--small` currently produces the same reference data.
- `run_worker` command not created yet (C owns); `/health` reports `worker_last_seen: null` until it checks in.
- Reporting views return correct columns but always 0 rows (stubs).
- PA APIs are wired and smoke-tested; frontend types still need regeneration after `make api-types` once `frontend/` exists (OpenAPI schema itself now generates with 0 errors).
- Stubble follow-up after COMBINE confirmation is implemented (`scheduling.create_stubble_followup` + `POST /bookings/{id}/decline`); STRAW_REAPER scheduling maps machine type REAPER → STRAW_REAPER via `IMPLEMENT_MACHINE_TYPE`.
- PB branches `feat/operations-jobs`, `feat/tools-checkout`, `feat/maintenance-breakdown` are pushed to origin (stacked in that order; each contains its own slice commit).
- Billing `resolve_rate` currently computes base/group rate only; invoice/GST-free bill lines are C's billing slice.
- Local environment note: machine had only Python 3.9, no brew/psql; Python 3.12 installed via `uv` into `backend/.venv` (uv at `~/Library/Python/3.9/bin/uv`). `make` auto-detects `backend/.venv`.
- `python manage.py admin` superuser not seeded; use demo owner `9876500001` / `demo1234`.
