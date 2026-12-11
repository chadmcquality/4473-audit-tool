# Data Security

4473 Audit Tool is designed to keep firearm-transfer paperwork on the local
machine. Network use is limited to optional version checks and whatever path
you configure as the Shared Audit Folder (Google Drive / network share).

## Shared activity ledger (v1.3.36)

When a Shared Audit Folder is set, completed incoming checks, outgoing
verifications, bulk audits, and FFL verifications may write small JSON
activity events into that folder for daily / range coverage.

Those events are **PII-free**. They may include:

- store name / computer name / employee initials
- firearm serials, make, model
- transaction numbers
- pass / fail (match) flags and timestamps

They must **not** include buyer name, address, date of birth, SSN, UPIN, or
government ID numbers. Write failures are ignored so a missing or offline
shared folder never blocks the operator workflow.

## Local data

Full 4473 / A&D parse results, audit reports, and incoming-check SQLite logs
remain local under the app / `%LOCALAPPDATA%\PawnCo` paths used by the
desktop build.
