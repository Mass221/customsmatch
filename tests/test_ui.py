"""Tests for the local zero-dependency web UI server."""

from __future__ import annotations

import json
import threading
import urllib.request
from pathlib import Path

from customsmatch.ui import create_server


def _build_multipart(files: dict[str, tuple[str, bytes]]) -> tuple[str, bytes]:
    boundary = "----CustomsMatchTestBoundary"
    parts: list[bytes] = []
    for field_name, (filename, content) in files.items():
        parts.append(
            (
                f"--{boundary}\r\n"
                f'Content-Disposition: form-data; name="{field_name}"; filename="{filename}"\r\n'
                f"Content-Type: application/octet-stream\r\n\r\n"
            ).encode("utf-8")
            + content
            + b"\r\n"
        )
    parts.append(f"--{boundary}--\r\n".encode("utf-8"))
    return f"multipart/form-data; boundary={boundary}", b"".join(parts)


def test_ui_endpoints(tmp_path: Path) -> None:
    server = create_server(host="127.0.0.1", port=0)
    port = server.server_port
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base = f"http://127.0.0.1:{port}"

        # 1. Index page
        with urllib.request.urlopen(f"{base}/") as resp:
            assert resp.status == 200
            html = resp.read().decode("utf-8")
            assert "customsmatch" in html
            assert "Compare Invoice vs Packing List" in html

        # 2. Sample pair endpoint + downloads
        req = urllib.request.Request(f"{base}/api/sample", method="POST")
        with urllib.request.urlopen(req) as resp:
            assert resp.status == 200
            data = json.loads(resp.read().decode("utf-8"))
            assert data["report"]["verdict"] == "DO_NOT_FILE"
            token = data["token"]

        for fmt, expected_min in (("xlsx", 4000), ("html", 1000), ("json", 500)):
            with urllib.request.urlopen(f"{base}/api/download/{token}/{fmt}") as resp:
                assert resp.status == 200
                assert len(resp.read()) > expected_min

        # 3. Multipart CSV upload
        inv_csv = b"SKU,Description,HS Code,Qty,Unit,Unit Price,Amount\nX-1,Valve,8481.80,5,PCS,10.00,50.00\n"
        pl_csv = b"SKU,Description,HS Code,Qty,Unit,Cartons,Net Wt,Gross Wt\nX-1,Valve,8481.80,5,PCS,1,10.0,11.0\n"
        content_type, body = _build_multipart(
            {
                "invoice": ("invoice.csv", inv_csv),
                "packing_list": ("packing_list.csv", pl_csv),
            }
        )
        req = urllib.request.Request(
            f"{base}/api/check",
            data=body,
            headers={"Content-Type": content_type},
            method="POST",
        )
        with urllib.request.urlopen(req) as resp:
            assert resp.status == 200
            data = json.loads(resp.read().decode("utf-8"))
            assert data["report"]["verdict"] == "READY"
            assert data["report"]["summary"]["matched_clean"] == 1
    finally:
        server.shutdown()
        server.server_close()
