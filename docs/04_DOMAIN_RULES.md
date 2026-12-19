# 04 Domain Rules & Algorithms (authoritative)

## 4.1 Booking creation (services: `scheduling.create_booking`)
1. Intake row exists first (`IntakeRequest`) for any call/missed call/voice/walk-in. Missed calls need no farmer.
2. Find farmer by phone else create (validate). Reuse or create `Field`: convert entered value → acres via factor (village override → district default); store once.
3. Compute `est_acres` (field area) and `est_hours`: HOUR service → provided hours or area ÷ est_acres_per_hour; ACRE service → area ÷ est_acres_per_hour; round up to 0.5 h. Reject if `est_hours > MAX_BOOKING_HOURS` ("split into two bookings").
4. Validate (docs/05 §Validation). Insert `REQUESTED`, `queue_ts=now()`.
5. Call allocator for this booking → `CONFIRMED` (assignment) or `WAITLISTED` (+ position, ETA).
6. Same transaction: Outbox rows (`BOOKING_CONFIRMED` or `BOOKING_WAITLISTED`). Worker sends after commit.
Group booking: parent (group, window, service) → one child per member field; children inherit parent `queue_ts`; priced with `GroupRate` valid on job date; allocation order within equal queue_ts = (village, id) to cluster travel.

## 4.2 Conflict prevention (3 layers; all required)
1. App check (friendly 409/422). 2. `SELECT … FOR UPDATE` on machine/implement rows (ordered by id) then operator row. 3. DB `EXCLUDE` constraints. Catch `IntegrityError` naming `no_*_overlap` → `SlotTakenError` → HTTP 409 `SLOT_TAKEN` + up to 3 alternatives from `availability`. `blocked_period = work_period ± HANDLING_BUFFER_MIN`. Back-to-back jobs are allowed only if their padded periods don't overlap (document in tests).
Service checks inside the lock: machine AVAILABLE and under hard stop; machine/implement/operator types compatible with service; operator active, not on leave (`OperatorUnavailability`); work inside workday bounds; travel feasibility (4.4).

## 4.3 Fair allocator (`scheduling.run_allocator(service_type=None, from_date=None)`)
Deterministic and idempotent. Order waiting bookings by `(priority_tier ASC, queue_ts ASC, village, id)`.
Required bundle per service: TRACTOR_ROTAVATOR = tractor + ROTAVATOR + operator; SEED_DRILL = tractor + SEED_DRILL + operator; STRAW_REAPER = tractor + REAPER + operator; COMBINE = combine + operator.
For each booking, for each day in window (earliest first), for each candidate bundle: compute the earliest free gap ≥ `est_hours` (+ buffers) within workday after subtracting existing blocked periods, leave, and travel time to/from neighbouring jobs; pick earliest start; tie-break least added travel, then operator whose home village is nearest, then asset_code. Try `confirm_assignment`; on `SlotTakenError` try next candidate. If none: `WAITLISTED` with `estimated_start` = earliest feasible start found when ignoring window end (fall back "unknown"). Triggers: new booking, cancellation, breakdown, weather hold, operator leave added, manual `POST /scheduling/rerun`.
Public queue (`GET /queue?service=`) lists token, village, service, position, status, ETA, priority_tier; **no phone/name beyond first name**. `POST /bookings/{id}/priority` requires `PriorityOverride` (reason ≥10 chars, OWNER/MANAGER) and is shown in the public log.

## 4.4 Travel time
Gap between consecutive jobs of the same machine or operator ≥ `travel_minutes(prev.village → this.village)` from `TravelTime`, else haversine ÷ `TRAVEL_SPEED_KMPH` + `TRAVEL_PAD_MIN`. Same check toward the next job. Schedule board shows travel as hatched blocks.

## 4.5 Rain / weather hold (`scheduling.apply_weather_hold(date_from, date_to, village_ids?, reason)`)
CONFIRMED (not started) assignments in range → `CANCELLED(reason='WEATHER')` (constraint frees the slot). Their bookings → `WAITLISTED` **keeping original queue_ts**. Re-run allocator. Outbox `RAIN_RESCHEDULED` per farmer. Audit row.

