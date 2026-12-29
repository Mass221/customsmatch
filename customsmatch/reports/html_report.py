"""Standalone, printable HTML audit sheet exporter."""

from __future__ import annotations

import html
from pathlib import Path

from ..models import ReconciliationReport, Severity


def _esc(val: object) -> str:
    return html.escape("" if val is None else str(val))


def _num(val: float | None) -> str:
    if val is None:
        return "-"
    if abs(val - round(val)) < 1e-6:
        return str(int(round(val)))
    return f"{val:.2f}"


def export_html_report(report: ReconciliationReport, output_path: str | Path) -> Path:
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)

    s = report.summary
    verdict_meta = {
        "READY": ("READY TO FILE", "#166534", "#f0fdf4", "#16a34a"),
        "REVIEW_REQUIRED": ("REVIEW REQUIRED", "#92400e", "#fffbeb", "#d97706"),
        "DO_NOT_FILE": ("DO NOT FILE (HOLD)", "#991b1b", "#fef2f2", "#dc2626"),
    }[report.verdict]
    v_label, v_fg, v_bg, v_border = verdict_meta

    findings_rows = []
    for f in report.findings:
        tag_fg = {
            Severity.CRITICAL: "#991b1b",
            Severity.WARNING: "#92400e",
            Severity.INFO: "#075985",
        }[f.severity]
        tag_bg = {
            Severity.CRITICAL: "#fee2e2",
            Severity.WARNING: "#fef3c7",
            Severity.INFO: "#e0f2fe",
        }[f.severity]
        pages = []
        if f.invoice_page:
            pages.append(f"INV p.{f.invoice_page}")
        if f.packing_list_page:
            pages.append(f"PL p.{f.packing_list_page}")
        page_txt = ", ".join(pages) if pages else "Header"
        findings_rows.append(
            f"""
            <tr>
              <td><span class="tag" style="background:{tag_bg};color:{tag_fg}">{_esc(f.severity.value)}</span></td>
              <td class="mono">{_esc(f.code)}</td>
              <td class="mono">{_esc(f.sku or "-")}</td>
              <td>{_esc(f.message)}<div class="note">{_esc(f.recommendation)}</div></td>
              <td class="val">{_esc(f.invoice_value or "-")}</td>
              <td class="val">{_esc(f.packing_list_value or "-")}</td>
              <td class="muted">{_esc(page_txt)}</td>
            </tr>
            """
        )

    if not findings_rows:
        findings_html = (
            '<tr><td colspan="7" class="empty">No discrepancies found.</td></tr>'
        )
    else:
        findings_html = "\n".join(findings_rows)

    match_rows = []
    for m in report.matches:
        ii, pj = m.invoice_item, m.packing_item
        tag_bg, tag_fg = {
            "MATCH": ("#dcfce7", "#166534"),
            "MISMATCH": ("#fef3c7", "#92400e"),
            "MISSING_IN_PACKING_LIST": ("#fee2e2", "#991b1b"),
            "MISSING_IN_INVOICE": ("#fee2e2", "#991b1b"),
        }[m.status]
        sku = (ii.sku if ii and ii.sku else "") or (pj.sku if pj and pj.sku else "-")
        desc = (ii.description if ii else "") or (pj.description if pj else "-")
        issues_txt = "; ".join(m.issues) if m.issues else "OK"
        match_rows.append(
            f"""
            <tr>
              <td><span class="tag" style="background:{tag_bg};color:{tag_fg}">{_esc(m.status.replace("_", " "))}</span></td>
              <td class="mono">{_esc(sku)}</td>
              <td>{_esc(desc)}</td>
              <td class="num">{_num(ii.quantity if ii else None)}</td>
              <td class="num">{_num(pj.quantity if pj else None)}</td>
              <td class="mono">{_esc((ii.hs_code if ii else "") or "-")}</td>
              <td class="mono">{_esc((pj.hs_code if pj else "") or "-")}</td>
              <td class="num">{_num(pj.net_weight_kg if pj else None)}</td>
              <td class="num">{_num(pj.gross_weight_kg if pj else None)}</td>
              <td class="muted">{_esc(issues_txt)}</td>
            </tr>
            """
        )

    ih, ph = report.invoice_header, report.packing_header
    header_pairs = [
        ("Invoice Number", ih.invoice_number, ph.invoice_number),
        ("PO Number", ih.po_number, ph.po_number),
        ("Date", ih.date, ph.date),
        ("Exporter / Seller", ih.exporter, ph.exporter),
        ("Consignee / Buyer", ih.consignee, ph.consignee),
        ("Incoterm", ih.incoterm, ph.incoterm),
        ("Currency", ih.currency, ph.currency),
        ("Country of Origin", ih.country_of_origin, ph.country_of_origin),
        ("Total Cartons", _num(ih.total_cartons), _num(ph.total_cartons)),
        ("Total Net Weight (kg)", _num(ih.total_net_weight_kg), _num(ph.total_net_weight_kg)),
        ("Total Gross Weight (kg)", _num(ih.total_gross_weight_kg), _num(ph.total_gross_weight_kg)),
        ("Total Value", _num(ih.total_value), _num(ph.total_value)),
    ]
    header_rows = "\n".join(
        f"<tr><td>{_esc(label)}</td><td>{_esc(iv or '-')}</td><td>{_esc(pv or '-')}</td></tr>"
        for label, iv, pv in header_pairs
    )

    doc_html = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>customsmatch report</title>
  <style>
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0; padding: 24px; background: #fff; color: #111827;
      font-family: ui-sans-serif, system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
      font-size: 13px; line-height: 1.4;
    }}
    .wrap {{ max-width: 1180px; margin: 0 auto; }}
    header {{
      display: flex; justify-content: space-between; align-items: flex-start;
      gap: 16px; padding-bottom: 14px; border-bottom: 2px solid #111827; margin-bottom: 18px;
      flex-wrap: wrap;
    }}
    h1 {{ margin: 0 0 4px 0; font-size: 18px; font-weight: 700; letter-spacing: -0.01em; }}
    .meta {{ color: #4b5563; font-size: 12px; }}
    .verdict {{
      background: {v_bg}; color: {v_fg}; border: 1.5px solid {v_border};
      padding: 6px 12px; font-weight: 700; font-size: 12px; letter-spacing: 0.04em;
    }}
    .stats {{
      display: flex; flex-wrap: wrap; gap: 20px; padding: 10px 12px;
      border: 1px solid #d1d5db; background: #f9fafb; margin-bottom: 20px; font-size: 12px;
    }}
    .stats span strong {{ font-size: 13px; }}
    h2 {{
      font-size: 13px; text-transform: uppercase; letter-spacing: 0.05em;
      color: #374151; margin: 22px 0 8px 0;
    }}
    table {{ width: 100%; border-collapse: collapse; border: 1px solid #d1d5db; }}
    th {{
      text-align: left; font-size: 11px; text-transform: uppercase; letter-spacing: 0.03em;
      background: #f3f4f6; color: #374151; border-bottom: 1px solid #d1d5db;
      padding: 7px 8px;
    }}
    td {{ border-bottom: 1px solid #e5e7eb; padding: 7px 8px; vertical-align: top; }}
    tr:last-child td {{ border-bottom: none; }}
    .tag {{
      display: inline-block; padding: 2px 6px; font-size: 10px;
      font-weight: 700; letter-spacing: 0.03em; white-space: nowrap;
    }}
    .mono {{ font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 11.5px; }}
    .num {{ text-align: right; font-variant-numeric: tabular-nums; }}
    .val {{ font-weight: 600; white-space: nowrap; }}
    .muted {{ color: #6b7280; font-size: 11.5px; }}
    .note {{ color: #6b7280; font-size: 11.5px; margin-top: 2px; }}
    .empty {{ text-align: center; padding: 18px; color: #166534; font-weight: 600; }}
    footer {{ margin-top: 24px; padding-top: 10px; border-top: 1px solid #e5e7eb; color: #6b7280; font-size: 11px; }}
    @media print {{
      body {{ padding: 0; }}
      table {{ page-break-inside: auto; }}
      tr {{ page-break-inside: avoid; }}
    }}
  </style>
</head>
<body>
  <div class="wrap">
    <header>
      <div>
        <h1>Invoice vs Packing List Check</h1>
        <div class="meta">
          Invoice: <strong>{_esc(Path(report.invoice_file).name)}</strong> |
          Packing List: <strong>{_esc(Path(report.packing_list_file).name)}</strong> |
          {_esc(report.generated_at)}
        </div>
      </div>
      <div class="verdict">{_esc(v_label)}</div>
    </header>

    <div class="stats">
      <span>Critical: <strong style="color:#991b1b">{s['critical_count']}</strong></span>
      <span>Warnings: <strong style="color:#92400e">{s['warning_count']}</strong></span>
      <span>Clean lines: <strong style="color:#166534">{s['matched_clean']}</strong></span>
      <span>Mismatched lines: <strong style="color:#92400e">{s['matched_with_issues']}</strong></span>
      <span>Missing in PL: <strong>{s['missing_in_packing_list']}</strong></span>
      <span>Missing in INV: <strong>{s['missing_in_invoice']}</strong></span>
    </div>

    <h2>Findings ({len(report.findings)})</h2>
    <table>
      <thead>
        <tr>
          <th>Severity</th><th>Code</th><th>SKU</th><th>Message</th>
          <th>Invoice</th><th>Packing List</th><th>Page</th>
        </tr>
      </thead>
      <tbody>{findings_html}</tbody>
    </table>

    <h2>Line Comparison</h2>
    <table>
      <thead>
        <tr>
          <th>Status</th><th>SKU</th><th>Description</th>
          <th class="num">INV Qty</th><th class="num">PL Qty</th>
          <th>INV HS</th><th>PL HS</th>
          <th class="num">Net (kg)</th><th class="num">Gross (kg)</th>
          <th>Notes</th>
        </tr>
      </thead>
      <tbody>{"".join(match_rows)}</tbody>
    </table>

    <h2>Header Fields</h2>
    <table>
      <thead>
        <tr><th>Field</th><th>Commercial Invoice</th><th>Packing List</th></tr>
      </thead>
      <tbody>{header_rows}</tbody>
    </table>

    <footer>customsmatch audit output. Verify flagged values against original PDFs before filing.</footer>
  </div>
</body>
</html>
"""
    path.write_text(doc_html, encoding="utf-8")
    return path
