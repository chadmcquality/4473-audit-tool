# DEVELOPMENT_STATUS.md — Master checklist

**Baseline version:** 1.3.30  
**Last updated:** 2026-12-29 (America/Phoenix)  
**Phase:** v1.3.50 ATF two-letter NFA codes + v1.3.49 approved NFA rule changes + v1.3.48 NFA Transfer Reconciliation (on top of v1.3.46 live store skips first-run setup (on top of v1.3.43 blank Section A firearm type)). Bidirectional Gun Book reconcile still outstanding. See `docs/ROADMAP.md` and `SALES_AND_ROLLOUT.md`.

Status values: Not Started · In Progress · Implemented · Tested · Requires Windows Verification · Requires User Approval · Blocked

## Master phase checklist (Prompts 1–9)

| Phase | Status |
| --- | --- |
| 1 — Project baseline and documentation | Implemented |
| 2 — Historical findings / regression inventory | In Progress |
| 3 — Standard audit accuracy + shared processing | In Progress (v1.3.25–1.3.39 partial) |
| 4 — Gun Book Audit Beta | Phase 1–2 shipped; Phase 3 register+parse tags (v1.3.39); reconcile still outstanding |
| 5 — Overlapping A&D, full manifest, attachments | In Progress (purge card + manifest reasons v1.3.40; overlapping A&D still open) |
| 6 — Persistent reviews / DB migrations / backups | Not Started |
| 7 — Performance, updater, compliance-rule diff | Not Started |
| 8 — Real-document / full-year Windows verification | Not Started |
| 9 — Final EXE release packaging | In Progress (sales kit + assemble script v1.3.40; Windows EXE still built on owner PC) |

## Phase 0 / 1 — Handoff baseline

| Requirement | Status | Source / notes | Next action |
| --- | --- | --- | --- |
| Inspect v1.3.24 source vs docs | Implemented | Source tree extracted from handoff ZIP | Keep docs synced after each phase |
| Preserve original ZIP outside workspace commits | Implemented | Agent-local sensitive folder; owner keeps durable offline copy | — |
| Isolate real PDFs/audit text from AI workspace | Implemented | Moved to sensitive local folder; git/cursor ignores | Do not re-upload real PDFs into chat |
| Local git baseline commit | Implemented | Commit `143dee8` on local `main` | Source branch push approved |
| Permanent documentation set | Implemented | README, USER_GUIDE, CHANGELOG, ARCHITECTURE, AUDIT_RULES, KNOWN_ISSUES, TESTING, BUILD_AND_UPDATE, DATA_SECURITY, AGENTS, cursor rules, ROADMAP | Update each phase |
| Automated tests on this Linux agent | Tested (partial) | See TESTING.md | Windows EXE + full-year still required |
| Compliance-rule lock enforced | Implemented | AGENTS.md + `.cursor/rules/` | Never bypass |
| Blank Box 36 ⇒ cancelled (even if NICS open/pending, no watermark) | Implemented / Confirmed by owner | `audit_engine.detect_scenario` | Windows full-year confirm |

## Core product features

| Feature | Status | Files |
| --- | --- | --- |
| Single Form Check | Implemented / Requires Windows Verification | `main_app.py`, parsers |
| Standard Bulk Audit | Implemented / Requires Windows Verification | `main_app.py`, `batch_filter`, `audit_engine`, `batch_summary`, `report_generator` |
| Pre-Submit Check | Implemented | `pre_submit.py` |
| A&D import + void rows | Implemented | `ad_book_parser.py` |
| Form 4 / 3310 support | Implemented | `form4_parser.py`, `form3310_parser.py` |
| Audit recovery / SQLite cache | Implemented / Requires Windows Verification | `audit_recovery.py` |
| Parallel workers (10 bulk) | Implemented / Tested (unit) / Requires Windows Verification | `audit_recovery.py` |
| Save/Pause + partial report | Implemented / Requires Windows Verification | `main_app.py` |
| HTML reports + review UI | Implemented | `report_generator.py` |
| GitHub updater | Implemented | `updater.py` |
| Incoming check helper | Implemented / Requires Windows Verification | `incoming_check.py` (tkinter) |
| Project finalization certification | Not Started | — |
| Version selection vs A&D | Not Started / Outstanding | Noted in 1.3.23/24 |
| Robust backup-folder eligibility filter | Implemented / Requires Windows Verification (v1.3.39–40) | Purge card + manifest reasons; owner filename dump still useful |
| Cancelled-form defaulting (blank 36 or watermark) | Implemented / Requires Windows Verification | Owner confirmed blank 36 always cancelled |
| Open-day Brady + under-21 27.d delay | Implemented / Tested (unit) / Requires Windows Verification | v1.3.42; Settings days-open; Single+Bulk |
| Versioned settings publish/pull | Implemented / Tested (unit) | Shared folder `settings_profiles/` |
| Parse coverage info finding | Implemented / Tested (unit) | Does not fail form |
| Blank Section A firearm type Potential Error | Implemented / Tested (unit) | v1.3.43; completed transfers only; no 4473↔A&D type mismatch |
| NFA Transfer Reconciliation | Tested (synthetic) / Requires Windows Verification | v1.3.48 |
| Live store skips first-run setup | Implemented / Tested (unit) | v1.3.46; opens with defaults / existing settings.json |

## Compliance rules

| Item | Status |
| --- | --- |
| Existing rules inventory | Implemented (`AUDIT_RULES.md`) |
| Rule changes | Blocked without explicit approval |
| Box 17 Actual Error | Locked / Implemented |

