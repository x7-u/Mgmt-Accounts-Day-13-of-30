"""Day 13. Excel writer for the management accounts pack.

Seven sheets in order:

  1. Summary       title + period + headline KPIs + chart PNGs
  2. P&L           by department + headline rows + variance columns
  3. Balance       assets, liabilities, equity, balance check
  4. Cash Flow     indirect method, sectioned
  5. KPI           dashboard rows with RAG bands
  6. Commentary    AI commentary block
  7. Inputs        the trial balance echoed back, plus warnings
"""
from __future__ import annotations

import datetime as dt
import logging
import re
from io import BytesIO
from pathlib import Path

from openpyxl import Workbook
from openpyxl.drawing.image import Image as XLImage
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

log = logging.getLogger(__name__)

# Bauhaus-inspired fills (slightly muted for spreadsheet)
RED_HEX    = "FCE0E4"
RED_LINE   = "E5253D"
YELLOW_HEX = "FFF4C5"
BLUE_HEX   = "D5DEEE"
GOOD_HEX   = "D8EADD"
WARN_HEX   = "FBE6CB"
POOR_HEX   = "FCE0E4"
GREY_HEX   = "F1F0EA"
INK_HEX    = "101010"


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", (s or "untitled").lower()).strip("_")[:40]


def _ts() -> str:
    return dt.datetime.now().strftime("%Y%m%d-%H%M")


def _money_fmt(currency: str) -> str:
    sym = {"GBP": '"GBP "', "USD": '"$"', "EUR": '"EUR "'}.get(currency, '""')
    return f'{sym}#,##0.00;[Red]-{sym}#,##0.00'


def _pct_fmt() -> str:
    return "0.00%;[Red]-0.00%"


def _set_col_widths(ws, widths: list[tuple[int, float]]):
    for col, w in widths:
        ws.column_dimensions[get_column_letter(col)].width = w


def _bold(ws, cell, *, fill=None, color=None):
    cell.font = Font(bold=True, color=color or INK_HEX)
    if fill:
        cell.fill = PatternFill("solid", fgColor=fill)


def _header_row(ws, row: int, labels: list[str], *, fill: str = GREY_HEX):
    for i, lab in enumerate(labels, start=1):
        c = ws.cell(row=row, column=i, value=lab)
        c.font = Font(bold=True, color=INK_HEX)
        c.fill = PatternFill("solid", fgColor=fill)
        c.alignment = Alignment(horizontal="left", vertical="center")


def _rag_fill(rag: str) -> str:
    return {"good": GOOD_HEX, "amber": WARN_HEX,
            "poor": POOR_HEX, "neutral": GREY_HEX}.get(rag, GREY_HEX)


# ----------------------------------------------------------------------
# Sheet builders
# ----------------------------------------------------------------------

def _sheet_summary(wb, result: dict, chart_paths: dict[str, Path] | None):
    ws = wb.create_sheet("Summary")
    meta = result.get("metadata", {})
    h = result.get("pl", {}).get("headline", {})
    ccy = meta.get("currency", "GBP")
    period = meta.get("period_label") or meta.get("period", "")

    ws["A1"] = f"Management accounts pack: {meta.get('company', '')}"
    ws["A1"].font = Font(bold=True, size=18, color=INK_HEX)
    ws["A2"] = f"Period: {period} ({meta.get('fiscal_year', '')})"
    ws["A2"].font = Font(size=12, color=INK_HEX)
    ws["A3"] = f"Generated {dt.datetime.now().strftime('%Y-%m-%d %H:%M')}"
    ws["A3"].font = Font(italic=True, color="6E6E6E")

    headlines = [
        ("Revenue",        h.get("revenue", 0),       _money_fmt(ccy)),
        ("Direct costs",   h.get("direct_costs", 0),  _money_fmt(ccy)),
        ("Gross profit",   h.get("gross_profit", 0),  _money_fmt(ccy)),
        ("Overheads",      h.get("overheads", 0),     _money_fmt(ccy)),
        ("EBITDA",         h.get("ebitda", 0),        _money_fmt(ccy)),
        ("EBITDA margin",  h.get("ebitda_margin"),    _pct_fmt()),
        ("Net income",     h.get("net_income", 0),    _money_fmt(ccy)),
        ("Net margin",     h.get("net_margin"),       _pct_fmt()),
    ]
    for i, (lab, val, fmt) in enumerate(headlines, start=5):
        ws.cell(row=i, column=1, value=lab).font = Font(bold=True)
        c = ws.cell(row=i, column=2, value=val)
        if val is not None:
            c.number_format = fmt
        c.alignment = Alignment(horizontal="right")

    # Charts
    if chart_paths:
        anchor_row = 16
        for name, p in chart_paths.items():
            if p and Path(p).is_file():
                try:
                    with open(p, "rb") as f:
                        img_bytes = BytesIO(f.read())
                    img = XLImage(img_bytes)
                    img.width = 540
                    img.height = 280
                    ws.add_image(img, f"A{anchor_row}")
                    anchor_row += 16
                except Exception:
                    log.exception("could not embed %s", name)

    _set_col_widths(ws, [(1, 28), (2, 22)])


