-- Monthly fleet availability and failure count.
SELECT
    strftime('%Y-%m', t.ts)                                              AS month,
    ROUND(1.0 - 1.0 * SUM(t.state = 'down')
          / SUM(t.state <> 'planned_service'), 4)                        AS availability,
    (SELECT COUNT(*) FROM failures f
      WHERE strftime('%Y-%m', f.failed_at) = strftime('%Y-%m', t.ts))   AS failures
FROM telemetry t
GROUP BY month
ORDER BY month;
