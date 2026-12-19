# Dharti Agri Rentals — Judge Demo Script

## Quick Startup (from repo root)
```bash
# 1. Start PostgreSQL 16 (already running via Docker Compose)
docker compose up -d db

# 2. Backend API (terminal 1)
backend/.venv/bin/python backend/manage.py migrate
backend/.venv/bin/python backend/manage.py demo_reset     # clean deterministic Indore demo data
backend/.venv/bin/python backend/manage.py runserver 0.0.0.0:8000

# 3. Background outbox worker (terminal 2)
backend/.venv/bin/python backend/manage.py run_worker

# 4. Frontend (terminal 3)
cd frontend && npm run dev -- --host 127.0.0.1 --port 5174
```
(Or use `Makefile` targets: `make db-up`, `make migrate`, `make reset`, `make run`, `make worker`, `make test`, `make race`, `make check`.)

## Demo Accounts (password for all: `demo1234`)
| Role | Phone | Lands on |
|---|---|---|
| OWNER (Rajesh Patidar) | `9876500001` | `/app` (full console + Settings/Audit) |
| MANAGER (Meena Sharma) | `9876500002` | `/app` (operations, no Settings/Audit) |
| MECHANIC (Suresh Kumar) | `9876500003` | `/app` (maintenance workbench) |
| OPERATOR (Ravi Verma) | `9876500101` | `/op` (mobile-first Hindi PWA, offline-ready) |

*(Note: 10 operators are seeded as `9876500101`–`9876500110`.)*

## 5-Minute Live Presentation Flow
1. **Public Fair Queue (no login)** — open `/queue`
   - Show anonymized live token order (phones & full names hidden), service filter pills, Hindi title `निष्पक्ष कतार`.
2. **Owner Login & Auth Safety** — open `/login`
   - Show click-to-fill demo cards (with real seeded phones). Try a wrong password first → clear inline error without leaking field info. Login as **Owner** (`9876500001 / demo1234`).
3. **Owner Dashboard (`/app`)**
   - Point out live PostgreSQL P&L KPIs (`₹5,46,021.00` season income, profit, dues), **Machine Income vs Cost** bar chart (`TRC-07` visibly loss-making, `TRC-08` idle), **Operational Alerts** (`CMB-01` service hard-stop + broken drive belt awaiting stock, dead outbox message), **Dues by Village** aging table.
   - Click `CSV` to download live P&L CSV; toggle `Today` / `Week` / `Season`.
4. **Booking with Live Bigha→Acres Conversion (`/app/bookings/new`)**
   - Enter a new phone & name, pick village **Sanwer** (override `0.31 ac/bigha` vs Indore default `0.25`), show live conversion updating automatically.
   - Submit → shows token number + **Hindi WhatsApp preview bubble**.
5. **Schedule Board & Concurrency (`/app/schedule`)**
   - Switch between `Machines` and `Operators`, show `TRC-01` assignment + operator leave blocks on tomorrow.
   - In terminal, run `backend/.venv/bin/python backend/scripts/race_test.py` → **50 threads, 1 winner, 49 × 409 `SLOT_TAKEN`, 1 DB assignment** (PostgreSQL `EXCLUDE` constraints + ordered row locks).
6. **Hindi WhatsApp / SMS Outbox (`/app/messages`)**
   - Show Devanagari message bubbles (zero `undefined`/`null`/`{var}`), click **Open WhatsApp** (`wa.me` link) or **Mark Sent** / **Retry**.
7. **Maintenance & Small Tools (`/app/maintenance`, `/app/tools`)**
   - Show `CMB-01` **HARD_STOP**, **Breakdowns** (`PART_WAITING`), **Parts** (`CMB-BLT-01` qty `0`), and overdue tool checkouts (`PMP-001`, `SPR-001`).
8. **Billing & Immutable Ledger (`/app/billing`, `/app/farmers`)**
   - Record a partial payment (`CASH` or `UPI` with reference) on an unpaid/partial invoice → balance drops live, ledger appends immutable row (PG trigger blocks `UPDATE`/`DELETE`). Open Farmer **Khata Statement** to prove balance matches invoices.
9. **Operator PWA (`/op` on 390×844 mobile viewport)**
   - Login as **Operator** (`9876500101 / demo1234`). Show Hindi greeting, `ऑनलाइन` / `सिंक` badge, today's assignments (`ट्रैक्टर + रोटावेटर · TRC-01 + ROT-01`), large touch targets (`≥48px`), Start → Idle → Fuel → Finish → Farmer Confirm / OTP flow backed by Dexie IndexedDB offline queue.
