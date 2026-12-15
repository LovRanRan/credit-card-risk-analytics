"""Verify the archive, Tableau field bindings and values for all five scopes.

This runs equivalent aggregations over the packaged Hyper rows. It does
not start Tableau Desktop or simulate a Tableau rendering engine.
"""

import csv
import tempfile
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from tableaudocumentapi import Workbook
from tableauhyperapi import Connection, HyperProcess, Telemetry

ROOT = Path(__file__).resolve().parents[1]
(BOOK,) = (ROOT / "tableau").glob("*.twbx")
BANDS = ["All limits", "Under 100k", "100k to <200k", "200k to <300k", "300k and up"]
PARAM = "[Parameters].[Credit limit (NT$)]"
COHORT, FLOW, HISTORY = "cohorts", "monthly_flows", "lookback_by_limit"
FIELDS = {
    COHORT: ["Limit band", "History", "Flag months", "Clients", "Defaults"],
    HISTORY: [
        "Months",
        "Limit band",
        "Clients",
        "Defaults",
        "In scope",
        "Defaults in scope",
        "Added clients",
        "Added defaults",
    ],
    FLOW: ["Month", "Limit band", "Below", "Entries", "Exits", "Continuing"],
}
CHARTS = {
    "Share reviewed": ("Client share", "Months"),
    "Share of defaults": ("Default coverage", "Months"),
    "Additional clients": ("Incremental clients", "Months"),
    "Additional default rate": ("Incremental rate", "Months"),
    "Clients": ("Client count", None),
    "Defaults": ("Default count", None),
    "Portfolio rate": ("Default rate", None),
    "Earlier only share": ("Earlier share", None),
    "Rate by history": ("Default rate", "History"),
    "Defaults by history": ("Default count", "History"),
    "Repeated flags": ("Default rate", "Flag months"),
    "Entries by month": ("New flags", "Month"),
    "Exits by month": ("Leaving flags", "Month"),
    "Entry rates": ("Entry rate", "Month"),
    "Exit rates": ("Exit rate", "Month"),
}


def csv_rows(key):
    with (ROOT / "data" / "aggregates" / f"{key}.csv").open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def check_formulas(sources):
    def total(field, where=""):
        return f'SUM(IF ({PARAM} = "All limits" OR [Limit band] = {PARAM}){where} THEN [{field}] ELSE 0 END)'

    expected = {
        COHORT: {
            "Client count": total("Clients"),
            "Default count": total("Defaults"),
            "Default rate": "[Default count] / [Client count]",
            "Earlier share": total("Defaults", ' AND [History] = "Earlier flag only"')
            + " / [Default count]",
        },
        HISTORY: {
            "Client share": total("In scope") + " / " + total("Clients"),
            "Default coverage": total("Defaults in scope") + " / " + total("Defaults"),
            "Incremental clients": total("Added clients"),
            "Incremental rate": total("Added defaults") + " / " + total("Added clients"),
        },
        FLOW: {
            "New flags": total("Entries"),
            "Leaving flags": total("Exits"),
            "Remaining below": total("Below"),
            "Remaining flagged": total("Continuing"),
            "Entry rate": "[New flags] / ([Remaining below] + [New flags])",
            "Exit rate": "[Leaving flags] / ([Remaining flagged] + [Leaving flags])",
        },
    }
    for key, formulas in expected.items():
        ds = sources[key]
        (link,) = ds.connections
        assert (link.dbclass, link.dbname) == ("hyper", f"Data/Extracts/{key}.hyper")
        for field, formula in formulas.items():
            assert ds.fields[f"[{field}]"].calculation == formula, field


def check_layout(doc):
    params = doc.findall(".//column[@param-domain-type='list']")
    assert params
    for col in params:
        assert "[Parameters]." + col.get("name") == PARAM
        assert col.get("value") == '"All limits"'
        assert [m.get("value") for m in col.findall("members/member")] == [f'"{v}"' for v in BANDS]
    sheets = {s.get("name"): s for s in doc.findall("worksheets/worksheet")}
    assert sheets.keys() == CHARTS.keys()
    zones = []
    for board in doc.findall("dashboards/dashboard"):
        (control,) = board.findall("zones/zone[@type-v2='paramctrl']")
        assert control.get("param") == PARAM
        for zone in board.findall("zones/zone"):
            for pos, dim in (("x", "w"), ("y", "h")):
                assert 0 <= int(zone.get(pos)) < int(zone.get(pos)) + int(zone.get(dim)) <= 100001
            if zone.get("name"):
                zones.append(zone.get("name"))
    assert sorted(zones) == sorted(sheets)
    for name, sheet in sheets.items():
        measure, dim = CHARTS[name]
        key = {"Month": FLOW, "Months": HISTORY}.get(dim, COHORT)
        ref = f"[{key}].[usr:{measure}:qk]"
        assert sheet.find(".//encodings/text").get("column") == ref
        assert sheet.find(".//customized-label/formatted-text/run").text == f"<{ref}>"
        axes = [sheet.findtext("table/" + x) for x in ["rows", "cols"]]
        assert sorted(axes) == sorted([ref, f"[{key}].[none:{dim}:nk]"] if dim else ["", ""])
        source = doc.find(f"datasources/datasource[@name='{key}']")
        conn = source.find("connection")
        assert conn.find("relation").get("connection") == conn.find(
            "named-connections/named-connection"
        ).get("name")
        assert conn.find("relation").get("table") == "[Extract].[Extract]"
        for col in sheet.findall(f".//datasource-dependencies[@datasource='{key}']/column"):
            (base,) = [c for c in source.findall("column") if c.get("name") == col.get("name")]
            assert [e.attrib for e in base.iter()] == [e.attrib for e in col.iter()]


