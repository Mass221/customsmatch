"""Crisp terminal summary output for CLI usage."""

from __future__ import annotations

from pathlib import Path

from ..models import ReconciliationReport, Severity

RED = "\033[91m"
AMBER = "\033[93m"
GREEN = "\033[92m"
CYAN = "\033[96m"
BOLD = "\033[1m"
DIM = "\033[2m"
RESET = "\033[0m"


def print_console_report(report: ReconciliationReport, use_color: bool = True) -> None:
    def c(code: str, text: str) -> str:
        return f"{code}{text}{RESET}" if use_color else text

    verdict_badge = {
        "READY": c(GREEN + BOLD, "READY TO FILE"),
        "REVIEW_REQUIRED": c(AMBER + BOLD, "REVIEW REQUIRED"),
        "DO_NOT_FILE": c(RED + BOLD, "DO NOT FILE (HOLD)"),
    }.get(report.verdict, report.verdict)

    s = report.summary
    print()
    print(c(BOLD, "CustomsMatch: Commercial Invoice vs Packing List"))
    print(c(DIM, "-" * 64))
    print(f"  Invoice      : {Path(report.invoice_file).name}")
    print(f"  Packing List : {Path(report.packing_list_file).name}")
    print(f"  Verdict      : {verdict_badge}")
    print(
        f"  Lines        : {s['invoice_lines']} INV / {s['packing_list_lines']} PL "
        f"({s['matched_clean']} clean, {s['matched_with_issues']} mismatch, "
        f"{s['missing_in_packing_list']} missing in PL, {s['missing_in_invoice']} missing in INV)"
    )
    print(
        f"  Findings     : {c(RED, str(s['critical_count']) + ' CRITICAL')} | "
        f"{c(AMBER, str(s['warning_count']) + ' WARNING')} | "
        f"{c(CYAN, str(s['info_count']) + ' INFO')}"
    )
    print(c(DIM, "-" * 64))

    if not report.findings:
        print(c(GREEN, "  No discrepancies detected. Documents are consistent."))
        print()
        return

    for idx, f in enumerate(report.findings, start=1):
        sev_color = {
            Severity.CRITICAL: RED,
            Severity.WARNING: AMBER,
            Severity.INFO: CYAN,
        }[f.severity]
        pages = []
        if f.invoice_page:
            pages.append(f"INV p.{f.invoice_page}")
        if f.packing_list_page:
            pages.append(f"PL p.{f.packing_list_page}")
        page_str = f" [{', '.join(pages)}]" if pages else ""
        print(f"  {idx:>2}. {c(sev_color + BOLD, '[' + f.severity.value + ']')} {c(BOLD, f.code)}{page_str}")
        print(f"      {f.message}")
        if f.invoice_value or f.packing_list_value:
            print(f"      {c(DIM, f'INV: {f.invoice_value or '-'}   |   PL: {f.packing_list_value or '-'}')}")
    print()
