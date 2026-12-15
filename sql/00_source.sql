-- Only these nine fields enter PostgreSQL. The client ID is needed for
-- longitudinal joins but is never included in a Tableau or CSV export.
CREATE TEMP TABLE raw_card (
    client_id integer PRIMARY KEY,
    credit_limit integer NOT NULL CHECK (credit_limit > 0),
    pay_0 smallint NOT NULL, pay_2 smallint NOT NULL,
    pay_3 smallint NOT NULL, pay_4 smallint NOT NULL,
    pay_5 smallint NOT NULL, pay_6 smallint NOT NULL,
    default_next smallint NOT NULL CHECK (default_next IN (0, 1))
);