## Large-audit remediation track (approved direction: parsing/ops only until rule approvals)

| Task | Status | Notes |
| --- | --- | --- |
| Sanitized aggregate analysis of full-year results | Implemented (this phase) | No PII retained in docs |
| Investigate Box 6 ONE-vs-2 line extraction | Partially fixed | Demoted severity + THIRTY parsing + de-dupe; ghost 2nd line still open |
| Legacy cancelled form classification | Implemented / Requires Windows Verification | Watermark or blank 36 ⇒ cancelled |
| Multi-gun continuation (30 guns / 2 sheets) | Implemented / Tested (local sample) | Box6=THIRTY, 30 lines, GOOD vs Dec A&D |
| Long-name 4473 vs A&D wrap | Implemented / Tested (synthetic) | Needs Windows confirm on reported txn |
| Outside-range / non-eligible file filtering UX | Partially addressed (v1.3.39) | Junk/supporting filename classes + skip reasons; still needs Windows dump verify with owner filename list |
| Bulk parser worker tuning | Implemented (v1.3.39) | Settings 2–24 + PC probe; Single Form forced to 1; Windows timing still needed |
| Blank Box 23 extraction | Implemented / Tested (synthetic + samples) | Layout-tolerant parse + parse-failure potential if 34/36 present |
| ID type space-normalization | Implemented / Tested | `AZ D N L` → `AZ DL`; spelling variants; compact allow-list match |
| Windows full-year re-run comparison | Requires Windows Verification | Sanitized diffs only in AI context |

## Optional next Standard-audit targets (explained)

### Blank Box 23 (`()`)
Many Actual Errors look like: Box 23 and 27.a must match, but Box 23 shows empty `()`. That usually means the **certification date failed to extract** from the PDF text layout, not that the buyer left it blank on a completed Bravo form. Fixing extraction reduces false date-mismatch Actual Errors. This is a **parsing** fix unless we change when blank-23 is allowed.

### `AZ D N L` spacing
Bravo sometimes extracts ID type with spaces between letters (`AZ D N L` instead of `AZ DL`). The ID-type allow-list then fails → Actual Error `id_type_unrecognized`. Normalizing letter-spaced ID tokens (without accepting junk IDs) is a **parsing/normalization** fix; if findings change, document before/after.

### Backup-folder junk filtering
Large audits often point at a backup dump that includes corrections, scans, cancelled PDFs, non-4473 uploads, and out-of-range files. Those inflate handwritten / outside-range / unmatched counts. **Eligibility filtering** (classify + exclude from “completed 4473” totals, with a clear manifest reason) is workflow/reconciliation work — not a compliance-rule change if existing flags on true 4473s stay the same.

## Blockers

1. Real PDFs must not enter AI context — local sanitized verification scripts needed on owner Windows PC (Phase 8).
2. GitHub `main` is EXE+version distribution; source pushes go to feature/source branches; do not publish `version.txt` without matching EXE.
3. Tkinter unavailable in this Linux agent image — GUI tests blocked here.
4. Compliance lock blocks unauthorized rule changes; approved exceptions must be documented.

## NFA Transfer Reconciliation (v1.3.48)

Phases 1–10 implemented. 28 new tests pass. Not published to `main`.

### v1.3.49 owner-approved rule changes — Tested (synthetic)

- SBR, SBS and AOW transfers dated on or after 10/09/2026 skip `nfa_box28_required` and `nfa_form4_required`. Without Box 28 they need NICS evidence (27.a date, NTN, and Proceed, Overturned or a recorded 27.d no-response outcome) or a Box 29 CWP exemption; otherwise `nfa_background_required` is an Actual Error. Earlier transfers and unreadable dates keep the old checks. If Box 28 is checked, `nfa_form4_missing` still applies.
- Machine guns and destructive devices now get `nfa_box28_required` and `nfa_form4_required` on any date. The existing Settings Form 4 toggle still controls `nfa_form4_required`.
- Hyphenated spellings such as "SHORT-BARRELED RIFLE" are recognized by these checks.

### Limitations

- Form 4 approval detection is new and was tested only on synthetic text. If approval cannot be read, the record goes to Missing or Unavailable Documentation for manual confirmation.
- Handwritten 4473s have no readable serial. Candidates come from a transaction number, serial or same-day date in the filename. Use **Show all handwritten files** for others.
- Only the May 2020+ 4473 layout is read automatically. Pre-2020 revisions go to manual review.
- Other transfer documents (Form 3, Form 5, seizure and similar) are recognized only by filename.
- The HTML section is a snapshot. Reviews are recorded in the desktop window; rerun the audit to refresh the HTML.
- A saved review is tied to the A&D row's content. If that content is corrected in Bravo, the row gets a new ID. Rerunning with fewer documents also requires reconsideration.
- The CSV keeps serials exactly, but Excel may drop leading zeros when a CSV is double-clicked. Import the column as text.
- Gun Book Audit Beta has a code adapter only; no Beta screen was added.
- Not yet verified on Windows or with real documents.

## ATF type codes (v1.3.50)

NFA reconciliation recognizes ATF two-letter type codes when they are the whole type field: SI (silencer), SR (SBR), SS (SBS), AW (AOW), MG (machine gun) and DD (destructive device). MG and DD previously went to manual review. With owner approval, the same codes also trigger the normal 4473 checks for those types: the NFA Box 28, Form 4 and background-check rules, the silencer NICS check, the nonresident restriction, and the "4473s with NFA Item" count.
