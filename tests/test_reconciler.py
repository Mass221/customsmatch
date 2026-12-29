"""Tests for CustomsMatch parsers, reconciler, and report exporters."""

from __future__ import annotations

from pathlib import Path

from customsmatch.models import Severity
from customsmatch.parsers import parse_document
from customsmatch.reconciler import reconcile_documents
from customsmatch.reports import export_excel_report, export_html_report
from customsmatch.sample_gen import generate_samples


def test_clean_pdf_pair_is_ready(tmp_path: Path) -> None:
    samples = generate_samples(tmp_path)
    inv = parse_document(samples["invoice_clean"], doc_type="commercial_invoice")
    pl = parse_document(samples["packing_list_clean"], doc_type="packing_list")

    report = reconcile_documents(inv, pl)

    assert report.verdict == "READY"
    assert report.summary["critical_count"] == 0
    assert report.summary["warning_count"] == 0
    assert report.summary["matched_clean"] == 2


def test_discrepancy_pdf_pair_catches_all_customs_errors(tmp_path: Path) -> None:
    samples = generate_samples(tmp_path)
    inv = parse_document(samples["invoice_discrepancies"], doc_type="commercial_invoice")
    pl = parse_document(samples["packing_list_discrepancies"], doc_type="packing_list")

    report = reconcile_documents(inv, pl)
    codes = {f.code for f in report.findings}

    assert report.verdict == "DO_NOT_FILE"
    assert "HDR_INCOTERM_MISMATCH" in codes
    assert "HDR_CARTONS_MISMATCH" in codes
    assert "HDR_NET_WEIGHT_MISMATCH" in codes
    assert "HDR_GROSS_WEIGHT_MISMATCH" in codes
    assert "LINE_QTY_MISMATCH" in codes
    assert "LINE_UOM_MISMATCH" in codes
    assert "LINE_HS_MISMATCH" in codes
    assert "LINE_GROSS_LT_NET" in codes
    assert "LINE_MISSING_IN_PL" in codes
    assert "LINE_MISSING_IN_INV" in codes
    assert any(f.severity == Severity.CRITICAL for f in report.findings)

    html_out = export_html_report(report, tmp_path / "audit.html")
    xlsx_out = export_excel_report(report, tmp_path / "audit.xlsx")
    assert html_out.exists() and html_out.stat().st_size > 1000
    assert xlsx_out.exists() and xlsx_out.stat().st_size > 4000


def test_csv_reconciliation_normalized_sku(tmp_path: Path) -> None:
    inv_csv = tmp_path / "invoice.csv"
    pl_csv = tmp_path / "packing.csv"
    inv_csv.write_text(
        "Item Code,Description,HS Code,Qty,Unit,Unit Price,Amount\n"
        "AB-100,Steel Flange,7307.91,10,pcs,25.00,250.00\n"
        "Total,,,,,,250.00\n",
        encoding="utf-8",
    )
    pl_csv.write_text(
        "SKU,Goods Description,HS,Quantity,UOM,Cartons,Net Weight,Gross Weight\n"
        "AB100,Steel Flange,7307.91,10,Pieces,2,15.5,17.0\n",
        encoding="utf-8",
    )

    inv = parse_document(inv_csv)
    pl = parse_document(pl_csv)
    report = reconcile_documents(inv, pl)

    assert report.verdict == "READY"
    assert report.summary["matched_clean"] == 1
    assert report.matches[0].match_method == "sku_normalized"
