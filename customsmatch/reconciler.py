"""Core cross-checking engine for Commercial Invoice vs Packing List."""

from __future__ import annotations

from datetime import datetime, timezone

from .models import (
    Finding,
    LineItem,
    LineMatch,
    ParsedDocument,
    ReconciliationReport,
    Severity,
)
from .parsers.base import normalize_hs_code, normalize_sku, normalize_unit, text_similarity


def _close(a: float | None, b: float | None, tol: float = 0.01) -> bool:
    if a is None or b is None:
        return True
    return abs(a - b) <= tol


def _fmt_num(val: float | None, decimals: int = 2) -> str:
    if val is None:
        return ""
    if abs(val - round(val)) < 1e-6:
        return str(int(round(val)))
    return f"{val:.{decimals}f}"


def _check_headers(
    inv: ParsedDocument,
    pl: ParsedDocument,
    weight_tolerance_kg: float,
    findings: list[Finding],
) -> None:
    ih, ph = inv.header, pl.header

    # Reference number checks
    if ih.invoice_number and ph.invoice_number:
        if normalize_sku(ih.invoice_number) != normalize_sku(ph.invoice_number):
            findings.append(
                Finding(
                    code="HDR_INVOICE_REF_MISMATCH",
                    severity=Severity.CRITICAL,
                    scope="HEADER",
                    field="Invoice Number",
                    message="Packing List references a different Commercial Invoice number.",
                    invoice_value=ih.invoice_number,
                    packing_list_value=ph.invoice_number,
                    recommendation="Confirm both documents belong to the same shipment before filing.",
                )
            )

    if ih.po_number and ph.po_number:
        if normalize_sku(ih.po_number) != normalize_sku(ph.po_number):
            findings.append(
                Finding(
                    code="HDR_PO_MISMATCH",
                    severity=Severity.WARNING,
                    scope="HEADER",
                    field="PO Number",
                    message="Purchase Order (PO) numbers do not match between documents.",
                    invoice_value=ih.po_number,
                    packing_list_value=ph.po_number,
                    recommendation="Verify PO reference with shipper or buyer.",
                )
            )

    if ih.exporter and ph.exporter and text_similarity(ih.exporter, ph.exporter) < 0.72:
        findings.append(
            Finding(
                code="HDR_EXPORTER_MISMATCH",
                severity=Severity.WARNING,
                scope="HEADER",
                field="Exporter / Seller",
                message="Exporter names differ significantly between Invoice and Packing List.",
                invoice_value=ih.exporter,
                packing_list_value=ph.exporter,
                recommendation="Ensure legal entity name matches across customs declarations.",
            )
        )

    if ih.consignee and ph.consignee and text_similarity(ih.consignee, ph.consignee) < 0.72:
        findings.append(
            Finding(
                code="HDR_CONSIGNEE_MISMATCH",
                severity=Severity.CRITICAL,
                scope="HEADER",
                field="Consignee / Buyer",
                message="Consignee names differ significantly between Invoice and Packing List.",
                invoice_value=ih.consignee,
                packing_list_value=ph.consignee,
                recommendation="Verify importer of record before customs clearance.",
            )
        )

    if ih.incoterm and ph.incoterm and ih.incoterm.upper() != ph.incoterm.upper():
        findings.append(
            Finding(
                code="HDR_INCOTERM_MISMATCH",
                severity=Severity.WARNING,
                scope="HEADER",
                field="Incoterm",
                message="Incoterm does not match between Invoice and Packing List.",
                invoice_value=ih.incoterm,
                packing_list_value=ph.incoterm,
                recommendation="Align delivery terms (affects customs valuation).",
            )
        )

    if (
        ih.country_of_origin
        and ph.country_of_origin
        and text_similarity(ih.country_of_origin, ph.country_of_origin) < 0.75
    ):
        findings.append(
            Finding(
                code="HDR_ORIGIN_MISMATCH",
                severity=Severity.CRITICAL,
                scope="HEADER",
                field="Country of Origin",
                message="Country of Origin differs between Invoice and Packing List.",
                invoice_value=ih.country_of_origin,
                packing_list_value=ph.country_of_origin,
                recommendation="Confirm origin (impacts duties, tariffs, and certificates of origin).",
            )
        )

    # Header totals cross-check (if present on both)
    if ih.total_cartons is not None and ph.total_cartons is not None:
        if not _close(ih.total_cartons, ph.total_cartons, 0.01):
            findings.append(
                Finding(
                    code="HDR_CARTONS_MISMATCH",
                    severity=Severity.CRITICAL,
                    scope="HEADER",
                    field="Total Cartons",
                    message="Total carton/package count differs between Invoice and Packing List.",
                    invoice_value=_fmt_num(ih.total_cartons, 0),
                    packing_list_value=_fmt_num(ph.total_cartons, 0),
                    recommendation="Reconcile package count against Bill of Lading / Air Waybill.",
                )
            )

    if ih.total_net_weight_kg is not None and ph.total_net_weight_kg is not None:
        if not _close(ih.total_net_weight_kg, ph.total_net_weight_kg, weight_tolerance_kg):
            findings.append(
                Finding(
                    code="HDR_NET_WEIGHT_MISMATCH",
                    severity=Severity.CRITICAL,
                    scope="HEADER",
                    field="Total Net Weight (kg)",
                    message="Header total net weight differs between Invoice and Packing List.",
                    invoice_value=f"{_fmt_num(ih.total_net_weight_kg)} kg",
                    packing_list_value=f"{_fmt_num(ph.total_net_weight_kg)} kg",
                    recommendation="Customs requires consistent net weight across all filing documents.",
                )
            )

    if ih.total_gross_weight_kg is not None and ph.total_gross_weight_kg is not None:
        if not _close(ih.total_gross_weight_kg, ph.total_gross_weight_kg, weight_tolerance_kg):
            findings.append(
                Finding(
                    code="HDR_GROSS_WEIGHT_MISMATCH",
                    severity=Severity.CRITICAL,
                    scope="HEADER",
                    field="Total Gross Weight (kg)",
                    message="Header total gross weight differs between Invoice and Packing List.",
                    invoice_value=f"{_fmt_num(ih.total_gross_weight_kg)} kg",
                    packing_list_value=f"{_fmt_num(ph.total_gross_weight_kg)} kg",
                    recommendation="Reconcile gross weight against carrier manifest / BOL.",
                )
            )

    # Sanity check: Gross < Net
    for label, hdr in (("Invoice", ih), ("Packing List", ph)):
        if (
            hdr.total_gross_weight_kg is not None
            and hdr.total_net_weight_kg is not None
            and hdr.total_gross_weight_kg < hdr.total_net_weight_kg - weight_tolerance_kg
        ):
            findings.append(
                Finding(
                    code="MATH_GROSS_LT_NET",
                    severity=Severity.CRITICAL,
                    scope="MATH",
                    field="Gross vs Net Weight",
                    message=f"{label} total gross weight is lower than total net weight.",
                    invoice_value=(
                        f"GW {_fmt_num(hdr.total_gross_weight_kg)} / NW {_fmt_num(hdr.total_net_weight_kg)} kg"
                        if label == "Invoice"
                        else ""
                    ),
                    packing_list_value=(
                        f"GW {_fmt_num(hdr.total_gross_weight_kg)} / NW {_fmt_num(hdr.total_net_weight_kg)} kg"
                        if label == "Packing List"
                        else ""
                    ),
                    recommendation="Gross weight includes packaging and must be >= net weight.",
                )
            )


