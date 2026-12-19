# common (owner: A)

**Purpose**: cross-cutting plumbing — extensions, error envelope, pagination, permissions, money, request IDs, logging, audit.
**Tables**: none. Migration `0001_extensions` installs `btree_gist` + `pg_trgm`; every app's `0001_initial` depends on it (btree_gist is required for the scheduling EXCLUDE constraints).
**Key functions**: `quantize_money()` ROUND_HALF_UP 2dp (`money.py`); `ApiError`/`ValidationFailed`/`BusinessRuleError`/`SlotTakenError`/`VersionConflict`/`NotFound`/`Forbidden`/`Unauthenticated` + DRF `exception_handler` (`errors.py`, docs/05 envelope); `DefaultPagination` (page_size ≤100); `HasRole`, `IsOwnerRole`, `IsOperatorSelf`, `require_role`; `RequestIDMiddleware` (reads/generates `X-Request-ID`); `JsonFormatter` + `PhoneMaskingFilter` + `mask_phone` (`98XXXXXX10`); `audit(actor, entity, entity_id, action, before, after, reason)` inserts `accounts.AuditLog`.
**Locking/constraints**: none here; error names are mapped from Postgres constraint names by services.
**How to test**: `pytest apps/common/tests/test_common.py` (money, masking, permissions, error codes); request ID/health in `apps/accounts/tests/test_accounts.py`.
**Judge Q&A**
- *Why a custom error envelope?* The SPA maps `error.fields` straight to inputs; `error.code` drives UI state (e.g. `SLOT_TAKEN` shows alternatives); `error.rule` gives machine-readable business rules.
- *How do you stop phone numbers leaking into logs?* Middleware sets a request ID; the JSON formatter and a logging filter regex-mask any 10-digit Indian mobile (`98XXXXXX10`) and redact `password|token|secret`.
- *What does audit() protect?* Privileged mutations (settings, overrides, dispute resolution, staff override) write an `AuditLog` row inside the same transaction, so it rolls back with the change.
