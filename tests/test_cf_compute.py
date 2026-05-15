"""Day 13. Cash flow compute tests."""
from __future__ import annotations

from pathlib import Path

import pytest
from bs_compute import compute_bs
from cf_compute import compute_cf
from pl_compute import compute_pl
from tb_schema import parse_tb

SAMPLE_DIR = Path(__file__).resolve().parent.parent / "sample_data"


def _run(sample: str):
    tb = parse_tb(SAMPLE_DIR / f"sample_{sample}.xlsx")
    pl = compute_pl(tb)
    bs = compute_bs(tb)
    cf = compute_cf(tb, pl, bs)
    return tb, pl, bs, cf


def test_acmecorp_cash_reconciles():
    tb, pl, bs, cf = _run("acmecorp")
    assert abs(cf.cash_reconciliation_diff) < 5.0
    assert cf.opening_cash > 0
    # Ending cash matches BS cash
    cash_lines = [a for a in tb.accounts
                  if a.category == "current_asset" and "cash" in a.name.lower()]
    bs_cash = sum(a.current_amount for a in cash_lines)
    assert cf.closing_cash_balance_sheet == pytest.approx(bs_cash)


def test_distress_negative_operating_cf():
    _, _, _, cf = _run("distress")
    # Distress co should have negative or weak OCF
    assert cf.operating_cf < 0


def test_growth_strong_operating_cf():
    _, pl, _, cf = _run("growth")
    # Growth co OCF should be positive AND meaningful
    assert cf.operating_cf > 0
    # Often OCF should be a sizeable fraction of revenue
    assert cf.operating_cf > 0.05 * pl.headline.revenue


def test_cf_lines_grouped_into_sections():
    _, _, _, cf = _run("acmecorp")
    sections = {ln.section for ln in cf.lines}
    assert sections == {"operating", "investing", "financing", "summary"}


def test_net_change_in_cash_internal_consistency():
    _, _, _, cf = _run("acmecorp")
    expected = cf.operating_cf + cf.investing_cf + cf.financing_cf
    assert cf.net_change_in_cash == pytest.approx(expected)


def test_ending_cash_equals_opening_plus_change():
    _, _, _, cf = _run("acmecorp")
    expected = cf.opening_cash + cf.net_change_in_cash
    assert cf.ending_cash == pytest.approx(expected)


def test_addbacks_in_operating():
    _, pl, _, cf = _run("acmecorp")
    assert cf.depreciation_addback == pytest.approx(pl.headline.depreciation)
    assert cf.interest_addback == pytest.approx(pl.headline.interest)
    assert cf.tax_addback == pytest.approx(pl.headline.tax)