def _sheet_pl(wb, result: dict):
    ws = wb.create_sheet("P&L")
    pl = result.get("pl", {})
    h = pl.get("headline", {})
    ccy = result.get("metadata", {}).get("currency", "GBP")
    fmt = _money_fmt(ccy)

    ws["A1"] = "Headline P&L"
    ws["A1"].font = Font(bold=True, size=14)

    headline_rows = [
        ("Revenue",       h.get("revenue", 0)),
        ("Direct costs",  h.get("direct_costs", 0)),
        ("Gross profit",  h.get("gross_profit", 0)),
        ("Overheads",     h.get("overheads", 0)),
        ("EBITDA",        h.get("ebitda", 0)),
        ("Depreciation",  h.get("depreciation", 0)),
        ("EBIT",          h.get("ebit", 0)),
        ("Interest",      h.get("interest", 0)),
        ("PBT",           h.get("pbt", 0)),
        ("Tax",           h.get("tax", 0)),
        ("Net income",    h.get("net_income", 0)),
    ]
    for i, (lab, val) in enumerate(headline_rows, start=3):
        ws.cell(row=i, column=1, value=lab).font = Font(bold=True)
        c = ws.cell(row=i, column=2, value=val)
        c.number_format = fmt

    # Department block
    dep_start = 16
    ws.cell(row=dep_start, column=1, value="By department").font = Font(bold=True, size=12)
    _header_row(ws, dep_start + 1,
                ["Department", "Revenue", "Direct cost", "Overheads",
                 "Contribution", "Contribution margin"])
    for i, d in enumerate(pl.get("departments", []), start=dep_start + 2):
        ws.cell(row=i, column=1, value=d.get("department", ""))
        for j, key in enumerate(["revenue", "direct_costs", "overheads", "contribution"], start=2):
            c = ws.cell(row=i, column=j, value=d.get(key))
            c.number_format = fmt
        cm = d.get("contribution_margin")
        c = ws.cell(row=i, column=6, value=cm if cm is not None else "")
        if cm is not None:
            c.number_format = _pct_fmt()

    # Per-line detail
    detail_start = dep_start + 2 + len(pl.get("departments", [])) + 3
    ws.cell(row=detail_start, column=1, value="Per-line detail").font = Font(bold=True, size=12)
    cols = ["GL code", "Name", "Category", "Department",
            "Current", "Prior month", "Budget",
            "Var (vs PM)", "Var (vs Bud)"]
    _header_row(ws, detail_start + 1, cols)
    money_keys = ["current_amount", "prior_month_amount", "budget_amount",
                  "variance_pm", "variance_budget"]
    for i, ln in enumerate(pl.get("lines", []), start=detail_start + 2):
        ws.cell(row=i, column=1, value=ln.get("gl_code"))
        ws.cell(row=i, column=2, value=ln.get("name"))
        ws.cell(row=i, column=3, value=ln.get("category"))
        ws.cell(row=i, column=4, value=ln.get("department"))
        for j, key in enumerate(money_keys, start=5):
            c = ws.cell(row=i, column=j, value=ln.get(key))
            c.number_format = fmt
        ws.auto_filter.ref = (
            f"A{detail_start + 1}:I{detail_start + 1 + len(pl.get('lines', []))}"
        )

    _set_col_widths(ws, [(1, 14), (2, 32), (3, 18), (4, 18),
                         (5, 16), (6, 16), (7, 16), (8, 16), (9, 16)])