def _check_math(
    inv: ParsedDocument,
    pl: ParsedDocument,
    weight_tolerance_kg: float,
    amount_tolerance: float,
    findings: list[Finding],
) -> None:
    # Invoice line-level arithmetic
    computed_total = 0.0
    has_line_totals = False

    for item in inv.items:
        if (
            item.quantity is not None
            and item.unit_price is not None
            and item.line_total is not None
        ):
            expected = item.quantity * item.unit_price
            if not _close(expected, item.line_total, amount_tolerance):
                findings.append(
                    Finding(
                        code="MATH_LINE_TOTAL",
                        severity=Severity.CRITICAL,
                        scope="MATH",
                        field="Line Total",
                        sku=item.sku,
                        invoice_page=item.page,
                        message=(
                            f"Invoice arithmetic error for {item.sku or item.description}: "
                            f"{_fmt_num(item.quantity)} × {_fmt_num(item.unit_price)} = "
                            f"{_fmt_num(expected)}, printed {_fmt_num(item.line_total)}."
                        ),
                        invoice_value=_fmt_num(item.line_total),
                        recommendation="Request a corrected Commercial Invoice from the supplier.",
                    )
                )
            computed_total += item.line_total
            has_line_totals = True
        elif item.line_total is not None:
            computed_total += item.line_total
            has_line_totals = True

    if has_line_totals and inv.header.total_value is not None:
        if not _close(computed_total, inv.header.total_value, amount_tolerance):
            findings.append(
                Finding(
                    code="MATH_INVOICE_TOTAL",
                    severity=Severity.WARNING,
                    scope="MATH",
                    field="Invoice Grand Total",
                    message=(
                        f"Sum of invoice lines ({_fmt_num(computed_total)}) differs from "
                        f"printed total ({_fmt_num(inv.header.total_value)})."
                    ),
                    invoice_value=_fmt_num(inv.header.total_value),
                    recommendation="Check for unlisted freight, insurance, taxes, or discounts.",
                )
            )

    # Packing List sum checks (cartons, NW, GW)
    carton_vals = [i.cartons for i in pl.items if i.cartons is not None]
    if carton_vals and pl.header.total_cartons is not None:
        s_cartons = sum(carton_vals)
        if not _close(s_cartons, pl.header.total_cartons, 0.01):
            findings.append(
                Finding(
                    code="MATH_PL_CARTONS_SUM",
                    severity=Severity.CRITICAL,
                    scope="MATH",
                    field="Sum of Cartons",
                    message=(
                        f"Sum of Packing List line cartons ({_fmt_num(s_cartons, 0)}) "
                        f"does not match printed total ({_fmt_num(pl.header.total_cartons, 0)})."
                    ),
                    packing_list_value=f"Sum {_fmt_num(s_cartons, 0)} vs Printed {_fmt_num(pl.header.total_cartons, 0)}",
                    recommendation="Recount cartons before submitting customs entry.",
                )
            )

    nw_vals = [i.net_weight_kg for i in pl.items if i.net_weight_kg is not None]
    if nw_vals and pl.header.total_net_weight_kg is not None:
        s_nw = sum(nw_vals)
        if not _close(s_nw, pl.header.total_net_weight_kg, weight_tolerance_kg):
            findings.append(
                Finding(
                    code="MATH_PL_NW_SUM",
                    severity=Severity.CRITICAL,
                    scope="MATH",
                    field="Sum of Net Weight",
                    message=(
                        f"Sum of Packing List line net weights ({_fmt_num(s_nw)} kg) "
                        f"does not match printed total ({_fmt_num(pl.header.total_net_weight_kg)} kg)."
                    ),
                    packing_list_value=f"Sum {_fmt_num(s_nw)} kg vs Printed {_fmt_num(pl.header.total_net_weight_kg)} kg",
                    recommendation="Verify net weights per carton and update Packing List total.",
                )
            )

    gw_vals = [i.gross_weight_kg for i in pl.items if i.gross_weight_kg is not None]
    if gw_vals and pl.header.total_gross_weight_kg is not None:
        s_gw = sum(gw_vals)
        if not _close(s_gw, pl.header.total_gross_weight_kg, weight_tolerance_kg):
            findings.append(
                Finding(
                    code="MATH_PL_GW_SUM",
                    severity=Severity.CRITICAL,
                    scope="MATH",
                    field="Sum of Gross Weight",
                    message=(
                        f"Sum of Packing List line gross weights ({_fmt_num(s_gw)} kg) "
                        f"does not match printed total ({_fmt_num(pl.header.total_gross_weight_kg)} kg)."
                    ),
                    packing_list_value=f"Sum {_fmt_num(s_gw)} kg vs Printed {_fmt_num(pl.header.total_gross_weight_kg)} kg",
                    recommendation="Verify gross weights per carton against carrier weighing slip.",
                )
            )


