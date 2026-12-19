# 08 Test Plan (write the first four before the services; they are the proof)

pytest + pytest-django + freezegun. Use `TransactionTestCase` (or `django_db(transaction=True)`) for concurrency/lock tests.

| # | Test | Asserts |
|---|---|---|
| T1 | `scripts/race_test.py` + `test_race.py` | 50 threads book same machine+slot → exactly 1 success, 49 × 409 `SLOT_TAKEN`; DB constraint name appears when service check bypassed |
| T2 | Overlap boundaries | back-to-back outside buffers OK; 1-minute overlap rejected; operator on leave rejected; implement double-use rejected; OUT_OF_SERVICE rejected |
| T3 | Pricing | HOUR rounding 0.25 + min 1h; ACRE; group rate precedence + validity dates; idle billable/non-billable; ROUND_HALF_UP; total = Σ lines |
| T4 | Ledger | trigger blocks UPDATE/DELETE; Σ DUES = invoices − payments for seeded farmers; deposit lifecycle nets to zero |
| T5 | Allocator | fair order (tier, queue_ts); 20 bookings vs 8 tractors; leave respected; travel gap respected; deterministic across runs; rain hold keeps queue_ts |
| T6 | Tools | double checkout blocked (partial unique); late only; damage<deposit; damage>deposit; lost; refund math; overdue block on new checkout |
| T7 | Maintenance | DUE_SOON/OVERDUE/hard-stop thresholds; allocator excludes hard-stopped; breakdown cancels future assignments, re-queues with original queue_ts, outbox rows created; parts qty never <0 under concurrent use |
| T8 | Payments | partial; overpayment rejected; idempotent retry returns same payment; concurrent payments can't exceed total |
| T9 | Job flow | start idempotent on client_uuid; meter validation; discrepancy flag at >15%; confirm creates exactly one invoice; dispute→resolve audit row |
| T10 | Permissions | operator sees only own assignments; farmer can't read others' invoices; priority override only OWNER/MANAGER |
| T11 | Validation | each rule in docs/05 returns field-level `VALIDATION_ERROR` |
| T12 | Queries | `assertNumQueries` on bookings list, queue, schedule, dashboard |
| T13 | Outbox | rollback leaves no outbox row; worker retries with backoff → DEAD after 5; SKIP LOCKED safe with 2 workers; all template placeholders filled |
| F1 | Frontend (Vitest) | booking form maps API field errors; bigha preview; offline action queue persists + syncs idempotently (fake-indexeddb) |
| E1 | Playwright smoke (P2) | login → create booking → see on schedule → operator completes job → invoice visible |

CI substitute: `make check` must be green before any merge to `main`.