def _sheet_balance(wb, result: dict):
    ws = wb.create_sheet("Balance")
    bs = result.get("bs", {})
    ccy = result.get("metadata", {}).get("currency", "GBP")
    fmt = _money_fmt(ccy)

    ws["A1"] = "Balance sheet"
    ws["A1"].font = Font(bold=True, size=14)

    headlines = [
        ("Current assets",          bs.get("current_assets", 0)),
        ("Non-current assets",      bs.get("non_current_assets", 0)),
        ("TOTAL ASSETS",            bs.get("total_assets", 0)),
        ("Current liabilities",     bs.get("current_liabilities", 0)),
        ("Non-current liabilities", bs.get("non_current_liabilities", 0)),
        ("TOTAL LIABILITIES",       bs.get("total_liabilities", 0)),
        ("Equity",                  bs.get("equity", 0)),
        ("EQUITY + LIABILITIES",    bs.get("total_equity_and_liabilities", 0)),
        ("Difference",              bs.get("balance_diff", 0)),
        ("Working capital",         bs.get("working_capital", 0)),
    ]
    for i, (lab, val) in enumerate(headlines, start=3):
        c1 = ws.cell(row=i, column=1, value=lab)
        c1.font = Font(bold=True if "TOTAL" in lab or "EQUITY" in lab else False)
        c2 = ws.cell(row=i, column=2, value=val)
        c2.number_format = fmt

    bal_row = 3 + len(headlines) + 1
    ws.cell(row=bal_row, column=1, value="Balanced?").font = Font(bold=True)
    ws.cell(row=bal_row, column=2,
            value="YES" if bs.get("is_balanced") else "NO")
    ws.cell(row=bal_row, column=2).fill = PatternFill(
        "solid",
        fgColor=GOOD_HEX if bs.get("is_balanced") else POOR_HEX,
    )

    # Per-line detail
    detail_start = bal_row + 3
    cols = ["GL code", "Name", "Category", "Current", "Prior month", "Variance"]
    _header_row(ws, detail_start, cols)
    money_keys = ["current_amount", "prior_month_amount", "variance_pm"]
    for i, ln in enumerate(bs.get("lines", []), start=detail_start + 1):
        ws.cell(row=i, column=1, value=ln.get("gl_code"))
        ws.cell(row=i, column=2, value=ln.get("name"))
        ws.cell(row=i, column=3, value=ln.get("category"))
        for j, key in enumerate(money_keys, start=4):
            c = ws.cell(row=i, column=j, value=ln.get(key))
            c.number_format = fmt
    _set_col_widths(ws, [(1, 14), (2, 36), (3, 22),
                         (4, 16), (5, 16), (6, 16)])


def _sheet_cf(wb, result: dict):
    ws = wb.create_sheet("Cash Flow")
    cf = result.get("cf", {})
    ccy = result.get("metadata", {}).get("currency", "GBP")
    fmt = _money_fmt(ccy)

    ws["A1"] = "Cash flow (indirect method)"
    ws["A1"].font = Font(bold=True, size=14)

    _header_row(ws, 3, ["Section", "Line", "Amount"])
    for i, ln in enumerate(cf.get("lines", []), start=4):
        ws.cell(row=i, column=1, value=ln.get("section"))
        c = ws.cell(row=i, column=2, value=ln.get("label"))
        if "CASH FLOW" in (ln.get("label", "")):
            c.font = Font(bold=True)
        c2 = ws.cell(row=i, column=3, value=ln.get("amount"))
        c2.number_format = fmt
        if "CASH FLOW" in (ln.get("label", "")):
            c2.font = Font(bold=True)

    _set_col_widths(ws, [(1, 14), (2, 42), (3, 18)])


