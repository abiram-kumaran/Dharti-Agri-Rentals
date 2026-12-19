# 02 Stack & Architecture (rewritten)

Principle: **boring, local, explainable, constraint-first.** Every tool must be defensible in one sentence to an Odoo engineer.

## Stack table
| Layer | Choice | Why (one sentence) | Rejected |
|---|---|---|---|
| DB | **PostgreSQL 16** + `btree_gist` (+ `pg_trgm` optional) | Range types + exclusion constraints give provable no-double-booking; local; organisers asked for a local SQL DB | MySQL (no exclusion constraints), Mongo/Firebase/Supabase (disallowed) |
| Backend | **Python 3.12, Django 5.2 LTS, DRF** | ORM migrations, `ExclusionConstraint`, admin safety-net, mature auth/validation; Python ≈ Odoo's stack | FastAPI (no migrations/admin batteries), Node/Prisma (no exclusion constraints) |
| Auth | **SimpleJWT** (15 min access / 7 d refresh), Argon2 hashing | Stateless, role claims | OAuth providers (internet) |
| API contract | **drf-spectacular** → `openapi.yaml` → **openapi-typescript** types | One contract, 4 devs in parallel, no hand-typed DTOs | GraphQL (overkill) |
| Validation | DRF serializers + service rules + DB constraints; frontend **zod** + react-hook-form | 3 layers | single-layer validation |
| Jobs/worker | `manage.py run_worker` (outbox via `FOR UPDATE SKIP LOCKED`, timed scans) | No Redis/Celery; crash-safe | Celery/Redis |
| Files | Local `MEDIA_ROOT`, Pillow verification, random names | Offline, no S3 | cloud storage |
| Frontend | **React 18 + Vite + TypeScript**, **Tailwind CSS 3.4**, **shadcn/ui** (Radix), lucide-react, sonner | Fast clean responsive UI, consistent design tokens | Next.js (SSR unneeded, 2 servers), MUI |
| Data fetching | **TanStack Query v5** (5-10 s polling for "live" views) | Cache, retry, refetchInterval = real-time feel without websockets | WebSockets/SSE (P2 optional) |
| Forms | react-hook-form + zod resolver | Field-level errors mirror API `fields` | formik |
| Charts | Recharts | Simple dashboards | D3 |
| i18n | i18next + react-i18next, `@fontsource/noto-sans-devanagari` | Hindi UI/text offline | CDN fonts |
| PWA/offline | **vite-plugin-pwa** (Workbox), **Dexie** (IndexedDB), `browser-image-compression` | Installable, app-shell cached, action queue; `navigator.storage.persist()` | native app, localStorage |
| Schedule UI | Custom resource-timeline grid component (CSS grid) | FullCalendar resource view is premium | paid libs |
| Tests | **pytest + pytest-django + freezegun**; Vitest + Testing Library; Playwright smoke (P2) | Race/overlap/pricing tests are the proof | manual-only |
| Quality | **ruff** (lint+format), eslint/prettier, pre-commit | Consistent standards | none |
| Run | Docker Compose for Postgres only; Django + Vite run natively; prod-like demo: `vite build` served by Django + WhiteNoise on one port; HTTPS for phones via cloudflared/ngrok (demo only) | One URL, one tunnel | k8s etc. |

Version policy: use the ranges in `backend/requirements.txt`; for npm install latest stable majors compatible with shadcn (React 18, Tailwind 3.4). Commit lockfiles. Do not upgrade majors mid-hackathon.

Compatibility notes: shadcn/ui CLI + Tailwind 3 + Vite alias `@/` (configure tsconfig paths + vite alias). Dev: Vite proxy `/api` and `/media` → `localhost:8000`. CORS only needed if not proxying. Service workers work on `localhost` and HTTPS only.

## Architecture (modular monolith)
```
[Staff console]  [Operator PWA]  [Public /queue]
        \             |              /
         +---- REST /api/v1 (JWT) ---+
                      |
   Django + DRF:  api(views) → services(rules, tx) → selectors(reads)
                      |
              PostgreSQL 16 (single source of truth: constraints, triggers, views)
                      |
      run_worker: outbox sender · expire/scan jobs (same codebase)
```
Apps (one owner each): `common accounts farmers catalog scheduling operations tools maintenance billing notifications reporting`. Cross-app calls only via service functions; domain events written as outbox rows in the same transaction.

## Concurrency model
Default READ COMMITTED + explicit locks. `confirm_assignment`: lock machine/implement rows ordered by id → operator row → business checks → INSERT; the **exclusion constraint is the final guard**; `IntegrityError` → `SlotTakenError` → HTTP 409 with ≤3 alternatives. Payments: lock invoice row. Parts: atomic `UPDATE … WHERE qty >= n`. Tools: partial unique index.

## Security
Argon2, JWT short-lived, role + object-level permissions, rate limit login/OTP (DRF throttles), upload checks (JPEG/PNG, ≤5 MB, magic-byte verify via Pillow, random names), parameterised ORM only, secrets in `.env`, DB user not superuser, masked phone logs, audit log.

## Observability
JSON logs with `request_id`; `X-Request-ID` header; `GET /api/v1/health` (DB + worker heartbeat); audit-log screen; deterministic seed (fixed RNG seed); `demo_reset` command.

## Performance
Indexes in docs/03; `select_related/prefetch_related` in selectors; `assertNumQueries` on list endpoints; reports from SQL views; include `EXPLAIN ANALYZE` output for availability search, queue, dashboard in README. Growth path (README only): read replica for reports, partition `audit_log`/`ledger` by month, queue broker for outbox, split scheduling service.

## Offline & local
Everything runs on one laptop without internet. Operator PWA: app-shell precached, today's assignments cached, actions queued (docs/06).
