# 03 Data Model (PostgreSQL, built through Django migrations)

Conventions: BigAutoField PKs; `timestamptz` UTC; money `NUMERIC(12,2)`; enums as `TextChoices` + `CheckConstraint`; every FK indexed; `created_at` on mutable business rows. First migration of `common`: `BtreeGistExtension()` (and optional `TrigramExtension()`).
Notation: `*` unique, `→` FK, `?` nullable. Django app in [brackets].

## [accounts]
- **User**(phone* `^[6-9][0-9]{9}$`, name, role∈OWNER|MANAGER|OPERATOR|MECHANIC|FARMER, is_active, password(argon2)) USERNAME_FIELD=phone.
- **AuditLog**(actor→User?, entity, entity_id, action, before JSONB?, after JSONB?, reason?, request_id UUID?, at) idx(entity, entity_id), idx(at).
- **AppSetting**(key PK, value JSONB, description). See §Config.

## [farmers]
- **Village**(name, district='Indore', lat?, lng?, bigha_acres? , UNIQUE(name,district)). `bigha_acres` = per-village override.
- **TravelTime**(from→Village, to→Village, minutes≥0, PK(from,to), CHECK from≠to). Seeded from haversine ÷ 25 km/h + 10 min; staff can edit.
- **UnitConversion**(district, from_unit∈BIGHA|ACRE|HECTARE, acres_per_unit>0, PK(district,from_unit)). Resolution order: Village.bigha_acres → UnitConversion(district) → 400 error "bigha factor not configured".
- **Farmer**(user→User? 1-1, name 2–80, phone* regex, village→, language='hi', created_at).
- **Field**(farmer→, village→, label, area_acres NUMERIC(8,2) CHECK >0 AND ≤500, entered_value?, entered_unit?, factor_used?, lat?, lng?, UNIQUE(farmer,label)). **Saved once in acres**; entered_* + factor are audit only.
- **FarmerGroup**(name, leader→Farmer?, village→?). **GroupMember**(group, farmer, PK pair).
- **FarmerConsent**(farmer→, purpose, text_version, method∈VERBAL|SCREEN, given_at, recorded_by→) [P2].

## [catalog]
- **ServiceType**(code*: TRACTOR_ROTAVATOR|SEED_DRILL|COMBINE|STRAW_REAPER|SMALL_TOOL, name, name_hi, pricing_unit∈HOUR|ACRE|DAY, base_rate≥0, needs_power_unit bool, implement_type?∈ROTAVATOR|SEED_DRILL|REAPER, needs_operator bool, est_acres_per_hour?, is_agricultural bool=true, active bool).
- **GroupRate**(group→, service_type→, rate≥0, valid_from, valid_to?, PK(group,service_type,valid_from)).
- **Machine**(asset_code* e.g. TRC-01, kind∈POWER_UNIT|IMPLEMENT|SELF_PROPELLED, machine_type∈TRACTOR|ROTAVATOR|SEED_DRILL|COMBINE|STRAW_REAPER, status∈AVAILABLE|OUT_OF_SERVICE|RETIRED, engine_hours≥0, service_interval_hours?, last_service_hours≥0, purchase_cost?, purchased_on?, home_village→?). Implements have NULL interval.
- **Operator**(user→User? 1-1, name, hourly_wage≥0, home_village→?, is_active).
- **OperatorUnavailability**(operator→, period TSTZRANGE, reason, **EXCLUDE** USING gist (operator WITH =, period WITH &&)).

## [scheduling]
- **Booking**(token_no IDENTITY*, farmer→, field→, service_type→, group→?, parent→Booking?, crop∈SOYBEAN|WHEAT|OTHER?, window_start, window_end, est_acres?, est_hours?, source∈CALL|MISSED_CALL|WHATSAPP_VOICE|WALK_IN|APP, priority_tier∈{1,2,3} default 2, status∈REQUESTED|WAITLISTED|CONFIRMED|IN_PROGRESS|COMPLETED|CANCELLED|NO_SHOW, queue_ts default now() (fairness key), notes?, version INT default 1 (optimistic lock), created_by→, created_at, CHECK window_end>window_start). idx(service_type,status,priority_tier,queue_ts), idx(farmer,created_at desc).
- **IntakeRequest**(channel∈CALL|MISSED_CALL|WHATSAPP_VOICE|WALK_IN, phone, note?, audio_ref?, received_at, status∈OPEN|CONVERTED|CLOSED, booking→?, handled_by→?). Phone is plain text (unknown callers allowed).
- **PriorityOverride**(booking→, from_tier, to_tier, reason CHECK char_length≥10, approved_by→ (OWNER/MANAGER), at). Public in queue log.
- **Assignment**(booking→, machine→Machine? (tractor/combine), implement→Machine?, operator→?, work_period TSTZRANGE, blocked_period TSTZRANGE (= work padded by HANDLING_BUFFER_MIN each side), status∈CONFIRMED|IN_PROGRESS|DONE|CANCELLED (+HELD|EXPIRED reserved, unused in P0), cancel_reason?, created_at).
  Constraints: `CHECK (blocked_period @> work_period)`; `CHECK (machine_id IS DISTINCT FROM implement_id)`;
  `EXCLUDE USING gist (machine_id WITH =, blocked_period WITH &&) WHERE (status IN ('HELD','CONFIRMED','IN_PROGRESS') AND machine_id IS NOT NULL)` name `no_machine_overlap`; same for `implement_id` (`no_implement_overlap`) and `operator_id` (`no_operator_overlap`). idx(booking). Machine/implement kind compatibility enforced in service (+ optional trigger P2).
  Django: `ExclusionConstraint(name=…, expressions=[("machine", RangeOperators.EQUAL), ("blocked_period", RangeOperators.OVERLAPS)], condition=Q(status__in=[…], machine__isnull=False))`.

