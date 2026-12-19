# 06 UI & PWA Spec

## Design system
Tailwind 3.4 + shadcn/ui. Palette (CSS variables): primary green `#2E7D32`, primary-dark `#1B5E20`, accent amber `#F9A825`, danger `#C62828`, surface `#FAFAF7`, text `#1F2933`. Font: Inter + Noto Sans Devanagari (self-hosted via @fontsource). Radius 10px, 8-pt spacing. Status chips: green=confirmed/paid, amber=waitlisted/partial, red=overdue/disputed/out-of-service, grey=cancelled. Dark mode not required. Sidebar nav on ≥1024px, bottom tab bar on phones. Every list: search + filters + loading skeleton + empty state + error state with retry. Forms: react-hook-form + zod; API `fields` errors mapped to inputs; disable submit while pending; toast on success.

## Surfaces & routes
**Public (no login):** `/queue` fair queue (service tabs; token, first name, village, position, ETA, override log).
**Login:** `/login` (demo mode shows demo accounts: owner/manager/mechanic/operator, password `demo1234`).
**Staff console `/app` (OWNER/MANAGER/MECHANIC by role):**
1. **Dashboard** `/app` (owner): KPI cards (income, running cost, profit, utilisation), per-machine bar chart (income vs cost), idle machines list, dues by village (aging table), alerts (service overdue, tools overdue, open breakdowns, discrepancies), range switch today/week/season, CSV export, "Share" (copy summary text).
2. **Intake inbox** `/app/intake`: OPEN items with channel icon, play audio, "Convert to booking" (drawer pre-filled by phone lookup), close.
3. **New booking** `/app/bookings/new` (also drawer): phone lookup → farmer card + fields; new field with **live bigha→acres preview**; service, crop, window, source; group booking mode (select group → preview 20 children); shows result: confirmed slot or waitlist position + Hindi message preview.
4. **Bookings** `/app/bookings` list/filter; detail with timeline, assignment, messages.
5. **Schedule board** `/app/schedule`: resource timeline (rows = machines or operators toggle; columns = hours of day, day picker + week strip); blocks coloured by village cluster; hatched travel blocks; free gaps clickable → manual assign dialog with validation errors; operator leave blocks; "Run allocator" and "Weather hold" buttons; conflict toast shows alternatives.
6. **Queue admin** `/app/queue`: same public list + priority override dialog (reason ≥10 chars).
7. **Farmers** `/app/farmers`, detail with fields, bookings, **khata statement**, consent.
8. **Fleet** `/app/fleet`: machines (hours since service gauge), operators, leave.
9. **Jobs** `/app/jobs`: review; discrepancy/disputed tab with side-by-side **claimed (12 bigha) | converted (3.00 ac) | recorded | photo**, resolve dialog.
10. **Tools** `/app/tools`: board of tools by status; checkout/return dialogs (condition, deposit, settlement preview); overdue list.
11. **Maintenance** `/app/maintenance`: due/overdue table, breakdowns (report, assign mechanic, part waiting), parts stock/low-stock, subsidy/loan (P2).
12. **Billing** `/app/billing`: invoices, record payment (cash/UPI/after-harvest), dues by village, reminders.
13. **Messages** `/app/messages`: outbox as **phone mock** (WhatsApp-style bubbles in Hindi) + "Open WhatsApp" (`https://wa.me/91<phone>?text=<urlencoded>`) + mark sent.
14. **Settings/Audit** `/app/settings`: config values, bigha factors per village, audit log.
**Operator PWA `/op` (mobile-first, large touch targets ≥48px, Hindi/English toggle):**
- `/op` Today: list of assignments (time, village, farmer first name, service, machine). Header shows **Sync badge** (n unsynced), online/offline dot, storage warning banner.
- `/op/job/:id` flow, **≤3 taps per step**: (1) **Start**: hour-meter number (numeric keypad) + optional meter photo → Start. (2) **During**: quick buttons **Idle** (reason chips + minutes stepper), **Diesel** (litres, cost), **Breakdown** (description). (3) **Finish**: end meter, area (acres, shows claimed vs entered diff warning), finish photo (camera capture, auto-compress) → Submit. (4) **Farmer confirm screen**: big Hindi summary (area, hours, amount estimate, idle excluded) with **Confirm** (hold-to-confirm or OTP entry) / **Dispute**. (5) Done + receipt preview text.

## Offline spec (operator PWA)
- `vite-plugin-pwa` (generateSW or injectManifest) precaches app shell + fonts; manifest with icons, `display: standalone`, `lang: hi`. Prompt "Add to Home screen" on first login.
- On first login call `navigator.storage.persist()`; on each load `navigator.storage.estimate()`: banner if free <50 MB or usage >80%.
- **Dexie DB** `dharti-op`: `assignments`(cached for the day), `actions`(`client_uuid` PK, `type`, `payload`, `client_recorded_at`, `status` PENDING|SYNCING|DONE|FAILED|CONFLICT, `attempts`, `error`), `photos`(`client_uuid`, blob compressed ≤150 KB via browser-image-compression: maxSizeMB 0.15, maxWidthOrHeight 1280).
- Sync: FIFO, one at a time, on `online`, on `visibilitychange` (foreground), every 30 s when online, and manual **Sync now** button (do not rely on Background Sync: iOS). Exponential backoff. Server idempotency via `client_uuid`. HTTP 409/422 → mark CONFLICT, keep payload, show per-item message; server state of CONFIRMED/BILLED wins. Dependent actions (idle/fuel/finish) wait for their `start` to sync (need server job id: sync stores mapping).
- Never lose data: write to Dexie **before** attempting network; UI reads from Dexie.
- Test: airplane mode full job → reconnect → all synced once; duplicate sync does not duplicate.

## i18n
Languages `hi`, `en`; operator screens and all farmer-facing text default `hi`; staff console default `en` with toggle. Keys in `src/i18n/{en,hi}.json`; no hard-coded strings in components.

## Accessibility & responsive
Labels on all inputs, focus rings, contrast AA, ≥48px targets on /op, tables become cards <640px, schedule board horizontally scrollable with sticky resource column.

## State & data
TanStack Query; `refetchInterval` 10 s on queue, schedule, intake, dashboard; invalidate on mutation; optimistic UI only for non-critical toggles. Auth tokens in memory + refresh token in localStorage (document tradeoff) or httpOnly cookie if time.
