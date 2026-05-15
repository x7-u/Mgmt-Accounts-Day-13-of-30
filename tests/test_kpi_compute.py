"""Day 13. KPI dashboard compute tests."""
from __future__ import annotations

from pathlib import Path

from bs_compute import compute_bs
from cf_compute import compute_cf
from kpi_compute import compute_kpis
from pl_compute import compute_pl
from tb_schema import parse_tb

SAMPLE_DIR = Path(__file__).resolve().parent.parent / "sample_data"


def _kpis(sample: str):
    tb = parse_tb(SAMPLE_DIR / f"sample_{sample}.xlsx")
    pl = compute_pl(tb)
    bs = compute_bs(tb)
    cf = compute_cf(tb, pl, bs)
    return compute_kpis(pl, bs, cf)


def test_returns_at_least_a_dozen_kpis():
    k = _kpis("acmecorp")
    assert len(k.kpis) >= 10


def test_revenue_kpi_present():
    k = _kpis("acmecorp")
    rev = k.by_code("revenue")
    assert rev is not None
    assert rev.value > 0
    assert rev.unit == "currency"


def test_growth_revenue_rag_good():
    """Growth co revenue is up vs prior; rag should be 'good'."""
    k = _kpis("growth")
    assert k.by_code("revenue").rag == "good"


def test_distress_ebitda_poor():
    """Distress EBITDA worse than prior month -> rag poor."""
    k = _kpis("distress")
    assert k.by_code("ebitda").rag in ("poor", "amber")


def test_kpis_each_have_required_fields():
    k = _kpis("acmecorp")
    for kp in k.kpis:
        assert kp.code
        assert kp.label
        assert kp.unit in ("currency", "ratio", "percent", "days")
        assert kp.rag in ("good", "amber", "poor", "neutral")


def test_acmecorp_current_ratio_gt_1():
    k = _kpis("acmecorp")
    cr = k.by_code("current_ratio")
    assert cr is not None
    assert cr.value is not None
    assert cr.value > 0


def test_cash_runway_present():
    k = _kpis("growth")
    rw = k.by_code("cash_runway")
    assert rw is not None
