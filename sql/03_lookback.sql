-- How many *distinct clients* are added for each extra month of history?
-- Use the most recent flag to give each client one first qualifying window.
-- The next-month outcome stays fixed across all six retrospective comparisons.
CREATE TEMP TABLE lookback_by_limit AS
WITH horizons AS (
    SELECT m AS months, (DATE '2005-09-01' - make_interval(months => m - 1))::date AS since
    FROM generate_series(1, 6) AS h(m)
), counts AS (
    SELECT months, limit_band,
           count(*)::int AS clients, sum(default_next)::int AS defaults,
           count(*) FILTER (WHERE last_flag >= since)::int AS flagged_clients,
           sum(default_next) FILTER (WHERE last_flag >= since)::int AS flagged_defaults
    FROM labeled_profile CROSS JOIN horizons
    GROUP BY months, limit_band
)
SELECT *,
       flagged_clients - lag(flagged_clients, 1, 0) OVER w AS added_clients,
       flagged_defaults - lag(flagged_defaults, 1, 0) OVER w AS added_defaults
FROM counts
WINDOW w AS (PARTITION BY limit_band ORDER BY months);

-- Marginal rates show how the newly included clients differ from the wider pool.
CREATE TEMP VIEW lookback_comparison AS
WITH total AS (
    SELECT months, sum(clients) AS clients, sum(defaults) AS defaults,
           sum(flagged_clients) AS flagged_clients, sum(flagged_defaults) AS flagged_defaults,
           sum(added_clients) AS added_clients, sum(added_defaults) AS added_defaults
    FROM lookback_by_limit
    GROUP BY months
)
SELECT months, flagged_clients, flagged_defaults,
       round(100.0 * flagged_clients / clients, 2) AS clients_pct,
       round(100.0 * flagged_defaults / defaults, 2) AS share_of_defaults_pct,
       round(100.0 * flagged_defaults / nullif(flagged_clients, 0), 2) AS default_pct,
       added_clients, added_defaults,
       round(100.0 * added_defaults / nullif(added_clients, 0), 2) AS added_default_pct
FROM total;
