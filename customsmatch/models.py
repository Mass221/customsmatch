"""Data models for parsed customs documents and reconciliation findings."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any


class Severity(str, Enum):
    CRITICAL = "CRITICAL"
    WARNING = "WARNING"
    INFO = "INFO"


@dataclass
class DocumentHeader:
    doc_type: str = ""  # "commercial_invoice" or "packing_list"
    invoice_number: str = ""
    packing_list_number: str = ""
    po_number: str = ""
    date: str = ""
    exporter: str = ""
    consignee: str = ""
    incoterm: str = ""
    currency: str = ""
    country_of_origin: str = ""
    total_cartons: float | None = None
    total_net_weight_kg: float | None = None
    total_gross_weight_kg: float | None = None
    total_volume_cbm: float | None = None
    total_value: float | None = None
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass
class LineItem:
    line_no: int = 0
    sku: str = ""
    description: str = ""
    hs_code: str = ""
    quantity: float | None = None
    unit: str = ""
    unit_price: float | None = None
    line_total: float | None = None
    cartons: float | None = None
    net_weight_kg: float | None = None
    gross_weight_kg: float | None = None
    volume_cbm: float | None = None
    page: int | None = None
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass
class ParsedDocument:
    file_path: str
    doc_type: str  # "commercial_invoice" or "packing_list"
    header: DocumentHeader = field(default_factory=DocumentHeader)
    items: list[LineItem] = field(default_factory=list)
    pages: int = 1
    parser_used: str = "unknown"
    warnings: list[str] = field(default_factory=list)


@dataclass
class Finding:
    code: str
    severity: Severity
    scope: str  # "HEADER", "LINE", "MATH"
    field: str
    message: str
    invoice_value: str = ""
    packing_list_value: str = ""
    sku: str = ""
    invoice_page: int | None = None
    packing_list_page: int | None = None
    recommendation: str = ""

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["severity"] = self.severity.value
        return data


@dataclass
class LineMatch:
    status: str  # "MATCH", "MISMATCH", "MISSING_IN_PACKING_LIST", "MISSING_IN_INVOICE"
    match_method: str  # "sku_exact", "sku_normalized", "hs_description", "description_fuzzy", "unmatched"
    confidence: float
    invoice_item: LineItem | None = None
    packing_item: LineItem | None = None
    issues: list[str] = field(default_factory=list)


@dataclass
class ReconciliationReport:
    invoice_file: str
    packing_list_file: str
    invoice_header: DocumentHeader
    packing_header: DocumentHeader
    matches: list[LineMatch]
    findings: list[Finding]
    verdict: str  # "READY", "REVIEW_REQUIRED", "DO_NOT_FILE"
    summary: dict[str, Any]
    generated_at: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "generated_at": self.generated_at,
            "verdict": self.verdict,
            "invoice_file": self.invoice_file,
            "packing_list_file": self.packing_list_file,
            "summary": self.summary,
            "invoice_header": asdict(self.invoice_header),
            "packing_header": asdict(self.packing_header),
            "findings": [f.to_dict() for f in self.findings],
            "matches": [
                {
                    "status": m.status,
                    "match_method": m.match_method,
                    "confidence": round(m.confidence, 3),
                    "issues": m.issues,
                    "invoice_item": asdict(m.invoice_item) if m.invoice_item else None,
                    "packing_item": asdict(m.packing_item) if m.packing_item else None,
                }
                for m in self.matches
            ],
        }
