"""Day 13. Year-over-year comparison maths.

Takes two parsed trial balances (current year + prior year for the same
company) and produces:

  - Per-line YoY delta (matched on gl_code)
  - Headline P&L YoY (revenue / EBITDA / NI / margins)
  - Per-department YoY contribution
  - Balance sheet YoY movement
  - Cash flow YoY movement
  - KPI YoY (current value vs prior-year value, with RAG band)
  - Mismatch warnings (different company, different period, missing
    accounts on one side)

Validation:
  - Currencies must match (FX translation is post-30; reject hard).
  - Periods must differ (same period is not a YoY comparison; reject).
  - Different company names produce a warning, not a reject (controllers
    sometimes restate / rename entities).
"""
from __future__ import annotations

from dataclasses import dataclass, field

from bs_compute import BSResult
from cf_compute import CFResult
from kpi_compute import KPIResult
from pl_compute import PLResult
from tb_schema import ParsedTB


class YoYError(ValueError):
    """Raised on hard YoY validation failures (currency mismatch / same period)."""


def _safe_pct(curr: float, prior: float) -> float | None:
    if prior == 0:
        return None
    return (curr - prior) / abs(prior)


def _delta(curr: float | None, prior: float | None) -> float | None:
    if curr is None or prior is None:
        return None
    return curr - prior


def _rag_higher_is_better(value, comparator):
    if value is None or comparator is None:
        return "neutral"
    if value >= comparator:
        return "good"
    if value >= 0.95 * comparator:
        return "amber"
    return "poor"


def _rag_lower_is_better(value, comparator):
    if value is None or comparator is None:
        return "neutral"
    if value <= comparator:
        return "good"
    if value <= 1.05 * comparator:
        return "amber"
    return "poor"


# ----------------------------------------------------------------------
# Dataclasses
# ----------------------------------------------------------------------

@dataclass
class YoYLine:
    gl_code: str
    name: str
    category: str
    department: str
    current_amount: float
    prior_year_amount: float
    yoy_delta: float
    yoy_pct: float | None
    status: str   # "match" | "new_in_current" | "discontinued"

    def to_dict(self) -> dict:
        return {
            "gl_code": self.gl_code, "name": self.name,
            "category": self.category, "department": self.department,
            "current_amount": self.current_amount,
            "prior_year_amount": self.prior_year_amount,
            "yoy_delta": self.yoy_delta,
            "yoy_pct": self.yoy_pct,
            "status": self.status,
        }


@dataclass
class YoYHeadline:
    """Headline P&L lines side-by-side."""
    revenue_curr: float
    revenue_prior: float
    revenue_delta: float
    revenue_pct: float | None

    gross_profit_curr: float
    gross_profit_prior: float
    gross_profit_delta: float
    gross_profit_pct: float | None

    ebitda_curr: float
    ebitda_prior: float
    ebitda_delta: float
    ebitda_pct: float | None

    net_income_curr: float
    net_income_prior: float
    net_income_delta: float
    net_income_pct: float | None

    gross_margin_curr: float | None
    gross_margin_prior: float | None
    gross_margin_delta_pp: float | None     # percentage points

    ebitda_margin_curr: float | None
    ebitda_margin_prior: float | None
    ebitda_margin_delta_pp: float | None

    net_margin_curr: float | None
    net_margin_prior: float | None
    net_margin_delta_pp: float | None

    def to_dict(self) -> dict:
        return {k: getattr(self, k) for k in self.__dataclass_fields__}


@dataclass
class YoYBSHeadline:
    total_assets_curr: float
    total_assets_prior: float
    total_assets_delta: float
    total_assets_pct: float | None

    total_liabilities_curr: float
    total_liabilities_prior: float
    total_liabilities_delta: float
    total_liabilities_pct: float | None

    equity_curr: float
    equity_prior: float
    equity_delta: float
    equity_pct: float | None

    working_capital_curr: float
    working_capital_prior: float
    working_capital_delta: float

    current_ratio_curr: float | None
    current_ratio_prior: float | None
    current_ratio_delta: float | None

    debt_to_equity_curr: float | None
    debt_to_equity_prior: float | None
    debt_to_equity_delta: float | None

    def to_dict(self) -> dict:
        return {k: getattr(self, k) for k in self.__dataclass_fields__}


