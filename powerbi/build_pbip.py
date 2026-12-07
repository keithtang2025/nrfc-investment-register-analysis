"""Generate the Power BI project (PBIP) for the NRFC Board pack.

Writes, next to this script:
  NRFC_Board_Pack.pbip
  NRFC_Board_Pack.SemanticModel/   TMDL model: CSV imports, relationships, measures
  NRFC_Board_Pack.Report/          PBIR report: 5 pages of visuals

Run from the repo root:  python powerbi/build_pbip.py
Then open NRFC_Board_Pack.pbip in Power BI Desktop, set the RepoPath parameter
to this repo's folder on your PC, and refresh.
"""
from __future__ import annotations

import json
import re
import shutil
import uuid
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
NAME = "NRFC_Board_Pack"
SM = HERE / f"{NAME}.SemanticModel"
RP = HERE / f"{NAME}.Report"
NS = uuid.UUID("6f1c2a52-1b8e-4f43-9e3a-0c5a1d2b7e10")  # stable ids across rebuilds

SCHEMA = "https://developer.microsoft.com/json-schemas/fabric"
V_VISUAL = f"{SCHEMA}/item/report/definition/visualContainer/2.4.0/schema.json"
V_PAGE = f"{SCHEMA}/item/report/definition/page/2.0.0/schema.json"


def uid(*parts: str) -> str:
    return str(uuid.uuid5(NS, "|".join(parts)))


def q(name: str) -> str:
    """Quote a TMDL object name when it needs it."""
    return name if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name) else "'" + name.replace("'", "''") + "'"


# --------------------------------------------------------------------------
# Semantic model (TMDL)
# --------------------------------------------------------------------------

TABLES = {
    # table: (folder, file)
    "fact_commitment": ("data/model", "fact_commitment.csv"),
    "fact_pipeline": ("data/model", "fact_pipeline.csv"),
    "fact_headcount": ("data/model", "fact_headcount.csv"),
    "dim_investee": ("data/model", "dim_investee.csv"),
    "dim_instrument": ("data/model", "dim_instrument.csv"),
    "dim_priority_area": ("data/model", "dim_priority_area.csv"),
    "dim_portfolio": ("data/model", "dim_portfolio.csv"),
    "dim_date": ("data/model", "dim_date.csv"),
    "breaks": ("reports", "breaks.csv"),
    "control_totals": ("reports", "control_totals.csv"),
}

# Column types that are not plain text. (tmdl type, M type)
TYPES = {
    "int": ("int64", "Int64.Type"),
    "dbl": ("double", "type number"),
    "bool": ("boolean", "type logical"),
    "date": ("dateTime", "type date"),
}
COLUMN_TYPES = {
    "fact_commitment": {"announce_date_key": "int", "contract_date_key": "int", "amount_reported_m": "dbl",
                        "amount_contracted_m": "dbl", "is_follow_on": "bool", "nested_in_parent": "bool",
                        "report_quarter_end": "date"},
    "fact_pipeline": {"approved_limit_m": "dbl"},
    "fact_headcount": {"observed_date_key": "int", "employees": "int", "workforce_target": "int",
                       "jobs_expected_ongoing": "int", "jobs_expected_temporary": "int", "is_latest": "bool"},
    "dim_date": {"date_key": "int", "date": "date", "calendar_year": "int", "quarter_end": "date"},
    "breaks": {"value_a": "text", "value_b": "text", "difference": "dbl"},
    "control_totals": {"register": "dbl", "control": "dbl", "difference": "dbl"},
}
HIDDEN = re.compile(r"(_id|_key)$|^(s82_row_id|contract_key)$")

