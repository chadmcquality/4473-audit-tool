# AUDIT_RULES.md — Inventory of existing compliance rules (v1.3.25)

**This document inventories existing behavior. It is not authorization to change rules.**

Compliance rules are locked. See `AGENTS.md`. Proposed changes require explicit owner approval.

Primary engine: `parsers/audit_engine.py` (`run_audit`).  
Config helpers: `config/rules_config.json`.  
Pre-submit (separate mode): `parsers/pre_submit.py`.

## Locked rule — Box 17 (UPIN/AMD ID)

| Field | Value |
| --- | --- |
| Rule ID | `upin_populated` |
| Field | Box 17 |
| Severity | **Actual Error** |
| Trigger | Any populated UPIN/AMD ID value |
| Pass condition | Blank Box 17 |
| Source | `audit_engine.py` (~UPIN check); `rules_config.json` → `upin_rules.flag_if_populated` |
| Notes | Do not downgrade, remove, or modify. Prior AI instruction to remove this error was wrong. Observed UPIN shapes often look like `V` + letters/digits (e.g. `V00160L1`); that pattern is for recognition/docs only and is **not** an exception to this Actual Error. |

## Finding severities

- `actual_error` — must be reviewed as a compliance problem under current policy
- `potential_error` — needs manual verification
- `info` — informational (e.g., denied/cancelled expected no A&D disposition)

## Scenario routing (before many field checks)

Determined in `audit_engine` scenario helpers (names approximate):

| Scenario | Typical condition | Effect |
| --- | --- | --- |
| Handwritten/unreadable | No extractable text / no table grid | Skip detailed digital checks; flag manual review |
| Denied/cancelled | Final NICS Denied/Cancelled; **or incomplete watermark; or blank Box 36 (v1.3.25 owner policy)** | Not a completed 4473; info cancelled finding; skip completed-transfer field audits; A&D skipped except blank-36 + same-buyer disposition safety net |
| Pending incomplete | *(largely superseded for blank 36 by cancelled policy in v1.3.25)* | Retained in code paths only if scenario still assigned |
| NICS run not transferred | *(blank 36 now routes to cancelled in v1.3.25)* | — |
| Same-day / multi-day proceed | Date relationships among 23 / 27.a / 31 / 36 | Date mismatch Actual Errors when required |

Nontransfer red **INCOMPLETE** watermark (`form.nontransfer_watermark`) influences not-transferred scenario when Box 36 blank.

## Engine rule inventory

