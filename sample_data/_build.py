"""Day 13. Build the three deterministic sample workbooks.

Each .xlsx has:
  metadata sheet:  company, currency, period, fiscal_year,
                    period_label, prior_period, opening_cash
  accounts sheet:  gl_code, name, category, department, current_amount,
                    prior_month_amount, budget_amount, notes

Run from project root:
  .venv\\Scripts\\python.exe day-13-mgmt-accounts\\sample_data\\_build.py

Each rebuild round-trips through tb_schema.parse_tb and asserts:
  - balance sheet balances within 0.1% tolerance
  - all required categories present
"""
from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path

from openpyxl import Workbook

HERE = Path(__file__).resolve().parent
DAY = HERE.parent
PROJECT_ROOT = DAY.parent
sys.path.insert(0, str(DAY))
sys.path.insert(0, str(PROJECT_ROOT))   # so 'shared' resolves

from tb_schema import parse_tb  # noqa: E402


@dataclass
class Acc:
    gl_code: str
    name: str
    category: str
    department: str
    current_amount: float
    prior_month_amount: float
    budget_amount: float
    notes: str = ""


def _write_workbook(
    out_path: Path,
    *,
    company: str, currency: str, period: str, fiscal_year: str,
    period_label: str, prior_period: str, opening_cash: float,
    accounts: list[Acc],
) -> None:
    wb = Workbook()
    wb.remove(wb.active)

    meta = wb.create_sheet("metadata")
    meta["A1"] = "key"; meta["B1"] = "value"
    rows = [
        ("company", company), ("currency", currency),
        ("period", period), ("fiscal_year", fiscal_year),
        ("period_label", period_label), ("prior_period", prior_period),
        ("opening_cash", opening_cash),
    ]
    for i, (k, v) in enumerate(rows, start=2):
        meta.cell(row=i, column=1, value=k)
        meta.cell(row=i, column=2, value=v)

    ws = wb.create_sheet("accounts")
    cols = ["gl_code", "name", "category", "department",
            "current_amount", "prior_month_amount", "budget_amount", "notes"]
    for j, c in enumerate(cols, start=1):
        ws.cell(row=1, column=j, value=c)
    for i, a in enumerate(accounts, start=2):
        ws.cell(row=i, column=1, value=a.gl_code)
        ws.cell(row=i, column=2, value=a.name)
        ws.cell(row=i, column=3, value=a.category)
        ws.cell(row=i, column=4, value=a.department)
        ws.cell(row=i, column=5, value=a.current_amount)
        ws.cell(row=i, column=6, value=a.prior_month_amount)
        ws.cell(row=i, column=7, value=a.budget_amount)
        ws.cell(row=i, column=8, value=a.notes)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out_path)


def _balance_check(accounts: list[Acc]) -> None:
    """Make the sample internally consistent.

    Steps:
      1. Compute P&L NI from current-month P&L lines.
      2. Force retained_earnings.current = retained_earnings.prior + NI
         (so the RE delta equals NI, the only way the indirect CF will
          reconcile back to BS cash).
      3. Balance the BS by tweaking cash on each side independently.

    Mutates in place.
    """
    # 1. Compute NI from P&L lines
    revenue       = sum(a.current_amount for a in accounts if a.category == "revenue")
    direct_cost   = sum(a.current_amount for a in accounts if a.category == "direct_cost")
    opex          = sum(a.current_amount for a in accounts if a.category == "opex")
    depreciation  = sum(a.current_amount for a in accounts if a.category == "depreciation")
    interest      = sum(a.current_amount for a in accounts if a.category == "interest")
    tax           = sum(a.current_amount for a in accounts if a.category == "tax")
    ni = revenue - direct_cost - opex - depreciation - interest - tax

    # 2. Force RE delta = NI
    re = next(
        a for a in accounts
        if a.category == "equity" and "retained" in a.name.lower()
    )
    re.current_amount = re.prior_month_amount + ni

    # 3. Balance BS on current side via cash
    cash = next(a for a in accounts
                if a.category == "current_asset" and "cash" in a.name.lower())
    assets = sum(a.current_amount for a in accounts
                 if a.category in ("current_asset", "non_current_asset"))
    liab_eq = sum(a.current_amount for a in accounts
                  if a.category in ("current_liability",
                                     "non_current_liability", "equity"))
    cash.current_amount += (liab_eq - assets)

    # ... and prior side via cash too
    assets_pm = sum(a.prior_month_amount for a in accounts
                    if a.category in ("current_asset", "non_current_asset"))
    liab_eq_pm = sum(a.prior_month_amount for a in accounts
                     if a.category in ("current_liability",
                                        "non_current_liability", "equity"))
    cash.prior_month_amount += (liab_eq_pm - assets_pm)


