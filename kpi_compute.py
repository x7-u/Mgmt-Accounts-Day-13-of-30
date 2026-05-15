"""Day 13. KPI dashboard computation.

Combines the P&L + BS + CF results into a single dict of headline KPIs
for the dashboard sheet, each with a value, a comparison vs prior or
budget, and a RAG band where applicable.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from bs_compute import BSResult
from cf_compute import CFResult
from pl_compute import PLResult


def _safe_div(a: float, b: float) -> float | None:
    if b == 0:
        return None
    return a / b


def _pct_change(curr: float, prior: float) -> float | None:
    if prior == 0:
        return None
    return (curr - prior) / abs(prior)


@dataclass
class KPI:
    code: str
    label: str
    value: float | None
    unit: str                    # "currency" | "ratio" | "percent" | "days"
    comparator_label: str        # e.g. "vs prior month" or "vs budget"
    comparator_value: float | None
    delta: float | None
    delta_pct: float | None
    rag: str = "neutral"         # "good" | "amber" | "poor" | "neutral"

    def to_dict(self) -> dict:
        return {
            "code": self.code, "label": self.label, "value": self.value,
            "unit": self.unit, "comparator_label": self.comparator_label,
            "comparator_value": self.comparator_value,
            "delta": self.delta, "delta_pct": self.delta_pct, "rag": self.rag,
        }


@dataclass
class KPIResult:
    kpis: list[KPI] = field(default_factory=list)

    def by_code(self, code: str) -> KPI | None:
        for k in self.kpis:
            if k.code == code:
                return k
        return None

    def to_dict(self) -> dict:
        return {"kpis": [k.to_dict() for k in self.kpis]}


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


def compute_kpis(pl: PLResult, bs: BSResult, cf: CFResult) -> KPIResult:
    h = pl.headline
    out: list[KPI] = []

    # Revenue: vs prior + vs budget
    out.append(KPI(
        code="revenue", label="Revenue", value=h.revenue, unit="currency",
        comparator_label="vs prior month",
        comparator_value=h.revenue_pm,
        delta=h.revenue - h.revenue_pm,
        delta_pct=_pct_change(h.revenue, h.revenue_pm),
        rag=_rag_higher_is_better(h.revenue, h.revenue_pm),
    ))
    out.append(KPI(
        code="revenue_vs_budget", label="Revenue vs budget", value=h.revenue,
        unit="currency",
        comparator_label="vs budget",
        comparator_value=h.revenue_budget,
        delta=h.revenue - h.revenue_budget,
        delta_pct=_pct_change(h.revenue, h.revenue_budget),
        rag=_rag_higher_is_better(h.revenue, h.revenue_budget),
    ))

    out.append(KPI(
        code="ebitda", label="EBITDA", value=h.ebitda, unit="currency",
        comparator_label="vs prior month",
        comparator_value=h.ebitda_pm,
        delta=h.ebitda - h.ebitda_pm,
        delta_pct=_pct_change(h.ebitda, h.ebitda_pm),
        rag=_rag_higher_is_better(h.ebitda, h.ebitda_pm),
    ))
    out.append(KPI(
        code="net_income", label="Net income", value=h.net_income,
        unit="currency",
        comparator_label="vs prior month",
        comparator_value=h.net_income_pm,
        delta=h.net_income - h.net_income_pm,
        delta_pct=_pct_change(h.net_income, h.net_income_pm),
        rag=_rag_higher_is_better(h.net_income, h.net_income_pm),
    ))

    # Margins
    out.append(KPI(
        code="gross_margin", label="Gross margin", value=h.gross_margin,
        unit="percent",
        comparator_label="vs prior month",
        comparator_value=_safe_div(h.revenue_pm - (h.direct_costs - 0), h.revenue_pm),
        delta=None, delta_pct=None, rag="neutral",
    ))
    out.append(KPI(
        code="ebitda_margin", label="EBITDA margin", value=h.ebitda_margin,
        unit="percent",
        comparator_label="vs prior month",
        comparator_value=_safe_div(h.ebitda_pm, h.revenue_pm),
        delta=None, delta_pct=None,
        rag=_rag_higher_is_better(
            h.ebitda_margin, _safe_div(h.ebitda_pm, h.revenue_pm),
        ),
    ))
    out.append(KPI(
        code="net_margin", label="Net margin", value=h.net_margin,
        unit="percent",
        comparator_label="vs prior month",
        comparator_value=_safe_div(h.net_income_pm, h.revenue_pm),
        delta=None, delta_pct=None,
        rag=_rag_higher_is_better(
            h.net_margin, _safe_div(h.net_income_pm, h.revenue_pm),
        ),
    ))

    # Balance sheet KPIs
    out.append(KPI(
        code="working_capital", label="Working capital",
        value=bs.working_capital, unit="currency",
        comparator_label="vs prior month",
        comparator_value=bs.current_assets_pm - 0,
        delta=None, delta_pct=None, rag="neutral",
    ))
    out.append(KPI(
        code="current_ratio", label="Current ratio",
        value=bs.current_ratio, unit="ratio",
        comparator_label="target >= 1.5",
        comparator_value=1.5,
        delta=None, delta_pct=None,
        rag=_rag_higher_is_better(bs.current_ratio, 1.5),
    ))
    out.append(KPI(
        code="debt_to_equity", label="Debt to equity",
        value=bs.debt_to_equity, unit="ratio",
        comparator_label="target <= 1.0",
        comparator_value=1.0,
        delta=None, delta_pct=None,
        rag=_rag_lower_is_better(bs.debt_to_equity, 1.0),
    ))

    # Cash KPIs
    out.append(KPI(
        code="operating_cf", label="Operating cash flow",
        value=cf.operating_cf, unit="currency",
        comparator_label="vs net income",
        comparator_value=h.net_income,
        delta=cf.operating_cf - h.net_income,
        delta_pct=_safe_div(cf.operating_cf - h.net_income, abs(h.net_income) if h.net_income else 1),
        rag=_rag_higher_is_better(cf.operating_cf, h.net_income),
    ))
    out.append(KPI(
        code="ending_cash", label="Cash on hand",
        value=cf.closing_cash_balance_sheet, unit="currency",
        comparator_label="vs opening",
        comparator_value=cf.opening_cash,
        delta=cf.closing_cash_balance_sheet - cf.opening_cash,
        delta_pct=_pct_change(cf.closing_cash_balance_sheet, cf.opening_cash),
        rag=_rag_higher_is_better(cf.closing_cash_balance_sheet, cf.opening_cash),
    ))

    # Cash runway: ending cash / monthly opex (negative monthly burn)
    monthly_burn = max(0.0, h.overheads + h.depreciation + h.direct_costs - h.revenue)
    runway_months = (
        cf.closing_cash_balance_sheet / monthly_burn
        if monthly_burn > 0 else None
    )
    out.append(KPI(
        code="cash_runway", label="Cash runway (months)",
        value=runway_months, unit="ratio",
        comparator_label="target >= 6",
        comparator_value=6.0,
        delta=None, delta_pct=None,
        rag=_rag_higher_is_better(runway_months, 6.0)
            if runway_months is not None else "good",
    ))

    return KPIResult(kpis=out)
