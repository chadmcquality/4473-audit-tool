# 4473 / A&D Compliance Audit Tool — Full Project Summary
**Version:** v1.2.0  
**Owner:** Chad McQuality — PawnCo (PF1 San Tan Valley, PF2 Goodyear, PF3 Cave Creek), AZ FFL  
**Type:** Offline Python/Tkinter desktop application, built to a Windows exe via PyInstaller  
**GitHub:** https://github.com/chadmcquality/4473-audit-tool  

---

## What The Tool Does

A fully offline ATF compliance audit tool for FFL pawn dealers. It parses Bravo-exported PDF forms, cross-references them against the A&D book, and produces an HTML compliance report flagging actual errors and potential issues. No data ever leaves the computer.

### Core Features
- **Bulk Form Check** — batch audits all 4473s in a folder against the A&D book, produces a full HTML compliance report
- **Single Form Check** — audits one form with physical verification steps (serial number, NICS, CWP, alien doc, Form 4)
- **Manual Counter Verify** — for handwritten forms: paste A&D release page text, verify serials, NICS, CWP
- **FFL Transfer Check** — loads A&D book, splits dealer-to-dealer FFL transfers from regular sales, runs serial verification on FFL entries
- **Audit Coverage Check** — upload an A&D export, checks shared OneDrive folder for a completed audit covering that date range
- **NICS Paste Verification** — paste any Bravo NICS result format, verifies NTN, status, Brady date, expiration
- **Settings** (password: ai4473) — toggle CWP/serial/NICS checks, set store name, set shared audit folder path
- **Auto-updater** — checks GitHub for newer version.txt on startup, downloads and replaces exe automatically
- **Report Incorrect Rule** — employees can flag false errors in the HTML report with a note, export as JSON to send for rule fixes

---

## File Structure

```
4473_audit/
├── main_app.py                  # Main Tkinter application, all UI windows
├── updater.py                   # Auto-update via GitHub raw files
├── build_exe.bat                # PyInstaller build script
├── icon.ico                     # ATF hat meme icon
├── version.txt                  # Current version (e.g. v1.2.0) — also pushed to GitHub
├── config/
│   ├── rules_config.json        # Audit rule configuration (valid IDs, thresholds etc.)
│   ├── us_cities.json           # 18,720 US cities for spell check whitelist
│   ├── us_counties.json         # 3,610 US counties for spell check whitelist
│   └── settings_manager.py     # Password-protected settings save/load (password: ai4473)
└── parsers/
    ├── form4473_parser.py       # ATF Form 4473 PDF parser (English + Spanish)
    ├── audit_engine.py          # Compliance rule engine — all checks live here
    ├── batch_filter.py          # File classifier, version selection, A&D detection
    ├── batch_summary.py         # A&D matching, 3310 detection, summary stats
    ├── report_generator.py      # HTML report builder
    ├── ad_book_parser.py        # Bravo A&D book PDF parser
    ├── form4_parser.py          # ATF Form 4 (NFA 5320.4) parser
    ├── form3310_parser.py       # ATF Form 3310.4 multiple handgun sale parser
    ├── nics_parser.py           # NICS paste parser (5 Bravo formats)
    ├── spell_check.py           # City/county spell check whitelist
    └── audit_log.py             # Shared folder audit completion log writer/reader
```

---

## How To Build The Exe

```
cd "C:\Users\chadm\OneDrive\Desktop\4473 folder pc update\4473_audit"
type main_app.py | findstr VERSION    # confirm version number
build_exe.bat
# Output: dist\4473_Audit_Tool.exe
```

Requires Python + PyInstaller + all dependencies installed on Chad's PC.

---

## How To Deploy To Stores

**Initial deploy (one time per computer):**
1. Upload `4473_Audit_Tool.exe` to Google Drive shared folder
2. Store employee downloads and places it anywhere on their PC
3. Double-click to run — no install needed

**After initial deploy — auto-update handles everything:**
1. Build new exe on Chad's PC
2. Drop `4473_Audit_Tool.exe` into the `4473 repo` folder on desktop
3. Change `version.txt` to new version number (e.g. `v1.3.0`)
4. Open GitHub Desktop → commit → push
5. Every store computer shows green update banner next time app opens
6. Employee clicks banner → downloads → relaunches automatically

---

## Auto-Update System

