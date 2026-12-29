# TESTING.md

## Dependencies

```
pip install -r requirements.txt
```

Optional for a pytest runner: `pip install pytest` (many tests are plain scripts / unittest).

GUI tests need Tkinter (Windows build PC / store EXE). This Linux cloud agent image lacks `tkinter`.

## Running automated tests

From repo root:

```bash
# Compile check
python -m py_compile main_app.py updater.py incoming_check.py parsers/*.py config/settings_manager.py

# Script-style regressions
PYTHONPATH=parsers:config:. python tests/test_27a_regression.py
PYTHONPATH=parsers:config:. python tests/test_box10_regression.py
PYTHONPATH=parsers:config:. python tests/test_filename_first_1314.py
PYTHONPATH=parsers:config:. python tests/test_filename_versions_1311.py
PYTHONPATH=parsers:config:. python tests/test_duplicate_recovery_1318.py
PYTHONPATH=parsers:config:. python tests/test_finalization_1319.py
PYTHONPATH=parsers:config:. python tests/test_recovery_1317.py
PYTHONPATH=parsers:config:. python tests/test_worker_1320.py
PYTHONPATH=parsers:config:. python tests/test_box6_and_cancelled_1325.py
PYTHONPATH=parsers:config:. python tests/test_box23_id_normalize_1326.py
PYTHONPATH=parsers:config:. python tests/test_report_filters_1327.py
PYTHONPATH=parsers:config:. python tests/test_gunbook_beta_phase1.py

# Worker pool unit tests
PYTHONPATH=parsers:. python -c "from tests.test_parallel_1321 import test_parallel_and_timeout; test_parallel_and_timeout()"
PYTHONPATH=parsers:. python -c "from tests.test_workers_1322 import test_ten_workers; test_ten_workers()"
```

## Existing regression coverage

| File | Intent |
| --- | --- |
| `test_27a_regression.py` | Bounded Box 27.a extraction |
| `test_box10_regression.py` | Address/state/ZIP parsing |
| `test_filename_*` | Bravo filename version grouping |
| `test_duplicate_recovery_1318.py` | Duplicate candidate + cache path |
| `test_recovery_1317.py` / `test_finalization_1319.py` | Project recovery / report stages |
| `test_worker_1320.py` / `test_parallel_1321.py` / `test_workers_1322.py` | Worker pool behavior |
| `test_v138_handgun.py` | Strict handgun types for 3310 (**currently broken fixture vs API**) |
| `test_pipeline.py` / `diagnose_4473.py` | Expect local PDF paths — skip in CI without fixtures |
| `test_incoming_check.py` | Needs tkinter |
| `test_box23_id_normalize_1326.py` | Box 23 extraction + ID spacing |
| `test_report_filters_1327.py` | HTML Find & Filter controls |
| `test_gunbook_beta_phase1.py` | Beta workspace CRUD + A&D count/hash |
| `test_support_master_1341.py` | Support/master folder, FFL match, Form4 toggle, 3310.12, password |
| `test_brady_open_days_1342.py` | Open-day Brady math, under-21 27.d parse/audit, settings sync, parse coverage |
| `test_blank_firearm_type_1343.py` | Blank Section A firearm type → Potential Error on completed transfers |
| `test_store_skip_setup_1346.py` | Live store skips first-run wizard; factory defaults and existing settings.json kept |

## Synthetic fixtures

Place only synthetic PDFs under `fixtures/synthetic/`. Never commit real customer 4473/A&D PDFs.

Recommended future synthetics:

- Single-gun standard proceed
- Multi-gun with correct Box 6 count
- Continuation sheet (4+ firearms)
- Cancelled (modern + legacy watermark)
- Max-width wrapped fields (based on prior MaxFinal harness)
- Voided A&D row + active resale same serial

## Local real-document verification (owner Windows PC)

1. Keep real PDFs **outside** the git repo.
2. Run audit or a small local script that prints **only** sanitized aggregates: finding code counts, scenario counts, timeout counts, unmatched reason counts.
3. Paste sanitized aggregates into AI chat if needed — never raw form text.

## Performance / full-year

Compare:

- Forms parsed / failed / timed out
- Wall time
- Finding-code histogram
- Handwritten / outside-range / not-transferred / good / actual / potential counts

Do not claim full-year parity until a Windows run is recorded.

## Results from baseline + v1.3.25 agent pass (2026-12-08)

| Check | Result |
| --- | --- |
| `py_compile` all listed modules | **Passed** |
| `test_27a_regression.py` | **Passed** |
| `test_box10_regression.py` | **Passed** |
| `test_box6_and_cancelled_1325.py` | **Passed** (6 tests) |
| filename / recovery / finalization / worker_1320 scripts | **Passed** (unittest OK where applicable) |
| `test_parallel_1321` / `test_workers_1322` | **Passed** when invoked as functions |
| `test_incoming_check.py` | **Not run** — no tkinter |
| `test_pipeline.py` | **Skipped** — missing local PDF fixtures |
| `test_v138_handgun.py` | **Failed** — fixture missing `skipped_unreadable` / API mismatch |
| Sanitized local cancelled PDF | **NOT TRANSFERRED** / cancelled scenario |
| Sanitized local 30-gun + Dec A&D | Box6=THIRTY, 30 lines, **GOOD** |
| Windows EXE / full-year re-audit | **Not run** on this agent |

## NFA Transfer Reconciliation (v1.3.48)

`PYTHONPATH=parsers:config:. python3 tests/test_nfa_reconciliation_1348.py`

Results on 2026-12-29 (Linux, synthetic fixtures):

- 28 of 28 new tests passed, including a stubbed Bulk Check pipeline run and the Tkinter window.
- 33 of 35 test files passed. `test_pipeline.py` (needs a missing sample PDF) and `test_v138_handgun.py` (outdated fixture) fail the same way on v1.3.46.
- Headless Chrome check of the HTML section: category clicks, filtering, copy selected, copy all, CSV and print worked.
- `git diff` against v1.3.46 shows no change to `audit_engine.py`, `config/rules_config.json` or `AUDIT_RULES.md`.
- Not run: Windows EXE build and real-document testing.

## NFA rule changes (v1.3.49)

`PYTHONPATH=parsers:config:. python3 tests/test_nfa_rules_1349.py`

Results on 2026-12-29 (Linux, synthetic fixtures): 7 of 7 new tests passed. 34 of 36 test files passed; the same two pre-existing failures remain.

## ATF NFA codes (v1.3.50)

Results on 2026-12-29: 29 reconciliation tests and 8 NFA rule tests passed. 34 of 36 test files passed; the same two pre-existing failures remain. A local aggregate check of one A&D report identified 314 of 315 records (previously 205); the remaining record has a blank type.
