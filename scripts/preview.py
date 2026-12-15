"""Draw static GitHub previews from TWB zones and SQL counts, without Tableau."""

from collections import defaultdict
from csv import DictReader
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import resvg_py

ROOT = Path(__file__).resolve().parents[1]
(BOOK,) = (ROOT / "tableau").glob("*.twbx")
INK, MUTED, GRID = "#183D55", "#536E7C", "#CFDCE2"


def data(name):
    with (ROOT / "data" / "aggregates" / f"{name}.csv").open(encoding="utf8") as f:
        return list(DictReader(f))


def charts():
    groups = [r for r in data("segments") if r["limit_band"] == "All limits"]
    clients = sum(int(r["clients"]) for r in groups)
    defaults = sum(int(r["defaults"]) for r in groups)
    (earlier,) = [int(r["defaults"]) for r in groups if r["segment"] == "Earlier flag only"]
    months = data("transitions")
    frequency = defaultdict(lambda: [0, 0])
    for row in data("cohorts"):
        cell = frequency[row["frequency"]]
        cell[0] += int(row["defaults"])
        cell[1] += int(row["clients"])
    return {
        "Clients": clients,
        "Defaults": defaults,
        "Portfolio rate": defaults / clients,
        "Earlier only share": earlier / defaults,
        "Rate by history": [(r["segment"], int(r["defaults"]) / int(r["clients"])) for r in groups],
        "Defaults by history": [(r["segment"], int(r["defaults"])) for r in groups],
        "Repeated flags": [(k, d / n) for k, (d, n) in sorted(frequency.items())],
        **{
            label: [
                (r["months"], int(r[f]) / int(r[base]) if base else int(r[f])) for r in data("lookback")
            ]
            for label, f, base in [
                ("Additional clients", "added_clients", None),
                ("Additional default rate", "added_defaults", "added_clients"),
            ]
        },
        "Share reviewed": [(r["months"], int(r["flagged_clients"]) / clients) for r in data("lookback")],
        "Share of defaults": [
            (r["months"], int(r["flagged_defaults"]) / defaults) for r in data("lookback")
        ],
        **{
            label: [
                (r["month_start"][:7], int(r[f]) / int(r[denom]) if denom else int(r[f])) for r in months
            ]
            for label, f, denom in [
                ("Entries by month", "entered", None),
                ("Exits by month", "exited", None),
                ("Entry rates", "entered", "prior_below"),
                ("Exit rates", "exited", "prior_flagged"),
            ]
        },
    }


def display(value):
    return f"{value:,}" if isinstance(value, int) else f"{value:.1%}"


class Canvas:
    def __init__(self, w, h):
        self.svg = ET.Element(
            "svg",
            xmlns="http://www.w3.org/2000/svg",
            width=str(w),
            height=str(h),
            viewBox=f"0 0 {w} {h}",
        )

    def rect(self, x, y, w, h, fill):
        ET.SubElement(self.svg, "rect", x=str(x), y=str(y), width=str(w), height=str(h), fill=fill)

    def text(self, x, y, label, size, color=INK, bold=False, align="start"):
        ET.SubElement(
            self.svg,
            "text",
            x=str(x),
            y=str(y),
            fill=color,
            attrib={
                "font-size": str(size),
                "font-weight": "bold" if bold else "normal",
                "text-anchor": align,
                "font-family": "Arial, Liberation Sans, DejaVu Sans, sans-serif",
            },
        ).text = label

    def marks(self, x, y, w, h, values, sheet):
        color = sheet.find(".//pane/style/style-rule/format[@attr='color']").get("value")
        if not isinstance(values, list):
            self.text(x + 10, y + 33, display(values), 32, color, True)
            return
        maximum = max(v for _, v in values)
        if "History" in sheet.findtext("table/rows"):
            step = h / len(values)
            self.rect(x + 138, y + 4, 1, h - 8, GRID)
            for i, (group, v) in enumerate(values):
                mid = y + (i + 0.5) * step
                length = (w - 206) * v / maximum
                self.text(x + 127, mid + 5, group, 13.4, align="end")
                self.rect(x + 139, mid - 12, length, 24, color)
                self.text(x + 147 + length, mid + 5, display(v), 14, INK, True)
        else:
            step = w / len(values)
            bottom = y + h - 24
            self.rect(x + 7, bottom, w - 14, 1, GRID)
            for i, (group, v) in enumerate(values):
                mid = x + (i + 0.5) * step
                bar = (h - 53) * v / maximum
                width = min(74, step * 0.54)
                self.rect(mid - width / 2, bottom - bar, width, bar, color)
                self.text(mid, bottom - bar - 7, display(v), 14, INK, True, "middle")
                self.text(mid, bottom + 18, group, 13.5, MUTED, align="middle")

    def export(self, file):
        markup = ET.tostring(self.svg, encoding="unicode")
        file.write_bytes(resvg_py.svg_to_bytes(svg_string=markup, zoom=2))
        print(file.name)


def render():
    with ZipFile(BOOK) as z:
        twb = ET.fromstring(z.read(BOOK.stem + ".twb"))
    sheets = {s.get("name"): s for s in twb.findall("worksheets/worksheet")}
    numbers = charts()
    paths = {
        "Default overview": "overview.png",
        "Monthly flows": "monthly.png",
        "Lookback comparison": "lookback.png",
    }
    (ROOT / "docs").mkdir(exist_ok=True)
    for board in twb.findall("dashboards/dashboard"):
        w, h = [int(board.find("size").get(attr)) for attr in ["maxwidth", "maxheight"]]
        canvas = Canvas(w, h)
        for zone in board.findall("zones/zone"):
            x, y, zw, zh = [
                round(int(zone.get(a)) * scale / 100000) for a, scale in zip("xywh", [w, h, w, h])
            ]
            bg = zone.find("zone-style/format[@attr='background-color']")
            if bg is not None:
                canvas.rect(x, y, zw, zh, bg.get("value"))
            if sheet := zone.get("name"):
                canvas.marks(x, y, zw, zh, numbers[sheet], sheets[sheet])
            elif zone.get("type-v2") == "paramctrl":
                canvas.text(x + 13, y + 21, zone.findtext("formatted-text/run"), 13, MUTED, True)
                canvas.text(x + 13, y + 44, "All limits", 16, INK)
            elif zone.get("type-v2") == "text":
                run = zone.find("formatted-text/run")
                if run.text:
                    size = int(run.get("fontsize")) * 4 / 3
                    canvas.text(
                        x, y + size, run.text, size, run.get("fontcolor"), run.get("bold") == "true"
                    )
        canvas.export(ROOT / "docs" / paths[board.get("name")])


if __name__ == "__main__":
    render()
