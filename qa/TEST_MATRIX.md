# Dharti Agri Rentals — QA Test Matrix

Source of truth: `docs/01_SCOPE_AND_REQUIREMENTS.md`, `docs/03_DATA_MODEL.md`, `docs/04_DOMAIN_RULES.md`, `docs/05_API_SPEC.md`, `docs/06_UI_AND_PWA_SPEC.md`, `docs/07_SEED_DATA_SPEC.md`, `docs/08_TEST_PLAN.md`.

Status legend: `untested` | `pass` | `fail` | `fixed` | `verified` | `needs human`

## 1. Setup & Environment
| ID | Area | Scenario | Expected | Status | Notes |
|---|---|---|---|---|---|
| ENV-01 | DB | Local PostgreSQL 16 + `btree_gist` + `pg_trgm` reachable & backed up | `pg_dump` succeeds to `qa/backups/` | pass | 196 KB backup created |
| ENV-02 | Git | Branch `qa-autofix` created cleanly | On `qa-autofix`, no history rewrite | pass | Created off `feat/reporting-seed` |
| ENV-03 | Backend | Migrations applied & `manage.py check` passes | 0 issues, all migrations `[X]` | pass | All 11 apps migrated |
| ENV-04 | Backend | Baseline pytest suite | All tests green | fail | 262 pass, 5 fail in uncommitted `reporting/tests/test_reporting.py` (BUG-001..BUG-004) |
| ENV-05 | Frontend | `npm run typecheck`, `lint`, `test`, `build` | All pass non-interactively | fail | `typecheck` & `lint` pass; `test` hangs missing `@vitest/coverage-v8` & `jsdom` (BUG-005) |
| ENV-06 | Seed | Seed users & demo data realistic and complete | 13 users (`9876500001..03`, `9876500101..10`), 40 villages, 25 machines, 40 tools, 1200 farmers, 600 historical jobs, 6 scenarios | fail | Only reference data + 1 farmer + 1 booking seeded in DB; full seed history/scenarios not yet populated (BUG-006) |
| ENV-07 | Worker | `manage.py run_worker` heartbeat & outbox processing | `/api/v1/health` shows recent `worker_last_seen` | untested | Currently `worker_last_seen: null` |

## 2. Auth, Session & RBAC (Step 2)
| ID | Role | Scenario | Expected | Status | Notes |
|---|---|---|---|---|---|
| AUTH-01 | OWNER | Valid login `9876500001 / demo1234` via API & proxy & UI | 200 `{access, refresh, user}`, redirect to `/app` | pass | API & Vite proxy return 200; UI pending browser test |
| AUTH-02 | MANAGER | Valid login `9876500002 / demo1234` | 200, redirect to `/app` | untested | |
| AUTH-03 | MECHANIC | Valid login `9876500003 / demo1234` | 200, redirect to `/app` (or maintenance) | untested | |
| AUTH-04 | OPERATOR | Valid login `9876500101 / demo1234` | 200, redirect to `/op` | fail | LoginPage & docs show `9876500004` which does NOT exist in DB! (BUG-007) |
| AUTH-05 | Anon | Wrong password, unknown phone, SQLi, XSS, empty, whitespace, long input | 400/401 uniform error envelope, no field leak | untested | |
| AUTH-06 | All | Error message on failed login UI | Shows real API error (e.g. Invalid phone or password), never crashes | fail | `auth-context.tsx` throws `new Error('Login failed')`, losing API JSON envelope! (BUG-008) |
| AUTH-07 | All | Session persistence on refresh, tab reopen, back/forward | Token verified via `/auth/me`, stale/expired token redirects to `/login` with message | fail | `auth-context.tsx` trusts `localStorage.getItem('dharti-user')` blindly without calling `/auth/me` or refreshing token (BUG-009) |
| AUTH-08 | All | Logout kills session & back button blocks `/app` | Clears tokens, redirects to `/login`, back button cannot show protected content | untested | |
| AUTH-09 | All | Access token expiry + automatic refresh | Uses `/auth/refresh` on 401; expired refresh redirects to `/login?reason=expired` | fail | `api-client.ts` has no refresh logic and no 401 handler (BUG-010) |
| AUTH-10 | All | Direct URL to protected route when logged out & redirect-after-login | Redirects to `/login?next=/app/...`, returns after login | fail | `App.tsx` sends `*` to `/login` without saving `next`, LoginPage always navigates to `/` (BUG-011) |
| AUTH-11 | Cross-role | Operator accesses `/app`, Staff accesses `/op`, non-owner accesses `/settings` & `/audit-log` | 403 UI / API | fail | Frontend `App.tsx` shows generic 404 instead of 403 page; check API permissions too (BUG-012) |
| AUTH-12 | Anon | Double-click login submit, slow network | Button disabled while pending, single request | untested | |
| AUTH-13 | All | Login rate limit (5/min per IP+phone per spec) | 429 uniform error envelope; does not lock out other users on same IP | untested | DRF `ScopedRateThrottle` keys by IP only |
| AUTH-14 | All | Password hashing & CORS & headers & trailing slashes | Argon2, clean CORS, no secret leaks, consistent trailing slash behavior | untested | |
| AUTH-15 | All | Server restart mid-session | Valid JWT still works after restart; frontend handles transient 502 cleanly | untested | |