def _match_line_items(
    inv_items: list[LineItem],
    pl_items: list[LineItem],
) -> list[LineMatch]:
    """Match invoice lines to packing list lines across 4 progressive confidence passes."""
    used_inv: set[int] = set()
    used_pl: set[int] = set()
    pairs: list[tuple[int, int, str, float]] = []

    # Pass 1: Exact SKU match
    for i, ii in enumerate(inv_items):
        if not ii.sku:
            continue
        for j, pj in enumerate(pl_items):
            if j in used_pl or not pj.sku:
                continue
            if ii.sku.strip().upper() == pj.sku.strip().upper():
                pairs.append((i, j, "sku_exact", 1.0))
                used_inv.add(i)
                used_pl.add(j)
                break

    # Pass 2: Normalized SKU match (ignores dashes/spaces/slashes)
    for i, ii in enumerate(inv_items):
        if i in used_inv or not ii.sku:
            continue
        ni = normalize_sku(ii.sku)
        for j, pj in enumerate(pl_items):
            if j in used_pl or not pj.sku:
                continue
            if ni and ni == normalize_sku(pj.sku):
                pairs.append((i, j, "sku_normalized", 0.96))
                used_inv.add(i)
                used_pl.add(j)
                break

    # Pass 3: Same HS code (first 6 digits) + description similarity >= 0.55
    for i, ii in enumerate(inv_items):
        if i in used_inv:
            continue
        hs_i = normalize_hs_code(ii.hs_code)[:6]
        if not hs_i:
            continue
        best_j, best_score = None, 0.0
        for j, pj in enumerate(pl_items):
            if j in used_pl:
                continue
            hs_j = normalize_hs_code(pj.hs_code)[:6]
            if hs_i == hs_j:
                sim = text_similarity(ii.description, pj.description)
                if sim >= 0.55 and sim > best_score:
                    best_j, best_score = j, sim
        if best_j is not None:
            pairs.append((i, best_j, "hs_description", 0.70 + 0.25 * best_score))
            used_inv.add(i)
            used_pl.add(best_j)

    # Pass 4: Fuzzy description match >= 0.72
    for i, ii in enumerate(inv_items):
        if i in used_inv or not ii.description:
            continue
        best_j, best_score = None, 0.0
        for j, pj in enumerate(pl_items):
            if j in used_pl or not pj.description:
                continue
            sim = text_similarity(ii.description, pj.description)
            if sim >= 0.72 and sim > best_score:
                best_j, best_score = j, sim
        if best_j is not None:
            pairs.append((i, best_j, "description_fuzzy", best_score))
            used_inv.add(i)
            used_pl.add(best_j)

    matches: list[LineMatch] = []
    # Preserve invoice ordering
    pair_map = {i: (j, method, conf) for i, j, method, conf in pairs}
    for i, ii in enumerate(inv_items):
        if i in pair_map:
            j, method, conf = pair_map[i]
            matches.append(
                LineMatch(
                    status="MATCH",
                    match_method=method,
                    confidence=conf,
                    invoice_item=ii,
                    packing_item=pl_items[j],
                )
            )
        else:
            matches.append(
                LineMatch(
                    status="MISSING_IN_PACKING_LIST",
                    match_method="unmatched",
                    confidence=0.0,
                    invoice_item=ii,
                    packing_item=None,
                    issues=["Present on Commercial Invoice, missing from Packing List"],
                )
            )

    for j, pj in enumerate(pl_items):
        if j not in used_pl:
            matches.append(
                LineMatch(
                    status="MISSING_IN_INVOICE",
                    match_method="unmatched",
                    confidence=0.0,
                    invoice_item=None,
                    packing_item=pj,
                    issues=["Present on Packing List, missing from Commercial Invoice"],
                )
            )

    return matches


