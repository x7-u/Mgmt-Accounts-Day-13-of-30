"""Day 13. CSV writers for the management accounts pack.

Four CSVs per run, all utf-8-sig:
  - pl.csv          one row per P&L line
  - bs.csv          one row per BS line
  - cf.csv          one row per cash flow line (with section)
  - kpi.csv         one row per KPI
"""
from __future__ import annotations

import csv
from pathlib import Path


def _strip_filename(s: str) -> str:
    out = []
    for ch in s:
        if ch.isalnum() or ch in "._-":
            out.append(ch)
        elif ch.isspace():
            out.append("_")
    return "".join(out) or "untitled"


def _safe_str(v) -> str:
    if v is None:
        return ""
    if isinstance(v, str):
        # CSV-injection defence: prefix dangerous leads with apostrophe
        if v[:1] in ("=", "+", "-", "@"):
            return "'" + v
        return v
    return str(v)


def write_pl_csv(result_dict: dict, out_dir: Path) -> Path:
    """Write the P&L lines CSV. result_dict is AnalysisResult.to_dict()."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    rid = result_dict.get("run_id", "norun")
    period = _strip_filename(
        result_dict.get("metadata", {}).get("period", "period")
    )
    out_path = out_dir / f"pl_{period}_{rid}.csv"
    cols = [
        "gl_code", "name", "category", "department",
        "current_amount", "prior_month_amount", "budget_amount",
        "variance_pm", "variance_budget",
        "variance_pm_pct", "variance_budget_pct",
    ]
    rows = result_dict.get("pl", {}).get("lines", [])
    with out_path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(cols)
        for r in rows:
            w.writerow([_safe_str(r.get(c)) for c in cols])
    return out_path


def write_bs_csv(result_dict: dict, out_dir: Path) -> Path:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    rid = result_dict.get("run_id", "norun")
    period = _strip_filename(
        result_dict.get("metadata", {}).get("period", "period")
    )
    out_path = out_dir / f"bs_{period}_{rid}.csv"
    cols = ["gl_code", "name", "category", "current_amount",
            "prior_month_amount", "variance_pm"]
    rows = result_dict.get("bs", {}).get("lines", [])
    with out_path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(cols)
        for r in rows:
            w.writerow([_safe_str(r.get(c)) for c in cols])
    return out_path


def write_cf_csv(result_dict: dict, out_dir: Path) -> Path:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    rid = result_dict.get("run_id", "norun")
    period = _strip_filename(
        result_dict.get("metadata", {}).get("period", "period")
    )
    out_path = out_dir / f"cf_{period}_{rid}.csv"
    cols = ["section", "label", "amount"]
    rows = result_dict.get("cf", {}).get("lines", [])
    with out_path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(cols)
        for r in rows:
            w.writerow([_safe_str(r.get(c)) for c in cols])
    return out_path


def write_kpi_csv(result_dict: dict, out_dir: Path) -> Path:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    rid = result_dict.get("run_id", "norun")
    period = _strip_filename(
        result_dict.get("metadata", {}).get("period", "period")
    )
    out_path = out_dir / f"kpi_{period}_{rid}.csv"
    cols = ["code", "label", "value", "unit",
            "comparator_label", "comparator_value",
            "delta", "delta_pct", "rag"]
    rows = result_dict.get("kpis", {}).get("kpis", [])
    with out_path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(cols)
        for r in rows:
            w.writerow([_safe_str(r.get(c)) for c in cols])
    return out_path


def write_yoy_csv(yoy_dict: dict, out_dir: Path) -> Path:
    """One row per matched account, side-by-side current vs prior with delta."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    rid = yoy_dict.get("run_id", "norun")
    md_c = yoy_dict.get("yoy", {}).get("metadata_curr") or yoy_dict.get("metadata_curr") or {}
    md_p = yoy_dict.get("yoy", {}).get("metadata_prior") or yoy_dict.get("metadata_prior") or {}
    period_c = _strip_filename(md_c.get("period", "current"))
    period_p = _strip_filename(md_p.get("period", "prior"))
    out_path = out_dir / f"yoy_{period_p}_to_{period_c}_{rid}.csv"
    cols = ["gl_code", "name", "category", "department",
            "current_amount", "prior_year_amount", "yoy_delta",
            "yoy_pct", "status"]
    yoy = yoy_dict.get("yoy") or yoy_dict
    rows = yoy.get("lines", [])
    with out_path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(cols)
        for r in rows:
            w.writerow([_safe_str(r.get(c)) for c in cols])
    return out_path
