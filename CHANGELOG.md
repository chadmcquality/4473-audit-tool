# CHANGELOG.md

Consolidated from archived per-release notes in `docs/history/`. Missing history was not invented.

## 1.3.50 — ATF two-letter NFA codes

- NFA reconciliation recognizes ATF two-letter type codes when they are the whole type field: SI (silencer), SR (SBR), SS (SBS), AW (AOW), MG (machine gun) and DD (destructive device). MG and DD previously went to manual review. With owner approval, the same codes also trigger the normal 4473 checks for those types: the NFA Box 28, Form 4 and background-check rules, the silencer NICS check, the nonresident restriction, and the "4473s with NFA Item" count.
- Files: `parsers/nfa_reconciliation.py`, `parsers/audit_engine.py`, `parsers/batch_summary.py`, `tests/test_nfa_rules_1349.py`, `tests/test_nfa_reconciliation_1348.py`, `main_app.py`, `version.txt`.

## 1.3.49 — Owner-approved NFA rule changes

- SBR, SBS and AOW transfers dated on or after 10/09/2026 skip `nfa_box28_required` and `nfa_form4_required`. Without Box 28 they need NICS evidence (27.a date, NTN, and Proceed, Overturned or a recorded 27.d no-response outcome) or a Box 29 CWP exemption; otherwise `nfa_background_required` is an Actual Error. Earlier transfers and unreadable dates keep the old checks. If Box 28 is checked, `nfa_form4_missing` still applies.
- Machine guns and destructive devices now get `nfa_box28_required` and `nfa_form4_required` on any date. The existing Settings Form 4 toggle still controls `nfa_form4_required`.
- Hyphenated spellings such as "SHORT-BARRELED RIFLE" are recognized by these checks.
- Files: `parsers/audit_engine.py`, `config/rules_config.json`, `main_app.py`, `version.txt`, `tests/test_nfa_rules_1349.py`, `tests/test_nfa_reconciliation_1348.py`.

## 1.3.48 — NFA Transfer Reconciliation (live store line)

- Added an A&D-driven NFA Transfer Reconciliation section to Bulk Check results and a review window on the Bulk Check screen.
- Ten workflow categories, a manual review queue, local supporting documents, and saved review history.
- Dealer transfers are counted separately and excluded from applicable dispositions, review and the report.
- Six-column reviewed report with clipboard copy, CSV export and a printable page.
- Reusable components with an adapter for Gun Book Audit Beta.
- No compliance rule, severity or missing Form 4 check changed. Version 1.3.47 belongs to the separate sell line.
- Tests: `tests/test_nfa_reconciliation_1348.py`.

## 1.3.46 — Live store skips first-run setup

- Live store PCs open straight to the home screen. The first-run Terms / store / folder page is not shown.
- Existing `settings.json` values are kept. New installs use the previous factory defaults (state AZ, verification toggles on, Mon–Sat open days). Store name and Shared Audit Folder remain in password-protected Settings.
- No compliance-flag / severity changes.
- Tests: `tests/test_store_skip_setup_1346.py`.

## 1.3.43 — Blank Section A firearm type is a Potential Error

- **Owner-directed:** on completed transfers (Single Form and Bulk), a blank Section A firearm type (pistol/revolver/rifle/shotgun/suppressor/etc.) is a **Potential Error** (`firearm_type_blank`), even when the A&D type is also blank.
- Does **not** add a 4473↔A&D type mismatch comparison.
- Cancelled / denied / pending / not-transferred forms are not flagged for blank type.
- Incomplete manufacturer/caliber extraction message now includes A&D firearm type via `_fmt_firearm`.
- Tests: `tests/test_blank_firearm_type_1343.py`.

## 1.3.42 — Open-day Brady / under-21 delay, settings sync, parse coverage

- **Box 27.d under-21 additional delay:** parse notice checkbox + dates; **10 open days** from Box 27.a then next open day = earliest release (Actual Error if Box 36 is earlier).
- **Brady / no-response 3-day window** now counts **Settings → Days open** only (closed weekdays excluded). Example: Thursday delay, closed Sunday → Tuesday allowed. Same logic in NICS paste helpers.
- **Settings sync:** Publish to ALL stores or THIS store writes versioned JSON under Shared Audit Folder → `settings_profiles/`. Soft-pull on startup + Pull button. Syncs open days / toggles / workers / support text — **not** passwords, license, FFL/EIN, or PC paths.
- **Parse coverage:** informational finding listing expected questions/boxes that did not extract (does not fail the form).
- Applies to **Single Form and Bulk**. Tests: `tests/test_brady_open_days_1342.py`.

