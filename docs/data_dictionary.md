# Data dictionary

One written definition per field. If a definition changes, record it in the change log at the bottom.

## Model

The register is a star schema. `fact_commitment` holds one row per commitment (a follow-on is its own row) and joins to five dimensions. `fact_pipeline` holds approvals that are not yet commitments, so they can never be added to committed totals by mistake.

```
dim_investee ─┐
dim_instrument ─┤
dim_priority_area ─┼── fact_commitment      fact_pipeline (approvals only)
dim_portfolio ─┤
dim_date ─────┘  (joined twice: announcement date and contract date)
```

In Power BI, make `announce_date_key` the active relationship to `dim_date` and `contract_date_key` inactive, then switch basis with `USERELATIONSHIP` in a measure.

## Terms

| Term | Definition | Source field |
|---|---|---|
| Approved | Board or delegate has approved, nothing signed. Never counted as committed. | `fact_pipeline.status` |
| Committed | Deal reported in a section 82 quarterly report as a contracted NRFC contribution. | `fact_commitment.amount_reported_m` |
| Contracted amount | Amount in the Senate Order contract listing. Exact, where the s82 figure is rounded or converted from USD. | `fact_commitment.amount_contracted_m` |
| Signed basis | Committed deals that also appear in a contract listing for the period. Matches the annual report's investment counts. | `contract_date_key` not blank |
| Nested deal | A deal made from inside an existing NRFC fund commitment (s82 reference with a letter suffix, such as 001A). Its dollars are already in the parent, so it is excluded from totals. | `nested_in_parent` |
| Follow-on | A further commitment to an existing investee. Counted as a new commitment and linked to the first one. | `is_follow_on`, `parent_commitment_id` |
| Announcement date | Date of public announcement, or execution date when there is none (the s82 rule). | `announce_date_key` |
| Contract date | Start date in the Senate Order contract listing. | `contract_date_key` |
| Primary priority area | One area per deal, taken from nrf.gov.au. The area printed in the s82 report is kept separately so differences can be tracked. | `priority_area_id`, `reported_priority_area` |
| Portfolio | General, Net Zero Fund, Forestry Growth Fund or Economic Resilience Program. Each has its own return benchmark. | `portfolio_id` |
| Form of investment | Equity interest or financial accommodation, as defined in s5 of the NRFC Act. | `dim_instrument.s5_form` |
| Match confidence | How sure the register is about the investee name: high (named in a contract listing or NRFC release), medium (matched on amount, date and sector to press reports), low (not named anywhere). | `match_confidence` |

## Tables

### fact_commitment

| Column | Type | Notes |
|---|---|---|
| commitment_id | text | C001 onward, stable |
| investee_id, instrument_id, priority_area_id, portfolio_id | text | Foreign keys |
| announce_date_key, contract_date_key | int (yyyymmdd) | Contract date blank if not yet listed |
| date_precision | text | `day`, or `month` where the s82 report gives only a month (ERP) |
| report_quarter_end, report_fy | date, text | The s82 report the row came from; Australian financial year |
| amount_reported_m, amount_contracted_m | decimal, AUD m | See Terms |
| parent_commitment_id | text | For follow-ons and nested deals |
| is_follow_on, nested_in_parent | bool | See Terms |
| reported_priority_area | text | As printed in the s82 report, after normalising spelling |
| commitment_status, match_confidence | text | |
| s82_row_id, contract_key | text | Lineage back to the raw files |
| s82_source_status | text | `retrieved`, or `backfilled` where the report could not be read |

### dim_investee

| Column | Notes |
|---|---|
| investee_id, investee_name, hq_state | Company (or fund, or program) and its main state |
| listing_status | Listed; Unlisted; Unlisted fund; Unlisted subsidiary of listed parent; Listed bank counterparties; Unlisted project with listed sponsors; Unknown |
| issuer_exchange, issuer_ticker | Exchange and ticker of the listed issuer, parent or sponsor |
| nrfc_security_listed | Yes only when NRFC holds quoted shares. A listed issuer can still give NRFC an unlisted note (Arafura, Macquarie Technology) |
| listing_note | Why the label was chosen. Checked Dec 2026; recheck after any IPO |

### fact_headcount

One row per investee per date the source was read. Raw file: `data/raw/investee_headcount_log.csv`. To update, add new rows with a new `observed_date`; never edit old rows, so the history stays.

| Column | Notes |
|---|---|
| investee_id, observed_date_key | Key. The build fails on an unknown investee or a repeated investee and date |
| employees | Staff number as published. Blank when the source gives none |
| employees_qualifier | exact; over ("more than 100" is stored as 100); approx; up_to |
| scope | What the number covers: Australia, a site, all operations, or Not stated. Do not add numbers with different scopes without reading this |
| workforce_target | Headcount the company says it will reach (Southern Launch: 185) |
| jobs_expected_ongoing, jobs_expected_temporary, jobs_qualifier | Jobs NRFC says the deal will create. Temporary means construction |
| is_latest | True on each investee's most recent row. The measures use only these rows, so headcount is never added up across dates |
| source, source_url, note | Where the figure came from and any conflict (Q-CTRL's page gives both 225 and 150) |

First read 5 Dec 2026 from the NRFC investment pages: 19 of 38 investees give a headcount (6,971 in total, mixed scopes), and NRFC states 2,424 ongoing and 1,485 temporary jobs expected.

### dim_date

Daily from 18 Sep 2023 (NRFC start) to 30 Jun 2027, with calendar and Australian financial year and quarter (FQ1 = Jul to Sep).

## Change log

| Date | Change |
|---|---|
| Dec 2026 | First version |
| Dec 2026 | Added listing status to dim_investee |
| Dec 2026 | Added fact_headcount (investee staff numbers and expected jobs) |
