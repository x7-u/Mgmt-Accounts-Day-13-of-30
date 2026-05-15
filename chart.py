"""Day 13. Charts for the management accounts pack.

Three PNGs per run:
  1. revenue_trend.png        revenue + EBITDA + net income, current vs prior vs budget
  2. dept_contribution.png    departmental revenue + contribution stacked bars
  3. kpi_rag.png              KPI status bars (RAG colour, value vs comparator)

Bauhaus-influenced palette: black ink on canvas, Bauhaus red, Bauhaus
yellow, Bauhaus blue. Heavy slab-style sans labels.
"""
from __future__ import annotations

import logging
from pathlib import Path

import matplotlib

matplotlib.use("Agg")  # required before pyplot import in non-main threads

import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

log = logging.getLogger(__name__)

# Bauhaus / constructivist palette
CANVAS    = "#FBF9F2"
INK       = "#101010"
RED       = "#E5253D"
YELLOW    = "#F7D14B"
BLUE      = "#2657AE"
GREY      = "#8E8E8E"
GREY_LITE = "#D9D6CC"

GOOD = "#3C8C5B"
WARN = "#E6A23C"
POOR = "#E5253D"

plt.rcParams.update({
    "font.family": "DejaVu Sans",
    "font.size": 11,
    "axes.titlesize": 13,
    "axes.titleweight": "bold",
    "axes.labelsize": 11,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "axes.edgecolor": INK,
    "axes.linewidth": 1.4,
    "axes.facecolor": CANVAS,
    "figure.facecolor": CANVAS,
    "savefig.facecolor": CANVAS,
    "xtick.color": INK,
    "ytick.color": INK,
    "axes.labelcolor": INK,
    "axes.titlecolor": INK,
    "grid.color": GREY_LITE,
    "grid.linewidth": 0.7,
})


def render_revenue_trend(
    *,
    revenue: float, revenue_pm: float, revenue_budget: float,
    ebitda: float, ebitda_pm: float, ebitda_budget: float,
    net_income: float, net_income_pm: float, net_income_budget: float,
    currency: str,
    out_path: Path,
) -> None:
    fig, ax = plt.subplots(figsize=(9, 4.6), dpi=140)
    metrics = ["Revenue", "EBITDA", "Net income"]
    curr = np.array([revenue, ebitda, net_income])
    prior = np.array([revenue_pm, ebitda_pm, net_income_pm])
    budget = np.array([revenue_budget, ebitda_budget, net_income_budget])
    x = np.arange(len(metrics))
    width = 0.27

    ax.bar(x - width, prior,  width, color=GREY,   label="Prior month",
           edgecolor=INK, linewidth=1.0)
    ax.bar(x,          curr,  width, color=RED,    label="Current",
           edgecolor=INK, linewidth=1.4)
    ax.bar(x + width,  budget, width, color=BLUE,   label="Budget",
           edgecolor=INK, linewidth=1.0)

    ax.set_xticks(x)
    ax.set_xticklabels(metrics)
    ax.set_ylabel(f"Amount ({currency})")
    ax.set_title("Revenue, EBITDA, net income: current vs prior vs budget")
    ax.axhline(0, color=INK, linewidth=1.0)
    ax.grid(axis="y", linestyle="--", linewidth=0.6)
    ax.legend(frameon=False, loc="upper right")

    fig.tight_layout()
    fig.savefig(out_path)
    plt.close(fig)


def render_dept_contribution(
    *, departments: list[dict], currency: str, out_path: Path,
) -> None:
    if not departments:
        # blank placeholder
        fig, ax = plt.subplots(figsize=(9, 4.6), dpi=140)
        ax.text(0.5, 0.5, "no department breakdown", ha="center", va="center",
                color=GREY, fontsize=14)
        ax.set_axis_off()
        fig.savefig(out_path)
        plt.close(fig)
        return

    departments = list(departments)
    departments.sort(key=lambda d: -(d.get("revenue") or 0))
    labels = [d["department"] for d in departments]
    revenue = np.array([d["revenue"] for d in departments])
    contribution = np.array([d["contribution"] for d in departments])

    fig, ax = plt.subplots(figsize=(9, 5.0), dpi=140)
    y = np.arange(len(labels))
    height = 0.38
    ax.barh(y - height / 2, revenue, height,
            color=YELLOW, edgecolor=INK, linewidth=1.2,
            label="Revenue")
    ax.barh(y + height / 2, contribution, height,
            color=RED, edgecolor=INK, linewidth=1.2,
            label="Contribution")
    ax.set_yticks(y)
    ax.set_yticklabels(labels)
    ax.invert_yaxis()
    ax.set_xlabel(f"Amount ({currency})")
    ax.set_title("Per-department revenue and contribution")
    ax.axvline(0, color=INK, linewidth=1.0)
    ax.grid(axis="x", linestyle="--", linewidth=0.6)
    ax.legend(frameon=False, loc="lower right")
    fig.tight_layout()
    fig.savefig(out_path)
    plt.close(fig)