## 1.3.41 — Support tab, master folder, FFL/EIN, Form 4 toggle, 3310.12

- **Support** landing button: contact, guides path, TeamViewer/remote URL, open Master Audit Folder, revert previous EXE (`4473_Audit_Tool.prev.exe` kept on update).
- **Settings:** FFL + EIN; require Form 4 for NFA (off = handgun-like NICS/CWP); PC role `daily_use` / `backup_hub` (advisory); Master Audit Folder; support fields; password change + recovery PIN / Forgot password (factory default remains `ai4473` until changed).
- Box 33 FFL matched to Settings FFL → Actual Error on mismatch; Potential if unreadable.
- Missing Form 4: copy placeholder NFA email text (exact owner wording later).
- Report: View all files for a transaction; Incorrect Rule export includes app/store/FFL/state metadata (still no finding PII); optional master-folder copies of HTML + debug JSON + rule feedback.
- ATF **3310.12** certain-rifle multiple-sale check for border states AZ/CA/NM/TX only (3310.4 handguns remain nationwide).
- Tests: `tests/test_support_master_1341.py`. Applies to Single Form and Bulk.

## 1.3.40 — Eligibility purge report + sales rollout kit

- Beefed-up backup eligibility: shared `eligibility.py` tokens/reasons; expanded junk/supporting patterns.
- Bulk HTML report: **Backup eligibility / purge** card + full file manifest (audited status, supporting, superseded, purged with reasons). Fixed audited-status bug in manifest.
- Home **About / License** + license banner; report footer copyright / local-only notice.
- Sales rollout: `SALES_AND_ROLLOUT.md`, `packaging/CUSTOMER_README.txt`, `tools/assemble_customer_package.py`, `issue_license.py --write-policy`.
- `build_exe.bat` hidden-imports for newer modules; packaging guidance after build.
- Tests: `tests/test_eligibility_sell_1340.py`. No compliance-flag severity changes.

## 1.3.39 — Bulk eligibility, attachments, Gun Book parse, worker tuning

- Bulk filename eligibility: junk / correction-sheet / supporting-scan classes so backup dumps inflate handwritten counts less; Spanish 4473 title gate.
- Supporting/correction sheets kept for txn linking (not audited as primary forms); skip reasons recorded.
- Attachment detector: more English/Spanish correction markers, Form 4 pages, high page-count inspect hint.
- Gun Book Beta Phase 3 start: **Parse Registered Docs** tags txn + Box 36 in/out of audit date range (no buyer PII in payload; no compliance-rule changes).
- Settings: **Bulk parser workers** (2–24, default 10) + **Test this PC** probe; progress bar shows worker count. **Single Form Check always uses 1 worker.**
- Tests: `tests/test_bulk_classify_workers_1339.py`.

## 1.3.38 — Audit hints, scrubber fix, unmatched UX, Gun Book continuity

- Near-serial A&D hints when a 4473 serial has no live exact match in range (exact match still required; hint only).
- Debug scrubber no longer eats structural words (`page`, `valid`) or model substrings; digit-run scrub that ate serials removed.
- Unmatched A&D rows show same-day skipped/handwritten scan filename hints; Copy for Bravo / Copy Full Line / Open A&D page.
- Single Form: Settings toggles for serial / CWP / NICS verify are wired; closing verify with unfinished items warns; outgoing coverage does not fall back to form serials when serial verify is enabled.
- Gun Book Beta: Bravo `receipt_date` maps into acquisition; **Add Documents** registers 4473 PDFs by content hash for multi-session master workspaces.

## 1.3.37 — First-run setup, store licenses, coverage export

- First-run wizard: store name, state, Google Drive/shared folder example, optional license key, Terms accept.
- Per-store signed license keys (`license_manager.py`, owner tool `tools/issue_license.py`).
- Paid builds can ship `license.policy.json` with `{"enforce": true}` (see `license.policy.json.example`).
- Daily/Range Coverage: **Export Report…** → printable HTML (browser Print → PDF). No customer PII.
- Gun Book Audit Beta labeling strengthened (preview, not finished product).
- `TERMS_OF_USE.md` + `COMMERCIAL_PROTECTION.md` (EXE-only sales, no AI cloning clause).
- v1.3.36 ledger/coverage build remains separate; this release layers commercial/setup controls.

## 1.3.36 — Shared multi-PC activity ledger + daily/range coverage