def _sheet_kpi(wb, result: dict):
    ws = wb.create_sheet("KPI")
    kpis = result.get("kpis", {}).get("kpis", [])
    ccy = result.get("metadata", {}).get("currency", "GBP")
    money = _money_fmt(ccy)
    pct = _pct_fmt()

    ws["A1"] = "KPI dashboard"
    ws["A1"].font = Font(bold=True, size=14)

    _header_row(ws, 3, ["Code", "Label", "Value", "Unit",
                        "Comparator", "Comparator value",
                        "Delta", "Delta %", "RAG"])
    for i, k in enumerate(kpis, start=4):
        ws.cell(row=i, column=1, value=k.get("code"))
        ws.cell(row=i, column=2, value=k.get("label"))
        c = ws.cell(row=i, column=3, value=k.get("value"))
        unit = k.get("unit")
        if unit == "currency":
            c.number_format = money
        elif unit == "percent":
            c.number_format = pct
        elif unit == "ratio":
            c.number_format = "0.00"
        ws.cell(row=i, column=4, value=unit)
        ws.cell(row=i, column=5, value=k.get("comparator_label"))
        c = ws.cell(row=i, column=6, value=k.get("comparator_value"))
        if unit == "currency":
            c.number_format = money
        elif unit == "percent":
            c.number_format = pct
        elif unit == "ratio":
            c.number_format = "0.00"
        c = ws.cell(row=i, column=7, value=k.get("delta"))
        if unit == "currency" and c.value is not None:
            c.number_format = money
        c = ws.cell(row=i, column=8, value=k.get("delta_pct"))
        if c.value is not None:
            c.number_format = pct
        rag = k.get("rag", "neutral")
        c = ws.cell(row=i, column=9, value=rag.upper())
        c.fill = PatternFill("solid", fgColor=_rag_fill(rag))
        c.font = Font(bold=True, color=INK_HEX)
        c.alignment = Alignment(horizontal="center")

    _set_col_widths(ws, [(1, 18), (2, 24), (3, 16), (4, 12),
                         (5, 22), (6, 16), (7, 14), (8, 12), (9, 10)])


def _sheet_commentary(wb, result: dict):
    ws = wb.create_sheet("Commentary")
    com = result.get("commentary", {})

    ws["A1"] = "CFO commentary"
    ws["A1"].font = Font(bold=True, size=14)
    ws["A2"] = com.get("headline", "")
    ws["A2"].font = Font(bold=True, size=12, color=RED_LINE)

    row = 4
    ws.cell(row=row, column=1, value="Executive summary").font = Font(bold=True)
    row += 1
    ws.cell(row=row, column=1, value=com.get("executive_summary", "")).alignment = Alignment(wrap_text=True, vertical="top")
    ws.row_dimensions[row].height = 80
    row += 2

    for k, lab in [("positive_drivers", "Positive drivers"),
                   ("negative_drivers", "Negative drivers"),
                   ("actions", "Recommended actions")]:
        ws.cell(row=row, column=1, value=lab).font = Font(bold=True)
        row += 1
        for item in com.get(k, []) or []:
            ws.cell(row=row, column=1, value=f"  - {item}")
            row += 1
        row += 1

    ws.cell(row=row, column=1, value="Forward view").font = Font(bold=True)
    row += 1
    ws.cell(row=row, column=1, value=com.get("forward_view", ""))
    row += 2

    ws.cell(row=row, column=1, value="Source").font = Font(bold=True)
    ws.cell(row=row, column=2, value=com.get("source"))
    row += 1
    ws.cell(row=row, column=1, value="Model").font = Font(bold=True)
    ws.cell(row=row, column=2, value=com.get("model"))
    row += 1
    ws.cell(row=row, column=1, value="Cost (USD)").font = Font(bold=True)
    ws.cell(row=row, column=2, value=com.get("cost_usd")).number_format = "0.000000"

    _set_col_widths(ws, [(1, 28), (2, 90)])


