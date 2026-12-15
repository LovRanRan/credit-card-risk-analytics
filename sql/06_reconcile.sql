-- Each query must return no violations. Fail inside the transaction before export.
DO $quality$
BEGIN
    IF (SELECT count(*) FROM raw_card) <> 30000
       OR (SELECT sum(default_next) FROM raw_card) <> 6636 THEN
        RAISE EXCEPTION 'Unexpected UCI 350 snapshot';
    END IF;
    IF (SELECT count(*) FROM card_month) <> 180000
       OR EXISTS (SELECT 1 FROM card_month GROUP BY client_id HAVING count(*) <> 6)
       OR (SELECT count(*) FROM labeled_profile) <> 30000 THEN
        RAISE EXCEPTION 'Client or monthly grain changed';
    END IF;
    IF (SELECT sum(clients) FROM tableau_cohorts) <> 30000
       OR (SELECT sum(defaults) FROM tableau_cohorts) <> 6636
       OR EXISTS (SELECT 1 FROM tableau_cohorts WHERE defaults NOT BETWEEN 0 AND clients)
       OR (SELECT count(*) FROM standardized_rates) <> 1 THEN
        RAISE EXCEPTION 'Cohort denominators are incomplete';
    END IF;
    IF (SELECT count(*) FROM lookback_by_limit) <> 24
       OR EXISTS (SELECT 1 FROM lookback_by_limit
                  WHERE added_clients <= 0 OR added_defaults NOT BETWEEN 0 AND added_clients
                     OR flagged_clients > clients OR flagged_defaults > defaults)
       OR EXISTS (
           SELECT 1 FROM lookback_by_limit w
           JOIN segment_summary s USING (limit_band)
           WHERE s.segment = 'Earlier flag only' AND w.months >= 2
           GROUP BY w.limit_band, s.clients, s.defaults
           HAVING sum(w.added_clients) <> s.clients OR sum(w.added_defaults) <> s.defaults
       ) THEN
        RAISE EXCEPTION 'Lookback increments do not match the earlier-only group';
    END IF;
    IF (SELECT count(*) FROM transition_summary) <> 5 OR EXISTS (
        SELECT 1 FROM transition_summary
        WHERE prior_below + prior_flagged <> 30000
           OR prior_flagged + entered - exited <> now_flagged
    ) OR EXISTS (
        SELECT 1 FROM (
            SELECT month_start, now_flagged, lead(prior_flagged) OVER (ORDER BY month_start) AS next_open
            FROM transition_summary
        ) w WHERE now_flagged <> next_open
    ) THEN
        RAISE EXCEPTION 'Monthly movement does not balance';
    END IF;
END;
$quality$;