def read_hyper(process, path, key):
    with Connection(process.endpoint, str(path)) as db:
        (table,) = db.catalog.get_table_names("Extract")
        assert str(table) == '"Extract"."Extract"'
        columns = db.catalog.get_table_definition(table).columns
        assert [c.name.unescaped for c in columns] == FIELDS[key]
        rows = db.execute_list_query('SELECT * FROM "Extract"."Extract"')
    if key == COHORT:
        expected = [
            [r["limit_band"], r["segment"], r["frequency"], int(r["clients"]), int(r["defaults"])]
            for r in csv_rows(key)
        ]
    elif key == HISTORY:
        expected = [
            [
                r["months"],
                r["limit_band"],
                *[
                    int(r[c])
                    for c in [
                        "clients",
                        "defaults",
                        "flagged_clients",
                        "flagged_defaults",
                        "added_clients",
                        "added_defaults",
                    ]
                ],
            ]
            for r in csv_rows(key)
        ]
    else:
        expected = []
        for r in csv_rows(key):
            expected.append(
                [
                    r["month_start"][:7],
                    r["limit_band"],
                    *[int(r[c]) for c in ["stayed_below", "entered", "exited", "stayed_above"]],
                ]
            )
    assert sorted(rows) == sorted(expected)
    return rows


def pct(top, bottom):
    return str((Decimal(100 * top) / bottom).quantize(Decimal(".01"), rounding=ROUND_HALF_UP))


def check_values(clients, flows, horizons):
    segments = csv_rows("segments")
    for band in BANDS:
        by_hist = {r["segment"]: r for r in segments if r["limit_band"] == band}
        cohort = [r for r in clients if band == BANDS[0] or r[0] == band]
        changes = [r for r in flows if band == BANDS[0] or r[1] == band]
        n, d = sum(r[3] for r in cohort), sum(r[4] for r in cohort)
        earlier = sum(r[4] for r in cohort if r[1] == "Earlier flag only")
        assert pct(earlier, d) == by_hist["Earlier flag only"]["share_of_defaults_pct"]
        for group, summary in by_hist.items():
            rows = [r for r in cohort if r[1] == group]
            size, count = sum(r[3] for r in rows), sum(r[4] for r in rows)
            assert (size, count) == (int(summary["clients"]), int(summary["defaults"]))
            assert pct(count, size) == summary["default_pct"]
        assert {r[2] for r in cohort} == {"0", "1", "2", "3", "4+"}
        assert {r[0][5:] for r in changes} == {"05", "06", "07", "08", "09"}
        scope = [r for r in horizons if band == BANDS[0] or r[1] == band]
        running_n = running_d = 0
        for month in range(1, 7):
            subset = [r for r in scope if int(r[0]) == month]
            base_n, base_d, flagged_n, flagged_d, add_n, add_d = [
                sum(r[i] for r in subset) for i in range(2, 8)
            ]
            assert (base_n, base_d) == (n, d)
            running_n += add_n
            running_d += add_d
            assert (running_n, running_d) == (flagged_n, flagged_d)
            assert 0 <= add_d <= add_n and add_n > 0
            if band == BANDS[0]:
                row = csv_rows("lookback")[month - 1]
                assert pct(flagged_n, n) == row["clients_pct"]
                assert pct(flagged_d, d) == row["share_of_defaults_pct"]
                assert pct(add_d, add_n) == row["added_default_pct"]
        assert running_n == n - int(by_hist["No flags"]["clients"])
        assert running_d == d - int(by_hist["No flags"]["defaults"])
        closing = None
        for month in sorted({r[0] for r in changes}):
            below, up, down, above = [sum(r[j] for r in changes if r[0] == month) for j in range(2, 6)]
            assert below + up + down + above == n
            if closing is not None:
                assert closing == down + above
            closing = up + above
            entry, exit_ = pct(up, below + up), pct(down, down + above)
            if band == BANDS[0]:
                (expected,) = [r for r in csv_rows("transitions") if r["month_start"][:7] == month]
                assert (entry, exit_) == (expected["entry_pct"], expected["exit_pct"])
        assert closing == int(by_hist["September flag"]["clients"])
        print(
            f"{band:14} {n:6,} clients, {d:5,} defaults, rate {pct(d, n)}%, earlier share {pct(earlier, d)}%"
        )


def main():
    with ZipFile(BOOK) as z, tempfile.TemporaryDirectory() as work:
        files = [BOOK.stem + ".twb", *[f"Data/Extracts/{k}.hyper" for k in FIELDS]]
        assert sorted(z.namelist()) == sorted(files)
        check_layout(ET.fromstring(z.read(files[0])))
        book = Workbook(str(BOOK))
        assert book.dashboards == ["Default overview", "Lookback comparison", "Monthly flows"]
        assert sorted(book.worksheets) == sorted(CHARTS)
        check_formulas({s.name: s for s in book.datasources})
        with HyperProcess(
            Telemetry.DO_NOT_SEND_USAGE_DATA_TO_TABLEAU, parameters={"log_dir": work}
        ) as process:
            extracts = {}
            for key in FIELDS:
                path = Path(work) / f"{key}.hyper"
                path.write_bytes(z.read("Data/Extracts/" + path.name))
                extracts[key] = read_hyper(process, path, key)
            check_values(extracts[COHORT], extracts[FLOW], extracts[HISTORY])
    print("Workbook structure, calculations, 3 extracts and 5 parameter scopes passed.")


if __name__ == "__main__":
    main()
