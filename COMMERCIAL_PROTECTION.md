# Commercial Protection — 4473 / A&D Audit Tool

**Version:** 1.3.37

This document describes commercial-use expectations for the 4473 / A&D Audit
Tool. It complements `TERMS_OF_USE.md` and does **not** change ATF / state
compliance rules enforced by the auditor.

## Authorized use

- Licensed use is limited to the store / seats described in the license key
  claims when enforcement is enabled.
- Operators may run local audits, incoming checks, coverage reports, and other
  features included in their license.
- HMAC license keys (`4473L1.…`) are issued with `tools/issue_license.py` using
  a signing secret that must not be published.

## Prohibited without written permission

- Redistributing the executable, source tree, or license issuer to third
  parties as a competing product
- Sharing production signing secrets or generating keys for unauthorized stores
- Removing, bypassing, or patching out setup / license gates while representing
  the build as an official licensed copy
- Stripping copyright, Terms, or commercial-protection notices
- Hosting the tool as a multi-tenant SaaS that processes customer 4473 data
  without a separate written agreement

## Enforcement controls (v1.3.37)

| Control | Purpose |
| --- | --- |
| `license_manager.py` | Issue / parse / evaluate HMAC licenses; `needs_setup` |
| `license.policy.json` | Site policy: enforce, required setup fields, grace days |
| `setup_wizard.py` | First-run store, state, shared folder, license, Terms |
| Settings `license_key` / `license_enforced` | Operator-visible license controls |
| AuditApp startup gates | Block landing when setup/license fails under policy |

Copy `license.policy.json.example` to `license.policy.json` next to the app.
Keep `enforce` false for soft rollout; set true (or Settings → license
enforced) when keys are required.

## Compliance rules are not weakened

Commercial packaging, licensing, and Beta labeling must never relax Form 4473 /
A&D matching, NICS, identity, or other compliance checks. License failures may
block **access** to the tool; they must not silently skip audit findings.
