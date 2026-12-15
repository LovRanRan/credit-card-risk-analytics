"""Package two editable Tableau dashboards and two aggregate Hyper extracts."""

import csv
import tempfile
import xml.etree.ElementTree as E
import zipfile
from copy import deepcopy
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from tableauhyperapi import (
    Connection,
    CreateMode,
    HyperProcess,
    Inserter,
    SqlType,
    TableDefinition,
    TableName,
    Telemetry,
)

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data/aggregates"
OUTPUT = ROOT / "tableau/Credit Card Customer and Risk Analytics.twbx"
VERSION = "18.1"
NAVY, INK, MUTED = "#102F49", "#183D55", "#536E7C"
TEAL, BLUE, ORANGE, PAPER = "#007F79", "#306698", "#BD5428", "#EFF4F7"
WIDTH, HEIGHT = 1040, 680
PARAM = "Credit limit (NT$)"
ALL = "All limits"
BANDS = [ALL, "Under 100k", "100k to <200k", "200k to <300k", "300k and up"]
PCT, COUNT = "p0.0%", "n#,##0"
PARAM_REF = f"[Parameters].[{PARAM}]"
SOURCES = {
    "cohorts": ("Client histories", ["Limit band", "History", "Flag months", "Clients", "Defaults"]),
    "lookback_by_limit": (
        "Lookback windows",
        [
            "Months",
            "Limit band",
            "Clients",
            "Defaults",
            "In scope",
            "Defaults in scope",
            "Added clients",
            "Added defaults",
        ],
    ),
    "monthly_flows": (
        "Monthly changes",
        ["Month", "Limit band", "Below", "Entries", "Exits", "Continuing"],
    ),
}
DIMS = {"Limit band", "History", "Flag months", "Month", "Months"}


def read_aggregate(key):
    with (DATA / (key + ".csv")).open(encoding="utf-8") as f:
        raw = csv.reader(f)
        fields = next(raw)
        assert (
            fields
            == {
                "cohorts": ["limit_band", "segment", "frequency", "clients", "defaults"],
                "lookback_by_limit": [
                    "months",
                    "limit_band",
                    "clients",
                    "defaults",
                    "flagged_clients",
                    "flagged_defaults",
                    "added_clients",
                    "added_defaults",
                ],
                "monthly_flows": [
                    "month_start",
                    "limit_band",
                    "stayed_below",
                    "entered",
                    "exited",
                    "stayed_above",
                ],
            }[key]
        )
        for row in raw:
            if key == "monthly_flows":
                row[0] = row[0][:7]
            yield [v if name in DIMS else int(v) for name, v in zip(SOURCES[key][1], row, strict=True)]


def hyper(process, folder, key):
    path = folder / f"{key}.hyper"
    cols = [
        TableDefinition.Column(f, SqlType.text() if f in DIMS else SqlType.big_int())
        for f in SOURCES[key][1]
    ]
    table = TableDefinition(TableName("Extract", "Extract"), cols)
    rows = list(read_aggregate(key))
    with Connection(process.endpoint, str(path), CreateMode.CREATE_AND_REPLACE) as conn:
        conn.catalog.create_schema("Extract")
        conn.catalog.create_table(table)
        with Inserter(conn, table) as writer:
            writer.add_rows(rows)
            writer.execute()
        saved = conn.execute_list_query('SELECT * FROM "Extract"."Extract"')
        assert sorted(map(tuple, saved)) == sorted(map(tuple, rows))
    return path


def node(parent, tag, **attrs):
    return E.SubElement(parent, tag, {k.replace("_", "-"): str(v) for k, v in attrs.items()})


def fmt(style, attr, value, **kw):
    node(style, "format", attr=attr, value=value, **kw)


def rule(style, element):
    return node(style, "style-rule", element=element)


