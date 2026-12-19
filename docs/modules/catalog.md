# catalog (owner: A)

**Purpose**: what the business rents — service types + prices, group rates, machines (tractors, implements, self-propelled), operators and their leave.
**Tables**: `catalog_servicetype` (code unique, pricing_unit HOUR/ACRE/DAY, base_rate≥0, needs_power_unit, implement_type, needs_operator, est_acres_per_hour>0, is_agricultural), `catalog_grouprate` (group+service+valid_from unique, rate≥0, valid_to≥valid_from), `catalog_machine` (asset_code unique, kind, machine_type, status AVAILABLE/OUT_OF_SERVICE/RETIRED, engine_hours, service_interval_hours, last_service_hours, costs, home_village), `catalog_operator` (user? 1-1, name, hourly_wage≥0, home_village, is_active), `catalog_operatorunavailability` (operator, `period` tstzrange, reason).
**Key functions (P0: schema + seed — PA implements APIs/services)**: planned compatibility checks (service needs tractor/implement/operator), service due/hard-stop thresholds, leave blocking; seed creates 5 service types, 8 TRC, 8 ROT, 5 SD, 2 CMB, 2 SR, 10 operators.
**Locking/constraints**: `no_operator_unavailability_overlap` EXCLUDE USING gist (operator WITH =, period WITH &&); when PA assigns, machine/implement rows are locked ordered by id then operator row, with the Assignment EXCLUDE constraints as final guard.
**How to test**: `pytest tests/test_seed.py` (counts, intervals), `apps/scheduling/tests/test_db_constraints.py::TestOperatorUnavailabilityConstraint`; future `apps/catalog/tests/`.
**Judge Q&A**
- *Why separate `kind` and `machine_type`?* `kind` says whether it's a power unit, an implement (needs a tractor), or self-propelled; `machine_type` says which implement/service it matches. The allocator builds bundles from these.
- *How is operator leave stored?* As a `tstzrange` row with a GiST exclusion constraint, so overlapping leave rows for the same operator are impossible at the DB level.
- *Do implements need maintenance tracking?* No engine hours → `service_interval_hours` is NULL for implements (enforced by seed/check in service; docs/03).
