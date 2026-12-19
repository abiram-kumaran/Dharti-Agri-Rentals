# accounts (owner: A)

**Purpose**: staff identity (phone login), roles, audit trail, and `AppSetting` config (no magic numbers in code).
**Tables**: `accounts_user` (custom `User`: `phone` unique regex `^[6-9][0-9]{9}$` = `USERNAME_FIELD`, `name`, `role`, `is_active`, Argon2 password), `accounts_auditlog` (`actor?`, `entity`, `entity_id`, `action`, `before/after` JSONB, `reason?`, `request_id?`, `at`), `accounts_appsetting` (`key` PK, `value` JSONB, `description`).
**Key functions**: `get_setting(key)` / `invalidate_setting(key)` (selectors; 60 s cache, bypassed inside atomic); `update_settings(actor, changes)` (`@transaction.atomic`, OWNER only, locks rows `FOR UPDATE`, rejects unknown keys, audits before/after); `record_worker_heartbeat()`; `audit()` lives in `apps/common/audit.py`. API: `POST /auth/login` (returns `access, refresh, user`), `POST /auth/refresh`, `GET /auth/me`, `GET /health`, `GET/PATCH /settings`, `GET /audit-log`.
**Locking/constraints**: settings update takes `SELECT … FOR UPDATE` on changed `AppSetting` rows; phone format/role/name CHECKs in DB. `0002_appsetting_defaults` seeds 25 defaults; a `post_migrate` receiver re-seeds them after flush (idempotent).
**How to test**: `pytest apps/accounts/tests/test_accounts.py`; manually `curl -X POST localhost:8000/api/v1/auth/login -d '{"phone":"9876500001","password":"demo1234"}'`.
**Judge Q&A**
- *Why phone as the username?* Farmers and staff give a mobile number on calls; no email exists. Validation regex + DB CHECK keep it consistent; Argon2 hashes passwords; SimpleJWT access 15 min / refresh 7 d.
- *Where is configuration stored?* `AppSetting` JSONB rows (buffer minutes, workday, tool deposit, reminder days, hard-stop hours…) seeded by migration, editable by OWNER via audited PATCH; services read via `get_setting()`.
- *Is login brute-force protected?* `ScopedRateThrottle` `login` scope 5/min per IP+phone, generic 401 envelope, inactive users rejected.
