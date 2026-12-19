# 11 Demo, Pitch & Judge Q&A

## 60-second pitch
Dharti Agri Rentals serves 1,200 farmers with 8 tractors and a diary only the manager can read. The real bug isn't booking: it's **no proof and no fairness**: requests get forgotten, queue jumping, "12 bigha vs 3 acres", diesel that vanishes, dues in a khata. We built the owner's backbone: every call/missed call is captured, bookings join a **fair public queue**, the **database itself** guarantees a machine, implement or operator is never double-booked, operators record meter + area + photo offline, the farmer confirms on that screen, and the **bill follows from the proof**. The owner sees income, cost and profit per machine, utilisation, and dues by village. Farmers need no app: Hindi text confirmations. Local PostgreSQL, no cloud lock-in.

## 6-minute demo (all four present; reset with `make reset`)
1. **Intake (D/A)**: missed call logged → convert in one click; "12 bigha" → 3.00 acres stored once; Hindi confirmation in the phone mock.
2. **Rain rush (A)**: 20 seed-drill bookings, calendar fills, public queue; try to jump queue → reason required → appears in public log.
3. **Race (A)**: `make race`: 50 simultaneous requests, 1 winner, 49 clean 409s; show the `EXCLUDE` constraint in psql.
4. **Field day (B)**: operator phone in airplane mode: start meter, idle 60 min (stuck in black soil), finish with area+photo, farmer confirms → reconnect → sync → bill with idle excluded and rule shown; claimed vs recorded side by side.
5. **Tools (B)**: sprayer returned 3 days late and cracked: late fee billed, damage from deposit, refund computed; overdue board.
6. **Breakdown (B)**: snapped belt → machine OUT_OF_SERVICE, mechanic alerted, 3 waiting farmers re-queued with original places and notified in Hindi.
7. **Money (C)**: partial UPI payment, village dues, owner dashboard: which machine earned, which sat idle; export CSV.
8. **Close (A)**: layers (DB constraints, services, tests, audit log), scale path.

## Likely judge questions
- **"Farmers don't have smartphones."** They don't need one: a call/missed call/WhatsApp creates the booking, a plain Hindi text confirms it, the operator's phone captures proof, the farmer taps confirm on the operator's screen. Research: calls/chat beat specialised apps; household smartphone ownership is high nationally but individual readiness varies.
- **"Why not Odoo Rental / Khatabook?"** Generic rental modules don't model tractor+implement+operator conflicts, village travel, fair public queues, proof-based billing or engine-hour maintenance; Khatabook handles credit reminders but not dispatch. Our model is ERP-shaped and can map to Odoo partners/orders/invoices.
- **"How accurate is GPS/area?"** Not exact: studies show ~±10% error on small plots, so we store claimed, converted and recorded values side by side, flag >15% gaps, and have a manager dispute flow. Billing uses confirmed values.
- **"What is real vs mocked?"** Real: schema, constraints, scheduling, queue, pricing, ledger, validation, dashboard, offline sync. Mocked: WhatsApp/SMS delivery (outbox + wa.me), UPI (reference only), travel times (haversine matrix), voice transcription (not built).
- **"How does the DB prevent double booking?"** `EXCLUDE USING gist (machine WITH =, blocked_period WITH &&) WHERE active`: plus row locks and an app check. Show race test.
- **"What if the phone is offline/storage evicted?"** Dexie queue written before network, `persist()`, compressed photos, unsynced badge, idempotent server; honest note: low-end Android storage is the residual risk.
- **"How does it scale?"** Stateless API behind a load balancer, SKIP LOCKED workers, read replica for reports, partition ledger/audit, outbox → broker.
- **"Is the bigha factor right?"** Configurable per village/district; seeded placeholder; sizes vary widely across sources; to confirm with owner/patwari.
- **"Why Django/Postgres?"** Exclusion constraints, migrations, admin; local; matches Odoo's Python stack.
- **"Where did AI help?"** Be ready to open any module doc and explain its service, locking and tests.

## Honesty lines for the pitch
Unvalidated items are hypotheses (WhatsApp vs voice-only mix, operator handsets, local bigha). We deliberately did not build IoT sensors, DLT SMS, or voice-to-booking.