## [operations]
- **Job**(assignment→ 1-1, client_uuid UUID*, status∈STARTED|AWAITING_CONFIRMATION|CONFIRMED|DISPUTED|BILLED|CANCELLED, started_at, ended_at?, start_hour_meter, end_hour_meter?, claimed_area_acres? (snapshot of field.area_acres), recorded_area_acres? CHECK >0, area_method∈OPERATOR_ESTIMATE|GPS_WALK|FARMER_CLAIM?, start_lat/lng?, end_lat/lng?, start_meter_photo?, finish_photo?, confirmed_by_farmer_at?, confirm_method∈ON_SCREEN|OTP|STAFF_OVERRIDE?, otp_hash?, otp_expires_at?, discrepancy_flag bool, meter_gap_flag bool, dispute_note?, resolved_by→?, resolution_note?, final_area_acres? (set on dispute resolution), CHECK end_hour_meter ≥ start, CHECK ended_at ≥ started_at).
- **IdleEvent**(job→, client_uuid*, minutes>0, reason∈STUCK_IN_SOIL|WEATHER|BREAKDOWN|FARMER_DELAY|OTHER, billable bool?, decided_by→?, note?). Non-billable default by reason (docs/04).
- **FuelLog**(machine→, job→?, client_uuid*?, litres>0, cost≥0, hour_meter_at_fill?, filled_by→User, filled_at). `job` NULL = store fill.

## [tools]
- **ToolItem**(asset_code*, tool_type∈BATTERY_SPRAYER|WATER_PUMP|OTHER, status∈IN_STORE|CHECKED_OUT|UNDER_REPAIR|RETIRED, deposit default 1000).
- **ToolCheckout**(tool→, farmer→, out_at, due_at>out_at, in_at?, out_condition∈GOOD|MINOR_WEAR|DAMAGED, in_condition?∈GOOD|MINOR_WEAR|DAMAGED|LOST, condition_notes?, deposit_held≥0, days_late?, late_fee?, damage_charge?, refund_amount?, checked_out_by→, checked_in_by→?).
  **Partial UNIQUE (tool) WHERE in_at IS NULL** `one_open_checkout_per_tool`; idx(due_at) WHERE in_at IS NULL.

## [maintenance]
- **ServiceRecord**(machine→, kind∈SCHEDULED|REPAIR, done_at_hours, done_on, cost≥0, notes?, mechanic→User?). Saving a SCHEDULED one updates `Machine.last_service_hours`.
- **Breakdown**(machine→, job→?, reported_by→, reported_at, description, required_part→SparePart?, status∈OPEN|MECHANIC_ASSIGNED|PART_WAITING|RESOLVED, resolved_at?).
- **SparePart**(name, part_no*, qty_on_hand CHECK ≥0, reorder_level≥0, unit_cost?). **PartUsage**(part→, machine→, qty>0, breakdown→?, used_on).
- **SubsidyClaim**(machine→, scheme, percent=40, eligible_cost, claim_amount, cap_note?, status∈DRAFT|FILED|APPROVED|RECEIVED|REJECTED, filed_on?, received_on?). **Loan**(machine→, emi_amount, due_day 1–28, remaining_emis≥0).
- **ChecklistRun**(machine→, run_date, items JSONB, done_by→, UNIQUE(machine,run_date)) [P2].

