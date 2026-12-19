# PC: Billing, Notifications, Reporting (Person C). Branch `feat/billing-*`, `feat/notifications-*`, `feat/reporting-*`

Spec: docs/04 §4.7, 4.10, 4.12, 4.13; docs/05 (Billing/Messages/Reports); docs/08 T3 T4 T8 T13.

## Tasks
1. `billing.services.price_job` pure function + `resolve_rate` (group rate validity) + unit tests T3 (hour rounding, min hours, acre, idle rules, rounding, group precedence).
2. `create_invoice_for_job` (invoice no. from DB sequence, lines, DUES ledger entry, due date), `record_payment` (idempotent, invoice row lock, overpayment rejected, UPI reference, status recompute), ledger services + farmer statement selector; T4 and T8 (include concurrency tests).
3. Tools settlement billing hook used by B: `create_invoice_for_checkout`, deposit ledger ops (DEPOSIT account), `Payment(method=DEPOSIT)`.
4. `notifications`: templates (docs/04 §4.13, Hindi + English fallback), `enqueue(template_code, farmer, payload, dedupe_key)` writing rendered text in the caller's transaction, `ConsoleSender`, `run_worker` command (outbox loop with `SELECT … FOR UPDATE SKIP LOCKED`, retry backoff 1/5/30 min → DEAD after 5, heartbeat for `/health`, hourly scans: service due, overdue tools, reminders levels 1/2/3 idempotent via dedupe_key), `/outbox` endpoints with `wa.me` URL builder. T13 tests.
5. `reporting`: implement SQL views (docs/03 §reporting; docs/04 §4.12 definitions) + `/reports/dashboard|machines|dues|export` (CSV), alerts view; tests that dashboard income reconciles with ledger/invoices; `assertNumQueries`.
6. Seed history for the demo (docs/07): ~600 jobs with invoices/payments/fuel; consistent ledger; named scenarios #4 and #5.
7. P2: operator pay endpoint, subsidy/loan endpoints, PDF export if time.
8. Docs: `docs/modules/{billing,notifications,reporting}.md`.

## Acceptance
F10, F11, F16, F21, F22 pass; T3, T4, T8, T13 green; bills are self-contained plain Hindi text (no links).
