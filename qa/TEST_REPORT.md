# Dharti Agri Rentals — QA Test Report

**Started:** 2026-12-19 22:51 IST  
**Branch:** `qa-autofix` (branched from `feat/reporting-seed` @ `838f82d`, with clean non-JS frontend scaffold imported from `feat/frontend-scaffold` @ `b4319ed`)  
**DB Backup:** `qa/backups/dharti_initial.sql` (196 KB, PostgreSQL 16.16)  
**Environment:** Django 5.2.20 (`:8000`) · Vite 5.4.21 (`:5174`, QA instance) · PostgreSQL 16.16 (`:5432`)

## Initial Baseline Snapshot
- **Backend tests:** 262 passed, 5 failed (all 5 failures in uncommitted `backend/apps/reporting/tests/test_reporting.py`).
- **Frontend checks:** `typecheck` passed, `lint` passed (TS 5.9 warning), `test` failed (missing `@vitest/coverage-v8` & `jsdom`).
- **Live server check:** `GET /api/v1/health` → `200 ok` (`db: ok`, `worker_last_seen: null`); `POST /api/v1/auth/login` (direct & proxied) → `200` with valid JWT.
- **Browser subagent status:** Chrome remote debugging (`DevToolsActivePort`) not enabled on user's Chrome; checking isolated fresh headless Chromium via CDP/Playwright for live browser verification.

## Key Architectural Findings
1. **Why login was broken before QA:** Django backend was not running on `:8000`, AND the frontend demo operator phone (`9876500004`) doesn't exist in Postgres (seeded operators are `9876500101`–`9876500110`), AND `auth-context.tsx` swallowed real API error messages.
2. **Branch split:** Backend work (PA + PB + PC) lived on `feat/reporting-seed`; frontend scaffold lived on a separate worktree branch `feat/frontend-scaffold` (with compiled `.js` files accidentally committed alongside `.tsx`). On `qa-autofix`, we unified the clean TS/TSX frontend source with the full backend.
3. **Frontend gap:** `feat/frontend-scaffold` only contained Step 1 (login, dashboard skeleton, queue skeleton). Core staff pages, operator PWA, PWA icons, and API integration need to be wired cleanly against the real 82-endpoint backend so every navigation link works with real DB data and zero dead clicks.

## Progress Log
- Step 0 completed: DB backed up, `.env` created from `.env.example`, `qa-autofix` branch created, clean frontend scaffold imported, Django (`:8000`) & Vite (`:5174`) started.
- Step 1 initialized: `qa/TEST_MATRIX.md` (57 scenarios), `qa/BUG_LOG.md` (17 initial bugs identified).
