"""Day 13. Balance sheet compute tests."""
from __future__ import annotations

from pathlib import Path

import pytest
from bs_compute import compute_bs
from tb_schema import parse_tb, parse_tb_from_dict

SAMPLE_DIR = Path(__file__).resolve().parent.parent / "sample_data"


def _payload(*, balance: bool = True) -> dict:
    accs = [
        {"gl_code": "1000", "name": "Cash", "category": "current_asset",
         "current_amount": 100, "prior_month_amount": 80},
        {"gl_code": "1100", "name": "Receivables", "category": "current_asset",
         "current_amount": 200, "prior_month_amount": 180},
        {"gl_code": "1500", "name": "PP&E", "category": "non_current_asset",
         "current_amount": 500, "prior_month_amount": 510},
        {"gl_code": "2000", "name": "Payables", "category": "current_liability",
         "current_amount": 150, "prior_month_amount": 140},
        {"gl_code": "2500", "name": "Loan", "category": "non_current_liability",
         "current_amount": 200, "prior_month_amount": 210},
        {"gl_code": "3000", "name": "Equity", "category": "equity",
         "current_amount": 450 if balance else 100,
         "prior_month_amount": 420},
    ]
    return {
        "metadata": {"company": "T", "currency": "GBP",
                     "period": "2026-07", "fiscal_year": "FY26"},
        "accounts": accs,
    }


def test_totals():
    tb = parse_tb_from_dict(_payload())
    bs = compute_bs(tb)
    assert bs.current_assets == 300
    assert bs.non_current_assets == 500
    assert bs.total_assets == 800
    assert bs.current_liabilities == 150
    assert bs.non_current_liabilities == 200
    assert bs.total_liabilities == 350
    assert bs.equity == 450
    assert bs.total_equity_and_liabilities == 800
    assert bs.is_balanced


def test_unbalanced_detected():
    tb = parse_tb_from_dict(_payload(balance=False))
    bs = compute_bs(tb)
    assert not bs.is_balanced
    assert any("balance" in w for w in bs.warnings)
    assert bs.balance_diff != 0


def test_working_capital_and_current_ratio():
    tb = parse_tb_from_dict(_payload())
    bs = compute_bs(tb)
    assert bs.working_capital == 300 - 150
    assert bs.current_ratio == pytest.approx(300 / 150)


def test_quick_ratio_uses_cash_and_receivables():
    tb = parse_tb_from_dict(_payload())
    bs = compute_bs(tb)
    # Cash 100 + Receivables 200 = 300; CL 150 -> quick = 2.0
    assert bs.quick_ratio == pytest.approx(2.0)


def test_debt_to_equity():
    tb = parse_tb_from_dict(_payload())
    bs = compute_bs(tb)
    assert bs.debt_to_equity == pytest.approx(350 / 450)


def test_no_bs_lines_raises():
    p = _payload()
    p["accounts"] = []
    p["accounts"].append({
        "gl_code": "4000", "name": "Sales", "category": "revenue",
        "current_amount": 100,
    })
    tb = parse_tb_from_dict(p)
    with pytest.raises(ValueError, match="balance"):
        compute_bs(tb)


def test_acmecorp_balanced():
    tb = parse_tb(SAMPLE_DIR / "sample_acmecorp.xlsx")
    bs = compute_bs(tb)
    assert bs.is_balanced, f"acmecorp BS not balanced: {bs.balance_diff:.2f}"


def test_distress_balanced():
    tb = parse_tb(SAMPLE_DIR / "sample_distress.xlsx")
    bs = compute_bs(tb)
    assert bs.is_balanced


def test_growth_balanced():
    tb = parse_tb(SAMPLE_DIR / "sample_growth.xlsx")
    bs = compute_bs(tb)
    assert bs.is_balanced