## 3. Core Backend Modules & Business Rules (Step 3 & 5)
| ID | Module | Endpoint / Feature | Expected | Status | Notes |
|---|---|---|---|---|---|
| FARM-01 | farmers | CRUD, phone lookup, duplicate/invalid phone, Hindi names | Validation 3 layers, unique phone | untested | |
| FARM-02 | farmers | Fields CRUD + bigha→acres village/district override | Village factor overrides district factor; snapshot saved | untested | |
| FARM-03 | farmers | Groups, members, group rates | Inclusive validity, latest `valid_from` wins | untested | |
| FARM-04 | farmers | Khata statement | Chronological ledger + DUES/DEPOSIT balances | untested | |
| CAT-01 | catalog | Service types, machines CRUD, operators CRUD | Active checks, type validation, no negative/zero hours | untested | |
| CAT-02 | catalog | Operator unavailability + leave overlap + allocator rerun | Overlap rejected; leave triggers replan | untested | |
| SCH-01 | scheduling | Intake inbox create (unknown phone), convert, close | Converts to booking, closes intake | untested | |
| SCH-02 | scheduling | Booking create happy path, past date, end<start, max hours, crop mismatch | Proper validation & error codes | untested | |
| SCH-03 | scheduling | Double-booking / 50-thread race (`SLOT_TAKEN`) | Exactly 1 winner, 49 × 409 `SLOT_TAKEN` with alternatives | untested | |
| SCH-04 | scheduling | Optimistic locking `PATCH /bookings/{id}` | Stale `version` → 409 `VERSION_CONFLICT` | untested | |
| SCH-05 | scheduling | Group booking fan-out `/bookings/group` | Creates child bookings for all members | untested | |
| SCH-06 | scheduling | Public `/queue` & `/queue/log` | No phone/full name leaked, public access, override reason ≥10 | untested | |
| SCH-07 | scheduling | Weather hold + rerun + `RAIN_RESCHEDULED` outbox | Keeps `queue_ts`, enqueues Hindi message | untested | |
| SCH-08 | scheduling | Availability & schedule board | Free gaps + travel feasibility | untested | |
| OPS-01 | operations | Job state machine: start → idle → fuel → finish → request-otp → confirm | Allowed transitions only, illegal transitions blocked | untested | |
| OPS-02 | operations | Idempotency via `client_uuid` on start/idle/fuel/finish | Replays return same record without duplicating | untested | |
| OPS-03 | operations | Discrepancy flag (>15%), meter gap, dispute & resolve | Exact boundary, photo required/validated via Pillow | untested | |
| OPS-04 | operations | Confirm job generates invoice + ledger + outbox + stubble follow-up atomically | All-or-nothing transaction | untested | |
| TOOL-01 | tools | List tools, checkout (deposit + block overdue/dues), return (late fee + damage + settlement) | Concurrent checkout 1 winner; idempotent return; deposit nets 0 | untested | |
| TOOL-02 | tools | Overdue board & daily `TOOL_OVERDUE` reminder dedupe | Unique dedupe key per checkout/day | untested | |
| MNT-01 | maintenance | Service due tracking (OK/DUE_SOON/OVERDUE/HARD_STOP), hard-stop exclusion | Matches AppSetting thresholds | untested | |
| MNT-02 | maintenance | Breakdown report → cancel active job, requeue, allocator rerun, alerts | Atomic, `MECHANIC_ALERT` + `BREAKDOWN_DELAY` outbox | untested | |
| MNT-03 | maintenance | Parts CRUD, low-stock, concurrent `use_part` | Stock never negative; `INSUFFICIENT_STOCK` 422 | untested | |
| MNT-04 | maintenance | Subsidy claims (40%) & loans list | Accurate computed subsidy | untested | |
| BIL-01 | billing | Pricing engine (HOUR 0.25 rounding min 1h, ACRE, DAY, idle excluded, group rate, ROUND_HALF_UP, NO GST) | Matches docs/04 by hand | untested | |
| BIL-02 | billing | Invoice sequence `DAR-YYYY-NNNNNN`, one invoice per job, immutable ledger trigger | UPDATE/DELETE on ledger blocked by DB trigger | untested | |
| BIL-03 | billing | Payments (partial, full, overpayment blocked, UPI ref required, idempotent key, race) | Concurrent payment 1 winner; balance matches ledger | untested | |
| BIL-04 | billing | Receivables aging (0–30, 31–60, 60+) & operator pay & reminder levels 1/2/3 | Totals reconcile with invoices & ledger | untested | |
| NTF-01 | notifications | Hindi & English templates for all 12 codes, strict placeholder validation | No `undefined`/`null`/`{var}` left behind, UTF-8 Devanagari | untested | |
| NTF-02 | notifications | Worker SKIP LOCKED, backoff → DEAD after 5, retry, mark-sent, `wa.me` URL | Disjoint concurrent worker pickup, masked phone logs | untested | |
| RPT-01 | reporting | `v_machine_pnl`, `v_implement_usage`, `v_utilization`, `v_dues_by_village`, `v_fuel_anomalies`, `v_alerts` | Reconcile with invoices/ledger; breakdown days excluded | fail | 5 failing tests in `test_reporting.py` |
| RPT-02 | reporting | `GET /api/v1/reports/export?metric=...&format=csv` | 200 `text/csv` attachment | fail | DRF `?format=csv` returns 404 (BUG-001) |
| RPT-03 | reporting | Dashboard ranges (`today`, `week`, `season`), query count constant | Constant query count ≤10, invalid range → 400 | untested | |
| SEC-01 | security | Malformed/oversized JSON, wrong HTTP methods, no auth, wrong role auth, no stack traces | Consistent error JSON, 401/403/405/400 | untested | |
| SEC-02 | security | `.env` not committed, `.env.example` present, no secrets in frontend, phone masking in logs | Verified | untested | |

