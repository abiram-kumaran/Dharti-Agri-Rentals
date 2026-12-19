# PA: Scheduling & DB (Person A). Branch `feat/scheduling-*`

Own: `farmers` (services for booking creation), `scheduling`, `catalog` (fleet/leave endpoints), DB integrity, race test. Spec: docs/04 §4.1–4.5, docs/05 (Farmers/Intake/Bookings/Queue/Schedule), docs/08 T1 T2 T5 T11.

## Tasks (in order; test first)
1. `farmers`: unit conversion service (`to_acres(value, unit, village)` with village→district resolution), `/units/convert`, farmer CRUD + `lookup?phone=`, field create (store once in acres + entered + factor), validators.
2. `scheduling.services`: `create_intake`, `convert_intake`, `create_booking` (4.1), `confirm_assignment` (4.2; lock order, checks, IntegrityError→SlotTakenError), `cancel_assignment`, `availability(service, from, to, village)` (free gaps + 3 alternatives).
3. `run_allocator` (4.3) with travel feasibility (4.4); deterministic; unit tests with seeded scenario "rain week" (20 bookings vs 8 tractors, 2 operators on leave).
4. Public queue selectors + `/queue`, `/queue/log`, priority override service (OWNER/MANAGER, reason ≥10).
5. Group booking fan-out (`/bookings/group`) with group-rate hook (call billing's `resolve_rate` selector when C ships; stub now).
6. Weather hold + rerun endpoints (4.5); operator leave endpoint triggers rerun.
7. Optimistic locking (`version`) on booking PATCH → 409 `VERSION_CONFLICT`.
8. `scripts/race_test.py` (50 threads, one slot) with a readable summary printout for the demo; `make race`.
9. Review teammates' PRs for constraint/layering violations. Write `docs/modules/{scheduling,farmers,catalog}.md`.

## Acceptance
docs/01 F01–F08, F12 (permissions part), F15 pass; T1, T2, T5, T11 green; EXPLAIN ANALYZE for availability and queue captured to `docs/explain/`.
