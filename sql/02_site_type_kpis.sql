-- Fleet KPIs rolled up by site and machine type.
WITH hours AS (
    SELECT t.machine_id,
           SUM(t.state = 'running')          AS running_hours,
           SUM(t.state = 'down')             AS down_hours,
           SUM(t.state = 'planned_service')  AS service_hours,
           COUNT(*)                          AS total_hours
    FROM telemetry t
    GROUP BY t.machine_id
),
fails AS (
    SELECT machine_id, COUNT(*) AS failures, SUM(repair_cost_zar) AS cost
    FROM failures GROUP BY machine_id
)
SELECT
    m.site,
    m.machine_type,
    COUNT(*)                                                         AS machines,
    SUM(COALESCE(f.failures, 0))                                     AS failures,
    ROUND(1.0 - 1.0 * SUM(h.down_hours)
          / SUM(h.total_hours - h.service_hours), 4)                 AS availability,
    ROUND(1.0 * SUM(h.running_hours) / NULLIF(SUM(f.failures), 0), 1) AS mtbf_hours,
    ROUND(1.0 * SUM(h.down_hours) / NULLIF(SUM(f.failures), 0), 1)  AS mttr_hours,
    SUM(COALESCE(f.cost, 0))                                         AS repair_cost_zar
FROM machines m
JOIN hours h USING (machine_id)
LEFT JOIN fails f USING (machine_id)
GROUP BY m.site, m.machine_type
ORDER BY m.site, m.machine_type;
