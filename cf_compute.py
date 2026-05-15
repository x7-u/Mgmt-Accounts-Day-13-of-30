"""Day 13. Cash flow statement (indirect method).

Operating cash flow:
  net income
  + depreciation (non-cash)
  + interest (added back; treated as financing in the indirect statement)
  + tax (added back; deducted at end as cash tax paid)
  + decrease in receivables       (= -delta in CA except cash)
  + decrease in inventory
  + increase in payables
  - cash interest paid (~= interest)
  - cash tax paid     (~= tax)

Investing cash flow:
  - delta in non-current assets, gross (capex proxy)
  + delta in (non-current asset disposals, if tagged)

Financing cash flow:
  + delta in non-current liabilities (debt drawn / repaid)
  + delta in equity contributions    (issuance / buyback)
  - dividends (if tagged)

Net change in cash = operating + investing + financing
Ending cash       = opening cash + net change in cash

We treat "cash" as any current_asset whose name or notes contains 'cash'.
The indirect method is approximate from a single TB snapshot + prior-month
balances; this is faithful to how a controller would reconcile a monthly
pack from a TB rather than a full general ledger transaction stream.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from bs_compute import BSResult
from pl_compute import PLResult
from tb_schema import ParsedTB, TBAccount


def _matches(account: TBAccount, *keywords: str) -> bool:
    n = (account.name + " " + account.notes).lower()
    return any(k in n for k in keywords)


def _sum_delta(accounts: list[TBAccount]) -> float:
    """Sum (current - prior) for the given accounts."""
    return float(sum(a.current_amount - a.prior_month_amount for a in accounts))


@dataclass
class CFLine:
    label: str
    amount: float
    section: str         # operating | investing | financing | summary

    def to_dict(self) -> dict:
        return {"label": self.label, "amount": self.amount, "section": self.section}


@dataclass
class CFResult:
    net_income: float
    depreciation_addback: float
    interest_addback: float
    tax_addback: float
    delta_receivables: float
    delta_inventory: float
    delta_payables: float
    delta_other_wc: float
    interest_paid: float
    tax_paid: float
    operating_cf: float

    capex: float
    investing_other: float
    investing_cf: float

    delta_debt: float
    delta_equity_capital: float
    dividends: float
    financing_cf: float

    net_change_in_cash: float
    opening_cash: float
    ending_cash: float
    closing_cash_balance_sheet: float
    cash_reconciliation_diff: float

    lines: list[CFLine] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        d = {k: getattr(self, k) for k in [
            "net_income", "depreciation_addback", "interest_addback",
            "tax_addback", "delta_receivables", "delta_inventory",
            "delta_payables", "delta_other_wc", "interest_paid",
            "tax_paid", "operating_cf", "capex", "investing_other",
            "investing_cf", "delta_debt", "delta_equity_capital",
            "dividends", "financing_cf", "net_change_in_cash",
            "opening_cash", "ending_cash", "closing_cash_balance_sheet",
            "cash_reconciliation_diff",
        ]}
        d["lines"] = [ln.to_dict() for ln in self.lines]
        d["warnings"] = list(self.warnings)
        return d


def compute_cf(tb: ParsedTB, pl: PLResult, bs: BSResult) -> CFResult:
    accounts = tb.accounts

    # Cash + non-cash splits on current assets
    cash_accs = [a for a in accounts
                 if a.category == "current_asset" and _matches(a, "cash")]
    receivable_accs = [a for a in accounts
                       if a.category == "current_asset"
                       and _matches(a, "receivable", "debtor", "ar ")]
    inventory_accs = [a for a in accounts
                      if a.category == "current_asset"
                      and _matches(a, "inventory", "stock")]
    other_ca_accs = [a for a in accounts
                     if a.category == "current_asset"
                     and a not in cash_accs
                     and a not in receivable_accs
                     and a not in inventory_accs]
    payable_accs = [a for a in accounts
                    if a.category == "current_liability"
                    and _matches(a, "payable", "creditor", "ap ", "accrual")]
    other_cl_accs = [a for a in accounts
                     if a.category == "current_liability"
                     and a not in payable_accs]

    # Operating
    delta_receivables = _sum_delta(receivable_accs)
    delta_inventory   = _sum_delta(inventory_accs)
    delta_payables    = _sum_delta(payable_accs)
    delta_other_wc    = _sum_delta(other_ca_accs) - _sum_delta(other_cl_accs)

    operating_cf = (
        pl.headline.net_income
        + pl.headline.depreciation
        + pl.headline.interest
        + pl.headline.tax
        - delta_receivables
        - delta_inventory
        + delta_payables
        - delta_other_wc
        - pl.headline.interest      # actual interest paid
        - pl.headline.tax           # actual tax paid
    )

    # Investing: delta in non-current assets (gross). Negative delta = sale.
    nca_accs = [a for a in accounts if a.category == "non_current_asset"]
    capex = _sum_delta(nca_accs) + pl.headline.depreciation
    investing_cf = -capex

    # Financing: delta in long-term debt + equity (excluding retained earnings)
    debt_accs = [a for a in accounts if a.category == "non_current_liability"]
    eq_accs = [a for a in accounts if a.category == "equity"
               and not _matches(a, "retained", "reserve")]
    div_accs = [a for a in accounts if a.category == "equity"
                and _matches(a, "dividend")]
    delta_debt = _sum_delta(debt_accs)
    delta_eq_capital = _sum_delta(eq_accs)
    dividends = _sum_delta(div_accs)
    financing_cf = delta_debt + delta_eq_capital - dividends

    net_change = operating_cf + investing_cf + financing_cf

    # Cash recon: opening cash from metadata, BS closing cash from current assets
    opening_cash = tb.metadata.opening_cash
    ending_cash = opening_cash + net_change
    bs_cash = float(sum(a.current_amount for a in cash_accs))
    recon_diff = bs_cash - ending_cash

    warnings: list[str] = []
    if abs(recon_diff) > max(1.0, 0.005 * abs(bs_cash)):
        warnings.append(
            f"cash reconciliation off by {recon_diff:,.2f}: "
            f"derived ending cash {ending_cash:,.2f} "
            f"vs BS cash balance {bs_cash:,.2f}"
        )

    lines = [
        CFLine("Net income",                 pl.headline.net_income,        "operating"),
        CFLine("Depreciation add-back",      pl.headline.depreciation,      "operating"),
        CFLine("Interest add-back",          pl.headline.interest,          "operating"),
        CFLine("Tax add-back",               pl.headline.tax,               "operating"),
        CFLine("Decrease in receivables",   -delta_receivables,             "operating"),
        CFLine("Decrease in inventory",     -delta_inventory,               "operating"),
        CFLine("Increase in payables",       delta_payables,                "operating"),
        CFLine("Other working capital",     -delta_other_wc,                "operating"),
        CFLine("Interest paid",             -pl.headline.interest,          "operating"),
        CFLine("Tax paid",                  -pl.headline.tax,               "operating"),
        CFLine("OPERATING CASH FLOW",        operating_cf,                  "operating"),

        CFLine("Capital expenditure (net)", -capex,                         "investing"),
        CFLine("INVESTING CASH FLOW",        investing_cf,                  "investing"),

        CFLine("Net change in long-term debt", delta_debt,                  "financing"),
        CFLine("Net change in equity capital", delta_eq_capital,            "financing"),
        CFLine("Dividends paid",            -dividends,                     "financing"),
        CFLine("FINANCING CASH FLOW",        financing_cf,                  "financing"),

        CFLine("Net change in cash",         net_change,                    "summary"),
        CFLine("Opening cash",               opening_cash,                  "summary"),
        CFLine("Ending cash (derived)",      ending_cash,                   "summary"),
        CFLine("Ending cash (per balance sheet)", bs_cash,                  "summary"),
        CFLine("Reconciliation diff",        recon_diff,                    "summary"),
    ]

    return CFResult(
        net_income=pl.headline.net_income,
        depreciation_addback=pl.headline.depreciation,
        interest_addback=pl.headline.interest,
        tax_addback=pl.headline.tax,
        delta_receivables=delta_receivables,
        delta_inventory=delta_inventory,
        delta_payables=delta_payables,
        delta_other_wc=delta_other_wc,
        interest_paid=pl.headline.interest,
        tax_paid=pl.headline.tax,
        operating_cf=operating_cf,
        capex=capex,
        investing_other=0.0,
        investing_cf=investing_cf,
        delta_debt=delta_debt,
        delta_equity_capital=delta_eq_capital,
        dividends=dividends,
        financing_cf=financing_cf,
        net_change_in_cash=net_change,
        opening_cash=opening_cash,
        ending_cash=ending_cash,
        closing_cash_balance_sheet=bs_cash,
        cash_reconciliation_diff=recon_diff,
        lines=lines,
        warnings=warnings,
    )
