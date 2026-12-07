"""Data quality tests: run with `pytest`. CI runs them on every push."""
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import build_register  # noqa: E402
import reconcile  # noqa: E402


@pytest.fixture(scope="module")
def tables():
    build_register.main()
    return {p.stem: pd.read_csv(p) for p in (ROOT / "data" / "model").glob("*.csv")}


@pytest.fixture(scope="module")
def totals(tables):
    t, _ = reconcile.run()
    return t.set_index("test")


def test_primary_keys_unique(tables):
    keys = {"dim_investee": "investee_id", "dim_instrument": "instrument_id", "dim_priority_area": "priority_area_id",
            "dim_portfolio": "portfolio_id", "dim_date": "date_key", "fact_commitment": "commitment_id"}
    for table, key in keys.items():
        assert tables[table][key].is_unique, f"{table}.{key} has duplicates"


def test_every_foreign_key_resolves(tables):
    f = tables["fact_commitment"]
    pairs = [("investee_id", "dim_investee"), ("instrument_id", "dim_instrument"),
             ("priority_area_id", "dim_priority_area"), ("portfolio_id", "dim_portfolio")]
    for col, dim in pairs:
        missing = set(f[col]) - set(tables[dim][col])
        assert not missing, f"{col} not in {dim}: {missing}"
    dates = set(tables["dim_date"]["date_key"])
    assert set(f["announce_date_key"]) <= dates
    assert set(f["contract_date_key"].dropna().astype(int)) <= dates


def test_amounts_positive(tables):
    f = tables["fact_commitment"]
    assert (f["amount_reported_m"] > 0).all()
    assert (f["amount_contracted_m"].dropna() > 0).all()


def test_follow_ons_point_to_real_parents(tables):
    f = tables["fact_commitment"]
    parents = f["parent_commitment_id"].dropna()
    assert set(parents) <= set(f["commitment_id"])


def test_nested_fund_deal_is_flagged(tables):
    f = tables["fact_commitment"].set_index("commitment_id")
    assert bool(f.loc["C002", "nested_in_parent"]) is True
    assert int(f["nested_in_parent"].sum()) == 1


def test_fy2025_ties_to_annual_report(totals):
    assert totals.loc["T1 FY2025 committed ($m)", "status"] == "Pass"


def test_anao_announced_total_ties(totals):
    assert totals.loc["T2 Announced to 31 May 2025 ($m)", "status"] == "Pass"


def test_fy2026_count_ties_on_contract_basis(totals):
    assert totals.loc["T3e FY2026 number of investments", "status"] == "Pass"
    assert totals.loc["T5b Life-to-date investments at 30 Jun 2026", "status"] == "Pass"


def test_unmapped_priority_area_fails_loudly():
    with pytest.raises(ValueError):
        build_register.normalise_priority("Space and stuff")


def test_every_investee_has_listing_status(tables):
    inv = tables["dim_investee"]
    assert inv["listing_status"].notna().all()
    listed = set(inv.loc[inv["listing_status"] == "Listed", "issuer_ticker"])
    assert listed == {"ARU", "LTR", "A4N", "MAQ"}


def test_headcount_log_matches_investees(tables):
    hc, inv = tables["fact_headcount"], tables["dim_investee"]
    assert set(hc["investee_id"]) <= set(inv["investee_id"])
    assert not hc.duplicated(["investee_id", "observed_date_key"]).any()
    assert hc.groupby("investee_id")["is_latest"].sum().eq(1).all()
    assert hc["employees_qualifier"].dropna().isin(["exact", "over", "approx", "up_to"]).all()
    for c in ["employees", "jobs_expected_ongoing", "jobs_expected_temporary"]:
        assert (hc[c].dropna() > 0).all()
