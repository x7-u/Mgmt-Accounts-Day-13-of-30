"""Day 13. End-to-end pipeline + writer tests."""
from __future__ import annotations

import csv
from pathlib import Path

import pytest
from csv_writer import (
    write_bs_csv,
    write_cf_csv,
    write_kpi_csv,
    write_pl_csv,
    write_yoy_csv,
)
from excel_writer import write_workbook, write_yoy_workbook
from openpyxl import load_workbook
from pipeline import analyse_workbook, analyse_yoy

SAMPLE_DIR = Path(__file__).resolve().parent.parent / "sample_data"


@pytest.fixture(params=["acmecorp", "distress", "growth"])
def sample(request) -> str:
    return request.param


def test_pipeline_runs_each_sample(sample):
    res = analyse_workbook(SAMPLE_DIR / f"sample_{sample}.xlsx",
                           skip_ai=True, render_charts=False)
    assert res.run_id
    assert res.tb.metadata.company
    assert res.pl.headline.revenue >= 0


def test_pipeline_with_charts(tmp_path):
    analyse_workbook(SAMPLE_DIR / "sample_acmecorp.xlsx",
                     skip_ai=True, render_charts=True,
                     run_id="testchart13")
    chart_root = Path(__file__).resolve().parent.parent / "outputs" / "charts" / "testchart13"
    for name in ("revenue_trend.png", "dept_contribution.png", "kpi_rag.png"):
        f = chart_root / name
        assert f.is_file(), f"missing {name}"
        assert f.stat().st_size > 200


def test_pipeline_to_dict_round_trip():
    res = analyse_workbook(SAMPLE_DIR / "sample_acmecorp.xlsx",
                           skip_ai=True, render_charts=False)
    d = res.to_dict()
    for k in ("run_id", "metadata", "tb", "pl", "bs", "cf",
              "kpis", "commentary"):
        assert k in d


def test_pipeline_skip_ai_uses_fallback():
    res = analyse_workbook(SAMPLE_DIR / "sample_growth.xlsx",
                           skip_ai=True, render_charts=False)
    com = res.commentary
    assert com["source"] == "fallback"
    assert com["headline"]


def test_workbook_seven_sheets(tmp_path):
    res = analyse_workbook(SAMPLE_DIR / "sample_acmecorp.xlsx",
                           skip_ai=True, render_charts=False)
    out = write_workbook(res.to_dict(), tmp_path)
    wb = load_workbook(out)
    assert wb.sheetnames == [
        "Summary", "P&L", "Balance", "Cash Flow",
        "KPI", "Commentary", "Inputs",
    ]


def test_workbook_currency_format_gbp(tmp_path):
    res = analyse_workbook(SAMPLE_DIR / "sample_acmecorp.xlsx",
                           skip_ai=True, render_charts=False)
    out = write_workbook(res.to_dict(), tmp_path)
    wb = load_workbook(out)
    ws = wb["Summary"]
    cell = ws.cell(row=5, column=2)  # Revenue value
    assert cell.number_format.startswith('"GBP "')


def test_pl_csv_round_trip(tmp_path):
    res = analyse_workbook(SAMPLE_DIR / "sample_acmecorp.xlsx",
                           skip_ai=True, render_charts=False)
    out = write_pl_csv(res.to_dict(), tmp_path)
    rows = list(csv.reader(out.read_text(encoding="utf-8-sig").splitlines()))
    assert rows[0] == ["gl_code", "name", "category", "department",
                       "current_amount", "prior_month_amount", "budget_amount",
                       "variance_pm", "variance_budget",
                       "variance_pm_pct", "variance_budget_pct"]
    assert len(rows) > 5


def test_bs_csv_round_trip(tmp_path):
    res = analyse_workbook(SAMPLE_DIR / "sample_acmecorp.xlsx",
                           skip_ai=True, render_charts=False)
    out = write_bs_csv(res.to_dict(), tmp_path)
    rows = list(csv.reader(out.read_text(encoding="utf-8-sig").splitlines()))
    assert rows[0] == ["gl_code", "name", "category",
                       "current_amount", "prior_month_amount", "variance_pm"]


def test_cf_csv_has_section_column(tmp_path):
    res = analyse_workbook(SAMPLE_DIR / "sample_acmecorp.xlsx",
                           skip_ai=True, render_charts=False)
    out = write_cf_csv(res.to_dict(), tmp_path)
    rows = list(csv.reader(out.read_text(encoding="utf-8-sig").splitlines()))
    assert rows[0] == ["section", "label", "amount"]
    sections = {r[0] for r in rows[1:]}
    assert "operating" in sections
    assert "investing" in sections
    assert "financing" in sections


def test_kpi_csv_has_rag(tmp_path):
    res = analyse_workbook(SAMPLE_DIR / "sample_acmecorp.xlsx",
                           skip_ai=True, render_charts=False)
    out = write_kpi_csv(res.to_dict(), tmp_path)
    rows = list(csv.reader(out.read_text(encoding="utf-8-sig").splitlines()))
    rag_col_idx = rows[0].index("rag")
    rags = {r[rag_col_idx] for r in rows[1:]}
    assert rags.issubset({"good", "amber", "poor", "neutral"})


# ---- YoY end-to-end ------------------------------------------------------

def test_yoy_pipeline_runs_acmecorp_pair():
    res = analyse_yoy(
        SAMPLE_DIR / "sample_acmecorp.xlsx",
        SAMPLE_DIR / "sample_acmecorp_prior.xlsx",
        skip_ai=True, render_charts=False,
    )
    d = res.to_dict()
    assert d["run_id"]
    h = d["yoy"]["headline"]
    assert h["revenue_curr"] > h["revenue_prior"]
    com = d["commentary"]
    assert com["source"] == "fallback"
    assert com["headline"]


def test_yoy_pipeline_with_charts():
    analyse_yoy(
        SAMPLE_DIR / "sample_growth.xlsx",
        SAMPLE_DIR / "sample_growth_prior.xlsx",
        skip_ai=True, render_charts=True, run_id="testyoy13",
    )
    chart_root = Path(__file__).resolve().parent.parent / "outputs" / "charts" / "testyoy13"
    f = chart_root / "yoy_trend.png"
    assert f.is_file()
    assert f.stat().st_size > 200


def test_yoy_workbook_has_four_sheets(tmp_path):
    res = analyse_yoy(
        SAMPLE_DIR / "sample_acmecorp.xlsx",
        SAMPLE_DIR / "sample_acmecorp_prior.xlsx",
        skip_ai=True, render_charts=False,
    )
    out = write_yoy_workbook(res.to_dict(), tmp_path)
    wb = load_workbook(out)
    assert wb.sheetnames == [
        "YoY Summary", "YoY KPI", "YoY Lines", "YoY Commentary",
    ]


def test_yoy_csv_round_trip(tmp_path):
    res = analyse_yoy(
        SAMPLE_DIR / "sample_acmecorp.xlsx",
        SAMPLE_DIR / "sample_acmecorp_prior.xlsx",
        skip_ai=True, render_charts=False,
    )
    out = write_yoy_csv(res.to_dict(), tmp_path)
    rows = list(csv.reader(out.read_text(encoding="utf-8-sig").splitlines()))
    assert rows[0] == ["gl_code", "name", "category", "department",
                       "current_amount", "prior_year_amount", "yoy_delta",
                       "yoy_pct", "status"]
    assert len(rows) > 20