RELATIONSHIPS = [
    ("fact_commitment", "investee_id", "dim_investee", "investee_id", True),
    ("fact_commitment", "instrument_id", "dim_instrument", "instrument_id", True),
    ("fact_commitment", "priority_area_id", "dim_priority_area", "priority_area_id", True),
    ("fact_commitment", "portfolio_id", "dim_portfolio", "portfolio_id", True),
    ("fact_commitment", "announce_date_key", "dim_date", "date_key", True),
    ("fact_commitment", "contract_date_key", "dim_date", "date_key", False),
    ("fact_pipeline", "investee_id", "dim_investee", "investee_id", True),
    ("fact_pipeline", "priority_area_id", "dim_priority_area", "priority_area_id", True),
    ("fact_pipeline", "portfolio_id", "dim_portfolio", "portfolio_id", True),
    ("fact_headcount", "investee_id", "dim_investee", "investee_id", True),
    ("breaks", "commitment_id", "fact_commitment", "commitment_id", True),
]

MEASURE_FORMATS = [  # (regex on measure name, format string, display folder)
    (r"\(\$m\)$", "#,0.0", "Amounts"),
    (r"%", "0.0%", "Mix"),
    (r"^HHI", "#,0", "Mix"),
    (r"\(#\)$", "#,0", "Counts"),
]


def parse_measures(path: Path) -> list[tuple[str, str]]:
    """Read measures.dax: 'Name =' then the expression, ended by a blank line."""
    measures, name, body = [], None, []
    for raw in path.read_text().splitlines() + [""]:
        line = raw.rstrip()
        if name is None:
            if not line or line.lstrip().startswith("//"):
                continue
            m = re.fullmatch(r"(.+?) =\s*(.*)", line)
            if not m:
                raise ValueError(f"Cannot parse measure line: {line!r}")
            name, first = m.group(1).strip(), m.group(2)
            body = [first] if first else []
        elif line == "":
            measures.append((name, "\n".join(body).strip("\n")))
            name, body = None, []
        else:
            body.append(line)
    return measures


def tmdl_table(table: str, folder: str, file: str) -> str:
    cols = pd.read_csv(ROOT / folder / file, nrows=1).columns.tolist()
    types = COLUMN_TYPES.get(table, {})
    out = [f"table {q(table)}", f"\tlineageTag: {uid('t', table)}"]
    if table == "dim_date":
        out.append("\tdataCategory: Time")
    out.append("")
    m_types = []
    for c in cols:
        kind = types.get(c, "text")
        dtype, mtype = TYPES.get(kind, ("string", "type text"))
        m_types.append(f'{{"{c}", {mtype}}}')
        out.append(f"\tcolumn {q(c)}")
        out.append(f"\t\tdataType: {dtype}")
        if table == "dim_date" and c == "date":
            out.append("\t\tisKey")
        if HIDDEN.search(c):
            out.append("\t\tisHidden")
        if dtype == "dateTime":
            out.append("\t\tformatString: dd mmm yyyy")
        elif dtype == "double":
            out.append("\t\tformatString: #,0.0")
        out.append(f"\t\tlineageTag: {uid('c', table, c)}")
        out.append(f"\t\tsummarizeBy: {'sum' if dtype == 'double' else 'none'}")
        out.append(f"\t\tsourceColumn: {c}")
        out.append("")
        out.append("\t\tannotation SummarizationSetBy = Automatic")
        out.append("")
    rel = folder.replace("/", "\\")
    out += [
        f"\tpartition {q(table)} = m",
        "\t\tmode: import",
        "\t\tsource =",
        "\t\t\t\tlet",
        f'\t\t\t\t    Source = Csv.Document(File.Contents(RepoPath & "\\{rel}\\{file}"), [Delimiter = ",", Encoding = 65001, QuoteStyle = QuoteStyle.Csv]),',
        "\t\t\t\t    Promoted = Table.PromoteHeaders(Source, [PromoteAllScalars = true]),",
        f"\t\t\t\t    Typed = Table.TransformColumnTypes(Promoted, {{{', '.join(m_types)}}}, \"en-AU\")",
        "\t\t\t\tin",
        "\t\t\t\t    Typed",
        "",
        "\tannotation PBI_ResultType = Table",
        "",
    ]
    return "\n".join(out)


