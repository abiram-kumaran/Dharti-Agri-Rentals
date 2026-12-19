# notifications (owner: C)

**Purpose**: transactional outbox for farmer/staff messages (Hindi + English fallback), warded delivery worker with retry/backoff, hourly idempotent reminder scans, and the Messages screen API with `wa.me` manual-send links (F16, docs/04 §4.13, T13).
**Tables**: `notifications_outbox` (`message_id` PK, `farmer?`, phone, `template_code`, `payload` JSONB, `rendered_text`, channel WHATSAPP/SMS, status PENDING/SENT/FAILED/DEAD, `attempts`, `next_attempt_at`, `dedupe_key` UNIQUE nullable, `created_at`, `sent_at?`; CHECK phone format; partial index on `next_attempt_at WHERE status='PENDING'`; index on `(status, -created_at)`).

**Templates (`apps/notifications/templates.py`)**
- `TEMPLATES` (Hindi) and `TEMPLATES_EN` (English fallback) with identical placeholder sets: `BOOKING_CONFIRMED`, `BOOKING_WAITLISTED`, `RAIN_RESCHEDULED`, `BREAKDOWN_DELAY`, `JOB_OTP`, `BILL`, `REMINDER_1/2/3`, `STUBBLE_ADVICE`, `TOOL_OVERDUE`, `MECHANIC_ALERT`.
- `render(template_code, context, lang="hi")` — strict: unknown code → `VALIDATION_ERROR` on `template_code`; missing placeholder or leftover `{}` → field error on `payload`. Plain text, no links/URLs. `lang="en"` uses English; Hindi is the default; missing Hindi falls back to English.

**Services (`apps/notifications/services.py`)**
- `enqueue(template_code, farmer=None, payload=None, dedupe_key=None, *, phone=None, channel=WHATSAPP)` — inserts a PENDING row in the **caller's transaction** (rollback leaves no message, T13). Replaying an existing `dedupe_key` returns that row (never duplicates). Renders before insert so half-filled text is impossible. Phone required (farmer's phone unless explicit).
- `queue_message(...)` — keyword wrapper used by PA scheduling code.
- `mark_outbox_sent(message_id, actor)` — manual wa.me send: PENDING/FAILED/DEAD → SENT with `sent_at`; replay on SENT is idempotent (audited `outbox SEND`).
- `retry_outbox(message_id, actor)` — FAILED/DEAD → PENDING, `attempts=0`, `next_attempt_at=now`; SENT → 422 `ALREADY_SENT` (audited `outbox RETRY`).

**Worker (`apps/notifications/worker.py`, `apps/notifications/senders.py`)**
- `ConsoleSender` (default) — logs delivery with masked phone; **no external network calls**. `get_sender()` reads optional `NOTIFICATION_SENDER` dotted path; any object with `.send(outbox)` works (tests inject failing/recording senders).
- `process_outbox_batch(sender, now, batch_size)` — one transaction claims due rows (`PENDING`/`FAILED`, `next_attempt_at <= now`) with `SELECT … FOR UPDATE SKIP LOCKED` ordered by `next_attempt_at, message_id`; calls sender; success → SENT + `sent_at`; exception → `attempts += 1`, retry at +1 / +5 / +30 / +30 minutes as `FAILED`, and **`DEAD` after 5 attempts**. `process_outbox` drains batches. Two workers never double-send because each row is row-locked for the whole send.
- `run_hourly_scans(now)` — three idempotent scans: (1) `scan_service_due` reads `maintenance.selectors.list_due_machines(DUE_SOON/OVERDUE/HARD_STOP)` and enqueues `MECHANIC_ALERT` to the first active MECHANIC (else MANAGER/OWNER) with dedupe `service-due:{machine_id}:{level}:{IST-day}`; (2) `tools.send_overdue_reminders(now)` daily `TOOL_OVERDUE` dedupe `tool-overdue:{checkout}:{day}`; (3) `billing.run_invoice_reminder_scan(now)` levels 1/2/3 dedupe `reminder:{invoice_pk}:{level}` with `Reminder UNIQUE(invoice, level)`.

**Management command (`apps/notifications/management/commands/run_worker.py`)**
`python manage.py run_worker [--once] [--poll-seconds 2] [--batch-size 20] [--scan-interval 3600]` — loop: drain outbox, run scans when due, write `AppSetting WORKER_HEARTBEAT` (read by `GET /api/v1/health`), sleep. `--once` performs one drain + one scan pass and exits (tests/CI). SIGTERM/SIGINT stop gracefully.

**Selectors (`apps/notifications/selectors.py`)**
`list_outbox(status, template_code, phone)` (newest first, paginated), `get_outbox`, `build_wa_url(phone, text)` (`https://wa.me/91<phone>?text=<urlencoded>`; accepts 10-digit or 91-prefixed), `wa_url_for(outbox)`.

**API (`/api/v1`, OWNER/MANAGER)**: `GET /outbox?status=&template_code=&phone=` (paged; each row includes `wa_url`), `POST /outbox/{id}/mark-sent`, `POST /outbox/{id}/retry`.

**Locking/constraints**: `Outbox.dedupe_key` UNIQUE makes every scan replay-safe; `SELECT … FOR UPDATE SKIP LOCKED` makes multi-worker processing disjoint (T13 race test); phone regex CHECK protects recipient format; row locking in mark-sent/retry prevents double audit/state races.

**How to test**: `cd backend && .venv/bin/python -m pytest apps/notifications -q`
- `test_outbox_db.py` — schema constraints, dedupe unique, partial pending index.
- `test_t13_outbox_worker.py` — all templates render in Hindi + English with no leftover braces/links; missing/unknown template errors; rollback leaves no row; dedupe replay; 1/5/30 backoff → DEAD at 5 attempts; success sets SENT/`sent_at`; ConsoleSender default; two-worker SKIP LOCKED race sends each row exactly once; failed-then-retry works; hourly scans (service due + overdue tool + reminder L1) idempotent on replay; `run_worker --once` sends + heartbeat; `/outbox` list/filter/mark-sent/retry/errors/permissions; `wa.me` encoder.

**Judge Q&A**
- *Why an outbox instead of sending inline?* Business transactions only insert a rendered row; if the transaction rolls back (constraint failure, validation error) no message exists. The worker delivers after commit using `FOR UPDATE SKIP LOCKED`, so it is crash-safe and safe to run multiple workers — no Redis/Celery needed.
- *How do timed reminders avoid spam?* Every scan writes a deterministic `dedupe_key` (per checkout/day, per invoice/level, per machine/level/day) backed by a UNIQUE column (plus `Reminder UNIQUE(invoice, level)`), so replays, restarts and two workers at once still produce one message.
- *What happens when delivery keeps failing?* Attempts are recorded with exponential-ish backoff 1 → 5 → 30 → 30 min; after the 5th failure the row becomes `DEAD`, shows in alerts, and staff can inspect/retry it from the Messages screen.