- Shared Audit Folder (Google Drive / network) now receives PII-free activity events from Incoming Check, Single Form, Bulk Audit, and FFL Transfer Verify.
- Events include store, computer, employee initials, serials/make/model, txn #, pass/fail — no buyer name/address/DOB/SSN/UPIN/ID.
- New home button **Daily / Range Coverage**: pick a day or range, optionally load an A&D PDF, see taken-in vs incoming checks and released vs outgoing audits/verifies, with missing serials listed.
- Existing bulk coverage JSON + local HTML/SQLite behavior unchanged.
- Settings label clarifies Google Drive / network use.

## 1.3.35 — Drop false A&D “duplicate dispositions” from parser ghosts

- Re-checked against a real Bravo `AtfOfficialReport.pdf`: live dispositions are not double-logged without a void.
- Prior audits could invent ~140 ghost A&D rows (wrong page/row copies of a real line). One 4473 paired to the real line; the ghost then showed as “No Matching 4473” / “already paired”.
- Parser now suppresses overlapping firearm tables and content-dedupes identical dispositions (same serial/buyer/dates), keeping the real later page/row.
- Unmatched reason text clarified: this is a second A&D line, not a second 4473.
- Project parse cache key bumped to `1.3.35:` so old ghost parses are not reused.
- Duplicate-A&D detector ignores non-unique serials like `NONE` (pre-1968 / no-serial guns).

## 1.3.34 — Save scrubbed audit debug JSON (no customer PII)

- Report button **Save Audit Debug JSON** downloads a shareable mismatch-debug file.
- Same file auto-saved next to the HTML report as `*.debug.json`.
- Includes firearm info, txn/NTN, dates, statuses, finding codes, A&D page/row, unmatched rows.
- Excludes buyer name/address/DOB/SSN/UPIN/ID numbers and A&D customer name/address.

## 1.3.33 — Fix GOOD form still listed as No Matching 4473

- A&D reconciliation now honors the A&D row already paired during per-form audit, then exact date, then closest date (same idea as the form audit).
- Stops the false “No Matching 4473” when a form shows disposed/GOOD with Open A&D (e.g. J044449 / PF300014616 style cases).
- Clearer unmatched reasons: already paired to another disposition vs serial not found.
- Hardened date parsing for NBSP / odd PDF spaces in Box 36 and A&D dates.

## 1.3.32 — Report copy fix + easier identification

- **Copy Serial / Copy Full Line fixed** for local `file://` reports (data-copy attribute + execCommand fallback; Clipboard API is blocked offline).
- Sticky **Jump** bar: Find, Per-Form, No Matching 4473, Full A&D Lines, Handwritten, Manifest.
- Summary counts are clickable (jump / filter Per-Form Detail by status).
- Unmatched table adds **A&D Page / Row**, **Copy All Unmatched Serials**, and links to full lines.
- Find results show unmatched badge, page, and jump to the unmatched row.
- Mistake tally transaction # jumps to that form’s detail.

## 1.3.31 — Full A&D lines for unmatched dispositions

- Audit HTML report adds **Full A&D Lines — No Matching 4473**: acquisition + firearm + disposition + A&D page/row for every unmatched disposition, with Open-to-page and Copy Full Line.
- Existing unmatched table unchanged; this section is the lookup sheet for gun-book review.

## 1.3.30 — Screenshot follow-ups (address / Form 4 / watermark blank-36)

- Address compare: street-type aliases including CIR/CIRCLE/CR (fixes KELLEY CIR vs CR false Actual Errors).
- Form 4 vs 4473: soft-match make/model truncations and caliber unit variants (e.g. RUGGED SUPPRESSORS vs RUGGED, 7.62MM vs 7.62).
- Incomplete/cancelled watermark: broader text detection; watermarked blank-36 files no longer fire `box36_missing_confirmed_disposition` (they are not completed-transfer evidence). Blank-36 **without** watermark still fires the safety-net Actual Error.
- **UPIN / Box 17: compliance rule untouched** — populated Box 17 remains Actual Error (`upin_populated`). Known UPIN shape `V` + alphanumerics is documentation only, not a rule exception.
- Tests: `tests/test_screenshot_followups_1330.py`. Cache key `1.3.30:`.

## 1.3.29 — Spanish e4473 Section B / category / NICS parsing