## 4.6 Job state machine (`operations.*`)
`STARTED → AWAITING_CONFIRMATION → CONFIRMED → BILLED`; `AWAITING_CONFIRMATION → DISPUTED → (manager resolves) → CONFIRMED`; `CANCELLED`.
- `start_job`: idempotent on `client_uuid`; assignment+booking → IN_PROGRESS. Set `meter_gap_flag` if |start_meter − machine.engine_hours| > METER_GAP_HOURS. Snapshot `claimed_area_acres = field.area_acres`.
- `record_idle`, `record_fuel`: idempotent on `client_uuid`. Idle default billability: STUCK_IN_SOIL, BREAKDOWN, WEATHER → non-billable; FARMER_DELAY, OTHER → billable. Staff may override with logged reason.
- `finish_job`: end meter ≥ start, delta ≤ MAX_JOB_HOURS; recorded area >0 (warn >120% of claimed); photo JPEG/PNG ≤5 MB. Set `discrepancy_flag` if |recorded − claimed| ÷ claimed > DISCREPANCY_PCT. Status → AWAITING_CONFIRMATION. Create OTP message (`JOB_OTP`) if method OTP requested.
- `confirm_job` (farmer on-screen tap or OTP; STAFF_OVERRIDE needs reason): in **one transaction** update `Machine.engine_hours`, create `OperatorTimeEntry` (hours = wall-clock started→ended rounded to 0.25, operators are paid for stuck time), run `price_job`, create Invoice + lines, DUES ledger entry, Outbox `BILL`, check service-due, create reaper suggestion if COMBINE (4.9), mark assignment DONE, booking COMPLETED, job BILLED.
- `dispute_job` → DISPUTED; `resolve_job` (OWNER/MANAGER, reason ≥10 chars) sets `final_area_acres` and/or non-billable idle override, then continues as confirm with `confirm_method=STAFF_OVERRIDE`. Audit log row with before/after.
Billing basis is always the **confirmed/resolved** values. The saved field area is a reference only. UI shows claimed (with unit), converted acres, recorded acres side-by-side and the note "GPS/estimate may differ ±10% on small plots".

## 4.7 Pricing engine (`billing.price_job`, pure function, unit-tested)
```
rate = group_rate(farmer, service, job_date) or service.base_rate
HOUR: hours = (end_meter − start_meter) − non_billable_idle_hours; qty = max(round_to_nearest(hours, 0.25), MIN_BILLABLE_HOURS)
ACRE: qty = final_area_acres or recorded_area_acres
DAY (tools): qty = rental_days (ceil of (in_at − out_at)/1 day, min 1)
amount = round_half_up(qty × rate, 2)
```
Diesel and operator are included in the rate (PS). One line per job (+ separate idle info line at ₹0 for transparency). `Invoice.due_date = issue_date + INVOICE_DUE_DAYS` (staff may set "after harvest" date). Rounding at line level; total = Σ lines.

## 4.8 Tools (`tools.checkout_tool`, `tools.return_tool`)
Checkout (one tx, row lock on tool): must be IN_STORE; farmer has no overdue open checkout and unpaid dues ≤ TOOL_MAX_UNPAID (staff override with reason); record `out_condition`, `due_at`, `deposit_held=TOOL_DEPOSIT`; ledger `DEPOSIT_RECEIVED` on account DEPOSIT (+1000).
Return: `days_late = max(0, ceil((in_at − due_at)/1 day))`; `rental_days = max(1, ceil((due_at-out_at)/1 day))` (booked period); `rental = rental_days × TOOL_DAILY_RATE`; `late_fee = days_late × TOOL_LATE_FEE_PER_DAY`; `damage_charge` set by staff (0 if GOOD/MINOR_WEAR; LOST = configured replacement value). Invoice lines: rental, late fee, damage. `applied = min(deposit_held, damage_charge)` → create Payment(method DEPOSIT, amount=applied) and ledger `DEPOSIT_APPLIED` (DEPOSIT −applied, DUES −applied). `refund = deposit_held − applied` → ledger `DEPOSIT_REFUNDED` (DEPOSIT −refund). Shortfall (damage > deposit), rental and late fee remain as normal dues. Tool status → IN_STORE (or UNDER_REPAIR if DAMAGED, RETIRED if LOST).
Dashboard widget + `GET /tool-checkouts?overdue=true`: tool, farmer, village, days late. Worker sends `TOOL_OVERDUE` once per day per checkout (dedupe_key).

## 4.9 Maintenance & breakdown
`hours_since_service = engine_hours − last_service_hours`. DUE_SOON ≥ interval − SERVICE_DUE_SOON_HOURS; OVERDUE ≥ interval; HARD STOP ≥ interval + SERVICE_HARD_STOP_EXTRA_HOURS (allocator excludes). Combines also show a "pre-season service" reminder (P2 checklist). Worker scans hourly → alert view + Outbox to mechanic/manager (dedupe per machine per level).
Breakdown (`maintenance.report_breakdown`, one tx): create Breakdown (OPEN), machine → OUT_OF_SERVICE, cancel all future CONFIRMED assignments on it (and IN_PROGRESS one → job CANCELLED/interrupted note), their bookings → WAITLISTED keeping `queue_ts`, run allocator (replacement may auto-move farmers), Outbox: `MECHANIC_ALERT`, `BREAKDOWN_DELAY` to each affected farmer with new ETA. If `required_part` stock is 0 → status PART_WAITING (visible on dashboard). Resolve → machine AVAILABLE, allocator rerun.
Stubble follow-up: on COMBINE job CONFIRMED create a suggested STRAW_REAPER Booking (REQUESTED, source APP, same field, window = +0..REAPER_FOLLOWUP_DAYS) and Outbox `STUBBLE_ADVICE`; farmer/staff may decline (booking CANCELLED reason DECLINED).

