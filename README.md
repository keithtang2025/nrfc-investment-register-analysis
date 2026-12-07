# NRFC investment register

An independent, reporting-ready register of every investment the National Reconstruction Fund Corporation (NRFC) has disclosed. It is built only from public sources, modelled as a star schema for Power BI, reconciled to NRFC's own published totals, and presented as a board-style Power BI report.

**Coverage:** 39 investments (40 commitment records, one of which, a $40m deal made from inside the RCF fund commitment, is not counted twice) plus 1 conditional approval of up to $110m, from the first deal (Nov 2024) to the quarter ending 30 Sep 2026.

> **Disclaimer.** This is a personal portfolio project. It is not affiliated with, endorsed by or produced for the National Reconstruction Fund Corporation or the Australian Government. All figures come from public documents listed under [Sources](#sources). Where those documents disagree, the differences are reported in the break log rather than resolved by assumption. Nothing here is investment advice.

![Report walkthrough](docs/images/nrfc_demo.gif)

A 56-second captioned walkthrough is in [docs/demo/NRFC_Power_BI_demo.mp4](docs/demo/NRFC_Power_BI_demo.mp4).

## Quick start: open the report

You need a Windows PC and Power BI Desktop (free from the Microsoft Store). Python is not needed: the ready-made model files are already in `data/model/`.

1. **Download the repo.** Click the green **Code** button, then **Download ZIP**, and unzip it somewhere simple, for example `C:\Projects\`. The folder will be called `nrfc-investment-register-analysis-main`. (With git: `git clone https://github.com/keithtang2025/nrfc-investment-register-analysis.git`.)
2. **Open the report.** Double-click `powerbi\NRFC_Board_Pack.pbip`. If Power BI asks about preview features, turn on the PBIP and TMDL options under File > Options > Preview features, then reopen the file.
3. **Point it at the data.** The visuals start empty because the data path is a placeholder. Go to Home > Transform data > Edit parameters, set `RepoPath` to the unzipped folder, for example `C:\Projects\nrfc-investment-register-analysis-main` (no trailing backslash), click OK, then **Refresh**.
4. **Explore.** Use the Financial year and Portfolio slicers, and right-click any deal in the Deal register to drill through to its detail and breaks.

No Power BI? The screenshots below and the walkthrough video show every page.

## Why this exists

A board pack is only as good as the register underneath it. NRFC publishes its investments in three places that do not agree with each other: the section 82 quarterly investment reports, the Senate Order contract listings and the annual report. This project puts them in one model, writes down one definition for each figure, and reports every difference instead of hiding it.

## What the reconciliation found

| Check | Result |
|---|---|
| FY2025 committed ($584.5m) | Ties exactly, once a deal made from inside the RCF fund commitment (ref 001A, $40m) is not added twice |
| ANAO announced total at 31 May 2025 ($434.5m) | Ties exactly |
| FY2026 number of investments (22) and life to date (31) | Tie only when counting deals with a signed contract. Austal ($245m) and Built Living ($120m) were announced on 30 June 2026 but signed later |
| FY2026 committed ($1,663.7m) | Does not tie on any public basis. Gap of $164m to $201m depending on the basis, which needs a definition from Finance |
| ERP placed with banks ($430m) | Ties to the term deposits on the balance sheet |

Plus 19 deal-level breaks: rounding and USD conversion, a fund commitment shown as $100m in one listing and $40m in the next, a $40m follow-on that was contracted at $32.15m, deals described as equity that were signed as notes, and conflicting priority areas. Full log: [reports/reconciliation.md](reports/reconciliation.md).

## The report

`powerbi/NRFC_Board_Pack.pbip` is a Power BI project (PBIP), so the report and the semantic model are stored as readable text: TMDL for the model and PBIR JSON for the report.

| Page | What it shows |
|---|---|
| Board overview | Six headline figures (committed, investments, investees, % of the $15bn fund, % signed, approved but not committed), committed by quarter with a cumulative line, and committed by priority area, instrument class and investee state |
| Concentration and mix | General Portfolio only: top 10 share, HHI on commitments, equity share, investee table, instrument mix and priority area by instrument |
| Deal register | Every commitment with slicers; right-click a deal to drill through |
| Deal detail | Drill-through page for one investee (hidden) |
| Data quality | Control totals against NRFC's published figures, and the break log |
| Mandate | Sub-fund capacity against the caps in the 2026 Investment Mandate |

![Board overview](docs/images/01_board_overview.png)

| Concentration and mix | Data quality |
|---|---|
| ![Concentration and mix](docs/images/02_concentration_and_mix.png) | ![Data quality](docs/images/04_data_quality.png) |

![Mandate: sub-fund capacity](docs/images/05_mandate_subfunds.png)

## Design decisions

- **Colour means portfolio and nothing else.** On the board overview, light blue is the Economic Resilience Program (ERP) and navy is the General Portfolio, matching the quarterly chart's legend. The rule is a measure (`Bar colour (portfolio)`) that colours a bar light blue only when it is entirely ERP, so the same $610m can be traced across the priority area, instrument and state charts without a legend on each one.
- **Values on bars instead of axes.** Directors read exact numbers, so the bar charts carry data labels and drop the x-axis. No chart needs a scrollbar, because anything behind a scrollbar disappears when the report is exported to PDF.
- **Headline figures do not move with chart clicks.** On the concentration page, the three headline cards ignore cross-filtering from the charts and table (Edit interactions), so they always describe the whole General Portfolio. Without this, clicking Debt made "Top 10 share" read 100% because the debt book has only eight investees: true, but meaningless.
- **Share measures use `KEEPFILTERS`.** `Equity and equity-like %` originally used a plain `CALCULATE` filter on instrument class, which replaces the user's selection. Clicking Debt divided all equity by debt and returned 101.8%. Wrapping the filter in `KEEPFILTERS` makes it combine with the selection instead.
- **HHI is labelled "on commitments".** The register records commitments, not current exposure. It does not see undrawn facilities or sell-downs such as the partial Liontown sale in FY2026, so the label says what the number measures. An exposure-based HHI would need drawn balances and fair values, which are not published per deal.
- **Labels follow the Investment Mandate.** ERP loans must relate to a priority area (s18, Note 1), so ERP rows the source data does not tag are labelled "ERP (priority area not tagged)" rather than "outside priority areas". ERP loans must be zero-interest (s18(2)), so the instrument class reads "Program lending (zero-interest)". Both are Power Query replace steps, so the raw data is unchanged.
- **Approvals are never added to commitments.** `fact_pipeline` holds approvals separately and is shown only as "Approved only".

## Investment Mandate 2026

The National Reconstruction Fund Corporation (Investment Mandate) Direction 2026 (F2026L00416) sets caps for three sub-funds. The model stores them in `dim_portfolio[mandate_cap_m]`.

| Sub-fund | Cap | Benchmark return |
|---|---|---|
| Economic Resilience Program (s18) | up to $1bn | None (zero-interest loans) |
| Forestry Growth Fund (s19) | up to $150m | 5-year AGS minus 1% |
| Net Zero Fund (s20) | up to $5bn | 5-year AGS minus 1% |
| General Portfolio (s17) | No cap | 5-year AGS plus 2% to 3% |

Under s21 the caps are not hard limits: once a sub-fund is used up, further investments in its priority areas go to the General Portfolio. The Mandate page therefore shows utilisation, not compliance.

## Model

```
dim_investee ──────┐
dim_instrument ────┤
dim_priority_area ─┼── fact_commitment        fact_pipeline (approvals, never summed with commitments)
dim_portfolio ─────┤
dim_date ──────────┘  (announcement date and contract date)
```

Definitions for every field are in [docs/data_dictionary.md](docs/data_dictionary.md).

## Repository

```
data/raw/          Public sources as published (s82 reports, Senate Order listings, investee headcount log)
data/reference/    Deal-to-investee map and annual report control totals
data/model/        Star schema output, ready to load into Power BI
src/build_register.py   Builds the model from raw and reference data
src/reconcile.py        Ties the model to control totals, writes the break log
tests/             Data quality tests (keys, joins, control totals)
reports/           breaks.csv and reconciliation.md
powerbi/           Power BI project (PBIP), generator script and theme
docs/              Data dictionary and report screenshots
```

## Run it

```
pip install -r requirements.txt
python src/build_register.py
python src/reconcile.py
pytest
```

GitHub Actions rebuilds the model and runs the tests on every push, and again every week.

## Keeping it current

NRFC publishes an investment report each quarter. A weekly GitHub Action (`check-new-report.yml`) reads NRFC's reporting page, compares the quarters listed there with [data/reference/known_quarterly_reports.txt](data/reference/known_quarterly_reports.txt), and opens a GitHub issue when a new report appears. New reports are added by hand, so every new row is reviewed for investee matching and priority area before it reaches the register. The issue lists the update steps.

To open the report, see [powerbi/README.md](powerbi/README.md). Setup takes two minutes: point the `RepoPath` parameter at your copy of this repository and refresh.

## Sources

- NRFC quarterly investment reports (s82 of the NRFC Act): https://www.nrf.gov.au/who-we-are/our-governance/reporting
- Senate Order for Entity Contracts listings, FY2025 and FY2026: https://www.nrf.gov.au
- NRFC investments pages: https://www.nrf.gov.au/our-investments
- NRFC Annual Report 2025-26
- ANAO Report No. 49 2024-25, Design and Establishment of the NRFC
- National Reconstruction Fund Corporation (Investment Mandate) Direction 2026, registered as F2026L00416 on the Federal Register of Legislation

## Limitations

- Public data only. No drawdowns, valuations or impact metrics are published per deal, so the model has a commitments fact but not the cashflow and valuation facts an internal register would hold. Commitments therefore overstate current exposure where facilities are undrawn or holdings have been sold down.
- The Q2 2025 quarterly report could not be retrieved; its two rows (PolyActiva, Brandon Capital) are backfilled from the contract listing and flagged.
- Three investees are matched from press reports or not named at all. Each row carries a match confidence; do not quote a low-confidence name.
- Coverage ends with the quarter to 30 Sep 2026. Later announcements, including the first Net Zero Fund investment, are not yet in the register, so the Net Zero Fund shows no commitments.
- The General Portfolio target areas in s17(1) of the Mandate (for example, medical manufacturing $1.5bn) do not map one-to-one to priority areas and are not yet modelled.

## Author

Built by Keith Tang, CFA, as an independent analysis of public data.

## Licence

Code is released under the MIT licence (see [LICENSE](LICENSE)). The underlying data is drawn from public documents and remains subject to the terms of its original publishers.