- **GitHub repo:** `github.com/chadmcquality/4473-audit-tool`
- **How it works:** On startup, app fetches `version.txt` from GitHub raw URL, compares to VERSION constant in exe. If GitHub has higher version, shows green banner.
- **Download source:** Fetches `4473_Audit_Tool.exe` directly from GitHub raw URL
- **Replace mechanism:** Downloads to temp file, writes a Windows batch script that waits for app to exit, copies new exe over old one, relaunches, deletes temp files
- **Store computers need:** Internet access on startup only. Audit itself is fully offline.
- **Two files in GitHub repo:** `4473_Audit_Tool.exe` and `version.txt` — that's all

---

## Shared OneDrive Folder Setup

Used for Audit Coverage Check feature only.

**Structure:**
```
OneDrive\4473 Audit Logs\
    PF1\    ← PF1 audit completion logs
    PF2\    ← PF2 audit completion logs
    PF3\    ← PF3 audit completion logs
```

**Each store computer (one-time setup):**
1. Open shared folder link from email
2. Click "Add shortcut to OneDrive"
3. Open app → Settings → Store Name = PF1/PF2/PF3
4. Shared Audit Folder = path to their store's subfolder

**What gets written:** After every bulk audit, a small JSON file is saved:
```json
{
  "store": "PF2",
  "completed": "2026-09-22 14:30:00",
  "operator": "",
  "ad_date_range": "08/01/2026 - 09/09/2026",
  "forms_processed": 225,
  "good_count": 210,
  "error_count": 5,
  "missing_ad": 4
}
```

**Coverage Check:** Employee uploads an A&D export → tool reads its date range → searches shared folder for a matching audit log → shows covered ✓ or not covered ✗.

---

## Report Output Folders

Stored locally next to the exe on each computer:
```
4473 Audit Tool Results\
    Single Reports\    ← HTML reports from Single Form Check
    Bulk Reports\      ← HTML reports from Bulk Form Check
```

"View Past Audit Reports" button opens the `4473 Audit Tool Results` folder. This is SEPARATE from the OneDrive shared folder — these are the full HTML reports, not the coverage logs.

---

## Compliance Rules The Tool Checks

### A&D Book Cross-Reference
- Serial number match between 4473 and A&D disposition entry
- Transfer date (Box 36) match to A&D disposition date
- Buyer name match between 4473 and A&D (3-stage: token-set, letter-sorted, initial-match)
- Buyer address match (normalizes punctuation and hyphen-spacing)
- A&D entries with no matching 4473 flagged as missing
- Dealer dispositions automatically excluded from missing count
- Same serial sold twice (return/resale) — one-to-one matching by closest date

### 4473 Date Checks
- Box 23 (certification), 27a (NICS transmitted), 36 (transfer) must all match for same-day proceed
- Section D: if Box 31 (recertification) matches Box 36, different-day transfer is valid — no error
- Cancelled forms: if Box 27a is blank (NICS never run), no date mismatch error
- Box 36 blank = not transferred = excluded from A&D matching

### NICS / Background Check
- NTN must be present for proceed transactions
- NTN containing a space = actual error
- NTN from 4473 text (Box 27) rejected in paste check — must come from NICS website
- Brady date calculation: 3 business days (Mon-Sat, Sunday excluded) after created date
- "Open" status = Brady date passed = transfer allowed
- NICS expiration check: Box 36 transfer date must be within 30-day window
- All 5 Bravo NICS copy formats supported

### Buyer Verification
- Age 21 required for handgun or Other Firearm (Box 24)
- USA Passport requires Box 26b supplemental address document
- ID state mismatch from residence state requires Box 26b
- Middle name single letter requires "IO" (Initial Only) notation — actual error
- Non-US citizenship (Box 19) requires alien/admission number check

### NFA Items
- SBR, SBS, AOW, Short Barrel Rifle/Shotgun = require Box 28 checked AND Form 4
- Silencer/Suppressor = normal NICS background check only (no Form 4 required)
- Form 4 verification: auto-verified if readable PDF attached; two-step manual if not

### ATF Form 3310.4 (Multiple Handgun Sale)
- 2+ handguns same buyer within 5 consecutive business days (Mon-Sat, Sunday excluded)
- Pawn redemptions excluded (Box 7 checked)
- Per-firearm type counting — rifles/long guns excluded from handgun count
- Duplicate transactions deduplicated before counting
- 3310 PDFs auto-detected and matched to flagged transactions by serial
- Report shows ✓ found / ✗ missing status with open buttons

