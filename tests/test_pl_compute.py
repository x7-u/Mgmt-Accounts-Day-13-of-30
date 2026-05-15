"""Day 13. P&L compute tests."""
from __future__ import annotations

from pathlib import Path

import pytest
from pl_compute import compute_pl
from tb_schema import parse_tb, parse_tb_from_dict

SAMPLE_DIR = Path(__file__).resolve().parent.parent / "sample_data"


def _payload() -> dict:
    return {
        "metadata": {
            "company": "T", "currency": "GBP",
            "period": "2026-07", "fiscal_year": "FY26",
        },
        "accounts": [
            {"gl_code": "4000", "name": "Sales", "category": "revenue",
             "department": "Sales", "current_amount": 1000,
             "prior_month_amount": 900, "budget_amount": 1100},
            {"gl_code": "4100", "name": "Services", "category": "revenue",
             "department": "Engineering", "current_amount": 500,
             "prior_month_amount": 400, "budget_amount": 600},
            {"gl_code": "5000", "name": "COGS", "category": "direct_cost",
             "department": "Sales", "current_amount": 400,
             "prior_month_amount": 380, "budget_amount": 440},
            {"gl_code": "6000", "name": "Salaries", "category": "opex",
             "department": "Engineering", "current_amount": 600,
             "prior_month_amount": 600, "budget_amount": 600},
            {"gl_code": "6100", "name": "Marketing", "category": "opex",
             "department": "Sales", "current_amount": 100,
             "prior_month_amount": 80, "budget_amount": 110},
            {"gl_code": "7000", "name": "Depreciation", "category": "depreciation",
             "current_amount": 50, "prior_month_amount": 50, "budget_amount": 50},
            {"gl_code": "7100", "name": "Interest", "category": "interest",
             "current_amount": 20, "prior_month_amount": 20, "budget_amount": 20},
            {"gl_code": "7200", "name": "Tax", "category": "tax",
             "current_amount": 60, "prior_month_amount": 50, "budget_amount": 65},
            # Need at least one BS line so other modules don't break
            {"gl_code": "1000", "name": "Cash", "category": "current_asset",
             "current_amount": 500, "prior_month_amount": 400},
            {"gl_code": "3000", "name": "Equity", "category": "equity",
             "current_amount": 500, "prior_month_amount": 400},
        ],
    }


def test_headline_arithmetic():
    tb = parse_tb_from_dict(_payload())
    pl = compute_pl(tb)
    h = pl.headline
    assert h.revenue == 1500
    assert h.direct_costs == 400
    assert h.gross_profit == 1100
    assert h.overheads == 700
    assert h.ebitda == 400
    assert h.depreciation == 50
    assert h.ebit == 350
    assert h.interest == 20
    assert h.pbt == 330
    assert h.tax == 60
    assert h.net_income == 270


def test_margins():
    tb = parse_tb_from_dict(_payload())
    pl = compute_pl(tb)
    h = pl.headline
    assert h.gross_margin == pytest.approx(1100 / 1500)
    assert h.ebitda_margin == pytest.approx(400 / 1500)
    assert h.net_margin == pytest.approx(270 / 1500)


def test_zero_revenue_safe_div():
    p = _payload()
    for a in p["accounts"]:
        if a["category"] == "revenue":
            a["current_amount"] = 0
    tb = parse_tb_from_dict(p)
    pl = compute_pl(tb)
    assert pl.headline.gross_margin is None
    assert pl.headline.net_margin is None


def test_no_pl_lines_raises():
    p = _payload()
    # Strip every P&L row, leaving only the BS rows (cash + equity already there)
    p["accounts"] = [a for a in p["accounts"]
                     if a["category"] not in (
                         "revenue", "direct_cost", "opex",
                         "depreciation", "interest", "tax")]
    tb = parse_tb_from_dict(p)
    with pytest.raises(ValueError, match="P&L"):
        compute_pl(tb)


def test_per_department_breakdown():
    tb = parse_tb_from_dict(_payload())
    pl = compute_pl(tb)
    deps = {d.department: d for d in pl.departments}
    assert "Sales" in deps and "Engineering" in deps
    sales = deps["Sales"]
    eng = deps["Engineering"]
    assert sales.revenue == 1000
    assert sales.direct_costs == 400
    assert sales.overheads == 100
    assert sales.contribution == 1000 - 400 - 100
    assert eng.revenue == 500
    assert eng.contribution == 500 - 0 - 600   # negative


def test_acmecorp_revenue_total():
    tb = parse_tb(SAMPLE_DIR / "sample_acmecorp.xlsx")
    pl = compute_pl(tb)
    # Acme: 480 + 60 + 220 + 90 = 850
    assert pl.headline.revenue == pytest.approx(850_000)


def test_distress_negative_ebitda():
    tb = parse_tb(SAMPLE_DIR / "sample_distress.xlsx")
    pl = compute_pl(tb)
    assert pl.headline.ebitda < 0


def test_growth_growing_revenue():
    tb = parse_tb(SAMPLE_DIR / "sample_growth.xlsx")
    pl = compute_pl(tb)
    assert pl.headline.revenue > pl.headline.revenue_pm
