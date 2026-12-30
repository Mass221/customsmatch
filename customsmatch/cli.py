"""Command-line interface for CustomsMatch."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .parsers import parse_document
from .reconciler import reconcile_documents
from .reports import export_excel_report, export_html_report, print_console_report


def _cmd_check(args: argparse.Namespace) -> int:
    inv_doc = parse_document(args.invoice, doc_type="commercial_invoice")
    pl_doc = parse_document(args.packing_list, doc_type="packing_list")

    for doc in (inv_doc, pl_doc):
        for w in doc.warnings:
            print(f"[PARSER WARNING] {Path(doc.file_path).name}: {w}", file=sys.stderr)

    report = reconcile_documents(
        inv_doc,
        pl_doc,
        weight_tolerance_kg=args.weight_tolerance,
        qty_tolerance=args.qty_tolerance,
        amount_tolerance=args.amount_tolerance,
    )

    print_console_report(report, use_color=not args.no_color)

    if args.html:
        out_html = export_html_report(report, args.html)
        print(f"  HTML report saved  : {out_html}")
    if args.excel:
        out_xlsx = export_excel_report(report, args.excel)
        print(f"  Excel report saved : {out_xlsx}")
    if args.json:
        out_json = Path(args.json)
        out_json.parent.mkdir(parents=True, exist_ok=True)
        out_json.write_text(json.dumps(report.to_dict(), indent=2), encoding="utf-8")
        print(f"  JSON report saved  : {out_json}")

    if report.verdict == "DO_NOT_FILE" and args.fail_on_critical:
        return 2
    return 0


def _cmd_init_samples(args: argparse.Namespace) -> int:
    from .sample_gen import generate_samples

    paths = generate_samples(args.output_dir)
    print(f"Generated {len(paths)} sample PDFs in '{args.output_dir}':")
    for name, p in paths.items():
        print(f"  - {name}: {p}")
    return 0


def _cmd_demo(args: argparse.Namespace) -> int:
    from .sample_gen import generate_samples

    out_dir = Path(args.output_dir)
    samples = generate_samples(out_dir / "samples")
    args.invoice = str(samples["invoice_discrepancies"])
    args.packing_list = str(samples["packing_list_discrepancies"])
    args.html = str(out_dir / "demo_report.html")
    args.excel = str(out_dir / "demo_report.xlsx")
    args.json = str(out_dir / "demo_report.json")
    args.fail_on_critical = False
    return _cmd_check(args)


def _cmd_ui(args: argparse.Namespace) -> int:
    from .ui import run_ui

    run_ui(host=args.host, port=args.port, open_browser=not args.no_browser)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="customsmatch",
        description="Cross-check Commercial Invoices against Packing Lists before customs filing.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_check = sub.add_parser("check", help="Reconcile a Commercial Invoice and Packing List pair.")
    p_check.add_argument("--invoice", "-i", required=True, help="Path to Commercial Invoice (.pdf, .csv, .xlsx)")
    p_check.add_argument("--packing-list", "-p", required=True, help="Path to Packing List (.pdf, .csv, .xlsx)")
    p_check.add_argument("--html", help="Output path for standalone HTML audit report")
    p_check.add_argument("--excel", help="Output path for formatted Excel (.xlsx) workbook")
    p_check.add_argument("--json", help="Output path for machine-readable JSON report")
    p_check.add_argument("--weight-tolerance", type=float, default=0.25, help="Allowed weight diff in kg (default: 0.25)")
    p_check.add_argument("--qty-tolerance", type=float, default=0.001, help="Allowed quantity diff (default: 0.001)")
    p_check.add_argument("--amount-tolerance", type=float, default=0.05, help="Allowed amount diff (default: 0.05)")
    p_check.add_argument("--no-color", action="store_true", help="Disable ANSI colors in terminal output")
    p_check.add_argument("--fail-on-critical", action="store_true", help="Exit with code 2 when verdict is DO_NOT_FILE")
    p_check.set_defaults(func=_cmd_check)

    p_ui = sub.add_parser("ui", help="Start the local web UI (127.0.0.1) for drag-and-drop checking.")
    p_ui.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1)")
    p_ui.add_argument("--port", type=int, default=8765, help="Bind port (default: 8765)")
    p_ui.add_argument("--no-browser", action="store_true", help="Do not auto-open the browser")
    p_ui.set_defaults(func=_cmd_ui)

    p_samples = sub.add_parser("init-samples", help="Generate sample Commercial Invoice & Packing List PDFs.")
    p_samples.add_argument("--output-dir", "-o", default="samples", help="Directory for sample PDFs")
    p_samples.set_defaults(func=_cmd_init_samples)

    p_demo = sub.add_parser("demo", help="Generate sample PDFs and run a full reconciliation demo.")
    p_demo.add_argument("--output-dir", "-o", default=".", help="Directory for demo outputs")
    p_demo.add_argument("--weight-tolerance", type=float, default=0.25)
    p_demo.add_argument("--qty-tolerance", type=float, default=0.001)
    p_demo.add_argument("--amount-tolerance", type=float, default=0.05)
    p_demo.add_argument("--no-color", action="store_true")
    p_demo.set_defaults(func=_cmd_demo)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
