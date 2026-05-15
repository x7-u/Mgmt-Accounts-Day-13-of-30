"""Day 13. CLI for the management accounts pack.

Usage:
  python day-13-mgmt-accounts/main.py --sample acmecorp --skip-ai
  python day-13-mgmt-accounts/main.py --workbook path/to/tb.xlsx
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from csv_writer import write_bs_csv, write_cf_csv, write_kpi_csv, write_pl_csv
from excel_writer import write_workbook
from pipeline import analyse_workbook

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("day13.main")

HERE = Path(__file__).resolve().parent
SAMPLE_DIR = HERE / "sample_data"
OUTPUTS = HERE / "outputs"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Day 13 management accounts CLI.")
    p.add_argument("--sample", help="bundled sample id: acmecorp / distress / growth")
    p.add_argument("--workbook", help="path to a trial-balance .xlsx")
    p.add_argument("--skip-ai", action="store_true",
                   help="use deterministic fallback commentary (no DeepSeek call)")
    p.add_argument("--no-charts", action="store_true",
                   help="skip chart rendering")
    p.add_argument("--export", action="store_true",
                   help="write workbook + 4 CSVs to outputs/")
    p.add_argument("--json-out", help="dump to_dict() to this path as JSON")
    args = p.parse_args(argv)

    if args.sample and args.workbook:
        p.error("provide --sample OR --workbook, not both")
    if not args.sample and not args.workbook:
        p.error("provide --sample <id> or --workbook <path>")

    if args.sample:
        wb = SAMPLE_DIR / f"sample_{args.sample}.xlsx"
        if not wb.is_file():
            p.error(f"sample not found: {wb.name}")
    else:
        wb = Path(args.workbook)
        if not wb.is_file():
            p.error(f"workbook not found: {wb}")

    res = analyse_workbook(
        wb, skip_ai=args.skip_ai, render_charts=not args.no_charts,
    )
    d = res.to_dict()

    h = d["pl"]["headline"]
    bs = d["bs"]
    cf = d["cf"]
    print()
    print(f"  Run id:       {d['run_id']}")
    print(f"  Company:      {d['metadata']['company']}")
    print(f"  Period:       {d['metadata']['period_label']}")
    print(f"  Currency:     {d['metadata']['currency']}")
    print(f"  Revenue:      {h['revenue']:>16,.0f}")
    print(f"  EBITDA:       {h['ebitda']:>16,.0f}")
    print(f"  Net income:   {h['net_income']:>16,.0f}")
    print(f"  Total assets: {bs['total_assets']:>16,.0f}  balanced: {bs['is_balanced']}")
    print(f"  Cash (BS):    {cf['closing_cash_balance_sheet']:>16,.0f}  recon: {cf['cash_reconciliation_diff']:>+10,.2f}")
    print()
    print("  Commentary:")
    print(f"    {d['commentary'].get('headline', '')}")
    print()
    if d.get("warnings"):
        print("  Warnings:")
        for w in d["warnings"]:
            print(f"    - {w}")

    if args.export:
        xlsx = write_workbook(d, OUTPUTS, chart_paths=res.chart_paths)
        pl_csv = write_pl_csv(d, OUTPUTS)
        bs_csv = write_bs_csv(d, OUTPUTS)
        cf_csv = write_cf_csv(d, OUTPUTS)
        kpi_csv = write_kpi_csv(d, OUTPUTS)
        print(f"  Wrote: {xlsx.name}")
        print(f"         {pl_csv.name}")
        print(f"         {bs_csv.name}")
        print(f"         {cf_csv.name}")
        print(f"         {kpi_csv.name}")

    if args.json_out:
        Path(args.json_out).write_text(json.dumps(d, indent=2, default=str), encoding="utf-8")
        print(f"  Wrote: {args.json_out}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
