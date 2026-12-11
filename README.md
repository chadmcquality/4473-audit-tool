# 4473 / A&D Audit Tool

Fully local desktop auditor for ATF Form 4473 packets against Bravo Store Systems A&D book PDF exports.

**Current version:** v1.3.36

## What it does

- Parses Bravo A&D book PDFs into per-firearm disposition rows
- Parses digital 4473 PDFs (plus Form 4 / 3310 attachments when present)
- Reconciles A&D lines to 4473s and reports missing paperwork, extras, and compliance findings
- Keeps all customer / firearm data on the local machine (updater only checks a public version file)
- Optional **Shared Audit Folder** activity ledger for daily / range coverage without buyer PII (see `DATA_SECURITY.md`)

## v1.3.36 highlight

Adds a PII-free shared **activity ledger** and **Daily / Range Coverage** UI so stores can confirm incoming receipts and outgoing buyer dispositions were checked across a date range (optionally against an A&D PDF), without writing names, addresses, DOB, SSN, UPIN, or ID numbers to the shared folder.

## Layout

- `main_app.py` — desktop UI / audit pipeline
- `activity_coverage_ui.py` — Daily / Range Coverage window
- `parsers/` — A&D, 4473, Form 4/3310, batch summary, recovery, debug export, activity ledger
- `config/` — settings + reference data
- `tests/` — regression tests for matching / dedupe / debug export / ledger
- `DATA_SECURITY.md` — what may be written to a shared folder
- `4473_Audit_Tool.exe` — Windows build published on `main`

## Tests

```bash
python -m pytest tests/test_activity_ledger_1336.py \
  tests/test_ad_ghost_dedupe_1335.py \
  tests/test_ad_4473_match_alignment_1333.py \
  tests/test_audit_debug_export.py -q
```

## Building from a zip

See `BUILD_FROM_ZIP.txt`.
