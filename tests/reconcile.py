"""Recompute every published CSV from the original UCI sheet without using SQL."""

import csv
from bisect import bisect_right
from collections import Counter, defaultdict
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from zipfile import ZipFile

import xlrd

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
BANDS = ("Under 100k", "100k to <200k", "200k to <300k", "300k and up")
ALL = "All limits"
CURRENT, EARLY, NONE = "September flag", "Earlier flag only", "No flags"


def rate(num, denom):
    return Decimal(num) / Decimal(denom)


def rounded(number, decimals=2):
    return str(number.quantize(Decimal(1).scaleb(-decimals), rounding=ROUND_HALF_UP))


def pct(num, denom, decimals=2):
    return rounded(100 * rate(num, denom), decimals)


def compare(name, columns, expected):
    """Compare exact counts and decimal rounding. Repeated rows must also match."""
    with (DATA / "aggregates" / (name + ".csv")).open(encoding="utf8") as f:
        rows = csv.reader(f)
        assert next(rows) == columns.split(), name
        got = Counter(tuple(r) for r in rows)
    want = Counter(tuple(map(str, r)) for r in expected)
    assert got == want, (name, got - want, want - got)
    print(f"{name:16} {want.total():2} rows matched")


def read_rows():
    path = DATA / "raw/uci350.zip"
    if not path.exists():
        raise SystemExit("Run python scripts/build.py first to cache the UCI source.")
    with ZipFile(path) as archive:
        sheet = xlrd.open_workbook(
            file_contents=archive.read("default of credit card clients.xls")
        ).sheet_by_index(0)
    # Physical column positions are a separate check on the loader's header lookup.
    assert sheet.row_values(1)[6:12] == ["PAY_0", "PAY_2", "PAY_3", "PAY_4", "PAY_5", "PAY_6"]
    assert sheet.cell_value(1, 24) == "default payment next month"
    ids = set()
    for i in range(2, sheet.nrows):
        row = sheet.row_values(i)
        assert row[0] not in ids and row[1] > 0 and row[24] in (0, 1)
        ids.add(row[0])
        band = BANDS[bisect_right([100000, 200000, 300000], row[1])]
        yield band, [int(n) for n in row[6:12]], int(row[24])
    assert len(ids) == 30000


def main():
    cohorts = defaultdict(Counter)
    groups = defaultdict(Counter)
    totals = defaultdict(Counter)
    codes = defaultdict(Counter)
    windows = defaultdict(Counter)
    additions = defaultdict(Counter)
    moves = defaultdict(Counter)
    for band, history, outcome in read_rows():
        # Keep the XLS order (newest first), independently of the SQL month axis.
        flags = [value > 1 for value in history]
        label = CURRENT if flags[0] else EARLY if any(flags) else NONE
        frequency = str(sum(flags)) if sum(flags) < 4 else "4+"
        cohorts[band, label, frequency][outcome] += 1
        for scope in (ALL, band):
            groups[scope, label][outcome] += 1
            totals[scope][outcome] += 1
        if not flags[0]:
            codes[history[0], label][outcome] += 1
        for months in range(1, 7):
            if any(flags[:months]):
                for scope in (ALL, band):
                    windows[months, scope][outcome] += 1
                    if not any(flags[: months - 1]):
                        additions[months, scope][outcome] += 1
        for j in range(5):
            month = f"2005-{9 - j:02}-01"
            moves[month, band][flags[j + 1], flags[j]] += 1

    n, d = totals[ALL].total(), totals[ALL][1]
    assert (n, d) == (30000, 6636)
    compare(
        "cohorts",
        "limit_band segment frequency clients defaults",
        [(*key, c.total(), c[1]) for key, c in cohorts.items()],
    )
    segment_rows = []
    for (band, label), c in groups.items():
        pop = totals[band]
        clients, defaults = c.total(), c[1]
        relative_rate = rate(defaults * pop.total(), clients * pop[1])
        segment_rows.append(
            (
                band,
                label,
                clients,
                defaults,
                pct(defaults, clients),
                pct(clients, pop.total()),
                pct(defaults, pop[1]),
                rounded(relative_rate),
            )
        )
    compare(
        "segments",
        "limit_band segment clients defaults default_pct clients_pct share_of_defaults_pct lift_vs_portfolio",
        segment_rows,
    )
    detail, horizons = [], []
    for (months, band), counts in windows.items():
        extra = additions[months, band]
        if band == ALL:
            horizons.append(
                (
                    months,
                    counts.total(),
                    counts[1],
                    pct(counts.total(), n),
                    pct(counts[1], d),
                    pct(counts[1], counts.total()),
                    extra.total(),
                    extra[1],
                    pct(extra[1], extra.total()),
                )
            )
        else:
            detail.append(
                (
                    months,
                    band,
                    totals[band].total(),
                    totals[band][1],
                    counts.total(),
                    counts[1],
                    extra.total(),
                    extra[1],
                )
            )
    compare(
        "lookback",
        "months flagged_clients flagged_defaults clients_pct share_of_defaults_pct default_pct added_clients added_defaults added_default_pct",
        horizons,
    )
    compare(
        "lookback_by_limit",
        "months limit_band clients defaults flagged_clients flagged_defaults added_clients added_defaults",
        detail,
    )

    mix = []
    weighted_early = weighted_none = Decimal(0)
    below = n - windows[1, ALL].total()
    for code in sorted({key[0] for key in codes}):
        a, b = codes[code, EARLY], codes[code, NONE]
        size = a.total() + b.total()
        ar, br = rate(a[1], a.total()), rate(b[1], b.total())
        assert ar > br
        weighted_early += ar * size
        weighted_none += br * size
        mix.append(
            (
                code,
                size,
                a.total(),
                a[1],
                b.total(),
                b[1],
                pct(size, below, 4),
                rounded(100 * ar),
                rounded(100 * br),
            )
        )
    compare(
        "status_mix",
        "sep_status n earlier_clients earlier_defaults never_clients never_defaults weight_pct earlier_pct never_pct",
        mix,
    )
    compare(
        "standardized",
        "clients earlier_pct never_pct gap_pp",
        [
            (
                below,
                pct(weighted_early, below),
                pct(weighted_none, below),
                pct(weighted_early - weighted_none, below),
            )
        ],
    )

    states = [(False, False), (False, True), (True, False), (True, True)]
    compare(
        "monthly_flows",
        "month_start limit_band stayed_below entered exited stayed_above",
        [(*key, *(c[state] for state in states)) for key, c in moves.items()],
    )
    monthly = []
    for month in sorted({key[0] for key in moves}):
        lo, up, down, hi = [sum(moves[month, band][s] for band in BANDS) for s in states]
        assert lo + up + down + hi == n
        monthly.append(
            (month, lo + up, down + hi, up, down, up + hi, pct(up, lo + up), pct(down, hi + down))
        )
    compare(
        "transitions",
        "month_start prior_below prior_flagged entered exited now_flagged entry_pct exit_pct",
        monthly,
    )
    assert monthly[-1][5] == windows[1, ALL].total()
    print(
        f"Verified {n:,} clients, {n * 6:,} client-months, {n * 5:,} adjacent pairs and {d:,} outcomes labeled 1."
    )


if __name__ == "__main__":
    main()
