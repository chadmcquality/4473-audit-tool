# DATA_SECURITY.md

## Principle

Actual compliance records (4473s, A&D books, Form 4/3310 PDFs, audit HTML with customer data, SQLite project caches containing parsed forms, incoming-check databases, diagnostic logs that embed filenames/paths to real records) **must remain local**.

## Sensitive locations (typical Windows)

| Location | Contents |
| --- | --- |
| Next to EXE: `4473 Audit Tool Results\` | HTML audit reports |
| `%LOCALAPPDATA%\PawnCo\Audit Diagnostics\` | Stage logs |
| `%LOCALAPPDATA%\PawnCo\Incoming Firearm Checks\` | Incoming check SQLite |
| Bulk project `.sqlite3` / project DB paths | Parsed form cache (pickled objects) |
| `settings.json` next to EXE | Store name, shared folder path, toggles |
| Shared Google Drive / network audit folder | PII-free activity events + legacy coverage JSON (serials/txn/store/PC; no customer PII) |
| `%TEMP%\4473_update_last.log` | Updater diagnostics (should not contain form field data) |

## Allowed network use

- GitHub raw fetch of public `version.txt` and application EXE only
- No upload of audit/customer/firearm data

## Forbidden

- Cloud PDF parsing / external OCR
- Committing real PDFs, audit result exports, or databases to GitHub
- Pasting real form field contents into AI chats
- Including real records in source ZIPs shared for development

## Development controls

- `.gitignore` excludes PDFs, EXE, sqlite, audit result folders, zips
- `.cursorignore` excludes the same class of files from AI context where supported
- Synthetic fixtures only under `fixtures/synthetic/`
- Real-document verification scripts should emit sanitized aggregates (counts by rule id/scenario)

Ignore files are helpers, not a security boundary. Agents and humans must still refuse to dump sensitive document text into chat or commits.

## This handoff session

Real attachments provided for triage were moved to an agent-local sensitive folder outside the project commit set and were **not** read into AI context as PDF page text. Sanitized aggregate statistics only were used from the full-year results export.