| Rule ID | Severity | Boxes / docs | Existing trigger (summary) | Source |
| --- | --- | --- | --- | --- |
| `handwritten_or_unreadable` | potential | whole form | Unreadable/handwritten/scanned PDF | `audit_engine` |
| `date_unreadable_manual_review` | potential | 23/27a/36 | Cannot reliably extract required dates | `audit_engine` |
| `date_mismatch_required_scenario` | actual | 23/27a/36/(31) | Required dates do not match for scenario | `audit_engine` |
| `transaction_pending_incomplete` | potential | 36 | Blank transfer; pending/incomplete path | `audit_engine` |
| `transaction_nics_run_not_transferred` | potential | 27a/36 | NICS run but no transfer date | `audit_engine` |
| `box36_missing_confirmed_disposition` | actual | 36 + A&D | Blank 36 but A&D disposition for same buyer/serial | `audit_engine` |
| `box29_invalid_permit_type` | actual | 29 | Permit wording invalid for configured business state | `audit_engine` + settings state |
| `permit_exemption_state_review` | potential | 29 | Non-AZ style reminder for independent ATF verification | `audit_engine` |
| `box29_data_without_checkbox` | actual | 29 | Permit data present, checkbox not marked | `audit_engine` |
| `ntn_too_short` | actual | 27b | NTN shorter than configured minimum | `audit_engine` + rules_config |
| `ntn_contains_space` | actual | 27b | NTN contains space | `audit_engine` |
| `requested_id_type_military` | potential | 26a | Military ID type manual review | `audit_engine` |
| `id_type_unrecognized` | actual | 26a | ID type not in recognized list | `audit_engine` + rules_config |
| `passport_id_no_26b` | actual | 26a/26b | Passport without supplemental 26b | `audit_engine` |
| `id_state_mismatch_no_26b` | actual | 26a/10/26b | ID state ≠ residence, no 26b | `audit_engine` |
| `id_state_mismatch_with_26b` | potential | 26a/10/26b | ID state ≠ residence, 26b present | `audit_engine` |
| `id_26b_lease_document` | actual | 26b | 26b contains “lease” | `audit_engine` |
| `id_number_too_short` | actual | 26a | ID number below min length | `audit_engine` + rules_config |
| `id_expired` | actual | 26a/23 | ID expired before transaction date | `audit_engine` |
| `ssn_wrong_length` | actual | 16 | SSN length invalid when present | `audit_engine` + rules_config |
| `upin_populated` | actual | **17** | **Any populated UPIN** | `audit_engine` + rules_config (**LOCKED**) |
| `restricted_firearm_residency_unreadable` | potential | Sec A / 10 | Restricted type but residence state unreadable | `audit_engine` |
| `restricted_firearm_transfer_nonresident` | actual | Sec A / 10 | Restricted firearm to non-business-state resident | `audit_engine` |
| `box19_other_country_but_box20_blank` | actual | 19/20 | Other citizenship without alien number | `audit_engine` |
| `place_of_birth_city_with_foreign_country` | potential | 11 | City + foreign country conflict pattern | `audit_engine` |
| `place_of_birth_spelling_uncertain` | potential | 11 | Spelling not in whitelist | `spell_check` via engine |
| `city_spelling_uncertain` | potential | 10 | City spelling uncertain | `spell_check` via engine |
| `county_country_confusion` | actual | 10 | County field looks like a country | `audit_engine` |
| `middle_name_single_letter_no_io` | actual | 9 | Single-letter middle name without IO | `audit_engine` |
| `firearm_count_mismatch` | **potential** (v1.3.25; was actual) | 6 / Sec A | Box 6 spelled count ≠ extracted firearm lines on electronic forms (Bravo auto-fills Box 6; owner-approved demotion) | `audit_engine` |
| `firearm_count_format_issue` | potential | 6 | Box 6 not a recognized spelled number | `audit_engine` |
| `nfa_form4_missing` | actual | 28 + Form 4 | Box 28 / NFA path missing matching Form 4 (when Settings require Form 4) | `audit_engine` |
| `nfa_form4_mismatch` | actual | Form 4 | Form 4 fields disagree with 4473 | `audit_engine` |
| `nfa_box28_required` | actual | Sec A / 28 | SBR/SBS/AOW before 10/09/2026, and machine gun/destructive device on any date, require Box 28 (v1.3.49) | `audit_engine` |
| `nfa_form4_required` | actual | Sec A / Form 4 | Same scope as `nfa_box28_required`; requires Form 4 (when Settings require Form 4) | `audit_engine` |
| `nfa_background_required` | actual | 27/29 | SBR/SBS/AOW on/after 10/09/2026 without Box 28 needs NICS or CWP (v1.3.49) | `audit_engine` |
| `nfa_handgun_like_background_required` | actual | 27/29 | Settings Form 4 off: NFA/Box 28 still needs NICS Proceed+NTN or CWP | `audit_engine` |
| `ffl_number_mismatch` | actual | 33 | Settings FFL ≠ Box 33 on form | `audit_engine` |
| `ffl_number_unreadable` | potential | 33 | Settings FFL set but Box 33 unreadable | `audit_engine` |
| `silencer_nics_verify` | potential | Sec A | Silencer/suppressor NICS verification reminder | `audit_engine` |
| `buyer_under_21_handgun` | actual | 15 / Sec A / 24 | Under 21 for handgun/other restricted path | `audit_engine` |
| `outside_ad_date_range` | potential | dates / A&D | Transaction date outside A&D bounds | `audit_engine` |
| `transaction_denied_or_cancelled` | info | 27 | Denied/cancelled — no disposition expected | `audit_engine` |
| `serial_mismatch_ad_book` | actual | Sec A / A&D | Serial / match failures vs A&D (incl. all-voided messaging) | `audit_engine` |
| `firearm_field_extraction_incomplete` | potential | Sec A | Manufacturer/caliber incomplete | `audit_engine` |
| `firearm_type_blank` | potential | Sec A | Blank firearm type on completed transfer (even if A&D type blank); no 4473↔A&D type mismatch rule | `audit_engine` (v1.3.43; owner-directed) |
| `disposition_date_mismatch` | actual | 36 / A&D | Box 36 ≠ A&D disposition date | `audit_engine` |
| `name_address_mismatch_ad_book` | actual | 9/10 / A&D | Name/address mismatch vs disposition | `audit_engine` / name helpers |
| `brady_early_transfer` | actual | 27/36 | Box 36 before earliest date after **3 open days** from 27.a (Settings open weekdays; closed days excluded) when delayed / no-response path | `audit_engine` + `open_days` (v1.3.42; owner-directed) |
| `brady_under21_early_transfer` | actual | 27.d/36 | Box 36 before earliest date after **10 open days** from 27.a when under-21 additional delay notice / 10-day no-response checked | `audit_engine` + `open_days` (v1.3.42; owner-directed) |
| `brady_delay_window_ok` | info | 27/36 | Transfer on/after allowed open-day date | `audit_engine` |
| `brady_under21_notice_with_proceed` | info | 27.d | Under-21 notice present but later Proceed/Overturned recorded | `audit_engine` |
| `parse_coverage_gaps` | info | various | Expected questions/boxes not extracted — verify on PDF; does not fail form | `parse_coverage` via engine |

