# Dharti Agri Rentals — QA Bug Log

Priorities: `Blocker` > `High` > `Medium` > `Low`
Statuses: `open` | `in_progress` | `fixed` | `verified` | `needs human`

| ID | Severity | Status | Area | Summary | Root Cause | Fix / Commit |
|---|---|---|---|---|---|---|
| BUG-001 | High | open | Reporting API | `GET /api/v1/reports/export?metric=machine_pnl&format=csv` returns `404 Not Found` | DRF uses `URL_FORMAT_OVERRIDE = "format"` globally, interpreting `?format=csv` as a renderer suffix lookup with no CSV renderer registered. | Pending |
| BUG-002 | Medium | open | Reporting Views | `v_alerts` sets `BREAKDOWN_OPEN` severity to `HIGH` while reporting test expects `CRITICAL` (check spec/test alignment) | Inspect `0002_real_views.py` vs `test_reporting.py` line 400. | Pending |
| BUG-003 | Medium | open | Reporting Tests | `test_reporting.py` fails on `receivables()["totals"]`, combine service type, and `750.00` typo | Test used wrong dict key (`totals.total` vs `total`), used tractor service instead of combine service, and wrote `Decimal("750.00")` instead of `Decimal("2500.00")`. | Pending |
| BUG-004 | Low | open | Reporting Tests | `ruff check` & `ruff format` fail on `backend/apps/reporting/tests/test_reporting.py` | 6 lint warnings (E501, B017, S106) and formatting mismatch in uncommitted WIP test file. | Pending |
| BUG-005 | High | open | Frontend Tooling | `cd frontend && npm run test` hangs interactively on missing `@vitest/coverage-v8` and `jsdom` | `package.json` runs `vitest run --coverage` and `vitest.config.ts` uses `environment: 'jsdom'`, neither installed in `node_modules`. | Pending |
| BUG-006 | High | open | Seed Data | DB only has reference data + 1 farmer + 1 booking (no 1,200 farmers, 600 historical jobs, or 6 demo scenarios) | `seed_demo` history/scenario seeder hasn't been added yet. | Pending |
| BUG-007 | Blocker | open | Auth / Login UI | Demo Operator phone shown on LoginPage/docs (`9876500004`) does not exist in DB | Seed creates operators as `9876500101`–`9876500110`, not `9876500004`. | Pending |
| BUG-008 | High | open | Auth / Login UI | `auth-context.tsx` swallows API error envelope and throws generic `new Error('Login failed')` | `login()` never parses response JSON `{error: {code, message, fields}}`, so users see generic `"An error occurred"` instead of `"Invalid phone number or password."` or throttle wait message. | Pending |
| BUG-009 | High | open | Auth / Session | `auth-context.tsx` trusts `localStorage['dharti-user']` without verifying JWT via `/auth/me` or refreshing token | Expired/tampered token still renders protected UI until an API call fails. | Pending |
| BUG-010 | High | open | Auth / Session | `api-client.ts` does not handle 401 token refresh or expired-session redirect | No interceptor/wrapper calling `/api/v1/auth/refresh` and clearing session on failure. | Pending |
| BUG-011 | Medium | open | Auth / Routing | Protected route redirect-after-login missing (`App.tsx` drops original path) | Unauthenticated `*` navigates straight to `/login` without `?next=`. | Pending |
| BUG-012 | High | open | Auth / RBAC UI | Cross-role routes (e.g. Operator visiting `/app` or Staff visiting `/op`) show generic 404 instead of 403 Unauthorized | `App.tsx` conditionally mounts routes instead of rendering a proper 403 page with link back to home. | Pending |
| BUG-013 | Blocker | open | Environment / Startup | Backend server on port 8000 was not running (only worktree Vite on 5173 was running), causing login to fail completely | No unified startup script; user tested Vite worktree without Django running. | Started Django on `:8000` & QA Vite on `:5174`; need clean startup instructions/script. |
| BUG-014 | High | open | Frontend Routes | 11 navigation links in `StaffNavigation` (`/app/intake`, `/app/bookings`, `/app/schedule`, `/app/farmers`, `/app/fleet`, `/app/jobs`, `/app/tools`, `/app/maintenance`, `/app/billing`, `/app/messages`, `/app/settings`) lead to 404; `/op` renders placeholder text | Frontend scaffold only had Step 1 (`LoginPage`, `DashboardPage` skeleton, `QueuePage` skeleton). | Pending |
| BUG-015 | Medium | open | PWA Assets | Missing `/icons/icon-192.png`, `/icons/icon-512.png`, `/icons/icon-512-maskable.png`, and `/vite.svg` | `frontend/public/` directory doesn't exist yet, causing 404s and broken PWA installability. | Pending |
| BUG-016 | Medium | open | Auth / Rate Limit | Login throttle (`5/min`) is IP-only via DRF `ScopedRateThrottle` instead of IP+phone per docs/05 | Multiple users/operators testing from same IP hit 429 after 5 requests. | Pending |
| BUG-017 | High | open | Frontend Queue / API | Verify field mismatch between `QueuePage.tsx` and real `GET /api/v1/queue` response | Needs inspection and fix once tested live. | Pending |
