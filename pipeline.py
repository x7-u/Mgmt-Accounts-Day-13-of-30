"""Day 13. Pipeline orchestrator for the management accounts pack.

  analyse_workbook(path)        parse TB + run computes + AI/fallback + charts
  analyse_dict(payload)         same flow from an in-memory dict (UI / tests)

Both return AnalysisResult with a to_dict() the writers consume.
"""
from __future__ import annotations

import logging
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from ai_commentator import (
    CFOCommentary,
    YoYCommentary,
    fallback_commentary,
    fallback_yoy_commentary,
    fetch_commentary,
    fetch_yoy_commentary,
)
from bs_compute import BSResult, compute_bs
from cf_compute import CFResult, compute_cf
from chart import (
    render_dept_contribution,
    render_kpi_rag,
    render_revenue_trend,
    render_yoy_revenue_trend,
)
from kpi_compute import KPIResult, compute_kpis
from pl_compute import PLResult, compute_pl
from tb_schema import ParsedTB, parse_tb, parse_tb_from_dict
from yoy_compute import YoYError, YoYResult, compute_yoy

log = logging.getLogger(__name__)

HERE = Path(__file__).resolve().parent
CHART_ROOT = HERE / "outputs" / "charts"


@dataclass
class AnalysisResult:
    run_id: str
    elapsed_ms: int
    tb: ParsedTB
    pl: PLResult
    bs: BSResult
    cf: CFResult
    kpis: KPIResult
    commentary: dict
    charts: dict[str, str] = field(default_factory=dict)
    chart_paths: dict[str, Path] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "run_id": self.run_id,
            "elapsed_ms": self.elapsed_ms,
            "metadata": self.tb.metadata.to_dict(),
            "tb": self.tb.to_dict(),
            "pl": self.pl.to_dict(),
            "bs": self.bs.to_dict(),
            "cf": self.cf.to_dict(),
            "kpis": self.kpis.to_dict(),
            "commentary": dict(self.commentary),
            "charts": dict(self.charts),
            "warnings": list(self.warnings),
        }


def _build_run_id() -> str:
    return uuid.uuid4().hex[:12]


def _commentary(tb, pl, bs, cf, kpis, *, skip_ai: bool) -> dict:
    if skip_ai:
        return fallback_commentary(tb, pl, bs, cf, kpis)
    try:
        c: CFOCommentary = fetch_commentary(tb, pl, bs, cf, kpis)
        return c.to_dict()
    except Exception:
        log.exception("AI commentator failed; using fallback")
        return fallback_commentary(tb, pl, bs, cf, kpis)


def _render_charts(rid: str, result_dict: dict) -> tuple[dict[str, str], dict[str, Path]]:
    chart_dir = CHART_ROOT / rid
    chart_dir.mkdir(parents=True, exist_ok=True)
    urls: dict[str, str] = {}
    paths: dict[str, Path] = {}
    h = result_dict["pl"]["headline"]
    ccy = result_dict["metadata"]["currency"]
    try:
        p = chart_dir / "revenue_trend.png"
        render_revenue_trend(
            revenue=h["revenue"], revenue_pm=h["revenue_pm"], revenue_budget=h["revenue_budget"],
            ebitda=h["ebitda"], ebitda_pm=h["ebitda_pm"], ebitda_budget=h["ebitda_budget"],
            net_income=h["net_income"], net_income_pm=h["net_income_pm"],
            net_income_budget=h["net_income_budget"], currency=ccy, out_path=p,
        )
        urls["revenue_trend"] = f"/api/charts/{rid}/revenue_trend.png"
        paths["revenue_trend"] = p
    except Exception:
        log.exception("revenue_trend render failed")
    try:
        p = chart_dir / "dept_contribution.png"
        render_dept_contribution(
            departments=result_dict["pl"]["departments"], currency=ccy, out_path=p,
        )
        urls["dept_contribution"] = f"/api/charts/{rid}/dept_contribution.png"
        paths["dept_contribution"] = p
    except Exception:
        log.exception("dept_contribution render failed")
    try:
        p = chart_dir / "kpi_rag.png"
        render_kpi_rag(kpis=result_dict["kpis"]["kpis"], out_path=p)
        urls["kpi_rag"] = f"/api/charts/{rid}/kpi_rag.png"
        paths["kpi_rag"] = p
    except Exception:
        log.exception("kpi_rag render failed")
    return urls, paths


def _run_from_tb(
    tb: ParsedTB,
    *,
    skip_ai: bool,
    render_charts: bool,
    run_id: str | None,
) -> AnalysisResult:
    started = time.time()
    rid = run_id or _build_run_id()

    pl = compute_pl(tb)
    bs = compute_bs(tb)
    cf = compute_cf(tb, pl, bs)
    kpis = compute_kpis(pl, bs, cf)

    com = _commentary(tb, pl, bs, cf, kpis, skip_ai=skip_ai)

    res = AnalysisResult(
        run_id=rid, elapsed_ms=int((time.time() - started) * 1000),
        tb=tb, pl=pl, bs=bs, cf=cf, kpis=kpis,
        commentary=com,
        warnings=list(tb.warnings) + list(bs.warnings) + list(cf.warnings),
    )
    if render_charts:
        urls, paths = _render_charts(rid, res.to_dict())
        res.charts = urls
        res.chart_paths = paths

    res.elapsed_ms = int((time.time() - started) * 1000)
    return res


