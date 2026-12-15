# Measurement and reproducibility

[Overview](../README.md) · [Tableau gallery](../tableau/README.md) · [SQL files](../sql/) · [CSV results](../data/aggregates/)

## Source and time order

I. Yeh (2009), [Default of Credit Card Clients](https://doi.org/10.24432/C55S3H), UCI Machine Learning Repository, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). See the [data dictionary](https://archive.ics.uci.edu/dataset/350/default+of+credit+card+clients) and [original download](https://archive.ics.uci.edu/static/public/350/default+of+credit+card+clients.zip).

* The source has 30,000 clients in Taiwan. The local loader checks the original spreadsheet's SHA-256, shape and headers before copying nine fields into a temporary PostgreSQL table.
* The six payment codes run **April to September 2005** in the order `PAY_6`, `PAY_5`, `PAY_4`, `PAY_3`, `PAY_2`, `PAY_0`. A flag means a recorded delay of at least two months (code ≥2). This is an analytical cutoff. It cannot establish the exact number of days overdue.
* UCI does not fully define the observed codes −2 and 0. Both remain below the threshold and separate in the status comparison. An exit means a move below the threshold. It does not establish full repayment. A single continuing delay can produce multiple flagged months.
* `LIMIT_BAL` is the supplied limit in New Taiwan dollars. The four bands use lower-inclusive boundaries at 100,000, 200,000 and 300,000. The dataset has one limit per client, so the analysis holds it fixed.
* The source has **one** next-month default label per client. The SQL uses only the history to assign segments and then attaches that label to the September snapshot. No monthly default series can be inferred from a single outcome.
* Client IDs stay in temporary staging and never enter the exported data. Demographics, itemized bill amounts and payment amounts are excluded from the analysis.

## Three groups and three denominators

[SQL](../sql/02_segments.sql) · [Counts by group and credit limit](../data/aggregates/segments.csv)

| History | Clients | Next-month defaults | Rate in group | Share of all defaults |
|:--|--:|--:|--:|--:|
| September flag, regardless of earlier months | 3,130 | 2,177 | 69.55% | 32.81% |
| At least one April–August flag but none in September | 5,250 | 1,703 | 32.44% | 25.66% |
| No flag in the six observed months | 21,620 | 2,756 | 12.75% | 41.53% |
| **Total** | **30,000** | **6,636** | **22.12%** | **100%** |

Using the middle row, 5,250 / 30,000 is the **share of clients**, 1,703 / 5,250 is the **within-group default rate**, and 1,703 / 6,636 is the **share of defaults**. The relative rate in `segments.csv` divides the group's rate by the rate for the selected limit band. The workbook rounds from original counts, so 2,756 / 21,620 displays as 12.7% at one decimal and 12.75% at two.

## Comparing like September statuses

[SQL](../sql/04_status_mix.sql) · [Inputs](../data/aggregates/status_mix.csv) · [Result](../data/aggregates/standardized.csv)

The earlier-only group includes a larger share of code 1 clients than the no-flag group. To check how much the current status mix matters, restrict the comparison to the 26,870 people below the threshold in September.

| September code | Pooled clients | Prior flag, defaults / clients | No flag, defaults / clients |
|--:|--:|--:|--:|
| −2 | 2,759 | 18 / 78 | 347 / 2,681 |
| −1 | 5,686 | 301 / 940 | 653 / 4,746 |
| 0 | 14,737 | 554 / 2,233 | 1,334 / 12,504 |
| 1 | 3,688 | 830 / 1,999 | 422 / 1,689 |

For each group, multiply its default rate in each row by that row's share of all 26,870 clients. Sum the four products using unrounded values. This direct standardization yields **28.45% vs. 13.52%**, a gap of **14.93 percentage points**. All four codes show the same direction. The smallest group has only 78 clients, so the individual rates warrant caution.

The direction also holds in each of the four credit limit bands considered separately. The standardization adjusts only for September status. Other differences between the groups remain. This is a descriptive comparison on one historical sample.

## Tables behind the dashboards

| Extract source | One row per | Rows | What to sum |
|:--|:--|--:|:--|
| [cohorts.csv](../data/aggregates/cohorts.csv) | Limit band, history group and flag frequency | 36 | Clients and next-month defaults. The 4+ bucket pools four to six flags. |
| [lookback_by_limit.csv](../data/aggregates/lookback_by_limit.csv) | Limit band and months of history | 24 | Within a horizon, sum across bands. Each horizon starts with the same population. |
| [monthly_flows.csv](../data/aggregates/monthly_flows.csv) | Limit band and current month | 20 | Within a month, sum the four mutually exclusive transitions. |

**Lookback.** Find the last flag by September using a running `MAX` with a filter. For each lookback length from one to six, count clients whose last flag falls inside the window. Subtract the preceding window with `LAG` to get the marginal counts. Every newly included client contributes once. Summing those increments for months two through six recovers the earlier-only group of 5,250, including 1,703 defaults. See [the query](../sql/03_lookback.sql) and [all six windows](../data/aggregates/lookback.csv).

**Monthly changes.** The [flow query](../sql/05_transitions.sql) uses the preceding month's status. April has no observed predecessor. The entry rate is entries divided by clients previously below threshold. The exit rate is exits divided by clients previously flagged. The [monthly totals](../data/aggregates/transitions.csv) satisfy opening flagged + entries − exits = closing flagged.

**Tableau calculations.** The shared credit limit parameter selects the counts to include in each sum. Rates divide the two selected sums, preserving each group's size. The dashboards keep these extracts separate to avoid multiplying client counts by either months or horizons.

## Rebuild and check

The project was tested with Python 3.12 and PostgreSQL 16 on macOS. The default build uses a temporary PostgreSQL cluster with a private Unix socket and no TCP listener. It stops the cluster after export. The original archive is cached locally at `data/raw/uci350.zip` and excluded from Git.

After the [installation steps](../README.md#reproduce-the-project), run the following from the repository root.

| Command | Purpose |
|:--|:--|
| `make rebuild` | Download and verify the source, run the seven SQL files, check the eight CSVs independently, package the workbook, inspect the extracts and redraw the gallery. Replaces generated files. |
| `make verify` | Check the cached source against every CSV value and inspect the existing workbook. |
| `make preview` | Redraw the gallery from the aggregate files and workbook layout. Fonts may differ by system. |
| `make schema` | Download checksum-pinned 2026.1 and 2026.3 [Tableau reference schemas](https://github.com/tableau/tableau-document-schemas) and check the TWB structure. Requires network access. |

If PostgreSQL is already running locally, `python scripts/build.py --dsn "dbname=postgres"` can replace the temporary cluster step. It uses transaction-local settings and temporary objects. Run `python tests/reconcile.py`, `python scripts/workbook.py`, `python tests/check_workbook.py` and `make preview` in order afterward. Use a normal Python interpreter with assertions enabled.

[SQL checks](../sql/06_reconcile.sql) reject inconsistent client counts, missing comparison cells, duplicated monthly outcomes and unbalanced transitions. A [separate Python pass](../tests/reconcile.py) reads the source in reverse chronological order and checks all 111 aggregate rows and rounding without importing the SQL pipeline.

The [packaging test](../tests/check_workbook.py) inspects the Tableau document, formula text, sheet references, five parameter settings and all 80 Hyper rows. The [schema check](../tests/schema.py) supplies local definitions for two imports without locations after confirming that the workbook uses no namespaced attributes. The workbook uses the older 18.1 document format with explicit feature flags. The schema tests are structural checks only. Neither they nor the [static previews](../scripts/preview.py) certify how a specific Tableau release renders the workbook.
