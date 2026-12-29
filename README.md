# PawnCo 4473 Audit Tool

**Version:** 1.3.50  
**Type:** Local Windows compliance review tool (Python / Tkinter / PyInstaller)

Fully offline ATF Form 4473 and A&D book audit helper for PawnCo FFLs. It parses Bravo-exported PDFs on the local computer, cross-checks them against the A&D book, and produces an HTML report of Actual Errors, Potential Errors, and informational findings.

It does **not** certify that a transaction or audit is compliant merely because documents were imported or automated checks completed. Manual review of flagged items and original PDFs remains required.

## Local-only architecture

- All compliance PDFs, audit databases, and review notes stay on the local machine.
- No cloud PDF parsing and no external OCR.
- The only network use is the optional GitHub software updater (`version.txt` + EXE). Audit/customer data is never uploaded.

## Feature overview

- Single Form Check with physical verification helpers
- Standard Bulk Audit with duplicate-version selection and A&D reconciliation
- NFA Transfer Reconciliation in Bulk Check (separate workflow)
- Pre-Submit Check (buyer/ID fields before completion)
- A&D book import and multi-book merge
- Supporting document imports (Form 4 / 3310)
- HTML audit reports with serial search and local review decisions/notes
- Save / Pause, Finish Audit Now (partial report), and saved-project recovery
- Parallel PDF workers and local parser cache
- GitHub-based EXE updater for store computers

See `USER_GUIDE.md` for full usage. Distinguish implemented vs planned features there and in `DEVELOPMENT_STATUS.md`.

## Setup (development)

1. Install Python 3.11+ (Windows EXE builds require **Python 3.13 x64** via `build_exe.bat`).
2. `pip install -r requirements.txt`
3. Run: `python main_app.py` (needs Tkinter)

## Basic usage

1. Select A&D book PDF(s) and 4473 / supporting PDFs.
2. Run Single or Bulk audit.
3. Review the HTML report locally. Use Needs Correction / Corrected / Not an Error and notes as needed.
4. Keep original PDFs available for Open PDF / Open A&D links and re-runs.

## Technology stack

| Layer | Technology |
| --- | --- |
| UI | Tkinter (`main_app.py`) |
| PDF parsing | pdfplumber |
| Rules config | `config/rules_config.json` |
| Spell whitelist | pyspellchecker + city/county JSON |
| Packaging | PyInstaller one-file EXE |
| Recovery cache | Local SQLite project DB |
| Updates | GitHub raw `version.txt` + EXE |

## Documentation

| Doc | Purpose |
| --- | --- |
| [USER_GUIDE.md](USER_GUIDE.md) | End-user feature instructions |
| [ARCHITECTURE.md](ARCHITECTURE.md) | Structure and workflows |
| [AUDIT_RULES.md](AUDIT_RULES.md) | Inventory of existing compliance rules (locked) |
| [DEVELOPMENT_STATUS.md](DEVELOPMENT_STATUS.md) | Master checklist |
| [KNOWN_ISSUES.md](KNOWN_ISSUES.md) | Issue register |
| [TESTING.md](TESTING.md) | Automated and local verification |
| [BUILD_AND_UPDATE.md](BUILD_AND_UPDATE.md) | EXE build and updater |
| [SALES_AND_ROLLOUT.md](SALES_AND_ROLLOUT.md) | Paid customer package + license rollout |
| [DATA_SECURITY.md](DATA_SECURITY.md) | Local-data security requirements |
| [CHANGELOG.md](CHANGELOG.md) | Consolidated release history |
| [AGENTS.md](AGENTS.md) | Instructions for AI coding agents |
| [docs/ROADMAP.md](docs/ROADMAP.md) | Phased Cursor migration checklist |
| [docs/history/](docs/history/) | Archived per-release notes |

## Critical development constraints

1. **Compliance rules are locked** unless the owner explicitly approves a specific rule change. See `AGENTS.md` and `.cursor/rules/`.
2. **Box 17 populated = Actual Error** (blank passes). Do not modify.
3. Parsing improvements are allowed; do not silently change pass/fail conditions.
4. Never commit real customer/compliance PDFs or audit databases.

## Related notes

Older high-level summary (partially outdated vs 1.3.24): `PROJECT_SUMMARY.md`  
Legacy deployment notes: `DEPLOYMENT.md` (superseded in detail by `BUILD_AND_UPDATE.md`)

## NFA Transfer Reconciliation

NFA Transfer Reconciliation helps staff compare NFA items in the A&D book with the transfer paperwork on file. ATF's October 9, 2026 guidance says ATF will not enforce prior approval and registration for silencers, short-barreled rifles, short-barreled shotguns and any other weapons. Machine guns and destructive devices remain fully subject to the NFA. GCA requirements (Form 4473 and a NICS check unless exempt, such as a qualifying Arizona permit on the Brady chart) and state-law requirements, including A.R.S. 13-3101, still apply. These references explain the purpose of the feature. The reconciliation workflow itself does not raise compliance flags. See `AUDIT_RULES.md` for the approved v1.3.49 rule changes.

- [ATF Update to NFA Transfer Guidance](https://www.atf.gov/firearms/update-to-nfa-transfer-guidance)
- [ATF Brady Permit Chart](https://www.atf.gov/rules-and-regulations/laws-alcohol-tobacco-firearms-and-explosives/gun-control-act/brady-law/brady-permit-chart)
- [Arizona Revised Statutes 13-3101](https://www.azleg.gov/ars/13/03101.htm)

See `USER_GUIDE.md` for usage and `DEVELOPMENT_STATUS.md` for limitations.

## ATF type codes (v1.3.50)

NFA reconciliation recognizes ATF two-letter type codes when they are the whole type field: SI (silencer), SR (SBR), SS (SBS), AW (AOW), MG (machine gun) and DD (destructive device). MG and DD previously went to manual review. With owner approval, the same codes also trigger the normal 4473 checks for those types: the NFA Box 28, Form 4 and background-check rules, the silencer NICS check, the nonresident restriction, and the "4473s with NFA Item" count.
