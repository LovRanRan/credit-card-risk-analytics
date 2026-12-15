-- Five adjacent-month pairs per client. April has no observable March state.
-- Entry and exit rates have different starting populations.
CREATE TEMP TABLE transitions AS
SELECT month_start, limit_band,
       count(*) FILTER (WHERE NOT was_flagged AND NOT flagged)::int AS stayed_below,
       count(*) FILTER (WHERE NOT was_flagged AND flagged)::int AS entered,
       count(*) FILTER (WHERE was_flagged AND NOT flagged)::int AS exited,
       count(*) FILTER (WHERE was_flagged AND flagged)::int AS stayed_above
FROM payment_history
WHERE was_flagged IS NOT NULL
GROUP BY month_start, limit_band;

CREATE TEMP VIEW transition_summary AS
WITH total AS (
    SELECT month_start, sum(stayed_below + entered) AS prior_below,
           sum(exited + stayed_above) AS prior_flagged,
           sum(entered) AS entered, sum(exited) AS exited,
           sum(entered + stayed_above) AS now_flagged
    FROM transitions GROUP BY month_start
)
SELECT month_start, prior_below, prior_flagged, entered, exited, now_flagged,
       round(100.0 * entered / nullif(prior_below, 0), 2) AS entry_pct,
       round(100.0 * exited / nullif(prior_flagged, 0), 2) AS exit_pct
FROM total;
