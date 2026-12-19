# P0: Bootstrap (Person A, target ≤60 min, then PUSH)

**Goal:** a running skeleton where *every table, constraint, trigger and view exists*, so B, C, D can build in parallel.

## Tasks
1. **Repo**: pack files already in root. `git init` if needed; create `main`; `.gitignore` present. Add `docs/modules/` and `docs/PROGRESS.md`, `docs/DECISIONS.md`.
2. **Backend**: `backend/` Django 5.2 project `config` (settings `base/dev/test/prod`, env via `.env`, `DATABASE_URL`, TIME_ZONE Asia/Kolkata, USE_TZ). Install `requirements-dev.txt`. Apps from docs/02 under `backend/apps/` with the standard file layout.
3. **common**: `BtreeGistExtension` (first migration in `common`, make other apps depend on it), error handler (`docs/05` format), pagination, permissions (role + object-level), money helpers (`quantize_money`), `RequestIDMiddleware` + JSON logging with phone masking, audit helper `audit(actor, entity, id, action, before, after, reason)`.
4. **accounts**: custom `User` (phone login, Argon2), `AuditLog`, `AppSetting` with defaults seeded in a data migration (docs/03 §Config), JWT endpoints, `/auth/me`, `/health`.
5. **All models + migrations for all apps exactly per docs/03** including: the three `ExclusionConstraint`s on `Assignment`, `OperatorUnavailability` exclusion, partial unique `one_open_checkout_per_tool`, CHECKs (windows, areas, qty≥0, reasons ≥10 chars), `Job`/`Invoice` uniques, invoice number sequence, **ledger immutability trigger**, outbox partial index, and the reporting **SQL views** (stubs returning correct columns are fine now; C fills logic later). Verify with `psql \d+` that constraints exist; paste the output in your reply.
6. **Seed skeleton**: `manage.py seed_demo` creating reference data (villages, travel times, unit conversions, users, fleet, service types, tools) per docs/07; farmer/history seeding can be stubs. `demo_reset` command.
7. **Race test skeleton** `backend/scripts/race_test.py`: threads hitting a service function; initial T1/T2 tests written (they may xfail until scheduling service lands, but the DB-constraint half must pass now: direct inserts must be rejected by the DB).
8. **Quality**: ruff clean, pytest runs, `make check` works, pre-commit installed.
9. **OpenAPI**: drf-spectacular configured; `make api-types` target works (frontend dir may not exist yet; skip gracefully).
10. **Commit & push**: conventional commits (one per step), push `main`, tell the human to **add `temo-odoo` as collaborator** and to share the repo URL with the team. Write `docs/PROGRESS.md` listing each app's owner and next tasks.

## Acceptance
`docker compose up -d db && make migrate && make seed && make run` works from a clean clone; `pytest` green; DB rejects an overlapping assignment inserted via raw SQL; ledger UPDATE raises; `/api/v1/health` OK; login returns JWT for demo owner.
