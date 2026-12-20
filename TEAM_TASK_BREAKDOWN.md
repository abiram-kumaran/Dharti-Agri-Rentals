# Team Task Breakdown for Multi-Author Git History

**Purpose:** Enable teammates to contribute genuine PRs with their own authorship  
**Constraint:** No fake commits — each teammate does real work in their feature branch  
**Branch Base:** `release/ps-alignment`

---

## Overview

The current codebase has strong foundations but single-author git history (Abiram Kumaran). To demonstrate team collaboration for the hackathon judges, we need **genuine** contributions from teammates. This document breaks down UI, documentation, and integration tasks that teammates can tackle in parallel.

**Honesty rules:**
- ✅ Real code contributions only (no empty commits)
- ✅ Each teammate authors their own branch + PR
- ✅ PRs reviewed and merged by another team member
- ❌ No backdating commits or fake history

---

## Team Roles & Assignments

| Role | Name | Focus Area | Tasks |
|------|------|------------|-------|
| Backend Lead | Abiram Kumaran | Core API, allocator, seed | ✅ Complete (current work) |
| Frontend Dev 1 | [Teammate A] | Schedule UI, booking flow | Tasks 1-3 |
| Frontend Dev 2 | [Teammate B] | Fairness dashboard, charts | Tasks 4-6 |
| DevOps/Docs | [Teammate C] | Deployment, README, video | Tasks 7-9 |

---

## Task 1: Schedule Board UI (Frontend Dev 1)

**Branch:** `feature/schedule-board-ui`  
**Base:** `release/ps-alignment`  
**Owner:** [Teammate A]

### Scope
Build React component that visualizes the weekly schedule with travel time.

### Technical Requirements
- Fetch `/api/v1/schedule` (now has default date range)
- Display assignments in timeline grid (Y-axis: machines, X-axis: time)
- Show `travel_time_minutes` as tooltip on hover
- Color-code by status (CONFIRMED=green, DONE=gray)
- Add date range picker (override default week)

### Deliverables
1. `frontend/src/components/ScheduleBoard.tsx` (new file)
2. `frontend/src/pages/SchedulePage.tsx` (integrate component)
3. API hook: `frontend/src/hooks/useSchedule.ts`
4. Tests: `frontend/src/components/__tests__/ScheduleBoard.test.tsx`

### Success Criteria
- Timeline renders for current week (without params)
- Travel time visible in tooltip
- Date picker changes visible range
- Responsive on mobile (vertical scroll)

### Estimated Effort
4-6 hours

---

## Task 2: Booking Creation Flow (Frontend Dev 1)

**Branch:** `feature/booking-flow-ui`  
**Base:** `release/ps-alignment`  
**Owner:** [Teammate A]

### Scope
Multi-step form for creating bookings (farmer, field, service, window).