def sources(root):
    ss = node(root, "datasources")
    p = node(ss, "datasource", name="Parameters", hasconnection="false", inline="true", version=VERSION)
    node(p, "aliases", enabled="yes")
    param = node(
        p,
        "column",
        name=f"[{PARAM}]",
        caption=PARAM,
        datatype="string",
        role="measure",
        type="nominal",
        param_domain_type="list",
        value=f'"{ALL}"',
    )
    node(param, "calculation", **{"class": "tableau"}, formula=f'"{ALL}"')
    members = node(param, "members")
    for v in BANDS:
        node(members, "member", value=f'"{v}"')
    fields = {}
    include = f'{PARAM_REF} = "{ALL}" OR [Limit band] = {PARAM_REF}'

    def selected(col):
        return f"SUM(IF ({include}) THEN [{col}] ELSE 0 END)"

    for key, (caption, names) in SOURCES.items():
        ds = node(ss, "datasource", caption=caption, inline="true", name=key, version=VERSION)
        conn = node(ds, "connection", **{"class": "federated"})
        connection_id = "hyper." + key
        link = node(
            node(conn, "named-connections"), "named-connection", caption=caption, name=connection_id
        )
        node(
            link,
            "connection",
            **{"class": "hyper"},
            dbname=f"Data/Extracts/{key}.hyper",
            schema="Extract",
            server="",
            authentication="auth-none",
            access_mode="readonly",
        )
        node(
            conn,
            "relation",
            name="Extract",
            table="[Extract].[Extract]",
            type="table",
            connection=connection_id,
        )
        meta = node(conn, "metadata-records")
        for i, field in enumerate(names):
            dim = field in DIMS
            record = node(meta, "metadata-record", **{"class": "column"})
            for tag, val in [
                ("remote-name", field),
                ("remote-type", "129" if dim else "20"),
                ("local-name", f"[{field}]"),
                ("parent-name", "[Extract]"),
                ("remote-alias", field),
                ("ordinal", i),
                ("local-type", "string" if dim else "integer"),
                ("aggregation", "Count" if dim else "Sum"),
                ("contains-null", "false"),
            ]:
                node(record, tag).text = str(val)
        node(ds, "aliases", enabled="yes")
        columns = {}
        for field in names:
            dim = field in DIMS
            columns[field] = node(
                ds,
                "column",
                name=f"[{field}]",
                datatype="string" if dim else "integer",
                role="dimension" if dim else "measure",
                type="nominal" if dim else "quantitative",
            )

        if key == "cohorts":
            facts = {
                "Client count": (selected("Clients"), COUNT),
                "Default count": (selected("Defaults"), COUNT),
                "Default rate": ("[Default count] / [Client count]", PCT),
                "Earlier share": (
                    f'SUM(IF ({include}) AND [History] = "Earlier flag only" THEN [Defaults] ELSE 0 END) / [Default count]',
                    PCT,
                ),
            }
        elif key == "lookback_by_limit":
            facts = {
                "Client share": (selected("In scope") + " / " + selected("Clients"), PCT),
                "Default coverage": (selected("Defaults in scope") + " / " + selected("Defaults"), PCT),
                "Incremental clients": (selected("Added clients"), COUNT),
                "Incremental rate": (
                    selected("Added defaults") + " / " + selected("Added clients"),
                    PCT,
                ),
            }
        else:
            facts = {
                k: (selected(v), COUNT)
                for k, v in [
                    ("New flags", "Entries"),
                    ("Leaving flags", "Exits"),
                    ("Remaining flagged", "Continuing"),
                    ("Remaining below", "Below"),
                ]
            }
            facts.update(
                {
                    "Entry rate": ("[New flags] / ([Remaining below] + [New flags])", PCT),
                    "Exit rate": ("[Leaving flags] / ([Remaining flagged] + [Leaving flags])", PCT),
                }
            )
        for field, (formula, display) in facts.items():
            column = node(
                ds,
                "column",
                name=f"[{field}]",
                caption=field,
                datatype="real" if display == PCT else "integer",
                role="measure",
                type="quantitative",
                default_format=display,
            )
            node(column, "calculation", **{"class": "tableau"}, formula=formula)
            columns[field] = column
        node(ds, "datasource-dependencies", datasource="Parameters").append(deepcopy(param))
        fields[key] = columns
    return param, fields


def ident(field):
    return f"[none:{field}:nk]" if field in DIMS else f"[usr:{field}:qk]"


def refs(parent, key, param):
    ds = node(parent, "datasources")
    node(ds, "datasource", caption=SOURCES[key][0], name=key)
    node(ds, "datasource", name="Parameters")
    node(parent, "datasource-dependencies", datasource="Parameters").append(deepcopy(param))


