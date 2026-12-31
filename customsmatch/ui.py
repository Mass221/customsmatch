"""Local, zero-dependency web UI for customsmatch (binds to 127.0.0.1 only)."""

from __future__ import annotations

import json
import secrets
import tempfile
import threading
import webbrowser
from dataclasses import dataclass
from email import policy
from email.parser import BytesParser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from .models import ReconciliationReport
from .parsers import parse_document
from .reconciler import reconcile_documents
from .reports import export_excel_report, export_html_report


@dataclass
class _StoredReports:
    html_bytes: bytes
    xlsx_bytes: bytes
    json_bytes: bytes


_REPORT_CACHE: dict[str, _StoredReports] = {}
_CACHE_LOCK = threading.Lock()
_MAX_CACHE_ENTRIES = 25
_MAX_UPLOAD_BYTES = 25 * 1024 * 1024  # 25 MB per request


INDEX_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>customsmatch</title>
  <style>
    * { box-sizing: border-box; }
    body {
      margin: 0;
      padding: 0;
      background: #f5f5f4;
      color: #111827;
      font-family: ui-sans-serif, system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
      font-size: 13px;
      line-height: 1.45;
    }
    .topbar {
      background: #111827;
      color: #f9fafb;
      padding: 10px 20px;
      border-bottom: 1px solid #000;
    }
    .topbar-inner {
      max-width: 1060px;
      margin: 0 auto;
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 12px;
    }
    .brand {
      font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
      font-size: 14px;
      font-weight: 700;
      letter-spacing: 0.01em;
    }
    .topbar-note {
      font-size: 11.5px;
      color: #9ca3af;
    }
    main {
      max-width: 1060px;
      margin: 20px auto 48px;
      padding: 0 20px;
    }
    .panel {
      background: #ffffff;
      border: 1px solid #d1d5db;
      padding: 18px;
      margin-bottom: 16px;
    }
    .panel-title {
      font-size: 12px;
      font-weight: 700;
      text-transform: uppercase;
      letter-spacing: 0.05em;
      color: #374151;
      margin: 0 0 12px 0;
    }
    .drop-grid {
      display: grid;
      grid-template-columns: 1fr 1fr;
      gap: 14px;
    }
    @media (max-width: 700px) {
      .drop-grid { grid-template-columns: 1fr; }
    }
    .dropzone {
      border: 1px dashed #9ca3af;
      background: #fafafa;
      padding: 16px;
      cursor: pointer;
      display: flex;
      flex-direction: column;
      gap: 6px;
    }
    .dropzone.dragover {
      border-color: #111827;
      background: #eef2f6;
    }
    .dropzone.has-file {
      border-style: solid;
      border-color: #374151;
      background: #f9fafb;
    }
    .dz-label {
      font-size: 12px;
      font-weight: 700;
      color: #111827;
    }
    .dz-hint {
      font-size: 11.5px;
      color: #6b7280;
    }
    .dz-file {
      font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
      font-size: 11.5px;
      color: #111827;
      word-break: break-all;
    }
    input[type="file"] { display: none; }
    details.opts {
      margin-top: 12px;
      font-size: 12px;
      color: #4b5563;
    }
    details.opts summary {
      cursor: pointer;
      user-select: none;
      font-weight: 600;
      color: #374151;
    }
    .opts-grid {
      display: flex;
      flex-wrap: wrap;
      gap: 16px;
      margin-top: 10px;
      padding-top: 10px;
      border-top: 1px solid #e5e7eb;
    }
    .opts-grid label {
      display: flex;
      align-items: center;
      gap: 6px;
    }
    .opts-grid input[type="number"] {
      width: 78px;
      padding: 4px 6px;
      border: 1px solid #d1d5db;
      font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
      font-size: 12px;
      background: #fff;
    }
    .actions {
      display: flex;
      align-items: center;
      gap: 12px;
      margin-top: 14px;
      padding-top: 14px;
      border-top: 1px solid #e5e7eb;
      flex-wrap: wrap;
    }
    button, .btn {
      font-family: inherit;
      font-size: 12.5px;
      font-weight: 600;
      padding: 7px 14px;
      border: 1px solid #111827;
      background: #111827;
      color: #ffffff;
      cursor: pointer;
      text-decoration: none;
      display: inline-block;
    }
    button:disabled {
      background: #9ca3af;
      border-color: #9ca3af;
      cursor: not-allowed;
    }
    .btn-secondary {
      background: #ffffff;
      color: #111827;
      border: 1px solid #9ca3af;
    }
    .btn-secondary:hover {
      background: #f3f4f6;
      border-color: #374151;
    }
    .status-msg {
      font-size: 12px;
      color: #4b5563;
    }
    .error-box {
      background: #fef2f2;
      border: 1px solid #dc2626;
      color: #991b1b;
      padding: 10px 12px;
      margin-bottom: 16px;
      font-size: 12.5px;
      display: none;
    }
    .warn-box {
      background: #fffbeb;
      border: 1px solid #d97706;
      color: #92400e;
      padding: 8px 12px;
      margin-bottom: 14px;
      font-size: 12px;
      display: none;
    }
    #results { display: none; }
    .result-head {
      display: flex;
      justify-content: space-between;
      align-items: flex-start;
      flex-wrap: wrap;
      gap: 12px;
      padding-bottom: 12px;
      border-bottom: 2px solid #111827;
      margin-bottom: 12px;
    }
    .result-files {
      font-size: 12px;
      color: #4b5563;
    }
    .verdict {
      padding: 5px 10px;
      font-size: 11.5px;
      font-weight: 700;
      letter-spacing: 0.04em;
      border: 1.5px solid #111827;
    }
    .verdict-READY { background: #f0fdf4; color: #166534; border-color: #16a34a; }
    .verdict-REVIEW_REQUIRED { background: #fffbeb; color: #92400e; border-color: #d97706; }
    .verdict-DO_NOT_FILE { background: #fef2f2; color: #991b1b; border-color: #dc2626; }
    .stats-bar {
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      align-items: center;
      gap: 12px;
      padding: 9px 12px;
      border: 1px solid #d1d5db;
      background: #f9fafb;
      margin-bottom: 18px;
      font-size: 12px;
    }
    .stats-items {
      display: flex;
      flex-wrap: wrap;
      gap: 16px;
    }
    .downloads {
      display: flex;
      gap: 8px;
      flex-wrap: wrap;
    }
    .downloads .btn-secondary {
      padding: 4px 10px;
      font-size: 11.5px;
    }
    h2 {
      font-size: 11.5px;
      text-transform: uppercase;
      letter-spacing: 0.05em;
      color: #374151;
      margin: 18px 0 8px 0;
    }
    .table-wrap { overflow-x: auto; }
    table {
      width: 100%;
      border-collapse: collapse;
      border: 1px solid #d1d5db;
      font-size: 12.5px;
    }
    th {
      text-align: left;
      font-size: 11px;
      text-transform: uppercase;
      letter-spacing: 0.03em;
      background: #f3f4f6;
      color: #374151;
      border-bottom: 1px solid #d1d5db;
      padding: 7px 8px;
      white-space: nowrap;
    }
    td {
      border-bottom: 1px solid #e5e7eb;
      padding: 7px 8px;
      vertical-align: top;
    }
    tr:last-child td { border-bottom: none; }
    .tag {
      display: inline-block;
      padding: 1px 6px;
      font-size: 10px;
      font-weight: 700;
      letter-spacing: 0.03em;
      white-space: nowrap;
    }
    .tag-CRITICAL, .tag-MISSING_IN_PACKING_LIST, .tag-MISSING_IN_INVOICE {
      background: #fee2e2; color: #991b1b;
    }
    .tag-WARNING, .tag-MISMATCH {
      background: #fef3c7; color: #92400e;
    }
    .tag-INFO { background: #e0f2fe; color: #075985; }
    .tag-MATCH { background: #dcfce7; color: #166534; }
    .mono {
      font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
      font-size: 11.5px;
    }
    .num {
      text-align: right;
      font-variant-numeric: tabular-nums;
      white-space: nowrap;
    }
    .muted { color: #6b7280; font-size: 11.5px; }
    .note { color: #6b7280; font-size: 11.5px; margin-top: 2px; }
    .val { font-weight: 600; white-space: nowrap; }
    .empty { text-align: center; padding: 16px; color: #166534; font-weight: 600; }
    .footer-note {
      font-size: 11px;
      color: #6b7280;
      margin-top: 14px;
    }
  </style>
</head>
<body>
  <div class="topbar">
    <div class="topbar-inner">
      <div class="brand">customsmatch</div>
      <div class="topbar-note">Runs locally (127.0.0.1). Files are not uploaded anywhere.</div>
    </div>
  </div>

  <main>
    <div class="panel">
      <h1 class="panel-title">Compare Invoice vs Packing List</h1>
      <form id="check-form">
        <div class="drop-grid">
          <label class="dropzone" id="dz-inv" for="file-inv">
            <span class="dz-label">Commercial Invoice</span>
            <span class="dz-hint">Drop file here or click to browse (.pdf, .csv, .tsv, .xlsx)</span>
            <span class="dz-file" id="name-inv">No file selected</span>
            <input type="file" id="file-inv" name="invoice" accept=".pdf,.csv,.tsv,.xlsx,.xlsm" />
          </label>
          <label class="dropzone" id="dz-pl" for="file-pl">
            <span class="dz-label">Packing List</span>
            <span class="dz-hint">Drop file here or click to browse (.pdf, .csv, .tsv, .xlsx)</span>
            <span class="dz-file" id="name-pl">No file selected</span>
            <input type="file" id="file-pl" name="packing_list" accept=".pdf,.csv,.tsv,.xlsx,.xlsm" />
          </label>
        </div>

        <details class="opts">
          <summary>Tolerances</summary>
          <div class="opts-grid">
            <label>Weight (kg): <input type="number" step="0.01" min="0" name="weight_tolerance" value="0.25" /></label>
            <label>Quantity: <input type="number" step="0.001" min="0" name="qty_tolerance" value="0.001" /></label>
            <label>Amount: <input type="number" step="0.01" min="0" name="amount_tolerance" value="0.05" /></label>
          </div>
        </details>

        <div class="actions">
          <button type="submit" id="btn-submit" disabled>Compare documents</button>
          <button type="button" class="btn-secondary" id="btn-sample">Run sample pair</button>
          <span class="status-msg" id="status-msg"></span>
        </div>
      </form>
    </div>

    <div class="error-box" id="error-box"></div>
    <div class="warn-box" id="warn-box"></div>

    <div class="panel" id="results">
      <div class="result-head">
        <div>
          <div style="font-weight:700;font-size:15px;">Reconciliation Result</div>
          <div class="result-files" id="res-files"></div>
        </div>
        <div class="verdict" id="res-verdict"></div>
      </div>

      <div class="stats-bar">
        <div class="stats-items" id="res-stats"></div>
        <div class="downloads">
          <a class="btn btn-secondary" id="dl-xlsx" href="#">Download .xlsx</a>
          <a class="btn btn-secondary" id="dl-html" href="#">Download .html</a>
          <a class="btn btn-secondary" id="dl-json" href="#">Download .json</a>
        </div>
      </div>

      <h2 id="findings-heading">Findings</h2>
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Severity</th><th>Code</th><th>SKU</th><th>Message</th>
              <th>Invoice</th><th>Packing List</th><th>Page</th>
            </tr>
          </thead>
          <tbody id="findings-body"></tbody>
        </table>
      </div>

      <h2>Line Comparison</h2>
      <div class="table-wrap">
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
          <tbody id="lines-body"></tbody>
        </table>
      </div>

      <h2>Header Fields</h2>
      <div class="table-wrap">
        <table>
          <thead>
            <tr><th>Field</th><th>Commercial Invoice</th><th>Packing List</th></tr>
          </thead>
          <tbody id="header-body"></tbody>
        </table>
      </div>

      <div class="footer-note">Verify flagged discrepancies against original source documents before filing.</div>
    </div>
  </main>

  <script>
    const form = document.getElementById("check-form");
    const invInput = document.getElementById("file-inv");
    const plInput = document.getElementById("file-pl");
    const submitBtn = document.getElementById("btn-submit");
    const sampleBtn = document.getElementById("btn-sample");
    const statusMsg = document.getElementById("status-msg");
    const errorBox = document.getElementById("error-box");
    const warnBox = document.getElementById("warn-box");
    const resultsEl = document.getElementById("results");

    function updateFileLabel(input, dzId, nameId) {
      const dz = document.getElementById(dzId);
      const nameEl = document.getElementById(nameId);
      if (input.files && input.files.length > 0) {
        nameEl.textContent = input.files[0].name;
        dz.classList.add("has-file");
      } else {
        nameEl.textContent = "No file selected";
        dz.classList.remove("has-file");
      }
      submitBtn.disabled = !(invInput.files.length > 0 && plInput.files.length > 0);
    }

    function bindDropzone(dzId, input, nameId) {
      const dz = document.getElementById(dzId);
      input.addEventListener("change", () => updateFileLabel(input, dzId, nameId));
      dz.addEventListener("dragover", (e) => { e.preventDefault(); dz.classList.add("dragover"); });
      dz.addEventListener("dragleave", () => dz.classList.remove("dragover"));
      dz.addEventListener("drop", (e) => {
        e.preventDefault();
        dz.classList.remove("dragover");
        if (e.dataTransfer.files && e.dataTransfer.files.length > 0) {
          const dt = new DataTransfer();
          dt.items.add(e.dataTransfer.files[0]);
          input.files = dt.files;
          updateFileLabel(input, dzId, nameId);
        }
      });
    }

    bindDropzone("dz-inv", invInput, "name-inv");
    bindDropzone("dz-pl", plInput, "name-pl");

    function esc(v) {
      return String(v == null ? "" : v)
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;");
    }

    function fmtNum(v) {
      if (v === null || v === undefined || v === "") return "-";
      const n = Number(v);
      if (Number.isNaN(n)) return esc(v);
      return Math.abs(n - Math.round(n)) < 1e-6 ? String(Math.round(n)) : n.toFixed(2);
    }

    function verdictText(v) {
      if (v === "READY") return "READY TO FILE";
      if (v === "REVIEW_REQUIRED") return "REVIEW REQUIRED";
      return "DO NOT FILE (HOLD)";
    }

    function renderReport(data) {
      const r = data.report;
      const s = r.summary;

      warnBox.style.display = "none";
      if (data.warnings && data.warnings.length > 0) {
        warnBox.innerHTML = data.warnings.map((w) => `<div>${esc(w)}</div>`).join("");
        warnBox.style.display = "block";
      }

      const invName = r.invoice_file.split(/[\\/]/).pop();
      const plName = r.packing_list_file.split(/[\\/]/).pop();
      document.getElementById("res-files").textContent =
        `Invoice: ${invName}  |  Packing List: ${plName}  |  ${r.generated_at}`;

      const verdictEl = document.getElementById("res-verdict");
      verdictEl.textContent = verdictText(r.verdict);
      verdictEl.className = "verdict verdict-" + r.verdict;

      document.getElementById("res-stats").innerHTML = `
        <span>Critical: <strong style="color:#991b1b">${s.critical_count}</strong></span>
        <span>Warnings: <strong style="color:#92400e">${s.warning_count}</strong></span>
        <span>Clean lines: <strong style="color:#166534">${s.matched_clean}</strong></span>
        <span>Mismatched: <strong style="color:#92400e">${s.matched_with_issues}</strong></span>
        <span>Missing PL: <strong>${s.missing_in_packing_list}</strong></span>
        <span>Missing INV: <strong>${s.missing_in_invoice}</strong></span>
      `;

      document.getElementById("dl-xlsx").href = `/api/download/${data.token}/xlsx`;
      document.getElementById("dl-html").href = `/api/download/${data.token}/html`;
      document.getElementById("dl-json").href = `/api/download/${data.token}/json`;

      document.getElementById("findings-heading").textContent = `Findings (${r.findings.length})`;
      const fb = document.getElementById("findings-body");
      if (r.findings.length === 0) {
        fb.innerHTML = '<tr><td colspan="7" class="empty">No discrepancies found.</td></tr>';
      } else {
        fb.innerHTML = r.findings.map((f) => {
          const pages = [];
          if (f.invoice_page) pages.push(`INV p.${f.invoice_page}`);
          if (f.packing_list_page) pages.push(`PL p.${f.packing_list_page}`);
          const pageTxt = pages.length ? pages.join(", ") : "Header";
          return `
            <tr>
              <td><span class="tag tag-${esc(f.severity)}">${esc(f.severity)}</span></td>
              <td class="mono">${esc(f.code)}</td>
              <td class="mono">${esc(f.sku || "-")}</td>
              <td>${esc(f.message)}${f.recommendation ? `<div class="note">${esc(f.recommendation)}</div>` : ""}</td>
              <td class="val">${esc(f.invoice_value || "-")}</td>
              <td class="val">${esc(f.packing_list_value || "-")}</td>
              <td class="muted">${esc(pageTxt)}</td>
            </tr>
          `;
        }).join("");
      }

      const lb = document.getElementById("lines-body");
      lb.innerHTML = r.matches.map((m) => {
        const ii = m.invoice_item;
        const pj = m.packing_item;
        const sku = (ii && ii.sku) || (pj && pj.sku) || "-";
        const desc = (ii && ii.description) || (pj && pj.description) || "-";
        const notes = m.issues && m.issues.length ? m.issues.join("; ") : "OK";
        return `
          <tr>
            <td><span class="tag tag-${esc(m.status)}">${esc(m.status.replace(/_/g, " "))}</span></td>
            <td class="mono">${esc(sku)}</td>
            <td>${esc(desc)}</td>
            <td class="num">${fmtNum(ii ? ii.quantity : null)}</td>
            <td class="num">${fmtNum(pj ? pj.quantity : null)}</td>
            <td class="mono">${esc((ii && ii.hs_code) || "-")}</td>
            <td class="mono">${esc((pj && pj.hs_code) || "-")}</td>
            <td class="num">${fmtNum(pj ? pj.net_weight_kg : null)}</td>
            <td class="num">${fmtNum(pj ? pj.gross_weight_kg : null)}</td>
            <td class="muted">${esc(notes)}</td>
          </tr>
        `;
      }).join("");

      const ih = r.invoice_header;
      const ph = r.packing_header;
      const hPairs = [
        ["Invoice Number", ih.invoice_number, ph.invoice_number],
        ["PO Number", ih.po_number, ph.po_number],
        ["Date", ih.date, ph.date],
        ["Exporter / Seller", ih.exporter, ph.exporter],
        ["Consignee / Buyer", ih.consignee, ph.consignee],
        ["Incoterm", ih.incoterm, ph.incoterm],
        ["Currency", ih.currency, ph.currency],
        ["Country of Origin", ih.country_of_origin, ph.country_of_origin],
        ["Total Cartons", fmtNum(ih.total_cartons), fmtNum(ph.total_cartons)],
        ["Total Net Weight (kg)", fmtNum(ih.total_net_weight_kg), fmtNum(ph.total_net_weight_kg)],
        ["Total Gross Weight (kg)", fmtNum(ih.total_gross_weight_kg), fmtNum(ph.total_gross_weight_kg)],
        ["Total Value", fmtNum(ih.total_value), fmtNum(ph.total_value)],
      ];
      document.getElementById("header-body").innerHTML = hPairs
        .map(([k, iv, pv]) => `<tr><td>${esc(k)}</td><td>${esc(iv || "-")}</td><td>${esc(pv || "-")}</td></tr>`)
        .join("");

      resultsEl.style.display = "block";
    }

    async function runRequest(url, options) {
      errorBox.style.display = "none";
      warnBox.style.display = "none";
      statusMsg.textContent = "Checking...";
      submitBtn.disabled = true;
      sampleBtn.disabled = true;
      try {
        const res = await fetch(url, options);
        const contentType = res.headers.get("content-type") || "";
        const data = contentType.includes("application/json") ? await res.json() : null;
        if (!res.ok) {
          throw new Error((data && data.error) || `Request failed (${res.status})`);
        }
        renderReport(data);
        statusMsg.textContent = "Done.";
      } catch (err) {
        errorBox.textContent = err.message;
        errorBox.style.display = "block";
        statusMsg.textContent = "";
      } finally {
        submitBtn.disabled = !(invInput.files.length > 0 && plInput.files.length > 0);
        sampleBtn.disabled = false;
      }
    }

    form.addEventListener("submit", (e) => {
      e.preventDefault();
      const fd = new FormData(form);
      runRequest("/api/check", { method: "POST", body: fd });
    });

    sampleBtn.addEventListener("click", () => {
      runRequest("/api/sample", { method: "POST" });
    });
  </script>
</body>
</html>
"""


def _store_report(report: ReconciliationReport) -> str:
    token = secrets.token_urlsafe(12)
    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        html_path = export_html_report(report, tmp_dir / "report.html")
        xlsx_path = export_excel_report(report, tmp_dir / "report.xlsx")
        stored = _StoredReports(
            html_bytes=html_path.read_bytes(),
            xlsx_bytes=xlsx_path.read_bytes(),
            json_bytes=json.dumps(report.to_dict(), indent=2).encode("utf-8"),
        )
    with _CACHE_LOCK:
        if len(_REPORT_CACHE) >= _MAX_CACHE_ENTRIES:
            oldest = next(iter(_REPORT_CACHE))
            _REPORT_CACHE.pop(oldest, None)
        _REPORT_CACHE[token] = stored
    return token


def _parse_multipart(content_type: str, body: bytes) -> tuple[dict[str, str], dict[str, tuple[str, bytes]]]:
    """Parse multipart/form-data using the stdlib email parser (Python 3.10+)."""
    header_bytes = f"Content-Type: {content_type}\r\nMIME-Version: 1.0\r\n\r\n".encode("latin-1")
    msg = BytesParser(policy=policy.default).parsebytes(header_bytes + body)
    fields: dict[str, str] = {}
    files: dict[str, tuple[str, bytes]] = {}

    if not msg.is_multipart():
        return fields, files

    for part in msg.iter_parts():
        name = part.get_param("name", header="content-disposition")
        if not name:
            continue
        filename = part.get_filename()
        payload = part.get_payload(decode=True) or b""
        if filename:
            files[name] = (Path(filename).name, payload)
        else:
            fields[name] = payload.decode("utf-8", errors="replace").strip()

    return fields, files


def _safe_float(raw: str | None, default: float) -> float:
    if not raw:
        return default
    try:
        val = float(raw)
        return val if val >= 0 else default
    except ValueError:
        return default


def _build_response_payload(report: ReconciliationReport, warnings: list[str]) -> dict[str, Any]:
    token = _store_report(report)
    return {"token": token, "warnings": warnings, "report": report.to_dict()}


def _run_sample_pair() -> dict[str, Any]:
    repo_samples = Path(__file__).resolve().parent.parent / "samples"
    inv_path = repo_samples / "invoice_SHP-2026-0842.pdf"
    pl_path = repo_samples / "packing_list_SHP-2026-0842.pdf"

    if inv_path.exists() and pl_path.exists():
        inv_doc = parse_document(inv_path, doc_type="commercial_invoice")
        pl_doc = parse_document(pl_path, doc_type="packing_list")
    else:
        from .sample_gen import generate_samples

        with tempfile.TemporaryDirectory() as tmp:
            paths = generate_samples(tmp)
            inv_doc = parse_document(paths["invoice_discrepancies"], doc_type="commercial_invoice")
            pl_doc = parse_document(paths["packing_list_discrepancies"], doc_type="packing_list")

    warnings = [f"{Path(d.file_path).name}: {w}" for d in (inv_doc, pl_doc) for w in d.warnings]
    report = reconcile_documents(inv_doc, pl_doc)
    return _build_response_payload(report, warnings)


class CustomsMatchHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:
        # Keep terminal quiet unless needed
        return

    def _send_json(self, status: int, payload: dict[str, Any]) -> None:
        raw = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def _send_bytes(self, status: int, content_type: str, data: bytes, filename: str | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        if filename:
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path in {"/", "/index.html"}:
            self._send_bytes(
                HTTPStatus.OK,
                "text/html; charset=utf-8",
                INDEX_HTML.encode("utf-8"),
            )
            return

        if parsed.path == "/favicon.ico":
            self.send_response(HTTPStatus.NO_CONTENT)
            self.end_headers()
            return

        if parsed.path.startswith("/api/download/"):
            parts = parsed.path.strip("/").split("/")
            if len(parts) != 4:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Invalid download path"})
                return
            _, _, token, fmt = parts
            with _CACHE_LOCK:
                stored = _REPORT_CACHE.get(token)
            if stored is None:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "Report expired or not found"})
                return
            if fmt == "xlsx":
                self._send_bytes(
                    HTTPStatus.OK,
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    stored.xlsx_bytes,
                    filename="customsmatch_report.xlsx",
                )
            elif fmt == "html":
                self._send_bytes(
                    HTTPStatus.OK,
                    "text/html; charset=utf-8",
                    stored.html_bytes,
                    filename="customsmatch_report.html",
                )
            elif fmt == "json":
                self._send_bytes(
                    HTTPStatus.OK,
                    "application/json; charset=utf-8",
                    stored.json_bytes,
                    filename="customsmatch_report.json",
                )
            else:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": f"Unknown format: {fmt}"})
            return

        self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/api/sample":
            try:
                payload = _run_sample_pair()
                self._send_json(HTTPStatus.OK, payload)
            except Exception as exc:
                self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": str(exc)})
            return

        if parsed.path == "/api/check":
            content_type = self.headers.get("Content-Type", "")
            content_length = int(self.headers.get("Content-Length", "0") or "0")
            if content_length <= 0 or content_length > _MAX_UPLOAD_BYTES:
                self._send_json(
                    HTTPStatus.BAD_REQUEST,
                    {"error": f"Upload must be between 1 byte and {_MAX_UPLOAD_BYTES // (1024 * 1024)} MB."},
                )
                return
            if "multipart/form-data" not in content_type:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Expected multipart/form-data upload."})
                return

            body = self.rfile.read(content_length)
            fields, files = _parse_multipart(content_type, body)

            if "invoice" not in files or "packing_list" not in files:
                self._send_json(
                    HTTPStatus.BAD_REQUEST,
                    {"error": "Both 'invoice' and 'packing_list' files are required."},
                )
                return

            inv_name, inv_bytes = files["invoice"]
            pl_name, pl_bytes = files["packing_list"]
            weight_tol = _safe_float(fields.get("weight_tolerance"), 0.25)
            qty_tol = _safe_float(fields.get("qty_tolerance"), 0.001)
            amt_tol = _safe_float(fields.get("amount_tolerance"), 0.05)

            try:
                with tempfile.TemporaryDirectory() as tmp:
                    tmp_dir = Path(tmp)
                    inv_path = tmp_dir / f"inv_{inv_name}"
                    pl_path = tmp_dir / f"pl_{pl_name}"
                    inv_path.write_bytes(inv_bytes)
                    pl_path.write_bytes(pl_bytes)

                    inv_doc = parse_document(inv_path, doc_type="commercial_invoice")
                    pl_doc = parse_document(pl_path, doc_type="packing_list")
                    # Preserve original uploaded filenames in report
                    inv_doc.file_path = inv_name
                    pl_doc.file_path = pl_name

                warnings = [
                    f"{Path(d.file_path).name}: {w}"
                    for d in (inv_doc, pl_doc)
                    for w in d.warnings
                ]
                report = reconcile_documents(
                    inv_doc,
                    pl_doc,
                    weight_tolerance_kg=weight_tol,
                    qty_tolerance=qty_tol,
                    amount_tolerance=amt_tol,
                )
                payload = _build_response_payload(report, warnings)
                self._send_json(HTTPStatus.OK, payload)
            except Exception as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            return

        self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})


def create_server(host: str = "127.0.0.1", port: int = 8765) -> ThreadingHTTPServer:
    return ThreadingHTTPServer((host, port), CustomsMatchHandler)


def run_ui(host: str = "127.0.0.1", port: int = 8765, open_browser: bool = True) -> None:
    server = create_server(host=host, port=port)
    url = f"http://{host}:{server.server_port}"
    print(f"customsmatch UI running at {url}")
    print("Press Ctrl+C to stop.")
    if open_browser:
        threading.Timer(0.4, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        server.server_close()