def analyse_workbook(
    workbook_path: Path | str,
    *,
    skip_ai: bool = False,
    render_charts: bool = True,
    run_id: str | None = None,
) -> AnalysisResult:
    tb = parse_tb(workbook_path)
    return _run_from_tb(tb, skip_ai=skip_ai,
                        render_charts=render_charts, run_id=run_id)


def analyse_dict(
    payload: dict,
    *,
    skip_ai: bool = False,
    render_charts: bool = True,
    run_id: str | None = None,
) -> AnalysisResult:
    tb = parse_tb_from_dict(payload)
    return _run_from_tb(tb, skip_ai=skip_ai,
                        render_charts=render_charts, run_id=run_id)


# ----------------------------------------------------------------------
# Year-over-year orchestrator
# ----------------------------------------------------------------------

@dataclass
class YoYAnalysisResult:
    run_id: str
    elapsed_ms: int
    current: AnalysisResult
    prior: AnalysisResult
    yoy: YoYResult
    commentary: dict
    charts: dict[str, str] = field(default_factory=dict)
    chart_paths: dict[str, Path] = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "run_id": self.run_id,
            "elapsed_ms": self.elapsed_ms,
            "current": self.current.to_dict(),
            "prior": self.prior.to_dict(),
            "yoy": self.yoy.to_dict(),
            "commentary": dict(self.commentary),
            "charts": dict(self.charts),
        }


def _yoy_commentary(yoy_dict: dict, *, skip_ai: bool) -> dict:
    if skip_ai:
        return fallback_yoy_commentary(yoy_dict)
    try:
        c: YoYCommentary = fetch_yoy_commentary(yoy_dict)
        return c.to_dict()
    except Exception:
        log.exception("YoY AI commentator failed; using fallback")
        return fallback_yoy_commentary(yoy_dict)


def _render_yoy_charts(
    rid: str, yoy: YoYResult, currency: str,
) -> tuple[dict[str, str], dict[str, Path]]:
    chart_dir = CHART_ROOT / rid
    chart_dir.mkdir(parents=True, exist_ok=True)
    urls: dict[str, str] = {}
    paths: dict[str, Path] = {}
    try:
        p = chart_dir / "yoy_trend.png"
        h = yoy.headline
        render_yoy_revenue_trend(
            revenue_curr=h.revenue_curr, revenue_prior=h.revenue_prior,
            ebitda_curr=h.ebitda_curr,   ebitda_prior=h.ebitda_prior,
            ni_curr=h.net_income_curr,   ni_prior=h.net_income_prior,
            currency=currency, out_path=p,
            label_curr=yoy.metadata_curr.get("period_label") or yoy.metadata_curr.get("period") or "current",
            label_prior=yoy.metadata_prior.get("period_label") or yoy.metadata_prior.get("period") or "prior",
        )
        urls["yoy_trend"] = f"/api/charts/{rid}/yoy_trend.png"
        paths["yoy_trend"] = p
    except Exception:
        log.exception("yoy_trend render failed")
    return urls, paths


def _resolve_tb(input_obj) -> ParsedTB:
    """Accept a path string, Path object, ParsedTB, or dict payload."""
    if isinstance(input_obj, ParsedTB):
        return input_obj
    if isinstance(input_obj, (str, Path)):
        return parse_tb(input_obj)
    if isinstance(input_obj, dict):
        return parse_tb_from_dict(input_obj)
    raise TypeError(f"Unsupported TB input type: {type(input_obj).__name__}")


def analyse_yoy(
    current_input,
    prior_input,
    *,
    skip_ai: bool = False,
    render_charts: bool = True,
    run_id: str | None = None,
) -> YoYAnalysisResult:
    """Run the YoY pipeline. Inputs can each be a workbook path, a
    ParsedTB, or a dict (TB JSON payload)."""
    started = time.time()
    rid = run_id or _build_run_id()

    current_tb = _resolve_tb(current_input)
    prior_tb = _resolve_tb(prior_input)

    # Run each year's full pipeline (no AI on the per-year side; YoY has
    # its own commentary step)
    current_res = _run_from_tb(
        current_tb, skip_ai=True, render_charts=False, run_id=f"{rid}_curr",
    )
    prior_res = _run_from_tb(
        prior_tb, skip_ai=True, render_charts=False, run_id=f"{rid}_prior",
    )

    yoy = compute_yoy(
        current_tb=current_tb, prior_tb=prior_tb,
        current_pl=current_res.pl, prior_pl=prior_res.pl,
        current_bs=current_res.bs, prior_bs=prior_res.bs,
        current_cf=current_res.cf, prior_cf=prior_res.cf,
        current_kpis=current_res.kpis, prior_kpis=prior_res.kpis,
    )
    yoy_dict = yoy.to_dict()
    com = _yoy_commentary(yoy_dict, skip_ai=skip_ai)

    res = YoYAnalysisResult(
        run_id=rid,
        elapsed_ms=int((time.time() - started) * 1000),
        current=current_res, prior=prior_res, yoy=yoy,
        commentary=com,
    )
    if render_charts:
        urls, paths = _render_yoy_charts(rid, yoy, current_tb.metadata.currency)
        res.charts = urls
        res.chart_paths = paths

    res.elapsed_ms = int((time.time() - started) * 1000)
    return res


# Re-export YoYError so callers don't need a separate import.
__all__ = [
    "AnalysisResult",
    "YoYAnalysisResult",
    "YoYError",
    "analyse_workbook",
    "analyse_dict",
    "analyse_yoy",
]
