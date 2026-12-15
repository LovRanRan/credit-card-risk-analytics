-- Compare earlier flags vs no flags WITHIN each identical September code.
-- This avoids interpreting a different mix of September codes as a history effect.
-- Below 2 includes -2 and 0, whose meanings are not fully documented by UCI.
CREATE TEMP VIEW status_comparison AS
WITH counts AS (
    SELECT sep_status, count(*) AS n,
           count(*) FILTER (WHERE segment = 'Earlier flag only') AS earlier_clients,
           sum(default_next) FILTER (WHERE segment = 'Earlier flag only') AS earlier_defaults,
           count(*) FILTER (WHERE segment = 'No flags') AS never_clients,
           sum(default_next) FILTER (WHERE segment = 'No flags') AS never_defaults
    FROM labeled_profile
    WHERE sep_status < 2
    GROUP BY sep_status
)
SELECT *, n::numeric / sum(n) OVER () AS pooled_weight,
       earlier_defaults::numeric / nullif(earlier_clients, 0) AS earlier_rate,
       never_defaults::numeric / nullif(never_clients, 0) AS never_rate
FROM counts;

-- Direct standardization: the weight for each code is its share among all
-- 26,870 clients below the threshold in September, shared by both groups.
CREATE TEMP VIEW standardized_rates AS
WITH adjusted AS (
    SELECT sum(n) AS clients,
           sum(earlier_rate * pooled_weight) AS earlier_rate,
           sum(never_rate * pooled_weight) AS never_rate
    FROM status_comparison
    HAVING bool_and(earlier_clients > 0 AND never_clients > 0)
)
SELECT clients, round(100 * earlier_rate, 2) AS earlier_pct,
       round(100 * never_rate, 2) AS never_pct,
       round(100 * (earlier_rate - never_rate), 2) AS gap_pp
FROM adjusted;
