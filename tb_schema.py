"""Day 13. Trial-balance schema + workbook parser.

Canonical input is an .xlsx with two sheets:

  metadata: two-column key/value
    Required keys: company, currency, period, fiscal_year
    Optional keys: opening_cash, period_label, prior_period

  accounts: tabular
    Required cols: gl_code, name, category, current_amount
    Optional cols: department, prior_month_amount, budget_amount, notes

Account category enum:
    revenue, direct_cost, opex, depreciation, interest, tax,
    current_asset, non_current_asset, current_liability,
    non_current_liability, equity

Sign convention: amounts are stored signed in the natural ledger sense.
  - revenue: positive = income earned
  - direct_cost / opex / depreciation / interest / tax: positive = cost
  - current_asset / non_current_asset: positive = asset balance
  - current_liability / non_current_liability / equity: positive = balance owed/owned

The parser is strict about missing required columns and the GBP / USD / EUR
currency whitelist; non-fatal issues (zero rows, unknown department) are
collected as warnings on the result.
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from openpyxl import load_workbook

# ----------------------------------------------------------------------
# Enums + constants
# ----------------------------------------------------------------------

PL_CATEGORIES = (
    "revenue", "direct_cost", "opex", "depreciation", "interest", "tax",
)
BS_CATEGORIES = (
    "current_asset", "non_current_asset",
    "current_liability", "non_current_liability", "equity",
)
ALL_CATEGORIES = PL_CATEGORIES + BS_CATEGORIES

CURRENCIES = ("GBP", "USD", "EUR")

CategoryStr = Literal[
    "revenue", "direct_cost", "opex", "depreciation", "interest", "tax",
    "current_asset", "non_current_asset", "current_liability",
    "non_current_liability", "equity",
]


# ----------------------------------------------------------------------
# Errors
# ----------------------------------------------------------------------

class TrialBalanceError(ValueError):
    """Raised on invalid trial-balance shape, missing keys, etc."""


# ----------------------------------------------------------------------
# Dataclasses
# ----------------------------------------------------------------------

@dataclass
class TBMetadata:
    company: str
    currency: str
    period: str            # e.g. "2026-07"
    fiscal_year: str       # e.g. "FY26"
    period_label: str = ""  # e.g. "July 2026"
    prior_period: str = ""  # e.g. "2026-06"
    opening_cash: float = 0.0

    def to_dict(self) -> dict:
        return {
            "company": self.company,
            "currency": self.currency,
            "period": self.period,
            "fiscal_year": self.fiscal_year,
            "period_label": self.period_label,
            "prior_period": self.prior_period,
            "opening_cash": self.opening_cash,
        }


@dataclass
class TBAccount:
    gl_code: str
    name: str
    category: CategoryStr
    current_amount: float
    department: str = ""
    prior_month_amount: float = 0.0
    budget_amount: float = 0.0
    notes: str = ""

    @property
    def variance_pm(self) -> float:
        return self.current_amount - self.prior_month_amount

    @property
    def variance_budget(self) -> float:
        return self.current_amount - self.budget_amount

    @property
    def variance_pm_pct(self) -> float | None:
        if self.prior_month_amount == 0:
            return None
        return (self.current_amount - self.prior_month_amount) / abs(self.prior_month_amount)

    @property
    def variance_budget_pct(self) -> float | None:
        if self.budget_amount == 0:
            return None
        return (self.current_amount - self.budget_amount) / abs(self.budget_amount)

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
            "notes": self.notes,
        }


@dataclass
class ParsedTB:
    metadata: TBMetadata
    accounts: list[TBAccount]
    warnings: list[str] = field(default_factory=list)

    def by_category(self, *cats: str) -> list[TBAccount]:
        return [a for a in self.accounts if a.category in cats]

    def departments(self) -> list[str]:
        out: list[str] = []
        seen: set[str] = set()
        for a in self.accounts:
            d = a.department.strip()
            if not d or a.category not in PL_CATEGORIES:
                continue
            if d in seen:
                continue
            seen.add(d)
            out.append(d)
        return out

    def to_dict(self) -> dict:
        return {
            "metadata": self.metadata.to_dict(),
            "accounts": [a.to_dict() for a in self.accounts],
            "warnings": list(self.warnings),
        }


# ----------------------------------------------------------------------
# Parser
# ----------------------------------------------------------------------

def _norm(s: object) -> str:
    return str(s or "").strip()


def _to_float(v: object, default: float = 0.0) -> float:
    if v is None or (isinstance(v, str) and not v.strip()):
        return default
    try:
        return float(v)
    except (TypeError, ValueError) as e:
        raise TrialBalanceError(f"expected a number, got {v!r}") from e


def _read_metadata(ws) -> TBMetadata:
    """Read a two-column key/value sheet."""
    raw: dict[str, object] = {}
    for row in ws.iter_rows(values_only=True):
        if not row or row[0] is None:
            continue
        key = _norm(row[0]).lower().replace(" ", "_")
        if not key:
            continue
        val = row[1] if len(row) > 1 else None
        raw[key] = val

    required = ["company", "currency", "period", "fiscal_year"]
    missing = [k for k in required if not _norm(raw.get(k))]
    if missing:
        raise TrialBalanceError(
            f"metadata sheet missing required keys: {', '.join(missing)}"
        )

    currency = _norm(raw["currency"]).upper()
    if currency not in CURRENCIES:
        raise TrialBalanceError(
            f"currency must be one of {CURRENCIES}; got {currency!r}"
        )

    return TBMetadata(
        company=_norm(raw["company"]),
        currency=currency,
        period=_norm(raw["period"]),
        fiscal_year=_norm(raw["fiscal_year"]),
        period_label=_norm(raw.get("period_label") or raw.get("period")),
        prior_period=_norm(raw.get("prior_period")),
        opening_cash=_to_float(raw.get("opening_cash"), 0.0),
    )


def _read_accounts_header(row: tuple) -> dict[str, int]:
    """Map normalised header names to column index."""
    out: dict[str, int] = {}
    for i, cell in enumerate(row):
        key = _norm(cell).lower().replace(" ", "_")
        if not key:
            continue
        out[key] = i
    required = {"gl_code", "name", "category", "current_amount"}
    missing = required - set(out)
    if missing:
        raise TrialBalanceError(
            f"accounts sheet missing required columns: {', '.join(sorted(missing))}"
        )
    return out


def _read_accounts(ws) -> tuple[list[TBAccount], list[str]]:
    """Parse the accounts sheet into TBAccount records + warnings."""
    rows = list(ws.iter_rows(values_only=True))
    if not rows:
        raise TrialBalanceError("accounts sheet is empty")
    header = _read_accounts_header(rows[0])

    out: list[TBAccount] = []
    warnings: list[str] = []
    seen_codes: set[str] = set()
    dropped_zero = 0

    for ridx, row in enumerate(rows[1:], start=2):
        if not row or all(c is None or c == "" for c in row):
            continue
        try:
            code = _norm(row[header["gl_code"]])
            name = _norm(row[header["name"]])
            cat  = _norm(row[header["category"]]).lower()
            cur  = _to_float(row[header["current_amount"]], 0.0)
            dep  = _norm(row[header["department"]]) if "department" in header else ""
            pm   = _to_float(row[header["prior_month_amount"]], 0.0) if "prior_month_amount" in header else 0.0
            bud  = _to_float(row[header["budget_amount"]], 0.0) if "budget_amount" in header else 0.0
            nts  = _norm(row[header["notes"]]) if "notes" in header else ""
        except TrialBalanceError as e:
            raise TrialBalanceError(f"row {ridx}: {e}") from e

        if not code:
            warnings.append(f"row {ridx}: missing gl_code, skipped")
            continue
        if not name:
            raise TrialBalanceError(f"row {ridx}: account {code!r} missing name")
        if cat not in ALL_CATEGORIES:
            raise TrialBalanceError(
                f"row {ridx}: unknown category {cat!r} for account {code!r}; "
                f"valid: {', '.join(ALL_CATEGORIES)}"
            )
        if code in seen_codes:
            raise TrialBalanceError(f"row {ridx}: duplicate gl_code {code!r}")
        seen_codes.add(code)

        if cur == 0 and pm == 0 and bud == 0:
            dropped_zero += 1
            continue

        out.append(TBAccount(
            gl_code=code, name=name, category=cat,  # type: ignore[arg-type]
            current_amount=cur, department=dep,
            prior_month_amount=pm, budget_amount=bud, notes=nts,
        ))

    if dropped_zero:
        warnings.append(f"dropped {dropped_zero} all-zero rows")
    if not out:
        raise TrialBalanceError("accounts sheet has no non-zero rows")
    return out, warnings


def parse_tb(workbook_path: Path | str) -> ParsedTB:
    """Parse a trial-balance .xlsx file into a ParsedTB."""
    p = Path(workbook_path)
    if not p.is_file():
        raise TrialBalanceError(f"workbook not found: {p}")
    try:
        wb = load_workbook(p, data_only=True, read_only=True)
    except Exception as e:
        raise TrialBalanceError(f"could not open workbook: {e}") from e

    sheets = {name.lower(): name for name in wb.sheetnames}
    if "metadata" not in sheets:
        raise TrialBalanceError("workbook must contain a 'metadata' sheet")
    if "accounts" not in sheets:
        raise TrialBalanceError("workbook must contain an 'accounts' sheet")

    meta = _read_metadata(wb[sheets["metadata"]])
    accounts, warns = _read_accounts(wb[sheets["accounts"]])

    return ParsedTB(metadata=meta, accounts=accounts, warnings=warns)


def parse_tb_from_dict(payload: Mapping) -> ParsedTB:
    """Parse an in-memory dict (for tests + JSON pasted into the API)."""
    if not isinstance(payload, Mapping):
        raise TrialBalanceError(
            f"payload must be a dict; got {type(payload).__name__}"
        )
    raw_meta = payload.get("metadata")
    if not isinstance(raw_meta, Mapping):
        raise TrialBalanceError("payload missing 'metadata' dict")
    raw_acc = payload.get("accounts")
    if not isinstance(raw_acc, list):
        raise TrialBalanceError("payload missing 'accounts' list")

    meta = TBMetadata(
        company=_norm(raw_meta.get("company")),
        currency=_norm(raw_meta.get("currency")).upper(),
        period=_norm(raw_meta.get("period")),
        fiscal_year=_norm(raw_meta.get("fiscal_year")),
        period_label=_norm(raw_meta.get("period_label") or raw_meta.get("period")),
        prior_period=_norm(raw_meta.get("prior_period")),
        opening_cash=_to_float(raw_meta.get("opening_cash"), 0.0),
    )
    if not meta.company:
        raise TrialBalanceError("metadata.company is required")
    if meta.currency not in CURRENCIES:
        raise TrialBalanceError(f"metadata.currency must be one of {CURRENCIES}")
    if not meta.period:
        raise TrialBalanceError("metadata.period is required")
    if not meta.fiscal_year:
        raise TrialBalanceError("metadata.fiscal_year is required")

    accounts: list[TBAccount] = []
    warnings: list[str] = []
    seen: set[str] = set()
    dropped_zero = 0
    for i, raw in enumerate(raw_acc, start=1):
        if not isinstance(raw, Mapping):
            raise TrialBalanceError(f"account #{i}: must be a dict")
        code = _norm(raw.get("gl_code"))
        name = _norm(raw.get("name"))
        cat  = _norm(raw.get("category")).lower()
        if not code:
            warnings.append(f"account #{i}: missing gl_code, skipped")
            continue
        if not name:
            raise TrialBalanceError(f"account #{i} ({code!r}): missing name")
        if cat not in ALL_CATEGORIES:
            raise TrialBalanceError(
                f"account #{i} ({code!r}): unknown category {cat!r}"
            )
        if code in seen:
            raise TrialBalanceError(f"account #{i}: duplicate gl_code {code!r}")
        seen.add(code)
        cur = _to_float(raw.get("current_amount"), 0.0)
        pm  = _to_float(raw.get("prior_month_amount"), 0.0)
        bud = _to_float(raw.get("budget_amount"), 0.0)
        if cur == 0 and pm == 0 and bud == 0:
            dropped_zero += 1
            continue
        accounts.append(TBAccount(
            gl_code=code, name=name, category=cat,  # type: ignore[arg-type]
            current_amount=cur, department=_norm(raw.get("department")),
            prior_month_amount=pm, budget_amount=bud,
            notes=_norm(raw.get("notes")),
        ))
    if dropped_zero:
        warnings.append(f"dropped {dropped_zero} all-zero rows")
    if not accounts:
        raise TrialBalanceError("payload has no non-zero accounts")

    return ParsedTB(metadata=meta, accounts=accounts, warnings=warnings)
