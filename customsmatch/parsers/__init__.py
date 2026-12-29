"""Document parsers for Commercial Invoices and Packing Lists."""

from __future__ import annotations

from pathlib import Path

from ..models import ParsedDocument
from .pdf_parser import parse_pdf
from .tabular import parse_csv, parse_xlsx


def parse_document(file_path: str | Path, doc_type: str = "auto") -> ParsedDocument:
    """Parse a PDF, CSV, TSV, or XLSX customs document into a ParsedDocument."""
    path = Path(file_path)
    if not path.exists():
        raise FileNotFoundError(f"Document not found: {path}")

    suffix = path.suffix.lower()
    if suffix == ".pdf":
        return parse_pdf(path, doc_type=doc_type)
    if suffix in {".csv", ".tsv"}:
        return parse_csv(path, doc_type=doc_type)
    if suffix in {".xlsx", ".xlsm"}:
        return parse_xlsx(path, doc_type=doc_type)

    raise ValueError(
        f"Unsupported file format '{suffix}' for {path.name}. "
        "Supported formats: .pdf, .csv, .tsv, .xlsx"
    )


__all__ = ["parse_document", "parse_pdf", "parse_csv", "parse_xlsx"]