## 4.10 Payments, ledger, reminders
`POST /payments` idempotent on `idempotency_key`. In one tx: lock invoice, validate `0 < amount ≤ outstanding`, UPI needs `reference`, insert payment, ledger PAYMENT (DUES −amount), recompute status UNPAID→PARTIAL→PAID. "Pay after mandi sale" = due date + partial payments, method AFTER_HARVEST_SETTLEMENT. Farmer statement = ledger. Reminder job (daily): level 1 at due date, 2 at +7, 3 at +21 for unpaid/partial invoices; `UNIQUE(invoice, level)` and outbox `dedupe_key=reminder:{invoice}:{level}`.

## 4.11 Diesel control
Each fill records machine, job?, litres, cost, meter at fill, who. `v_fuel_anomalies`: litres per engine-hour between consecutive fills per machine vs the machine's median; flag > 1.5× median and any fill with no job. Dashboard "fuel leak watch" list.

## 4.12 Reporting definitions
Income per machine = Σ invoice amounts of confirmed jobs attributed to the **primary machine** of the assignment (tractor or combine); implements are reported in `v_implement_usage` (hours/acres/jobs), not P&L (explicit modelling decision). Running cost = fuel cost + service/repair + parts + EMI (loan EMI prorated to period) + operator wages allocated by job hours. Profit = income − cost. Utilisation = worked hours (Σ job wall-clock hours) ÷ available hours (workday length × days in range, excluding OUT_OF_SERVICE days); idle machines listed explicitly. Dues by village with aging buckets. Ranges: today / week / season (config). CSV export for every metric; PDF is P2.

## 4.13 Notification templates (Hindi; plain text, self-contained, no links; **a Hindi speaker must review before demo**)
- `BOOKING_CONFIRMED`: `नमस्ते {farmer_name}, आपकी बुकिंग #{token_no} पक्की हो गई है।\nसेवा: {service_name}\nतारीख: {date}  समय: {time}\nऑपरेटर: {operator_name} ({operator_phone})\nधरती एग्री रेंटल्स`
- `BOOKING_WAITLISTED`: `नमस्ते {farmer_name}, आपकी बुकिंग #{token_no} कतार में है। आपका नंबर: {position}। अनुमानित तारीख: {eta_date}। तारीख पक्की होते ही हम बताएँगे।`
- `RAIN_RESCHEDULED`: `नमस्ते {farmer_name}, बारिश के कारण आपकी बुकिंग #{token_no} की तारीख बदली गई है। नई तारीख: {date}, समय: {time}। कतार में आपकी जगह वही रहेगी। असुविधा के लिए खेद है।`
- `BREAKDOWN_DELAY`: `नमस्ते {farmer_name}, मशीन खराब होने से आपकी बुकिंग #{token_no} में देरी हो रही है। नई अनुमानित तारीख: {date}। देरी के लिए खेद है।`
- `JOB_OTP`: `आपके खेत का काम पूरा हुआ: {area} एकड़। पुष्टि के लिए यह कोड ऑपरेटर को बताएँ: {otp}`
- `BILL`: `नमस्ते {farmer_name}, बिल {invoice_no} ({date})\nसेवा: {service_name}\nमात्रा: {qty_text}\nदर: ₹{rate}\nइस बिल का कुल: ₹{total}\nआपका कुल बकाया: ₹{balance_due}\nदेय तिथि: {due_date}\nभुगतान: नकद / UPI / फसल बिकने के बाद`
- `REMINDER_1/2/3`: increasing firmness: `...आपका ₹{balance_due} बकाया है (बिल {invoice_no})...`
- `STUBBLE_ADVICE`: `फसल कटाई के बाद पराली न जलाएँ। जलाने पर सरकारी योजना के लाभ और MSP पर फसल बिक्री पर रोक लग सकती है। पराली कटाई (स्ट्रॉ रीपर) के लिए हम {date} के आसपास का समय सुझा रहे हैं। मंज़ूर हो तो बताएँ।` (wording intentionally generic: PS says Kisan Samman Nidhi, research says MP uses a state scheme + MSP; see docs/12)
- `TOOL_OVERDUE`: `नमस्ते {farmer_name}, {tool_name} की वापसी की तारीख {due_date} थी। कृपया लौटाएँ; प्रतिदिन ₹{late_fee} विलंब शुल्क लगेगा।`
- `MECHANIC_ALERT`: `{machine} खराब: {description}. जगह: {village}. जल्दी देखें।`
Templates live in `notifications/templates.py` with English fallbacks; tests assert every placeholder is filled.

## 4.14 Intake channels & voice notes
`WHATSAPP_VOICE` stores `audio_ref` (uploaded file) for playback by the dispatcher; no transcription in scope (optional stretch only).
