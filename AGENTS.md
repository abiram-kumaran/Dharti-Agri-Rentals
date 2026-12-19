# AGENTS.md: Dharti Agri Rentals (Odoo x Make-A-Ton 9.0, Kochi)

You are working in a 24-hour hackathon repo. Deadline: coding ends **20 Dec 2026, 10:00 IST**. Judges: Odoo engineers. They weight **database design most**, then validation, clean responsive UI, real dynamic data, proper Git, and *understanding* of the code. No Firebase/Supabase/Mongo; local PostgreSQL; minimal third-party APIs; offline/local friendly.

## Product in one paragraph
Owner-operations backbone for a farm-machinery rental business (1,200 smallholder farmers, 40 villages near Indore; 8 tractors, 8 rotavators*, 5 seed drills, 2 combines, 2 straw reapers*, small tools, 10 operators). Farmers do NOT use an app: staff log calls/missed calls/WhatsApp voice notes, the system confirms in Hindi text, operators capture proof on a PWA (hour meter, area, photo, diesel, farmer confirm), billing follows from proof, owner sees per-machine P&L and dues. (*counts assumed, see docs/12.)

## Read order (do not skip)
docs/00_CONTEXT_AND_DECISIONS.md → 01_SCOPE → 02_STACK_AND_ARCHITECTURE → 03_DATA_MODEL → 04_DOMAIN_RULES → 05_API_SPEC → 06_UI_AND_PWA_SPEC → 07_SEED_DATA_SPEC → 08_TEST_PLAN → 09_BUILD_PLAN. Demo/pitch: 11. Unverified claims: 12.

## Stack (summary; details in docs/02)
Django 5.2 + DRF + PostgreSQL 16 (btree_gist) · React + Vite + TypeScript + Tailwind 3 + shadcn/ui + TanStack Query + react-hook-form + zod · PWA (vite-plugin-pwa) + Dexie (IndexedDB) · SimpleJWT · drf-spectacular → openapi-typescript · pytest · ruff. No Celery/Redis: `manage.py run_worker` (outbox with SELECT … FOR UPDATE SKIP LOCKED).

## Repo layout
```
backend/  config/ apps/{common,accounts,farmers,catalog,scheduling,operations,tools,maintenance,billing,notifications,reporting}/ scripts/
frontend/ src/{app,features/<module>,components,lib,i18n,offline}/
docs/  prompts/  docker-compose.yml  Makefile  .env.example
```
Each Django app: `models.py services.py selectors.py validators.py api/{serializers,views,urls}.py tests/`.

## Hard rules
1. **Layering**: views parse+call ONE service+shape response. Business rules in `services.py` (owns `@transaction.atomic`). Reads in `selectors.py`. An app never writes another app's tables directly; call its service. FKs are fine.
2. **DB enforces invariants** (CHECK, FK, UNIQUE, partial UNIQUE, EXCLUDE, triggers). App code is the friendly layer on top, never the only layer. Schema changes only via committed migrations.
3. **Money** = `Decimal`/`NUMERIC(12,2)`, ROUND_HALF_UP at line level. Never float. **Time** = timestamptz UTC; UI shows IST (Asia/Kolkata).
4. **No magic numbers**: constants come from the `AppSetting` table (docs/03 §Config).
5. **Validation in 3 layers**: serializer (shape) → service (rules) → DB. Error JSON format in docs/05. Every form shows field-level errors.
6. **Idempotency**: job events by `client_uuid`, payments by `idempotency_key`, one invoice per job (UNIQUE).
7. **Ledger is append-only** (DB trigger blocks UPDATE/DELETE). Corrections = reversing entries.
8. **No GST line** on agricultural hire (SAC 9986 exempt). `service_types.is_agricultural` flag exists for future taxable haulage; do not build GST logic.
9. **Never call external networks at runtime.** Fonts self-hosted, no CDN, no map tiles. Messaging is a pluggable sender; default `ConsoleSender` writes the outbox, UI shows a phone mock + `wa.me` button.
10. **Mask phones in logs** (98XXXXXX21). Never log tokens/passwords.
11. **Understand what you write**: add a 10-line `docs/modules/<app>.md` per app (purpose, tables, key service functions, locking, how to test) so humans can explain it to judges.

## Git (judging criterion: every member commits)
Branch `feat/<module>-<what>`; small commits `feat(scheduling): add operator overlap exclusion`; PR into `main`; never push broken `main`. Run `make check` before every commit. Tag `v1.0-submission` at the end. The human running you is the commit author; do not rewrite history or change git identity.

## Commands
`make setup | db-up | migrate | seed | run | worker | test | race | lint | check | reset | api-types` (raw equivalents in README_PACK.md for Windows without make).

## Definition of done for any task
Migrations applied · tests written and green · `make check` green · OpenAPI regenerated if the API changed · module doc updated · committed with a conventional message · `docs/PROGRESS.md` updated (what's done, what's next, known gaps).

## Do NOT
Build native apps, hardware/IoT, DLT SMS, voice-to-booking bots, GST logic, microservices, Celery/Redis, auth providers, or anything outside docs/01 P0–P2. Don't invent statistics or legal claims; use docs/12. Don't leave TODO stubs in P0 paths. Don't use static JSON as a data source (seed goes through the ORM into Postgres).
