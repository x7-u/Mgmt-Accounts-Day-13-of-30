"""Day 13. Trial-balance schema tests."""
from __future__ import annotations

from pathlib import Path

import pytest
from tb_schema import (
    BS_CATEGORIES,
    PL_CATEGORIES,
    TrialBalanceError,
    parse_tb,
    parse_tb_from_dict,
)

SAMPLE_DIR = Path(__file__).resolve().parent.parent / "sample_data"


def _good_payload() -> dict:
    return {
        "metadata": {
            "company": "Test Co", "currency": "GBP",
            "period": "2026-07", "fiscal_year": "FY26",
            "opening_cash": 10000.0,
        },
        "accounts": [
            {"gl_code": "4000", "name": "Sales", "category": "revenue",
             "department": "Sales", "current_amount": 100.0,
             "prior_month_amount": 90.0, "budget_amount": 110.0},
            {"gl_code": "5000", "name": "COGS", "category": "direct_cost",
             "department": "Sales", "current_amount": 40.0},
            {"gl_code": "6000", "name": "Salaries", "category": "opex",
             "department": "Sales", "current_amount": 30.0},
            {"gl_code": "1000", "name": "Cash", "category": "current_asset",
             "current_amount": 50.0},
            {"gl_code": "1100", "name": "Receivables", "category": "current_asset",
             "current_amount": 100.0},
            {"gl_code": "2000", "name": "Payables", "category": "current_liability",
             "current_amount": 60.0},
            {"gl_code": "3000", "name": "Equity", "category": "equity",
             "current_amount": 90.0},
        ],
    }


def test_dict_parser_happy_path():
    tb = parse_tb_from_dict(_good_payload())
    assert tb.metadata.company == "Test Co"
    assert tb.metadata.currency == "GBP"
    assert len(tb.accounts) == 7


def test_dict_parser_currency_uppercase():
    p = _good_payload()
    p["metadata"]["currency"] = "gbp"
    tb = parse_tb_from_dict(p)
    assert tb.metadata.currency == "GBP"


def test_dict_parser_rejects_unknown_currency():
    p = _good_payload()
    p["metadata"]["currency"] = "JPY"
    with pytest.raises(TrialBalanceError, match="currency"):
        parse_tb_from_dict(p)


def test_dict_parser_rejects_missing_company():
    p = _good_payload()
    p["metadata"]["company"] = ""
    with pytest.raises(TrialBalanceError, match="company"):
        parse_tb_from_dict(p)


def test_dict_parser_rejects_unknown_category():
    p = _good_payload()
    p["accounts"][0]["category"] = "weird_category"
    with pytest.raises(TrialBalanceError, match="category"):
        parse_tb_from_dict(p)


def test_dict_parser_rejects_duplicate_gl_code():
    p = _good_payload()
    p["accounts"].append({**p["accounts"][0]})
    with pytest.raises(TrialBalanceError, match="duplicate"):
        parse_tb_from_dict(p)


def test_dict_parser_drops_zero_rows():
    p = _good_payload()
    p["accounts"].append({
        "gl_code": "9999", "name": "Empty", "category": "opex",
        "current_amount": 0, "prior_month_amount": 0, "budget_amount": 0,
    })
    tb = parse_tb_from_dict(p)
    assert all(a.gl_code != "9999" for a in tb.accounts)
    assert any("dropped" in w for w in tb.warnings)


def test_dict_parser_categories_exhaustive():
    """Every category in PL_CATEGORIES + BS_CATEGORIES must be parseable."""
    for cat in PL_CATEGORIES + BS_CATEGORIES:
        p = _good_payload()
        p["accounts"].append({
            "gl_code": f"X-{cat}", "name": f"X {cat}", "category": cat,
            "current_amount": 1.0,
        })
        tb = parse_tb_from_dict(p)
        assert any(a.category == cat for a in tb.accounts)


def test_workbook_parser_acmecorp():
    tb = parse_tb(SAMPLE_DIR / "sample_acmecorp.xlsx")
    assert tb.metadata.company == "Acme Software Ltd"
    assert tb.metadata.currency == "GBP"
    assert tb.metadata.period == "2026-07"
    assert tb.metadata.opening_cash > 0
    # Expect at least one account in each major category
    cats = {a.category for a in tb.accounts}
    for required in ("revenue", "direct_cost", "opex",
                     "current_asset", "non_current_asset",
                     "current_liability", "equity"):
        assert required in cats, f"missing {required}"


def test_workbook_parser_distress():
    tb = parse_tb(SAMPLE_DIR / "sample_distress.xlsx")
    assert tb.metadata.company == "Distress Devices Ltd"
    rev = sum(a.current_amount for a in tb.accounts if a.category == "revenue")
    pm = sum(a.prior_month_amount for a in tb.accounts if a.category == "revenue")
    assert rev < pm   # revenue has fallen


def test_workbook_parser_growth():
    tb = parse_tb(SAMPLE_DIR / "sample_growth.xlsx")
    assert tb.metadata.company == "Growth SaaS Ltd"
    rev = sum(a.current_amount for a in tb.accounts if a.category == "revenue")
    pm = sum(a.prior_month_amount for a in tb.accounts if a.category == "revenue")
    assert rev > pm   # revenue has grown


def test_departments_extraction():
    tb = parse_tb(SAMPLE_DIR / "sample_acmecorp.xlsx")
    deps = tb.departments()
    assert "Engineering" in deps
    assert "Sales" in deps