def tmdl_measures_table(measures: list[tuple[str, str]]) -> str:
    out = ["table _Measures", f"\tlineageTag: {uid('t', '_Measures')}", ""]
    for name, expr in measures:
        fmt, folder = "#,0.0", "Other"
        for pattern, f, d in MEASURE_FORMATS:
            if re.search(pattern, name):
                fmt, folder = f, d
                break
        if name == "Controls passed":
            fmt, folder = None, "Data quality"
        if re.search(r"break|Low-confidence|Reported minus", name, re.I):
            folder = "Data quality"
        out.append(f"\tmeasure {q(name)} =")
        for line in expr.splitlines():
            out.append("\t\t\t" + line)
        if fmt:
            out.append(f"\t\tformatString: {fmt}")
        out.append(f"\t\tdisplayFolder: {folder}")
        out.append(f"\t\tlineageTag: {uid('m', name)}")
        out.append("")
    out += [
        "\tcolumn Placeholder",
        "\t\tdataType: int64",
        "\t\tisHidden",
        f"\t\tlineageTag: {uid('c', '_Measures', 'Placeholder')}",
        "\t\tsummarizeBy: none",
        "\t\tsourceColumn: Placeholder",
        "",
        "\t\tannotation SummarizationSetBy = Automatic",
        "",
        "\tpartition _Measures = m",
        "\t\tmode: import",
        "\t\tsource =",
        "\t\t\t\tlet",
        "\t\t\t\t    Source = #table(type table [Placeholder = Int64.Type], {})",
        "\t\t\t\tin",
        "\t\t\t\t    Source",
        "",
        "\tannotation PBI_ResultType = Table",
        "",
    ]
    return "\n".join(out)


def build_model(measures) -> None:
    d = SM / "definition"
    (d / "tables").mkdir(parents=True, exist_ok=True)
    (SM / "definition.pbism").write_text(json.dumps({
        "$schema": f"{SCHEMA}/item/semanticModel/definitionProperties/1.0.0/schema.json",
        "version": "4.0",
        "settings": {},
    }, indent=2))
    (d / "database.tmdl").write_text("database\n\tcompatibilityLevel: 1567\n")
    order = ["_Measures"] + list(TABLES)
    (d / "model.tmdl").write_text("\n".join([
        "model Model",
        "\tculture: en-US",
        "\tdefaultPowerBIDataSourceVersion: powerBI_V3",
        "\tdiscourageImplicitMeasures",
        "\tsourceQueryCulture: en-AU",
        "\tdataAccessOptions",
        "\t\tlegacyRedirects",
        "\t\treturnErrorValuesAsNull",
        "",
        "annotation __PBI_TimeIntelligenceEnabled = 0",
        "",
        f"annotation PBI_QueryOrder = {json.dumps(['RepoPath'] + order)}",
        "",
        *[f"ref table {q(t)}" for t in order],
        "",
    ]))
    (d / "expressions.tmdl").write_text("\n".join([
        'expression RepoPath = "C:\\CHANGE-ME\\nrfc-investment-register" '
        'meta [IsParameterQuery = true, Type = "Text", IsParameterQueryRequired = true]',
        f"\tlineageTag: {uid('e', 'RepoPath')}",
        "",
        "\tannotation PBI_ResultType = Text",
        "",
    ]))
    rels = []
    for ft, fc, tt, tc, active in RELATIONSHIPS:
        rels.append(f"relationship {uid('r', ft, fc, tt)}")
        if not active:
            rels.append("\tisActive: false")
        rels.append(f"\tfromColumn: {q(ft)}.{q(fc)}")
        rels.append(f"\ttoColumn: {q(tt)}.{q(tc)}")
        rels.append("")
    (d / "relationships.tmdl").write_text("\n".join(rels))
    for t, (folder, file) in TABLES.items():
        (d / "tables" / f"{t}.tmdl").write_text(tmdl_table(t, folder, file))
    (d / "tables" / "_Measures.tmdl").write_text(tmdl_measures_table(measures))


