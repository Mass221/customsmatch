"""CSV/TSV/XLSX parser for structured Commercial Invoices and Packing Lists."""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Any

from ..models import DocumentHeader, LineItem, ParsedDocument
from .base import clean_text, is_summary_row, map_column_name, normalize_hs_code, normalize_unit, parse_number


def _rows_to_document(
    rows: list[list[Any]],
    file_path: Path,
    doc_type: str,
    parser_used: str,
) -> ParsedDocument:
    header = DocumentHeader()
    items: list[LineItem] = []
    warnings: list[str] = []

    header_idx: int | None = None
    col_map: dict[int, str] = {}

    for i, row in enumerate(rows):
        cells = [clean_text(c) for c in row]
        if not any(cells):
            continue
        candidate_map: dict[int, str] = {}
        for j, cell in enumerate(cells):
            mapped = map_column_name(cell)
            if mapped and mapped not in candidate_map.values():
                candidate_map[j] = mapped
        if len(candidate_map) >= 2 and ("description" in candidate_map.values() or "sku" in candidate_map.values()):
            header_idx = i
            col_map = candidate_map
            break

    if header_idx is None:
        warnings.append("Could not auto-detect header row in tabular file.")
        return ParsedDocument(
            file_path=str(file_path),
            doc_type=doc_type,
            header=header,
            items=items,
            pages=1,
            parser_used=parser_used,
            warnings=warnings,
        )

    for line_idx, row in enumerate(rows[header_idx + 1 :], start=1):
        cells = [clean_text(c) for c in row]
        if not any(cells):
            continue

        raw_dict = {col_map[j]: cells[j] for j in col_map if j < len(cells)}
        desc = raw_dict.get("description", "")
        sku = raw_dict.get("sku", "")

        if is_summary_row(sku) or is_summary_row(desc):
            if raw_dict.get("line_total"):
                header.total_value = parse_number(raw_dict["line_total"])
            if raw_dict.get("cartons"):
                header.total_cartons = parse_number(raw_dict["cartons"])
            if raw_dict.get("net_weight_kg"):
                header.total_net_weight_kg = parse_number(raw_dict["net_weight_kg"])
            if raw_dict.get("gross_weight_kg"):
                header.total_gross_weight_kg = parse_number(raw_dict["gross_weight_kg"])
            continue

        if not sku and not desc:
            continue

        items.append(
            LineItem(
                line_no=line_idx,
                sku=sku,
                description=desc,
                hs_code=normalize_hs_code(raw_dict.get("hs_code", "")),
                quantity=parse_number(raw_dict.get("quantity")),
                unit=normalize_unit(raw_dict.get("unit", "")),
                unit_price=parse_number(raw_dict.get("unit_price")),
                line_total=parse_number(raw_dict.get("line_total")),
                cartons=parse_number(raw_dict.get("cartons")),
                net_weight_kg=parse_number(raw_dict.get("net_weight_kg")),
                gross_weight_kg=parse_number(raw_dict.get("gross_weight_kg")),
                volume_cbm=parse_number(raw_dict.get("volume_cbm")),
                page=1,
                raw=raw_dict,
            )
        )

    if doc_type == "auto":
        has_prices = any(item.unit_price is not None or item.line_total is not None for item in items)
        has_weights = any(item.net_weight_kg is not None or item.gross_weight_kg is not None for item in items)
        if has_prices and not has_weights:
            doc_type = "commercial_invoice"
        elif has_weights and not has_prices:
            doc_type = "packing_list"
        else:
            doc_type = "commercial_invoice" if "inv" in file_path.stem.lower() else "packing_list"

    header.doc_type = doc_type
    return ParsedDocument(
        file_path=str(file_path),
        doc_type=doc_type,
        header=header,
        items=items,
        pages=1,
        parser_used=parser_used,
        warnings=warnings,
    )


def parse_csv(file_path: Path, doc_type: str = "auto") -> ParsedDocument:
    delimiter = "\t" if file_path.suffix.lower() == ".tsv" else ","
    with file_path.open("r", encoding="utf-8-sig", newline="") as f:
        sample = f.read(2048)
        f.seek(0)
        if delimiter == "," and ";" in sample and sample.count(";") > sample.count(","):
            delimiter = ";"
        reader = csv.reader(f, delimiter=delimiter)
        rows = list(reader)
    return _rows_to_document(rows, file_path, doc_type, parser_used="csv")


def parse_xlsx(file_path: Path, doc_type: str = "auto") -> ParsedDocument:
    import openpyxl

    wb = openpyxl.load_workbook(file_path, data_only=True, read_only=True)
    try:
        ws = wb.active
        rows = [list(r) for r in ws.iter_rows(values_only=True)]
    finally:
        wb.close()
    return _rows_to_document(rows, file_path, doc_type, parser_used="openpyxl")
