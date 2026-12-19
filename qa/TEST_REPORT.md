# Dharti Agri Rentals — Final QA Test Report

**Completed:** 2026-12-19 IST  
**Branch:** `qa-autofix`  
**DB Backup:** `qa/backups/dharti_initial.sql` (196 KB, PostgreSQL 16.16)  
**Test Suite:** 277 backend tests passing · 50-thread race test passing (`1 winner / 49 SLOT_TAKEN / 0 errors`) · Ruff clean · Frontend `typecheck` + `lint` + `build` clean · 2 consecutive E2E browser + security demo passes clean.

## Summary of Bugs Found & Fixed (27 total)
- **Blocker (3 fixed):**
  - `BUG-007`: Demo operator phone `9876500004` didn't exist in DB (seeded operators are `9876500101`–`9876500110`).
  - `BUG-013`: Django backend wasn't running on `:8000` when login was tested.
  - `BUG-020`: `GET /api/v1/operators/me/assignments` crashed 500 (`work_period__upper__gte`).
  - `BUG-026`: Vite served stale emitted `.js` files from `frontend/src/` because `tsconfig.json` lacked `"noEmit": true`.
- **High (12 fixed):** CSV export 404 (`URL_FORMAT_OVERRIDE`), login error swallowing + form wipe, unverified `localStorage` session, missing 401 refresh interceptor, missing 403 cross-role UI, missing 11 staff routes + `/op` placeholder, `/queue` blank-screen crash, UTC→IST off-by-one in SQL views, `seed_demo` missing history/farmers/scenarios, `/units/convert` village ID bug, `/schedule` ISO date + response shape mismatch, Vitest `--coverage` hang.
- **Medium (7 fixed):** Reporting test alignment, missing `?next=` redirect, missing PWA icons/favicon, IP-only login throttle → IP+phone SHA-256 throttle, operator service label path (`booking.service`), race script slot collision with seeded demo day.
- **Low (4 fixed):** Ruff lint/format in reporting tests, LoginPage uppercase CSS on `demo1234`, ToolsPage missing React `key` warning, MaintenancePage bare ` h` on implements.

## Verification Highlights
- **All 13 staff routes** (`/app`, `/intake`, `/bookings`, `/bookings/new`, `/schedule`, `/farmers`, `/fleet`, `/jobs`, `/tools`, `/maintenance`, `/billing`, `/messages`, `/settings`) + **`/op`** + **`/queue`** + **`/login`**: `0` console errors, `0` page errors, `0` network ≥400 failures, `0` horizontal overflow.
- **All 5 responsive viewports** (`360×640`, `390×844`, `768×1024`, `1366×768`, `1920×1080`): `overflow: false`.
- **Security & DB integrity:** 401/403/405/400/404 uniform error envelopes, zero tracebacks, anonymized public queue, SHA-256 IP+phone login throttling, PostgreSQL `ledger_immutable` trigger verified to block both `UPDATE` and `DELETE`, payment idempotency + `OVERPAYMENT` 422 verified, 50-thread booking race verified.
- **Demo Reset + E2E × 2:** Fresh `manage.py demo_reset` + `run_worker --once` + two consecutive full browser/API/security passes (`PASS1` & `PASS2`) passed 100%.

## Remaining Item (`needs human`)
- `ENV-08`: Running `cd frontend && npm run test` requires installing `jsdom` (not present in `node_modules`; intentionally skipped to avoid external downloads).

## Artifacts
- `qa/TEST_MATRIX.md`
- `qa/BUG_LOG.md`
- `qa/DEMO_SCRIPT.md`
- `qa/TEST_REPORT.md`