def _prior_cash(accounts: list[Acc]) -> float:
    """Return the (post-balance-check) prior-month cash balance."""
    cash = next(a for a in accounts
                if a.category == "current_asset" and "cash" in a.name.lower())
    return float(cash.prior_month_amount)


def _verify(out_path: Path) -> None:
    """Round-trip parse + assert BS + cash both reconcile."""
    tb = parse_tb(out_path)
    assets = sum(a.current_amount for a in tb.accounts
                 if a.category in ("current_asset", "non_current_asset"))
    liab_eq = sum(a.current_amount for a in tb.accounts
                  if a.category in ("current_liability",
                                     "non_current_liability", "equity"))
    diff = abs(assets - liab_eq)
    tol = max(1.0, 0.001 * abs(assets))
    if diff > tol:
        raise SystemExit(
            f"BS not balanced after build: {assets:,.2f} vs {liab_eq:,.2f} "
            f"(diff {diff:,.2f}, tol {tol:,.2f}) for {out_path.name}"
        )

    # Pipeline-level recon: derived ending cash should equal BS cash
    from pipeline import analyse_dict  # type: ignore
    res = analyse_dict(tb.to_dict(), skip_ai=True, render_charts=False)
    rec = abs(res.cf.cash_reconciliation_diff)
    bs_cash = res.cf.closing_cash_balance_sheet
    rec_tol = max(1.0, 0.005 * abs(bs_cash) if bs_cash else 1.0)
    if rec > rec_tol:
        raise SystemExit(
            f"cash recon failed for {out_path.name}: diff "
            f"{res.cf.cash_reconciliation_diff:,.2f} vs tol {rec_tol:,.2f}"
        )


# ----------------------------------------------------------------------
# Sample 1: Acme Co. Steady ledger.
# ----------------------------------------------------------------------

