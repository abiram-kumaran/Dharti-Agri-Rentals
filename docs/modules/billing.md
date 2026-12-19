# billing (owner: C)

**Purpose**: rate resolution, job pricing, single invoice per job/checkout, idempotent payments, append-only farmer khata (ledger), receivables aging, invoice reminders (F15/F16, §4.7/§4.10).
**Tables**: `billing_invoice` (farmer, `job` OneToOne?, `checkout` OneToOne?, `invoice_no` from DB sequence `invoice_no_seq`, issue/due date, total, status UNPAID/PARTIAL/PAID/VOID), `billing_invoiceline` (description, quantity, unit HOUR/ACRE/DAY/FLAT, rate, amount), `billing_payment` (`idempotency_key` UNIQUE, method CASH/UPI/BANK/AFTER_HARVEST_SETTLEMENT/DEPOSIT, reference, paid_at, received_by), `billing_ledgerentry` (farmer, account DUES/DEPOSIT, entry_type INVOICE/PAYMENT/DEPOSIT_RECEIVED/DEPOSIT_APPLIED/DEPOSIT_REFUNDED/ADJUSTMENT, signed amount, ref), `billing_reminder` (invoice, level 1–3, `UNIQUE(invoice, level)`), `billing_operatortimeentry` (operator, job, hours, rate, amount, pay_period, paid_on), `billing_expense`.

**Key service functions (`apps/billing/services.py`)**
- `price_job(job, *, final_area_acres=None, idle_events=None)` — **pure** calculation: HOUR qty `max(round_half_up((end_meter − start_meter) − non_billable_idle_hours, 0.25), MIN_BILLABLE_HOURS)`; ACRE qty `final_area_acres or recorded_area_acres`; flat/day = qty 1; one service line at resolved rate; ₹0 idle transparency line when idle events exist; each line rounded ROUND_HALF_UP to 2dp; `total = Σ lines`. Idle events: explicit `billable` wins; NULL defaults STUCK_IN_SOIL/BREAKDOWN/WEATHER non-billable, FARMER_DELAY/OTHER billable.
- `create_invoice_for_job(job, actor, issue_date?, due_date?)` — one transaction: natural idempotency (`Invoice.job` OneToOne), DB sequence invoice number `DAR-YYYY-NNNNNN`, due date = issue + `INVOICE_DUE_DAYS`, lines from `price_job`, one `DUES` `INVOICE` ledger row (+total), audit.
- `create_invoice_for_checkout(checkout, rental_days, days_late, late_fee, damage_charge, ...)` — same pattern used by tools; rental + late fee + damage lines, one `DUES` ledger row.
- `record_operator_time(job, actor)` — wall-clock duration rounded to 0.25 h, `operator.hourly_wage`, pay period `YYYY-MM` in IST; one row per job (replay returns existing).
- `record_payment(invoice, amount, method, reference, idempotency_key, paid_at?, received_by?, actor?)` — **locks the invoice `FOR UPDATE`**, replay same key returns the original payment (also checked before lock), rejects `DEPOSIT`/unknown method, `amount ≤ 0`, UPI without reference, VOID invoices, and `amount > outstanding` (`OVERPAYMENT` 422). Inserts Payment + `DUES` `PAYMENT` ledger row (−amount), recomputes status UNPAID→PARTIAL→PAID, audits.
- `apply_deposit_to_invoice(invoice, checkout, damage_charge)` — deposit covers damage only; writes `DEPOSIT_APPLIED` on DEPOSIT (liability) and DUES, `DEPOSIT_REFUNDED` for remainder, DEPOSIT method payment, recomputes invoice.
- `record_ledger_entry` / `record_ledger_adjustment` — ledger is append-only (DB trigger blocks UPDATE/DELETE); corrections are reversing `ADJUSTMENT` rows with reason ≥10 chars + audit.
- `farmer_dues_balance` / `farmer_deposit_balance` / `farmer_balance` — sums signed ledger rows.
- `send_invoice_reminder(invoice, level?, actor, now?)` — picks next unsent level or validated explicit level; creates `Reminder` + outbox `REMINDER_1/2/3` with dedupe `reminder:{invoice_pk}:{level}`; replays return existing without duplicate message/audit; guards VOID/PAID/`REMINDER_LIMIT`.
- `run_invoice_reminder_scan(now)` — worker daily scan: level 1 at due date, 2 at +`REMINDER_DAYS[1]` (7), 3 at +`REMINDER_DAYS[2]` (21), for UNPAID/PARTIAL invoices; idempotent via `Reminder` UNIQUE and dedupe keys.
- `mark_operator_paid(operator, period, actor)` — sets `paid_on` on unpaid time entries, audited.