# --------------------------------------------------------------------------
# Report (PBIR)
# --------------------------------------------------------------------------

def lit(value) -> dict:
    if isinstance(value, bool):
        v = "true" if value else "false"
    elif isinstance(value, (int, float)):
        v = f"{value}D"
    else:
        v = "'" + str(value).replace("'", "''") + "'"
    return {"expr": {"Literal": {"Value": v}}}


def col(table: str, column: str, label: str | None = None) -> dict:
    p = {"field": {"Column": {"Expression": {"SourceRef": {"Entity": table}}, "Property": column}},
         "queryRef": f"{table}.{column}", "nativeQueryRef": label or column}
    if label:
        p["displayName"] = label
    return p


def mea(name: str, label: str | None = None) -> dict:
    p = {"field": {"Measure": {"Expression": {"SourceRef": {"Entity": "_Measures"}}, "Property": name}},
         "queryRef": f"_Measures.{name}", "nativeQueryRef": label or name}
    if label:
        p["displayName"] = label
    return p


def container(title: str | None) -> dict:
    if not title:
        return {}
    return {"visualContainerObjects": {"title": [{"properties": {"show": lit(True), "text": lit(title)}}]}}


class Page:
    def __init__(self, name: str, display: str, hidden: bool = False, filters: list | None = None):
        self.name, self.display, self.hidden, self.filters = name, display, hidden, filters or []
        self.visuals: list[dict] = []

    def add(self, vname: str, vtype: str, box: tuple, roles: dict | None = None, title: str | None = None,
            objects: dict | None = None, sort: tuple | None = None) -> None:
        x, y, w, h = box
        visual = {"visualType": vtype}
        if roles:
            visual["query"] = {"queryState": {k: {"projections": v} for k, v in roles.items()}}
            if sort:
                field, direction = sort
                visual["query"]["sortDefinition"] = {"sort": [{"field": field["field"], "direction": direction}],
                                                     "isDefaultSort": False}
        if objects:
            visual["objects"] = objects
        visual.update(container(title))
        visual["drillFilterOtherVisuals"] = True
        self.visuals.append({
            "$schema": V_VISUAL,
            "name": vname,
            "position": {"x": x, "y": y, "z": len(self.visuals) * 1000, "width": w, "height": h,
                         "tabOrder": len(self.visuals) * 1000},
            "visual": visual,
        })

    def text(self, vname: str, box: tuple, words: str, size: int = 20, bold: bool = True) -> None:
        style = {"fontSize": f"{size}pt"}
        if bold:
            style["fontWeight"] = "bold"
        self.add(vname, "textbox", box, objects={"general": [{"properties": {"paragraphs": [
            {"textRuns": [{"value": words, "textStyle": style}]}]}}]})

    def write(self, base: Path) -> None:
        pdir = base / self.name
        page = {"$schema": V_PAGE, "name": self.name, "displayName": self.display,
                "displayOption": "FitToPage", "height": 720, "width": 1280}
        if self.filters:
            page["filterConfig"] = {"filters": self.filters}
        if self.hidden:
            page["visibility"] = "HiddenInViewMode"
        (pdir / "visuals").mkdir(parents=True, exist_ok=True)
        (pdir / "page.json").write_text(json.dumps(page, indent=2))
        for v in self.visuals:
            vd = pdir / "visuals" / v["name"]
            vd.mkdir(parents=True, exist_ok=True)
            (vd / "visual.json").write_text(json.dumps(v, indent=2))


def categorical_filter(fname: str, table: str, column: str, values: list[str]) -> dict:
    return {
        "name": fname,
        "field": {"Column": {"Expression": {"SourceRef": {"Entity": table}}, "Property": column}},
        "type": "Categorical",
        "filter": {
            "Version": 2,
            "From": [{"Name": "t", "Entity": table, "Type": 0}],
            "Where": [{"Condition": {"In": {
                "Expressions": [{"Column": {"Expression": {"SourceRef": {"Source": "t"}}, "Property": column}}],
                "Values": [[{"Literal": {"Value": f"'{v}'"}}] for v in values],
            }}}],
        },
        "howCreated": "User",
    }


