-- Which components cause the most downtime? Running share uses a window function.
WITH by_component AS (
    SELECT
        component,
        COUNT(*)                                                        AS failures,
        SUM((julianday(restored_at) - julianday(failed_at)) * 24.0)     AS downtime_hours,
        SUM(repair_cost_zar)                                            AS repair_cost_zar
    FROM failures
    GROUP BY component
)
SELECT
    component,
    failures,
    ROUND(downtime_hours, 0)                                            AS downtime_hours,
    repair_cost_zar,
    ROUND(downtime_hours / SUM(downtime_hours) OVER (), 4)              AS downtime_share,
    ROUND(SUM(downtime_hours) OVER (ORDER BY downtime_hours DESC
                                    ROWS UNBOUNDED PRECEDING)
          / SUM(downtime_hours) OVER (), 4)                             AS cumulative_share
FROM by_component
ORDER BY downtime_hours DESC;