def _sheet_inputs(wb, result: dict):
    ws = wb.create_sheet("Inputs")
    tb = result.get("tb", {})
    meta = tb.get("metadata", {})

    ws["A1"] = "Trial balance (echo)"
    ws["A1"].font = Font(bold=True, size=14)

    row = 3
    for k, v in meta.items():
        ws.cell(row=row, column=1, value=k).font = Font(bold=True)
        ws.cell(row=row, column=2, value=v)
        row += 1

    row += 2
    cols = ["GL code", "Name", "Category", "Department",
            "Current", "Prior month", "Budget", "Notes"]
    _header_row(ws, row, cols)
    for r in tb.get("accounts", []):
        row += 1
        ws.cell(row=row, column=1, value=r.get("gl_code"))
        ws.cell(row=row, column=2, value=r.get("name"))
        ws.cell(row=row, column=3, value=r.get("category"))
        ws.cell(row=row, column=4, value=r.get("department"))
        for j, key in enumerate(["current_amount", "prior_month_amount", "budget_amount"], start=5):
            ws.cell(row=row, column=j, value=r.get(key))
        ws.cell(row=row, column=8, value=r.get("notes"))

    _set_col_widths(ws, [(1, 14), (2, 30), (3, 22), (4, 18),
                         (5, 14), (6, 14), (7, 14), (8, 30)])


# ----------------------------------------------------------------------
# Public entry
# ----------------------------------------------------------------------

def _sheet_yoy_summary(wb, yoy_dict: dict, chart_paths):
    ws = wb.create_sheet("YoY Summary")
    md_c = yoy_dict.get("metadata_curr", {})
    md_p = yoy_dict.get("metadata_prior", {})
    h = yoy_dict.get("headline", {})
    bs = yoy_dict.get("bs_headline", {})
    cash = yoy_dict.get("cash_headline", {})
    ccy = md_c.get("currency", "GBP")
    fmt = _money_fmt(ccy)
    pct = _pct_fmt()

    ws["A1"] = f"Year-over-year: {md_c.get('company', '')}"
    ws["A1"].font = Font(bold=True, size=18, color=INK_HEX)
    ws["A2"] = (f"{md_p.get('period_label') or md_p.get('period', '')}  ->  "
                f"{md_c.get('period_label') or md_c.get('period', '')}")
    ws["A2"].font = Font(size=12, color=INK_HEX)
    ws["A3"] = f"Generated {dt.datetime.now().strftime('%Y-%m-%d %H:%M')}"
    ws["A3"].font = Font(italic=True, color="6E6E6E")

    _header_row(ws, 5, ["Line", "Current", "Prior year", "Delta", "YoY %"])
    rows = [
        ("Revenue",         h.get("revenue_curr"),         h.get("revenue_prior"),         h.get("revenue_delta"),         h.get("revenue_pct")),
        ("Gross profit",    h.get("gross_profit_curr"),    h.get("gross_profit_prior"),    h.get("gross_profit_delta"),    h.get("gross_profit_pct")),
        ("EBITDA",          h.get("ebitda_curr"),          h.get("ebitda_prior"),          h.get("ebitda_delta"),          h.get("ebitda_pct")),
        ("Net income",      h.get("net_income_curr"),      h.get("net_income_prior"),      h.get("net_income_delta"),      h.get("net_income_pct")),
        ("Total assets",    bs.get("total_assets_curr"),   bs.get("total_assets_prior"),   bs.get("total_assets_delta"),   bs.get("total_assets_pct")),
        ("Total liabilities", bs.get("total_liabilities_curr"), bs.get("total_liabilities_prior"), bs.get("total_liabilities_delta"), bs.get("total_liabilities_pct")),
        ("Equity",          bs.get("equity_curr"),         bs.get("equity_prior"),         bs.get("equity_delta"),         bs.get("equity_pct")),
        ("Operating cash flow", cash.get("operating_cf_curr"), cash.get("operating_cf_prior"), cash.get("operating_cf_delta"), cash.get("operating_cf_pct")),
        ("Closing cash",    cash.get("closing_cash_curr"), cash.get("closing_cash_prior"), cash.get("closing_cash_delta"), cash.get("closing_cash_pct")),
    ]
    for i, (label, c, p, d, pp) in enumerate(rows, start=6):
        ws.cell(row=i, column=1, value=label).font = Font(bold=True if "Total" in label or label in ("Revenue", "Net income", "EBITDA") else False)
        for col, v in enumerate([c, p, d], start=2):
            cell = ws.cell(row=i, column=col, value=v)
            cell.number_format = fmt
        cell = ws.cell(row=i, column=5, value=pp)
        if pp is not None:
            cell.number_format = pct

    # Embed YoY chart if available
    if chart_paths and chart_paths.get("yoy_trend"):
        try:
            with open(chart_paths["yoy_trend"], "rb") as f:
                img_bytes = BytesIO(f.read())
            img = XLImage(img_bytes)
            img.width = 540
            img.height = 280
            ws.add_image(img, "A18")
        except Exception:
            log.exception("could not embed yoy_trend png")

    _set_col_widths(ws, [(1, 24), (2, 16), (3, 16), (4, 14), (5, 12)])


