# PROGRESS (agents update after every task)

Last updated: 2026-12-19 (P0 bootstrap)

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

## In progress / Next
- **A (PA)**: `farmers` services (lookup, field create with bigha factor resolution), `scheduling` (booking create, allocator, manual assign, group fan-out, queue + priority override, leave + weather hold), replace xfail T1/T2, replace `scheduling/services.py` stub, `docs/modules` update for farmers/catalog/scheduling.
- **B (PB)**: `operations` job state machine (start/idle/fuel/finish/confirm/dispute/resolve) with `client_uuid` idempotency, `tools` checkout/return settlement, `maintenance` due/breakdown/parts.
- **C (PC)**: `billing` pricing/invoice/payment/ledger services, `notifications` templates + outbox + `run_worker`, reporting views real SQL + dashboard/CSV, seed farmers/history/scenarios.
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
- `scheduling.confirm_assignment` raises `NotImplementedError` (contract documented in `apps/scheduling/services.py`).
- `scheduling/farmers/...` APIs (farmer lookup, bookings, queue, schedule…) not wired yet — PA.
- Local environment note: machine had only Python 3.9, no brew/psql; Python 3.12 installed via `uv` into `backend/.venv` (uv at `~/Library/Python/3.9/bin/uv`). `make` auto-detects `backend/.venv`.
- `python manage.py admin` superuser not seeded; use demo owner `9876500001` / `demo1234`.