@dataclass
class YoYCashHeadline:
    operating_cf_curr: float
    operating_cf_prior: float
    operating_cf_delta: float
    operating_cf_pct: float | None

    investing_cf_curr: float
    investing_cf_prior: float
    investing_cf_delta: float

    financing_cf_curr: float
    financing_cf_prior: float
    financing_cf_delta: float

    closing_cash_curr: float
    closing_cash_prior: float
    closing_cash_delta: float
    closing_cash_pct: float | None

    def to_dict(self) -> dict:
        return {k: getattr(self, k) for k in self.__dataclass_fields__}


@dataclass
class YoYKPI:
    code: str
    label: str
    unit: str
    value_curr: float | None
    value_prior: float | None
    delta: float | None
    delta_pct: float | None
    direction: str   # "higher_better" | "lower_better" | "neutral"
    rag: str

    def to_dict(self) -> dict:
        return {k: getattr(self, k) for k in self.__dataclass_fields__}


@dataclass
class YoYDeptDelta:
    department: str
    revenue_curr: float
    revenue_prior: float
    revenue_delta: float
    revenue_pct: float | None
    contribution_curr: float
    contribution_prior: float
    contribution_delta: float

    def to_dict(self) -> dict:
        return {k: getattr(self, k) for k in self.__dataclass_fields__}


@dataclass
class YoYResult:
    metadata_curr: dict
    metadata_prior: dict
    headline: YoYHeadline
    bs_headline: YoYBSHeadline
    cash_headline: YoYCashHeadline
    kpis: list[YoYKPI] = field(default_factory=list)
    departments: list[YoYDeptDelta] = field(default_factory=list)
    lines: list[YoYLine] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "metadata_curr": dict(self.metadata_curr),
            "metadata_prior": dict(self.metadata_prior),
            "headline": self.headline.to_dict(),
            "bs_headline": self.bs_headline.to_dict(),
            "cash_headline": self.cash_headline.to_dict(),
            "kpis": [k.to_dict() for k in self.kpis],
            "departments": [d.to_dict() for d in self.departments],
            "lines": [ln.to_dict() for ln in self.lines],
            "warnings": list(self.warnings),
        }


# ----------------------------------------------------------------------
# KPI direction map (which way is "good")
# ----------------------------------------------------------------------

_DIRECTION = {
    "revenue":            "higher_better",
    "revenue_vs_budget":  "higher_better",
    "ebitda":             "higher_better",
    "net_income":         "higher_better",
    "gross_margin":       "higher_better",
    "ebitda_margin":      "higher_better",
    "net_margin":         "higher_better",
    "working_capital":    "higher_better",
    "current_ratio":      "higher_better",
    "debt_to_equity":     "lower_better",
    "operating_cf":       "higher_better",
    "ending_cash":        "higher_better",
    "cash_runway":        "higher_better",
}


# ----------------------------------------------------------------------
# Public entry
# ----------------------------------------------------------------------

