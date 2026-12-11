# 4473 / A&D Audit Tool

Fully local desktop auditor for ATF Form 4473 packets against Bravo Store Systems A&D book PDF exports.

**Current version:** v1.3.37

## What it does

- Parses Bravo A&D book PDFs into per-firearm disposition rows
- Parses digital 4473 PDFs (plus Form 4 / 3310 attachments when present)
- Reconciles A&D lines to 4473s and reports missing paperwork, extras, and compliance findings
- Keeps all customer / firearm data on the local machine (updater only checks a public version file)
- Optional **Shared Audit Folder** activity ledger for daily / range coverage without buyer PII (see `DATA_SECURITY.md`)
- First-run setup + optional HMAC license enforcement (see `COMMERCIAL_PROTECTION.md`)

## v1.3.37 highlight

Adds commercial setup / HMAC licensing (policy-driven, off by default), first-run wizard (store, state, shared Google Drive folder, license, Terms), Settings license fields, AuditApp startup gates, **Export Report HTML** from Daily / Range Coverage, and stronger **Gun Book Audit — BETA** labeling — without weakening compliance rules.

## Layout

- `main_app.py` — desktop UI / audit pipeline
- `setup_wizard.py` / `license_manager.py` — first-run setup + HMAC licenses
- `tools/issue_license.py` — license issuer CLI
- `activity_coverage_ui.py` — Daily / Range Coverage window (+ HTML export)
- `parsers/` — A&D, 4473, Form 4/3310, batch summary, recovery, debug export, activity ledger
- `config/` — settings + reference data
- `tests/` — regression tests for matching / dedupe / debug export / ledger / license
- `DATA_SECURITY.md` / `TERMS_OF_USE.md` / `COMMERCIAL_PROTECTION.md`
- `4473_Audit_Tool.exe` — Windows build published on `main`

## Tests

```bash
python -m pytest tests/test_license_setup_1337.py \
  tests/test_activity_ledger_1336.py \
  tests/test_ad_ghost_dedupe_1335.py \
  tests/test_ad_4473_match_alignment_1333.py \
  tests/test_audit_debug_export.py -q
```

## Building from a zip

See `BUILD_FROM_ZIP.txt`.
