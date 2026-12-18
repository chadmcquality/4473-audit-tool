# KNOWN_ISSUES.md — Issue register (sanitized)

Statuses: **Confirmed fixed** · **Implemented but unverified** · **Partially fixed** · **Outstanding** · **Requires user approval** · **Requires local testing**

No real customer names, serials, addresses, or NTNs are included here.

## Large bulk audits (primary focus)

| ID | Issue | Status | Notes |
| --- | --- | --- | --- |
| L1 | Full-year / ~1000+ form audits produce noisy unmatched A&D and outside-range volume when the backup set includes corrections, handwritten scans, cancelled forms, and non-text uploads | Partially fixed (v1.3.40) | Purge card + expanded eligibility reasons in report; still needs owner filename dump + Windows verify |
| L2 | Parallel workers / recovery exist (1.3.17–1.3.22) but Windows production validation of large batches is incomplete | Implemented but unverified | v1.3.39 adds Settings worker count + PC probe; Single Form stays at 1 |
| L3 | Version selection against A&D and overlapping non-identical A&D exports still incomplete per 1.3.23/1.3.24 notes | Outstanding | Listed remaining work in historical changelogs |
| L4 | Attachment classification still conservative; scanned corrections may be missed | Partially fixed (v1.3.39) | More correction/Form4/Spanish markers + high page-count hint; still incomplete |
| L5 | Report / project finalization control not shipped | Outstanding | Reports remain provisional |

## Parsing quality affecting findings (rules unchanged)

| ID | Issue | Status | Notes |
| --- | --- | --- | --- |
| P1 | Frequent `firearm_count_mismatch` pattern: Box 6 = ONE but parser counts 2 firearm lines | Partially fixed (v1.3.25) | Demoted to Potential Error per owner (Bravo auto Box 6). THIRTY+ Box 6 parsing fixed; continuation de-dupe added. Remaining ghost second-line extraction still needs Windows full-year verification. |
| P2 | Blank Box 23 (`()`) in date-mismatch messages | Implemented but unverified (v1.3.26) | Extraction hardened; Windows full-year confirm still needed |
| P3 | ID type letter-spacing artifacts (e.g. `AZ D N L` instead of `AZ DL`) | Implemented but unverified (v1.3.26) | Normalization + allow-list compact match; Windows confirm still needed |
| P4 | Cancelled / legacy cancelled forms can scramble extractable text | Implemented but unverified (v1.3.25) | Owner policy: watermark **or blank Box 36** ⇒ cancelled / not completed. Sample cancelled PDF → NOT TRANSFERRED locally. Full-year Windows re-run still needed. |
| P5 | Max-character / wrapped Section A fields | Partially fixed | v1.3.10 geometric row extraction; keep `E4473MaxFinal`-style **synthetic** regression |
| P6 | Address / name mismatches remain a large share of Actual Errors | Partially fixed | 1.3.24 name comparison improvements; full-year not Windows-verified |
| P7 | `test_v138_handgun.py` fixture object missing attributes expected by current `check_3310_required` | Outstanding | Test debt; may not reflect production breakage |

## Compliance-rule questions (need owner approval before any rule change)

| ID | Topic | Status | Presentation |
| --- | --- | --- | --- |
| R1 | Box 6 count mismatch Actual Error on electronic forms | Confirmed changed (v1.3.25) | Owner approved: Bravo auto-fills Box 6; demoted to Potential Error. |
| R2 | Box 17 UPIN Actual Error | Confirmed locked | Do not change |

## UI / setup

| ID | Issue | Status | Notes |
| --- | --- | --- | --- |
| S1 | Live store first-run window was too small to see Terms / Save, and could not scroll or resize | Implemented but unverified (v1.3.46) | Live store no longer shows first-run setup; opens with defaults / existing settings. Windows GUI confirm still needed. |

## Updater / packaging

| ID | Issue | Status |
| --- | --- | --- |
| U1 | Store PCs with very old updaters may need manual EXE replace | Confirmed fixed for later updaters; historical note in v1.2.7 |
| U2 | Build must use Python 3.13 x64 (3.14 broke earlier builds) | Confirmed fixed in build script |

## Documentation drift

| ID | Issue | Status |
| --- | --- | --- |
| D1 | `PROJECT_SUMMARY.md` still headers as v1.2.0 | Partially fixed by new docs; summary file retained as historical |
| D2 | `DEPLOYMENT.md` predates GitHub auto-updater details | Superseded in practice by `BUILD_AND_UPDATE.md` |
