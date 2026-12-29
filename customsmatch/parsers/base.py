"""Shared normalization, column-alias mapping, and fuzzy matching helpers."""

from __future__ import annotations

import re
from difflib import SequenceMatcher


# Canonical column names -> accepted aliases (lowercase, normalized)
COLUMN_ALIASES: dict[str, tuple[str, ...]] = {
    "sku": (
        "sku",
        "item code",
        "item #",
        "item no",
        "part #",
        "part no",
        "part number",
        "product code",
        "article",
        "ref",
        "reference",
        "code",
        "model",
        "material",
    ),
    "description": (
        "description",
        "goods description",
        "item description",
        "product description",
        "commodity",
        "product",
        "item",
        "designation",
        "désignation",
        "goods",
        "name",
    ),
    "hs_code": (
        "hs code",
        "hs",
        "hts",
        "hts code",
        "tariff",
        "tariff code",
        "code sh",
        "sh",
        "nc code",
        "cn code",
        "commodity code",
    ),
    "quantity": (
        "qty",
        "quantity",
        "qte",
        "qté",
        "quantité",
        "quantite",
        "units",
        "pcs",
        "count",
    ),
    "unit": (
        "unit",
        "uom",
        "u/m",
        "unité",
        "unite",
        "unit of measure",
    ),
    "unit_price": (
        "unit price",
        "price",
        "rate",
        "unit cost",
        "u.price",
        "prix unitaire",
        "pu",
        "fob price",
    ),
    "line_total": (
        "total",
        "amount",
        "line total",
        "ext price",
        "extended price",
        "total price",
        "value",
        "total value",
        "montant",
        "total usd",
        "total eur",
    ),
    "cartons": (
        "cartons",
        "ctns",
        "ctn",
        "packages",
        "pkgs",
        "pkg",
        "boxes",
        "box",
        "pallets",
        "colis",
        "no of pkgs",
    ),
    "net_weight_kg": (
        "net wt",
        "net weight",
        "n.w.",
        "nw",
        "net (kg)",
        "net wt (kg)",
        "net weight (kg)",
        "net kg",
        "poids net",
    ),
    "gross_weight_kg": (
        "gross wt",
        "gross weight",
        "g.w.",
        "gw",
        "gross (kg)",
        "gross wt (kg)",
        "gross weight (kg)",
        "gross kg",
        "poids brut",
    ),
    "volume_cbm": (
        "cbm",
        "volume",
        "meas",
        "measurement",
        "vol (cbm)",
        "volume (cbm)",
        "m3",
        "m³",
    ),
}

UNIT_CANONICAL: dict[str, str] = {
    "pc": "PCS",
    "pcs": "PCS",
    "piece": "PCS",
    "pieces": "PCS",
    "pce": "PCS",
    "ea": "PCS",
    "each": "PCS",
    "u": "PCS",
    "unit": "PCS",
    "units": "PCS",
    "un": "PCS",
    "box": "BOX",
    "boxes": "BOX",
    "bx": "BOX",
    "ctn": "CTN",
    "ctns": "CTN",
    "carton": "CTN",
    "cartons": "CTN",
    "set": "SET",
    "sets": "SET",
    "pair": "PAIR",
    "pairs": "PAIR",
    "pr": "PAIR",
    "kg": "KG",
    "kgs": "KG",
    "kilogram": "KG",
    "kilograms": "KG",
    "g": "G",
    "gr": "G",
    "lb": "LB",
    "lbs": "LB",
    "m": "M",
    "meter": "M",
    "meters": "M",
    "metre": "M",
    "l": "L",
    "ltr": "L",
    "liter": "L",
    "liters": "L",
    "roll": "ROLL",
    "rolls": "ROLL",
    "plt": "PLT",
    "pallet": "PLT",
    "pallets": "PLT",
}

INCOTERMS = {
    "EXW", "FCA", "FAS", "FOB", "CFR", "CIF", "CPT", "CIP", "DAP", "DPU", "DDP"
}

CURRENCIES = {"USD", "EUR", "GBP", "XOF", "XAF", "CAD", "CHF", "JPY", "CNY", "AED", "MAD"}


def clean_text(value: object) -> str:
    """Collapse whitespace and strip None values."""
    if value is None:
        return ""
    text = str(value).replace("\n", " ").replace("\r", " ")
    return re.sub(r"\s+", " ", text).strip()