def _sheet_yoy_kpi(wb, yoy_dict: dict):
    ws = wb.create_sheet("YoY KPI")
    ccy = yoy_dict.get("metadata_curr", {}).get("currency", "GBP")
    money = _money_fmt(ccy)
    pct = _pct_fmt()

    ws["A1"] = "KPI year-over-year"
    ws["A1"].font = Font(bold=True, size=14)
    _header_row(ws, 3, ["KPI", "Current", "Prior", "Delta", "Delta %", "Direction", "RAG"])
    for i, k in enumerate(yoy_dict.get("kpis", []), start=4):
        ws.cell(row=i, column=1, value=k.get("label"))
        unit = k.get("unit")
        for col, key in [(2, "value_curr"), (3, "value_prior"), (4, "delta")]:
            cell = ws.cell(row=i, column=col, value=k.get(key))
            if unit == "currency":
                cell.number_format = money
            elif unit == "percent":
                cell.number_format = pct
            elif unit == "ratio":
                cell.number_format = "0.00"
        cell = ws.cell(row=i, column=5, value=k.get("delta_pct"))
        if k.get("delta_pct") is not None:
            cell.number_format = pct
        ws.cell(row=i, column=6, value=k.get("direction"))
        rag = k.get("rag", "neutral")
        c = ws.cell(row=i, column=7, value=rag.upper())
        c.fill = PatternFill("solid", fgColor=_rag_fill(rag))
        c.font = Font(bold=True, color=INK_HEX)
        c.alignment = Alignment(horizontal="center")
    _set_col_widths(ws, [(1, 24), (2, 14), (3, 14), (4, 14), (5, 12), (6, 16), (7, 10)])


def _sheet_yoy_lines(wb, yoy_dict: dict):
    ws = wb.create_sheet("YoY Lines")
    ccy = yoy_dict.get("metadata_curr", {}).get("currency", "GBP")
    fmt = _money_fmt(ccy)
    pct = _pct_fmt()

    ws["A1"] = "Per-line year-over-year"
    ws["A1"].font = Font(bold=True, size=14)
    _header_row(ws, 3, ["GL code", "Name", "Category", "Department",
                        "Current", "Prior year", "Delta", "YoY %", "Status"])
    for i, ln in enumerate(yoy_dict.get("lines", []), start=4):
        ws.cell(row=i, column=1, value=ln.get("gl_code"))
        ws.cell(row=i, column=2, value=ln.get("name"))
        ws.cell(row=i, column=3, value=ln.get("category"))
        ws.cell(row=i, column=4, value=ln.get("department"))
        for col, key in [(5, "current_amount"), (6, "prior_year_amount"), (7, "yoy_delta")]:
            c = ws.cell(row=i, column=col, value=ln.get(key))
            c.number_format = fmt
        c = ws.cell(row=i, column=8, value=ln.get("yoy_pct"))
        if ln.get("yoy_pct") is not None:
            c.number_format = pct
        ws.cell(row=i, column=9, value=ln.get("status"))

    if yoy_dict.get("lines"):
        ws.auto_filter.ref = f"A3:I{3 + len(yoy_dict['lines'])}"
    _set_col_widths(ws, [(1, 12), (2, 32), (3, 18), (4, 18),
                         (5, 14), (6, 14), (7, 14), (8, 12), (9, 16)])