def _sample_acmecorp(out_path: Path) -> None:
    accounts: list[Acc] = [
        # Revenue
        Acc("4000", "Subscription revenue", "revenue", "Engineering", 480_000, 460_000, 470_000, "SaaS MRR"),
        Acc("4010", "Professional services", "revenue", "Engineering", 60_000, 55_000, 60_000, ""),
        Acc("4100", "Product sales", "revenue", "Sales", 220_000, 240_000, 260_000, ""),
        Acc("4200", "Consulting", "revenue", "Sales", 90_000, 80_000, 80_000, ""),
        # Direct costs
        Acc("5000", "Cloud hosting (AWS)", "direct_cost", "Engineering", 92_000, 88_000, 90_000, ""),
        Acc("5010", "Software licences (3rd party)", "direct_cost", "Engineering", 24_000, 22_000, 24_000, ""),
        Acc("5100", "Cost of goods sold", "direct_cost", "Sales", 110_000, 118_000, 120_000, ""),
        # Opex
        Acc("6000", "Salaries (engineering)", "opex", "Engineering", 220_000, 220_000, 225_000, "12 FTE"),
        Acc("6100", "Salaries (sales)", "opex", "Sales", 95_000, 92_000, 95_000, "5 FTE"),
        Acc("6200", "Salaries (finance)", "opex", "Finance", 38_000, 38_000, 38_000, "2 FTE"),
        Acc("6210", "Salaries (operations)", "opex", "Operations", 28_000, 28_000, 28_000, "1 FTE"),
        Acc("6300", "Office rent", "opex", "Operations", 18_000, 18_000, 18_000, ""),
        Acc("6310", "Office utilities", "opex", "Operations", 4_200, 4_000, 4_500, ""),
        Acc("6400", "Marketing (digital)", "opex", "Sales", 32_000, 28_000, 30_000, ""),
        Acc("6410", "Travel + entertaining", "opex", "Sales", 11_000, 9_500, 10_000, ""),
        Acc("6500", "Professional fees", "opex", "Finance", 9_000, 7_500, 8_000, "audit accrual"),
        Acc("6600", "Insurance", "opex", "Finance", 6_500, 6_500, 6_500, ""),
        # Depreciation, interest, tax
        Acc("7000", "Depreciation", "depreciation", "", 12_000, 12_000, 12_000, ""),
        Acc("7100", "Interest expense", "interest", "", 4_500, 4_500, 4_500, ""),
        Acc("7200", "Corporation tax", "tax", "", 18_000, 16_000, 17_000, ""),
        # Balance sheet: current assets
        Acc("1000", "Cash at bank",            "current_asset", "", 0, 0, 0, "balanced"),  # filled by _balance_check
        Acc("1100", "Trade receivables",       "current_asset", "", 285_000, 268_000, 0, "AR"),
        Acc("1200", "Prepayments",             "current_asset", "", 22_000, 20_000, 0, ""),
        Acc("1300", "Inventory",               "current_asset", "", 75_000, 72_000, 0, "stock"),
        # Non-current assets
        Acc("1500", "Property plant + equipment", "non_current_asset", "", 320_000, 332_000, 0, "PPE net"),
        Acc("1600", "Intangible assets (capitalised dev)", "non_current_asset", "", 180_000, 180_000, 0, ""),
        # Current liabilities
        Acc("2000", "Trade payables",          "current_liability", "", 145_000, 135_000, 0, "AP"),
        Acc("2100", "Accruals",                "current_liability", "", 42_000, 38_000, 0, "accrual"),
        Acc("2200", "VAT payable",             "current_liability", "", 38_000, 36_000, 0, ""),
        Acc("2210", "PAYE / NI",               "current_liability", "", 28_000, 27_000, 0, ""),
        # Non-current liabilities
        Acc("2500", "Bank loan (long-term)",   "non_current_liability", "", 180_000, 185_000, 0, "5y term"),
        # Equity
        Acc("3000", "Share capital",           "equity", "", 100_000, 100_000, 0, ""),
        Acc("3100", "Retained earnings",       "equity", "", 480_000, 421_000, 0, ""),
    ]
    _balance_check(accounts)
    _write_workbook(
        out_path,
        company="Acme Software Ltd", currency="GBP",
        period="2026-07", fiscal_year="FY26",
        period_label="July 2026", prior_period="2026-06",
        opening_cash=_prior_cash(accounts),
        accounts=accounts,
    )


# ----------------------------------------------------------------------
# Sample 2: Distress Co. Negative EBITDA + cash burn.
# ----------------------------------------------------------------------

def _sample_distress(out_path: Path) -> None:
    accounts: list[Acc] = [
        Acc("4000", "Hardware sales", "revenue", "Sales", 120_000, 140_000, 165_000, ""),
        Acc("4010", "Service revenue", "revenue", "Sales", 28_000, 35_000, 40_000, ""),
        Acc("5000", "Cost of hardware", "direct_cost", "Sales", 92_000, 100_000, 105_000, ""),
        Acc("5010", "Logistics", "direct_cost", "Sales", 14_000, 15_000, 14_000, ""),
        # Heavy opex relative to falling revenue
        Acc("6000", "Salaries (sales)", "opex", "Sales", 65_000, 65_000, 65_000, "5 FTE"),
        Acc("6100", "Salaries (engineering)", "opex", "Engineering", 88_000, 88_000, 90_000, "6 FTE"),
        Acc("6200", "Salaries (operations)", "opex", "Operations", 22_000, 22_000, 22_000, "1 FTE"),
        Acc("6300", "Rent + utilities", "opex", "Operations", 12_500, 12_000, 12_500, ""),
        Acc("6400", "Marketing", "opex", "Sales", 8_000, 14_000, 12_000, "scaled back"),
        Acc("6500", "Legal + professional", "opex", "Operations", 9_500, 6_000, 4_000, "restructuring legal"),
        Acc("7000", "Depreciation", "depreciation", "", 8_000, 8_000, 8_000, ""),
        Acc("7100", "Interest expense", "interest", "", 6_000, 5_500, 5_500, "facility drawn down"),
        Acc("7200", "Corporation tax", "tax", "", 0, 0, 2_000, "no profit, nil charge"),
        # Balance sheet
        Acc("1000", "Cash at bank",            "current_asset", "", 0, 0, 0, ""),
        Acc("1100", "Trade receivables",       "current_asset", "", 95_000, 110_000, 0, "AR"),
        Acc("1200", "Prepayments",             "current_asset", "", 8_000, 9_000, 0, ""),
        Acc("1300", "Inventory",               "current_asset", "", 175_000, 165_000, 0, "stock building"),
        Acc("1500", "Equipment (net)",         "non_current_asset", "", 95_000, 103_000, 0, ""),
        Acc("2000", "Trade payables",          "current_liability", "", 175_000, 155_000, 0, "AP stretching"),
        Acc("2100", "Accruals",                "current_liability", "", 22_000, 18_000, 0, "accrual"),
        Acc("2200", "VAT payable",             "current_liability", "", 12_000, 18_000, 0, ""),
        Acc("2210", "PAYE / NI",               "current_liability", "", 16_000, 16_000, 0, ""),
        Acc("2500", "Bank facility",           "non_current_liability", "", 220_000, 200_000, 0, "drawn"),
        Acc("3000", "Share capital",           "equity", "", 50_000, 50_000, 0, ""),
        Acc("3100", "Retained earnings",       "equity", "", -118_000, -75_000, 0, "accumulated losses"),
    ]
    _balance_check(accounts)
    _write_workbook(
        out_path,
        company="Distress Devices Ltd", currency="GBP",
        period="2026-07", fiscal_year="FY26",
        period_label="July 2026", prior_period="2026-06",
        opening_cash=_prior_cash(accounts),
        accounts=accounts,
    )


