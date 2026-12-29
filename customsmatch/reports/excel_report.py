"""Formatted Excel (.xlsx) reconciliation workbook exporter."""

from __future__ import annotations

from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from ..models import ReconciliationReport, Severity

FILL_HEADER = PatternFill("solid", fgColor="1E293B")
FILL_CRITICAL = PatternFill("solid", fgColor="FEE2E2")
FILL_WARNING = PatternFill("solid", fgColor="FEF3C7")
FILL_OK = PatternFill("solid", fgColor="D1FAE5")
FILL_INFO = PatternFill("solid", fgColor="E0F2FE")
FONT_HEADER = Font(color="FFFFFF", bold=True, size=10)
FONT_TITLE = Font(bold=True, size=14, color="0F172A")
FONT_BOLD = Font(bold=True, size=10)


def _auto_fit(ws) -> None:
    for col_idx in range(1, ws.max_column + 1):
        max_len = 10
        letter = get_column_letter(col_idx)
        for cell in ws[letter]:
            if cell.value is not None:
                max_len = max(max_len, min(len(str(cell.value)) + 2, 55))
        ws.column_dimensions[letter].width = max_len


def _style_table_header(ws, row_idx: int) -> None:
    for cell in ws[row_idx]:
        cell.fill = FILL_HEADER
        cell.font = FONT_HEADER
        cell.alignment = Alignment(horizontal="left", vertical="center")


def export_excel_report(report: ReconciliationReport, output_path: str | Path) -> Path:
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)

    wb = Workbook()

    # Sheet 1: Summary
    ws_sum = wb.active
    ws_sum.title = "Summary"
    ws_sum["A1"] = "CustomsMatch: Invoice vs Packing List Summary"
    ws_sum["A1"].font = FONT_TITLE
    ws_sum.append([])
    ws_sum.append(["Verdict", report.verdict])
    verdict_fill = {
        "READY": FILL_OK,
        "REVIEW_REQUIRED": FILL_WARNING,
        "DO_NOT_FILE": FILL_CRITICAL,
    }[report.verdict]
    ws_sum["B3"].fill = verdict_fill
    ws_sum["B3"].font = FONT_BOLD
    ws_sum.append(["Commercial Invoice", Path(report.invoice_file).name])
    ws_sum.append(["Packing List", Path(report.packing_list_file).name])
    ws_sum.append(["Generated At", report.generated_at])
    ws_sum.append([])
    ws_sum.append(["Metric", "Count"])
    _style_table_header(ws_sum, 8)
    s = report.summary
    for label, val in [
        ("Invoice Lines", s["invoice_lines"]),
        ("Packing List Lines", s["packing_list_lines"]),
        ("Matched Clean", s["matched_clean"]),
        ("Matched with Issues", s["matched_with_issues"]),
        ("Missing in Packing List", s["missing_in_packing_list"]),
        ("Missing in Invoice", s["missing_in_invoice"]),
        ("Critical Findings", s["critical_count"]),
        ("Warning Findings", s["warning_count"]),
        ("Total Findings", s["total_findings"]),
    ]:
        ws_sum.append([label, val])
    _auto_fit(ws_sum)

    # Sheet 2: Discrepancies
    ws_disc = wb.create_sheet("Discrepancies")
    ws_disc.append([
        "Severity", "Code", "Scope", "Field", "SKU",
        "Invoice Value", "Packing List Value", "INV Page", "PL Page",
        "Message", "Recommendation",
    ])
    _style_table_header(ws_disc, 1)
    for f in report.findings:
        ws_disc.append([
            f.severity.value,
            f.code,
            f.scope,
            f.field,
            f.sku,
            f.invoice_value,
            f.packing_list_value,
            f.invoice_page or "",
            f.packing_list_page or "",
            f.message,
            f.recommendation,
        ])
        fill = {
            Severity.CRITICAL: FILL_CRITICAL,
            Severity.WARNING: FILL_WARNING,
            Severity.INFO: FILL_INFO,
        }[f.severity]
        ws_disc.cell(row=ws_disc.max_row, column=1).fill = fill
    ws_disc.freeze_panes = "A2"
    ws_disc.auto_filter.ref = ws_disc.dimensions
    _auto_fit(ws_disc)

    # Sheet 3: Line Comparison
    ws_lines = wb.create_sheet("Line Comparison")
    ws_lines.append([
        "Status", "Match Method", "Confidence", "SKU", "INV Description", "PL Description",
        "INV Qty", "PL Qty", "INV Unit", "PL Unit", "INV HS", "PL HS",
        "Cartons", "Net Wt (kg)", "Gross Wt (kg)", "INV Page", "PL Page", "Issues",
    ])
    _style_table_header(ws_lines, 1)
    for m in report.matches:
        ii, pj = m.invoice_item, m.packing_item
        ws_lines.append([
            m.status,
            m.match_method,
            round(m.confidence, 2),
            (ii.sku if ii and ii.sku else "") or (pj.sku if pj else ""),
            ii.description if ii else "",
            pj.description if pj else "",
            ii.quantity if ii else "",
            pj.quantity if pj else "",
            ii.unit if ii else "",
            pj.unit if pj else "",
            ii.hs_code if ii else "",
            pj.hs_code if pj else "",
            pj.cartons if pj else "",
            pj.net_weight_kg if pj else "",
            pj.gross_weight_kg if pj else "",
            ii.page if ii else "",
            pj.page if pj else "",
            "; ".join(m.issues),
        ])
        fill = FILL_OK if m.status == "MATCH" else (FILL_WARNING if m.status == "MISMATCH" else FILL_CRITICAL)
        ws_lines.cell(row=ws_lines.max_row, column=1).fill = fill
    ws_lines.freeze_panes = "A2"
    ws_lines.auto_filter.ref = ws_lines.dimensions
    _auto_fit(ws_lines)

    # Sheet 4: Header Comparison
    ws_hdr = wb.create_sheet("Header Comparison")
    ws_hdr.append(["Field", "Commercial Invoice", "Packing List"])
    _style_table_header(ws_hdr, 1)
    ih, ph = report.invoice_header, report.packing_header
    for label, iv, pv in [
        ("Invoice Number", ih.invoice_number, ph.invoice_number),
        ("PO Number", ih.po_number, ph.po_number),
        ("Date", ih.date, ph.date),
        ("Exporter", ih.exporter, ph.exporter),
        ("Consignee", ih.consignee, ph.consignee),
        ("Incoterm", ih.incoterm, ph.incoterm),
        ("Currency", ih.currency, ph.currency),
        ("Country of Origin", ih.country_of_origin, ph.country_of_origin),
        ("Total Cartons", ih.total_cartons, ph.total_cartons),
        ("Total Net Weight (kg)", ih.total_net_weight_kg, ph.total_net_weight_kg),
        ("Total Gross Weight (kg)", ih.total_gross_weight_kg, ph.total_gross_weight_kg),
        ("Total Value", ih.total_value, ph.total_value),
    ]:
        ws_hdr.append([label, iv if iv is not None else "", pv if pv is not None else ""])
    _auto_fit(ws_hdr)

    wb.save(str(path))
    return path