- Fix Spanish Bravo forms: buyer name, Box 10 address/state/ZIP, DOB/POB, USA citizenship checkbox.
- Box 24 recognizes `X Armas cortas` / `Armas largas` (not only English Handgun / pistola parenthetical).
- Box 27.c recognizes Spanish **Aprobada** (and Denegada/Cancelada variants); scoped to the 27.c block.
- Removes false `restricted_firearm_residency_unreadable` on Spanish handgun transfers with a filled Box 10.
- No compliance-rule changes (Box 17 UPIN Actual Error unchanged). Cache key `1.3.29:`.
- Tests: `tests/test_spanish_4473_1329.py`.

## 1.3.28 — Gun Book Audit Beta (Phase 1–2 foundation)

- New main-menu entry **Gun Book Audit — Beta** (separate from Standard Bulk).
- Phase 1: create / open / list / rename / archive / restore / local backup / delete saved audits (PF1–PF4, date range, notes). Registry + per-audit SQLite under `Gun Book Audits/`.
- Phase 2 start: import A&D once, persist physical rows + content-hash duplicate detection, show applicable-disposition counts vs selected audit dates (coverage warning when period extends past book).
- Add Documents / full reconciliation still Phase 3+ (placeholder in UI).
- No compliance-rule changes. Tests: `tests/test_gunbook_beta_phase1.py`.

## 1.3.27 — Report find/filter/sort by error type

- HTML audit report: Find & Filter card with status filter, error-type dropdown, keyword search (upin/address/name/id/date/…), sort modes, and clickable error-type chips for Per-Form Detail.
- Bulk Form Check tip clarifies Saved Audit vs full Gun Book Beta (Beta tab still not shipped).
- Tests: `tests/test_report_filters_1327.py`.

## 1.3.26 — Box 23 extraction + ID type spacing

- Harden Box 23 certification-date extraction for shared Box 22/23 lines, watermark crumbs on Month headings, and wrapped dates (same approach family as Box 27.a).
- If Box 34/36 has transfer data but Box 23 is still blank after extraction, emit Potential `box23_parse_failure` and do **not** raise misleading Actual date-mismatch errors that depend on blank Box 23.
- Normalize Box 26.a ID types with letter-spacing / mid-word `N` repairs (`AZ D N L` → `AZ DL`, `AZ STATE IS N SUED ID` → `AZ STATE ISSUED ID`) plus common Driver License spelling variants; compact allow-list matching.
- Preserve existing report behavior: Actual/Potential findings still surface related handwritten/scanned files with an Open button when the same transaction number is in the batch.
- Release packaging: `BUILD_FROM_ZIP.txt` + source ZIP for Windows `build_exe.bat` → `dist\4473_Audit_Tool.exe`.
- Tests: `tests/test_box23_id_normalize_1326.py`. Cache key `1.3.26:`.

## 1.3.25 — Large-batch parsing: multi-gun Box 6, cancelled policy, count severity

Owner-directed parsing / scenario fixes (not a general compliance rewrite):

- Box 6 spelled-number extraction extended through compound twenties/thirties/forties (e.g. THIRTY on 30-gun + dual continuation sheets).
- Continuation sheets: multi-page support hardened; blank template rows skipped; duplicate serial rows de-duped.
- **Cancelled policy (approved):** incomplete/cancelled watermark **or blank Box 36** ⇒ cancelled / not a completed 4473. Cancelled forms skip completed-transfer field audits; status `NOT TRANSFERRED`; A&D match skipped except blank-36 + same-buyer disposition safety-net Actual Error.
- **Box 6 count mismatch (approved):** on electronic forms demoted from Actual Error → Potential Error (Bravo auto-fills Box 6; mismatches are extraction diagnostics). Handwritten forms remain unparsed/skipped.
- Long single-line buyer name extraction hardened; name match keeps cyclic/join compare for mid-word A&D wraps.
- Parser cache key bumped to `1.3.25:`.
- Tests: `tests/test_box6_and_cancelled_1325.py`. Local sanitized verification: cancelled sample → NOT TRANSFERRED; 30-gun form Box6=THIRTY / 30 lines / GOOD vs Dec A&D. Windows EXE not built here.

## 1.3.24 — Name comparison and reconciliation diagnostics

- Compare cyclic name order and split/hyphenated names without sorting letters or accepting full-name/initial substitutions.
- Require same transfer/disposition date for automatic summary matching; mismatched dates remain unresolved for review.
- Exclude entries with no disposition date from disposition summary.
- Add unmatched reasons and distinct review IDs for repeated serials (existing unmatched review IDs change).
- Invalidate old parser cache. Retain 1.3.23 parser corrections.
- Seven isolated name cases passed; source compiled. Full pipeline / Windows / full-year not verified. Version selection and attachment improvements remain pending.

## 1.3.23 — Parser correction build (partial scope)

