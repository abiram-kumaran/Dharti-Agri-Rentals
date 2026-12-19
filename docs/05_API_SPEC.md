# 05 API Spec (`/api/v1`, JSON, JWT bearer)

## Conventions
- Auth: `POST /auth/login {phone,password}` → `{access,refresh,user}`; `/auth/refresh`; `GET /auth/me`. Throttle login 5/min per IP+phone.
- Roles: OWNER all · MANAGER operations+overrides · OPERATOR own assignments/jobs · MECHANIC maintenance/parts · FARMER own records (P2). Object-level checks in permissions classes.
- Pagination `?page=&page_size=` (≤100); filters via django-filter; ordering `?ordering=`.
- Every response has `X-Request-ID`. Idempotent writes accept `client_uuid` / `idempotency_key`.
- Datetimes ISO-8601 with offset; UI converts to IST. Money as strings `"1234.50"`.
- **Error format (all endpoints)**
```json
{"error":{"code":"VALIDATION_ERROR","message":"Please correct the highlighted fields.","fields":{"phone":["Enter a valid 10-digit mobile number."]}}}
```
Codes: `VALIDATION_ERROR` 400 · `UNAUTHENTICATED` 401 · `FORBIDDEN` 403 · `NOT_FOUND` 404 · `SLOT_TAKEN` 409 (+`alternatives[]`) · `VERSION_CONFLICT` 409 · `BUSINESS_RULE` 422 (+`rule` slug, e.g. `MACHINE_OUT_OF_SERVICE`, `OPERATOR_ON_LEAVE`, `TRAVEL_INFEASIBLE`, `OVERPAYMENT`, `TOOL_ALREADY_OUT`). Implement one custom DRF exception handler in `common/errors.py`.

## Endpoint map
| Area | Endpoints | Notes |
|---|---|---|
| Health | `GET /health` | DB ping + worker heartbeat; unauthenticated |
| Farmers | `GET/POST /farmers`, `GET/PATCH /farmers/{id}`, `GET/POST /farmers/{id}/fields`, `GET /farmers/lookup?phone=`, `GET /farmers/{id}/statement` | field create accepts `{label, value, unit}` → returns `area_acres` |
| Villages | `GET /villages`, `PATCH /villages/{id}` (bigha factor), `GET /units/convert?district=&village=&value=&unit=` | live preview in the form |
| Groups | `GET/POST /groups`, `POST /groups/{id}/members`, `PUT /groups/{id}/rates` | |
| Catalog | `GET /service-types`, `GET/POST/PATCH /machines`, `GET/POST /operators`, `POST /operators/{id}/unavailability` | leave triggers allocator rerun |
| Intake | `POST /intake`, `GET /intake?status=OPEN`, `POST /intake/{id}/convert`, `POST /intake/{id}/close` | `POST /intake` allows unknown phone, optional audio upload |
| Bookings | `POST /bookings`, `GET /bookings`, `GET/PATCH /bookings/{id}` (needs `version`), `POST /bookings/{id}/cancel`, `POST /bookings/group` | create returns booking + assignment or waitlist position |
| Queue | `GET /queue?service=` (**public**), `GET /queue/log` (public override log), `POST /bookings/{id}/priority {to_tier,reason}` | |
| Schedule | `GET /schedule?from=&to=&resource=machine\|operator`, `GET /availability?service=&from=&to=&village=`, `POST /assignments` (manual), `POST /assignments/{id}/cancel`, `POST /scheduling/weather-holds`, `POST /scheduling/rerun` | manual assign runs the same service checks |
| Jobs | `GET /operators/me/assignments?date=`, `POST /jobs/start`, `POST /jobs/{id}/idle`, `POST /jobs/{id}/fuel`, `POST /jobs/{id}/finish` (multipart), `POST /jobs/{id}/request-otp`, `POST /jobs/{id}/confirm`, `POST /jobs/{id}/dispute`, `POST /jobs/{id}/resolve`, `GET /jobs?status=` | all operator posts idempotent on `client_uuid` and accept `client_recorded_at` |
| Fuel | `GET/POST /fuel-logs`, `GET /reports/fuel-anomalies` | |
| Tools | `GET /tools`, `POST /tools/{id}/checkout`, `POST /tool-checkouts/{id}/return`, `GET /tool-checkouts?overdue=true` | |
| Maintenance | `GET /maintenance/due`, `POST /maintenance/service-records`, `POST /breakdowns`, `PATCH /breakdowns/{id}`, `GET/POST /parts`, `POST /parts/{id}/use`, `GET /parts/low-stock`, `GET/POST /subsidy-claims`, `GET /loans` | |
| Billing | `GET /invoices`, `GET /invoices/{id}`, `POST /payments`, `GET /receivables?group_by=village`, `GET /operators/{id}/pay?period=`, `POST /invoices/{id}/send-reminder` | |
| Messages | `GET /outbox?status=`, `POST /outbox/{id}/mark-sent` (manual wa.me send), `POST /outbox/{id}/retry` | |
| Reports | `GET /reports/dashboard?range=today\|week\|season`, `/reports/machines`, `/reports/dues`, `/reports/export?metric=&format=csv` | |
| Settings/Audit | `GET/PATCH /settings`, `GET /audit-log?entity=&id=` | OWNER |

## Key payloads
`POST /bookings` → `{farmer_id|phone+name+village_id, field_id | new_field:{label,value,unit,village_id}, service_type, crop?, window_start, window_end, source, notes?, intake_id?}` → `201 {booking, status, assignment?, queue_position?, estimated_start?, message_preview}`.
`POST /jobs/start` → `{client_uuid, assignment_id, start_hour_meter, client_recorded_at, lat?, lng?}`.
`POST /jobs/{id}/finish` (multipart) → `end_hour_meter, recorded_area_acres, area_method, ended_at, finish_photo`.
`POST /jobs/{id}/confirm` → `{method:"ON_SCREEN"|"OTP"|"STAFF_OVERRIDE", otp?, reason?}` → `{job, invoice}`.
`POST /payments` → `{invoice_id, amount, method, reference?, idempotency_key}`.
`409 SLOT_TAKEN` → `{"error":{...,"code":"SLOT_TAKEN","alternatives":[{"machine":..,"operator":..,"start":..,"end":..}]}}`.

## Validation rules (server-side, all)
Phone `^[6-9][0-9]{9}$` unique · name 2–80 trimmed · area >0 and ≤500 acres · booking window end>start and start not in past (staff backdate needs reason ≥10) · service active; crop sensible (SEED_DRILL needs SOYBEAN|WHEAT) · est hours ≤ MAX_BOOKING_HOURS · hour meter end ≥ start and delta ≤ MAX_JOB_HOURS · recorded area >0 (warn >120% claimed) · photo JPEG/PNG ≤5 MB verified with Pillow, random filename · payment `0<amount≤outstanding`, UPI needs reference · tool deposit = configured, due_at > out_at · reasons (override, dispute, backdate, staff-override) ≥10 chars · priority changes OWNER/MANAGER only.

## Contract workflow
Backend serializers are the source of truth. `make api-types` regenerates `frontend/src/lib/api-types.ts`; frontend uses `openapi-fetch` (typed). A backend PR that changes the API must include regenerated types.
