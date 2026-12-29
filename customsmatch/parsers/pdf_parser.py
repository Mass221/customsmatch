"""Deterministic PDF parser using pdfplumber with source page tracking."""

from __future__ import annotations

import re
from pathlib import Path

from ..models import DocumentHeader, LineItem, ParsedDocument
from .base import (
    CURRENCIES,
    INCOTERMS,
    clean_text,
    is_summary_row,
    map_column_name,
    normalize_hs_code,
    normalize_unit,
    parse_number,
)


def _extract_header_fields(full_text: str, header: DocumentHeader) -> None:
    """Extract common customs header metadata via resilient regex patterns."""
    patterns = {
        "invoice_number": r"(?im)(?:commercial\s+invoice\s+(?:no\.?|#|number)|invoice\s+(?:no\.?|#|number))\s*[:\-]?\s*([A-Z0-9]*\d[A-Z0-9\-/]*)",
        "packing_list_number": r"(?im)(?:packing\s+list\s+(?:no\.?|#|number)|pl\s+(?:no\.?|#))\s*[:\-]?\s*([A-Z0-9]*\d[A-Z0-9\-/]*)",
        "po_number": r"(?im)(?:po\s+(?:no\.?|#|number)|purchase\s+order\s+(?:no\.?|#|number)?|order\s+(?:no\.?|#))\s*[:\-]?\s*([A-Z0-9]*\d[A-Z0-9\-/]*)",
        "date": r"(?im)\bdate\s*[:\-]\s*([0-9]{4}-[0-9]{2}-[0-9]{2}|[0-9]{1,2}[/\-.][0-9]{1,2}[/\-.][0-9]{2,4}|[A-Za-z]{3,9}\s+\d{1,2},?\s+\d{4})",
        "exporter": r"(?im)(?:exporter|seller|shipper|vendor)\s*[:\-]\s*(.+)$",
        "consignee": r"(?im)(?:consignee|buyer|sold\s+to|bill\s+to|importer)\s*[:\-]\s*(.+)$",
        "country_of_origin": r"(?im)(?:country\s+of\s+origin|origin)\s*[:\-]\s*([A-Za-z][A-Za-z \-]{1,40})$",
    }

    for field_name, pat in patterns.items():
        match = re.search(pat, full_text)
        if match and not getattr(header, field_name):
            val = clean_text(match.group(1))
            # Avoid grabbing trailing column text on the same line
            if field_name in {"exporter", "consignee", "country_of_origin"}:
                val = re.split(r"\s{2,}|\s+(?:Consignee|Buyer|PO|Date|Invoice|Packing|Incoterm)\b", val, maxsplit=1)[0]
            if val:
                setattr(header, field_name, val)

    # Incoterm
    m_inc = re.search(r"(?im)(?:incoterms?|terms\s+of\s+delivery|delivery\s+terms)\s*[:\-]?\s*([A-Z]{3})\b", full_text)
    if m_inc and m_inc.group(1).upper() in INCOTERMS:
        header.incoterm = m_inc.group(1).upper()

    # Currency
    m_cur = re.search(r"(?im)(?:currency|curr\.?)\s*[:\-]?\s*([A-Z]{3})\b", full_text)
    if m_cur and m_cur.group(1).upper() in CURRENCIES:
        header.currency = m_cur.group(1).upper()
    else:
        for cur in CURRENCIES:
            if re.search(rf"\b{cur}\b", full_text):
                header.currency = cur
                break

    # Totals
    m_cartons = re.search(
        r"(?im)(?:total\s+(?:cartons|ctns|packages|pkgs|boxes|colis))\s*[:\-]?\s*([\d.,]+)",
        full_text,
    )
    if m_cartons:
        header.total_cartons = parse_number(m_cartons.group(1))

    m_nw = re.search(
        r"(?im)(?:total\s+net\s+(?:wt\.?|weight)|net\s+weight\s+total)\s*[:\-]?\s*([\d.,]+)",
        full_text,
    )
    if m_nw:
        header.total_net_weight_kg = parse_number(m_nw.group(1))

    m_gw = re.search(
        r"(?im)(?:total\s+gross\s+(?:wt\.?|weight)|gross\s+weight\s+total)\s*[:\-]?\s*([\d.,]+)",
        full_text,
    )
    if m_gw:
        header.total_gross_weight_kg = parse_number(m_gw.group(1))

    m_cbm = re.search(
        r"(?im)(?:total\s+(?:volume|cbm)|volume\s+total)\s*[:\-]?\s*([\d.,]+)",
        full_text,
    )
    if m_cbm:
        header.total_volume_cbm = parse_number(m_cbm.group(1))

    m_val = re.search(
        r"(?im)(?:grand\s+total|total\s+invoice\s+value|invoice\s+total|total\s+amount)\s*[:\-]?\s*(?:[A-Z]{3}\s*)?[\$€£]?\s*([\d.,]+)",
        full_text,
    )
    if m_val:
        header.total_value = parse_number(m_val.group(1))