def worksheet(root, key, name, param, columns, measure, dim=None, color=TEAL, horizontal=False):
    def ref(f):
        return f"[{key}].{ident(f)}"

    sheet = node(root, "worksheet", name=name)
    table = node(sheet, "table")
    view = node(table, "view")
    refs(view, key, param)
    deps = node(view, "datasource-dependencies", datasource=key)
    for field in columns.values():
        deps.append(deepcopy(field))
    used = [measure]
    if dim:
        used.append(dim)
        if key == "cohorts":
            used.extend(["Client count", "Default count", "Default rate"])
    for field in dict.fromkeys(used):
        node(
            deps,
            "column-instance",
            column=f"[{field}]",
            derivation="None" if field in DIMS else "User",
            name=ident(field),
            pivot="key",
            type="nominal" if field in DIMS else "quantitative",
        )
    node(view, "aggregation", value="true")
    style = node(table, "style")
    for el in ("gridline", "zeroline"):
        fmt(rule(style, el), "line-visibility", "off")
    fmt(rule(style, "label"), "display", "false")
    if dim:
        header = rule(style, "header")
        fmt(header, "color", INK)
        fmt(header, "font-size", "10")
        if horizontal:
            fmt(header, "width", "142", field=ref(dim))
        fmt(header, "border-style", "none", scope="rows")
        fmt(header, "border-style", "none", scope="cols")
        axis = rule(style, "axis")
        fmt(
            axis,
            "title",
            "",
            field=ref(measure),
            scope="cols" if horizontal else "rows",
            **{"class": "0"},
        )
    pane = node(node(table, "panes"), "pane", selection_relaxation_option="selection-relaxation-allow")
    node(node(pane, "view"), "breakdown", value="auto")
    node(pane, "mark", **{"class": "Bar" if dim else "Text"})
    encodings = node(pane, "encodings")
    node(encodings, "text", column=ref(measure))
    if dim and key == "cohorts":
        for m in ("Client count", "Default count", "Default rate"):
            if m != measure:
                node(encodings, "lod", column=ref(m))
    label = node(node(pane, "customized-label"), "formatted-text")
    node(label, "run", fontsize=11 if dim else 24, fontcolor=INK if dim else color, bold="true").text = (
        "<" + ref(measure) + ">"
    )
    st = rule(node(pane, "style"), "mark")
    fmt(st, "color", color)
    fmt(st, "mark-labels-show", "true")
    if dim:
        fmt(st, "size", "0.74")
    node(table, "rows").text = ref(dim if horizontal else measure) if dim else ""
    node(table, "cols").text = ref(measure if horizontal else dim) if dim else ""


class Board:
    def __init__(self, root, name, key, param):
        board = node(root, "dashboard", name=name)
        st = rule(node(board, "style"), "dashboard")
        fmt(st, "background-color", PAPER)
        node(board, "size", minwidth=WIDTH, maxwidth=WIDTH, minheight=HEIGHT, maxheight=HEIGHT)
        refs(board, key, param)
        self.zones = node(board, "zones")
        self.seq = 0
        self.zone(0, 0, WIDTH, HEIGHT, type_v2="layout-basic")

    def zone(self, x, y, w, h, **attrs):
        self.seq += 1
        return node(
            self.zones,
            "zone",
            id=self.seq,
            x=round(x / WIDTH * 100000),
            y=round(y / HEIGHT * 100000),
            w=round(w / WIDTH * 100000),
            h=round(h / HEIGHT * 100000),
            **attrs,
        )

    def style(self, z, bg):
        st = node(z, "zone-style")
        fmt(st, "border-style", "none")
        fmt(st, "margin", 0)
        fmt(st, "padding", 0)
        fmt(st, "background-color", bg)

    def text(self, x, y, w, h, text, size=11, color=INK, bold=False, bg="#ffffff"):
        z = self.zone(x, y, w, h, type_v2="text")
        node(
            node(z, "formatted-text"),
            "run",
            fontcolor=color,
            fontsize=size,
            bold=str(bold).lower(),
            fontalignment="0",
        ).text = text
        self.style(z, bg)

    def sheet(self, x, y, w, h, name):
        z = self.zone(x, y, w, h, name=name, show_title="false")
        self.style(z, "#ffffff")

    def header(self, title, subtitle):
        self.text(0, 0, WIDTH, HEIGHT, "", bg=PAPER)
        self.text(0, 0, WIDTH, 87, "", bg=NAVY)
        self.text(23, 12, 780, 40, title, 20, "#ffffff", True, NAVY)
        self.text(24, 53, 780, 27, subtitle, 11, "#D3E6ED", False, NAVY)
        z = self.zone(
            819, 15, 198, 58, type_v2="paramctrl", mode="compact", param=PARAM_REF, custom_title="true"
        )
        node(node(z, "formatted-text"), "run", fontsize=10, bold="true", fontcolor=INK).text = PARAM
        self.style(z, "#ffffff")

    def card(self, n, title, sheet):
        x = 20 + n * 253
        self.text(x, 101, 241, 87, "")
        self.text(x + 12, 111, 223, 22, title, 10, MUTED, True)
        self.sheet(x + 3, 133, 235, 50, sheet)

    def chart(self, x, y, w, h, title, subtitle, sheet):
        self.text(x, y, w, h, "")
        self.text(x + 14, y + 9, w - 25, 25, title, 13, NAVY, True)
        self.text(x + 14, y + 36, w - 24, 22, subtitle, 10, MUTED)
        self.sheet(x + 10, y + 60, w - 20, h - 69, sheet)


