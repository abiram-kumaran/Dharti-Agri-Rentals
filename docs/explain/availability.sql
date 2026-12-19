-- Availability / allocator horizon query (docs/04 §4.3):
-- active assignments whose work period overlaps the planning horizon for a service bundle.
EXPLAIN (ANALYZE, BUFFERS)
SELECT a.id,
       a.work_period,
       a.blocked_period,
       a.machine_id,
       a.implement_id,
       a.operator_id,
       b.field_id
FROM scheduling_assignment a
JOIN scheduling_booking b ON b.token_no = a.booking_id
WHERE a.status IN ('HELD', 'CONFIRMED', 'IN_PROGRESS')
  AND a.work_period && tstzrange(
        '2026-12-20 00:30:00+05:30'::timestamptz,
        '2026-12-27 00:30:00+05:30'::timestamptz,
        '[)'
      )
ORDER BY a.work_period;

-- Per-resource blocked-period lookup used by the confirm_assignment double-book check.
EXPLAIN (ANALYZE, BUFFERS)
SELECT a.id
FROM scheduling_assignment a
WHERE a.machine_id = (SELECT id FROM catalog_machine WHERE asset_code = 'TRC-01')
  AND a.status IN ('HELD', 'CONFIRMED', 'IN_PROGRESS')
  AND a.blocked_period && tstzrange(
        '2026-12-20 07:30:00+05:30'::timestamptz,
        '2026-12-20 12:30:00+05:30'::timestamptz,
        '[)'
      );