# ----------------------------------------------------------------------
# Sample 3: Growth Co. High-growth SaaS, EBITDA improving.
# ----------------------------------------------------------------------

def _sample_growth(out_path: Path) -> None:
    accounts: list[Acc] = [
        Acc("4000", "Subscription revenue", "revenue", "Engineering", 880_000, 760_000, 820_000, "SaaS MRR"),
        Acc("4010", "Implementation fees", "revenue", "Engineering", 145_000, 110_000, 130_000, ""),
        Acc("4100", "Channel partner sales", "revenue", "Sales", 280_000, 220_000, 260_000, ""),
        Acc("5000", "Cloud hosting", "direct_cost", "Engineering", 138_000, 122_000, 130_000, ""),
        Acc("5010", "Third-party licences", "direct_cost", "Engineering", 42_000, 38_000, 40_000, ""),
        Acc("5100", "Channel commissions", "direct_cost", "Sales", 56_000, 44_000, 52_000, ""),
        Acc("6000", "Salaries (engineering)", "opex", "Engineering", 380_000, 350_000, 380_000, "20 FTE"),
        Acc("6100", "Salaries (sales)", "opex", "Sales", 165_000, 145_000, 165_000, "9 FTE"),
        Acc("6200", "Salaries (finance)", "opex", "Finance", 52_000, 48_000, 52_000, "3 FTE"),
        Acc("6210", "Salaries (operations)", "opex", "Operations", 38_000, 34_000, 38_000, "2 FTE"),
        Acc("6300", "Office rent (London)", "opex", "Operations", 28_000, 28_000, 28_000, ""),
        Acc("6310", "Office utilities", "opex", "Operations", 6_500, 6_000, 6_500, ""),
        Acc("6400", "Marketing (digital)", "opex", "Sales", 95_000, 70_000, 90_000, "doubling spend"),
        Acc("6410", "Conference + events", "opex", "Sales", 24_000, 8_000, 20_000, "G2 + Saastr"),
        Acc("6500", "Professional fees", "opex", "Finance", 18_000, 12_000, 15_000, "audit + tax"),
        Acc("6600", "Insurance", "opex", "Finance", 9_500, 9_500, 9_500, ""),
        Acc("7000", "Depreciation", "depreciation", "", 18_500, 17_000, 18_000, ""),
        Acc("7100", "Interest expense", "interest", "", 8_500, 8_500, 8_500, "growth facility"),
        Acc("7200", "Corporation tax", "tax", "", 65_000, 50_000, 58_000, "profit growing"),
        Acc("1000", "Cash at bank",            "current_asset", "", 0, 0, 0, ""),
        Acc("1100", "Trade receivables",       "current_asset", "", 720_000, 620_000, 0, "AR growing"),
        Acc("1200", "Prepayments",             "current_asset", "", 48_000, 42_000, 0, ""),
        Acc("1300", "Inventory",               "current_asset", "", 0, 0, 0, "SaaS, no stock"),
        Acc("1500", "Property plant + equipment", "non_current_asset", "", 480_000, 460_000, 0, ""),
        Acc("1600", "Intangible assets (capitalised dev)", "non_current_asset", "", 320_000, 295_000, 0, ""),
        Acc("2000", "Trade payables",          "current_liability", "", 215_000, 195_000, 0, "AP"),
        Acc("2100", "Accruals",                "current_liability", "", 95_000, 85_000, 0, "accrual"),
        Acc("2200", "VAT payable",             "current_liability", "", 68_000, 58_000, 0, ""),
        Acc("2210", "PAYE / NI",               "current_liability", "", 52_000, 48_000, 0, ""),
        Acc("2300", "Deferred revenue",        "current_liability", "", 380_000, 320_000, 0, "12m subs"),
        Acc("2500", "Growth facility",         "non_current_liability", "", 320_000, 320_000, 0, "5y term"),
        Acc("3000", "Share capital",           "equity", "", 200_000, 200_000, 0, ""),
        Acc("3100", "Retained earnings",       "equity", "", 700_000, 510_000, 0, ""),
    ]
    _balance_check(accounts)
    _write_workbook(
        out_path,
        company="Growth SaaS Ltd", currency="GBP",
        period="2026-07", fiscal_year="FY26",
        period_label="July 2026", prior_period="2026-06",
        opening_cash=_prior_cash(accounts),
        accounts=accounts,
    )


