"""Day 13. Year-over-year compute tests."""
from __future__ import annotations

from pathlib import Path

import pytest
from bs_compute import compute_bs
from cf_compute import compute_cf
from kpi_compute import compute_kpis
from pl_compute import compute_pl
from tb_schema import parse_tb, parse_tb_from_dict
from yoy_compute import YoYError, compute_yoy

SAMPLE_DIR = Path(__file__).resolve().parent.parent / "sample_data"


def _full_pipeline(tb):
    pl = compute_pl(tb)
    bs = compute_bs(tb)
    cf = compute_cf(tb, pl, bs)
    kpis = compute_kpis(pl, bs, cf)
    return pl, bs, cf, kpis


def _yoy_for_sample(curr_id: str, prior_id: str):
    cur_tb = parse_tb(SAMPLE_DIR / f"sample_{curr_id}.xlsx")
    pri_tb = parse_tb(SAMPLE_DIR / f"sample_{prior_id}.xlsx")
    cpl, cbs, ccf, ckpi = _full_pipeline(cur_tb)
    ppl, pbs, pcf, pkpi = _full_pipeline(pri_tb)
    return compute_yoy(
        current_tb=cur_tb, prior_tb=pri_tb,
        current_pl=cpl, prior_pl=ppl,
        current_bs=cbs, prior_bs=pbs,
        current_cf=ccf, prior_cf=pcf,
        current_kpis=ckpi, prior_kpis=pkpi,
    )


def test_acmecorp_yoy_revenue_grew():
    yoy = _yoy_for_sample("acmecorp", "acmecorp_prior")
    h = yoy.headline
    assert h.revenue_curr > h.revenue_prior
    assert h.revenue_delta > 0
    assert h.revenue_pct is not None and h.revenue_pct > 0


def test_growth_yoy_revenue_grew_more():
    yoy = _yoy_for_sample("growth", "growth_prior")
    h = yoy.headline
    assert h.revenue_curr > h.revenue_prior
    # Growth co prior was ~62% so YoY should be quite big
    assert h.revenue_pct > 0.40


def test_yoy_rejects_currency_mismatch():
    base = parse_tb(SAMPLE_DIR / "sample_acmecorp.xlsx")
    # Build a mock prior TB with a different currency
    prior_d = {
        "metadata": {
            **base.metadata.to_dict(),
            "currency": "USD",
            "period": "2025-07",
        },
        "accounts": [a.to_dict() for a in base.accounts],
    }
    pri_tb = parse_tb_from_dict(prior_d)
    cpl, cbs, ccf, ckpi = _full_pipeline(base)
    ppl, pbs, pcf, pkpi = _full_pipeline(pri_tb)
    with pytest.raises(YoYError, match="urrency"):
        compute_yoy(
            current_tb=base, prior_tb=pri_tb,
            current_pl=cpl, prior_pl=ppl,
            current_bs=cbs, prior_bs=pbs,
            current_cf=ccf, prior_cf=pcf,
            current_kpis=ckpi, prior_kpis=pkpi,
        )


def test_yoy_rejects_same_period():
    base = parse_tb(SAMPLE_DIR / "sample_acmecorp.xlsx")
    pri_tb = parse_tb(SAMPLE_DIR / "sample_acmecorp.xlsx")  # same period
    cpl, cbs, ccf, ckpi = _full_pipeline(base)
    ppl, pbs, pcf, pkpi = _full_pipeline(pri_tb)
    with pytest.raises(YoYError, match="same period"):
        compute_yoy(
            current_tb=base, prior_tb=pri_tb,
            current_pl=cpl, prior_pl=ppl,
            current_bs=cbs, prior_bs=pbs,
            current_cf=ccf, prior_cf=pcf,
            current_kpis=ckpi, prior_kpis=pkpi,
        )


def test_yoy_warns_on_company_name_mismatch():
    cur = parse_tb(SAMPLE_DIR / "sample_acmecorp.xlsx")
    pri = parse_tb(SAMPLE_DIR / "sample_growth_prior.xlsx")
    cpl, cbs, ccf, ckpi = _full_pipeline(cur)
    ppl, pbs, pcf, pkpi = _full_pipeline(pri)
    yoy = compute_yoy(
        current_tb=cur, prior_tb=pri,
        current_pl=cpl, prior_pl=ppl,
        current_bs=cbs, prior_bs=pbs,
        current_cf=ccf, prior_cf=pcf,
        current_kpis=ckpi, prior_kpis=pkpi,
    )
    assert any("Company names differ" in w for w in yoy.warnings)


def test_yoy_kpi_directions_set():
    yoy = _yoy_for_sample("acmecorp", "acmecorp_prior")
    codes = {k.code: k for k in yoy.kpis}
    assert codes["revenue"].direction == "higher_better"
    assert codes["debt_to_equity"].direction == "lower_better"


def test_yoy_lines_match_count():
    yoy = _yoy_for_sample("acmecorp", "acmecorp_prior")
    matched = [ln for ln in yoy.lines if ln.status == "match"]
    assert len(matched) > 20   # acmecorp has 33 accounts; prior is same set


def test_yoy_to_dict_has_required_keys():
    yoy = _yoy_for_sample("acmecorp", "acmecorp_prior")
    d = yoy.to_dict()
    for k in ("metadata_curr", "metadata_prior", "headline",
              "bs_headline", "cash_headline", "kpis", "departments",
              "lines", "warnings"):
        assert k in d


def test_yoy_margin_delta_pp_within_reasonable_bounds():
    yoy = _yoy_for_sample("acmecorp", "acmecorp_prior")
    h = yoy.headline
    if h.ebitda_margin_delta_pp is not None:
        # margin movement bounded by [-1, 1]
        assert -1.0 <= h.ebitda_margin_delta_pp <= 1.0
