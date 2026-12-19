# 00 Context & Decisions (restored)

## Event
Odoo x Make-A-Ton 9.0 Kochi, final round **19 Dec 10:00 → 20 Dec 10:00 IST** (CUSAT). Video links due 10:30; presentations 10:30 (valedictory 13:00). Evaluator: Tejas Modi, GitHub `temo-odoo`, must be a repo collaborator (event schedule: 11:00 on 19 Dec). Team 46, leader + 3 members (4 people; earlier notes said 3: plan below works for 3 or 4).
Page status: "no technology could be identified from your commits": **push early and often**.

## Judging hints (from event page + organisers' video as relayed)
Must: dynamic/real data (no static JSON), responsive clean UI, robust validation, intuitive nav, proper Git by all members. Nice: backend APIs, data modelling, local DB, understand your code, offline/local plans, trendy tech only if it adds value. Organisers said: database design is the most important; local MySQL/PostgreSQL; no Firebase/Supabase/Mongo; minimal third-party APIs; everyone presents. Prizes ₹45k/35k/25k; strong performers may get fresher offers.

## Problem statement (chosen): Agri Equipment Rental Management System, "Dharti Agri Rentals"
See docs/01 for the requirement trace. Rates: Tractor+Rotavator ₹1,000/h; Seed Drill ₹900/acre; Combine ₹2,000/acre; Small Tools ₹300/day with ₹1,000 deposit. Hire for farming carries no GST.

## Decisions (do not reopen without evidence)
| # | Decision | Why |
|---|---|---|
| D1 | Responsive web + installable PWA; **no native app** | 24h, 1 codebase, judges open a URL; farmers are not app users |
| D2 | Three surfaces: staff console, operator PWA, public queue page. **Farmer has no app** | Research: calls/WhatsApp beat apps; marketplaces fail; human dispatcher is the real gap |
| D3 | **Django 5.2 + DRF + PostgreSQL 16** (changed from earlier Next.js/Prisma plan) | Native `ExclusionConstraint` + `BtreeGistExtension`, migrations, free admin back-office as safety net, Python matches Odoo's stack, strongest story for "DB design matters most". Prisma cannot declare exclusion constraints (raw SQL needed) and has no admin |
| D4 | React + Vite + TS + Tailwind + shadcn/ui SPA, OpenAPI-generated types | Responsive clean UI fast; contract-first lets 4 people work in parallel |
| D5 | No Celery/Redis; one `run_worker` + outbox + `SKIP LOCKED` | Zero infra, still reliable; explainable |
| D6 | Messaging: Hindi text in `notification_outbox`; UI phone mock + `wa.me` button; plain text, **no link-only bills** | Research: DLT SMS blocked, WhatsApp API costs, links alienate/ trigger fraud fear |
| D7 | Bigha is **configuration**: per-village override → district default; every field stored once in acres, with claimed value+unit+factor snapshot | PS + research A4 (portals disagree 2.27–3×) |
| D8 | Area proof is a *record, not truth*: show claimed vs recorded side by side, ±10% GPS tolerance note, explicit dispute flow | Research: GPS ±10% on small plots; showing GPS didn't fix self-report error |
| D9 | Operator input ≤3 taps per step, offline queue, `storage.persist()`, photos ≤150 KB, visible "unsynced" badge | Research A3 (IndexedDB eviction), Krish-e lesson (long forms get bypassed) |
| D10 | Rotavator/reaper are **implements** needing tractor + operator; allocator checks 3 resources | Tractor is the real bottleneck (PS scene 2) |
| D11 | Drop HELD/expiring holds from P0 (statuses reserved) | Farmers aren't self-serving; staff confirm directly; less complexity |
| D12 | Ledger has two accounts (DUES, DEPOSIT) | Deposit is a liability, not negative dues |
| D13 | Reports via plain SQL views (no materialized) | 1,200 farmers; correctness over caching; growth path documented |
| D14 | Don't build Odoo module; keep model ERP-shaped ("Odoo-ready") | Risk; judges are Odoo but PS is standalone |

## Honest mock vs real
Real: schema+constraints, scheduling/conflict prevention, fair queue, pricing, ledger, validation, dashboard, offline queue. Mock: WhatsApp/SMS delivery (outbox + wa.me), UPI (reference field only), travel times (haversine-derived matrix), voice-note transcription (audio ref only/not built), subsidy tracker numbers.

## Research-driven corrections vs the original PS/design (use in pitch; see docs/12 for verification status)
Combine subsidy has a hard cap (reported ₹7.68 lakh); MP stubble penalty reported as state scheme + MSP (PS says Kisan Samman Nidhi: use generic wording); off-season non-farm haulage is taxable; Meta/TRAI cost facts are "to confirm".
