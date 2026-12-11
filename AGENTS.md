# AGENTS.md — Permanent instructions for AI coding agents

You are working on the **PawnCo 4473 Audit Tool** (authoritative baseline: **v1.3.24**).

This is an existing Windows desktop application. Do not rebuild it from scratch. Maintain the current Python + Tkinter + local PDF parsing + PyInstaller architecture unless the owner explicitly approves an architectural change.

## Compliance-rule lock (highest priority)

**NEVER** change an existing compliance rule, error flag, error severity, exception, required field, pass/fail condition, or compliance interpretation without the owner's **specific written approval**.

This includes:

- Actual Error / Potential Error / Informational classifications
- Required fields and prohibited values
- Rule exceptions and form-specific requirements
- Adding, removing, upgrading, downgrading, or suppressing findings

If you believe a rule is wrong or produces false positives:

1. Existing rule
2. Existing behavior
3. Relevant source location
4. Why you believe it needs changing
5. Proposed behavior
6. Examples of how audit results would change

Then **stop** and wait for explicit approval before modifying that rule.

General approval to improve the app is **not** approval to change compliance rules.

### Explicit locked rule — Box 17

Any populated value in Box 17 (UPIN/AMD ID) must trigger an **Actual Error**.
A blank Box 17 passes that check.
Do not downgrade, remove, or modify this rule.

### Confirmed owner policy — blank Box 36 / watermark

Blank Box 36 always means cancelled / not a completed 4473, even when NICS still looks open/pending and there is no watermark.
An incomplete/cancelled watermark also means cancelled.
Do not treat these as completed transfers.

## Parsing versus compliance

Parsing improvements are permitted (field extraction, watermark filtering, firearm-row alignment, A&D row identity, duplicate extraction prevention, attachment association).

If a parsing/normalization change would change which findings are generated, document the difference and determine whether it alters a compliance rule. When uncertain, ask before implementing.

## Security — local compliance data only

All actual compliance records must remain local.

- Never transmit customer information, firearm transaction records, actual compliance PDFs, audit databases, or sensitive logs to external AI services.
- No cloud PDF parsing or external OCR.
- No uploading actual records to GitHub.
- No real customer records in test fixtures, documentation, source ZIPs, or commits.
- GitHub is for distributing application software updates only (`version.txt` + EXE).
- Keep actual compliance data outside the Cursor workspace.
- Use synthetic test fixtures for AI-assisted development.
- Real-document verification must run through local scripts that produce sanitized aggregate results.
- Do not read actual compliance PDFs or databases into AI context.
- Do not use unrestricted terminal commands that print sensitive document contents into AI context.
- `.gitignore` / `.cursorignore` help but are not a security boundary by themselves.

## After every development phase

1. Run relevant automated tests.
2. Record actual results (do not claim tests passed unless they ran).
3. Update `DEVELOPMENT_STATUS.md`.
4. Update relevant documentation.
5. Update `CHANGELOG.md`.
6. Record modified source files.
7. Identify unresolved issues and any changes affecting audit findings.
8. Preserve existing functionality.

## Documentation that must stay current

- `README.md`
- `USER_GUIDE.md`
- `CHANGELOG.md`
- `DEVELOPMENT_STATUS.md`
- `ARCHITECTURE.md`
- `AUDIT_RULES.md` (inventory only — not authorization to change rules)
- `KNOWN_ISSUES.md`
- `TESTING.md`
- `BUILD_AND_UPDATE.md`
- `DATA_SECURITY.md`
- `AGENTS.md` (this file)
- `.cursor/rules/` permanent project rules

## Releases

- Bump `VERSION` in `main_app.py` and `version.txt` together.
- Build with `build_exe.bat` on Windows Python 3.13 x64.
- Do not publish until the EXE is smoke-tested locally.
- Do not push to a remote repository without the owner's approval when the session instructions require approval.

## Baseline

Discard assumptions from later ChatGPT Work builds that are not present in this source tree. The files in this repository are authoritative.
