"""Build anonymous portfolio aggregates using a disposable PostgreSQL instance."""

import argparse
import hashlib
import io
import shutil
import subprocess
import tempfile
from contextlib import contextmanager
from pathlib import Path
from urllib.request import urlopen
from zipfile import ZipFile

import psycopg
import xlrd

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data/raw/uci350.zip"
OUT = ROOT / "data/aggregates"
URL = "https://archive.ics.uci.edu/static/public/350/default+of+credit+card+clients.zip"
XLS_SHA = "30c6be3abd8dcfd3e6096c828bad8c2f011238620f5369220bd60cfc82700933"
KEYS = ["ID", "LIMIT_BAL", "PAY_0", "PAY_2", "PAY_3", "PAY_4", "PAY_5", "PAY_6"] + [
    "default payment next month"
]
EXPORTS = {
    "cohorts": "SELECT * FROM tableau_cohorts ORDER BY 1,2,3",
    "segments": "SELECT * FROM segment_summary ORDER BY 1,2",
    "lookback_by_limit": "SELECT * FROM lookback_by_limit ORDER BY 1,2",
    "lookback": "SELECT * FROM lookback_comparison ORDER BY 1",
    "status_mix": """SELECT sep_status, n, earlier_clients, earlier_defaults, never_clients, never_defaults,
                       round(100 * pooled_weight, 4) AS weight_pct,
                       round(100 * earlier_rate, 2) AS earlier_pct,
                       round(100 * never_rate, 2) AS never_pct
                FROM status_comparison ORDER BY 1""",
    "standardized": "SELECT * FROM standardized_rates",
    "monthly_flows": "SELECT * FROM transitions ORDER BY 1,2",
    "transitions": "SELECT * FROM transition_summary ORDER BY 1",
}


def read_source():
    if RAW.is_file():
        payload = RAW.read_bytes()
    else:
        with urlopen(URL, timeout=90) as response:
            payload = response.read()
    with ZipFile(io.BytesIO(payload)) as archive:
        data = archive.read("default of credit card clients.xls")
    if hashlib.sha256(data).hexdigest() != XLS_SHA:
        raise ValueError("UCI workbook changed. Review the new source before continuing.")
    if not RAW.exists():
        RAW.parent.mkdir(parents=True, exist_ok=True)
        RAW.write_bytes(payload)
    book = xlrd.open_workbook(file_contents=data)
    sheet = book.sheet_by_index(0)
    header = sheet.row_values(1)
    columns = [header.index(field) for field in KEYS]
    if (sheet.nrows, sheet.ncols) != (30002, 25) or len(set(header)) != len(header):
        raise ValueError("Unexpected spreadsheet layout")
    for i in range(2, sheet.nrows):
        values = [sheet.cell_value(i, j) for j in columns]
        if any(not isinstance(n, (int, float)) or int(n) != n for n in values):
            raise ValueError(f"Missing or noninteger value at source row {i + 1}")
        yield tuple(map(int, values))


@contextmanager
def server(dsn):
    if dsn:
        yield dsn
        return
    if not all(shutil.which(x) for x in ("initdb", "pg_ctl")):
        raise RuntimeError("Add PostgreSQL bin to PATH or specify --dsn for a local test database.")
    # Private directory, Unix socket only, no listening TCP port.
    with tempfile.TemporaryDirectory(prefix="cardpg-", dir="/tmp") as tmp:
        db = str(Path(tmp) / "pgdata")
        subprocess.run(
            [
                "initdb",
                "-D",
                db,
                "-U",
                "analyst",
                "--no-locale",
                "-E",
                "UTF8",
                "--auth-local=trust",
                "--auth-host=reject",
            ],
            check=True,
            stdout=subprocess.DEVNULL,
        )
        ctl = ["pg_ctl", "-D", db, "-s", "-w"]
        subprocess.run(ctl + ["-l", tmp + "/pg.log", "-o", f"-h '' -k {tmp}", "start"], check=True)
        try:
            yield f"host={tmp} dbname=postgres user=analyst"
        finally:
            subprocess.run(ctl + ["stop", "-m", "fast"], check=True)


def run(dsn=None):
    rows = list(read_source())
    results = {}
    with server(dsn) as connstr, psycopg.connect(connstr) as con, con.cursor() as cur:
        cur.execute("SET LOCAL search_path = pg_temp, pg_catalog")
        cur.execute("SET LOCAL datestyle = 'ISO, YMD'")
        for file in sorted((ROOT / "sql").glob("[0-9][0-9]_*.sql")):
            print(file.name)
            cur.execute(file.read_text(encoding="utf8"))
            if file.name == "00_source.sql":
                with cur.copy("COPY raw_card FROM STDIN") as stream:
                    for row in rows:
                        stream.write_row(row)
        for name, sql in EXPORTS.items():
            with cur.copy(f"COPY ({sql}) TO STDOUT WITH (FORMAT CSV, HEADER)") as stream:
                results[name] = b"".join(bytes(chunk) for chunk in stream)
    OUT.mkdir(exist_ok=True, parents=True)
    for name, blob in results.items():
        (OUT / f"{name}.csv").write_bytes(blob)
    print(
        f"Exported {len(results)} aggregate tables. Run python tests/reconcile.py for an independent check."
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dsn", help="Optional libpq string. Default creates a temporary local cluster."
    )
    run(parser.parse_args().dsn)
