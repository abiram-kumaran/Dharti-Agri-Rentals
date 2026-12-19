# tools (owner: B)

**Purpose**: small tools (battery sprayers, water pumps) with deposit, late fee and damage settlement (F13, docs/04 §4.8).
**Tables**: `tools_toolitem` (asset_code unique, tool_type BATTERY_SPRAYER/WATER_PUMP/OTHER, status IN_STORE/CHECKED_OUT/UNDER_REPAIR/RETIRED, deposit≥0, replacement_value?≥0), `tools_toolcheckout` (tool, farmer, out_at, due_at>out_at, in_at?, out_condition, in_condition?, condition_notes, deposit_held≥0, days_late, late_fee, damage_charge, refund_amount, checked_out_by, checked_in_by?, created_at).
**Key functions (P0: schema only — PB implements)**: `checkout_tool` (row lock on tool; IN_STORE; no overdue open checkout; unpaid dues ≤ `TOOL_MAX_UNPAID`; DEPOSIT_RECEIVED ledger +1000), `return_tool` (rental_days, days_late, late fee, damage charge from deposit, refund, invoice lines, payments/ledger entries), overdue board + `TOOL_OVERDUE` outbox once per day per checkout via `dedupe_key`.
**Locking/constraints**: partial `UNIQUE (tool_id) WHERE in_at IS NULL` named `one_open_checkout_per_tool`; partial index `toolcheckout_open_due_idx (due_at) WHERE in_at IS NULL`; CHECKs `due_at > out_at`, `deposit_held >= 0`, `in_at IS NULL OR in_at >= out_at`. Deposit is a liability in the separate DEPOSIT ledger account (D12), not negative dues.
**How to test**: `pytest apps/tools/tests/test_tools_db.py` (double checkout blocked, return frees tool, date/deposit checks); T6 full settlement math lands with PB.
**Judge Q&A**
- *How do you stop one sprayer being checked out twice?* A partial unique index on `(tool_id) WHERE in_at IS NULL`; checkout also locks the tool row `FOR UPDATE`, and the index is the final guard (IntegrityError → `BUSINESS_RULE TOOL_ALREADY_OUT`).
- *Where does the ₹1,000 deposit sit?* In the append-only ledger on account DEPOSIT (+1000 received, −applied for damage, −refunded); it is never mixed with the farmer's DUES balance.
- *How is a late cracked sprayer billed?* Invoice lines rental + late fee (₹300/day default) + damage; deposit covers damage up to what's held, the rest stays as dues, and the unused deposit is refunded.
