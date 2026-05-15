"""Day 13. Profit & loss aggregation.

Builds:
  - PLLine        a single P&L line (per account, with variance)
  - DeptPL        a department's P&L total + variance vs prior + vs budget
  - PLResult      headline P&L + per-department breakdown + per-line detail

Sign convention (from tb_schema):
  revenue:      positive = income earned
  direct_cost:  positive = cost
  opex:         positive = cost
  depreciation: positive = cost
  interest:     positive = cost
  tax:          positive = cost

Headline:
  revenue           = sum of revenue accounts
  direct_costs      = sum of direct_cost accounts
  gross_profit      = revenue - direct_costs
  overheads         = sum of opex
  ebitda            = gross_profit - overheads
  depreciation      = sum of depreciation
  ebit              = ebitda - depreciation
  interest          = sum of interest
  pbt               = ebit - interest
  tax               = sum of tax
  net_income        = pbt - tax

  gross_margin      = gross_profit / revenue
  ebitda_margin     = ebitda / revenue
  ebit_margin       = ebit / revenue
  net_margin        = net_income / revenue
"""
from __future__ import annotations

from dataclasses import dataclass, field

from tb_schema import PL_CATEGORIES, ParsedTB, TBAccount


def _safe_div(a: float, b: float) -> float | None:
    if b == 0:
        return None
    return a / b


@dataclass
class PLLine:
    gl_code: str
    name: str
    category: str
    department: str
    current_amount: float
    prior_month_amount: float
    budget_amount: float
    variance_pm: float
    variance_budget: float
    variance_pm_pct: float | None
    variance_budget_pct: float | None

    def to_dict(self) -> dict:
        return {
            "gl_code": self.gl_code,
            "name": self.name,
            "category": self.category,
            "department": self.department,
            "current_amount": self.current_amount,
            "prior_month_amount": self.prior_month_amount,
            "budget_amount": self.budget_amount,
            "variance_pm": self.variance_pm,
            "variance_budget": self.variance_budget,
            "variance_pm_pct": self.variance_pm_pct,
            "variance_budget_pct": self.variance_budget_pct,
        }


@dataclass
class DeptPL:
    department: str
    revenue: float
    direct_costs: float
    overheads: float
    contribution: float       # revenue - direct_costs - overheads
    revenue_pm: float
    overheads_pm: float
    contribution_pm: float
    revenue_budget: float
    overheads_budget: float
    contribution_budget: float
    contribution_margin: float | None      # contribution / revenue
    head_count_share: float | None = None   # filled by KPI module if available

    def to_dict(self) -> dict:
        return {
            "department": self.department,
            "revenue": self.revenue,
            "direct_costs": self.direct_costs,
            "overheads": self.overheads,
            "contribution": self.contribution,
            "revenue_pm": self.revenue_pm,
            "overheads_pm": self.overheads_pm,
            "contribution_pm": self.contribution_pm,
            "revenue_budget": self.revenue_budget,
            "overheads_budget": self.overheads_budget,
            "contribution_budget": self.contribution_budget,
            "contribution_margin": self.contribution_margin,
        }


@dataclass
class PLHeadline:
    revenue: float
    direct_costs: float
    gross_profit: float
    overheads: float
    ebitda: float
    depreciation: float
    ebit: float
    interest: float
    pbt: float
    tax: float
    net_income: float

    revenue_pm: float
    revenue_budget: float
    ebitda_pm: float
    ebitda_budget: float
    net_income_pm: float
    net_income_budget: float

    gross_margin: float | None
    ebitda_margin: float | None
    ebit_margin: float | None
    net_margin: float | None

    def to_dict(self) -> dict:
        return {
            "revenue": self.revenue,
            "direct_costs": self.direct_costs,
            "gross_profit": self.gross_profit,
            "overheads": self.overheads,
            "ebitda": self.ebitda,
            "depreciation": self.depreciation,
            "ebit": self.ebit,
            "interest": self.interest,
            "pbt": self.pbt,
            "tax": self.tax,
            "net_income": self.net_income,
            "revenue_pm": self.revenue_pm,
            "revenue_budget": self.revenue_budget,
            "ebitda_pm": self.ebitda_pm,
            "ebitda_budget": self.ebitda_budget,
            "net_income_pm": self.net_income_pm,
            "net_income_budget": self.net_income_budget,
            "gross_margin": self.gross_margin,
            "ebitda_margin": self.ebitda_margin,
            "ebit_margin": self.ebit_margin,
            "net_margin": self.net_margin,
        }


@dataclass
class PLResult:
    headline: PLHeadline
    departments: list[DeptPL]
    lines: list[PLLine]
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "headline": self.headline.to_dict(),
            "departments": [d.to_dict() for d in self.departments],
            "lines": [ln.to_dict() for ln in self.lines],
            "warnings": list(self.warnings),
        }


# ----------------------------------------------------------------------
# Compute
# ----------------------------------------------------------------------

def _sum(rows: list[TBAccount], attr: str = "current_amount") -> float:
    return float(sum(getattr(r, attr) for r in rows))


def _make_lines(rows: list[TBAccount]) -> list[PLLine]:
    out = []
    for r in rows:
        out.append(PLLine(
            gl_code=r.gl_code,
            name=r.name,
            category=r.category,
            department=r.department or "Unallocated",
            current_amount=r.current_amount,
            prior_month_amount=r.prior_month_amount,
            budget_amount=r.budget_amount,
            variance_pm=r.variance_pm,
            variance_budget=r.variance_budget,
            variance_pm_pct=r.variance_pm_pct,
            variance_budget_pct=r.variance_budget_pct,
        ))
    return out