def _scale_for_prior_year(
    accounts: list[Acc], *, scale: float, seed: int,
) -> list[Acc]:
    """Return a deep-copied list with each amount scaled to a prior-year
    baseline, with seeded jitter so the prior year doesn't look like a
    flat multiple of the current year. Cash and retained earnings are
    not pre-scaled here -- _balance_check resets them after."""
    import copy
    import random
    rng = random.Random(seed)
    out = copy.deepcopy(accounts)
    for a in out:
        # Don't pre-scale cash or retained earnings; they get rebuilt
        # by _balance_check from the BS identity.
        if a.category == "current_asset" and "cash" in a.name.lower():
            a.current_amount = 0.0
            a.prior_month_amount = 0.0
            continue
        if a.category == "equity" and "retained" in a.name.lower():
            a.current_amount = 0.0
            a.prior_month_amount = 0.0
            continue
        # Apply scale + +/- 5% jitter to the line.
        jitter = 1.0 + (rng.random() - 0.5) * 0.10
        a.current_amount = round(a.current_amount * scale * jitter, 0)
        # Prior-month-of-prior-year: another step back (~95% of prior-year)
        a.prior_month_amount = round(a.current_amount * 0.95, 0)
        # Budget for prior year: split the difference between current and PM
        if a.budget_amount:
            a.budget_amount = round(a.budget_amount * scale * jitter, 0)
    return out


def _build_prior_year(
    out_path: Path,
    *,
    company: str, currency: str,
    period: str, fiscal_year: str, period_label: str,
    prior_period: str,
    base_accounts: list[Acc],
    scale: float, seed: int,
) -> None:
    accounts = _scale_for_prior_year(base_accounts, scale=scale, seed=seed)
    _balance_check(accounts)
    _write_workbook(
        out_path,
        company=company, currency=currency,
        period=period, fiscal_year=fiscal_year,
        period_label=period_label, prior_period=prior_period,
        opening_cash=_prior_cash(accounts),
        accounts=accounts,
    )


# ----------------------------------------------------------------------
# Prior-year samples (synthetic FY25 baselines for YoY testing)
# ----------------------------------------------------------------------