### Technical Requirements
- Step 1: Select farmer (autocomplete `/api/v1/farmers`)
- Step 2: Select field (from farmer's fields)
- Step 3: Choose service type + date/time window
- Step 4: Preview + confirm
- Call `/api/v1/bookings` POST
- Handle validation errors (422 responses)

### Deliverables
1. `frontend/src/components/BookingWizard.tsx`
2. `frontend/src/pages/CreateBookingPage.tsx`
3. Form validation using `react-hook-form` or `formik`
4. Tests: E2E flow test

### Success Criteria
- Complete booking creates token + enters queue
- Error messages display inline (phone format, date validation)
- Success redirects to booking detail page

### Estimated Effort
6-8 hours

---

## Task 3: Photo Upload Component (Frontend Dev 1)

**Branch:** `feature/photo-upload`  
**Base:** `release/ps-alignment`  
**Owner:** [Teammate A]

### Scope
Reusable image upload component for job start/finish photos.

### Technical Requirements
- Drag-and-drop or file picker
- Preview before upload
- Max 8MB validation (matches backend limit)
- Compress images client-side (e.g., using `browser-image-compression`)
- Upload to `/api/v1/jobs/:id/upload-photo` (POST multipart/form-data)

### Deliverables
1. `frontend/src/components/PhotoUpload.tsx`
2. Integration in job completion flow
3. Tests: file size validation, format validation

### Success Criteria
- Upload works in job flow
- Large images compressed before upload
- Preview shows uploaded image

### Estimated Effort
3-4 hours

---

## Task 4: Fairness Queue Dashboard (Frontend Dev 2)

**Branch:** `feature/fairness-dashboard`  
**Base:** `release/ps-alignment`  
**Owner:** [Teammate B]

### Scope
Admin dashboard showing fairness ledger and priority overrides.

### Technical Requirements
- Fetch `/api/v1/fairness/queue-board` (requires `FEATURE_FAIRNESS_LEDGER=1`)
- Display current queue with Tier 1/2/3 color coding
- Show priority override history
- Add manual override button (calls `/api/v1/bookings/:id/priority` POST)

### Deliverables
1. `frontend/src/pages/FairnessDashboardPage.tsx`
2. `frontend/src/components/QueueTable.tsx`
3. `frontend/src/components/PriorityOverrideModal.tsx`
4. API hooks: `useFairnessQueue`, `usePriorityOverride`

### Success Criteria
- Queue displays with tier badges
- Override modal validates reason (required field)
- Table updates after override

### Estimated Effort
5-7 hours

---

## Task 5: Farmer Statement View (Frontend Dev 2)

**Branch:** `feature/farmer-statement`  
**Base:** `release/ps-alignment`  
**Owner:** [Teammate B]

### Scope
Display farmer's billing statement (invoices, payments, dues).

### Technical Requirements
- Fetch `/api/v1/farmers/:id/statement` (area ledger data)
- Display invoice lines (date, service, amount)
- Display payments (method, date, amount)
- Show current balance (dues vs. deposits)
- Filter by date range

### Deliverables
1. `frontend/src/pages/FarmerStatementPage.tsx`
2. `frontend/src/components/StatementTable.tsx`
3. PDF export button (using `jsPDF` or similar)

### Success Criteria
- Statement matches backend data
- Balance calculation correct
- PDF export works

### Estimated Effort
4-6 hours

---

## Task 6: Analytics Charts (Frontend Dev 2)

**Branch:** `feature/analytics-charts`  
**Base:** `release/ps-alignment`  
**Owner:** [Teammate B]

### Scope
Add charts for owner dashboard (revenue, utilization, top services).

### Technical Requirements
- Fetch `/api/v1/reporting/stats` (custom endpoint or aggregate existing)
- Chart library: `recharts` or `chart.js`
- 3 charts:
  1. Revenue by service type (bar chart)
  2. Machine utilization (line chart over time)
  3. Top 10 farmers by revenue (pie chart)
- Date range filter (last 7/30/90 days)

### Deliverables
1. `frontend/src/pages/AnalyticsPage.tsx`
2. `frontend/src/components/RevenueChart.tsx`
3. `frontend/src/components/UtilizationChart.tsx`
4. `frontend/src/components/TopFarmersChart.tsx`

### Success Criteria
- Charts render with real data
- Date filter updates all charts
- Responsive on mobile

### Estimated Effort
6-8 hours

---

## Task 7: Deployment Guide (DevOps/Docs)

**Branch:** `docs/deployment-guide`  
**Base:** `release/ps-alignment`  
**Owner:** [Teammate C]

### Scope
Write comprehensive deployment documentation.

### Deliverables
1. `docs/DEPLOYMENT.md` with sections:
   - Prerequisites (Docker, PostgreSQL)
   - Environment variables (from `.env.example`)
   - Build & migrate steps
   - Health check verification
   - Backup/restore procedures
   - Troubleshooting common issues
2. `docker-compose.prod.yml` (production config)
3. `nginx.conf.example` (reverse proxy sample)

### Success Criteria
- Fresh clone can be deployed following guide
- All env vars documented
- Includes rollback procedure

### Estimated Effort
3-4 hours

---

## Task 8: README Enhancement (DevOps/Docs)

**Branch:** `docs/readme-enhancement`  
**Base:** `release/ps-alignment`  
**Owner:** [Teammate C]

### Scope
Improve main README with screenshots, feature table, architecture diagram.

### Deliverables
1. Update `README.md` with:
   - Hero screenshot (schedule board)
   - Feature comparison table (Basic vs. PE differentiators)
   - Architecture diagram (React → Django REST → PostgreSQL)
   - Quick start guide
   - Link to full docs
2. Add screenshots to `docs/screenshots/`:
   - `schedule-board.png`
   - `fairness-queue.png`
   - `booking-flow.png`

### Success Criteria
- README is presentation-ready
- Screenshots show real data (not placeholders)
- Architecture diagram clear and accurate

### Estimated Effort
2-3 hours

---

## Task 9: Demo Video Script (DevOps/Docs)

**Branch:** `docs/demo-script`  
**Base:** `release/ps-alignment`  
**Owner:** [Teammate C]

### Scope
Write narration script for 3-5 minute demo video.

### Deliverables
1. `docs/DEMO_SCRIPT.md` with:
   - Intro (30s): Problem statement, target audience
   - Core features (90s): Booking flow, allocator, schedule board
   - PE differentiators (60s): Fairness ledger, area ledger, travel time
   - Technical highlights (30s): PostgreSQL constraints, Django signals, React hooks
   - Conclusion (30s): Impact, scalability, next steps
2. Slide outline (`docs/SLIDES_OUTLINE.md`) for judges' Q&A

### Success Criteria
- Script flows naturally (practice read-through)
- Covers all PS requirements
- Fits 5-minute time limit

### Estimated Effort
2-3 hours

---

## Git Workflow

### For Each Task

1. **Create Feature Branch:**
   ```bash
   git checkout release/ps-alignment
   git pull
   git checkout -b feature/schedule-board-ui  # example
   ```

2. **Develop & Commit:**
   ```bash
   # Work on task...
   git add <files>
   git commit -m "feat: implement schedule board timeline view"
   git commit -m "test: add schedule board component tests"
   git commit -m "docs: add schedule board usage example"
   ```

3. **Push & Create PR:**
   ```bash
   git push -u origin feature/schedule-board-ui
   # Create PR on GitHub/GitLab: feature/schedule-board-ui → release/ps-alignment
   ```

4. **Review & Merge:**
   - Another teammate reviews the PR
   - Request changes if needed
   - Approve + merge (squash or merge commit, team's choice)

### PR Template

```markdown
## Description
Brief summary of changes (1-2 sentences).

## Task Reference
- Task 1: Schedule Board UI

## Changes
- [ ] Added ScheduleBoard component
- [ ] Integrated /schedule API
- [ ] Added travel time tooltip
- [ ] Added tests (3 test cases)

## Screenshots
![Schedule Board](docs/screenshots/schedule-board.png)

## Testing
- [ ] All existing tests pass (307 tests)
- [ ] New tests added and passing
- [ ] Manually tested in browser (Chrome, Firefox)

## Checklist
- [ ] Code follows project style (Ruff/Prettier)
- [ ] No console errors
- [ ] Responsive on mobile
```

---

## Timeline

| Phase | Tasks | Duration | Deadline |
|-------|-------|----------|----------|
| Phase 1 | Tasks 1-3 (Frontend Dev 1) | 13-18 hours | Day 1-2 |
| Phase 2 | Tasks 4-6 (Frontend Dev 2) | 15-21 hours | Day 1-3 |
| Phase 3 | Tasks 7-9 (DevOps/Docs) | 7-10 hours | Day 2-3 |
| Integration | Test full app, fix bugs | 4-6 hours | Day 3 |

**Total:** 39-55 hours across 3 teammates (13-18 hours each)

---

## Success Metrics

**Git History:**
- ✅ 10+ commits per teammate (genuine work)
- ✅ 3+ PRs merged per teammate
- ✅ Each PR reviewed by different team member

**Functionality:**
- ✅ All frontend tasks render with real API data
- ✅ Docs are complete and accurate
- ✅ Demo video script rehearsed and timed

**Quality:**
- ✅ All 307+ tests passing
- ✅ No console errors
- ✅ Linter/formatter passes (Ruff, Prettier)

---

## Notes for Teammates

1. **Communication:** Use team Slack/Discord for blockers
2. **API Docs:** Available at `http://localhost:8000/api/v1/docs/` (Swagger UI)
3. **Seed Data:** Run `python manage.py seed_demo` to get realistic data
4. **Backend Changes:** If you need new endpoints, coordinate with Abiram
5. **Stuck?** Check existing code first (similar patterns exist)

---

**Last Updated:** 2024-12-20 03:50 UTC  
**Status:** Ready for team assignment  
**Branch:** `release/ps-alignment`  
**Next:** Assign tasks → teammates create branches → PRs → merge
