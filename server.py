"""Day 13. Local Flask server for the management accounts pack.

Bound to 127.0.0.1:1013 by default.

Routes:
  GET  /                              renders index.html, sets CSRF cookie
  GET  /api/status                    env + samples + cost log
  GET  /api/samples                   list bundled samples
  GET  /api/samples/<id>              fetch a sample's parsed-TB JSON
  POST /api/analyse                   accepts uploaded .xlsx OR sample id
  POST /api/export                    write XLSX + 4 CSVs for a cached run
  GET  /api/runs                      cost-log entries
  GET  /api/runs/<id>                 re-open cached run
  GET  /api/charts/<run_id>/<name>    chart PNG
  GET  /api/download/<filename>       download from outputs/
  POST /api/shutdown                  debug only
  GET  /favicon.ico
"""
from __future__ import annotations

import argparse
import logging
import logging.handlers
import os
import re
import secrets
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from cost_log import CostLog
from csv_writer import (
    write_bs_csv,
    write_cf_csv,
    write_kpi_csv,
    write_pl_csv,
    write_yoy_csv,
)
from excel_writer import write_workbook, write_yoy_workbook
from flask import Flask, abort, jsonify, make_response, render_template, request, send_file
from pipeline import analyse_dict, analyse_workbook, analyse_yoy
from run_cache import RunCache
from tb_schema import TrialBalanceError, parse_tb
from werkzeug.utils import safe_join, secure_filename

from shared.config import DEEPSEEK_API_KEY

HERE = Path(__file__).resolve().parent
SAMPLE_DIR = HERE / "sample_data"
OUTPUTS = HERE / "outputs"
CHART_OUTPUTS = OUTPUTS / "charts"
LOGS = HERE / "logs"
UPLOADS = HERE / "uploads"

SAMPLES: dict[str, dict] = {
    "acmecorp": {
        "label": "Acme Software Ltd. Steady SaaS company. 4 departments, "
                 "modest growth, balance sheet healthy.",
    },
    "distress": {
        "label": "Distress Devices Ltd. Negative EBITDA, falling revenue, "
                 "stretching payables, accumulated losses.",
    },
    "growth": {
        "label": "Growth SaaS Ltd. High-growth subscription business, "
                 "doubling marketing spend, deferred revenue building.",
    },
}

# Prior-year (FY25) baselines for the YoY comparison flow.
PRIOR_SAMPLES: dict[str, dict] = {
    "acmecorp_prior": {
        "label": "Acme Software Ltd, July 2025. Synthetic FY25 baseline "
                 "(85% of FY26 with seeded jitter) for comparing to "
                 "the acmecorp current sample.",
    },
    "growth_prior": {
        "label": "Growth SaaS Ltd, July 2025. Synthetic FY25 baseline "
                 "(62% of FY26 with seeded jitter) for comparing to "
                 "the growth current sample.",
    },
}

CSRF_COOKIE_NAME = "csrf_token"
CSRF_HEADER_NAME = "X-CSRF-Token"
MAX_REQUEST_BYTES = 4 * 1024 * 1024   # 4 MB cap for uploaded workbooks

app = Flask(
    __name__,
    template_folder=str(HERE / "templates"),
    static_folder=str(HERE / "static"),
)
app.config["MAX_CONTENT_LENGTH"] = MAX_REQUEST_BYTES

_analyse_lock = threading.Lock()
_cost_log = CostLog(OUTPUTS / "runs.jsonl")
_run_cache = RunCache(OUTPUTS / "runs")


# ---- Logging ---------------------------------------------------------

LOGS.mkdir(parents=True, exist_ok=True)
UPLOADS.mkdir(parents=True, exist_ok=True)
_handler = logging.handlers.RotatingFileHandler(
    LOGS / "server.log", maxBytes=512_000, backupCount=3, encoding="utf-8",
)
_handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
logging.basicConfig(level=logging.INFO, handlers=[_handler, logging.StreamHandler()])
log = logging.getLogger("day13.server")


def _env_key_ok() -> bool:
    return bool(DEEPSEEK_API_KEY) and not DEEPSEEK_API_KEY.startswith("sk-placeholder")


def _ensure_csrf_cookie(resp):
    if not request.cookies.get(CSRF_COOKIE_NAME):
        resp.set_cookie(
            CSRF_COOKIE_NAME, secrets.token_urlsafe(24),
            samesite="Strict", httponly=False, secure=False, max_age=24 * 3600,
        )
    return resp


