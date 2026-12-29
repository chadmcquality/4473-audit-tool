# User Guide — PawnCo 4473 Audit Tool (v1.3.50)

This guide covers **implemented** features. Items marked **Planned / incomplete** are not finished product features.

## Home screen

From the home screen you can open:

- Single Form Check
- Standard Bulk Audit
- Pre-Submit Check
- Incoming firearm verification (local)
- Settings (password protected)
- Support (contact, guides, remote help, revert last EXE, master folder)
- View past audit reports
- Check for Updates

Footer shows the running version.

## Single Form Check

**Implemented.** Audit one 4473 against an A&D book with optional physical verification helpers.

Typical flow:

1. Select the A&D book PDF.
2. Select the 4473 PDF (and any Form 4 / supporting PDF if needed).
3. Run the audit.
4. Review findings in the HTML report.
5. Use verification helpers as configured in Settings (serial, NICS paste, CWP, Form 4, alien doc).

Handwritten / non-text PDFs are flagged for manual review rather than guessed.

## Standard Bulk Audit

**Implemented.** Batch-audits many 4473s (and related files) against A&D book(s).

1. Select files/folders that include A&D book export(s) and 4473 PDFs.
2. The classifier groups Bravo filenames, selects final transaction versions, and separates Form 4 / 3310 / unrecognized files.
3. Parsing uses parallel workers (Settings → Bulk parser workers, default 10; Single Form always 1) with timeouts and a local SQLite project cache.
4. Compliance checks run per form; A&D reconciliation builds the batch summary.
5. An HTML report opens in the browser.

### Save and Pause

**Implemented for bulk.** You can cancel/pause; successful PDF parses remain cached in the local project database for resume.

### Finish Audit Now (partial report)

**Implemented for bulk.** Requests a partial report after the current bounded batch boundary. Unfinished checks are **not** cleared; the report is marked partial / incomplete as applicable.

### Saved audit recovery

**Implemented.** Reopen the local project, add files, and re-run. Cached successful parses are reused; failed reads are retried. Keep original PDFs available at the same paths when possible.

Reports from incremental projects are **provisional** until coverage is verified.

## Pre-Submit Check

**Implemented.** Checks unfinished buyer/ID fields **without** A&D or NICS reconciliation. Preliminary only — full audit of the completed form is still required.

## A&D imports

**Implemented.**

- Bravo A&D book PDFs
- Multiple A&D books merged (identical PDF content imported once)
- Voided/struck rows classified when strikethrough is detected
- Entries without disposition date excluded from disposition summary matching (v1.3.24)

## Supporting document imports

**Implemented (conservative).**

- ATF Form 4 (5320.4) matched primarily by serial for NFA / Box 28 cases (Settings can turn Form 4 requirement off → handgun-like NICS/CWP rules)
- ATF Form 3310.4 multiple-handgun reporting (nationwide)
- ATF Form 3310.12 certain-rifle reporting for border states AZ / CA / NM / TX only
- “No Errors — Forms With Attachments” section for GOOD forms with detectable correction/supporting pages (may miss scanned/unlabeled attachments)

## Audit reports

**Implemented.** HTML report includes:

- Summary counts
- Per-form detail (Actual / Potential / Good / Not Transferred / Handwritten / Outside range)
- 3310.4 and 3310.12 sections when applicable
- NFA / Form 4 section + **Copy NFA email** when Form 4 is missing (placeholder wording until owner finalizes)
- **View all files** for a transaction (handwritten scans, Form 4, supporting sheets)
- File manifest (audited / superseded / unrecognized)
- Serial / transaction / filename search
- Print Audit Summary & Corrections
- Report Incorrect Rule export (rule code / box / txn / note + store metadata; no finding PII)
- Local review dropdowns and notes (browser-local storage)

Opening original PDFs and linking to A&D pages is supported when paths are valid on that computer.

## Live store startup (v1.3.46)

Live store installs open on the home screen with the previous defaults. There is no first-run setup page. Set store name, state, and Shared Audit Folder in **Settings** if they are not already saved.

## Blank firearm type (v1.3.43)

