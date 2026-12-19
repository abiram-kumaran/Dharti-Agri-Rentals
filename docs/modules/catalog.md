# catalog (owner: A)

**Purpose**: what the business rents — service types + prices, group rates, machines (tractors, implements, self-propelled), operators and their leave; operator leave triggers a scheduling replan.

**Tables**: `catalog_servicetype` (code unique, pricing_unit HOUR/ACRE/DAY, base_rate≥0, needs_power_unit, implement_type, needs_operator, est_acres_per_hour>0, is_agricultural), `catalog_grouprate` (group+service+valid_from unique, rate≥0, valid_to≥valid_from), `catalog_machine` (asset_code unique, kind POWER_UNIT/IMPLEMENT/SELF_PROPELLED, machine_type, status AVAILABLE/OUT_OF_SERVICE/RETIRED, engine_hours, service_interval_hours (power units only), last_service_hours, costs, home_village), `catalog_operator` (user? 1-1, name, hourly_wage≥0, home_village, is_active), `catalog_operatorunavailability` (operator, `period` tstzrange, reason).

**Key functions**:
- `services.create_machine` / `update_machine` — validates kind/type pairing, engine/service-hour rules (power units need `service_interval_hours`; implements must not have one), status transitions; audit. `create_operator` / `update_operator` with name/wage validators.
- `services.add_unavailability(operator, period, reason, actor)` — validates start<end and overlap (DB `no_operator_unavailability_overlap` → field error), inserts leave atomically, then calls `scheduling.services.replan_for_operator_leave` inside the same transaction so affected CONFIRMED assignments are cancelled (`OPERATOR_LEAVE`) and reallocated to another feasible operator without losing `queue_ts`.
- `services.set_group_rates(group, rates)` — upsert `GroupRate` rows; called from farmers `/groups/{id}/rates` view.
- `selectors.list_service_types`, `list_machines` (filters type/status), `get_machine`, `list_operators`, `get_operator`, `list_unavailability`, `resolve_rate` (delegates to `billing.selectors.resolve_rate`).
- `machine_hard_stopped` lives in `scheduling.allocator` (engine_hours − last_service_hours ≥ service_interval + SERVICE_HARD_STOP_EXTRA_HOURS); `confirm_assignment` re-checks it.

**Endpoints**: `GET /service-types` (any authenticated role), `GET/POST /machines`, `GET/PATCH /machines/{id}` (OWNER/MANAGER/MECHANIC for writes), `GET/POST /operators`, `GET/PATCH /operators/{id}` (OWNER/MANAGER), `GET/POST /operators/{id}/unavailability` (staff, or OPERATOR only for own profile).

**Locking/constraints**: `no_operator_unavailability_overlap` EXCLUDE USING gist (operator WITH =, period WITH &&); `Assignment` EXCLUDE constraints as final guard during replans. `confirm_assignment` locks machine, implement and operator rows `FOR UPDATE` ordered by PK.

**How to test**: `pytest apps/catalog/tests/test_catalog_api.py` (service type reads/roles, machine create/patch validation, operator create/patch, leave overlap field error, leave replan to second operator, operator own-leave permission); `tests/test_seed.py` (counts, intervals). Scheduling-side constraints in `apps/scheduling/tests/test_db_constraints.py::TestOperatorUnavailabilityConstraint`.

**Judge Q&A**
- *Why separate `kind` and `machine_type`?* `kind` says whether it's a power unit, an implement (needs a tractor), or self-propelled; `machine_type` says which implement/service it matches. The allocator builds bundles from these.
- *How is operator leave stored?* As a `tstzrange` row with a GiST exclusion constraint, so overlapping leave rows for the same operator are impossible at the DB level.
- *Do implements need maintenance tracking?* No engine hours → `service_interval_hours` is NULL for implements (validated in create/patch + seed).
