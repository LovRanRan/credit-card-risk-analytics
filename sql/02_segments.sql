-- Segment assignment uses information available through September only.
-- The first branch includes both new and continuing 2+ month delays.
CREATE TEMP TABLE profile AS
SELECT client_id, limit_band, status_code AS sep_status, last_flag,
       earlier_flags + flagged::int AS flag_months,
       CASE WHEN flagged THEN 'September flag'
            WHEN earlier_flags > 0 THEN 'Earlier flag only'
            ELSE 'No flags' END AS segment
FROM payment_history
WHERE month_start = DATE '2005-09-01';

ALTER TABLE profile ADD PRIMARY KEY (client_id);

-- The October outcome enters once per client. Never sum it at monthly grain.
CREATE TEMP VIEW labeled_profile AS
SELECT p.*, r.default_next
FROM profile AS p
JOIN raw_card AS r USING (client_id);

-- Smallest slice shipped in the cohort dashboard. Pool the sparse tail.
-- Tableau recomputes rates from additive counts after every filter.
CREATE TEMP TABLE tableau_cohorts AS
SELECT limit_band, segment,
       CASE WHEN flag_months >= 4 THEN '4+' ELSE flag_months::text END AS frequency,
       count(*)::int AS clients, sum(default_next)::int AS defaults
FROM labeled_profile
GROUP BY 1, 2, 3;

CREATE TEMP VIEW segment_summary AS
WITH grouped AS (
    SELECT coalesce(limit_band, 'All limits') AS limit_band, segment,
           sum(clients)::int AS clients, sum(defaults)::int AS defaults
    FROM tableau_cohorts
    GROUP BY GROUPING SETS ((limit_band, segment), (segment))
), shares AS (
    SELECT *,
           clients::numeric / sum(clients) OVER w AS client_share,
           defaults::numeric / sum(defaults) OVER w AS default_share
    FROM grouped
    WINDOW w AS (PARTITION BY limit_band)
)
SELECT limit_band, segment, clients, defaults,
       round(100.0 * defaults / clients, 2) AS default_pct,
       round(100 * client_share, 2) AS clients_pct,
       round(100 * default_share, 2) AS share_of_defaults_pct,
       round(default_share / nullif(client_share, 0), 2) AS lift_vs_portfolio
FROM shares;