def design():
    workbook = E.Element(
        "workbook",
        version=VERSION,
        attrib={
            "source-platform": "mac",
            "source-build": "0.0.0 (0000.0.0.0)",
            "xmlns:user": "http://www.tableausoftware.com/xml/user",
        },
    )
    manifest = node(workbook, "document-format-change-manifest")
    node(manifest, "SheetIdentifierTracking")
    node(manifest, "WindowsPersistSimpleIdentifiers")
    param, fields = sources(workbook)
    sheets = node(workbook, "worksheets")
    dashboards = node(workbook, "dashboards")
    windows = node(workbook, "windows", source_height=45)
    pages = {
        "Default overview": (
            "cohorts",
            [
                ("Clients", "Client count", None, NAVY),
                ("Defaults", "Default count", None, NAVY),
                ("Portfolio rate", "Default rate", None, TEAL),
                ("Earlier only share", "Earlier share", None, ORANGE),
                ("Rate by history", "Default rate", "History", TEAL),
                ("Defaults by history", "Default count", "History", BLUE),
                ("Repeated flags", "Default rate", "Flag months", TEAL),
            ],
        ),
        "Lookback comparison": (
            "lookback_by_limit",
            [
                ("Share reviewed", "Client share", "Months", BLUE),
                ("Share of defaults", "Default coverage", "Months", TEAL),
                ("Additional clients", "Incremental clients", "Months", BLUE),
                ("Additional default rate", "Incremental rate", "Months", ORANGE),
            ],
        ),
        "Monthly flows": (
            "monthly_flows",
            [
                ("Entries by month", "New flags", "Month", ORANGE),
                ("Exits by month", "Leaving flags", "Month", TEAL),
                ("Entry rates", "Entry rate", "Month", ORANGE),
                ("Exit rates", "Exit rate", "Month", TEAL),
            ],
        ),
    }
    for title, (key, charts) in pages.items():
        b = Board(dashboards, title, key, param)
        if key == "cohorts":
            b.header(
                "Credit card payment history and default",
                "Taiwan, April to September 2005    /    A flag means a payment delay of at least two months.",
            )
            for i, (label, chart) in enumerate(
                zip(
                    (
                        "Clients",
                        "Next-month defaults",
                        "Next-month default rate",
                        "Earlier-only share of defaults",
                    ),
                    charts,
                )
            ):
                b.card(i, label, chart[0])
            b.chart(
                20,
                201,
                494,
                222,
                "Default rate by payment history",
                "Next-month defaults divided by clients in each group",
                "Rate by history",
            )
            b.chart(
                526,
                201,
                494,
                222,
                "Number of defaults by payment history",
                "Count of next-month defaults in each group",
                "Defaults by history",
            )
            b.chart(
                20,
                436,
                1000,
                198,
                "Default rate by number of flagged months",
                "One delay may appear in more than one month. The last bar combines four to six flagged months.",
                "Repeated flags",
            )
            b.text(
                22,
                645,
                1005,
                32,
                "Earlier flag only = flagged in April through August but below the threshold in September.    Source  UCI 350, I. Yeh.",
                10,
                MUTED,
                False,
                PAPER,
            )
        elif key == "lookback_by_limit":
            b.header(
                "How far back should the review go?",
                "Taiwan, 2005    /    Count any delay of at least two months in each window ending in September.",
            )
            b.chart(
                20,
                102,
                494,
                257,
                "Share of clients flagged",
                "Clients with a flag in the window divided by all clients",
                "Share reviewed",
            )
            b.chart(
                526,
                102,
                494,
                257,
                "Share of next-month defaults",
                "Defaults in the flagged group divided by all defaults",
                "Share of defaults",
            )
            b.chart(
                20,
                372,
                494,
                257,
                "Clients added by each extra month",
                "Each client counts once, at their most recent flag.",
                "Additional clients",
            )
            b.chart(
                526,
                372,
                494,
                257,
                "Default rate among added clients",
                "Next-month defaults divided by newly included clients",
                "Additional default rate",
            )
            b.text(
                22,
                642,
                1005,
                33,
                "Horizontal axis shows months of history. 1 covers September and 6 covers April through September.    Source  UCI 350, I. Yeh.",
                10,
                MUTED,
                False,
                PAPER,
            )
        else:
            b.header(
                "Movement across the two-month threshold",
                "Taiwan, May to September 2005    /    Changes from the previous month for the same clients",
            )
            b.chart(
                20,
                102,
                494,
                257,
                "Clients entering flagged status",
                "Below the threshold last month, flagged this month",
                "Entries by month",
            )
            b.chart(
                526,
                102,
                494,
                257,
                "Clients leaving flagged status",
                "Flagged last month, below the threshold this month",
                "Exits by month",
            )
            b.chart(
                20,
                372,
                494,
                257,
                "Entry rate",
                "Entries divided by clients below the threshold last month",
                "Entry rates",
            )
            b.chart(
                526,
                372,
                494,
                257,
                "Exit rate",
                "Exits divided by clients flagged last month",
                "Exit rates",
            )
            b.text(
                22,
                642,
                1005,
                33,
                "A flag means a delay of at least two months. Leaving flagged status does not prove full repayment.    Source  UCI 350, I. Yeh.",
                10,
                MUTED,
                False,
                PAPER,
            )
        win = node(windows, "window", **{"class": "dashboard"}, name=title, maximized="true")
        vp = node(win, "viewpoints")
        for sheet, measure, dim, color in charts:
            worksheet(sheets, key, sheet, param, fields[key], measure, dim, color, dim == "History")
            node(node(vp, "viewpoint", name=sheet), "zoom", type="entire-view")
        node(win, "active", id="-1")
        node(win, "device-preview")
    for _, charts in pages.values():
        for name, *_ in charts:
            win = node(windows, "window", **{"class": "worksheet"}, name=name, hidden="true")
            node(win, "cards")
            node(node(win, "viewpoint"), "zoom", type="entire-view")
    # Stable identifiers make cross-sheet references survive repackaging.
    for group in (sheets, dashboards, windows):
        for item in group:
            label = f"card-history/{group.tag}/{item.get('name')}"
            node(item, "simple-id", uuid="{" + str(uuid5(NAMESPACE_URL, label)).upper() + "}")
    E.indent(workbook, space="  ")
    return E.tostring(workbook, encoding="utf-8", xml_declaration=True)


def package():
    OUTPUT.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as work:
        folder = Path(work)
        with HyperProcess(
            Telemetry.DO_NOT_SEND_USAGE_DATA_TO_TABLEAU, parameters={"log_dir": str(folder)}
        ) as process:
            extracts = [hyper(process, folder, key) for key in SOURCES]
        with zipfile.ZipFile(folder / OUTPUT.name, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr(OUTPUT.stem + ".twb", design())
            for file in extracts:
                z.write(file, "Data/Extracts/" + file.name)
        OUTPUT.write_bytes((folder / OUTPUT.name).read_bytes())
    print(OUTPUT.name)


if __name__ == "__main__":
    package()
