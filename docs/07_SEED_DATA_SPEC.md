# 07 Seed Data Spec (`manage.py seed_demo`, deterministic: `random.Random(2612)`)

Seeding goes through the ORM/bulk_create into Postgres (not JSON the UI reads). `demo_reset` = flush business data + reseed in seconds. Mark as demo data (names synthetic).

**Reference:** 1 district (Indore). **40 villages** with synthetic coordinates in a 8–45 km ring around Indore centre (22.7196, 75.8577); use real village-style names (e.g., Sanwer, Depalpur, Hatod, Betma, Gautampura, Mhow, Simrol, Kampel, Palda, Nainod, Tillor, Rangwasa, Bangarda, Limbodi, Barlai, Bicholi, Machal, Chorral, Piwdai, Ralamandal …; fill to 40) and note "coordinates approximate/synthetic". `TravelTime` for all pairs from haversine (25 km/h + 10 min). `UnitConversion(Indore, BIGHA)=0.25` **placeholder** (matches PS example 12 bigha ≈ 3 acres; owner to confirm); 3 villages with overrides (0.31, 0.20, 0.25).
**Users (password `demo1234`):** OWNER 9876500001, MANAGER 9876500002, MECHANIC 9876500003, 10 OPERATORS 98765001xx.
**Fleet:** TRC-01..08 (POWER_UNIT; hours 800–2400; interval 250); ROT-01..08 (IMPLEMENT; assumption: one per tractor); SD-01..05; CMB-01, CMB-02 (SELF_PROPELLED; interval 250); SR-01, SR-02 (IMPLEMENT, tractor-mounted: assumption). Rates: 1000/h, 900/ac, 2000/ac, 300/day; `est_acres_per_hour`: rotavator 1.0, seed drill 3.0, combine 2.5, reaper 2.0 (placeholders). Straw reaper rate placeholder ₹700/acre (PS gives none).
**Tools:** 30 battery sprayers SPR-001..030 + 10 water pumps PMP-001..010 (deposit 1000). (More than 8 pumps so the "40 sprayers" scene still shows contention.)
**Farmers:** 1,200 across villages (Zipf-ish distribution), 1–3 fields each (acres 0.5–12 log-normal; ~15% stored from bigha entries). 6 farmer groups incl. "Sanwer Sarpanch Group" (20 families, group rate seed drill ₹850/acre).
**History (so dashboard is rich on first load):** ~600 completed jobs over the last season with invoices/payments (60% paid cash/UPI, 25% partial, 15% unpaid across 6 villages, aging mix), ledger consistent, fuel logs (a few anomalies), service records.
**Demo scenarios (named, idempotent):**
1. **Rain week:** 20 competing SEED_DRILL bookings across 2 days from 12 villages (2 in the sarpanch group); 2 operators have leave (`gone to sow own fields`); 1 booking wants to jump the queue.
2. **Black soil job:** assignment for 06:00 tractor+rotavator, field claimed 12 bigha → 3.00 ac; operator will record 3.0 ac with 60 min `STUCK_IN_SOIL`.
3. **Whitefly morning:** 40 pending sprayer requests (tools 30 sprayers) incl. one overdue pump (7 days) and one sprayer returning 3 days late with `DAMAGED`.
4. **Harvest breakdown:** CMB-01 `hours_since_service = interval + 80`, has an IN_PROGRESS job and 3 farmers queued behind it; CMB-02 booked solid; spare belt qty 0.
5. **Owner day:** dues spread so `v_dues_by_village` has all aging buckets; one machine intentionally idle (low utilisation), one loss-making.
6. Missed-call intake items (5) and one WhatsApp voice (audio ref placeholder file).
`seed_demo --small` = 120 farmers for fast tests.
