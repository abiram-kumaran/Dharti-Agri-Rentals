# farmers (owner: A)

**Purpose**: farmer master, villages, fields stored once in acres, unit conversion (bigha configurable per village/district), farmer groups + group rate storage, consent stub. Phone is the staff lookup key (farmers do not install an app).

**Tables**: `farmers_village` (name+district unique, lat/lng, `bigha_acres` override >0), `farmers_traveltime` (PK pair from→to, minutes≥0, CHECK from≠to), `farmers_unitconversion` (district+unit PK, `acres_per_unit`>0), `farmers_farmer` (phone unique regex `^[6-9][0-9]{9}$`, name 2–80, village, language, optional user), `farmers_field` (farmer+label unique, `area_acres` >0 ≤500, audit snapshot `entered_value/entered_unit/factor_used`), `farmers_farmergroup` (name, village?, leader?), `farmers_groupmember` (group+farmer unique), `farmers_farmerconsent` (P2).

**Key functions**:
- `services.convert(value, unit, village)` / `to_acres(...)` — factor precedence: village `bigha_acres` (only for BIGHA) → district `UnitConversion` row → `ValidationFailed(fields={"unit": ...})` (never guess). Returns `ConversionResult(acres, factor, source)` with acres quantized to 2dp.
- `services.create_farmer` (trim/validate name/phone, duplicate phone → field error), `update_farmer`, `create_field` (convert once, store acres + entered value/unit/factor snapshot; duplicate label → field error), `farmer_by_phone` selector for intake conversion.
- `services.create_group`, `add_member`, `update_village_bigha` (OWNER/MANAGER; audit); `set_group_rates` lives in `catalog.services` and is called from the farmers group-rates view, writing `catalog_grouprate`.
- `selectors.py`: `list_farmers(search)` (name icontains OR phone prefix, annotated `field_count`), `get_farmer`, `list_villages`, `get_village`, `farmer_by_phone`, `farmer_statement` (ledger balances + entries), groups with member counts.
- `validators.py`: phone/name/area/value/factor validation.

**Pricing hook**: `billing.selectors.resolve_rate(farmer, service_type, on_date, group=None) -> (rate, source)` is the single source for group-vs-base rates; `catalog.selectors.resolve_rate` delegates to it. `catalog_grouprate` valid_from/valid_to window chooses the group rate, else base.

**Endpoints** (staff = OWNER/MANAGER): `GET /villages`, `PATCH /villages/{id}` (bigha override), `GET /units/convert?village=&value=&unit=`, `GET/POST /farmers`, `GET/PATCH /farmers/{id}`, `GET /farmers/lookup?phone=`, `GET/POST /farmers/{id}/fields`, `GET /farmers/{id}/statement`, `GET/POST /groups`, `POST /groups/{id}/members`, `PUT /groups/{id}/rates`.

**Locking/constraints**: DB CHECKs on area, factor, phone format, name length, travel self-pair; unique constraints above; FKs PROTECT from farmer/field to bookings (no silent deletes). Writes are atomic in services with audit rows; `select_for_update` where adding members/rates.

**How to test**: `pytest apps/farmers/tests` (`test_farmers_db.py` DB constraints + `test_farmers_api.py` conversion precedence, farmer CRUD/lookup, field snapshot, groups/rates, permissions); seed assertions in `tests/test_seed.py`.

**Judge Q&A**
- *Why is bigha not a fixed number?* Sources disagree widely; we store every field in acres and keep the claimed value + unit + factor used as an audit snapshot; factor resolution is per-village override then district default.
- *What happens if the factor is missing?* A 400 `VALIDATION_ERROR` with a field error on `unit` ("BIGHA factor not configured for Indore") instead of a wrong guess.
- *How do you avoid duplicate farmers?* Phone is unique at the DB level and is the lookup key used by intake conversion; `GET /farmers/lookup?phone=` returns the farmer with fields.