_RAG = {"good": GOOD, "amber": WARN, "poor": POOR, "neutral": GREY}


def render_yoy_revenue_trend(
    *,
    revenue_curr: float, revenue_prior: float,
    ebitda_curr: float, ebitda_prior: float,
    ni_curr: float, ni_prior: float,
    currency: str,
    out_path: Path,
    label_curr: str = "current",
    label_prior: str = "prior",
) -> None:
    """Year-over-year paired bars: revenue / EBITDA / NI, current vs prior."""
    fig, ax = plt.subplots(figsize=(9, 4.8), dpi=140)
    metrics = ["Revenue", "EBITDA", "Net income"]
    curr = np.array([revenue_curr, ebitda_curr, ni_curr])
    prior = np.array([revenue_prior, ebitda_prior, ni_prior])
    x = np.arange(len(metrics))
    width = 0.36

    ax.bar(x - width / 2, prior, width, color=GREY,
           label=label_prior, edgecolor=INK, linewidth=1.0)
    ax.bar(x + width / 2, curr,  width, color=RED,
           label=label_curr, edgecolor=INK, linewidth=1.4)

    # Annotate YoY %
    for i, (c, p) in enumerate(zip(curr, prior)):
        if p == 0:
            continue
        pct = (c - p) / abs(p) * 100
        ymax = max(c, p) + max(abs(curr.max()), abs(prior.max())) * 0.04
        ax.text(x[i], ymax, f"{pct:+.1f}%",
                ha="center", va="bottom",
                fontsize=11, fontweight="bold",
                color=BLUE if pct >= 0 else RED)

    ax.set_xticks(x)
    ax.set_xticklabels(metrics)
    ax.set_ylabel(f"Amount ({currency})")
    ax.set_title("Year-over-year: revenue, EBITDA, net income")
    ax.axhline(0, color=INK, linewidth=1.0)
    ax.grid(axis="y", linestyle="--", linewidth=0.6)
    ax.legend(frameon=False, loc="upper right")
    fig.tight_layout()
    fig.savefig(out_path)
    plt.close(fig)


def render_kpi_rag(*, kpis: list[dict], out_path: Path) -> None:
    if not kpis:
        fig, ax = plt.subplots(figsize=(9, 5), dpi=140)
        ax.text(0.5, 0.5, "no kpis", ha="center", va="center",
                color=GREY, fontsize=14)
        ax.set_axis_off()
        fig.savefig(out_path)
        plt.close(fig)
        return

    labels = [k["label"] for k in kpis]
    deltas = []
    for k in kpis:
        v = k.get("delta_pct")
        if v is None and k.get("delta") is not None and k.get("comparator_value"):
            try:
                v = k["delta"] / abs(k["comparator_value"])
            except (TypeError, ZeroDivisionError):
                v = 0
        deltas.append(v if v is not None else 0)
    colours = [_RAG.get(k.get("rag", "neutral"), GREY) for k in kpis]

    fig, ax = plt.subplots(figsize=(9, max(3.5, len(labels) * 0.42)), dpi=140)
    y = np.arange(len(labels))
    ax.barh(y, [d * 100 for d in deltas], color=colours,
            edgecolor=INK, linewidth=1.0)
    ax.set_yticks(y)
    ax.set_yticklabels(labels)
    ax.invert_yaxis()
    ax.set_xlabel("Delta vs comparator (%)")
    ax.set_title("KPI variance vs comparator (RAG)")
    ax.axvline(0, color=INK, linewidth=1.0)
    ax.grid(axis="x", linestyle="--", linewidth=0.6)
    fig.tight_layout()
    fig.savefig(out_path)
    plt.close(fig)
