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
  <title>CustomsMatch — Pre-filing Reconciliation</title>
  <style>
    :root {
      --bg: #f4f6f9;
      --surface: #ffffff;
      --surface-subtle: #f8fafc;
      --border: #e2e8f0;
      --border-strong: #cbd5e1;
      --ink: #0f172a;
      --ink-secondary: #475569;
      --ink-muted: #64748b;
      --accent: #1d4ed8;
      --accent-hover: #1e40af;
      --accent-soft: #eff6ff;
      --accent-border: #bfdbfe;
      --crit: #b91c1c;
      --crit-bg: #fef2f2;
      --crit-border: #fecaca;
      --warn: #b45309;
      --warn-bg: #fffbeb;
      --warn-border: #fde68a;
      --ok: #047857;
      --ok-bg: #ecfdf5;
      --ok-border: #a7f3d0;
      --info: #0369a1;
      --info-bg: #f0f9ff;
      --shadow-sm: 0 1px 2px rgba(15, 23, 42, 0.04);
      --shadow-md: 0 6px 20px rgba(15, 23, 42, 0.06), 0 1px 3px rgba(15, 23, 42, 0.04);
      --radius: 10px;
      --radius-sm: 7px;
      --mono: ui-monospace, SFMono-Regular, "SF Mono", Menlo, Consolas, monospace;
      --sans: ui-sans-serif, system-ui, -apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
    }

    * { box-sizing: border-box; }

    body {
      margin: 0;
      background:
        radial-gradient(1200px 420px at 50% -120px, rgba(29, 78, 216, 0.07), transparent 70%),
        var(--bg);
      color: var(--ink);
      font-family: var(--sans);
      font-size: 13.5px;
      line-height: 1.5;
      -webkit-font-smoothing: antialiased;
      min-height: 100vh;
    }

    /* Sticky Top Navbar */
    .navbar {
      position: sticky;
      top: 0;
      z-index: 40;
      background: rgba(255, 255, 255, 0.88);
      backdrop-filter: blur(12px);
      -webkit-backdrop-filter: blur(12px);
      border-bottom: 1px solid var(--border);
    }
    .navbar-inner {
      max-width: 1160px;
      margin: 0 auto;
      padding: 0 24px;
      height: 60px;
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 16px;
    }
    .brand {
      display: flex;
      align-items: center;
      gap: 10px;
      text-decoration: none;
      color: var(--ink);
      font-weight: 700;
      font-size: 15px;
      letter-spacing: -0.02em;
    }
    .brand-icon {
      width: 30px;
      height: 30px;
      border-radius: 8px;
      background: linear-gradient(135deg, #0f172a 0%, #1d4ed8 100%);
      color: #ffffff;
      display: grid;
      place-items: center;
      box-shadow: 0 2px 6px rgba(29, 78, 216, 0.28);
      flex: none;
    }
    .brand-tag {
      font-family: var(--mono);
      font-size: 10.5px;
      font-weight: 600;
      color: var(--ink-muted);
      background: var(--surface-subtle);
      border: 1px solid var(--border);
      padding: 2px 6px;
      border-radius: 999px;
      margin-left: 2px;
    }
    .nav-right {
      display: flex;
      align-items: center;
      gap: 12px;
    }
    .local-pill {
      display: inline-flex;
      align-items: center;
      gap: 7px;
      font-size: 12px;
      font-weight: 500;
      color: var(--ink-secondary);
      background: var(--surface-subtle);
      border: 1px solid var(--border);
      padding: 5px 11px;
      border-radius: 999px;
      white-space: nowrap;
    }
    .dot-live {
      width: 7px;
      height: 7px;
      border-radius: 50%;
      background: #10b981;
      box-shadow: 0 0 0 3px rgba(16, 185, 129, 0.18);
    }

    main {
      max-width: 1160px;
      margin: 0 auto;
      padding: 32px 24px 72px;
    }

    /* Page Intro */
    .page-head {
      display: flex;
      justify-content: space-between;
      align-items: flex-end;
      gap: 20px;
      margin-bottom: 24px;
      flex-wrap: wrap;
    }
    .page-head h1 {
      margin: 0 0 6px 0;
      font-size: 26px;
      font-weight: 750;
      letter-spacing: -0.03em;
      color: var(--ink);
      line-height: 1.15;
    }
    .page-head p {
      margin: 0;
      color: var(--ink-secondary);
      font-size: 14px;
      max-width: 600px;
    }

    /* Surface Card */
    .card {
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: var(--radius);
      box-shadow: var(--shadow-md);
      overflow: hidden;
      margin-bottom: 22px;
    }
    .card-body { padding: 22px; }

    /* Dropzone Grid */
    .drop-stage {
      display: grid;
      grid-template-columns: 1fr auto 1fr;
      gap: 14px;
      align-items: stretch;
    }
    @media (max-width: 760px) {
      .drop-stage { grid-template-columns: 1fr; }
      .stage-connector { display: none; }
    }
    .stage-connector {
      display: grid;
      place-items: center;
      color: var(--ink-muted);
    }
    .connector-circle {
      width: 34px;
      height: 34px;
      border-radius: 50%;
      background: var(--surface-subtle);
      border: 1px solid var(--border);
      display: grid;
      place-items: center;
    }
    .dropzone {
      position: relative;
      border: 1.5px dashed var(--border-strong);
      border-radius: var(--radius);
      background: var(--surface-subtle);
      padding: 24px 20px;
      cursor: pointer;
      display: flex;
      align-items: flex-start;
      gap: 14px;
      transition: border-color 0.16s ease, background 0.16s ease, box-shadow 0.16s ease, transform 0.16s ease;
    }
    .dropzone:hover {
      border-color: var(--accent);
      background: var(--accent-soft);
    }
    .dropzone.dragover {
      border-color: var(--accent);
      background: var(--accent-soft);
      box-shadow: 0 0 0 4px rgba(29, 78, 216, 0.12);
      transform: translateY(-1px);
    }
    .dropzone.has-file {
      border-style: solid;
      border-color: #93c5fd;
      background: #ffffff;
      box-shadow: var(--shadow-sm);
    }
    .dz-icon {
      width: 42px;
      height: 42px;
      border-radius: 9px;
      background: #ffffff;
      border: 1px solid var(--border);
      color: var(--ink-secondary);
      display: grid;
      place-items: center;
      flex: none;
      box-shadow: var(--shadow-sm);
      transition: color 0.15s ease, border-color 0.15s ease, background 0.15s ease;
    }
    .dropzone:hover .dz-icon,
    .dropzone.dragover .dz-icon {
      color: var(--accent);
      border-color: var(--accent-border);
    }
    .dropzone.has-file .dz-icon {
      background: var(--accent-soft);
      border-color: var(--accent-border);
      color: var(--accent);
    }
    .dz-content { min-width: 0; flex: 1; }
    .dz-eyebrow {
      display: block;
      font-size: 11px;
      font-weight: 700;
      text-transform: uppercase;
      letter-spacing: 0.05em;
      color: var(--ink-muted);
      margin-bottom: 3px;
    }
    .dz-title {
      display: block;
      font-size: 15px;
      font-weight: 650;
      color: var(--ink);
      margin-bottom: 4px;
    }
    .dz-hint {
      display: block;
      font-size: 12.5px;
      color: var(--ink-muted);
    }
    .dz-hint span {
      color: var(--accent);
      font-weight: 600;
    }
    .dz-meta {
      display: none;
      align-items: center;
      gap: 8px;
      margin-top: 8px;
      flex-wrap: wrap;
    }
    .dropzone.has-file .dz-meta { display: flex; }
    .dropzone.has-file .dz-hint { display: none; }
    .file-chip {
      display: inline-flex;
      align-items: center;
      gap: 6px;
      font-family: var(--mono);
      font-size: 11.5px;
      font-weight: 500;
      color: var(--ink);
      background: var(--surface-subtle);
      border: 1px solid var(--border);
      padding: 3px 8px;
      border-radius: 6px;
      max-width: 100%;
      overflow: hidden;
      text-overflow: ellipsis;
      white-space: nowrap;
    }
    .file-size {
      font-size: 11px;
      color: var(--ink-muted);
    }
    .dz-clear {
      position: absolute;
      top: 10px;
      right: 10px;
      width: 24px;
      height: 24px;
      border-radius: 6px;
      border: 1px solid var(--border);
      background: #ffffff;
      color: var(--ink-muted);
      display: none;
      place-items: center;
      cursor: pointer;
      padding: 0;
      font-size: 14px;
      line-height: 1;
    }
    .dropzone.has-file .dz-clear { display: grid; }
    .dz-clear:hover {
      color: var(--crit);
      border-color: var(--crit-border);
      background: var(--crit-bg);
    }
    input[type="file"] { display: none; }

    /* Action Bar */
    .action-bar {
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 14px;
      padding: 14px 22px;
      background: var(--surface-subtle);
      border-top: 1px solid var(--border);
      flex-wrap: wrap;
    }
    .action-left {
      display: flex;
      align-items: center;
      gap: 10px;
      flex-wrap: wrap;
    }
    details.tol-details {
      position: relative;
    }
    details.tol-details summary {
      list-style: none;
      cursor: pointer;
      display: inline-flex;
      align-items: center;
      gap: 6px;
      font-size: 12.5px;
      font-weight: 500;
      color: var(--ink-secondary);
      padding: 7px 11px;
      border-radius: var(--radius-sm);
      border: 1px solid transparent;
      user-select: none;
    }
    details.tol-details summary::-webkit-details-marker { display: none; }
    details.tol-details summary:hover {
      background: #ffffff;
      border-color: var(--border);
      color: var(--ink);
    }
    .tol-panel {
      display: flex;
      flex-wrap: wrap;
      gap: 16px;
      padding: 14px 22px;
      background: #ffffff;
      border-top: 1px solid var(--border);
      font-size: 12.5px;
      color: var(--ink-secondary);
    }
    .tol-panel[hidden] { display: none; }
    .tol-field {
      display: flex;
      align-items: center;
      gap: 8px;
    }
    .tol-field label { font-weight: 500; }
    .tol-field input {
      width: 82px;
      padding: 5px 8px;
      border: 1px solid var(--border-strong);
      border-radius: 6px;
      font-family: var(--mono);
      font-size: 12px;
      color: var(--ink);
      background: #ffffff;
    }
    .tol-field input:focus {
      outline: 2px solid rgba(29, 78, 216, 0.25);
      border-color: var(--accent);
    }

    /* Buttons */
    .btn {
      display: inline-flex;
      align-items: center;
      justify-content: center;
      gap: 7px;
      font-family: inherit;
      font-size: 13px;
      font-weight: 600;
      padding: 8px 15px;
      border-radius: var(--radius-sm);
      border: 1px solid transparent;
      cursor: pointer;
      text-decoration: none;
      transition: background 0.14s ease, border-color 0.14s ease, color 0.14s ease, box-shadow 0.14s ease;
      white-space: nowrap;
    }
    .btn-primary {
      background: var(--accent);
      color: #ffffff;
      box-shadow: 0 1px 2px rgba(29, 78, 216, 0.25);
    }
    .btn-primary:hover:not(:disabled) {
      background: var(--accent-hover);
      box-shadow: 0 3px 10px rgba(29, 78, 216, 0.25);
    }
    .btn-primary:disabled {
      background: #cbd5e1;
      color: #ffffff;
      box-shadow: none;
      cursor: not-allowed;
    }
    .btn-secondary {
      background: #ffffff;
      color: var(--ink);
      border-color: var(--border-strong);
      box-shadow: var(--shadow-sm);
    }
    .btn-secondary:hover:not(:disabled) {
      background: var(--surface-subtle);
      border-color: #94a3b8;
    }
    .btn-sm {
      padding: 6px 11px;
      font-size: 12px;
    }
    .btn-icon { width: 15px; height: 15px; flex: none; }

    .spinner {
      width: 14px;
      height: 14px;
      border: 2px solid rgba(255, 255, 255, 0.35);
      border-top-color: #ffffff;
      border-radius: 50%;
      animation: spin 0.7s linear infinite;
      display: none;
    }
    .is-loading .spinner { display: inline-block; }
    @keyframes spin { to { transform: rotate(360deg); } }

    /* Alerts */
    .alert {
      display: none;
      padding: 12px 16px;
      border-radius: var(--radius-sm);
      font-size: 13px;
      margin-bottom: 18px;
      border: 1px solid;
      align-items: flex-start;
      gap: 10px;
    }
    .alert.show { display: flex; }
    .alert-error {
      background: var(--crit-bg);
      border-color: var(--crit-border);
      color: var(--crit);
    }
    .alert-warn {
      background: var(--warn-bg);
      border-color: var(--warn-border);
      color: var(--warn);
    }

    /* Results */
    #results { display: none; }
    #results.show {
      display: block;
      animation: fadeUp 0.22s ease;
    }
    @keyframes fadeUp {
      from { opacity: 0; transform: translateY(6px); }
      to { opacity: 1; transform: translateY(0); }
    }

    .verdict-banner {
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 18px;
      padding: 18px 22px;
      border-bottom: 1px solid var(--border);
      flex-wrap: wrap;
    }
    .verdict-banner.v-DO_NOT_FILE {
      background: linear-gradient(90deg, #fef2f2 0%, #ffffff 60%);
      border-left: 4px solid #dc2626;
    }
    .verdict-banner.v-REVIEW_REQUIRED {
      background: linear-gradient(90deg, #fffbeb 0%, #ffffff 60%);
      border-left: 4px solid #d97706;
    }
    .verdict-banner.v-READY {
      background: linear-gradient(90deg, #ecfdf5 0%, #ffffff 60%);
      border-left: 4px solid #059669;
    }
    .verdict-main {
      display: flex;
      align-items: center;
      gap: 13px;
    }
    .verdict-icon {
      width: 38px;
      height: 38px;
      border-radius: 9px;
      display: grid;
      place-items: center;
      flex: none;
    }
    .v-DO_NOT_FILE .verdict-icon { background: #fee2e2; color: #b91c1c; }
    .v-REVIEW_REQUIRED .verdict-icon { background: #fef3c7; color: #b45309; }
    .v-READY .verdict-icon { background: #d1fae5; color: #047857; }
    .verdict-title {
      font-size: 16px;
      font-weight: 750;
      letter-spacing: -0.02em;
      color: var(--ink);
    }
    .verdict-sub {
      font-size: 12.5px;
      color: var(--ink-secondary);
      margin-top: 2px;
    }
    .exports {
      display: flex;
      align-items: center;
      gap: 8px;
      flex-wrap: wrap;
    }

    /* KPI Strip */
    .kpi-grid {
      display: grid;
      grid-template-columns: repeat(4, 1fr);
      border-bottom: 1px solid var(--border);
      background: var(--surface);
    }
    @media (max-width: 700px) {
      .kpi-grid { grid-template-columns: repeat(2, 1fr); }
    }
    .kpi {
      padding: 16px 20px;
      border-right: 1px solid var(--border);
    }
    .kpi:last-child { border-right: none; }
    .kpi-label {
      font-size: 11.5px;
      font-weight: 600;
      color: var(--ink-muted);
      text-transform: uppercase;
      letter-spacing: 0.04em;
    }
    .kpi-val {
      font-size: 26px;
      font-weight: 750;
      font-variant-numeric: tabular-nums;
      letter-spacing: -0.03em;
      margin-top: 3px;
      line-height: 1.1;
    }
    .kpi-sub {
      font-size: 11.5px;
      color: var(--ink-muted);
      margin-top: 3px;
    }

    /* Accessible Tabs */
    .tabs-bar {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
      padding: 0 22px;
      background: var(--surface-subtle);
      border-bottom: 1px solid var(--border);
      flex-wrap: wrap;
    }
    .tablist {
      display: flex;
      gap: 4px;
      overflow-x: auto;
    }
    .tab-btn {
      position: relative;
      background: transparent;
      border: none;
      padding: 13px 14px;
      font-family: inherit;
      font-size: 13px;
      font-weight: 600;
      color: var(--ink-muted);
      cursor: pointer;
      display: inline-flex;
      align-items: center;
      gap: 7px;
      white-space: nowrap;
      flex: none;
    }
    .tab-btn:hover { color: var(--ink); }
    .tab-btn[aria-selected="true"] {
      color: var(--accent);
    }
    .tab-btn[aria-selected="true"]::after {
      content: "";
      position: absolute;
      inset: auto 0 0;
      border-block-end: 2.5px solid var(--accent);
    }
    .tab-count {
      font-family: var(--mono);
      font-size: 11px;
      padding: 1px 6px;
      border-radius: 999px;
      background: #e2e8f0;
      color: var(--ink-secondary);
    }
    .tab-btn[aria-selected="true"] .tab-count {
      background: var(--accent-soft);
      color: var(--accent);
    }

    /* Filter Toolbar */
    .filter-bar {
      display: flex;
      align-items: center;
      gap: 8px;
      padding: 12px 22px;
      border-bottom: 1px solid var(--border);
      flex-wrap: wrap;
      justify-content: space-between;
    }
    .chips { display: flex; gap: 6px; flex-wrap: wrap; }
    .chip {
      font-family: inherit;
      font-size: 12px;
      font-weight: 600;
      padding: 4px 11px;
      border-radius: 999px;
      border: 1px solid var(--border);
      background: #ffffff;
      color: var(--ink-secondary);
      cursor: pointer;
    }
    .chip:hover { border-color: var(--border-strong); color: var(--ink); }
    .chip.active {
      background: var(--ink);
      color: #ffffff;
      border-color: var(--ink);
    }
    .search-input {
      padding: 5px 10px;
      border: 1px solid var(--border-strong);
      border-radius: 6px;
      font-family: inherit;
      font-size: 12.5px;
      width: 220px;
      color: var(--ink);
      background: #ffffff;
    }
    .search-input:focus {
      outline: 2px solid rgba(29, 78, 216, 0.2);
      border-color: var(--accent);
    }

    /* Tables */
    .panel-inner { padding: 0; }
    .table-wrapper {
      overflow: auto;
      max-inline-size: 100%;
      max-block-size: min(560px, 72vh);
      container-type: inline-size;
    }
    table {
      width: 100%;
      border-collapse: separate;
      border-spacing: 0;
      font-size: 12.75px;
    }
    thead th {
      position: sticky;
      top: 0;
      z-index: 2;
      background: #f8fafc;
      color: var(--ink-muted);
      font-size: 11px;
      font-weight: 700;
      text-transform: uppercase;
      letter-spacing: 0.04em;
      text-align: left;
      padding: 10px 14px;
      border-bottom: 1px solid var(--border);
      white-space: nowrap;
    }
    tbody td {
      padding: 12px 14px;
      border-bottom: 1px solid #f1f5f9;
      vertical-align: top;
      color: var(--ink);
    }
    tbody tr:hover td { background: #f8fafc; }
    tbody tr:last-child td { border-bottom: none; }
    tr.row-diff td { background: #fffbeb; }
    tr.row-diff:hover td { background: #fef3c7; }

    .badge {
      display: inline-flex;
      align-items: center;
      gap: 5px;
      padding: 3px 8px;
      border-radius: 999px;
      font-size: 10.5px;
      font-weight: 700;
      letter-spacing: 0.03em;
      white-space: nowrap;
    }
    .b-CRITICAL, .b-MISSING_IN_PACKING_LIST, .b-MISSING_IN_INVOICE {
      background: var(--crit-bg); color: var(--crit); border: 1px solid var(--crit-border);
    }
    .b-WARNING, .b-MISMATCH {
      background: var(--warn-bg); color: var(--warn); border: 1px solid var(--warn-border);
    }
    .b-INFO { background: var(--info-bg); color: var(--info); border: 1px solid #bae6fd; }
    .b-MATCH { background: var(--ok-bg); color: var(--ok); border: 1px solid var(--ok-border); }

    .mono {
      font-family: var(--mono);
      font-size: 12px;
    }
    .num {
      text-align: right;
      font-variant-numeric: tabular-nums;
      white-space: nowrap;
    }
    .diff-cell {
      font-weight: 650;
      color: var(--crit);
      white-space: nowrap;
    }
    .muted { color: var(--ink-muted); font-size: 12px; }
    .rec { color: var(--ink-muted); font-size: 12px; margin-top: 3px; }
    .page-tag {
      display: inline-block;
      font-family: var(--mono);
      font-size: 11px;
      color: var(--ink-secondary);
      background: var(--surface-subtle);
      border: 1px solid var(--border);
      padding: 2px 6px;
      border-radius: 5px;
      white-space: nowrap;
    }
    .empty-state {
      text-align: center;
      padding: 40px 20px;
      color: var(--ok);
      font-weight: 600;
    }
    .footer-note {
      text-align: center;
      font-size: 12px;
      color: var(--ink-muted);
      margin-top: 8px;
    }
    .empty-guide {
      display: grid;
      grid-template-columns: repeat(3, 1fr);
      gap: 14px;
      margin-top: 18px;
    }
    @media (max-width: 720px) {
      .empty-guide { grid-template-columns: 1fr; }
    }
    .guide-item {
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: var(--radius);
      padding: 16px 18px;
      box-shadow: var(--shadow-sm);
    }
    .guide-num {
      font-family: var(--mono);
      font-size: 11px;
      font-weight: 700;
      color: var(--accent);
      margin-bottom: 6px;
    }
    .guide-title {
      font-size: 13.5px;
      font-weight: 650;
      color: var(--ink);
      margin-bottom: 4px;
    }
    .guide-desc {
      font-size: 12.5px;
      color: var(--ink-muted);
      margin: 0;
    }
  </style>
</head>
<body>
  <header class="navbar">
    <div class="navbar-inner">
      <div class="brand">
        <span class="brand-icon" aria-hidden="true">
          <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M9 12l2 2 4-4"/>
            <path d="M4 6a2 2 0 0 1 2-2h7l5 5v9a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2z"/>
          </svg>
        </span>
        <span>CustomsMatch</span>
        <span class="brand-tag">v0.1</span>
      </div>
      <div class="nav-right">
        <span class="local-pill" title="All processing happens locally on your machine">
          <span class="dot-live" aria-hidden="true"></span>
          Local only · 127.0.0.1
        </span>
      </div>
    </div>
  </header>

  <main>
    <div class="page-head">
      <div>
        <h1>Pre-filing reconciliation</h1>
        <p>Compare a Commercial Invoice against a Packing List locally to catch quantity, weight, HS code, and line-item mismatches before customs submission.</p>
      </div>
    </div>

    <div class="card">
      <form id="check-form">
        <div class="card-body">
          <div class="drop-stage">
            <label class="dropzone" id="dz-inv" for="file-inv">
              <span class="dz-icon" aria-hidden="true">
                <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">
                  <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/>
                  <polyline points="14 2 14 8 20 8"/>
                  <line x1="8" y1="13" x2="16" y2="13"/>
                  <line x1="8" y1="17" x2="13" y2="17"/>
                </svg>
              </span>
              <span class="dz-content">
                <span class="dz-eyebrow">Document 1</span>
                <span class="dz-title">Commercial Invoice</span>
                <span class="dz-hint">Drop file here or <span>browse</span> · PDF, CSV, TSV, XLSX</span>
                <span class="dz-meta">
                  <span class="file-chip" id="name-inv"></span>
                  <span class="file-size" id="size-inv"></span>
                </span>
              </span>
              <button type="button" class="dz-clear" id="clear-inv" title="Remove file" aria-label="Remove invoice">&times;</button>
              <input type="file" id="file-inv" name="invoice" accept=".pdf,.csv,.tsv,.xlsx,.xlsm" />
            </label>

            <div class="stage-connector" aria-hidden="true">
              <div class="connector-circle">
                <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                  <path d="M7 16V4m0 0L3 8m4-4l4 4"/>
                  <path d="M17 8v12m0 0l4-4m-4 4l-4-4"/>
                </svg>
              </div>
            </div>

            <label class="dropzone" id="dz-pl" for="file-pl">
              <span class="dz-icon" aria-hidden="true">
                <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">
                  <path d="M21 16V8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16z"/>
                  <polyline points="3.27 6.96 12 12.01 20.73 6.96"/>
                  <line x1="12" y1="22.08" x2="12" y2="12"/>
                </svg>
              </span>
              <span class="dz-content">
                <span class="dz-eyebrow">Document 2</span>
                <span class="dz-title">Packing List</span>
                <span class="dz-hint">Drop file here or <span>browse</span> · PDF, CSV, TSV, XLSX</span>
                <span class="dz-meta">
                  <span class="file-chip" id="name-pl"></span>
                  <span class="file-size" id="size-pl"></span>
                </span>
              </span>
              <button type="button" class="dz-clear" id="clear-pl" title="Remove file" aria-label="Remove packing list">&times;</button>
              <input type="file" id="file-pl" name="packing_list" accept=".pdf,.csv,.tsv,.xlsx,.xlsm" />
            </label>
          </div>
        </div>

        <div class="action-bar">
          <div class="action-left">
            <button type="submit" class="btn btn-primary" id="btn-submit" disabled>
              <span class="spinner" aria-hidden="true"></span>
              <span id="btn-submit-text">Run reconciliation</span>
            </button>
            <button type="button" class="btn btn-secondary" id="btn-sample">
              <svg class="btn-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                <polygon points="5 3 19 12 5 21 5 3"/>
              </svg>
              Try sample shipment
            </button>
          </div>
          <button type="button" class="btn btn-secondary btn-sm" id="btn-tol" aria-expanded="false" aria-controls="tol-panel">
            <svg class="btn-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
              <line x1="4" y1="21" x2="4" y2="14"/><line x1="4" y1="10" x2="4" y2="3"/>
              <line x1="12" y1="21" x2="12" y2="12"/><line x1="12" y1="8" x2="12" y2="3"/>
              <line x1="20" y1="21" x2="20" y2="16"/><line x1="20" y1="12" x2="20" y2="3"/>
              <line x1="1" y1="14" x2="7" y2="14"/><line x1="9" y1="8" x2="15" y2="8"/>
              <line x1="17" y1="16" x2="23" y2="16"/>
            </svg>
            Tolerances
          </button>
        </div>

        <div class="tol-panel" id="tol-panel" hidden>
          <div class="tol-field">
            <label for="tol-weight">Weight (kg)</label>
            <input id="tol-weight" type="number" step="0.01" min="0" name="weight_tolerance" value="0.25" />
          </div>
          <div class="tol-field">
            <label for="tol-qty">Quantity</label>
            <input id="tol-qty" type="number" step="0.001" min="0" name="qty_tolerance" value="0.001" />
          </div>
          <div class="tol-field">
            <label for="tol-amt">Amount</label>
            <input id="tol-amt" type="number" step="0.01" min="0" name="amount_tolerance" value="0.05" />
          </div>
        </div>
      </form>
    </div>

    <div class="alert alert-error" id="error-box" role="alert"></div>
    <div class="alert alert-warn" id="warn-box" role="status"></div>

    <!-- Onboarding feature strip (shown before results) -->
    <div class="empty-guide" id="empty-guide">
      <div class="guide-item">
        <div class="guide-num">01 · HEADER &amp; MATH</div>
        <div class="guide-title">Totals &amp; customs metadata</div>
        <p class="guide-desc">Checks invoice ref, PO, origin, Incoterm, carton counts, net/gross weights, and line arithmetic.</p>
      </div>
      <div class="guide-item">
        <div class="guide-num">02 · LINE MATCHING</div>
        <div class="guide-title">4-pass SKU &amp; HS alignment</div>
        <p class="guide-desc">Flags missing or undeclared items, quantity gaps, UOM conflicts, and HS code mismatches with source pages.</p>
      </div>
      <div class="guide-item">
        <div class="guide-num">03 · AUDIT EXPORTS</div>
        <div class="guide-title">Ready for your brokerage team</div>
        <p class="guide-desc">Download a formatted Excel workbook, printable HTML audit sheet, or structured JSON payload.</p>
      </div>
    </div>

    <!-- Results Card -->
    <section class="card" id="results" aria-live="polite">
      <div class="verdict-banner" id="verdict-banner">
        <div class="verdict-main">
          <div class="verdict-icon" id="verdict-icon" aria-hidden="true"></div>
          <div>
            <div class="verdict-title" id="verdict-title"></div>
            <div class="verdict-sub" id="verdict-sub"></div>
          </div>
        </div>
        <div class="exports">
          <a class="btn btn-secondary btn-sm" id="dl-xlsx" href="#">
            <svg class="btn-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" y1="15" x2="12" y2="3"/></svg>
            Excel (.xlsx)
          </a>
          <a class="btn btn-secondary btn-sm" id="dl-html" href="#">
            <svg class="btn-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" y1="15" x2="12" y2="3"/></svg>
            HTML
          </a>
          <a class="btn btn-secondary btn-sm" id="dl-json" href="#">
            <svg class="btn-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" y1="15" x2="12" y2="3"/></svg>
            JSON
          </a>
        </div>
      </div>

      <div class="kpi-grid" id="kpi-grid"></div>

      <div class="tabs-bar">
        <div class="tablist" role="tablist" aria-label="Reconciliation views">
          <button type="button" role="tab" class="tab-btn" id="tab-findings" aria-selected="true" data-panel="panel-findings">
            Findings <span class="tab-count" id="count-findings">0</span>
          </button>
          <button type="button" role="tab" class="tab-btn" id="tab-lines" aria-selected="false" data-panel="panel-lines">
            Line comparison <span class="tab-count" id="count-lines">0</span>
          </button>
          <button type="button" role="tab" class="tab-btn" id="tab-headers" aria-selected="false" data-panel="panel-headers">
            Header audit <span class="tab-count" id="count-headers">12</span>
          </button>
        </div>
      </div>

      <div role="tabpanel" id="panel-findings" aria-labelledby="tab-findings">
        <div class="panel-inner">
          <div class="filter-bar">
            <div class="chips" role="group" aria-label="Filter by severity">
              <button type="button" class="chip active" data-sev="ALL">All</button>
              <button type="button" class="chip" data-sev="CRITICAL">Critical</button>
              <button type="button" class="chip" data-sev="WARNING">Warning</button>
            </div>
            <input type="search" class="search-input" id="search-findings" placeholder="Search SKU, code, or message..." />
          </div>
          <div class="table-wrapper" tabindex="0" role="region" aria-label="Discrepancy findings table">
            <table>
              <thead>
                <tr>
                  <th>Severity</th>
                  <th>Check code</th>
                  <th>SKU</th>
                  <th>Details &amp; recommendation</th>
                  <th>Invoice</th>
                  <th>Packing list</th>
                  <th>Page</th>
                </tr>
              </thead>
              <tbody id="findings-body"></tbody>
            </table>
          </div>
        </div>
      </div>

      <div role="tabpanel" id="panel-lines" aria-labelledby="tab-lines" hidden>
        <div class="panel-inner">
          <div class="table-wrapper" tabindex="0" role="region" aria-label="Line by line comparison table">
            <table>
              <thead>
                <tr>
                  <th>Status</th>
                  <th>SKU</th>
                  <th>Description</th>
                  <th class="num">INV Qty</th>
                  <th class="num">PL Qty</th>
                  <th>INV HS</th>
                  <th>PL HS</th>
                  <th class="num">Net (kg)</th>
                  <th class="num">Gross (kg)</th>
                  <th>Notes</th>
                </tr>
              </thead>
              <tbody id="lines-body"></tbody>
            </table>
          </div>
        </div>
      </div>

      <div role="tabpanel" id="panel-headers" aria-labelledby="tab-headers" hidden>
        <div class="panel-inner">
          <div class="table-wrapper" tabindex="0" role="region" aria-label="Header fields comparison table">
            <table>
              <thead>
                <tr>
                  <th>Field</th>
                  <th>Commercial Invoice</th>
                  <th>Packing List</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody id="header-body"></tbody>
            </table>
          </div>
        </div>
      </div>
    </section>

    <div class="footer-note">All checks run locally in your Python process. Verify flagged discrepancies against source PDFs before customs filing.</div>
  </main>

  <script>
    const form = document.getElementById("check-form");
    const invInput = document.getElementById("file-inv");
    const plInput = document.getElementById("file-pl");
    const submitBtn = document.getElementById("btn-submit");
    const submitText = document.getElementById("btn-submit-text");
    const sampleBtn = document.getElementById("btn-sample");
    const tolBtn = document.getElementById("btn-tol");
    const tolPanel = document.getElementById("tol-panel");
    const errorBox = document.getElementById("error-box");
    const warnBox = document.getElementById("warn-box");
    const emptyGuide = document.getElementById("empty-guide");
    const resultsEl = document.getElementById("results");

    let currentFindings = [];
    let activeSeverity = "ALL";

    function fmtBytes(bytes) {
      if (bytes < 1024) return bytes + " B";
      if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + " KB";
      return (bytes / (1024 * 1024)).toFixed(2) + " MB";
    }

    function updateFileUI(input, dzId, nameId, sizeId) {
      const dz = document.getElementById(dzId);
      const nameEl = document.getElementById(nameId);
      const sizeEl = document.getElementById(sizeId);
      if (input.files && input.files.length > 0) {
        nameEl.textContent = input.files[0].name;
        sizeEl.textContent = fmtBytes(input.files[0].size);
        dz.classList.add("has-file");
      } else {
        nameEl.textContent = "";
        sizeEl.textContent = "";
        dz.classList.remove("has-file");
      }
      submitBtn.disabled = !(invInput.files.length > 0 && plInput.files.length > 0);
    }

    function bindDropzone(dzId, input, nameId, sizeId, clearId) {
      const dz = document.getElementById(dzId);
      const clearBtn = document.getElementById(clearId);
      input.addEventListener("change", () => updateFileUI(input, dzId, nameId, sizeId));
      clearBtn.addEventListener("click", (e) => {
        e.preventDefault();
        e.stopPropagation();
        input.value = "";
        updateFileUI(input, dzId, nameId, sizeId);
      });
      dz.addEventListener("dragover", (e) => { e.preventDefault(); dz.classList.add("dragover"); });
      dz.addEventListener("dragleave", () => dz.classList.remove("dragover"));
      dz.addEventListener("drop", (e) => {
        e.preventDefault();
        dz.classList.remove("dragover");
        if (e.dataTransfer.files && e.dataTransfer.files.length > 0) {
          const dt = new DataTransfer();
          dt.items.add(e.dataTransfer.files[0]);
          input.files = dt.files;
          updateFileUI(input, dzId, nameId, sizeId);
        }
      });
    }

    bindDropzone("dz-inv", invInput, "name-inv", "size-inv", "clear-inv");
    bindDropzone("dz-pl", plInput, "name-pl", "size-pl", "clear-pl");

    tolBtn.addEventListener("click", () => {
      const expanded = tolBtn.getAttribute("aria-expanded") === "true";
      tolBtn.setAttribute("aria-expanded", String(!expanded));
      tolPanel.hidden = expanded;
    });

    // Accessible Tabs
    const tabBtns = Array.from(document.querySelectorAll(".tab-btn"));
    function selectTab(btn) {
      for (const t of tabBtns) {
        const isSel = t === btn;
        t.setAttribute("aria-selected", String(isSel));
        document.getElementById(t.dataset.panel).hidden = !isSel;
      }
    }
    tabBtns.forEach((btn, idx) => {
      btn.addEventListener("click", () => selectTab(btn));
      btn.addEventListener("keydown", (e) => {
        if (e.key === "ArrowRight") {
          const next = tabBtns[(idx + 1) % tabBtns.length];
          selectTab(next); next.focus();
        } else if (e.key === "ArrowLeft") {
          const prev = tabBtns[(idx - 1 + tabBtns.length) % tabBtns.length];
          selectTab(prev); prev.focus();
        }
      });
    });

    function esc(v) {
      return String(v == null ? "" : v)
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;");
    }

    function fmtNum(v) {
      if (v === null || v === undefined || v === "") return "—";
      const n = Number(v);
      if (Number.isNaN(n)) return esc(v);
      return Math.abs(n - Math.round(n)) < 1e-6 ? String(Math.round(n)) : n.toFixed(2);
    }

    function verdictMeta(v) {
      if (v === "READY") {
        return {
          title: "Ready to file",
          icon: '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><polyline points="20 6 9 17 4 12"/></svg>'
        };
      }
      if (v === "REVIEW_REQUIRED") {
        return {
          title: "Review required",
          icon: '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"/><line x1="12" y1="9" x2="12" y2="13"/><line x1="12" y1="17" x2="12.01" y2="17"/></svg>'
        };
      }
      return {
        title: "Do not file · Hold shipment",
        icon: '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"/><line x1="15" y1="9" x2="9" y2="15"/><line x1="9" y1="9" x2="15" y2="15"/></svg>'
      };
    }

    function renderFindingsTable() {
      const q = document.getElementById("search-findings").value.trim().toLowerCase();
      const filtered = currentFindings.filter((f) => {
        if (activeSeverity !== "ALL" && f.severity !== activeSeverity) return false;
        if (!q) return true;
        return `${f.code} ${f.sku} ${f.message} ${f.invoice_value} ${f.packing_list_value}`.toLowerCase().includes(q);
      });

      const fb = document.getElementById("findings-body");
      if (currentFindings.length === 0) {
        fb.innerHTML = '<tr><td colspan="7" class="empty-state">All checks passed. No discrepancies detected between documents.</td></tr>';
        return;
      }
      if (filtered.length === 0) {
        fb.innerHTML = '<tr><td colspan="7" class="empty-state" style="color:var(--ink-muted)">No findings match the current filter.</td></tr>';
        return;
      }
      fb.innerHTML = filtered.map((f) => {
        const pages = [];
        if (f.invoice_page) pages.push(`INV p.${f.invoice_page}`);
        if (f.packing_list_page) pages.push(`PL p.${f.packing_list_page}`);
        const pageHtml = pages.length ? pages.map((p) => `<span class="page-tag">${esc(p)}</span>`).join(" ") : '<span class="muted">Header</span>';
        return `
          <tr>
            <td><span class="badge b-${esc(f.severity)}">${esc(f.severity)}</span></td>
            <td class="mono">${esc(f.code)}</td>
            <td class="mono">${esc(f.sku || "—")}</td>
            <td>${esc(f.message)}${f.recommendation ? `<div class="rec">${esc(f.recommendation)}</div>` : ""}</td>
            <td class="diff-cell" style="color:var(--ink)">${esc(f.invoice_value || "—")}</td>
            <td class="diff-cell">${esc(f.packing_list_value || "—")}</td>
            <td>${pageHtml}</td>
          </tr>
        `;
      }).join("");
    }

    document.querySelectorAll(".chip").forEach((chip) => {
      chip.addEventListener("click", () => {
        document.querySelectorAll(".chip").forEach((c) => c.classList.remove("active"));
        chip.classList.add("active");
        activeSeverity = chip.dataset.sev;
        renderFindingsTable();
      });
    });
    document.getElementById("search-findings").addEventListener("input", renderFindingsTable);

    function renderReport(data) {
      const r = data.report;
      const s = r.summary;

      warnBox.classList.remove("show");
      if (data.warnings && data.warnings.length > 0) {
        warnBox.innerHTML = data.warnings.map((w) => `<div>${esc(w)}</div>`).join("");
        warnBox.classList.add("show");
      }

      const invName = r.invoice_file.split(/[\\/]/).pop();
      const plName = r.packing_list_file.split(/[\\/]/).pop();
      const vm = verdictMeta(r.verdict);

      const banner = document.getElementById("verdict-banner");
      banner.className = "verdict-banner v-" + r.verdict;
      document.getElementById("verdict-icon").innerHTML = vm.icon;
      document.getElementById("verdict-title").textContent = vm.title;
      document.getElementById("verdict-sub").textContent = `${invName}  vs  ${plName}  ·  ${r.generated_at}`;

      document.getElementById("dl-xlsx").href = `/api/download/${data.token}/xlsx`;
      document.getElementById("dl-html").href = `/api/download/${data.token}/html`;
      document.getElementById("dl-json").href = `/api/download/${data.token}/json`;

      document.getElementById("kpi-grid").innerHTML = `
        <div class="kpi">
          <div class="kpi-label">Critical errors</div>
          <div class="kpi-val" style="color:${s.critical_count > 0 ? "var(--crit)" : "var(--ink)"}">${s.critical_count}</div>
          <div class="kpi-sub">Must fix before filing</div>
        </div>
        <div class="kpi">
          <div class="kpi-label">Warnings</div>
          <div class="kpi-val" style="color:${s.warning_count > 0 ? "var(--warn)" : "var(--ink)"}">${s.warning_count}</div>
          <div class="kpi-sub">Review recommended</div>
        </div>
        <div class="kpi">
          <div class="kpi-label">Clean lines</div>
          <div class="kpi-val" style="color:${s.matched_clean > 0 ? "var(--ok)" : "var(--ink)"}">${s.matched_clean}</div>
          <div class="kpi-sub">of ${s.invoice_lines} invoice lines</div>
        </div>
        <div class="kpi">
          <div class="kpi-label">Missing items</div>
          <div class="kpi-val" style="color:${(s.missing_in_packing_list + s.missing_in_invoice) > 0 ? "var(--crit)" : "var(--ink)"}">${s.missing_in_packing_list + s.missing_in_invoice}</div>
          <div class="kpi-sub">${s.missing_in_packing_list} in PL · ${s.missing_in_invoice} in INV</div>
        </div>
      `;

      currentFindings = r.findings;
      document.getElementById("count-findings").textContent = r.findings.length;
      document.getElementById("count-lines").textContent = r.matches.length;
      renderFindingsTable();

      const lb = document.getElementById("lines-body");
      lb.innerHTML = r.matches.map((m) => {
        const ii = m.invoice_item;
        const pj = m.packing_item;
        const sku = (ii && ii.sku) || (pj && pj.sku) || "—";
        const desc = (ii && ii.description) || (pj && pj.description) || "—";
        const notes = m.issues && m.issues.length ? m.issues.join("; ") : "Aligned";
        const rowCls = m.status === "MATCH" ? "" : "row-diff";
        return `
          <tr class="${rowCls}">
            <td><span class="badge b-${esc(m.status)}">${esc(m.status.replace(/_/g, " "))}</span></td>
            <td class="mono">${esc(sku)}</td>
            <td>${esc(desc)}</td>
            <td class="num">${fmtNum(ii ? ii.quantity : null)}</td>
            <td class="num">${fmtNum(pj ? pj.quantity : null)}</td>
            <td class="mono">${esc((ii && ii.hs_code) || "—")}</td>
            <td class="mono">${esc((pj && pj.hs_code) || "—")}</td>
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
        ["Total Cartons", ih.total_cartons != null ? fmtNum(ih.total_cartons) : "", ph.total_cartons != null ? fmtNum(ph.total_cartons) : ""],
        ["Total Net Weight (kg)", ih.total_net_weight_kg != null ? fmtNum(ih.total_net_weight_kg) : "", ph.total_net_weight_kg != null ? fmtNum(ph.total_net_weight_kg) : ""],
        ["Total Gross Weight (kg)", ih.total_gross_weight_kg != null ? fmtNum(ih.total_gross_weight_kg) : "", ph.total_gross_weight_kg != null ? fmtNum(ph.total_gross_weight_kg) : ""],
        ["Total Value", ih.total_value != null ? fmtNum(ih.total_value) : "", ph.total_value != null ? fmtNum(ph.total_value) : ""],
      ];
      document.getElementById("header-body").innerHTML = hPairs.map(([k, iv, pv]) => {
        const mismatch = iv && pv && String(iv).trim().toLowerCase() !== String(pv).trim().toLowerCase();
        const badge = mismatch
          ? '<span class="badge b-CRITICAL">DIFF</span>'
          : (iv || pv ? '<span class="badge b-MATCH">OK</span>' : '<span class="muted">—</span>');
        return `<tr class="${mismatch ? "row-diff" : ""}"><td><strong>${esc(k)}</strong></td><td>${esc(iv || "—")}</td><td>${esc(pv || "—")}</td><td>${badge}</td></tr>`;
      }).join("");

      emptyGuide.style.display = "none";
      resultsEl.classList.add("show");
      resultsEl.scrollIntoView({ behavior: "smooth", block: "start" });
    }

    async function runRequest(url, options) {
      errorBox.classList.remove("show");
      warnBox.classList.remove("show");
      submitBtn.classList.add("is-loading");
      submitBtn.disabled = true;
      sampleBtn.disabled = true;
      submitText.textContent = "Checking...";
      try {
        const res = await fetch(url, options);
        const contentType = res.headers.get("content-type") || "";
        const data = contentType.includes("application/json") ? await res.json() : null;
        if (!res.ok) {
          throw new Error((data && data.error) || `Request failed (${res.status})`);
        }
        renderReport(data);
      } catch (err) {
        errorBox.textContent = err.message;
        errorBox.classList.add("show");
      } finally {
        submitBtn.classList.remove("is-loading");
        submitText.textContent = "Run reconciliation";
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