def parse_pdf(file_path: Path, doc_type: str = "auto") -> ParsedDocument:
    import pdfplumber

    header = DocumentHeader()
    items: list[LineItem] = []
    warnings: list[str] = []
    all_text_parts: list[str] = []
    last_col_map: dict[int, str] | None = None

    with pdfplumber.open(str(file_path)) as pdf:
        page_count = len(pdf.pages)

        for page_idx, page in enumerate(pdf.pages, start=1):
            text = page.extract_text() or ""
            all_text_parts.append(text)

            tables = page.extract_tables() or []
            for table in tables:
                if not table or len(table) < 2:
                    continue

                header_row_idx: int | None = None
                col_map: dict[int, str] = {}

                for r_idx, row in enumerate(table[:3]):
                    candidate: dict[int, str] = {}
                    for c_idx, cell in enumerate(row):
                        mapped = map_column_name(clean_text(cell))
                        if mapped and mapped not in candidate.values():
                            candidate[c_idx] = mapped
                    if len(candidate) >= 2 and (
                        "description" in candidate.values() or "sku" in candidate.values()
                    ):
                        header_row_idx = r_idx
                        col_map = candidate
                        last_col_map = col_map
                        break

                if header_row_idx is None:
                    # Continuation table on a subsequent page reusing previous column map
                    if last_col_map and len(table[0]) == max(last_col_map.keys()) + 1:
                        col_map = last_col_map
                        header_row_idx = -1
                    else:
                        continue

                for row in table[header_row_idx + 1 :]:
                    cells = [clean_text(c) for c in row]
                    if not any(cells):
                        continue

                    raw_dict = {
                        col_map[c_idx]: cells[c_idx]
                        for c_idx in col_map
                        if c_idx < len(cells)
                    }
                    sku = raw_dict.get("sku", "")
                    desc = raw_dict.get("description", "")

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
                            line_no=len(items) + 1,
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
                            page=page_idx,
                            raw=raw_dict,
                        )
                    )

    full_text = "\n".join(all_text_parts)
    if not clean_text(full_text):
        warnings.append(
            "PDF contains no selectable text (likely a scanned image). "
            "Run ocrmypdf on the file first, then re-run customsmatch."
        )

    _extract_header_fields(full_text, header)

    if doc_type == "auto":
        low = full_text.lower()
        if "packing list" in low and "commercial invoice" not in low:
            doc_type = "packing_list"
        elif "commercial invoice" in low or "invoice no" in low:
            doc_type = "commercial_invoice"
        else:
            doc_type = "packing_list" if "pack" in file_path.stem.lower() else "commercial_invoice"

    header.doc_type = doc_type
    return ParsedDocument(
        file_path=str(file_path),
        doc_type=doc_type,
        header=header,
        items=items,
        pages=page_count,
        parser_used="pdfplumber",
        warnings=warnings,
    )