Additional reconciliation messages (unmatched A&D reasons, 3310 missing/found, duplicate NTN warnings, version warnings) are produced in `batch_summary.py` / `report_generator.py` and should be treated as part of the audit output contract. Changing their pass/fail meaning also requires approval when they drive compliance decisions.

## Pre-Submit Check flags

Pre-submit does **not** replace full audit. Flags include ZIP/state readability, citizenship, alien number, UPIN confirmation reminder, ID blanks/expiration, certification date blank, and visual signature reminder (`pre_submit.py`).

## Regression tests linked to rules (non-exhaustive)

| Area | Test file |
| --- | --- |
| Box 27.a extraction | `tests/test_27a_regression.py` |
| Box 10 address | `tests/test_box10_regression.py` |
| 3310 handgun type strictness | `tests/test_v138_handgun.py` (may need fixture update) |
| Filename versioning | `tests/test_filename_versions_1311.py`, `test_filename_first_1314.py` |
| Recovery / workers | `tests/test_recovery_1317.py`, `test_duplicate_recovery_1318.py`, `test_worker_1320.py`, `test_parallel_1321.py`, `test_workers_1322.py` |

Regulatory citations in code comments are not independently re-verified in this inventory pass.

## v1.3.49 owner-approved NFA changes (2026-12-29)

- SBR, SBS and AOW transfers dated on or after 10/09/2026 skip `nfa_box28_required` and `nfa_form4_required`. Without Box 28 they need NICS evidence (27.a date, NTN, and Proceed, Overturned or a recorded 27.d no-response outcome) or a Box 29 CWP exemption; otherwise `nfa_background_required` is an Actual Error. Earlier transfers and unreadable dates keep the old checks. If Box 28 is checked, `nfa_form4_missing` still applies.
- Machine guns and destructive devices now get `nfa_box28_required` and `nfa_form4_required` on any date. The existing Settings Form 4 toggle still controls `nfa_form4_required`.
- Hyphenated spellings such as "SHORT-BARRELED RIFLE" are recognized by these checks.

## v1.3.50 owner-approved ATF NFA codes (2026-12-29)

When the whole Section A type is SI, SR, SS, AW, MG or DD, it is treated as silencer, SBR, SBS, AOW, machine gun or destructive device by `nfa_box28_required`, `nfa_form4_required`, `nfa_background_required`, `silencer_nics_verify` and the nonresident restriction rules. Severities are unchanged.