- Physical continuation table row extraction across appended pages.
- Legacy red INCOMPLETE watermark detection/filtering; nontransfer scenario when Box 36 blank.
- A&D physical row void detection and source identity; identical PDF content imported once in bulk; old parse cache invalidated.
- Address abbreviation and unit marker normalization.
- Local PDF verification notes recorded in historical file; no source PDFs included in repo.

## 1.3.22

- Ten bulk workers; 20-file prefetch batches; save/pause and partial report controls; unsupported extensions skipped.
- Partial report applies after classification/A&D and at main/attachment loop boundaries.
- Audit rules unchanged. Windows EXE validation pending.

## 1.3.21

- Three reusable workers for bulk duplicate candidates, main parsing, and attachment scans.
- Centralized cache writes; older duplicate candidates still fully parsed for conflict checks.

## 1.3.20

- Reuse a single isolated PDF worker per audit; recycle after 50 calls; terminate/replace on timeout/error/cancellation.
- Parser/engine/report/cache schema unchanged.

## 1.3.19

- Bulk report rendering on background audit thread.
- Good-form attachment scans use isolated timed workers + project cache; failures reported unresolved.
- Local stage logs under LOCALAPPDATA/PawnCo/Audit Diagnostics.
- Atomic report replacement; review identity preserved. Rules unchanged.

## 1.3.18

- Duplicate candidates use normal parser once per file, newest first, through timeout worker + project cache.
- Conflict detection retained; unreadable/mismatched transactions remain separate.

## 1.3.17

- Bulk audit recovery via local SQLite project; add files and re-run with cached parses.
- Failed PDF reads retried; optional long A&D timeout. Reports provisional; no finalization control yet.

## 1.3.16

- Compact home screen; local incoming verification with SQLite under LOCALAPPDATA/PawnCo/Incoming Firearm Checks.
- Case-insensitive comparison preserves punctuation. Windows EXE not tested in that note.

## 1.3.15

- Print Audit Summary & Corrections in HTML bulk report.
- Grouped Needs Correction / Corrected / Not an Error with notes; review data remains local.

## 1.3.14

- Filename-first duplicate selection and progress/cancel during grouping.
- Prefer newest completed Box 36 version; warn on conflicts.

## 1.3.13

- Check for Updates button on home footer; manual up-to-date / newer / network error messaging.

## 1.3.11

- Bravo filename version grouping (transaction + date/time layouts).
- Prefer completed Box 36 versions; warn on multiple completed / all incomplete.

## 1.3.10

- Section A extraction hardening for maximum-width/wrapped fields (geometric row constraints).
- Regression notes vs MaxFinal and related local PDFs (parser-only).

## 1.3.9

- “No Errors — Forms With Attachments” section for GOOD forms.
- Blank Box 36 + non-voided A&D same buyer/serial → actual error.
- All-voided A&D matches get explicit messaging.

## 1.3.8

- Strict 3310 handgun type matching (exact PISTOL/REVOLVER/HANDGUN).
- Removed unsafe Box 24 fallback counting.
- Local browser-saved notes for findings.

## 1.3.7

- Correction Needed option on unmatched A&D/handwritten verification dropdown.

## 1.3.6

- Copy Serial buttons for handwritten/unreadable and unmatched A&D serials.

## 1.3.5

- Prominent update dialog; locked-EXE retry; temp update diagnostic log.

## 1.3.4 / 1.3.3

- Box 29 permit wording strictness tied to Settings business state (both state + permit term required in 1.3.4).

## 1.3.1 / 1.3.0

- Pre-Submit Check mode; business-state selector; state-aware restricted firearm residency checks.
- Pre-submit ignores entirely blank Section C ID until any ID field entered (1.3.1).

## 1.2.9 / 1.2.8 / 1.2.7

- Box 10 address parser hardening; Box 27.a bounded extraction; updater UnboundLocalError fix.

## 1.2.3

- Windows build recovery onto Python 3.13 after 3.14 PyInstaller failures.

Earlier feature baseline (from `PROJECT_SUMMARY.md`, labeled v1.2.0 era): bulk/single audits, NICS paste formats, 3310 detection, Spanish 4473 support, shared coverage logs, report incorrect-rule export, auto-updater concept. Treat detailed pre-1.2.7 narratives as historical context unless corroborated by source.

## Documentation baseline (Cursor handoff, 2026-12-08)

- Established permanent docs, AGENTS rules, ignore files, and issue register.
- No compliance rule changes.
- Archived original per-release text files under `docs/history/`.