def _sheet_yoy_commentary(wb, commentary: dict):
    ws = wb.create_sheet("YoY Commentary")
    ws["A1"] = "Year-over-year CFO commentary"
    ws["A1"].font = Font(bold=True, size=14)
    ws["A2"] = commentary.get("headline", "")
    ws["A2"].font = Font(bold=True, size=12, color=RED_LINE)

    row = 4
    ws.cell(row=row, column=1, value="Executive summary").font = Font(bold=True)
    row += 1
    ws.cell(row=row, column=1, value=commentary.get("executive_summary", "")).alignment = Alignment(wrap_text=True, vertical="top")
    ws.row_dimensions[row].height = 80
    row += 2

    for k, lab in [("trajectory_notes", "Trajectory notes"),
                   ("watch_points", "Watch points"),
                   ("actions", "Actions for the year ahead")]:
        ws.cell(row=row, column=1, value=lab).font = Font(bold=True)
        row += 1
        for item in commentary.get(k, []) or []:
            ws.cell(row=row, column=1, value=f"  - {item}")
            row += 1
        row += 1

    ws.cell(row=row, column=1, value="Source").font = Font(bold=True)
    ws.cell(row=row, column=2, value=commentary.get("source"))
    row += 1
    ws.cell(row=row, column=1, value="Model").font = Font(bold=True)
    ws.cell(row=row, column=2, value=commentary.get("model"))
    row += 1
    ws.cell(row=row, column=1, value="Cost (USD)").font = Font(bold=True)
    ws.cell(row=row, column=2, value=commentary.get("cost_usd")).number_format = "0.000000"

    _set_col_widths(ws, [(1, 28), (2, 90)])


def write_yoy_workbook(
    yoy_result: dict, out_dir: Path,
    *, chart_paths: dict[str, Path] | None = None,
) -> Path:
    """Produce a focused YoY workbook from the analyse_yoy() result dict."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    wb = Workbook()
    wb.remove(wb.active)

    yoy = yoy_result.get("yoy", {})
    commentary = yoy_result.get("commentary", {})

    _sheet_yoy_summary(wb, yoy, chart_paths)
    _sheet_yoy_kpi(wb, yoy)
    _sheet_yoy_lines(wb, yoy)
    _sheet_yoy_commentary(wb, commentary)

    md_c = yoy.get("metadata_curr", {})
    md_p = yoy.get("metadata_prior", {})
    company = _slug(md_c.get("company", "untitled"))
    out_path = out_dir / (
        f"yoy_{company}_{_slug(md_p.get('period', ''))}_to_"
        f"{_slug(md_c.get('period', ''))}_{_ts()}.xlsx"
    )
    wb.save(out_path)
    return out_path


def write_workbook(
    result: dict, out_dir: Path,
    *, chart_paths: dict[str, Path] | None = None,
) -> Path:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    wb = Workbook()
    wb.remove(wb.active)

    _sheet_summary(wb, result, chart_paths)
    _sheet_pl(wb, result)
    _sheet_balance(wb, result)
    _sheet_cf(wb, result)
    _sheet_kpi(wb, result)
    _sheet_commentary(wb, result)
    _sheet_inputs(wb, result)

    company = _slug(result.get("metadata", {}).get("company", "untitled"))
    period = _slug(result.get("metadata", {}).get("period", "period"))
    out_path = out_dir / f"mgmt_accounts_{company}_{period}_{_ts()}.xlsx"
    wb.save(out_path)
    return out_path