def normalize_header_key(raw: str) -> str:
    """Normalize a table header cell for alias matching."""
    text = clean_text(raw).lower()
    text = re.sub(r"[$€£%]", "", text)
    text = re.sub(r"[^a-z0-9éèêàç()./# ]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def map_column_name(raw_header: str) -> str | None:
    """Map a raw table column header to a canonical LineItem field."""
    key = normalize_header_key(raw_header)
    if not key:
        return None

    # Exact alias match first
    for canonical, aliases in COLUMN_ALIASES.items():
        if key in aliases:
            return canonical

    # Strip parenthetical notes like "(USD)" or "(kg)" and retry
    base_key = re.sub(r"\s*\([^)]*\)\s*", " ", key).strip()
    for canonical, aliases in COLUMN_ALIASES.items():
        if base_key in aliases:
            return canonical

    # Substring match (ordered carefully so "net weight" doesn't match "gross weight")
    priority_order = [
        "hs_code",
        "net_weight_kg",
        "gross_weight_kg",
        "unit_price",
        "line_total",
        "volume_cbm",
        "cartons",
        "sku",
        "quantity",
        "unit",
        "description",
    ]
    for canonical in priority_order:
        for alias in COLUMN_ALIASES[canonical]:
            if len(alias) >= 3 and alias in key:
                return canonical

    return None


def parse_number(value: object) -> float | None:
    """Parse numeric strings supporting US (1,234.56) and EU (1.234,56) formats."""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)

    text = clean_text(value)
    if not text or text in {"-", "—", "N/A", "n/a", "NA"}:
        return None

    # Strip trailing/leading units and currency symbols
    text = re.sub(r"(?i)\b(usd|eur|gbp|xof|xaf|cad|chf|cny|kg|kgs|cbm|m3|pcs|ctns|ea)\b", "", text)
    text = text.replace("$", "").replace("€", "").replace("£", "").replace(" ", "").strip()

    # Keep only digits, comma, dot, minus
    match = re.search(r"-?[\d.,]+", text)
    if not match:
        return None
    num_str = match.group(0)

    if "," in num_str and "." in num_str:
        # Whichever appears last is the decimal separator
        if num_str.rfind(",") > num_str.rfind("."):
            num_str = num_str.replace(".", "").replace(",", ".")
        else:
            num_str = num_str.replace(",", "")
    elif "," in num_str:
        parts = num_str.split(",")
        if len(parts) == 2 and len(parts[1]) in {1, 2, 3}:
            num_str = num_str.replace(",", ".")
        else:
            num_str = num_str.replace(",", "")
    elif num_str.count(".") > 1:
        num_str = num_str.replace(".", "")

    try:
        return float(num_str)
    except ValueError:
        return None


def normalize_sku(sku: str) -> str:
    """Uppercase SKU and remove separators for normalized matching."""
    return re.sub(r"[^A-Z0-9]", "", clean_text(sku).upper())


def normalize_hs_code(hs: str) -> str:
    """Extract digits-only HS code (typically 6, 8, or 10 digits)."""
    return re.sub(r"\D", "", clean_text(hs))


def normalize_unit(unit: str) -> str:
    """Normalize unit of measure strings (e.g. 'pcs.', 'Pieces' -> 'PCS')."""
    raw = re.sub(r"[^a-z]", "", clean_text(unit).lower())
    if not raw:
        return ""
    return UNIT_CANONICAL.get(raw, raw.upper())


def text_similarity(a: str, b: str) -> float:
    """Return normalized similarity ratio in [0.0, 1.0]."""
    na = re.sub(r"[^a-z0-9 ]", " ", clean_text(a).lower())
    nb = re.sub(r"[^a-z0-9 ]", " ", clean_text(b).lower())
    na = re.sub(r"\s+", " ", na).strip()
    nb = re.sub(r"\s+", " ", nb).strip()
    if not na and not nb:
        return 1.0
    if not na or not nb:
        return 0.0
    return SequenceMatcher(None, na, nb).ratio()


def is_summary_row(text: str) -> bool:
    """Detect subtotal / total / freight summary rows inside a line-item table."""
    low = clean_text(text).lower()
    if not low:
        return False
    markers = (
        "total",
        "subtotal",
        "sub-total",
        "grand total",
        "freight",
        "insurance",
        "shipping",
        "discount",
        "tax",
        "vat",
        "tva",
    )
    return any(low == m or low.startswith(m + " ") or low.startswith(m + ":") for m in markers)
