# EXPLAIN ANALYZE captures

Captured against the local seeded PostgreSQL 16 database (`agent-pack-db-1`, `dharti`) on 2026-12-19 with
`psql -U dharti -d dharti`. Each `.sql` file contains the exact query used; the matching `.txt` file is
the raw `EXPLAIN (ANALYZE, BUFFERS)` output.

- `availability.sql` / `availability.txt` — active-assignment horizon lookup used by availability/allocator,
  plus the per-machine `blocked_period && ...` lookup that hits the `no_machine_overlap` GiST EXCLUDE index.
- `queue.sql` / `queue.txt` — public fair-queue query (`/queue`, parents only, ordered by
  `priority_tier, queue_ts, village, token_no`, `LIMIT 50`) and waitlist-position query for one service.

The demo DB currently has one booking/assignment and reference data (25 machines, 40 villages, 1,560 travel
times), so PostgreSQL chooses sequential scans for the tiny booking/assignment tables; the per-machine
overlap check already uses the GiST exclusion index `no_machine_overlap`. The queue ordering is backed by
`scheduling_booking_queue_idx(service_type_id, status, priority_tier, queue_ts)` (docs/03).
