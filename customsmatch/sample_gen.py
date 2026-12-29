"""Generate realistic sample Commercial Invoice and Packing List PDFs for demos/testing."""

from __future__ import annotations

from pathlib import Path


def _build_pdf(
    output_path: Path,
    title: str,
    header_lines: list[tuple[str, str]],
    table_headers: list[str],
    table_rows: list[list[str]],
    col_widths: list[float],
    footer_lines: list[str],
) -> Path:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import letter
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import inch
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    output_path.parent.mkdir(parents=True, exist_ok=True)
    doc = SimpleDocTemplate(
        str(output_path),
        pagesize=letter,
        leftMargin=0.5 * inch,
        rightMargin=0.5 * inch,
        topMargin=0.5 * inch,
        bottomMargin=0.5 * inch,
    )
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "DocTitle",
        parent=styles["Heading1"],
        fontSize=18,
        textColor=colors.HexColor("#0f172a"),
        spaceAfter=12,
    )
    meta_style = ParagraphStyle(
        "Meta",
        parent=styles["Normal"],
        fontSize=9.5,
        leading=13,
        textColor=colors.HexColor("#1e293b"),
    )

    story = [Paragraph(title, title_style)]

    meta_rows = [[k, v] for k, v in header_lines]
    meta_table = Table(meta_rows, colWidths=[1.8 * inch, 5.4 * inch])
    meta_table.setStyle(
        TableStyle(
            [
                ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 9),
                ("TEXTCOLOR", (0, 0), (0, -1), colors.HexColor("#475569")),
                ("TEXTCOLOR", (1, 0), (1, -1), colors.HexColor("#0f172a")),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                ("TOPPADDING", (0, 0), (-1, -1), 2),
                ("ALIGN", (0, 0), (-1, -1), "LEFT"),
            ]
        )
    )
    story.append(meta_table)
    story.append(Spacer(1, 0.22 * inch))

    data = [table_headers] + table_rows
    tbl = Table(data, colWidths=[w * inch for w in col_widths], repeatRows=1)
    tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1e293b")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, 0), 8.5),
                ("FONTSIZE", (0, 1), (-1, -1), 8.2),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    story.append(tbl)
    story.append(Spacer(1, 0.25 * inch))

    for line in footer_lines:
        story.append(Paragraph(line, meta_style))

    doc.build(story)
    return output_path


