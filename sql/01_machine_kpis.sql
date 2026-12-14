-- Availability, utilisation, MTBF and MTTR for every machine.
-- Availability excludes planned service from the denominator, so only
-- breakdowns count against a machine.
WITH hours AS (
    SELECT
        machine_id,
        COUNT(*)                                            AS total_hours,
        SUM(state = 'running')                              AS running_hours,
        SUM(state = 'idle')                                 AS idle_hours,
        SUM(state = 'down')                                 AS down_hours,
        SUM(state = 'planned_service')                      AS service_hours
    FROM telemetry
    GROUP BY machine_id
),
fails AS (
    SELECT machine_id,
           COUNT(*)              AS failures,
           SUM(repair_cost_zar)  AS repair_cost_zar
    FROM failures
    GROUP BY machine_id
)
SELECT
    m.machine_id,
    m.site,
    m.machine_type,
    m.commission_year,
    h.running_hours,
    h.down_hours,
    COALESCE(f.failures, 0)                                         AS failures,
    COALESCE(f.repair_cost_zar, 0)                                  AS repair_cost_zar,
    ROUND(1.0 - 1.0 * h.down_hours / (h.total_hours - h.service_hours), 4) AS availability,
    ROUND(1.0 * h.running_hours
          / (h.total_hours - h.service_hours - h.down_hours), 4)    AS utilisation,
    ROUND(1.0 * h.running_hours / NULLIF(f.failures, 0), 1)         AS mtbf_hours,
    ROUND(1.0 * h.down_hours / NULLIF(f.failures, 0), 1)            AS mttr_hours
FROM machines m
JOIN hours h USING (machine_id)
LEFT JOIN fails f USING (machine_id)
ORDER BY availability;
