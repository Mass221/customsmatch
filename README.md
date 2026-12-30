# customsmatch

Small local CLI that compares a Commercial Invoice against a Packing List and flags mismatches before customs filing.

It catches the stuff that usually gets checked by hand in Excel: wrong quantities, missing or extra line items, mismatched HS codes, carton/weight totals that don't add up, and swapped net/gross weights. Everything runs locally on your machine with no API keys.

## Install

Requires Python 3.10+.

```bash
git clone https://github.com/Mass221/customsmatch.git
cd customsmatch
pip install -e ".[dev]"
```

## Usage

Run the built-in demo (creates two sample PDFs with intentional mistakes and checks them):

```bash
customsmatch demo
```

Or launch the local web UI (drag & drop, no extra dependencies, binds to `127.0.0.1:8765`):

```bash
customsmatch ui
```

Or check your own files from the CLI (`.pdf`, `.csv`, `.tsv`, `.xlsx`):

```bash
customsmatch check \
  -i invoice.pdf \
  -p packing_list.pdf \
  --html report.html \
  --excel report.xlsx \
  --fail-on-critical
```

`--fail-on-critical` exits with status `2` when critical mismatches are found, if you want to plug it into a script.

### Example output

```text
CustomsMatch: Commercial Invoice vs Packing List
----------------------------------------------------------------
  Invoice      : invoice_SHP-2026-0842.pdf
  Packing List : packing_list_SHP-2026-0842.pdf
  Verdict      : DO NOT FILE (HOLD)
  Lines        : 5 INV / 5 PL (1 clean, 3 mismatch, 1 missing in PL, 1 missing in INV)
  Findings     : 8 CRITICAL | 2 WARNING | 0 INFO
----------------------------------------------------------------
   1. [CRITICAL] HDR_CARTONS_MISMATCH
      Total carton/package count differs between Invoice and Packing List.
      INV: 18   |   PL: 19
   2. [CRITICAL] HDR_GROSS_WEIGHT_MISMATCH
      Header total gross weight differs between Invoice and Packing List.
      INV: 448 kg   |   PL: 424 kg
   ...
   6. [CRITICAL] LINE_MISSING_IN_INV [PL p.1]
      Item 'CAP-999' is listed on the Packing List (100 PCS) but missing from the Commercial Invoice.
      INV: MISSING   |   PL: 100 PCS
   7. [CRITICAL] LINE_MISSING_IN_PL [INV p.1]
      Item 'SEN-512' is billed on the Invoice (15 PCS) but missing from the Packing List.
      INV: 15 PCS   |   PL: MISSING
```

## What it checks

Header: invoice ref, PO number, exporter, consignee, incoterm, country of origin, total cartons, net/gross weight totals.

Math: `qty * unit_price` per invoice line, line sums vs printed totals, and `gross_weight < net_weight`.

Lines (matched by exact SKU, normalized SKU, 6-digit HS + description, then fuzzy description): missing lines on either document, quantity, unit of measure, HS code, and description differences. Every line-level finding includes the PDF page number.

## Outputs

- Terminal summary
- `--html report.html`: printable single-file report
- `--excel report.xlsx`: workbook with `Summary`, `Discrepancies`, `Line Comparison`, and `Header Comparison` tabs
- `--json report.json`: structured output for scripts

## Limitations

- Scanned (image-only) PDFs are not OCR'd automatically. Run `ocrmypdf` first, then pass the resulting PDF to `customsmatch`.
- PDF table extraction relies on `pdfplumber`, so unusual borderless layouts may need CSV/XLSX export or a small custom parser.
- This is a pre-check helper, not legal or customs brokerage advice. Always verify flagged lines against the source PDFs.

## Tests

```bash
pytest -v
```

## License

Apache-2.0. If you use this in production and run into a weird supplier PDF format or need help integrating it internally, open an issue.
