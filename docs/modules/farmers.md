# farmers (owner: A)

**Purpose**: farmer master, villages, fields stored once in acres, groups and consent; bigha is configuration (D7).
**Tables**: `farmers_village` (name+district unique, lat/lng, `bigha_acres` override >0), `farmers_traveltime` (PK pair from→to, minutes≥0, CHECK from≠to), `farmers_unitconversion` (district+unit PK, `acres_per_unit`>0), `farmers_farmer` (phone unique regex, name 2–80, village, language, optional user), `farmers_field` (farmer+label unique, `area_acres` >0 ≤500, audit-only `entered_value/unit/factor_used`), `farmers_farmergroup`, `farmers_groupmember` (unique pair), `farmers_farmerconsent` (P2).
**Key functions (P0: schema only — PA implements services/APIs)**: planned `resolve_factor(district, village, unit)` (village override → district default → 400), `create_field` (convert once, store acres + audit snapshot), `lookup_by_phone`, group rates. Seed: 40 villages around Indore, 1,560 travel times, BIGHA placeholder 0.25 with 3 village overrides.
**Locking/constraints**: DB CHECKs on area, factor, phone format, name length, travel self-pair; unique constraints above; FKs PROTECT from farmer/field to bookings (no silent deletes).
**How to test**: `pytest apps/farmers/tests/test_farmers_db.py`; seed assertions in `tests/test_seed.py`.
**Judge Q&A**
- *Why is bigha not a fixed number?* Sources disagree widely; we store every field in acres and keep the claimed value + unit + factor used as an audit snapshot; factor resolution is per-village override then district default.
- *What happens if the factor is missing?* Planned 400 `BUSINESS_RULE` ("bigha factor not configured") instead of a wrong guess; the API returns a field-level error for the unit.
- *How do you avoid duplicate farmers?* Phone is unique at the DB level and is the lookup key used by intake conversion; `GET /farmers/lookup?phone=` returns the farmer with fields (PA).
