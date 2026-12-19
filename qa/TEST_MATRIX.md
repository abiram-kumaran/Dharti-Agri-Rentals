# Dharti Agri Rentals — QA Test Matrix (Final)

Source of truth: `docs/01`–`docs/08`.  
Status legend: `verified` | `needs human`

## 1. Setup & Environment
| ID | Area | Scenario | Status | Notes |
|---|---|---|---|---|
| ENV-01 | DB | Local PostgreSQL 16 + `btree_gist` + `pg_trgm` backed up | verified | `qa/backups/dharti_initial.sql` (196 KB) |
| ENV-02 | Git | Clean `qa-autofix` branch, atomic commits | verified | Every fix committed separately |
| ENV-03 | Backend | Migrations applied & `manage.py check` passes | verified | incl. `0003_ist_date_views` |
| ENV-04 | Backend | Full pytest suite | verified | **277 passed, 0 failed** |
| ENV-05 | Frontend | `typecheck`, `lint`, `build` | verified | 0 errors; `dist/sw.js` + `manifest.webmanifest` built; 0 stale `.js` in `src/` |
| ENV-06 | Seed | Deterministic full Indore demo dataset | verified | 13 users, 40 villages, 1,560 travel times, 25 machines, 10 operators, 40 tools, 1,200 farmers, 2,008 fields, 6 groups, 240 historical jobs/invoices, 6 demo scenarios; ledger matches invoices exactly |
| ENV-07 | Worker | `manage.py run_worker --once` & heartbeat | verified | Processes outbox, runs reminder/service/tool scans, updates `/health` heartbeat |
| ENV-08 | Frontend Test | `npm run test` (Vitest + jsdom) | needs human | Requires installing `jsdom` devDependency (`npm install -D jsdom`); skipped to stay offline |

## 2. Auth, Session & RBAC (Step 2)
| ID | Role | Scenario | Status | Notes |
|---|---|---|---|---|
| AUTH-01 | OWNER | `9876500001 / demo1234` login → `/app` | verified | Tested live in Chrome + API + proxy |
| AUTH-02 | MANAGER | `9876500002 / demo1234` login → `/app` | verified | Tested live in Chrome |
| AUTH-03 | MECHANIC | `9876500003 / demo1234` login → `/app` (workbench) | verified | Tested live in Chrome |
| AUTH-04 | OPERATOR | `9876500101 / demo1234` login → `/op` | verified | Fixed `9876500004` mismatch (BUG-007) |
| AUTH-05 | Anon | Wrong password, SQLi, XSS, empty, whitespace, 5000-char password | verified | All return 400/401 uniform error JSON, no stack traces |
| AUTH-06 | All | Login UI error display without wiping inputs | verified | Fixed `auth-context.tsx` + `LoginPage.tsx` (BUG-008) |
| AUTH-07 | All | Refresh persistence & tampered token rejection | verified | Boot-time `/auth/me` check + refresh + expired banner (BUG-009/010) |
| AUTH-08 | All | Logout clears tokens & back button stays blocked | verified | Verified live in Chrome |
| AUTH-09 | All | Access token refresh on 401 | verified | Mutex-deduped refresh in `api-client.ts` |
| AUTH-10 | All | Protected route `?next=` redirect-after-login | verified | Safe role-checked redirect (BUG-011) |
| AUTH-11 | Cross-role | Operator→`/app`, Owner→`/op`, non-owner→`/settings`/`/audit-log` | verified | 403 UI page & 403 API (BUG-012) |
| AUTH-12 | Anon | Double-click submit guard | verified | `disabled={isSubmitting}` |
| AUTH-13 | All | Rate limit 5/min per IP+phone | verified | SHA-256 phone+IP `LoginRateThrottle` (BUG-016) |
| AUTH-14 | All | Argon2 hashing, CORS, no secret leaks | verified | Verified in pytest & headers |
| AUTH-15 | All | Server restart mid-session | verified | Stateless JWT survives restart; verified across multiple restarts |

## 3. Core Backend, Data Integrity & Security (Step 3 & 5)
| ID | Module | Feature | Status | Notes |
|---|---|---|---|---|
| FARM-01..04 | farmers | CRUD, bigha→acres override, groups, khata statement | verified | Pytest + live UI (`/app/farmers`, `/app/bookings/new`) |
| CAT-01..02 | catalog | Fleet, operators, leave overlap & replan | verified | Pytest + live UI (`/app/fleet`) |
| SCH-01..08 | scheduling | Intake, booking, 50-thread race, optimistic lock, group, queue, weather hold, schedule board | verified | `race_test.py`: 1 winner + 49 × `SLOT_TAKEN`, 0 errors (BUG-027) |
| OPS-01..04 | operations | State machine, idempotency, discrepancy, confirm→invoice, `me/assignments` | verified | Fixed `work_period__endswith__gte` 500 error (BUG-020) |
| TOOL-01..02 | tools | Checkout, overdue block, return settlement, daily reminder dedupe | verified | Pytest + live UI (`/app/tools`) |
| MNT-01..04 | maintenance | Service due, hard-stop, breakdown requeue, parts stock concurrency | verified | Pytest + live UI (`/app/maintenance`) |
| BIL-01..04 | billing | Pricing (0% GST SAC 9986), invoice seq, immutable ledger trigger, payments/overpay/idempotency, aging | verified | Direct PG trigger test confirmed UPDATE/DELETE blocked |
| NTF-01..02 | notifications | Hindi & English templates, strict placeholder check, worker SKIP LOCKED, `wa.me` URLs | verified | Verified live Hindi bubbles + `outbox` API |
| RPT-01..03 | reporting | 6 SQL views (IST-safe), CSV export (`?format=csv`), constant query count | verified | Fixed DRF `URL_FORMAT_OVERRIDE` + IST dates (BUG-001/018) |
| SEC-01..02 | security | 401/403/405/400/404 envelopes, malformed JSON, queue privacy, no tracebacks, `.env` gitignored | verified | Verified in both E2E passes |

## 4. UI / UX / Responsive / PWA (Step 4)
| ID | Surface | Scenario | Status | Notes |
|---|---|---|---|---|
| UI-01 | `/login` | Viewports & demo credentials | verified | 0 errors, 0 overflow, click-to-fill demo cards |
| UI-02 | `/queue` | Public fair queue, Hindi rendering, filters, privacy | verified | 0 errors, anonymized (BUG-017) |
| UI-03 | `/app` | Live KPI dashboard, Recharts, alerts, dues aging, CSV export, range toggle | verified | Tested live, matches DB totals |
| UI-04 | `/app/*` | All 12 staff routes (intake, bookings, new booking, schedule, farmers, fleet, jobs, tools, maintenance, billing, messages, settings) | verified | **0 console errors, 0 page errors, 0 network failures, 0 overflow** |
| UI-05 | `/op` | Mobile Hindi PWA (390×844), assignments, offline Dexie queue, action buttons | verified | 0 errors, 0 overflow, Hindi labels |
| UI-06 | PWA | Manifest, icons, favicon, service worker build | verified | All return HTTP 200; `dist/sw.js` generated |
| UI-07 | i18n/Fonts | Self-hosted Inter/Plus Jakarta Sans/Instrument Serif/Noto Devanagari | verified | Bundled locally, crisp Devanagari glyphs |
| UI-08 | Responsive | 360×640, 390×844, 768×1024, 1366×768, 1920×1080 | verified | `scrollWidth === innerWidth` (`overflow: false`) on all 5 viewports |