**Selectors (`apps/billing/selectors.py`)**
- `resolve_rate(farmer, service_type, on_date, group=None)` — group rate valid when `valid_from ≤ on_date` and `valid_to` null or `≥ on_date`; latest `valid_from` wins; else base rate. Returns `(Decimal rate, "group" | "base")`.
- `list_invoices` / `get_invoice` / `invoice_balance` / `prefetched_paid_total` (no extra query when `payments` prefetched).
- `farmer_statement(farmer)` — chronological ledger entries + DUES/DEPOSIT balances.
- `receivables(group_by="village"|"farmer", as_of)` — outstanding invoice balances aged by issue date into 0–30 / 31–60 / 60+ buckets, sorted by total.
- `operator_pay(operator, period)` / `operator_pay_periods` — hours/amount/unpaid totals + entries for `/operators/{id}/pay?period=YYYY-MM`.
- `invoices_due_for_reminders(now)` / `reminder_days()`.

**API (`/api/v1`)**: `GET /invoices?status=&farmer_id=&overdue=` (paged), `GET /invoices/{id}`, `POST /invoices/{id}/send-reminder`, `POST /payments`, `GET /receivables?group_by=village|farmer`, `GET /operators/{id}/pay?period=YYYY-MM`, `POST /operators/{id}/pay/mark-paid`.
Roles: payments/receivables/reminders/operator pay OWNER/MANAGER; invoices OWNER/MANAGER/FARMER with object check (`FARMER` only sees own farmer's invoices → 403 otherwise; operator → 403; anon → 401).

**Locking/constraints**: `Invoice.job` and `Invoice.checkout` OneToOne (one invoice per job/tool checkout); `Payment.idempotency_key` UNIQUE; `Reminder` `UNIQUE(invoice, level)`; ledger UPDATE/DELETE trigger `ledger_immutable`; money NUMERIC(12,2) + ROUND_HALF_UP; invoice numbers from `invoice_no_seq` so concurrent creation never collides.

**How to test**: `cd backend && .venv/bin/python -m pytest apps/billing -q`
- `test_t3_pricing.py` — T3 rounding/minimum, ROUND_HALF_UP boundary, group rate precedence/inclusive validity, acre/final-area precedence, idle billable overrides, flat/day, invoice sequence+due date.
- `test_t4_ledger.py` — T4 Σ DUES = invoices − payments at each step, append-only trigger still blocks UPDATE/DELETE, reversing ADJUSTMENT + audit, deposit lifecycle nets zero (damage < deposit), statement chronological.
- `test_t8_payments.py` — T8 partial→paid, overpayment rejected with no side effects, field validations, idempotent retry returns same payment/no double ledger (even after PAID), bank/after-harvest methods, **concurrent payment threads** prove paid never exceeds total (one wins/one `OVERPAYMENT`) and same-key concurrency creates one payment.
- `test_billing_api.py` — payment API replay/errors, invoice list/detail + farmer/operator/anon isolation (T10), receivables aging buckets by village/farmer, reminder levels idempotent + paid/exhausted guards, operator pay + mark-paid.

**Judge Q&A**
- *How do you stop double payment / overpayment under concurrency?* The invoice row is locked `SELECT … FOR UPDATE` inside `record_payment`'s transaction before computing outstanding from summed payments; the second concurrent request blocks, then sees the updated paid total and fails 422 `OVERPAYMENT`. `idempotency_key` UNIQUE handles same-key retries (replay returns the original payment, no extra ledger row).
- *Why is the ledger trustworthy?* Rows are insert-only — a DB trigger rejects UPDATE/DELETE; every invoice, payment, deposit movement and correction is a signed row, and corrections are reversing `ADJUSTMENT` entries with a required reason and audit trail.
- *How is group pricing decided?* A single `resolve_rate` function checks the farmer's group membership and the `GroupRate` validity window for the job date (latest `valid_from` wins, inclusive boundaries), else base rate; the result is stored on the invoice line so later rate changes don't rewrite history.