def compute_yoy(
    *,
    current_tb: ParsedTB,
    prior_tb: ParsedTB,
    current_pl: PLResult,
    prior_pl: PLResult,
    current_bs: BSResult,
    prior_bs: BSResult,
    current_cf: CFResult,
    prior_cf: CFResult,
    current_kpis: KPIResult,
    prior_kpis: KPIResult,
) -> YoYResult:
    warnings: list[str] = []

    # Hard validation
    if current_tb.metadata.currency != prior_tb.metadata.currency:
        raise YoYError(
            f"Currency mismatch: current is {current_tb.metadata.currency}, "
            f"prior is {prior_tb.metadata.currency}. FX translation is "
            f"post-30; cannot compare across currencies."
        )
    if (current_tb.metadata.period or "").strip() == (prior_tb.metadata.period or "").strip():
        raise YoYError(
            f"Both trial balances use the same period "
            f"({current_tb.metadata.period!r}). YoY comparison needs two "
            f"different periods."
        )

    # Soft validation
    if current_tb.metadata.company.lower().strip() != prior_tb.metadata.company.lower().strip():
        warnings.append(
            f"Company names differ: current is {current_tb.metadata.company!r}, "
            f"prior is {prior_tb.metadata.company!r}."
        )

    # ---- Headline P&L deltas
    ch = current_pl.headline
    ph = prior_pl.headline
    headline = YoYHeadline(
        revenue_curr=ch.revenue, revenue_prior=ph.revenue,
        revenue_delta=ch.revenue - ph.revenue,
        revenue_pct=_safe_pct(ch.revenue, ph.revenue),

        gross_profit_curr=ch.gross_profit, gross_profit_prior=ph.gross_profit,
        gross_profit_delta=ch.gross_profit - ph.gross_profit,
        gross_profit_pct=_safe_pct(ch.gross_profit, ph.gross_profit),

        ebitda_curr=ch.ebitda, ebitda_prior=ph.ebitda,
        ebitda_delta=ch.ebitda - ph.ebitda,
        ebitda_pct=_safe_pct(ch.ebitda, ph.ebitda),

        net_income_curr=ch.net_income, net_income_prior=ph.net_income,
        net_income_delta=ch.net_income - ph.net_income,
        net_income_pct=_safe_pct(ch.net_income, ph.net_income),

        gross_margin_curr=ch.gross_margin,
        gross_margin_prior=ph.gross_margin,
        gross_margin_delta_pp=_delta(ch.gross_margin, ph.gross_margin),

        ebitda_margin_curr=ch.ebitda_margin,
        ebitda_margin_prior=ph.ebitda_margin,
        ebitda_margin_delta_pp=_delta(ch.ebitda_margin, ph.ebitda_margin),

        net_margin_curr=ch.net_margin,
        net_margin_prior=ph.net_margin,
        net_margin_delta_pp=_delta(ch.net_margin, ph.net_margin),
    )

    # ---- Balance sheet headline deltas
    bs_headline = YoYBSHeadline(
        total_assets_curr=current_bs.total_assets,
        total_assets_prior=prior_bs.total_assets,
        total_assets_delta=current_bs.total_assets - prior_bs.total_assets,
        total_assets_pct=_safe_pct(current_bs.total_assets, prior_bs.total_assets),

        total_liabilities_curr=current_bs.total_liabilities,
        total_liabilities_prior=prior_bs.total_liabilities,
        total_liabilities_delta=current_bs.total_liabilities - prior_bs.total_liabilities,
        total_liabilities_pct=_safe_pct(current_bs.total_liabilities, prior_bs.total_liabilities),

        equity_curr=current_bs.equity,
        equity_prior=prior_bs.equity,
        equity_delta=current_bs.equity - prior_bs.equity,
        equity_pct=_safe_pct(current_bs.equity, prior_bs.equity),

        working_capital_curr=current_bs.working_capital,
        working_capital_prior=prior_bs.working_capital,
        working_capital_delta=current_bs.working_capital - prior_bs.working_capital,

        current_ratio_curr=current_bs.current_ratio,
        current_ratio_prior=prior_bs.current_ratio,
        current_ratio_delta=_delta(current_bs.current_ratio, prior_bs.current_ratio),

        debt_to_equity_curr=current_bs.debt_to_equity,
        debt_to_equity_prior=prior_bs.debt_to_equity,
        debt_to_equity_delta=_delta(current_bs.debt_to_equity, prior_bs.debt_to_equity),
    )

    # ---- Cash flow headline deltas
    cash_headline = YoYCashHeadline(
        operating_cf_curr=current_cf.operating_cf,
        operating_cf_prior=prior_cf.operating_cf,
        operating_cf_delta=current_cf.operating_cf - prior_cf.operating_cf,
        operating_cf_pct=_safe_pct(current_cf.operating_cf, prior_cf.operating_cf),

        investing_cf_curr=current_cf.investing_cf,
        investing_cf_prior=prior_cf.investing_cf,
        investing_cf_delta=current_cf.investing_cf - prior_cf.investing_cf,

        financing_cf_curr=current_cf.financing_cf,
        financing_cf_prior=prior_cf.financing_cf,
        financing_cf_delta=current_cf.financing_cf - prior_cf.financing_cf,

        closing_cash_curr=current_cf.closing_cash_balance_sheet,
        closing_cash_prior=prior_cf.closing_cash_balance_sheet,
        closing_cash_delta=current_cf.closing_cash_balance_sheet - prior_cf.closing_cash_balance_sheet,
        closing_cash_pct=_safe_pct(
            current_cf.closing_cash_balance_sheet,
            prior_cf.closing_cash_balance_sheet,
        ),
    )

    # ---- KPI YoY (one row per current-year KPI that has a prior-year match)
    yoy_kpis: list[YoYKPI] = []
    prior_by_code = {k.code: k for k in prior_kpis.kpis}
    for kc in current_kpis.kpis:
        kp = prior_by_code.get(kc.code)
        if kp is None:
            continue
        delta = _delta(kc.value, kp.value)
        delta_pct = _safe_pct(kc.value or 0, kp.value or 0) if (kc.value is not None and kp.value is not None) else None
        direction = _DIRECTION.get(kc.code, "neutral")
        if direction == "higher_better":
            rag = _rag_higher_is_better(kc.value, kp.value)
        elif direction == "lower_better":
            rag = _rag_lower_is_better(kc.value, kp.value)
        else:
            rag = "neutral"
        yoy_kpis.append(YoYKPI(
            code=kc.code, label=kc.label, unit=kc.unit,
            value_curr=kc.value, value_prior=kp.value,
            delta=delta, delta_pct=delta_pct,
            direction=direction, rag=rag,
        ))

    # ---- Per-department deltas (matched by department name)
    dept_deltas: list[YoYDeptDelta] = []
    prior_dept = {d.department: d for d in prior_pl.departments}
    for dc in current_pl.departments:
        dp = prior_dept.get(dc.department)
        rev_curr, rev_prior = dc.revenue, (dp.revenue if dp else 0.0)
        contrib_curr, contrib_prior = dc.contribution, (dp.contribution if dp else 0.0)
        dept_deltas.append(YoYDeptDelta(
            department=dc.department,
            revenue_curr=rev_curr, revenue_prior=rev_prior,
            revenue_delta=rev_curr - rev_prior,
            revenue_pct=_safe_pct(rev_curr, rev_prior),
            contribution_curr=contrib_curr, contribution_prior=contrib_prior,
            contribution_delta=contrib_curr - contrib_prior,
        ))

    # ---- Per-line YoY (match by gl_code across BOTH TBs, all categories)
    by_code_curr = {a.gl_code: a for a in current_tb.accounts}
    by_code_prior = {a.gl_code: a for a in prior_tb.accounts}
    all_codes = sorted(set(by_code_curr) | set(by_code_prior))
    yoy_lines: list[YoYLine] = []
    new_count = 0
    discontinued_count = 0
    for code in all_codes:
        c = by_code_curr.get(code)
        p = by_code_prior.get(code)
        if c and p:
            yoy_lines.append(YoYLine(
                gl_code=code, name=c.name, category=c.category,
                department=c.department,
                current_amount=c.current_amount,
                prior_year_amount=p.current_amount,
                yoy_delta=c.current_amount - p.current_amount,
                yoy_pct=_safe_pct(c.current_amount, p.current_amount),
                status="match",
            ))
        elif c and not p:
            yoy_lines.append(YoYLine(
                gl_code=code, name=c.name, category=c.category,
                department=c.department,
                current_amount=c.current_amount,
                prior_year_amount=0.0,
                yoy_delta=c.current_amount,
                yoy_pct=None,
                status="new_in_current",
            ))
            new_count += 1
        elif p and not c:
            yoy_lines.append(YoYLine(
                gl_code=code, name=p.name, category=p.category,
                department=p.department,
                current_amount=0.0,
                prior_year_amount=p.current_amount,
                yoy_delta=-p.current_amount,
                yoy_pct=None,
                status="discontinued",
            ))
            discontinued_count += 1

    if new_count:
        warnings.append(f"{new_count} GL code(s) appear only in the current year.")
    if discontinued_count:
        warnings.append(f"{discontinued_count} GL code(s) appear only in the prior year.")

    return YoYResult(
        metadata_curr=current_tb.metadata.to_dict(),
        metadata_prior=prior_tb.metadata.to_dict(),
        headline=headline,
        bs_headline=bs_headline,
        cash_headline=cash_headline,
        kpis=yoy_kpis,
        departments=dept_deltas,
        lines=yoy_lines,
        warnings=warnings,
    )