DROPDOWN = {"data": [{"properties": {"mode": lit("Dropdown")}}]}


def cards(page: Page, prefix: str, items: list[tuple[str, str]], y: int, x0: int = 24, w: int = 236, gap: int = 12):
    for i, (measure, label) in enumerate(items):
        page.add(f"{prefix}{i + 1}", "card", (x0 + i * (w + gap), y, w, 104), {"Values": [mea(measure, label)]},
                 title=None)


def build_pages() -> list[Page]:
    # 1 Board overview
    p1 = Page("board_overview", "Board overview")
    p1.text("title", (24, 12, 700, 48), "NRFC investment register: Board overview")
    p1.add("slicer_fy", "slicer", (880, 12, 180, 56), {"Values": [col("dim_date", "financial_year", "Financial year")]},
           objects=DROPDOWN)
    p1.add("slicer_portfolio", "slicer", (1076, 12, 180, 56),
           {"Values": [col("dim_portfolio", "portfolio", "Portfolio")]}, objects=DROPDOWN)
    cards(p1, "card", [("Committed ($m)", "Committed ($m)"), ("Investments (#)", "Investments"),
                       ("Investees (#)", "Investees"), ("% of $15bn fund", "% of $15bn fund"),
                       ("Approved, not committed ($m)", "Approved only ($m)")], y=80)
    p1.add("by_quarter", "lineStackedColumnComboChart", (24, 200, 760, 300), {
        "Category": [col("dim_date", "fy_quarter", "FY quarter")],
        "Y": [mea("Committed ($m)")],
        "Series": [col("dim_portfolio", "portfolio", "Portfolio")],
        "Y2": [mea("Cumulative committed ($m)")],
    }, title="Committed by quarter (announcement date)", sort=(col("dim_date", "fy_quarter"), "Ascending"))
    p1.add("by_priority", "clusteredBarChart", (800, 200, 456, 300), {
        "Category": [col("dim_priority_area", "priority_area", "Priority area")],
        "Y": [mea("Committed ($m)")],
    }, title="Committed by priority area", sort=(mea("Committed ($m)"), "Descending"))
    p1.add("signed", "hundredPercentStackedBarChart", (24, 512, 760, 196), {
        "Category": [col("dim_portfolio", "portfolio", "Portfolio")],
        "Y": [mea("Committed, signed ($m)", "Signed"), mea("Not yet signed ($m)", "Not yet signed")],
    }, title="Signed vs not yet signed")
    p1.add("by_state", "clusteredBarChart", (800, 512, 456, 196), {
        "Category": [col("dim_investee", "hq_state", "State")],
        "Y": [mea("Committed ($m)")],
    }, title="Committed by investee state", sort=(mea("Committed ($m)"), "Descending"))

    # 2 Concentration and mix (General portfolio only)
    p2 = Page("concentration", "Concentration and mix",
              filters=[categorical_filter("general_only", "dim_portfolio", "portfolio", ["General"])])
    p2.text("title", (24, 12, 900, 48), "Concentration and mix: General portfolio")
    p2.add("slicer_fy", "slicer", (1076, 12, 180, 56), {"Values": [col("dim_date", "financial_year", "Financial year")]},
           objects=DROPDOWN)
    cards(p2, "card", [("Top 10 share %", "Top 10 investees, share"), ("HHI (investee)", "HHI (investee)"),
                       ("Equity and equity-like %", "Equity and equity-like")], y=80, w=300)
    p2.add("top_investees", "tableEx", (24, 200, 620, 508), {"Values": [
        col("dim_investee", "investee_name", "Investee"),
        col("dim_instrument", "instrument", "Instrument"),
        mea("Committed ($m)"),
        mea("Share of committed %", "Share"),
    ]}, title="Investees, largest first", sort=(mea("Committed ($m)"), "Descending"))
    p2.add("instrument_mix", "donutChart", (660, 200, 596, 240), {
        "Category": [col("dim_instrument", "instrument_class", "Instrument class")],
        "Y": [mea("Committed ($m)")],
    }, title="Instrument mix")
    p2.add("area_by_instrument", "barChart", (660, 452, 596, 256), {
        "Category": [col("dim_priority_area", "priority_area", "Priority area")],
        "Y": [mea("Committed ($m)")],
        "Series": [col("dim_instrument", "instrument_class", "Instrument class")],
    }, title="Priority area by instrument", sort=(mea("Committed ($m)"), "Descending"))

    # 3 Deal register
    p3 = Page("deal_register", "Deal register")
    p3.text("title", (24, 12, 900, 48), "Deal register: right-click a deal to drill through")
    for i, (t, c, label) in enumerate([("dim_priority_area", "priority_area", "Priority area"),
                                       ("dim_instrument", "instrument", "Instrument"),
                                       ("dim_investee", "hq_state", "State"),
                                       ("dim_investee", "listing_status", "Listing"),
                                       ("dim_investee", "investee_name", "Investee")]):
        p3.add(f"slicer_{i + 1}", "slicer", (24, 80 + i * 76, 220, 64), {"Values": [col(t, c, label)]},
               objects=DROPDOWN)
    p3.add("register", "tableEx", (260, 80, 996, 628), {"Values": [
        col("fact_commitment", "commitment_id", "ID"),
        col("dim_investee", "investee_name", "Investee"),
        col("dim_date", "date", "Announced"),
        col("dim_instrument", "instrument", "Instrument"),
        col("dim_priority_area", "priority_area", "Priority area"),
        col("dim_portfolio", "portfolio", "Portfolio"),
        col("dim_investee", "listing_status", "Listing"),
        col("dim_investee", "issuer_ticker", "Ticker"),
        mea("Committed ($m)"),
        mea("Contracted ($m)"),
        col("fact_commitment", "match_confidence", "Name confidence"),
    ]}, sort=(col("dim_date", "date"), "Descending"))

    # 4 Deal detail (drill-through target, hidden)
    p4 = Page("deal_detail", "Deal detail", hidden=True)
    p4.text("title", (24, 12, 900, 48), "Deal detail")
    cards(p4, "card", [("Committed ($m)", "Committed ($m)"), ("Contracted ($m)", "Contracted ($m)"),
                       ("Investments (#)", "Commitments")], y=80, w=300)
    p4.add("commitments", "tableEx", (24, 200, 1232, 220), {"Values": [
        col("fact_commitment", "commitment_id", "ID"),
        col("dim_date", "date", "Announced"),
        col("dim_instrument", "instrument", "Instrument"),
        mea("Committed ($m)"),
        mea("Contracted ($m)"),
        col("fact_commitment", "is_follow_on", "Follow-on"),
        col("fact_commitment", "parent_commitment_id", "Parent"),
    ]}, title="Commitments")
    p4.add("deal_breaks", "tableEx", (24, 436, 1232, 272), {"Values": [
        col("breaks", "check", "Check"),
        col("breaks", "severity", "Severity"),
        col("breaks", "explanation", "Explanation"),
    ]}, title="Breaks on this investee")

    # 5 Data quality
    p5 = Page("data_quality", "Data quality")
    p5.text("title", (24, 12, 900, 48), "Data quality: what ties to NRFC's own figures")
    cards(p5, "card", [("Controls passed", "Control totals passed"), ("Breaks (#)", "Breaks"),
                       ("High breaks (#)", "High-severity breaks"), ("Low-confidence names (#)", "Unnamed investees")],
          y=80, w=300)
    p5.add("controls", "tableEx", (24, 200, 1232, 260), {"Values": [
        col("control_totals", "test", "Test"),
        col("control_totals", "basis", "Basis"),
        col("control_totals", "register", "Register"),
        col("control_totals", "control", "Published"),
        col("control_totals", "difference", "Difference"),
        col("control_totals", "status", "Status"),
    ]}, title="Control totals")
    p5.add("breaks_by_type", "barChart", (24, 472, 440, 236), {
        "Category": [col("breaks", "check", "Check")],
        "Y": [mea("Breaks (#)")],
        "Series": [col("breaks", "severity", "Severity")],
    }, title="Breaks by type", sort=(mea("Breaks (#)"), "Descending"))
    p5.add("break_log", "tableEx", (480, 472, 776, 236), {"Values": [
        col("breaks", "break_id", "ID"),
        col("breaks", "investee", "Investee"),
        col("breaks", "check", "Check"),
        col("breaks", "severity", "Severity"),
        col("breaks", "explanation", "Explanation"),
    ]}, title="Break log", sort=(col("breaks", "severity"), "Ascending"))
    return [p1, p2, p3, p4, p5]