def _sample_acmecorp_prior(out_path: Path) -> None:
    """A FY25 baseline for Acme Software Ltd (~85% of FY26 figures)."""
    base: list[Acc] = []
    # Re-derive the canonical FY26 list inline so we can scale it.
    # Importing from _sample_acmecorp would be clean but we'd have to
    # refactor. Easier: inline the same list definition.
    base = [
        Acc("4000", "Subscription revenue", "revenue", "Engineering", 480_000, 460_000, 470_000, "SaaS MRR"),
        Acc("4010", "Professional services", "revenue", "Engineering", 60_000, 55_000, 60_000, ""),
        Acc("4100", "Product sales", "revenue", "Sales", 220_000, 240_000, 260_000, ""),
        Acc("4200", "Consulting", "revenue", "Sales", 90_000, 80_000, 80_000, ""),
        Acc("5000", "Cloud hosting (AWS)", "direct_cost", "Engineering", 92_000, 88_000, 90_000, ""),
        Acc("5010", "Software licences (3rd party)", "direct_cost", "Engineering", 24_000, 22_000, 24_000, ""),
        Acc("5100", "Cost of goods sold", "direct_cost", "Sales", 110_000, 118_000, 120_000, ""),
        Acc("6000", "Salaries (engineering)", "opex", "Engineering", 220_000, 220_000, 225_000, "12 FTE"),
        Acc("6100", "Salaries (sales)", "opex", "Sales", 95_000, 92_000, 95_000, "5 FTE"),
        Acc("6200", "Salaries (finance)", "opex", "Finance", 38_000, 38_000, 38_000, "2 FTE"),
        Acc("6210", "Salaries (operations)", "opex", "Operations", 28_000, 28_000, 28_000, "1 FTE"),
        Acc("6300", "Office rent", "opex", "Operations", 18_000, 18_000, 18_000, ""),
        Acc("6310", "Office utilities", "opex", "Operations", 4_200, 4_000, 4_500, ""),
        Acc("6400", "Marketing (digital)", "opex", "Sales", 32_000, 28_000, 30_000, ""),
        Acc("6410", "Travel + entertaining", "opex", "Sales", 11_000, 9_500, 10_000, ""),
        Acc("6500", "Professional fees", "opex", "Finance", 9_000, 7_500, 8_000, "audit accrual"),
        Acc("6600", "Insurance", "opex", "Finance", 6_500, 6_500, 6_500, ""),
        Acc("7000", "Depreciation", "depreciation", "", 12_000, 12_000, 12_000, ""),
        Acc("7100", "Interest expense", "interest", "", 4_500, 4_500, 4_500, ""),
        Acc("7200", "Corporation tax", "tax", "", 18_000, 16_000, 17_000, ""),
        Acc("1000", "Cash at bank",            "current_asset", "", 0, 0, 0, "balanced"),
        Acc("1100", "Trade receivables",       "current_asset", "", 285_000, 268_000, 0, "AR"),
        Acc("1200", "Prepayments",             "current_asset", "", 22_000, 20_000, 0, ""),
        Acc("1300", "Inventory",               "current_asset", "", 75_000, 72_000, 0, "stock"),
        Acc("1500", "Property plant + equipment", "non_current_asset", "", 320_000, 332_000, 0, "PPE net"),
        Acc("1600", "Intangible assets (capitalised dev)", "non_current_asset", "", 180_000, 180_000, 0, ""),
        Acc("2000", "Trade payables",          "current_liability", "", 145_000, 135_000, 0, "AP"),
        Acc("2100", "Accruals",                "current_liability", "", 42_000, 38_000, 0, "accrual"),
        Acc("2200", "VAT payable",             "current_liability", "", 38_000, 36_000, 0, ""),
        Acc("2210", "PAYE / NI",               "current_liability", "", 28_000, 27_000, 0, ""),
        Acc("2500", "Bank loan (long-term)",   "non_current_liability", "", 180_000, 185_000, 0, "5y term"),
        Acc("3000", "Share capital",           "equity", "", 100_000, 100_000, 0, ""),
        Acc("3100", "Retained earnings",       "equity", "", 480_000, 421_000, 0, ""),
    ]
    _build_prior_year(
        out_path,
        company="Acme Software Ltd", currency="GBP",
        period="2025-07", fiscal_year="FY25",
        period_label="July 2025", prior_period="2025-06",
        base_accounts=base, scale=0.85, seed=4242,
    )


