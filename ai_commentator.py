"""Day 13. CFO commentary on the management accounts.

We send DeepSeek V4 a pre-summarised digest:
  - Period + company metadata
  - Headline P&L (revenue, EBITDA, net income, all with prior + budget)
  - Top 3 departments by contribution
  - Balance sheet headlines + balance check status
  - Cash flow summary
  - Top 5 variance lines (current vs prior)

The model returns a structured CFO narrative: headline, executive
summary, three drivers (positive + negative + outlook), and three
recommended controller actions. Cost target ~$0.0002 per call.
JSON mode, max 1000 tokens.

The fallback is a real readout-aware writer composed from the same
digest dict, so the UI never crashes when the key is missing and the
test suite runs offline.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass

from bs_compute import BSResult
from cf_compute import CFResult
from kpi_compute import KPIResult
from pl_compute import PLResult
from tb_schema import ParsedTB

from shared.deepseek_client import CallResult, ask_deepseek_json_with_stats

log = logging.getLogger(__name__)


_SYSTEM = (
    "You are a chief financial officer drafting the narrative section "
    "of the monthly management accounts for the executive committee. "
    "The user provides a pre-summarised digest: headline P&L with "
    "prior-month and budget comparators, top-contributing departments, "
    "balance sheet position, cash flow, and the largest variance "
    "lines. Your job is to translate the numbers into a sober, "
    "specific commentary in the voice of a real CFO writing to the "
    "board.\n\n"

    "Return a single JSON object with this schema:\n"
    "{\n"
    "  \"headline\": string, ONE sentence stating the most material "
    "movement of the month. Cite at least one specific currency "
    "figure or percentage.\n"
    "  \"executive_summary\": string, 3 to 4 sentences summarising "
    "the period in CFO voice. Open with the headline number, then "
    "explain the principal drivers, then close with cash position.\n"
    "  \"positive_drivers\": list of 2 to 3 short strings, each one "
    "specific positive movement (line, department, KPI).\n"
    "  \"negative_drivers\": list of 2 to 3 short strings, each one "
    "specific negative movement.\n"
    "  \"forward_view\": string, ONE sentence on what the controller "
    "or CFO should watch over the next month.\n"
    "  \"actions\": list of 3 short strings, each one a concrete "
    "controller-grade action (no fluff, no consultancy speak).\n"
    "}\n\n"

    "Rules:\n"
    "- Cite figures with their currency code and round to the nearest "
    "thousand for material lines, the nearest hundred for variance.\n"
    "- Use 'we' and 'our' (CFO voice).\n"
    "- Do NOT invent figures; restate only what the user provided.\n"
    "- Do NOT recommend buy / sell decisions on individual securities.\n"
    "- Acknowledge the cash reconciliation if the digest reports a "
    "non-zero diff.\n"
    "- Keep each list item under 25 words; keep each action under 12 "
    "words."
)


_CCY = {"USD": "$", "GBP": "GBP ", "EUR": "EUR "}


def _money(currency: str, x: float | None) -> str:
    if x is None:
        return "n/a"
    sym = _CCY.get(currency, "")
    sign = "-" if x < 0 else ""
    return f"{sign}{sym}{abs(x):,.0f}"


def _pct(x: float | None, dp: int = 1) -> str:
    if x is None:
        return "n/a"
    return f"{x*100:.{dp}f}%"


@dataclass
class CFOCommentary:
    headline: str
    executive_summary: str
    positive_drivers: list[str]
    negative_drivers: list[str]
    forward_view: str
    actions: list[str]
    call: CallResult
    source: str = "deepseek"

    def to_dict(self) -> dict:
        return {
            "headline": self.headline,
            "executive_summary": self.executive_summary,
            "positive_drivers": list(self.positive_drivers),
            "negative_drivers": list(self.negative_drivers),
            "forward_view": self.forward_view,
            "actions": list(self.actions),
            "source": self.source,
            "cost_usd": self.call.cost_usd,
            "model": self.call.model,
            "latency_ms": self.call.latency_ms,
            "input_tokens": self.call.input_tokens,
            "output_tokens": self.call.output_tokens,
        }


# ----------------------------------------------------------------------
# Digest builder
# ----------------------------------------------------------------------

def _top_variance_lines(pl: PLResult, n: int = 5) -> list[dict]:
    out = []
    for ln in pl.lines:
        out.append({
            "name": ln.name,
            "department": ln.department,
            "category": ln.category,
            "current": ln.current_amount,
            "prior_month": ln.prior_month_amount,
            "variance_pm": ln.variance_pm,
        })
    out.sort(key=lambda r: abs(r["variance_pm"]), reverse=True)
    return out[:n]


def _build_prompt(
    tb: ParsedTB, pl: PLResult, bs: BSResult, cf: CFResult, kpis: KPIResult,
) -> str:
    ccy = tb.metadata.currency
    h = pl.headline
    lines: list[str] = []
    lines.append(f"Company: {tb.metadata.company}")
    lines.append(f"Period: {tb.metadata.period_label or tb.metadata.period}")
    lines.append(f"Currency: {ccy}")
    lines.append(f"Fiscal year: {tb.metadata.fiscal_year}")
    lines.append("")
    lines.append("Headline P&L (current | prior month | budget):")
    lines.append(
        f"  revenue|{_money(ccy, h.revenue)}|{_money(ccy, h.revenue_pm)}|"
        f"{_money(ccy, h.revenue_budget)}"
    )
    lines.append(f"  direct_costs|{_money(ccy, h.direct_costs)}")
    lines.append(f"  gross_profit|{_money(ccy, h.gross_profit)} ({_pct(h.gross_margin)})")
    lines.append(f"  overheads|{_money(ccy, h.overheads)}")
    lines.append(
        f"  ebitda|{_money(ccy, h.ebitda)}|{_money(ccy, h.ebitda_pm)}|"
        f"{_money(ccy, h.ebitda_budget)} ({_pct(h.ebitda_margin)} margin)"
    )
    lines.append(f"  depreciation|{_money(ccy, h.depreciation)}")
    lines.append(f"  ebit|{_money(ccy, h.ebit)} ({_pct(h.ebit_margin)})")
    lines.append(f"  interest|{_money(ccy, h.interest)}")
    lines.append(f"  tax|{_money(ccy, h.tax)}")
    lines.append(
        f"  net_income|{_money(ccy, h.net_income)}|{_money(ccy, h.net_income_pm)}|"
        f"{_money(ccy, h.net_income_budget)} ({_pct(h.net_margin)} margin)"
    )
    lines.append("")
    lines.append("Departments (department|revenue|contribution|contribution_margin):")
    for d in pl.departments[:5]:
        lines.append(
            f"  {d.department}|{_money(ccy, d.revenue)}|"
            f"{_money(ccy, d.contribution)}|{_pct(d.contribution_margin)}"
        )
    lines.append("")
    lines.append("Balance sheet (current | prior):")
    lines.append(
        f"  total_assets|{_money(ccy, bs.total_assets)}|"
        f"{_money(ccy, bs.total_assets_pm)}"
    )
    lines.append(
        f"  total_liabilities|{_money(ccy, bs.total_liabilities)}|"
        f"{_money(ccy, bs.total_liabilities_pm)}"
    )
    lines.append(
        f"  equity|{_money(ccy, bs.equity)}|{_money(ccy, bs.equity_pm)}"
    )
    lines.append(
        f"  working_capital|{_money(ccy, bs.working_capital)} | "
        f"current_ratio|{bs.current_ratio:.2f}" if bs.current_ratio is not None
        else f"  working_capital|{_money(ccy, bs.working_capital)}"
    )
    lines.append(f"  balance_check|{'PASS' if bs.is_balanced else 'FAIL'}")
    lines.append("")
    lines.append("Cash flow:")
    lines.append(f"  operating_cf|{_money(ccy, cf.operating_cf)}")
    lines.append(f"  investing_cf|{_money(ccy, cf.investing_cf)}")
    lines.append(f"  financing_cf|{_money(ccy, cf.financing_cf)}")
    lines.append(f"  net_change_in_cash|{_money(ccy, cf.net_change_in_cash)}")
    lines.append(f"  ending_cash|{_money(ccy, cf.closing_cash_balance_sheet)}")
    if abs(cf.cash_reconciliation_diff) > 1.0:
        lines.append(
            f"  reconciliation_diff|{_money(ccy, cf.cash_reconciliation_diff)} "
            f"(needs investigation)"
        )
    lines.append("")
    lines.append("Top variance lines (vs prior month):")
    for v in _top_variance_lines(pl, n=5):
        lines.append(
            f"  {v['name']} ({v['department']}, {v['category']})|"
            f"current {_money(ccy, v['current'])}|"
            f"prior {_money(ccy, v['prior_month'])}|"
            f"delta {_money(ccy, v['variance_pm'])}"
        )
    lines.append("")
    lines.append(
        "Write the JSON object as specified. Keep the headline tight and "
        "specific. Use CFO voice. Do not recommend individual securities."
    )
    return "\n".join(lines)


# ----------------------------------------------------------------------
# Fallback writer
# ----------------------------------------------------------------------

def fallback_commentary(
    tb: ParsedTB, pl: PLResult, bs: BSResult, cf: CFResult, kpis: KPIResult,
) -> dict:
    ccy = tb.metadata.currency
    h = pl.headline
    period = tb.metadata.period_label or tb.metadata.period

    rev_delta = h.revenue - h.revenue_pm
    rev_pct = (rev_delta / abs(h.revenue_pm)) if h.revenue_pm else None
    ebitda_delta = h.ebitda - h.ebitda_pm
    ni_vs_bud = h.net_income - h.net_income_budget

    if rev_delta >= 0:
        head = (
            f"Revenue grew to {_money(ccy, h.revenue)} in {period}, up "
            f"{_money(ccy, abs(rev_delta))} ({_pct(rev_pct)}) on the prior month."
        )
    else:
        head = (
            f"Revenue softened to {_money(ccy, h.revenue)} in {period}, "
            f"down {_money(ccy, abs(rev_delta))} ({_pct(rev_pct)}) on the "
            f"prior month."
        )

    summary = (
        f"We closed {period} on revenue of {_money(ccy, h.revenue)} and "
        f"EBITDA of {_money(ccy, h.ebitda)} ({_pct(h.ebitda_margin)} margin). "
        f"Net income came in at {_money(ccy, h.net_income)}, "
        f"{_money(ccy, abs(ni_vs_bud))} {'ahead of' if ni_vs_bud >= 0 else 'behind'} "
        f"budget. Cash on hand at month end was "
        f"{_money(ccy, cf.closing_cash_balance_sheet)} after an operating "
        f"cash inflow of {_money(ccy, cf.operating_cf)}."
    )

    # Top 2 contributing departments
    top_depts = sorted(pl.departments, key=lambda d: -d.contribution)
    pos = []
    if top_depts:
        d = top_depts[0]
        pos.append(
            f"{d.department} contributed {_money(ccy, d.contribution)} "
            f"on revenue of {_money(ccy, d.revenue)}."
        )
    if rev_delta >= 0 and h.revenue_pm > 0:
        pos.append(
            f"Revenue ahead of prior month by {_pct(rev_pct)}, "
            f"adding {_money(ccy, rev_delta)}."
        )
    else:
        pos.append(
            f"Gross margin held at {_pct(h.gross_margin)} despite "
            f"{_money(ccy, h.direct_costs)} of direct cost."
        )
    if cf.operating_cf >= h.net_income:
        pos.append(
            f"Operating cash flow {_money(ccy, cf.operating_cf)} "
            f"covered net income of {_money(ccy, h.net_income)}."
        )

    # Top 2 negative
    neg = []
    if rev_delta < 0:
        neg.append(
            f"Revenue down {_money(ccy, abs(rev_delta))} on prior month."
        )
    if ebitda_delta < 0:
        neg.append(
            f"EBITDA fell {_money(ccy, abs(ebitda_delta))} versus prior month."
        )
    if not bs.is_balanced:
        neg.append(
            f"Balance sheet does not reconcile; diff "
            f"{_money(ccy, bs.balance_diff)} requires investigation."
        )
    if abs(cf.cash_reconciliation_diff) > 1.0:
        neg.append(
            f"Cash reconciliation diff of {_money(ccy, cf.cash_reconciliation_diff)}; "
            f"derived ending cash differs from BS cash balance."
        )
    if h.overheads > h.gross_profit:
        neg.append(
            f"Overheads of {_money(ccy, h.overheads)} exceeded gross profit "
            f"of {_money(ccy, h.gross_profit)}; EBITDA negative."
        )
    if not neg:
        neg.append(
            f"No material adverse items beyond budget variance "
            f"of {_money(ccy, abs(ni_vs_bud))} on net income."
        )

    forward = (
        "Watch the cash position next month; runway based on current burn "
        "is "
        + (
            f"{kpis.by_code('cash_runway').value:.1f} months."
            if kpis.by_code("cash_runway") and kpis.by_code("cash_runway").value
            else "above the 6-month target."
        )
    )

    actions = [
        "Reconcile cash to GL by end of week 1.",
        "Review top 5 variance lines with cost-centre owners.",
        "Confirm next-month forecast against this position.",
    ]
    if not bs.is_balanced:
        actions.insert(0, "Investigate balance sheet break before close.")
    if rev_delta < 0:
        actions.insert(0, "Open call with sales on revenue softening.")

    return {
        "headline": head,
        "executive_summary": summary,
        "positive_drivers": pos[:3],
        "negative_drivers": neg[:3],
        "forward_view": forward,
        "actions": actions[:3],
        "source": "fallback",
        "cost_usd": 0.0,
        "model": "deterministic",
        "latency_ms": 0,
        "input_tokens": 0,
        "output_tokens": 0,
    }


# ----------------------------------------------------------------------
# Live caller
# ----------------------------------------------------------------------

def fetch_commentary(
    tb: ParsedTB, pl: PLResult, bs: BSResult, cf: CFResult, kpis: KPIResult,
    *,
    max_tokens: int = 1000,
) -> CFOCommentary:
    """Call DeepSeek with the digest. Raises on API failure."""
    prompt = _build_prompt(tb, pl, bs, cf, kpis)
    parsed, call = ask_deepseek_json_with_stats(
        prompt, system=_SYSTEM, max_tokens=max_tokens,
    )
    return CFOCommentary(
        headline=str(parsed.get("headline", "")).strip(),
        executive_summary=str(parsed.get("executive_summary", "")).strip(),
        positive_drivers=[str(x).strip() for x in (parsed.get("positive_drivers") or [])][:5],
        negative_drivers=[str(x).strip() for x in (parsed.get("negative_drivers") or [])][:5],
        forward_view=str(parsed.get("forward_view", "")).strip(),
        actions=[str(x).strip() for x in (parsed.get("actions") or [])][:5],
        call=call,
    )


# ----------------------------------------------------------------------
# Year-over-year commentary
# ----------------------------------------------------------------------

_SYSTEM_YOY = (
    "You are a chief financial officer drafting the year-over-year "
    "narrative section of the management accounts. The user provides a "
    "pre-summarised YoY digest: revenue / EBITDA / net income with "
    "current and prior year figures, margin movement in percentage "
    "points, balance sheet evolution, cash position movement, and per-"
    "department revenue trajectory. Your job is to translate the YoY "
    "movements into a sober, specific narrative in CFO voice.\n\n"

    "Return a single JSON object:\n"
    "{\n"
    "  \"headline\": string, ONE sentence stating the most material YoY "
    "movement. Cite a specific currency figure or percent.\n"
    "  \"executive_summary\": string, 3 to 4 sentences summarising the "
    "year's trajectory. Open with the headline number, explain the "
    "principal drivers of growth or decline, close with the cash and "
    "balance-sheet position vs prior year.\n"
    "  \"trajectory_notes\": list of 3 short strings, each one specific "
    "movement in revenue / margin / cash / balance sheet across the "
    "two years.\n"
    "  \"watch_points\": list of 2 to 3 short strings, each one a YoY "
    "trend that needs continued attention next year.\n"
    "  \"actions\": list of 3 short strings, controller-grade actions "
    "for the year ahead.\n"
    "}\n\n"

    "Rules:\n"
    "- Cite figures with currency code, round monetary lines to the "
    "nearest thousand, percent lines to one decimal place.\n"
    "- Use 'we' and 'our' (CFO voice).\n"
    "- Do NOT invent figures; restate only what the user provided.\n"
    "- Keep each list item under 25 words; each action under 12 words."
)


@dataclass
class YoYCommentary:
    headline: str
    executive_summary: str
    trajectory_notes: list[str]
    watch_points: list[str]
    actions: list[str]
    call: CallResult
    source: str = "deepseek"

    def to_dict(self) -> dict:
        return {
            "headline": self.headline,
            "executive_summary": self.executive_summary,
            "trajectory_notes": list(self.trajectory_notes),
            "watch_points": list(self.watch_points),
            "actions": list(self.actions),
            "source": self.source,
            "cost_usd": self.call.cost_usd,
            "model": self.call.model,
            "latency_ms": self.call.latency_ms,
            "input_tokens": self.call.input_tokens,
            "output_tokens": self.call.output_tokens,
        }


def _build_yoy_prompt(yoy_dict: dict) -> str:
    md_c = yoy_dict["metadata_curr"]
    md_p = yoy_dict["metadata_prior"]
    h = yoy_dict["headline"]
    bsh = yoy_dict["bs_headline"]
    cash = yoy_dict["cash_headline"]
    ccy = md_c.get("currency", "GBP")

    lines: list[str] = []
    lines.append(f"Company: {md_c.get('company', '')}")
    lines.append(f"Currency: {ccy}")
    lines.append(f"Current period: {md_c.get('period_label') or md_c.get('period')}")
    lines.append(f"Prior year period: {md_p.get('period_label') or md_p.get('period')}")
    lines.append("")
    lines.append("Headline P&L (current | prior | delta | %):")
    lines.append(
        f"  revenue|{_money(ccy, h['revenue_curr'])}|{_money(ccy, h['revenue_prior'])}|"
        f"{_money(ccy, h['revenue_delta'])}|{_pct(h['revenue_pct'])}"
    )
    lines.append(
        f"  gross_profit|{_money(ccy, h['gross_profit_curr'])}|{_money(ccy, h['gross_profit_prior'])}|"
        f"{_money(ccy, h['gross_profit_delta'])}|{_pct(h['gross_profit_pct'])}"
    )
    lines.append(
        f"  ebitda|{_money(ccy, h['ebitda_curr'])}|{_money(ccy, h['ebitda_prior'])}|"
        f"{_money(ccy, h['ebitda_delta'])}|{_pct(h['ebitda_pct'])}"
    )
    lines.append(
        f"  net_income|{_money(ccy, h['net_income_curr'])}|{_money(ccy, h['net_income_prior'])}|"
        f"{_money(ccy, h['net_income_delta'])}|{_pct(h['net_income_pct'])}"
    )
    lines.append("")
    lines.append("Margins (current vs prior, pp delta):")
    lines.append(
        f"  gross_margin|{_pct(h['gross_margin_curr'])}|{_pct(h['gross_margin_prior'])}|"
        f"{_pct(h['gross_margin_delta_pp'])} pp"
    )
    lines.append(
        f"  ebitda_margin|{_pct(h['ebitda_margin_curr'])}|{_pct(h['ebitda_margin_prior'])}|"
        f"{_pct(h['ebitda_margin_delta_pp'])} pp"
    )
    lines.append(
        f"  net_margin|{_pct(h['net_margin_curr'])}|{_pct(h['net_margin_prior'])}|"
        f"{_pct(h['net_margin_delta_pp'])} pp"
    )
    lines.append("")
    lines.append("Balance sheet (current | prior | delta):")
    lines.append(
        f"  total_assets|{_money(ccy, bsh['total_assets_curr'])}|"
        f"{_money(ccy, bsh['total_assets_prior'])}|"
        f"{_money(ccy, bsh['total_assets_delta'])}"
    )
    lines.append(
        f"  equity|{_money(ccy, bsh['equity_curr'])}|"
        f"{_money(ccy, bsh['equity_prior'])}|"
        f"{_money(ccy, bsh['equity_delta'])}"
    )
    lines.append(
        f"  working_capital|{_money(ccy, bsh['working_capital_curr'])}|"
        f"{_money(ccy, bsh['working_capital_prior'])}|"
        f"{_money(ccy, bsh['working_capital_delta'])}"
    )
    lines.append("")
    lines.append("Cash flow (current | prior | delta):")
    lines.append(
        f"  operating_cf|{_money(ccy, cash['operating_cf_curr'])}|"
        f"{_money(ccy, cash['operating_cf_prior'])}|"
        f"{_money(ccy, cash['operating_cf_delta'])}"
    )
    lines.append(
        f"  closing_cash|{_money(ccy, cash['closing_cash_curr'])}|"
        f"{_money(ccy, cash['closing_cash_prior'])}|"
        f"{_money(ccy, cash['closing_cash_delta'])}"
    )
    lines.append("")
    lines.append("Top 5 departments by current-year revenue (current | prior | delta):")
    deps = sorted(yoy_dict.get("departments", []),
                  key=lambda d: -(d.get("revenue_curr") or 0))[:5]
    for d in deps:
        lines.append(
            f"  {d['department']}|{_money(ccy, d['revenue_curr'])}|"
            f"{_money(ccy, d['revenue_prior'])}|"
            f"{_money(ccy, d['revenue_delta'])}"
        )
    lines.append("")
    if yoy_dict.get("warnings"):
        lines.append("Warnings flagged by the comparator:")
        for w in yoy_dict["warnings"]:
            lines.append(f"  - {w}")
        lines.append("")
    lines.append(
        "Write the JSON object as specified. Keep the headline tight and "
        "specific. Use CFO voice. Restate only the figures provided."
    )
    return "\n".join(lines)


def fallback_yoy_commentary(yoy_dict: dict) -> dict:
    md_c = yoy_dict["metadata_curr"]
    md_p = yoy_dict["metadata_prior"]
    h = yoy_dict["headline"]
    bsh = yoy_dict["bs_headline"]
    cash = yoy_dict["cash_headline"]
    ccy = md_c.get("currency", "GBP")

    period_c = md_c.get("period_label") or md_c.get("period") or "current period"
    period_p = md_p.get("period_label") or md_p.get("period") or "prior period"

    rev_delta = h["revenue_delta"]
    rev_pct = h["revenue_pct"]
    if rev_delta >= 0:
        head = (
            f"Revenue grew {_money(ccy, abs(rev_delta))} ({_pct(rev_pct)}) "
            f"to {_money(ccy, h['revenue_curr'])} from {period_p} to {period_c}."
        )
    else:
        head = (
            f"Revenue contracted {_money(ccy, abs(rev_delta))} "
            f"({_pct(rev_pct)}) to {_money(ccy, h['revenue_curr'])} "
            f"from {period_p} to {period_c}."
        )

    summary = (
        f"Comparing {period_c} to {period_p}: revenue moved from "
        f"{_money(ccy, h['revenue_prior'])} to {_money(ccy, h['revenue_curr'])} "
        f"({_pct(rev_pct)}), EBITDA from {_money(ccy, h['ebitda_prior'])} "
        f"to {_money(ccy, h['ebitda_curr'])}, and net income from "
        f"{_money(ccy, h['net_income_prior'])} to "
        f"{_money(ccy, h['net_income_curr'])}. Cash on hand at year end "
        f"sits at {_money(ccy, cash['closing_cash_curr'])} versus "
        f"{_money(ccy, cash['closing_cash_prior'])} a year ago, a "
        f"{_money(ccy, cash['closing_cash_delta'])} movement."
    )

    notes = []
    if h.get("ebitda_margin_delta_pp") is not None:
        delta_pp = h["ebitda_margin_delta_pp"] * 100
        notes.append(
            f"EBITDA margin moved {delta_pp:+.1f} pp to "
            f"{_pct(h['ebitda_margin_curr'])}."
        )
    if h.get("gross_margin_delta_pp") is not None:
        delta_pp = h["gross_margin_delta_pp"] * 100
        notes.append(
            f"Gross margin moved {delta_pp:+.1f} pp to "
            f"{_pct(h['gross_margin_curr'])}."
        )
    notes.append(
        f"Total assets {_money(ccy, bsh['total_assets_curr'])} vs "
        f"{_money(ccy, bsh['total_assets_prior'])} prior year "
        f"({_pct(bsh['total_assets_pct'])})."
    )

    watches = []
    if rev_delta < 0:
        watches.append(
            f"Revenue decline of {_money(ccy, abs(rev_delta))}; investigate "
            f"customer churn and pricing."
        )
    if h["ebitda_delta"] < 0:
        watches.append(
            f"EBITDA fell {_money(ccy, abs(h['ebitda_delta']))} year on year; "
            f"cost discipline."
        )
    if cash["closing_cash_delta"] < 0:
        watches.append(
            f"Cash on hand down {_money(ccy, abs(cash['closing_cash_delta']))} "
            f"year on year; runway and working-capital discipline."
        )
    if not watches:
        watches.append(
            "Maintain margin discipline and revenue trajectory through next year."
        )

    actions = [
        "Build the prior-year baseline into next month's pack automatically.",
        "Review segments where YoY revenue under-performed.",
        "Set FY targets on EBITDA margin and cash conversion.",
    ]

    return {
        "headline": head,
        "executive_summary": summary,
        "trajectory_notes": notes[:3],
        "watch_points": watches[:3],
        "actions": actions[:3],
        "source": "fallback",
        "cost_usd": 0.0,
        "model": "deterministic",
        "latency_ms": 0,
        "input_tokens": 0,
        "output_tokens": 0,
    }


def fetch_yoy_commentary(yoy_dict: dict, *, max_tokens: int = 1000) -> YoYCommentary:
    prompt = _build_yoy_prompt(yoy_dict)
    parsed, call = ask_deepseek_json_with_stats(
        prompt, system=_SYSTEM_YOY, max_tokens=max_tokens,
    )
    return YoYCommentary(
        headline=str(parsed.get("headline", "")).strip(),
        executive_summary=str(parsed.get("executive_summary", "")).strip(),
        trajectory_notes=[str(x).strip() for x in (parsed.get("trajectory_notes") or [])][:5],
        watch_points=[str(x).strip() for x in (parsed.get("watch_points") or [])][:5],
        actions=[str(x).strip() for x in (parsed.get("actions") or [])][:5],
        call=call,
    )
