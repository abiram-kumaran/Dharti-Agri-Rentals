# Screenshots Directory

## Placeholder Notice

The screenshot files referenced in SUBMISSION.md are placeholders. For the final hackathon submission, replace these with actual screenshots from the running application.

### Required Screenshots

1. **schedule-board-placeholder.png**
   - Navigate to: `/app/schedule` (after login as Owner)
   - Show: Weekly timeline with machine assignments and travel time tooltips
   - Resolution: 1920x1080

2. **fairness-queue-placeholder.png**
   - Navigate to: `/app/fairness` (requires FEATURE_FAIRNESS_LEDGER=1)
   - Show: Priority tiers (1-3) with override audit log
   - Resolution: 1920x1080

3. **booking-flow-placeholder.png**
   - Navigate to: `/app/bookings/create`
   - Show: Multi-step wizard (farmer → field → service → window)
   - Resolution: 1920x1080

4. **farmer-statement-placeholder.png**
   - Navigate to: `/app/farmers/:id/statement`
   - Show: Invoices, payments, current balance
   - Resolution: 1920x1080

## How to Capture Screenshots

### Using Browser Developer Tools
1. Start the application: `docker compose up -d && cd frontend && npm run dev`
2. Login as Owner (phone: 9876500001, password: demo1234)
3. Open browser developer tools (F12)
4. Set device toolbar to 1920x1080 resolution
5. Navigate to each page and take screenshots
6. Save with exact filenames above (remove `-placeholder` suffix)

### Using Command Line (macOS)
```bash
# Capture specific window
screencapture -w schedule-board.png

# Capture selection
screencapture -s fairness-queue.png
```

### Using Command Line (Linux)
```bash
gnome-screenshot -w  # Window
gnome-screenshot -a  # Area
```

## Alternative: Use Demo Data

If you don't have time to capture real screenshots, the seed data provides realistic demo scenarios:
- 120 farmers across 40 villages
- 60 historical jobs (₹2.1L revenue)
- 25 machines with assignments
- Fairness overrides with reasons
- Completed invoices and payments

Just make sure the app is running and navigate to the relevant pages.

---

**Note:** These placeholders are for documentation purposes. Real screenshots significantly improve the submission's visual appeal.