On a **completed** transfer, if Section A firearm type is blank (pistol/revolver/rifle/shotgun/suppressor/etc.), the audit raises a **Potential Error** so staff can verify the original PDF. This still fires when the A&D type is also blank. Cancelled / denied / pending forms are not flagged for blank type. The tool does **not** compare 4473 type to A&D type.

## Settings highlights (v1.3.42)

- **Days open** — weekdays the FFL is open. Brady (3 open days) and under-21 additional delay (10 open days) count only these days; closed days are skipped. Default Mon–Sat.
- **Publish / Pull settings** — with Shared Audit Folder set: **Publish to ALL stores** or **Publish to THIS store** writes a versioned profile under `settings_profiles/`. Other PCs pull on startup or via **Check for settings updates**. Does not sync passwords, license, FFL/EIN, or PC-specific paths.
- **FFL number** / **EIN** — FFL is matched to Box 33 on every form (mismatch = Actual Error).
- **Require Form 4 for NFA** — checked = Form 4 required; unchecked = treat like handgun (21+, same-state, CWP or NICS).
- **PC role** — `daily_use` vs `backup_hub` (label only; does not block features).
- **Master Audit Folder** — optional local copies of reports, debug JSON, and rule feedback.
- **Support fields** — contact, guides path, TeamViewer/remote URL.
- **Password** — change Settings password; set a recovery PIN for Forgot password. Factory default until changed: `ai4473`.

## Brady / under-21 delay (v1.3.42)

- Standard delay / “no response within 3 business days”: transfer allowed on the **4th open day** after Box 27.a contact (contact day not counted).
- Box 27.d **Notice of additional delay … under 21**: **10 open days** after 27.a, then next open day. Transfer before that date → Actual Error.
- Informational parse-coverage note lists blank/unreadable questions and boxes; it does not by itself fail the audit.

## Serial number search

