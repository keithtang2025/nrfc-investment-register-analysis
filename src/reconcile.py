"""Reconcile the investment register against NRFC's published totals.

Ties the model built by build_register.py back to three independent public
sources (the s82 quarterly reports, the Senate Order contract listings and
the annual report) and logs every difference as a break.

Run:  python src/reconcile.py
Writes reports/breaks.csv and reports/reconciliation.md
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
MODEL = ROOT / "data" / "model"
RAW = ROOT / "data" / "raw"
REF = ROOT / "data" / "reference"
REPORTS = ROOT / "reports"

TOLERANCE_M = 0.05  # AUD 50k: rounding in published reports


def load():
    t = {p.stem: pd.read_csv(p, dtype={"parent_commitment_id": str}) for p in MODEL.glob("*.csv")}
    controls = pd.read_csv(REF / "annual_report_controls.csv").set_index("control_id")
    contracts = pd.read_csv(RAW / "senate_order_contracts.csv")
    s82 = pd.read_csv(RAW / "s82_quarterly_reports.csv").set_index("s82_row_id")
    return t, controls, contracts, s82


def fact_view(t) -> pd.DataFrame:
    f = t["fact_commitment"].copy()
    f["parent_commitment_id"] = f["parent_commitment_id"].fillna("")
    f = f.merge(t["dim_investee"][["investee_id", "investee_name"]], on="investee_id")
    f = f.merge(t["dim_instrument"], on="instrument_id")
    f = f.merge(t["dim_priority_area"], on="priority_area_id")
    f = f.merge(t["dim_portfolio"][["portfolio_id", "portfolio"]], on="portfolio_id")
    f["announce_date"] = pd.to_datetime(f["announce_date_key"].astype(str), format="%Y%m%d")
    f["contract_date"] = pd.to_datetime(f["contract_date_key"].astype("Int64").astype(str), format="%Y%m%d", errors="coerce")
    return f


def run() -> tuple[pd.DataFrame, list[dict]]:
    t, controls, contracts, s82 = load()
    f = fact_view(t)
    counted = f[~f["nested_in_parent"]]
    breaks: list[dict] = []
    totals: list[dict] = []

    def add_break(check, cid, name, src_a, val_a, src_b, val_b, severity, why):
        diff = None
        if isinstance(val_a, (int, float)) and isinstance(val_b, (int, float)):
            diff = round(val_a - val_b, 4)
        breaks.append(dict(check=check, commitment_id=cid, investee=name, source_a=src_a, value_a=val_a,
                           source_b=src_b, value_b=val_b, difference=diff, severity=severity, explanation=why))

    def add_total(test, basis, ours, control, ctrl_src):
        status = "Pass" if abs(ours - control) <= TOLERANCE_M else "Break"
        totals.append(dict(test=test, basis=basis, register=round(ours, 2), control=control,
                           difference=round(ours - control, 2), control_source=ctrl_src, status=status))
        return status

    # T1: FY2025 commitments, s82 basis, against the annual report comparative
    fy25 = counted[counted["report_fy"] == "FY2025"]["amount_reported_m"].sum()
    add_total("T1 FY2025 committed ($m)", "s82 reported value, nested 001A excluded", fy25,
              controls.loc["AR26-03", "value"], "Annual Report 2025-26")
    fy25_naive = f[f["report_fy"] == "FY2025"]["amount_reported_m"].sum()
    if add_total("T1b FY2025 committed ($m)", "s82 reported value, every row added", fy25_naive,
                 controls.loc["AR26-03", "value"], "Annual Report 2025-26") == "Break":
        add_break("Double count", "C002", "Russell Mineral Equipment", "s82 Q4 2024 row 001A", 40.0,
                  "Annual report FY2025 total", 0.0, "High",
                  "001A was made from inside the RCF fund commitment (001). Adding both rows overstates FY2025 by $40m.")

    # T2: ANAO announced total at 31 May 2025
    to_may = counted[counted["announce_date"] <= "2025-05-31"]["amount_reported_m"].sum()
    add_total("T2 Announced to 31 May 2025 ($m)", "s82 reported value by announcement date", to_may,
              controls.loc["ANAO-01", "value"], "ANAO Report No. 49")

    # T3: FY2026 commitments on three bases
    fy26_s82 = counted[counted["report_fy"] == "FY2026"]
    add_total("T3a FY2026 committed ($m)", "s82 reported value, all portfolios", fy26_s82["amount_reported_m"].sum(),
              controls.loc["AR26-01", "value"], "Annual Report 2025-26")
    fy26_lst = contracts[(contracts["order_period"] == "FY2026") & (pd.to_datetime(contracts["start_date"]) >= "2025-07-01")]
    add_total("T3b FY2026 committed ($m)", "Senate Order contracts starting in FY2026", fy26_lst["amount_aud"].sum() / 1e6,
              controls.loc["AR26-01", "value"], "Annual Report 2025-26")
    add_total("T3c FY2026 number of investments", "Senate Order contracts starting in FY2026", float(len(fy26_lst)),
              controls.loc["AR26-02", "value"], "Annual Report 2025-26")
    add_total("T3d FY2026 number of investments", "s82 rows, nested excluded", float(len(fy26_s82)),
              controls.loc["AR26-02", "value"], "Annual Report 2025-26")

    # T3e/f: only deals with an executed contract by 30 June (the annual report's likely basis)
    fy26_signed = fy26_s82[fy26_s82["contract_date"].notna()]
    add_total("T3e FY2026 number of investments", "s82 rows with a listed contract", float(len(fy26_signed)),
              controls.loc["AR26-02", "value"], "Annual Report 2025-26")
    add_total("T3f FY2026 committed ($m)", "s82 reported value, rows with a listed contract",
              fy26_signed["amount_reported_m"].sum(), controls.loc["AR26-01", "value"], "Annual Report 2025-26")

    # T4: ERP bank facilities against the term deposits on the balance sheet
    erp = counted[(counted["portfolio"] == "Economic Resilience Program") & (counted["report_fy"] == "FY2026")]
    add_total("T4 ERP placed with banks at 30 Jun 2026 ($m)", "s82 ERP rows in FY2026", erp["amount_reported_m"].sum(),
              controls.loc["AR26-07", "value"], "Annual Report 2025-26")

    # T5: life-to-date number of investments at 30 Jun 2026
    ltd = counted[counted["report_fy"].isin(["FY2025", "FY2026"])]
    add_total("T5 Life-to-date investments at 30 Jun 2026", "s82 rows, nested excluded", float(len(ltd)),
              controls.loc["AR26-04", "value"], "Annual Report 2025-26")
    add_total("T5b Life-to-date investments at 30 Jun 2026", "s82 rows with a listed contract",
              float(ltd["contract_date"].notna().sum()), controls.loc["AR26-04", "value"], "Annual Report 2025-26")

    # Deal level checks -----------------------------------------------------
    for r in f.itertuples():
        if pd.notna(r.amount_contracted_m) and abs(r.amount_reported_m - r.amount_contracted_m) > TOLERANCE_M:
            sev = "High" if abs(r.amount_reported_m - r.amount_contracted_m) >= 1 else "Low"
            why = {"C001": "FY2025 listing shows a $100m funds commitment; the FY2026 listing shows $40m. Confirm the current commitment.",
                   "C029": "Announced $40m; contract listing shows a $32.15m SAFE note. Check for a further tranche or FX."}.get(
                r.commitment_id, "Announced figure is rounded or converted from USD; the contract amount is exact.")
            add_break("Amount: reported vs contracted", r.commitment_id, r.investee_name, "s82 report",
                      r.amount_reported_m, "Senate Order listing", r.amount_contracted_m, sev, why)

        if r.report_fy in ("FY2025", "FY2026") and pd.isna(r.amount_contracted_m):
            add_break("Missing contract", r.commitment_id, r.investee_name, "s82 report", r.amount_reported_m,
                      "Senate Order listing", "not listed", "Medium",
                      "Reported as a commitment in the year but absent from the contract listing for that year. "
                      "Likely signed after 30 June; confirm execution date.")

        if r.reported_priority_area != r.priority_area and r.priority_area != "Not applicable":
            add_break("Priority area", r.commitment_id, r.investee_name, "s82 report", r.reported_priority_area,
                      "nrf.gov.au primary area", r.priority_area, "Medium",
                      "Different sources classify the deal differently. One primary area per deal, set at approval.")

        form_text = str(s82.loc[r.s82_row_id, "form_of_investment"]).lower()
        if form_text.startswith(("equity", "as part of")) and "equity" in form_text and r.s5_form != "Equity interest":
            add_break("Instrument", r.commitment_id, r.investee_name, "s82 form of investment", "Equity interest",
                      "Contract subject matter", f"{r.instrument} ({r.s5_form})", "Low",
                      "The s82 report describes it as equity, but the contract is a note. Matters for AASB 9 classification.")

        if pd.notna(r.contract_date) and (r.contract_date + pd.offsets.QuarterEnd(0)).date() != (
                r.announce_date + pd.offsets.QuarterEnd(0)).date() and r.date_precision == "day":
            add_break("Timing", r.commitment_id, r.investee_name, "Announcement date", r.announce_date.date().isoformat(),
                      "Contract start date", r.contract_date.date().isoformat(), "Low",
                      "Announced and contracted in different quarters, so quarterly totals depend on the date basis.")

        if r.match_confidence == "low":
            add_break("Identity", r.commitment_id, r.investee_name, "s82 report", r.amount_reported_m,
                      "Named source", "none", "Medium", "Investee not named in any public source found. Do not quote a name.")

    return pd.DataFrame(totals), breaks


def to_md(df: pd.DataFrame) -> str:
    cols = list(df.columns)
    lines = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    for row in df.itertuples(index=False):
        lines.append("| " + " | ".join("" if pd.isna(v) else str(v) for v in row) + " |")
    return "\n".join(lines)


def main() -> None:
    totals, breaks = run()
    b = pd.DataFrame(breaks)
    b.insert(0, "break_id", [f"B{n:03d}" for n in range(1, len(b) + 1)])
    REPORTS.mkdir(exist_ok=True)
    b.to_csv(REPORTS / "breaks.csv", index=False)
    totals.to_csv(REPORTS / "control_totals.csv", index=False)

    summary = b.groupby(["check", "severity"]).size().reset_index(name="breaks")
    md = [
        "# Reconciliation report",
        "",
        "Generated by `src/reconcile.py`. The register is tied to three public sources: the section 82 quarterly "
        "investment reports, the Senate Order contract listings and the NRFC Annual Report 2025-26.",
        "",
        "## Control totals",
        "",
        to_md(totals),
        "",
        "## What the totals say",
        "",
        "- **FY2025 ties exactly** once the 001A deal is treated as part of the RCF fund commitment, and the ANAO "
        "figure at 31 May 2025 ties on announcement dates.",
        "- **FY2026 counts tie when only signed deals are counted.** Austal ($245m) and Built Living ($120m) were "
        "announced on 30 June 2026 but are missing from the FY2026 contract listing, so the annual report's 22 "
        "investments (and 31 life to date) match the register only on a contract basis.",
        "- **FY2026 dollars do not tie on any public basis.** The s82 figures on that same signed basis come to "
        "about $164m less than the annual report, and the contract listing to $172m less. Likely causes: the annual "
        "report measures some deals at facility limit, with fees, or at a different FX rate, or it counts a deal the "
        "public listings do not. This is the question to take to Finance, and the reason for one written definition "
        "of \"committed\".",
        "",
        "## Breaks by type",
        "",
        to_md(summary),
        "",
        "## Break log",
        "",
        to_md(b[["break_id", "check", "commitment_id", "investee", "value_a", "value_b", "severity", "explanation"]]),
        "",
    ]
    (REPORTS / "reconciliation.md").write_text("\n".join(md))
    print(totals.to_string(index=False))
    print()
    print(summary.to_string(index=False))


if __name__ == "__main__":
    main()
