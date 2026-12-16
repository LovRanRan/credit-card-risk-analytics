# Credit Card Customer & Risk Analytics

**How much payment history is worth reviewing?** Among 30,000 cardholders in Taiwan, 1,703 people who defaulted the following month had a delay of at least two months in April–August but fell below that threshold in September. A September-only review would miss this group, which accounted for **25.7% of all next-month defaults**.

[Interactive dashboard](https://david-zhou.com/#credit-risk) · [Tableau gallery](tableau/README.md) · [Download the packaged workbook](https://raw.githubusercontent.com/LovRanRan/credit-card-risk-analytics/main/tableau/Credit%20Card%20Customer%20and%20Risk%20Analytics.twbx) · [PostgreSQL queries](sql/) · [Metric definitions](docs/methods.md)

[![Lookback comparison. At four months, 24.7% of clients account for 55.5% of next-month defaults.](docs/lookback.png)](https://david-zhou.com/#credit-risk)

*Static preview drawn from the workbook layout and aggregate counts. The workbook contains three editable dashboards and a shared credit limit selector.*

## What changes with a longer window?

A client is flagged once if any repayment code in the window is at least 2. All six windows end in September 2005 and use the same outcome month.

| History reviewed | Clients flagged | Share of clients | Defaults in group | Share of all defaults | Default rate in group |
|:--|--:|--:|--:|--:|--:|
| September | 3,130 | 10.4% | 2,177 | 32.8% | 69.6% |
| August–September | 5,401 | 18.0% | 3,122 | 47.0% | 57.8% |
| June–September | 7,409 | 24.7% | 3,682 | 55.5% | 49.7% |
| April–September | 8,380 | 27.9% | 3,880 | 58.5% | 46.3% |

**A capacity example.** Suppose an analyst can review at most 7,500 of the 30,000 records. Four months is the longest window that fits. Adding May would take the count to 7,841, with 96 additional defaults among 432 additional clients. The 25% cap illustrates a trade-off and can be changed using the [six-window results](data/aggregates/lookback.csv).

**Why keep prior delays visible?** Among clients below the threshold in September, the next-month default rate was **32.4%** with a prior flag and **12.7%** without one. The gap narrowed from 19.7 to 14.9 percentage points after giving both groups the same mix of September repayment codes. [See the calculation and sample sizes](docs/methods.md#comparing-like-september-statuses).

**What I would monitor.** Report the earlier-only group separately, alongside new and continuing delays. Before using a lookback rule operationally, repeat the comparison on later cohorts and estimate the cost of additional reviews. This historical sample has one outcome month and cannot establish how many defaults any action would prevent.

## SQL and Tableau

| Question | PostgreSQL work | Output |
|:--|:--|:--|
| How does payment history vary across clients? | [Reshape six columns](sql/01_history.sql) into 180,000 client-months. Use window functions and [join one outcome per client](sql/02_segments.sql). | [Default overview](docs/overview.png) |
| Which extra clients enter each window? | [Compare six horizons](sql/03_lookback.sql) with filtered counts and `LAG` by credit limit band. | [Lookback comparison](docs/lookback.png) |
| Does September status explain the gap? | [Apply common weights](sql/04_status_mix.sql) to rates within the same repayment code. | [Adjusted rates](data/aggregates/standardized.csv) |
| How many clients enter or leave delayed status? | [Compare adjacent months](sql/05_transitions.sql) across 150,000 client-month pairs and [balance the counts](sql/06_reconcile.sql). | [Monthly flows](docs/monthly.png) |

Tableau calculates rates from sums of counts. The three Hyper extracts have different levels of detail and remain separate. The parameter applies to all three dashboards. No live database connection is required to use the workbook.

## Reproduce the project

The [build guide](docs/methods.md#rebuild-and-check) covers dependencies, tests and the optional database connection. After installing PostgreSQL 16 and Python 3.12 on macOS or Linux, put `initdb` and `pg_ctl` on your PATH and run as a regular user.

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
make rebuild
```

To check the published workbook without downloading client data, install the same Python dependencies and run `python tests/check_workbook.py`.

## Data

I. Yeh (2009), [Default of Credit Card Clients](https://doi.org/10.24432/C55S3H), UCI Machine Learning Repository, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The analysis reshapes payment codes, bands credit limits in NT dollars, groups clients and calculates rates. The repository distributes aggregate derivatives only. The sample describes Taiwan in 2005 and does not represent a current U.S. card portfolio.
