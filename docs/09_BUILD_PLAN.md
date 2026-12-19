# 09 Build Plan (19 Dec ~13:30 → 20 Dec 10:00 IST; shift clock if you start later)

## Roles (4 people; each presents their module)
| Person | Owns | Agent prompt |
|---|---|---|
| **A (lead)** | DB schema, migrations, constraints, `scheduling`, allocator, race test, `common/accounts` | P0 then PA |
| **B** | `operations` (jobs), `tools`, `maintenance` (+ operator PWA API contract) | PB |
| **C** | `billing`, `notifications` (+ worker), `reporting` (views, dashboard API), seed history | PC |
| **D** | All of `frontend/`: staff console, operator PWA/offline, public queue, i18n, design | PD |
If only 3: C's P2 items go to B; D unchanged. Everyone owns tests for their module and writes `docs/modules/<app>.md`.

## Gates (demo-able states; never stay red past a gate)
| Time | Gate | Must be true |
|---|---|---|
| 14:30 | **G0 Pushed** | Repo public/shared; evaluator `temo-odoo` added; `make setup && make migrate && make seed && make run` works for all; all models+migrations in `main`; frontend shell loads; everyone has committed once |
| 19:00 | **G1 Slice 1** | Farmer+field → booking → allocator → assignment (constraints active) → Hindi outbox row visible; billing pricing function + tests; schedule board reads real data |
| 22:00 | **G2 P0 end-to-end** | Operator PWA start→finish→confirm → invoice → payment → ledger → dashboard numbers; race test green |
| 01:00 | **G3 P1 core** | Tools flow, maintenance + breakdown re-queue, weather hold, public queue + overrides |
| 04:00 | **G4 Bug-bash done** | `make check` green on `main`; offline test on a real phone done |
| 07:30 | **FEATURE FREEZE** | Only fixes, docs, rehearsal after this |
| 09:30 | **Submit** | README + ERD + EXPLAIN screenshots; `v1.0-submission` tag; video recorded (links due 10:30) |

## Hour plan (agents work in parallel on their own branches)
- **13:30–14:30 P0 (A)** repo scaffold from pack, Django project, every model + migration (exclusion constraints, partial uniques, triggers, views stubs), AppSetting defaults, auth + error handler + health, seed skeleton, `race_test` skeleton. **D in parallel**: Vite+TS+Tailwind+shadcn, routing, layout, login, api client, i18n skeleton.
- **14:30–19:00 Slice 1.** A: farmers+booking+allocator+manual assign+queue+overrides. B: job start/idle/fuel/finish APIs + state machine + `client_uuid` idempotency. C: pricing engine + invoice/ledger/payment services + outbox/templates + `run_worker`. D: booking form (bigha preview), intake inbox, schedule board, public queue.
- **19:00–22:00 Slice 2.** B: confirm/dispute/resolve + tools checkout/return. C: dashboard views + API + CSV. D: operator PWA screens + Dexie queue + sync badge. A: group bookings, race test live, review PRs.
- **22:00–01:00 P1.** B: maintenance due/breakdown/parts. A: weather hold + replan, operator leave. C: reminders, fuel anomalies, WhatsApp text. D: tools/maintenance/billing/messages screens, dashboard charts.
- **01:00–04:00** Sleep in pairs. Awake pair: bug-bash with seed scenarios and race test.
- **04:00–07:30** P2 as time allows (parts, operator pay, subsidy/loan, checklist, consent, PDF), validation polish, empty/error states, real-phone PWA test (airplane mode), Hindi review.
- **07:30–09:30** README, ERD (dbdiagram/mermaid export), EXPLAIN screenshots, `demo_reset`, rehearse demo twice, backup video.
- **09:30–10:00** Tag, final push, confirm evaluator access, record/submit video.

## Git protocol
`main` always demoable · `feat/<module>-<what>` branches · PR + 1 review (different person) · squash-merge small PRs every ~1–2 h · conventional commits · each person ≥10 meaningful commits · no force-push to `main` · resolve conflicts by rebase on `main` before PR · migrations: one person (A) numbers/merges migrations; others add migrations only to their own apps and run `makemigrations --merge` if needed · tag `v1.0-submission`.

## Cut line (drop from the bottom)
1. Booking + exclusion constraints + schedule + fair queue **(MUST)** · 2. Job → bill → payment → khata **(MUST)** · 3. Operator PWA + offline **(MUST)** · 4. Owner dashboard **(MUST, even 4 numbers)** · 5. Tools deposit/late/damage · 6. Maintenance + breakdown re-queue · 7. Weather hold, group booking · 8. Fuel anomalies, reminders · 9. Parts, operator pay, subsidy/loan, checklist, consent, PDF.

## Risk register
| Risk | Mitigation |
|---|---|
| Schema churn blocks others | P0 builds full schema first; later changes via additive migrations announced in chat |
| Allocator complexity | Start with day-level greedy; add travel/cluster after tests pass; keep deterministic |
| PWA offline on low-end Android | persist(), compress, badge, manual sync; test on a real phone; say honestly it is a risk |
| Time zones/DST bugs | all UTC in DB, IST only in UI; freezegun tests |
| Hindi text errors | Hindi speaker review at 04:00; English fallback templates |
| Agent hallucinated libs/APIs | Pin versions, run tests; humans read each module doc |
| Demo failure | `demo_reset`, recorded backup video, seed scenarios named |
| Merge conflicts in migrations | single migration owner (A) |
| "Blind AI code" questions | `docs/modules/*.md`; each person can explain constraints, locking, pricing |

## Definition of done (task)
Tests green · `make check` green · migrations committed · OpenAPI types regenerated · module doc updated · PROGRESS.md updated · PR reviewed.