## [billing]
- **Invoice**(invoice_no* `DAR-YYYY-NNNNNN` from DB sequence, farmer→, job→? UNIQUE, checkout→? UNIQUE, issue_date, due_date, total≥0, status∈UNPAID|PARTIAL|PAID|VOID, CHECK job IS NOT NULL OR checkout IS NOT NULL). No GST column.
- **InvoiceLine**(invoice→ cascade, description, quantity≥0, unit∈HOUR|ACRE|DAY|FLAT, rate, amount). Invoice.total = Σ lines (service-enforced + test).
- **Payment**(invoice→, amount>0, method∈CASH|UPI|BANK|AFTER_HARVEST_SETTLEMENT|DEPOSIT, reference?, paid_at, received_by→, idempotency_key UUID*). UPI requires reference (service).
- **LedgerEntry**(farmer→, account∈DUES|DEPOSIT, entry_type∈INVOICE|PAYMENT|DEPOSIT_RECEIVED|DEPOSIT_APPLIED|DEPOSIT_REFUNDED|ADJUSTMENT, amount NUMERIC(12,2), ref_type?, ref_id?, created_at, created_by→). **Append-only: trigger raises on UPDATE/DELETE.** Sign: DUES + = farmer owes; DEPOSIT + = we hold for farmer. idx(farmer, created_at).
- **Reminder**(invoice→, level, sent_at, UNIQUE(invoice,level)).
- **OperatorTimeEntry**(operator→, job→ UNIQUE, hours, rate, amount, pay_period 'YYYY-MM', paid_on?).
- **Expense**(machine→?, category∈FUEL|SERVICE|PARTS|EMI|WAGES|OTHER, amount≥0, incurred_on, ref_type?, ref_id?).

## [notifications]
- **Outbox**(farmer→?, phone, template_code, payload JSONB, rendered_text, channel∈WHATSAPP|SMS default WHATSAPP, status∈PENDING|SENT|FAILED|DEAD, attempts, next_attempt_at, dedupe_key* ?, created_at, sent_at?) partial idx on next_attempt_at WHERE status='PENDING'. Rendered Hindi text is stored (what was sent is auditable).

## [reporting] SQL views (created by RunSQL migrations)
`v_machine_pnl` (income/cost per power-unit/self-propelled machine, by period) · `v_implement_usage` · `v_utilization` · `v_dues_by_village` (buckets 0–30, 31–60, 60+ days since issue) · `v_fuel_anomalies` · `v_alerts` (service due/overdue, tools overdue, open breakdowns, discrepancies, DEAD outbox).

## Cross-table invariants (each has a test)
1. No two active assignments overlap on machine, implement, or operator (DB).
2. A tool has ≤1 open checkout (DB).
3. `spare_parts.qty_on_hand ≥ 0` (DB).
4. Ledger rows are immutable (DB trigger). Σ DUES(farmer) = Σ invoices − Σ payments (test).
5. One invoice per job; one payment per idempotency_key (DB).
6. Invoice.total = Σ lines; Σ payments ≤ total (service + test).
7. Job meter end ≥ start, delta ≤ MAX_JOB_HOURS (service).
8. Booking window end > start (DB).

## Triggers (RunSQL)
```sql
CREATE FUNCTION forbid_ledger_mutation() RETURNS trigger AS $$
BEGIN RAISE EXCEPTION 'ledger is append-only'; END; $$ LANGUAGE plpgsql;
CREATE TRIGGER ledger_immutable BEFORE UPDATE OR DELETE ON billing_ledgerentry
FOR EACH ROW EXECUTE FUNCTION forbid_ledger_mutation();
CREATE SEQUENCE invoice_no_seq;
```
(Django TestCase flushes with TRUNCATE, which does not fire row triggers.)

## Config (AppSetting defaults, seeded by migration)
HANDLING_BUFFER_MIN=30 · WORKDAY_START="06:00" · WORKDAY_END="18:30" · MAX_JOB_HOURS=16 · MAX_BOOKING_HOURS=12 · MIN_BILLABLE_HOURS=1.0 · HOUR_ROUNDING=0.25 · DISCREPANCY_PCT=15 · GPS_TOLERANCE_PCT=10 · METER_GAP_HOURS=1.0 · SERVICE_DUE_SOON_HOURS=20 · SERVICE_HARD_STOP_EXTRA_HOURS=100 (design doc suggested 25; PS shows a harvester 80 h overdue still working, so default must exceed 80; owner-configurable) · TOOL_DEPOSIT=1000 · TOOL_DAILY_RATE=300 · TOOL_LATE_FEE_PER_DAY=300 · TOOL_MAX_UNPAID=2000 · REMINDER_DAYS=[0,7,21] · INVOICE_DUE_DAYS=30 · OTP_TTL_MIN=15 · TRAVEL_SPEED_KMPH=25 · TRAVEL_PAD_MIN=10 · REAPER_FOLLOWUP_DAYS=3 · DASHBOARD_SEASON_START="06-15" (soybean) / "11-01" (wheat) · ROUNDING=ROUND_HALF_UP.
