# 4473 / A&D Audit Tool

Fully local desktop auditor for ATF Form 4473 packets against Bravo Store Systems A&D book PDF exports.

**Current version:** v1.3.35

## What it does

- Parses Bravo A&D book PDFs into per-firearm disposition rows
- Parses digital 4473 PDFs (plus Form 4 / 3310 attachments when present)
- Reconciles A&D lines to 4473s and reports missing paperwork, extras, and compliance findings
- Keeps all customer / firearm data on the local machine (updater only checks a public version file)

## v1.3.35 highlight

Fixes false “duplicate A&D disposition / No Matching 4473” rows caused by **parser ghost copies** of the same live A&D line (same serial/buyer/dates, wrong page/row). Live dispositions are not double-logged without a void; one 4473 paired to the real line no longer leaves the ghost as unmatched.

## Layout

- `main_app.py` — desktop UI / audit pipeline
- `parsers/` — A&D, 4473, Form 4/3310, batch summary, recovery, debug export
- `config/` — settings + reference data
- `tests/` — regression tests for matching / dedupe / debug export
- `4473_Audit_Tool.exe` — Windows build published on `main`

## Tests

```bash
python -m pytest tests/test_ad_ghost_dedupe_1335.py \
  tests/test_ad_4473_match_alignment_1333.py \
  tests/test_audit_debug_export.py -q
```

## Building from a zip

See `BUILD_FROM_ZIP.txt`.