def _csrf_check() -> bool:
    cookie = request.cookies.get(CSRF_COOKIE_NAME, "")
    header = request.headers.get(CSRF_HEADER_NAME, "")
    return bool(cookie) and secrets.compare_digest(cookie, header)


def _samples_for_template(*, prior: bool = False):
    src = PRIOR_SAMPLES if prior else SAMPLES
    out = []
    for sid, meta in src.items():
        if (SAMPLE_DIR / f"sample_{sid}.xlsx").exists():
            out.append({"id": sid, "label": meta["label"]})
    return out


def _resolve_sample_path(sid: str) -> Path | None:
    """Return the on-disk path for a current OR prior sample id."""
    sid = (sid or "").strip().lower()
    if sid in SAMPLES or sid in PRIOR_SAMPLES:
        p = SAMPLE_DIR / f"sample_{sid}.xlsx"
        return p if p.is_file() else None
    return None


def _scrub_error(exc: Exception) -> str:
    raw = f"{type(exc).__name__}: {exc}".replace("\\", "/")
    raw = re.sub(r"sk-[a-zA-Z0-9_\-]{8,}", "sk-[redacted]", raw)
    raw = re.sub(r"[A-Za-z]:/[^\s]+", "[path]", raw)
    return raw[:300]


def _safe_run_id(rid: str) -> bool:
    return bool(rid) and len(rid) <= 64 and rid.replace("-", "").replace("_", "").isalnum()


# ---- Routes ----------------------------------------------------------

@app.route("/")
def index():
    resp = make_response(render_template(
        "index.html",
        env_key_ok=_env_key_ok(),
        samples=_samples_for_template(),
        prior_samples=_samples_for_template(prior=True),
    ))
    return _ensure_csrf_cookie(resp)


@app.route("/api/status")
def api_status():
    s = _cost_log.summary()
    return jsonify(
        env_key_ok=_env_key_ok(),
        samples=_samples_for_template(),
        prior_samples=_samples_for_template(prior=True),
        cost_log={
            "runs": s.runs, "cost_usd_total": s.cost_usd_total,
            "last_run_at": s.last_run_at,
            "cost_usd_30d": s.cost_usd_30d, "runs_30d": s.runs_30d,
        },
    )


@app.route("/api/samples")
def api_samples_list():
    return jsonify(
        samples=_samples_for_template(),
        prior_samples=_samples_for_template(prior=True),
    )


@app.route("/api/samples/<sid>")
def api_sample(sid: str):
    p = _resolve_sample_path(sid)
    if p is None:
        return jsonify(error=f"Unknown sample: {sid}"), 404
    try:
        tb = parse_tb(p)
    except TrialBalanceError as e:
        return jsonify(error=f"Sample invalid: {e}"), 500
    return jsonify(tb.to_dict())


@app.route("/api/analyse", methods=["POST"])
def api_analyse():
    if not _csrf_check():
        return jsonify(error="CSRF token missing or invalid."), 403
    if not _analyse_lock.acquire(blocking=False):
        return jsonify(error="Another analysis is already running."), 429

    try:
        skip_ai = False
        sample_id = ""
        # Two paths: JSON body with {sample, skip_ai} OR multipart upload
        if request.is_json:
            body = request.get_json(silent=True) or {}
            sample_id = (body.get("sample") or "").strip().lower()
            skip_ai = bool(body.get("skip_ai") or False)
            tb_payload = body.get("tb")
            if sample_id:
                p = SAMPLE_DIR / f"sample_{sample_id}.xlsx"
                if not p.is_file():
                    return jsonify(error=f"Sample missing: {sample_id}"), 404
                try:
                    result = analyse_workbook(p, skip_ai=skip_ai)
                except (TrialBalanceError, ValueError) as e:
                    return jsonify(error=str(e)), 422
            elif tb_payload:
                try:
                    result = analyse_dict(tb_payload, skip_ai=skip_ai)
                except (TrialBalanceError, ValueError) as e:
                    return jsonify(error=str(e)), 422
            else:
                return jsonify(error="Provide either 'sample' or 'tb' in JSON."), 400
        else:
            # multipart upload
            f = request.files.get("workbook")
            if not f or not f.filename:
                return jsonify(error="No workbook uploaded."), 400
            if not f.filename.lower().endswith(".xlsx"):
                return jsonify(error="Workbook must be .xlsx."), 400
            skip_ai = (request.form.get("skip_ai") or "").lower() in ("1", "true", "yes", "on")
            up_path = UPLOADS / secure_filename(f.filename)
            f.save(up_path)
            try:
                result = analyse_workbook(up_path, skip_ai=skip_ai)
            except (TrialBalanceError, ValueError) as e:
                return jsonify(error=str(e)), 422

        payload = result.to_dict()
        try:
            _run_cache.save(result.run_id, payload)
        except Exception:
            log.exception("run cache save failed")

        try:
            h = result.pl.headline
            _cost_log.append(
                company=result.tb.metadata.company,
                period=result.tb.metadata.period,
                currency=result.tb.metadata.currency,
                revenue=h.revenue,
                ebitda=h.ebitda,
                net_income=h.net_income,
                bs_balanced=result.bs.is_balanced,
                cost_usd=float(result.commentary.get("cost_usd", 0) or 0),
                model=result.commentary.get("model", ""),
                elapsed_ms=result.elapsed_ms,
                skipped_ai=skip_ai,
            )
        except Exception:
            log.exception("cost log append failed")

        return jsonify(payload)
    except Exception as e:
        log.exception("analyse failed")
        return jsonify(error=f"Internal error: {_scrub_error(e)}"), 500
    finally:
        try:
            _analyse_lock.release()
        except RuntimeError:
            pass


