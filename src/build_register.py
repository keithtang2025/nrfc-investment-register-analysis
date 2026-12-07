"""Build the NRFC investment register as a star schema.

Reads the raw public sources in data/raw and the mapping in data/reference,
then writes dimension and fact tables to data/model as CSV files that load
straight into Power BI (or any SQL database).

Run:  python src/build_register.py
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
REF = ROOT / "data" / "reference"
MODEL = ROOT / "data" / "model"

# The priority areas as worded in the Priority Areas Declaration. The s82
# reports spell them several ways, so every variant maps to one name here.
PRIORITY_AREAS = [
    "Value-add in resources",
    "Value-add in agriculture, forestry and fisheries",
    "Transport",
    "Medical science",
    "Renewables and low emission technologies",
    "Defence capability",
    "Enabling capabilities",
    "Not applicable",
]
PRIORITY_ALIASES = {
    "value add in resources": "Value-add in resources",
    "value added resources": "Value-add in resources",
    "value adding in resources": "Value-add in resources",
    "value-add in resources": "Value-add in resources",
    "value–add in resources": "Value-add in resources",
    "enabling capability": "Enabling capabilities",
    "enabling capabilities": "Enabling capabilities",
    "defence": "Defence capability",
    "defence capability": "Defence capability",
    "defence capabilities": "Defence capability",
    "medical science": "Medical science",
    "transport": "Transport",
    "transport capability": "Transport",
    "renewables and low emission technologies": "Renewables and low emission technologies",
    "value-add in agriculture, forestry and fisheries": "Value-add in agriculture, forestry and fisheries",
}

PORTFOLIOS = pd.DataFrame(
    [
        ("P-GEN", "General", "5-year Australian Government bond rate plus 2% to 3% a year"),
        ("P-NZF", "Net Zero Fund", "5-year Australian Government bond rate minus 1%"),
        ("P-FGF", "Forestry Growth Fund", "5-year Australian Government bond rate minus 1%"),
        ("P-ERP", "Economic Resilience Program", "No return benchmark; judged on program outcomes"),
    ],
    columns=["portfolio_id", "portfolio", "benchmark"],
)

INSTRUMENTS = pd.DataFrame(
    [
        ("I-EQ", "Equity", "Equity", "Equity interest"),
        ("I-EQT", "Equity transfer", "Equity", "Equity interest"),
        ("I-SAFE", "SAFE note", "Equity-like", "Financial accommodation"),
        ("I-CN", "Convertible note", "Hybrid", "Financial accommodation"),
        ("I-HN", "Hybrid note", "Hybrid", "Financial accommodation"),
        ("I-DEBT", "Debt", "Debt", "Financial accommodation"),
        ("I-FUND", "Fund commitment", "Fund", "Financial accommodation"),
        ("I-BANK", "Bank loan facility", "Program lending", "Financial accommodation"),
        ("I-TBD", "Not yet set", "Not yet set", "Not yet set"),
    ],
    columns=["instrument_id", "instrument", "instrument_class", "s5_form"],
)


def normalise_priority(text: str | float) -> str:
    """Map a reported priority-area string to its canonical name.

    Where a report lists two areas, the first is taken as reported primary.
    """
    if not isinstance(text, str) or not text.strip():
        return "Not applicable"
    first = text.split(";")[0].strip()
    key = first.lower().replace("–", "-").replace("  ", " ")
    if key in PRIORITY_ALIASES:
        return PRIORITY_ALIASES[key]
    raise ValueError(f"Unmapped priority area: {text!r}")


def fy_of(ts: pd.Timestamp) -> str:
    return f"FY{ts.year + 1 if ts.month >= 7 else ts.year}"


def build_dim_date(start: str = "2023-09-18", end: str = "2027-06-30") -> pd.DataFrame:
    d = pd.DataFrame({"date": pd.date_range(start, end, freq="D")})
    d["date_key"] = d["date"].dt.strftime("%Y%m%d").astype(int)
    d["calendar_year"] = d["date"].dt.year
    d["calendar_quarter"] = "Q" + d["date"].dt.quarter.astype(str)
    d["quarter_end"] = (d["date"] + pd.offsets.QuarterEnd(0)).dt.date
    d["financial_year"] = d["date"].apply(fy_of)
    # Australian FY quarters: Jul-Sep is FQ1
    d["financial_quarter"] = "FQ" + (((d["date"].dt.month - 7) % 12) // 3 + 1).astype(str)
    d["fy_quarter"] = d["financial_year"] + " " + d["financial_quarter"]
    d["month"] = d["date"].dt.strftime("%b %Y")
    d["date"] = d["date"].dt.date
    return d[["date_key", "date", "calendar_year", "calendar_quarter", "quarter_end",
              "financial_year", "financial_quarter", "fy_quarter", "month"]]


def date_key(value) -> "pd.Int64Dtype":
    if pd.isna(value) or value == "":
        return pd.NA
    return int(pd.Timestamp(value).strftime("%Y%m%d"))


def load_sources():
    s82 = pd.read_csv(RAW / "s82_quarterly_reports.csv", dtype=str)
    s82["value_aud_m"] = s82["value_aud_m"].astype(float)
    contracts = pd.read_csv(RAW / "senate_order_contracts.csv", dtype=str)
    contracts["amount_aud_m"] = contracts["amount_aud"].astype(float) / 1e6
    contracts["contract_key"] = contracts["order_period"] + "-" + contracts["row_no"]
    cmap = pd.read_csv(REF / "commitment_map.csv", dtype=str).fillna("")
    return s82, contracts, cmap


def latest_contract_amounts(contracts: pd.DataFrame, cmap: pd.DataFrame) -> pd.DataFrame:
    """Take each contract's amount from the most recent listing that shows it.

    The FY2026 listing repeats the FY2025 contracts, sometimes with a
    different amount, so the latest listing wins and the change is left
    for reconcile.py to report.
    """
    contracts = contracts.copy()
    contracts["counterparty_key"] = contracts["counterparty"] + "|" + contracts["subject_matter"] + "|" + contracts["start_date"]
    latest = contracts.sort_values("order_period").groupby("counterparty_key").tail(1)
    keymap = contracts.set_index("contract_key")["counterparty_key"]
    out = cmap[["commitment_id", "contract_key"]].copy()
    out["counterparty_key"] = out["contract_key"].map(keymap)
    out = out.merge(
        latest[["counterparty_key", "amount_aud_m", "start_date", "anticipated_end_date", "subject_matter"]],
        on="counterparty_key", how="left",
    )
    return out.drop(columns="counterparty_key")


def build() -> dict[str, pd.DataFrame]:
    s82, contracts, cmap = load_sources()

    committed = cmap[cmap["status"] == "Committed"].copy()
    pipeline = cmap[cmap["status"] != "Committed"].copy()

    # dim_investee: one row per company. Follow-ons carry the same investee
    # name in the map, so they collapse onto one investee row.
    committed["investee_name_resolved"] = committed["investee_name"]
    s82_loc = s82.set_index("s82_row_id")["location"]
    inv = (committed.assign(hq_state=committed["s82_row_id"].map(s82_loc))
           .drop_duplicates("investee_name_resolved")[["investee_name_resolved", "hq_state"]]
           .rename(columns={"investee_name_resolved": "investee_name"})
           .reset_index(drop=True))
    pipe_inv = pipeline[["investee_name"]].assign(hq_state="VIC")
    inv = pd.concat([inv, pipe_inv], ignore_index=True).drop_duplicates("investee_name")
    inv.insert(0, "investee_id", [f"E{n:03d}" for n in range(1, len(inv) + 1)])
    # Listing status: issuer listed or not, and whether NRFC's own security is quoted
    listing = pd.read_csv(REF / "investee_listing.csv", dtype=str).fillna("")
    missing = set(inv["investee_name"]) - set(listing["investee_name"])
    if missing:
        raise ValueError(f"No listing status for: {sorted(missing)}")
    dim_investee = inv.merge(listing, on="investee_name", how="left")

    dim_priority = pd.DataFrame({"priority_area_id": [f"A{n}" for n in range(1, len(PRIORITY_AREAS) + 1)],
                                 "priority_area": PRIORITY_AREAS})
    dim_date = build_dim_date()

    # fact_commitment: one row per commitment (a follow-on is its own row)
    s82_idx = s82.set_index("s82_row_id")
    camt = latest_contract_amounts(contracts, committed).set_index("commitment_id")
    f = committed.copy()
    f["investee_id"] = f["investee_name_resolved"].map(dim_investee.set_index("investee_name")["investee_id"])
    f["instrument_id"] = f["instrument"].map(INSTRUMENTS.set_index("instrument")["instrument_id"])
    f["priority_area_id"] = f["primary_priority_area"].map(dim_priority.set_index("priority_area")["priority_area_id"])
    f["portfolio_id"] = f["portfolio"].map(PORTFOLIOS.set_index("portfolio")["portfolio_id"])
    f["reported_priority_area"] = f["s82_row_id"].map(s82_idx["priority_area_reported"]).apply(normalise_priority)
    f["report_quarter_end"] = f["s82_row_id"].map(s82_idx["quarter_end"])
    f["announce_date_key"] = f["s82_row_id"].map(s82_idx["report_date_text"]).apply(date_key)
    f["date_precision"] = f["s82_row_id"].map(s82_idx["date_precision"])
    f["contract_date_key"] = f["commitment_id"].map(camt["start_date"]).apply(date_key)
    f["amount_reported_m"] = f["s82_row_id"].map(s82_idx["value_aud_m"])
    f["amount_contracted_m"] = f["commitment_id"].map(camt["amount_aud_m"]).round(4)
    # A suffixed s82 reference (001A) is a deal made from inside fund 001, so
    # its dollars are already in the parent commitment and must not be added again.
    ref_no = f["s82_row_id"].map(s82_idx["reference_no"]).fillna("")
    f["nested_in_parent"] = ref_no.str.fullmatch(r"\d+[A-Z]")
    f["is_follow_on"] = f["parent_commitment_id"].ne("") & ~f["nested_in_parent"]
    f["s82_source_status"] = f["s82_row_id"].map(s82_idx["source_status"])
    f["report_fy"] = pd.to_datetime(f["report_quarter_end"]).apply(fy_of)

    fact_commitment = f[[
        "commitment_id", "investee_id", "instrument_id", "priority_area_id", "portfolio_id",
        "announce_date_key", "date_precision", "contract_date_key", "report_quarter_end", "report_fy",
        "amount_reported_m", "amount_contracted_m", "parent_commitment_id", "is_follow_on",
        "nested_in_parent", "reported_priority_area", "status", "match_confidence",
        "s82_row_id", "contract_key", "s82_source_status",
    ]].rename(columns={"status": "commitment_status"})

    fact_pipeline = pipeline.assign(
        investee_id=pipeline["investee_name"].map(dim_investee.set_index("investee_name")["investee_id"]),
        priority_area_id=pipeline["primary_priority_area"].map(dim_priority.set_index("priority_area")["priority_area_id"]),
        portfolio_id=pipeline["portfolio"].map(PORTFOLIOS.set_index("portfolio")["portfolio_id"]),
        approved_limit_m=110.0,
    )[["commitment_id", "investee_id", "priority_area_id", "portfolio_id", "status", "approved_limit_m", "match_note"]]

    # fact_headcount: dated log of staff numbers and promised jobs. Append a
    # new row per investee each time a source is re-read; never overwrite.
    hc = pd.read_csv(RAW / "investee_headcount_log.csv", dtype={"investee_name": str})
    unknown = set(hc["investee_name"]) - set(dim_investee["investee_name"])
    if unknown:
        raise ValueError(f"Headcount rows for unknown investees: {sorted(unknown)}")
    if hc.duplicated(["investee_name", "observed_date"]).any():
        raise ValueError("Duplicate investee and observed_date in the headcount log")
    fact_headcount = hc.assign(
        investee_id=hc["investee_name"].map(dim_investee.set_index("investee_name")["investee_id"]),
        observed_date_key=hc["observed_date"].apply(date_key),
    )
    latest = fact_headcount.sort_values("observed_date").groupby("investee_id").tail(1)
    fact_headcount["is_latest"] = fact_headcount.index.isin(latest.index)
    fact_headcount = fact_headcount[[
        "investee_id", "observed_date_key", "employees", "employees_qualifier", "scope", "workforce_target",
        "jobs_expected_ongoing", "jobs_expected_temporary", "jobs_qualifier", "is_latest", "source",
        "source_url", "note"]]
    for c in ["employees", "workforce_target", "jobs_expected_ongoing", "jobs_expected_temporary"]:
        fact_headcount[c] = fact_headcount[c].astype("Int64")

    return {
        "fact_headcount": fact_headcount,
        "dim_investee": dim_investee,
        "dim_instrument": INSTRUMENTS,
        "dim_priority_area": dim_priority,
        "dim_portfolio": PORTFOLIOS,
        "dim_date": dim_date,
        "fact_commitment": fact_commitment,
        "fact_pipeline": fact_pipeline,
    }


def main() -> None:
    MODEL.mkdir(parents=True, exist_ok=True)
    tables = build()
    for name, df in tables.items():
        df.to_csv(MODEL / f"{name}.csv", index=False)
        print(f"{name:<20} {len(df):>5} rows")


if __name__ == "__main__":
    main()