def _sample_growth_prior(out_path: Path) -> None:
    """A FY25 baseline for Growth SaaS Ltd (~62% of FY26 -- it's growth fast)."""
    base = [
        Acc("4000", "Subscription revenue", "revenue", "Engineering", 880_000, 760_000, 820_000, "SaaS MRR"),
        Acc("4010", "Implementation fees", "revenue", "Engineering", 145_000, 110_000, 130_000, ""),
        Acc("4100", "Channel partner sales", "revenue", "Sales", 280_000, 220_000, 260_000, ""),
        Acc("5000", "Cloud hosting", "direct_cost", "Engineering", 138_000, 122_000, 130_000, ""),
        Acc("5010", "Third-party licences", "direct_cost", "Engineering", 42_000, 38_000, 40_000, ""),
        Acc("5100", "Channel commissions", "direct_cost", "Sales", 56_000, 44_000, 52_000, ""),
        Acc("6000", "Salaries (engineering)", "opex", "Engineering", 380_000, 350_000, 380_000, "20 FTE"),
        Acc("6100", "Salaries (sales)", "opex", "Sales", 165_000, 145_000, 165_000, "9 FTE"),
        Acc("6200", "Salaries (finance)", "opex", "Finance", 52_000, 48_000, 52_000, "3 FTE"),
        Acc("6210", "Salaries (operations)", "opex", "Operations", 38_000, 34_000, 38_000, "2 FTE"),
        Acc("6300", "Office rent (London)", "opex", "Operations", 28_000, 28_000, 28_000, ""),
        Acc("6310", "Office utilities", "opex", "Operations", 6_500, 6_000, 6_500, ""),
        Acc("6400", "Marketing (digital)", "opex", "Sales", 95_000, 70_000, 90_000, "doubling spend"),
        Acc("6410", "Conference + events", "opex", "Sales", 24_000, 8_000, 20_000, "G2 + Saastr"),
        Acc("6500", "Professional fees", "opex", "Finance", 18_000, 12_000, 15_000, "audit + tax"),
        Acc("6600", "Insurance", "opex", "Finance", 9_500, 9_500, 9_500, ""),
        Acc("7000", "Depreciation", "depreciation", "", 18_500, 17_000, 18_000, ""),
        Acc("7100", "Interest expense", "interest", "", 8_500, 8_500, 8_500, "growth facility"),
        Acc("7200", "Corporation tax", "tax", "", 65_000, 50_000, 58_000, "profit growing"),
        Acc("1000", "Cash at bank",            "current_asset", "", 0, 0, 0, ""),
        Acc("1100", "Trade receivables",       "current_asset", "", 720_000, 620_000, 0, "AR growing"),
        Acc("1200", "Prepayments",             "current_asset", "", 48_000, 42_000, 0, ""),
        Acc("1300", "Inventory",               "current_asset", "", 0, 0, 0, "SaaS, no stock"),
        Acc("1500", "Property plant + equipment", "non_current_asset", "", 480_000, 460_000, 0, ""),
        Acc("1600", "Intangible assets (capitalised dev)", "non_current_asset", "", 320_000, 295_000, 0, ""),
        Acc("2000", "Trade payables",          "current_liability", "", 215_000, 195_000, 0, "AP"),
        Acc("2100", "Accruals",                "current_liability", "", 95_000, 85_000, 0, "accrual"),
        Acc("2200", "VAT payable",             "current_liability", "", 68_000, 58_000, 0, ""),
        Acc("2210", "PAYE / NI",               "current_liability", "", 52_000, 48_000, 0, ""),
        Acc("2300", "Deferred revenue",        "current_liability", "", 380_000, 320_000, 0, "12m subs"),
        Acc("2500", "Growth facility",         "non_current_liability", "", 320_000, 320_000, 0, "5y term"),
        Acc("3000", "Share capital",           "equity", "", 200_000, 200_000, 0, ""),
        Acc("3100", "Retained earnings",       "equity", "", 700_000, 510_000, 0, ""),
    ]
    _build_prior_year(
        out_path,
        company="Growth SaaS Ltd", currency="GBP",
        period="2025-07", fiscal_year="FY25",
        period_label="July 2025", prior_period="2025-06",
        base_accounts=base, scale=0.62, seed=8181,
    )


def main() -> int:
    builders = [
        ("sample_acmecorp.xlsx",        _sample_acmecorp),
        ("sample_distress.xlsx",        _sample_distress),
        ("sample_growth.xlsx",          _sample_growth),
        ("sample_acmecorp_prior.xlsx",  _sample_acmecorp_prior),
        ("sample_growth_prior.xlsx",    _sample_growth_prior),
    ]
    for name, fn in builders:
        out = HERE / name
        fn(out)
        _verify(out)
        print(f"OK -> {out.relative_to(DAY.parent)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
