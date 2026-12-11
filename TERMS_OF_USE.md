# Terms of Use — 4473 / A&D Audit Tool

**Version:** 1.3.37  
**Last updated:** 2026-03-11

These Terms of Use (“Terms”) govern your use of the 4473 / A&D Audit Tool
(“Software”) provided for local desktop use by licensed firearms dealers and
their authorized staff.

By completing first-run setup, checking **I accept the Terms of Use**, or
continuing to use the Software, you agree to these Terms.

## 1. Local compliance aid only

The Software is a **local compliance aid**. It helps operators compare ATF
Form 4473 packets to A&D book exports and related checks. It does **not**:

- Approve or deny a firearm transfer
- Replace NICS / state POC background checks
- Replace identity inspection or in-person judgment
- Provide legal advice
- Guarantee ATF, state, or local compliance

You remain solely responsible for all regulated decisions and recordkeeping.

## 2. License and commercial use

Use of the Software requires a valid license when license enforcement is
enabled by your organization or by `license.policy.json`. Licenses are
non-transferable except as expressly permitted in writing by the licensor.
You may not reverse engineer, bypass, or disable license or setup controls
except to the extent such restriction is prohibited by law.

See `COMMERCIAL_PROTECTION.md` for commercial-use and redistribution limits.

## 3. Data and privacy

Customer / buyer personally identifiable information from Forms 4473 must stay
on the local machine unless you intentionally configure a Shared Audit Folder.
The optional activity ledger writes **PII-free** operational events only
(store, computer, initials, serials, make/model, txn, pass/fail, timestamps).
See `DATA_SECURITY.md`.

## 4. Shared Audit Folder

If you configure a Google Drive or network Shared Audit Folder, you are
responsible for access control on that folder. Do not place full 4473 PDFs or
buyer PII into the shared activity ledger path.

## 5. Gun Book Audit — Beta

**Gun Book Audit — Beta** is a separate, incomplete workspace feature. It is
**not** Standard Bulk Form Check and must not be treated as a finished full
compliance audit workflow. Prefer Standard Bulk Form Check for full audits
until Beta phases are complete.

## 6. No warranty

THE SOFTWARE IS PROVIDED “AS IS” WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE, AND
NON-INFRINGEMENT. The authors are not liable for missed findings, false
matches, data loss, regulatory penalties, or transfer decisions made with or
without the Software.

## 7. Acceptance records

First-run setup stores `terms_accepted` and a timestamp in local settings so
your organization can confirm operators acknowledged these Terms.
