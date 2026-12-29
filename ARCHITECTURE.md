# Architecture — PawnCo 4473 Audit Tool (v1.3.24)

## Project folder structure

```
4473-audit-tool/
├── main_app.py              # Tkinter UI + audit orchestration
├── updater.py               # GitHub version/EXE updater
├── incoming_check.py        # Local incoming firearm verification helper
├── build_exe.bat            # Windows PyInstaller build
├── version.txt              # Published version string
├── requirements.txt
├── config/
│   ├── rules_config.json    # Editable thresholds / ID lists / rule toggles
│   ├── settings_manager.py  # Password-protected local settings
│   ├── us_cities.json
│   └── us_counties.json
├── parsers/
│   ├── form4473_parser.py   # 4473 + continuation sheet extraction
│   ├── ad_book_parser.py    # A&D book rows + void detection
│   ├── audit_engine.py      # Compliance findings (LOCKED rules)
│   ├── batch_filter.py      # Classification + version selection
│   ├── batch_summary.py     # Reconciliation + 3310 helpers
│   ├── report_generator.py  # HTML report + attachment evidence
│   ├── form4_parser.py
│   ├── form3310_parser.py
│   ├── nics_parser.py
│   ├── open_days.py         # Brady / under-21 open-weekday calendar math
│   ├── settings_sync.py     # Versioned settings_profiles via Shared folder
│   ├── parse_coverage.py    # Expected questions/boxes inventory + gaps
│   ├── pre_submit.py
│   ├── spell_check.py
│   ├── audit_log.py         # Shared-folder coverage log writer
│   └── audit_recovery.py    # SQLite project cache + worker pool
├── tests/
├── docs/history/            # Archived per-release notes
└── fixtures/synthetic/      # Synthetic fixtures only (no real records)
```

## Application entry point

- Source: `python main_app.py`
- Packaged: `4473_Audit_Tool.exe` (PyInstaller onefile)
- `VERSION` constant in `main_app.py` must match `version.txt` for releases

## User interface

`main_app.py` owns landing, mode selection, file pickers, progress, cancel/partial controls, settings, update banner, and launching the HTML report.

## Standard audit workflow

1. **Classify / resolve versions** — `batch_filter.filter_and_resolve`
2. **Parse A&D** — `ad_book_parser.parse_ad_book` (timeout up to 30 minutes in pipeline)
3. **Parse attachments** — Form 4 / 3310 parsers
4. **Parse 4473s** — `form4473_parser.parse_4473` via workers + project cache
5. **Compliance** — `audit_engine.run_audit` per form
6. **Reconcile** — `batch_summary.build_batch_summary`
7. **Attachment scan (bulk good forms)** — `report_generator.attachment_evidence_strict`
8. **Render** — `report_generator.generate_report`

## Beta / incremental workflow

### Standard Bulk Saved Audit

Bulk mode creates/reopens a local SQLite **Project** (`audit_recovery.Project`):

- Tables: `files`, `cache`, `failures`
- Cache key prefix includes parser/cache version
- Successful parses are pickled locally; failures retained for retry

### Gun Book Audit — Beta (v1.3.28+)

Separate feature (`parsers/gunbook_beta.py`, `gunbook_beta_ui.py`):

- Registry DB: `Gun Book Audits/registry.sqlite3`
- Per-audit workspace DBs under `Gun Book Audits/workspaces/{store}/`
- Local backups under `Gun Book Audits/backups/`
- Phase 1: workspace CRUD
- Phase 2: A&D sources + physical `ad_records` (pickled payloads), content-hash duplicate sources
- Later phases: document batches, reconciliation, reviews, finalization

Beta does not replace Standard Bulk and does not change compliance finding codes.

## PDF parsers

