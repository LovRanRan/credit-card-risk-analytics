-- Source published as one record per client. The six month suffixes are
-- irregular: September is PAY_0, and there is no PAY_1.
-- All objects are connection-local so repeated runs cannot append to a prior extract.
CREATE TEMP TABLE card_month (
    client_id integer NOT NULL,
    month_start date NOT NULL,
    credit_limit integer NOT NULL CHECK (credit_limit > 0),
    status_code smallint NOT NULL CHECK (status_code BETWEEN -2 AND 9),
    flagged boolean NOT NULL,
    PRIMARY KEY (client_id, month_start)
);

INSERT INTO card_month
SELECT r.client_id, v.month_start, r.credit_limit, v.status_code, v.status_code >= 2
FROM raw_card AS r
CROSS JOIN LATERAL (VALUES
    (DATE '2005-04-01', r.pay_6),
    (DATE '2005-05-01', r.pay_5),
    (DATE '2005-06-01', r.pay_4),
    (DATE '2005-07-01', r.pay_3),
    (DATE '2005-08-01', r.pay_2),
    (DATE '2005-09-01', r.pay_0)
) AS v(month_start, status_code);

ANALYZE card_month;

-- Only the observed repayment fields enter the windows. No outcome join yet.
CREATE TEMP TABLE payment_history AS
SELECT m.*,
       lag(flagged) OVER by_client AS was_flagged,
       max(month_start) FILTER (WHERE flagged) OVER (
           by_client ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
       ) AS last_flag,
       count(*) FILTER (WHERE flagged) OVER (
           by_client ROWS BETWEEN 5 PRECEDING AND 1 PRECEDING
       )::int AS earlier_flags,
       CASE WHEN credit_limit < 100000 THEN 'Under 100k'
            WHEN credit_limit < 200000 THEN '100k to <200k'
            WHEN credit_limit < 300000 THEN '200k to <300k'
            ELSE '300k and up' END AS limit_band
FROM card_month AS m
WINDOW by_client AS (PARTITION BY client_id ORDER BY month_start);

CREATE UNIQUE INDEX payment_history_pk ON payment_history(client_id, month_start);
ANALYZE payment_history;