@app.route("/api/compare", methods=["POST"])
def api_compare():
    """YoY comparison: accepts two trial balances (current + prior year).

    Two input modes:
      - JSON body: {current_sample, prior_sample, skip_ai}
        OR        {current_tb, prior_tb, skip_ai}
      - multipart: workbook (current) + workbook_prior (prior) + skip_ai
    """
    if not _csrf_check():
        return jsonify(error="CSRF token missing or invalid."), 403
    if not _analyse_lock.acquire(blocking=False):
        return jsonify(error="Another analysis is already running."), 429

    try:
        skip_ai = False
        if request.is_json:
            body = request.get_json(silent=True) or {}
            skip_ai = bool(body.get("skip_ai") or False)
            current_input = None
            prior_input = None

            cur_sample = (body.get("current_sample") or "").strip().lower()
            pri_sample = (body.get("prior_sample") or "").strip().lower()
            if cur_sample:
                p = _resolve_sample_path(cur_sample)
                if p is None:
                    return jsonify(error=f"Unknown current sample: {cur_sample}"), 404
                current_input = p
            elif body.get("current_tb"):
                current_input = body["current_tb"]

            if pri_sample:
                p = _resolve_sample_path(pri_sample)
                if p is None:
                    return jsonify(error=f"Unknown prior sample: {pri_sample}"), 404
                prior_input = p
            elif body.get("prior_tb"):
                prior_input = body["prior_tb"]

            if current_input is None or prior_input is None:
                return jsonify(error="Provide both current_sample/current_tb AND prior_sample/prior_tb."), 400
        else:
            # multipart
            f_cur = request.files.get("workbook")
            f_pri = request.files.get("workbook_prior")
            if not f_cur or not f_pri:
                return jsonify(error="Upload both 'workbook' (current) and 'workbook_prior'."), 400
            for f in (f_cur, f_pri):
                if not f.filename.lower().endswith(".xlsx"):
                    return jsonify(error="Both workbooks must be .xlsx."), 400
            skip_ai = (request.form.get("skip_ai") or "").lower() in ("1", "true", "yes", "on")
            cur_path = UPLOADS / secure_filename("current_" + f_cur.filename)
            pri_path = UPLOADS / secure_filename("prior_" + f_pri.filename)
            f_cur.save(cur_path)
            f_pri.save(pri_path)
            current_input = cur_path
            prior_input = pri_path

        try:
            result = analyse_yoy(
                current_input, prior_input, skip_ai=skip_ai,
            )
        except (TrialBalanceError, ValueError) as e:
            # Includes YoYError (subclass of ValueError)
            return jsonify(error=str(e)), 422

        payload = result.to_dict()
        try:
            _run_cache.save(result.run_id, payload)
        except Exception:
            log.exception("YoY run cache save failed")

        try:
            h = result.yoy.headline
            _cost_log.append(
                kind="yoy",
                company=result.yoy.metadata_curr.get("company", ""),
                period_curr=result.yoy.metadata_curr.get("period", ""),
                period_prior=result.yoy.metadata_prior.get("period", ""),
                currency=result.yoy.metadata_curr.get("currency", ""),
                revenue_delta=h.revenue_delta,
                ebitda_delta=h.ebitda_delta,
                cost_usd=float(result.commentary.get("cost_usd", 0) or 0),
                model=result.commentary.get("model", ""),
                elapsed_ms=result.elapsed_ms,
                skipped_ai=skip_ai,
            )
        except Exception:
            log.exception("YoY cost log append failed")

        return jsonify(payload)
    except Exception as e:
        log.exception("YoY analyse failed")
        return jsonify(error=f"Internal error: {_scrub_error(e)}"), 500
    finally:
        try:
            _analyse_lock.release()
        except RuntimeError:
            pass


