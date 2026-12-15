# Tableau dashboard gallery

[**Download the packaged workbook (.twbx)**](https://raw.githubusercontent.com/LovRanRan/credit-card-risk-analytics/main/tableau/Credit%20Card%20Customer%20and%20Risk%20Analytics.twbx) · [SQL](../sql/) · [Methods](../docs/methods.md) · [Project overview](../README.md)

Open the package in Tableau Desktop. Use **Credit limit (NT$)** in the top right to switch between the full sample and four limit bands. The figures below are static previews generated from workbook layout coordinates, colors and SQL results. Tableau handles the live controls, labels and axis scaling.

## 1. Default overview

**Which group has the highest rate, and which has the most defaults?** September-flagged clients have the highest rate at 69.6%. The much larger group with no flags contributes the most defaults, 2,756. The orange KPI shows the share of *all* defaults from clients flagged only before September.

![Default rates, default counts and flagged months for 30,000 clients](../docs/overview.png)

## 2. Lookback comparison

**What does one more month add?** Including August expands the September group by 2,271 clients. Of these, 945 defaulted the following month. At the other end of the chart, adding April brings in 539 more clients, including 102 defaults. The bottom row counts each client only at the first window that includes them.

![Coverage and incremental results for windows of one to six months](../docs/lookback.png)

## 3. Monthly flows

**Why did the flagged count fall in September?** August ended with 4,410 flagged clients. There were 991 entries and 2,271 exits in September, leaving 3,130. The exit rate divides by the previous month's flagged count. The entry rate uses everyone else.

![Entry and exit counts and rates between May and September](../docs/monthly.png)

## Check the selector

For the first dashboard, these are the expected results from the [cohort counts](../data/aggregates/cohorts.csv). Each selection also updates the two other dashboards.

| Limit in NT$ | Clients | Defaults | Default rate | Earlier-only share of defaults |
|:--|--:|--:|--:|--:|
| All limits | 30,000 | 6,636 | 22.1% | 25.7% |
| Under 100k | 11,450 | 3,412 | 29.8% | 31.4% |
| 100k to <200k | 7,400 | 1,537 | 20.8% | 23.5% |
| 200k to <300k | 6,033 | 987 | 16.4% | 18.6% |
| 300k and up | 5,117 | 700 | 13.7% | 12.4% |

The [workbook generator](../scripts/workbook.py) packages 15 worksheets and 3 aggregate Hyper files. [Automated checks](../tests/check_workbook.py) verify the package, sheet bindings, formulas, counts and parameter scopes. The previews are drawn by a [separate script](../scripts/preview.py). The final package has not undergone a manual Tableau Desktop rendering and interaction test.

Data derived from I. Yeh (2009), [Default of Credit Card Clients](https://doi.org/10.24432/C55S3H), UCI, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