| Document | Module | Notes |
| --- | --- | --- |
| 4473 | `form4473_parser.py` | Pages 1–3 + continuation pages index ≥ 7; red INCOMPLETE watermark filter |
| A&D | `ad_book_parser.py` | Physical row identity; strikethrough void detection |
| Form 4 | `form4_parser.py` | NFA transfer/registration fields |
| 3310 | `form3310_parser.py` | Multiple handgun sale report |
| NICS paste | `nics_parser.py` | Multiple Bravo paste formats |

## Transaction version selection

`batch_filter.select_final_versions`:

- Groups by Bravo filename transaction id when parseable
- Prefers completed (Box 36 present, not Denied/Cancelled) versions
- Uses export timestamp as secondary order
- Warns on multiple completed versions or no completed version
- Superseded filenames listed in report manifest

## A&D record identity

Records keyed by source digest + page + row after void classification. Identical A&D PDF content is imported once.

## Reconciliation

`batch_summary.py` matches dispositions to completed 4473s, tracks unmatched reasons, dealer dispositions, denied/cancelled exclusions, and 3310 requirement helpers. v1.3.24 requires same transfer/disposition date for automatic summary matching and improves name comparison (cyclic / hyphenated) without letter-sorting shortcuts.

## Attachment classification

Filename-first patterns in `batch_filter.py`; content fallback for unknowns. Attachment evidence for GOOD forms is conservative.

## Parallel processing

`audit_recovery.ParallelWorkers` / `ReusableWorker`:

- Bulk default 10 workers (`main_app.py`)
- Prefetch in batches of 20
- Recycle worker after 50 jobs; kill/replace on timeout/cancel/error
- Default per-PDF timeout ~20s (A&D longer)

## Local database / migrations

- Project SQLite beside the audit run (path managed by UI)
- Incoming checks SQLite under `%LOCALAPPDATA%\PawnCo\Incoming Firearm Checks\`
- Cache version bumps invalidate old parses (already done for 1.3.23/1.3.24)

No formal migration framework beyond cache-key versioning.

## Audit recovery / review persistence

- Recovery: project DB + retry failures
- Review decisions/notes: browser-local for HTML reports
- Coverage logs: optional OneDrive shared folder via `audit_log.py`

## Report generation

`report_generator.py` builds a single HTML file with summary, findings, manifest, search, and print helpers. Atomic temp → replace for bulk renders.

## Updater

`updater.py` fetches public GitHub raw `version.txt` and EXE. Never sends audit data.

## NFA Transfer Reconciliation (v1.3.48)

- `parsers/nfa_reconciliation.py`: classification, reconciliation, review rules, SQLite `ReviewStore`, exports, and `reconcile_gunbook_workspace`.
- `parsers/nfa_reconciliation_report.py`: HTML dashboard section, inserted through `summary.nfa_reconciliation_html`.
- `parsers/nfa_reconciliation_ui.py`: reusable Tkinter window.
- `batch_summary.build_batch_summary` exposes its existing A&D↔4473 pairs as a non-field attribute `ad_form_matches`. Matching behavior is unchanged. Form 4 matching reuses the engine's serial and comparison helpers.
- `audit_engine.py`, `config/rules_config.json` and the parsers are untouched. A reconciliation failure does not stop the compliance report.
- Storage: `%LOCALAPPDATA%\PawnCo\NFA Reconciliation\nfa_reconciliation.sqlite3` plus `attachments\`. Reviews are append-only events keyed by a hash of the existing A&D content key. Each review stores an evidence fingerprint; a mismatch requires reconsideration.

v1.3.49: the owner-approved NFA rule changes live in `parsers/audit_engine.py`. The reconciliation modules remain read-only.

## ATF type codes (v1.3.50)

NFA reconciliation recognizes ATF two-letter type codes when they are the whole type field: SI (silencer), SR (SBR), SS (SBS), AW (AOW), MG (machine gun) and DD (destructive device). MG and DD previously went to manual review. With owner approval, the same codes also trigger the normal 4473 checks for those types: the NFA Box 28, Form 4 and background-check rules, the silencer NICS check, the nonresident restriction, and the "4473s with NFA Item" count.