def generate_samples(output_dir: str | Path = "samples") -> dict[str, Path]:
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)

    # 1. Pair WITH intentional customs discrepancies (SHP-2026-0842)
    inv_bad = _build_pdf(
        out / "invoice_SHP-2026-0842.pdf",
        "COMMERCIAL INVOICE",
        header_lines=[
            ("Invoice No:", "INV-2026-0842"),
            ("PO Number:", "PO-44910"),
            ("Date:", "2026-12-20"),
            ("Exporter:", "Nordic Valve Systems GmbH"),
            ("Consignee:", "Atlantic Maritime Logistics SA"),
            ("Incoterm:", "CIF"),
            ("Currency:", "USD"),
            ("Country of Origin:", "Germany"),
        ],
        table_headers=["SKU", "Description", "HS Code", "Qty", "Unit", "Unit Price", "Amount"],
        table_rows=[
            ["VLV-100", "Stainless Steel Ball Valve 2in", "8481.80", "120", "PCS", "45.00", "5400.00"],
            ["GSK-204", "PTFE Flange Gasket Kit", "8484.20", "250", "SET", "12.00", "3000.00"],
            ["PMP-310", "Centrifugal Pump Seal Assembly", "8413.91", "40", "PCS", "85.00", "3400.00"],
            ["BLT-450", "High-Tensile Hex Bolt M16", "7318.15", "500", "PCS", "1.50", "750.00"],
            ["SEN-512", "Digital Pressure Transmitter", "9026.20", "15", "PCS", "210.00", "3150.00"],
            ["TOTAL", "Grand Total", "", "", "", "", "15700.00"],
        ],
        col_widths=[0.9, 2.35, 0.8, 0.6, 0.6, 0.95, 1.0],
        footer_lines=[
            "<b>Total Cartons:</b> 18",
            "<b>Total Net Weight:</b> 412.00 kg",
            "<b>Total Gross Weight:</b> 448.00 kg",
            "<b>Grand Total:</b> USD 15700.00",
        ],
    )

    pl_bad = _build_pdf(
        out / "packing_list_SHP-2026-0842.pdf",
        "PACKING LIST",
        header_lines=[
            ("Packing List No:", "PL-2026-0842"),
            ("Invoice No:", "INV-2026-0842"),
            ("PO Number:", "PO-44910"),
            ("Date:", "2026-12-20"),
            ("Exporter:", "Nordic Valve Systems GmbH"),
            ("Consignee:", "Atlantic Maritime Logistics SA"),
            ("Incoterm:", "FOB"),
            ("Country of Origin:", "Germany"),
        ],
        table_headers=["SKU", "Description", "HS Code", "Qty", "Unit", "Cartons", "Net Wt (kg)", "Gross Wt (kg)"],
        table_rows=[
            ["VLV-100", "Stainless Steel Ball Valve 2in", "8481.80", "120", "PCS", "6", "180.00", "194.00"],
            # Quantity mismatch (240 vs 250) + unit mismatch (BOX vs SET)
            ["GSK-204", "PTFE Flange Gasket Kit", "8484.20", "240", "BOX", "4", "60.00", "66.00"],
            # HS Code mismatch (8413.81 vs 8413.91)
            ["PMP-310", "Centrifugal Pump Seal Assembly", "8413.81", "40", "PCS", "4", "90.00", "98.00"],
            # Gross weight < Net weight typo (52.00 < 58.00)
            ["BLT-450", "High-Tensile Hex Bolt M16", "7318.15", "500", "PCS", "3", "58.00", "52.00"],
            # Missing SEN-512! Added undeclared free sample item instead:
            ["CAP-999", "Protective Plastic Valve Caps", "3923.50", "100", "PCS", "2", "12.00", "14.00"],
            ["TOTAL", "Shipment Total", "", "", "", "19", "400.00", "424.00"],
        ],
        col_widths=[0.8, 2.05, 0.72, 0.55, 0.55, 0.68, 0.9, 0.95],
        footer_lines=[
            "<b>Total Cartons:</b> 19",
            "<b>Total Net Weight:</b> 400.00 kg",
            "<b>Total Gross Weight:</b> 424.00 kg",
        ],
    )

    # 2. CLEAN pair (READY TO FILE)
    inv_clean = _build_pdf(
        out / "invoice_clean.pdf",
        "COMMERCIAL INVOICE",
        header_lines=[
            ("Invoice No:", "INV-2026-1001"),
            ("PO Number:", "PO-99812"),
            ("Date:", "2026-12-21"),
            ("Exporter:", "Solaris Energy Equipment SAS"),
            ("Consignee:", "West Africa Grid Solutions"),
            ("Incoterm:", "CIF"),
            ("Currency:", "EUR"),
            ("Country of Origin:", "France"),
        ],
        table_headers=["SKU", "Description", "HS Code", "Qty", "Unit", "Unit Price", "Amount"],
        table_rows=[
            ["PNL-400", "Monocrystalline Solar Panel 400W", "8541.43", "20", "PCS", "180.00", "3600.00"],
            ["INV-5KW", "Hybrid Solar Inverter 5kW", "8504.40", "4", "PCS", "950.00", "3800.00"],
            ["TOTAL", "Grand Total", "", "", "", "", "7400.00"],
        ],
        col_widths=[0.95, 2.4, 0.8, 0.6, 0.6, 0.9, 0.95],
        footer_lines=[
            "<b>Total Cartons:</b> 12",
            "<b>Total Net Weight:</b> 480.00 kg",
            "<b>Total Gross Weight:</b> 510.00 kg",
            "<b>Grand Total:</b> EUR 7400.00",
        ],
    )

    pl_clean = _build_pdf(
        out / "packing_list_clean.pdf",
        "PACKING LIST",
        header_lines=[
            ("Packing List No:", "PL-2026-1001"),
            ("Invoice No:", "INV-2026-1001"),
            ("PO Number:", "PO-99812"),
            ("Date:", "2026-12-21"),
            ("Exporter:", "Solaris Energy Equipment SAS"),
            ("Consignee:", "West Africa Grid Solutions"),
            ("Incoterm:", "CIF"),
            ("Country of Origin:", "France"),
        ],
        table_headers=["SKU", "Description", "HS Code", "Qty", "Unit", "Cartons", "Net Wt (kg)", "Gross Wt (kg)"],
        table_rows=[
            ["PNL-400", "Monocrystalline Solar Panel 400W", "8541.43", "20", "PCS", "8", "360.00", "380.00"],
            ["INV-5KW", "Hybrid Solar Inverter 5kW", "8504.40", "4", "PCS", "4", "120.00", "130.00"],
            ["TOTAL", "Shipment Total", "", "", "", "12", "480.00", "510.00"],
        ],
        col_widths=[0.85, 2.15, 0.72, 0.55, 0.55, 0.65, 0.86, 0.87],
        footer_lines=[
            "<b>Total Cartons:</b> 12",
            "<b>Total Net Weight:</b> 480.00 kg",
            "<b>Total Gross Weight:</b> 510.00 kg",
        ],
    )

    return {
        "invoice_discrepancies": inv_bad,
        "packing_list_discrepancies": pl_bad,
        "invoice_clean": inv_clean,
        "packing_list_clean": pl_clean,
    }