### Form Version Selection
- Multiple versions of same transaction: always prefers form with Box 36 filled
- Tiebreaker when both have Box 36: uses 4-digit HHMM from Bravo filename (1057 > 1052)
- Superseded forms listed in Audit File Manifest

### Other Checks
- Pawn redemption detection (3-signal: X before label, X after label, line number recorded)
- CWP/permit expiration check
- UPIN populated = actual error
- Non-AZ handgun purchase = actual error
- County/country confusion flagged
- Spell check on city and place of birth fields (18,720 cities + 3,610 counties whitelisted)
- Duplicate NTN across different transactions flagged (same txn + same serial = exempt)

---

## File Classification (batch_filter.py)

Fast filename-first classifier — no PDF opening for known Bravo patterns:
- `_E4473` in filename → 4473
- `FORM53204`, `FORM5320` in filename → Form 4 (NOT bare "5320" — causes false matches on transaction numbers containing those digits)
- `3310` in filename → 3310 report
- `A & D BOOK`, `ATF A & D`, `ACQUISITION` etc. in content → A&D book
- Unknown filename → content check (open PDF, look for markers)

**Single mode:** Full content check on all files. Any unclassified PDF treated as 4473 (user explicitly chose it). 4473 checked BEFORE A&D to prevent false A&D matches (4473 contains Serial Number, Manufacturer, Caliber, Importer which would score ≥3 in A&D content check).

**Bulk mode:** Fast filename classifier first, content check only for unrecognized filenames.

---

## Supported PDF Formats

### 4473 Forms
- Standard Bravo e4473 export (English) — all fields
- Spanish 4473 — all fields including Box 26a ID type, Box 31 recertification
- Handwritten/scanned forms — flagged as unreadable, placed in collapsed section

### A&D Books
- Bravo A&D book export (header: "ATF A & D Book")
- Multiple A&D books per audit (merged into one record pool)
- Custom-named files detected by content ("Acquisition and Disposition", "A & D Book" etc.)
- Common user names detected by filename: "AD 07", "AD ALL", "GUN BOOK", "BOUND BOOK" etc.

### Other
- ATF Form 4 (5320.4) NFA transfer — parsed for serial, transferee name
- ATF Form 3310.4 Multiple Handgun Sale — parsed for serials, transferee, FFL
- NICS paste (5 formats): Search Request Details card, compact multi-line, table row, Transaction Information (Delayed), column-headers-then-values

---

## HTML Report Sections

1. **Summary card** — total counts (good/errors/potential/not transferred/outside range)
2. **ATF Form 3310.4 section** — missing shown prominently, confirmed collapsed to one green line
3. **Per-Form Detail** — sorted: actual errors with no handwritten alternate first, then errors with handwritten, then potential, then good. Each form has Open PDF and Open A&D buttons. A&D button links to exact page number.
4. **Handwritten section** — compact collapsed bar, separate from main detail
5. **NFA / Form 4 section** — unmatched Form 4s listed
6. **Audit File Manifest** — every selected file and its outcome (audited/superseded/unrecognized)
7. **Serial search bar** — searches by serial number, transaction number, or filename
8. **Report Incorrect Rule flags** — yellow 🚩 button on each finding, exports JSON with rule code + note (NO PII — no names, IDs, addresses, SSNs)
9. **Verification section** (Single mode) — serial check results, NICS paste results, CWP check, Form 4 verify, alien doc

---

## Settings (password: ai4473)

Stored in `settings.json` next to exe. Toggles:
- CWP verification step (on/off)
- Serial number verification (on/off)  
- NICS paste check (on/off)
- Store name (PF1/PF2/PF3)
- Shared audit folder path (OneDrive path)

---

## Known Limitations / Notes
- Auto-update requires internet on startup. If offline, silently skips — app opens normally.
- Shared folder coverage logs require OneDrive "Add shortcut to My files" on each computer (one-time).
- FFL transfer detection looks for FFL number pattern in A&D disposition name field. Entries with name+address are flagged as needing 4473 instead.
- Spanish 4473 support: all major fields parse correctly. Some edge cases on multi-firearm Spanish forms may need testing.
- Version number lives in two places: `VERSION` constant in `main_app.py` AND `version.txt` in the GitHub repo. Both must be updated on each release.
