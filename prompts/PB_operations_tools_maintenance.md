# PB: Operations, Tools, Maintenance (Person B). Branch `feat/operations-*`, `feat/tools-*`, `feat/maintenance-*`

Spec: docs/04 §4.6, 4.8, 4.9, 4.11; docs/05 (Jobs/Fuel/Tools/Maintenance); docs/08 T6 T7 T9. Depends on P0 schema; billing/notification calls go through C's services (`billing.price_job`, `billing.create_invoice_for_job`, `notifications.enqueue`): code against the agreed signatures, stub until C merges, then wire.

## Tasks
1. `operations.services`: `start_job`, `record_idle`, `record_fuel`, `finish_job` (multipart photo, Pillow verification, ≤5 MB), `request_otp`, `confirm_job` (one transaction, see 4.6), `dispute_job`, `resolve_job`; all operator writes idempotent on `client_uuid`; `GET /operators/me/assignments`.
2. Validation per docs/05; `discrepancy_flag`, `meter_gap_flag`; audit rows for disputes/overrides.
3. State-machine tests T9 (idempotent start, meter rules, discrepancy at 15%, exactly one invoice, dispute→resolve).
4. `tools`: checkout/return services exactly per 4.8; overdue selector; endpoints; T6 tests (late only, damage<deposit, damage>deposit, lost, double checkout, overdue block).
5. `maintenance`: due-status selector, service records (updates `last_service_hours`), `report_breakdown` (4.9, one tx, re-queue via scheduling service with original queue_ts), resolve, parts CRUD with atomic decrement, low-stock; T7 tests incl. concurrent part use.
6. `v_fuel_anomalies` support (C owns the view; you provide correct fuel data fields).
7. Stubble follow-up booking on combine confirmation (call scheduling service; farmer can decline).
8. Docs: `docs/modules/{operations,tools,maintenance}.md`.

## Acceptance
F09 (API side), F13, F14, F17, F18, F20 pass; T6, T7, T9 green; every operator endpoint safe to replay.