@app.route("/api/export", methods=["POST"])
def api_export():
    if not _csrf_check():
        return jsonify(error="CSRF token missing or invalid."), 403
    rid = (request.form.get("run_id") or "").strip()
    if not _safe_run_id(rid):
        return jsonify(error="Invalid run id."), 400
    payload = _run_cache.get(rid)
    if payload is None:
        return jsonify(error="Run not cached."), 404
    chart_paths = {}
    for name in ("revenue_trend", "dept_contribution", "kpi_rag", "yoy_trend"):
        p = CHART_OUTPUTS / rid / f"{name}.png"
        if p.is_file():
            chart_paths[name] = p

    # YoY payloads have a top-level "yoy" key + "current"/"prior" sub-results.
    is_yoy = "yoy" in payload and "current" in payload
    try:
        if is_yoy:
            xlsx = write_yoy_workbook(payload, OUTPUTS, chart_paths=chart_paths)
            yoy_csv = write_yoy_csv(payload, OUTPUTS)
            return jsonify(
                xlsx=xlsx.name,
                yoy_csv=yoy_csv.name,
            )
        xlsx = write_workbook(payload, OUTPUTS, chart_paths=chart_paths)
        pl_csv = write_pl_csv(payload, OUTPUTS)
        bs_csv = write_bs_csv(payload, OUTPUTS)
        cf_csv = write_cf_csv(payload, OUTPUTS)
        kpi_csv = write_kpi_csv(payload, OUTPUTS)
    except Exception as e:
        log.exception("export failed")
        return jsonify(error=f"Export failed: {_scrub_error(e)}"), 500
    return jsonify(
        xlsx=xlsx.name,
        pl_csv=pl_csv.name,
        bs_csv=bs_csv.name,
        cf_csv=cf_csv.name,
        kpi_csv=kpi_csv.name,
    )


@app.route("/api/runs")
def api_runs_list():
    entries = _cost_log.entries(limit=200)
    out = []
    for e in entries:
        eid = e.get("id")
        cached = bool(eid) and (_run_cache.root / f"{eid}.json").is_file()
        out.append({**e, "cached": cached})
    return jsonify(entries=out)


@app.route("/api/runs/<run_id>")
def api_run_get(run_id: str):
    if not _safe_run_id(run_id):
        return jsonify(error="Invalid run id."), 400
    payload = _run_cache.get(run_id)
    if payload is None:
        return jsonify(error="Run not cached."), 404
    return jsonify(payload)


@app.route("/api/charts/<run_id>/<name>")
def api_chart(run_id: str, name: str):
    if not _safe_run_id(run_id):
        abort(400)
    if name not in {
        "revenue_trend.png", "dept_contribution.png", "kpi_rag.png",
        "yoy_trend.png",
    }:
        abort(400)
    safe = safe_join(str(CHART_OUTPUTS), run_id, name)
    if not safe or not Path(safe).is_file():
        abort(404)
    return send_file(safe, mimetype="image/png")


@app.route("/api/download/<filename>")
def api_download(filename: str):
    safe = safe_join(str(OUTPUTS), secure_filename(filename))
    if not safe or not Path(safe).is_file():
        abort(404)
    return send_file(safe, as_attachment=True)


@app.errorhandler(413)
def too_large(_e):
    return jsonify(
        error=f"Request exceeds {MAX_REQUEST_BYTES // (1024 * 1024)} MB cap."
    ), 413


@app.route("/api/shutdown", methods=["POST"])
def api_shutdown():
    if not (app.debug or os.getenv("DAY13_ALLOW_SHUTDOWN") == "1"):
        return jsonify(error="Shutdown is disabled."), 403
    func = request.environ.get("werkzeug.server.shutdown")
    if func is None:
        os._exit(0)
    func()
    return jsonify(stopped=True)


@app.route("/favicon.ico")
def favicon():
    p = HERE / "static" / "favicon.svg"
    if p.is_file():
        return send_file(p)
    return ("", 204)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=int(os.getenv("DAY13_PORT", "1013")))
    p.add_argument("--debug", action="store_true")
    args = p.parse_args(argv)

    log.info("Day 13 Management Accounts pack starting on http://%s:%s", args.host, args.port)
    app.run(host=args.host, port=args.port, debug=args.debug, use_reloader=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