**Implemented** in the HTML report search bar (serial, transaction #, or filename).

## Review decisions and notes

**Implemented.** Per-finding review states and notes are stored locally in the browser for that report. Persistence across completely regenerated report files is not fully guaranteed in all workflows — verify on Windows if you rely on long-term note continuity.

## Parser worker settings

**Implemented (v1.3.39).** Settings → **Bulk parser workers** (2–24, default 10) plus **Test this PC** to suggest a count from CPU cores. The bulk progress bar shows the active worker count. **Single Form Check always uses 1 worker** so the interactive verify flow stays clean. Diagnostics can be written under `%LOCALAPPDATA%\PawnCo\Audit Diagnostics`.

## Software updates

**Implemented.**

1. On startup (and via Check for Updates), the app reads public GitHub `version.txt`.
2. If newer, a banner/dialog offers Update Now / Remind Me Later.
3. Download replaces the EXE via a local batch helper. No audit data is sent.

Store PCs need internet only for the update check/download. Audits remain offline.

## Gun Book Audit Beta / saved workspaces / finalization

**Gun Book Audit — Beta** is available from the main menu (v1.3.28+). It is separate from Standard Bulk Form Check.

**Shipped so far**
- Create / open / archive / rename / backup / restore / delete saved audits (store PF1–PF4, date range, notes).
- Import an A&D / gun book PDF once into a saved audit; identical PDF content is detected by hash and not re-imported as new rows.
- **Add Documents** registers 4473/attachment PDFs by content hash across sessions.
- **Parse Registered Docs** (v1.3.39) tags txn + Box 36 in/out of the audit date range (local only; no buyer PII stored in the parse payload).
- Dashboard shows physical / voided / applicable disposition counts for the selected audit dates.

**Not shipped yet (later phases)**
- Bidirectional reconciliation mark-off (Phase 5).
- Finalize Full Audit / unresolved disposition report.
- Worker settings / Save & Pause specific to Beta.

Standard Bulk Saved Audit / outside-range handling remain available and unchanged.

## Troubleshooting (common)

| Symptom | What to try |
| --- | --- |
| Forms flagged handwritten | Use Bravo e4473 export, not print-to-PDF/scan |
| Update banner never appears | Check internet; confirm GitHub `version.txt` / EXE published |
| Incomplete audit banner | Re-open saved project and retry failed PDFs; keep originals online |
| Huge unmatched A&D counts | Backup folders often include corrections, cancelled, and non-text files — check **Eligibility / Purge** + File Manifest in the HTML report before treating all unmatched as missing 4473s |
| SmartScreen warning on EXE | Unsigned EXE — More info → Run anyway on trusted builds |

## Security reminder

Do not email or upload audit HTML folders containing customer data to AI tools or public repos. Keep compliance records local.

## NFA Transfer Reconciliation (v1.3.50)

**Implemented.** NFA Transfer Reconciliation helps staff compare NFA items in the A&D book with the transfer paperwork on file. ATF's October 9, 2026 guidance says ATF will not enforce prior approval and registration for silencers, short-barreled rifles, short-barreled shotguns and any other weapons. Machine guns and destructive devices remain fully subject to the NFA. GCA requirements (Form 4473 and a NICS check unless exempt, such as a qualifying Arizona permit on the Brady chart) and state-law requirements, including A.R.S. 13-3101, still apply. These references explain the purpose of the feature. The reconciliation workflow itself does not raise compliance flags.

- [ATF Update to NFA Transfer Guidance](https://www.atf.gov/firearms/update-to-nfa-transfer-guidance)
- [ATF Brady Permit Chart](https://www.atf.gov/rules-and-regulations/laws-alcohol-tobacco-firearms-and-explosives/gun-control-act/brady-law/brady-permit-chart)
- [Arizona Revised Statutes 13-3101](https://www.azleg.gov/ars/13/03101.htm)

1. Run a Bulk Check. The HTML report shows **NFA Transfer Reconciliation** below the summary. Click a count to see its records and use the filters to narrow them.
2. Click **NFA Reconciliation** on the Bulk Check screen to review records. Earlier runs are in the **Saved reconciliation** list.
3. Open **Review queue** and select a record. Use **Open Original PDF** and **Open A&D Source**, select the documents you relied on, tick your decisions, add notes and click **Save review**. You can correct or reverse a review later.
4. **Add supporting document…** stores a local copy. Original PDFs and A&D records are never changed.

Dealer transfers appear only under **Dealer transfers (excluded)** and in the overall total.

### Reviewed report

A row is included only when all of these are true: the item is a silencer, SBR, SBS or AOW; the transfer is on or after 10/09/2026; you verified NICS or AZ CWP; you confirmed **No Form 4 located after review**; registration is **Registration status verified**; and the status is not pending or previously reported. Machine guns, destructive devices and earlier transfers stay visible in the records list but are excluded from this report.

Use **Copy Reviewed Report**, **Copy selected rows**, **Export CSV…** or **Printable report**. The report has six columns: Date of Transfer, Manufacturer / Importer, Model, Type, Caliber / Gauge, Serial Number. Nothing is emailed, submitted or changed in any registry.

If new evidence changes a reviewed record, it is marked **Reconsideration required** and leaves the report until you review it again.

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

## NFA compliance checks (v1.3.50)

- SBR, SBS and AOW transfers dated on or after 10/09/2026 skip `nfa_box28_required` and `nfa_form4_required`. Without Box 28 they need NICS evidence (27.a date, NTN, and Proceed, Overturned or a recorded 27.d no-response outcome) or a Box 29 CWP exemption; otherwise `nfa_background_required` is an Actual Error. Earlier transfers and unreadable dates keep the old checks. If Box 28 is checked, `nfa_form4_missing` still applies.
- Machine guns and destructive devices now get `nfa_box28_required` and `nfa_form4_required` on any date. The existing Settings Form 4 toggle still controls `nfa_form4_required`.
- Hyphenated spellings such as "SHORT-BARRELED RIFLE" are recognized by these checks.

## ATF type codes (v1.3.50)

NFA reconciliation recognizes ATF two-letter type codes when they are the whole type field: SI (silencer), SR (SBR), SS (SBS), AW (AOW), MG (machine gun) and DD (destructive device). MG and DD previously went to manual review. With owner approval, the same codes also trigger the normal 4473 checks for those types: the NFA Box 28, Form 4 and background-check rules, the silencer NICS check, the nonresident restriction, and the "4473s with NFA Item" count.
