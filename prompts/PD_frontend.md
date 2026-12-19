# PD: Frontend (Person D). Branch `feat/frontend-*`. Start immediately; do not wait for the backend.

Spec: docs/06 (authoritative), docs/05 (API), docs/01. Contract: `frontend/openapi.yaml` → `src/lib/api-types.ts` via `make api-types`; until the backend is ready, work against the endpoints as specified and adapt types when they land (never hard-code static JSON as the data source in shipped screens).

## Setup (first 45 min)
`npm create vite@latest frontend -- --template react-ts`; install: tailwindcss@3 postcss autoprefixer, shadcn/ui (init, components: button input select dialog sheet drawer tabs table badge toast(sonner) form dropdown-menu calendar popover skeleton alert), lucide-react, react-router-dom, @tanstack/react-query, react-hook-form, zod, @hookform/resolvers, recharts, i18next, react-i18next, date-fns, date-fns-tz, dexie, browser-image-compression, vite-plugin-pwa, workbox-window, openapi-typescript, openapi-fetch, @fontsource/inter, @fontsource/noto-sans-devanagari, vitest, @testing-library/react, fake-indexeddb, eslint+prettier. Configure `@/` alias, Vite proxy `/api` and `/media` → :8000, `npm run lint|typecheck|test|build`. App shell, theme tokens, auth (login, token refresh, role-gated routes), typed API client with the standard error mapper, i18n (hi/en), layout (sidebar ≥1024px, bottom nav on phones).

## Build order
1. Login + shell + public `/queue` (live polling).
2. Booking form (phone lookup, field with **live bigha→acres preview**, group mode), Intake inbox.
3. **Schedule board** (resource timeline: machines/operators toggle, travel hatching, leave blocks, free-gap click → manual assign, conflict toast with alternatives).
4. **Operator PWA** `/op` per docs/06: Today list, job flow ≤3 taps, Dexie action queue, photo compression, sync badge + manual sync, storage banner, `storage.persist()`, farmer-confirm screen (Hindi), PWA manifest + service worker. Test offline with fake-indexeddb (Vitest) and manually in airplane mode.
5. Owner dashboard (KPI cards, Recharts per-machine income vs cost, dues by village, alerts, range switch, CSV, share text).
6. Jobs review (claimed | converted | recorded | photo, resolve dialog), Tools, Maintenance, Billing/payments, Messages **phone mock + wa.me**, Settings/Audit.
7. Polish: empty/loading/error states, responsive checks at 360/768/1280, accessibility pass, Hindi strings, consistent spacing.

## Acceptance
F09 UI side, F19, and all UI of F01–F18; Lighthouse PWA installable on localhost/HTTPS; no console errors; every form shows API field errors; frontend tests for form error mapping and offline queue idempotency; `docs/modules/frontend.md` written.