def build_report() -> None:
    d = RP / "definition"
    d.mkdir(parents=True, exist_ok=True)
    (RP / "definition.pbir").write_text(json.dumps({
        "$schema": f"{SCHEMA}/item/report/definitionProperties/2.0.0/schema.json",
        "version": "4.0",
        "datasetReference": {"byPath": {"path": f"../{NAME}.SemanticModel"}},
    }, indent=2))
    (d / "version.json").write_text(json.dumps({
        "$schema": f"{SCHEMA}/item/report/definition/versionMetadata/1.0.0/schema.json", "version": "2.0.0"}, indent=2))
    (d / "report.json").write_text(json.dumps({
        "$schema": f"{SCHEMA}/item/report/definition/report/3.0.0/schema.json",
        "themeCollection": {"baseTheme": {"name": "CY24SU10", "reportVersionAtImport": {
            "visual": "1.8.95", "report": "2.0.95", "page": "1.3.95"}, "type": "SharedResources"}},
        "resourcePackages": [{"name": "SharedResources", "type": "SharedResources", "items": [
            {"name": "CY24SU10", "path": "BaseThemes/CY24SU10.json", "type": "BaseTheme"}]}],
        "settings": {"useStylableVisualContainerHeader": True, "exportDataMode": "AllowSummarized",
                     "defaultDrillFilterOtherVisuals": True, "allowChangeFilterTypes": True,
                     "useEnhancedTooltips": True, "useDefaultAggregateDisplayName": True},
    }, indent=2))
    theme_dir = RP / "StaticResources" / "SharedResources" / "BaseThemes"
    theme_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy(HERE / "theme" / "CY24SU10.json", theme_dir / "CY24SU10.json")
    pages = build_pages()
    pdir = d / "pages"
    pdir.mkdir(exist_ok=True)
    (pdir / "pages.json").write_text(json.dumps({
        "$schema": f"{SCHEMA}/item/report/definition/pagesMetadata/1.0.0/schema.json",
        "pageOrder": [p.name for p in pages], "activePageName": pages[0].name}, indent=2))
    for p in pages:
        p.write(pdir)


def main() -> None:
    for path in (SM, RP):
        if path.exists():
            shutil.rmtree(path)
    measures = parse_measures(HERE / "measures.dax")
    build_model(measures)
    build_report()
    (HERE / f"{NAME}.pbip").write_text(json.dumps({
        "$schema": f"{SCHEMA}/pbip/pbipProperties/1.0.0/schema.json",
        "version": "1.0",
        "artifacts": [{"report": {"path": f"{NAME}.Report"}}],
        "settings": {"enableAutoRecovery": True},
    }, indent=2))
    print(f"{len(measures)} measures, {len(TABLES) + 1} tables, {len(RELATIONSHIPS)} relationships")


if __name__ == "__main__":
    main()