def reconcile_documents(
    invoice: ParsedDocument,
    packing_list: ParsedDocument,
    weight_tolerance_kg: float = 0.25,
    qty_tolerance: float = 0.001,
    amount_tolerance: float = 0.05,
    description_warn_threshold: float = 0.65,
) -> ReconciliationReport:
    """Reconcile a Commercial Invoice against a Packing List and return a full report."""
    findings: list[Finding] = []

    _check_headers(invoice, packing_list, weight_tolerance_kg, findings)
    _check_math(invoice, packing_list, weight_tolerance_kg, amount_tolerance, findings)

    matches = _match_line_items(invoice.items, packing_list.items)

    for m in matches:
        ii, pj = m.invoice_item, m.packing_item

        if m.status == "MISSING_IN_PACKING_LIST" and ii is not None:
            findings.append(
                Finding(
                    code="LINE_MISSING_IN_PL",
                    severity=Severity.CRITICAL,
                    scope="LINE",
                    field="Line Item",
                    sku=ii.sku,
                    invoice_page=ii.page,
                    message=(
                        f"Item '{ii.sku or ii.description}' is billed on the Invoice "
                        f"({_fmt_num(ii.quantity)} {ii.unit}) but missing from the Packing List."
                    ),
                    invoice_value=f"{_fmt_num(ii.quantity)} {ii.unit}".strip(),
                    packing_list_value="MISSING",
                    recommendation="Confirm whether item was short-shipped or omitted from Packing List.",
                )
            )
            continue

        if m.status == "MISSING_IN_INVOICE" and pj is not None:
            findings.append(
                Finding(
                    code="LINE_MISSING_IN_INV",
                    severity=Severity.CRITICAL,
                    scope="LINE",
                    field="Line Item",
                    sku=pj.sku,
                    packing_list_page=pj.page,
                    message=(
                        f"Item '{pj.sku or pj.description}' is listed on the Packing List "
                        f"({_fmt_num(pj.quantity)} {pj.unit}) but missing from the Commercial Invoice."
                    ),
                    invoice_value="MISSING",
                    packing_list_value=f"{_fmt_num(pj.quantity)} {pj.unit}".strip(),
                    recommendation="Undeclared goods risk customs seizure/fines. Add line or explain free sample.",
                )
            )
            continue

        if ii is None or pj is None:
            continue

        item_issues: list[str] = []
        label = ii.sku or ii.description or f"line {ii.line_no}"

        # Quantity check
        if ii.quantity is not None and pj.quantity is not None:
            if not _close(ii.quantity, pj.quantity, qty_tolerance):
                diff = pj.quantity - ii.quantity
                item_issues.append(
                    f"Qty mismatch (Inv {_fmt_num(ii.quantity)} vs PL {_fmt_num(pj.quantity)}, Δ {diff:+.2g})"
                )
                findings.append(
                    Finding(
                        code="LINE_QTY_MISMATCH",
                        severity=Severity.CRITICAL,
                        scope="LINE",
                        field="Quantity",
                        sku=ii.sku,
                        invoice_page=ii.page,
                        packing_list_page=pj.page,
                        message=(
                            f"Quantity mismatch for '{label}': Invoice says "
                            f"{_fmt_num(ii.quantity)}, Packing List says {_fmt_num(pj.quantity)}."
                        ),
                        invoice_value=_fmt_num(ii.quantity),
                        packing_list_value=_fmt_num(pj.quantity),
                        recommendation="Verify physical count and revise whichever document is incorrect.",
                    )
                )

        # Unit of measure check
        ui, up = normalize_unit(ii.unit), normalize_unit(pj.unit)
        if ui and up and ui != up:
            item_issues.append(f"UOM mismatch ({ui} vs {up})")
            findings.append(
                Finding(
                    code="LINE_UOM_MISMATCH",
                    severity=Severity.WARNING,
                    scope="LINE",
                    field="Unit of Measure",
                    sku=ii.sku,
                    invoice_page=ii.page,
                    packing_list_page=pj.page,
                    message=f"Unit of measure differs for '{label}': '{ui}' vs '{up}'.",
                    invoice_value=ui,
                    packing_list_value=up,
                    recommendation="Confirm unit conversion (e.g. PCS vs BOX/SET) to prevent duty errors.",
                )
            )

        # HS Code check
        hsi, hsp = normalize_hs_code(ii.hs_code), normalize_hs_code(pj.hs_code)
        if hsi and hsp and hsi != hsp:
            same_heading = len(hsi) >= 6 and len(hsp) >= 6 and hsi[:6] == hsp[:6]
            sev = Severity.WARNING if same_heading else Severity.CRITICAL
            item_issues.append(f"HS mismatch ({hsi} vs {hsp})")
            findings.append(
                Finding(
                    code="LINE_HS_MISMATCH",
                    severity=sev,
                    scope="LINE",
                    field="HS Code",
                    sku=ii.sku,
                    invoice_page=ii.page,
                    packing_list_page=pj.page,
                    message=f"HS/Tariff code differs for '{label}': {hsi} vs {hsp}.",
                    invoice_value=hsi,
                    packing_list_value=hsp,
                    recommendation="Validate correct tariff classification with customs broker.",
                )
            )

        # Description consistency check
        if ii.description and pj.description:
            sim = text_similarity(ii.description, pj.description)
            if sim < description_warn_threshold:
                item_issues.append(f"Description differs ({int(sim * 100)}% similar)")
                findings.append(
                    Finding(
                        code="LINE_DESC_MISMATCH",
                        severity=Severity.WARNING,
                        scope="LINE",
                        field="Description",
                        sku=ii.sku,
                        invoice_page=ii.page,
                        packing_list_page=pj.page,
                        message=(
                            f"Goods description differs for '{label}' "
                            f"(similarity {int(sim * 100)}%)."
                        ),
                        invoice_value=ii.description,
                        packing_list_value=pj.description,
                        recommendation="Ensure commercial description is consistent for customs clearance.",
                    )
                )

        # Line gross vs net weight sanity check
        if (
            pj.gross_weight_kg is not None
            and pj.net_weight_kg is not None
            and pj.gross_weight_kg < pj.net_weight_kg - weight_tolerance_kg
        ):
            item_issues.append("Gross wt < Net wt")
            findings.append(
                Finding(
                    code="LINE_GROSS_LT_NET",
                    severity=Severity.CRITICAL,
                    scope="LINE",
                    field="Line Weight",
                    sku=pj.sku or ii.sku,
                    packing_list_page=pj.page,
                    message=(
                        f"Packing List gross weight ({_fmt_num(pj.gross_weight_kg)} kg) is less than "
                        f"net weight ({_fmt_num(pj.net_weight_kg)} kg) for '{label}'."
                    ),
                    packing_list_value=f"GW {_fmt_num(pj.gross_weight_kg)} / NW {_fmt_num(pj.net_weight_kg)} kg",
                    recommendation="Check swapped Net/Gross columns or typo on Packing List.",
                )
            )

        if item_issues:
            m.status = "MISMATCH"
            m.issues.extend(item_issues)

    # Sort findings by severity (CRITICAL -> WARNING -> INFO)
    order = {Severity.CRITICAL: 0, Severity.WARNING: 1, Severity.INFO: 2}
    findings.sort(key=lambda f: (order[f.severity], f.scope, f.code))

    critical_count = sum(1 for f in findings if f.severity == Severity.CRITICAL)
    warning_count = sum(1 for f in findings if f.severity == Severity.WARNING)
    info_count = sum(1 for f in findings if f.severity == Severity.INFO)

    if critical_count > 0:
        verdict = "DO_NOT_FILE"
    elif warning_count > 0:
        verdict = "REVIEW_REQUIRED"
    else:
        verdict = "READY"

    summary = {
        "invoice_lines": len(invoice.items),
        "packing_list_lines": len(packing_list.items),
        "matched_clean": sum(1 for m in matches if m.status == "MATCH"),
        "matched_with_issues": sum(1 for m in matches if m.status == "MISMATCH"),
        "missing_in_packing_list": sum(1 for m in matches if m.status == "MISSING_IN_PACKING_LIST"),
        "missing_in_invoice": sum(1 for m in matches if m.status == "MISSING_IN_INVOICE"),
        "critical_count": critical_count,
        "warning_count": warning_count,
        "info_count": info_count,
        "total_findings": len(findings),
    }

    return ReconciliationReport(
        invoice_file=invoice.file_path,
        packing_list_file=packing_list.file_path,
        invoice_header=invoice.header,
        packing_header=packing_list.header,
        matches=matches,
        findings=findings,
        verdict=verdict,
        summary=summary,
        generated_at=datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
    )