def _dept_pl(department: str, all_rows: list[TBAccount]) -> DeptPL:
    sub = [r for r in all_rows if (r.department or "Unallocated") == department]
    rev = [r for r in sub if r.category == "revenue"]
    dc  = [r for r in sub if r.category == "direct_cost"]
    op  = [r for r in sub if r.category == "opex"]
    revenue       = _sum(rev)
    direct_costs  = _sum(dc)
    overheads     = _sum(op)
    contribution  = revenue - direct_costs - overheads
    revenue_pm    = _sum(rev, "prior_month_amount")
    overheads_pm  = _sum(op, "prior_month_amount") + _sum(dc, "prior_month_amount")
    contribution_pm = revenue_pm - overheads_pm
    revenue_budget = _sum(rev, "budget_amount")
    overheads_budget = _sum(op, "budget_amount") + _sum(dc, "budget_amount")
    contribution_budget = revenue_budget - overheads_budget
    cm = _safe_div(contribution, revenue)
    return DeptPL(
        department=department,
        revenue=revenue, direct_costs=direct_costs,
        overheads=overheads, contribution=contribution,
        revenue_pm=revenue_pm, overheads_pm=overheads_pm,
        contribution_pm=contribution_pm,
        revenue_budget=revenue_budget,
        overheads_budget=overheads_budget,
        contribution_budget=contribution_budget,
        contribution_margin=cm,
    )


def compute_pl(tb: ParsedTB) -> PLResult:
    pl_rows = tb.by_category(*PL_CATEGORIES)
    if not pl_rows:
        raise ValueError(
            "no P&L accounts found in trial balance; "
            "need at least one revenue / direct_cost / opex line."
        )

    revenue       = _sum([r for r in pl_rows if r.category == "revenue"])
    direct_costs  = _sum([r for r in pl_rows if r.category == "direct_cost"])
    overheads     = _sum([r for r in pl_rows if r.category == "opex"])
    depreciation  = _sum([r for r in pl_rows if r.category == "depreciation"])
    interest      = _sum([r for r in pl_rows if r.category == "interest"])
    tax           = _sum([r for r in pl_rows if r.category == "tax"])

    revenue_pm    = _sum([r for r in pl_rows if r.category == "revenue"], "prior_month_amount")
    revenue_bud   = _sum([r for r in pl_rows if r.category == "revenue"], "budget_amount")

    gross_profit  = revenue - direct_costs
    ebitda        = gross_profit - overheads
    ebit          = ebitda - depreciation
    pbt           = ebit - interest
    net_income    = pbt - tax

    # Prior + budget for ebitda + ni
    rev_pm  = revenue_pm
    rev_bud = revenue_bud
    dc_pm   = _sum([r for r in pl_rows if r.category == "direct_cost"], "prior_month_amount")
    dc_bud  = _sum([r for r in pl_rows if r.category == "direct_cost"], "budget_amount")
    op_pm   = _sum([r for r in pl_rows if r.category == "opex"], "prior_month_amount")
    op_bud  = _sum([r for r in pl_rows if r.category == "opex"], "budget_amount")
    dep_pm  = _sum([r for r in pl_rows if r.category == "depreciation"], "prior_month_amount")
    dep_bud = _sum([r for r in pl_rows if r.category == "depreciation"], "budget_amount")
    int_pm  = _sum([r for r in pl_rows if r.category == "interest"], "prior_month_amount")
    int_bud = _sum([r for r in pl_rows if r.category == "interest"], "budget_amount")
    tax_pm  = _sum([r for r in pl_rows if r.category == "tax"], "prior_month_amount")
    tax_bud = _sum([r for r in pl_rows if r.category == "tax"], "budget_amount")

    ebitda_pm    = (rev_pm - dc_pm) - op_pm
    ebitda_bud   = (rev_bud - dc_bud) - op_bud
    ni_pm        = ((rev_pm - dc_pm) - op_pm - dep_pm - int_pm) - tax_pm
    ni_bud       = ((rev_bud - dc_bud) - op_bud - dep_bud - int_bud) - tax_bud

    headline = PLHeadline(
        revenue=revenue, direct_costs=direct_costs, gross_profit=gross_profit,
        overheads=overheads, ebitda=ebitda, depreciation=depreciation,
        ebit=ebit, interest=interest, pbt=pbt, tax=tax, net_income=net_income,
        revenue_pm=revenue_pm, revenue_budget=revenue_bud,
        ebitda_pm=ebitda_pm, ebitda_budget=ebitda_bud,
        net_income_pm=ni_pm, net_income_budget=ni_bud,
        gross_margin=_safe_div(gross_profit, revenue),
        ebitda_margin=_safe_div(ebitda, revenue),
        ebit_margin=_safe_div(ebit, revenue),
        net_margin=_safe_div(net_income, revenue),
    )

    # Per-department (only departments with any P&L impact)
    deps = sorted({(r.department or "Unallocated") for r in pl_rows})
    deps = [d for d in deps if d]
    dept_pls = [_dept_pl(d, pl_rows) for d in deps]
    # Sort by revenue desc, putting Unallocated last
    dept_pls.sort(
        key=lambda d: (d.department == "Unallocated", -d.revenue),
    )

    return PLResult(
        headline=headline,
        departments=dept_pls,
        lines=_make_lines(pl_rows),
        warnings=[],
    )