## 4. UI / UX / Responsive / PWA (Step 4)
| ID | Surface | Scenario | Expected | Status | Notes |
|---|---|---|---|---|---|
| UI-01 | `/login` | Desktop 1366x768, 1920x1080, Tablet 768x1024, Mobile 390x844, 360x640 | Clean layout, no overflow, demo creds match DB | untested | |
| UI-02 | `/queue` | Public fair queue polling, Devanagari rendering, empty/error states | Matches real `/api/v1/queue` shape (token, village, service, eta, status) | untested | Check field name mismatch vs backend API! |
| UI-03 | `/app` | Staff Dashboard KPI cards, machine P&L chart, dues table, alerts, range switch, CSV export | Dynamic real data from `/api/v1/reports/dashboard` | fail | Currently static/skeleton page! |
| UI-04 | `/app/*` | Navigation links: intake, bookings, schedule, farmers, fleet, jobs, tools, maintenance, billing, messages, settings | Every link opens a real working page — NO dead 404 links | fail | `StaffNavigation` links to 11 routes not registered in `App.tsx`! |
| UI-05 | `/op` | Operator PWA: Today assignments, Start/Idle/Fuel/Finish/OTP/Confirm/Dispute flow, offline Dexie queue | Real dynamic API + offline queue + Hindi UI | fail | Currently renders `Operator Dashboard (TODO)`! |
| UI-06 | PWA | Manifest, icons (`/icons/icon-*.png`), service worker, `vite.svg` | No 404 assets, valid manifest, installable | fail | `public/icons/` missing & `vite.svg` missing! |
| UI-07 | i18n/a11y | Hindi/English toggle, self-hosted fonts loaded, labels, keyboard nav, focus rings | Clean glyphs, no broken fonts, contrast AA | untested | |
| UI-08 | Offline | No external CDN/network calls in runtime (`index.css`, `vite.config.ts`) | Fonts self-hosted, 0 external font requests | untested | |
