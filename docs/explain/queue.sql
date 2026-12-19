-- Public fair queue (docs/05 GET /queue) using the partial booking_queue_idx:
-- ordered by (priority_tier, queue_ts, village name, token_no), parents only (no children).
EXPLAIN (ANALYZE, BUFFERS)
SELECT b.token_no,
       f.name,
       fld.village_id,
       v.name,
       st.code,
       b.priority_tier,
       b.queue_ts,
       b.status,
       b.estimated_start,
       b.window_start,
       b.window_end
FROM scheduling_booking b
JOIN farmers_farmer f ON f.id = b.farmer_id
JOIN farmers_field fld ON fld.id = b.field_id
JOIN farmers_village v ON v.id = fld.village_id
JOIN catalog_servicetype st ON st.id = b.service_type_id
WHERE b.status IN ('REQUESTED', 'WAITLISTED', 'CONFIRMED')
  AND NOT EXISTS (
        SELECT 1 FROM scheduling_booking c WHERE c.parent_id = b.token_no
      )
ORDER BY b.priority_tier, b.queue_ts, v.name, b.token_no
LIMIT 50;

-- Waitlist position for one service (same ordering, waiting statuses only).
EXPLAIN (ANALYZE, BUFFERS)
SELECT b.token_no
FROM scheduling_booking b
JOIN farmers_field fld ON fld.id = b.field_id
JOIN farmers_village v ON v.id = fld.village_id
WHERE b.service_type_id = (SELECT id FROM catalog_servicetype WHERE code = 'TRACTOR_ROTAVATOR')
  AND b.status IN ('REQUESTED', 'WAITLISTED')
  AND NOT EXISTS (
        SELECT 1 FROM scheduling_booking c WHERE c.parent_id = b.token_no
      )
ORDER BY b.priority_tier, b.queue_ts, v.name, b.token_no;
