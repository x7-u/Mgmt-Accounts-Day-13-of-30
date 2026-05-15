"""Day 13. Balance sheet aggregation.

Builds:
  BSResult: assets / liabilities / equity totals + balance check + variance.

Sign convention (from tb_schema):
  current_asset / non_current_asset:    positive = asset balance
  current_liability / non_current_liab: positive = balance owed
  equity:                               positive = balance owned

Balance check:
  abs(total_assets - (total_liabilities + total_equity)) <= tolerance
  Tolerance = max(1.0, 0.001 * |total_assets|)  (1 cent or 0.1%)
"""
from __future__ import annotations

from dataclasses import dataclass, field

from tb_schema import BS_CATEGORIES, ParsedTB, TBAccount


def _sum(rows: list[TBAccount], attr: str = "current_amount") -> float:
    return float(sum(getattr(r, attr) for r in rows))


@dataclass
class BSLine:
    gl_code: str
    name: str
    category: str
    current_amount: float
    prior_month_amount: float
    variance_pm: float

    def to_dict(self) -> dict:
        return {
            "gl_code": self.gl_code, "name": self.name,
            "category": self.category, "current_amount": self.current_amount,
            "prior_month_amount": self.prior_month_amount,
            "variance_pm": self.variance_pm,
        }


@dataclass
class BSResult:
    current_assets: float
    non_current_assets: float
    total_assets: float
    current_liabilities: float
    non_current_liabilities: float
    total_liabilities: float
    equity: float
    total_equity_and_liabilities: float
    balance_diff: float          # total_assets - (liabilities + equity)
    is_balanced: bool

    current_assets_pm: float
    non_current_assets_pm: float
    total_assets_pm: float
    total_liabilities_pm: float
    equity_pm: float

    working_capital: float
    current_ratio: float | None
    quick_ratio: float | None    # filled if cash + receivables tagged in notes
    debt_to_equity: float | None
    asset_growth_pm: float | None

    lines: list[BSLine] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "current_assets": self.current_assets,
            "non_current_assets": self.non_current_assets,
            "total_assets": self.total_assets,
            "current_liabilities": self.current_liabilities,
            "non_current_liabilities": self.non_current_liabilities,
            "total_liabilities": self.total_liabilities,
            "equity": self.equity,
            "total_equity_and_liabilities": self.total_equity_and_liabilities,
            "balance_diff": self.balance_diff,
            "is_balanced": self.is_balanced,
            "current_assets_pm": self.current_assets_pm,
            "non_current_assets_pm": self.non_current_assets_pm,
            "total_assets_pm": self.total_assets_pm,
            "total_liabilities_pm": self.total_liabilities_pm,
            "equity_pm": self.equity_pm,
            "working_capital": self.working_capital,
            "current_ratio": self.current_ratio,
            "quick_ratio": self.quick_ratio,
            "debt_to_equity": self.debt_to_equity,
            "asset_growth_pm": self.asset_growth_pm,
            "lines": [ln.to_dict() for ln in self.lines],
            "warnings": list(self.warnings),
        }


def _safe_div(a: float, b: float) -> float | None:
    if b == 0:
        return None
    return a / b


def compute_bs(tb: ParsedTB, *, tolerance: float | None = None) -> BSResult:
    bs_rows = tb.by_category(*BS_CATEGORIES)
    if not bs_rows:
        raise ValueError(
            "no balance-sheet accounts found in trial balance; "
            "need at least one asset / liability / equity line."
        )

    ca  = _sum([r for r in bs_rows if r.category == "current_asset"])
    nca = _sum([r for r in bs_rows if r.category == "non_current_asset"])
    cl  = _sum([r for r in bs_rows if r.category == "current_liability"])
    ncl = _sum([r for r in bs_rows if r.category == "non_current_liability"])
    eq  = _sum([r for r in bs_rows if r.category == "equity"])

    ca_pm  = _sum([r for r in bs_rows if r.category == "current_asset"], "prior_month_amount")
    nca_pm = _sum([r for r in bs_rows if r.category == "non_current_asset"], "prior_month_amount")
    cl_pm  = _sum([r for r in bs_rows if r.category == "current_liability"], "prior_month_amount")
    ncl_pm = _sum([r for r in bs_rows if r.category == "non_current_liability"], "prior_month_amount")
    eq_pm  = _sum([r for r in bs_rows if r.category == "equity"], "prior_month_amount")

    total_assets = ca + nca
    total_liab   = cl + ncl
    total_eqliab = total_liab + eq
    diff         = total_assets - total_eqliab

    if tolerance is None:
        tolerance = max(1.0, 0.001 * abs(total_assets))
    is_bal = abs(diff) <= tolerance

    warnings: list[str] = []
    if not is_bal:
        warnings.append(
            f"balance sheet does not balance: assets {total_assets:,.2f} "
            f"vs liabilities + equity {total_eqliab:,.2f} "
            f"(diff {diff:,.2f}, tolerance {tolerance:,.2f})"
        )

    # Quick ratio: cash + receivables / current liabilities. Detect via
    # the notes column (or name keywords).
    def _is_cash_or_ar(a: TBAccount) -> bool:
        n = (a.name + " " + a.notes).lower()
        return any(k in n for k in ("cash", "receivable", "debtor"))
    quick_assets = _sum([r for r in bs_rows
                         if r.category == "current_asset" and _is_cash_or_ar(r)])

    lines = [
        BSLine(
            gl_code=r.gl_code, name=r.name, category=r.category,
            current_amount=r.current_amount,
            prior_month_amount=r.prior_month_amount,
            variance_pm=r.variance_pm,
        )
        for r in bs_rows
    ]

    return BSResult(
        current_assets=ca, non_current_assets=nca, total_assets=total_assets,
        current_liabilities=cl, non_current_liabilities=ncl,
        total_liabilities=total_liab, equity=eq,
        total_equity_and_liabilities=total_eqliab,
        balance_diff=diff, is_balanced=is_bal,
        current_assets_pm=ca_pm, non_current_assets_pm=nca_pm,
        total_assets_pm=ca_pm + nca_pm,
        total_liabilities_pm=cl_pm + ncl_pm,
        equity_pm=eq_pm,
        working_capital=ca - cl,
        current_ratio=_safe_div(ca, cl),
        quick_ratio=_safe_div(quick_assets, cl) if quick_assets else None,
        debt_to_equity=_safe_div(total_liab, eq),
        asset_growth_pm=_safe_div(total_assets - (ca_pm + nca_pm), ca_pm + nca_pm),
        lines=lines,
        warnings=warnings,
    )
