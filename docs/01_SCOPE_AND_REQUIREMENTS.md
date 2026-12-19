# 01 Scope & Requirement Trace

Tiers: **P0** must exist and be demoable by ~02:00. **P1** by ~07:00. **P2** only if time; else show as slide. Cut from the bottom.

| ID | Tier | Feature | PS scene | Acceptance criteria (testable) |
|---|---|---|---|---|
| F01 | P0 | Intake inbox: log call / missed call / WhatsApp voice (audio ref) / walk-in; one-click convert to booking | Calls before monsoon | Row is created before anything else can fail; missed call with unknown phone is kept; convert pre-fills farmer by phone |
| F02 | P0 | Farmer + village + field master; bigha/acre/ha → acres once; returning farmer lookup by phone; field reused | Calls | `GET /farmers/lookup?phone=` returns fields; new field stores claimed value+unit+factor; 12 bigha at 0.25 → 3.00 acres |
| F03 | P0 | Booking create + validation + Hindi confirmation in outbox | Calls | Window, crop, service rules enforced; confirmation text rendered from template; token no. issued |
| F04 | P0 | Fleet catalog: machines, implements, operators, rates, operator leave | After rain | Leave blocks allocation; OUT_OF_SERVICE machines excluded |
| F05 | P0 | Scheduler: allocator + manual assign + resource schedule board (free/busy, travel gaps) | After rain | 20 seed-drill bookings vs 8 tractors fill calendar; staff see free machine/operator per day |
| F06 | P0 | Public fair queue + priority override requiring reason (≥10 chars, OWNER/MANAGER) shown publicly | After rain | Order = (priority_tier, queue_ts); override logged and visible; no phone numbers public |
| F07 | P0 | DB-enforced no double-booking (machine, implement, operator) + race test | After rain | 50 parallel requests, exactly 1 wins, 49 get 409 SLOT_TAKEN; 1-min overlap rejected; back-to-back (outside buffer) allowed |
| F08 | P0 | Group (sarpanch) bulk booking fan-out + agreed group rate | Calls/After rain | 20 children share parent queue_ts, scheduled village-clustered, priced at group rate |
| F09 | P0 | Operator PWA: today's jobs, start/finish (meter, area, photo), idle, diesel, farmer confirm (tap/OTP), offline queue | Black soil | Works in airplane mode; sync is idempotent; unsynced badge; photo ≤150 KB |
| F10 | P0 | Billing: pricing engine, one invoice per confirmed job, payments (cash/UPI/after-harvest), ledger, farmer statement | Owner | Bill lines show hours/acres; idle rule applied; overpayment rejected; retry doesn't double-pay |
| F11 | P0 | Owner dashboard: income/cost/profit per machine, utilisation, idle machines, dues by village (aging), today/week/season; CSV export | Owner | Numbers reconcile with ledger in tests |
| F12 | P0 | Auth (JWT), roles, object-level permissions, audit log | all | Operator sees only own assignments; farmer role can't read others |
| F13 | P1 | Small tools: checkout/return, condition in/out, ₹1,000 deposit, late days charged separately, damage from deposit, refund, overdue board, 40-sprayer morning | Whitefly | Partial unique index blocks double checkout; settlement math per docs/04 §Tools |
| F14 | P1 | Maintenance by engine hours: DUE_SOON/OVERDUE, breakdown flow, mechanic alert, re-queue with original queue_ts, farmers notified | Wheat/March | Breakdown cancels future assignments, bookings → WAITLISTED keep queue_ts, outbox rows created |
| F15 | P1 | Rain/weather hold & replan | After rain | Affected assignments cancelled, bookings keep place, allocator rerun, Hindi notice |
| F16 | P1 | Dues reminders (levels 1/2/3) + plain-text Hindi bill/receipt | Owner | UNIQUE(invoice, level); text is self-contained, no links |
| F17 | P1 | Diesel anomaly view | Black soil | Fill >1.5× machine median or fill with no job is flagged |
| F18 | P1 | Straw-reaper follow-up suggestion after combine job (farmer can decline) | Wheat | REQUESTED booking within 3 days created on combine CONFIRMED |
| F19 | P1 | Hindi UI toggle (i18next) on operator screens + farmer-facing text | Calls | Language switch persists |
| F20 | P2 | Spare parts stock, reorder report, part usage on breakdown | Wheat | qty never <0 (CHECK + atomic decrement) |
| F21 | P2 | Operator pay (hours × wage) screen | Owner | Entry per confirmed job (created in P0), screen P2 |
| F22 | P2 | Subsidy claim tracker (show cap note) + loan/EMI view | Owner | EMI in running cost |
| F23 | P2 | Combine daily 60-second checklist; "hours OR season" service trigger | research | Run logged per machine/day |
| F24 | P2 | DPDP consent log (Hindi text, purpose, version) | research | Consent row on farmer create |
| F25 | P2 | PDF export, public tracking by token+last4 | Owner | CSV is minimum |

## Out of scope (state this explicitly to judges)
Native app, IoT/GPS hardware, DLT SMS, voice-to-booking bot, GST engine, online payments, multi-tenant, maps with live tiles.

## Cross-cutting requirements (every feature)
Validated inputs with field-level errors · responsive layout (360 px phone → 1440 px desktop) · loading/empty/error states · consistent palette · keyboard-accessible forms · audit log on privileged mutations · no secrets in repo.
