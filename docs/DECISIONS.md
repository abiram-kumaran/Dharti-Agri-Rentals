# DECISIONS (date · decision · reason). Append only.

- 2026-12-19 · Django 5.2 + DRF + PostgreSQL 16 replaces earlier Next.js/Prisma plan · native ExclusionConstraint, migrations, admin, Python≈Odoo
- 2026-12-19 · HELD/EXPIRED assignment statuses reserved, unused in P0 · farmers don't self-serve
- 2026-12-19 · Ledger has DUES and DEPOSIT accounts · deposit is a liability
- 2026-12-19 · SERVICE_HARD_STOP_EXTRA_HOURS default 100 · PS harvester is 80 h overdue yet running
- 2026-12-19 · Booking PK is `token_no` (BigAutoField/IDENTITY) instead of a separate `id` + identity column · one fewer sequence/column; token_no is the public queue token and FK target
- 2026-12-19 · Added `ToolItem.replacement_value` (nullable, NUMERIC(12,2)) and AppSetting `TOOL_REPLACEMENT_VALUE=2500` · docs/04 §4.8 needs a configured LOST charge; nullable additive column, seed fills it
- 2026-12-19 · Tool rental is settled at return on one invoice (checkout FK) with lines rental + late fee + damage; rental days = booked period `ceil((due_at-out_at)/1d)`, late fee = `days_late × TOOL_LATE_FEE_PER_DAY` · docs/03 gives one invoice per checkout; docs/04 §4.8 names late fee but not its rate — X4 says ₹300/day
- 2026-12-19 · Reporting views in P0 are typed empty stubs with final column names (v_machine_pnl, v_implement_usage, v_utilization, v_dues_by_village, v_fuel_anomalies, v_alerts); C replaces logic via a new migration · unblocks C/D without guessing columns
- 2026-12-19 · AppSetting defaults are seeded by data migration accounts.0002 AND re-seeded by a post_migrate receiver · `flush`/`demo_reset`/pytest reuse-db clear migration data; receiver restores it idempotently
- 2026-12-19 · pytest uses `--import-mode=importlib` and no `__init__.py` in test dirs · multiple apps each have a `tests/` package; avoids module name collisions
- 2026-12-19 · Makefile auto-detects `backend/.venv/bin/python|ruff`, copies `.env.example` → `.env` if missing on `make setup`, and skips frontend targets when `frontend/` does not exist yet · works from a clean clone on machines with Python 3.12 or an existing venv
- 2026-12-19 · `pre-commit` added to requirements-dev and `.pre-commit-config.yaml` ruff rev bumped to v0.17.8 (matches installed ruff) · hook must be green for the team
- 2026-12-19 · `Assignment` CHECK machine_id IS DISTINCT FROM implement_id as explicit OR-of-cases · a plain `~Q(machine=F("implement"))` passes on NULLs in SQL; explicit form also rejects both-NULL
- 2026-12-19 · Reason/length CHECKs (override reason ≥10, name 2–80) implemented with anchored regexes · Django ORM has no `length` lookup for CheckConstraint conditions
- 2026-12-19 · `Job.assignment`, `Invoice.job`, `Invoice.checkout` are OneToOne (PROTECT) · docs/03 "one invoice per job (UNIQUE)" is expressed as a unique FK + Django relation
- 2026-12-19 · `demo_reset` runs `SET CONSTRAINTS ALL IMMEDIATE` before `flush` · allows TRUNCATE inside an open test transaction; harmless in autocommit
- 2026-12-19 · Git repo-local identity set to Abiram Kumaran <abiram.kumaran@users.noreply.github.com> · no git identity was configured on the machine and commits must be authored by the human; change if the human prefers another email (no history rewritten)
