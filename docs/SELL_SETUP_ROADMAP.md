# Sell-setup roadmap

Phased plan to make customer (sell) installs configurable without changing locked compliance rules.

## Phase 1 — Settings foundation (v1.3.45) ← current

- New settings defaults: `ntn_verify_enabled`, `prc_verify_enabled`, `cwp_transfers_allowed`, `product_mode`, release-pack flags, `session_disclaimer_mode`.
- `parsers/sell_setup.py`: tips, sell-mode detection, CWP policy normalize, setup gaps / blocking gaps, basic-check helper.
- Settings UI: (i) tips, verification toggles, CWP Yes/No, release pack, product mode, disclaimer mode; save validation for sell mode.
- Settings sync: sell keys added to `SYNCABLE_KEYS` (never FFL / passwords / license / PC paths).
- Single Form: gates NTN paste with `ntn_verify_enabled`; physical / PRC pack with `prc_verify_enabled`.
- Landing: **MUST COMPLETE SETUP** banner only when `product_mode=sell` and gaps remain.
- Docs + tests; no compliance-flag severity changes.

## Phase 2 — Session disclaimer dialogs

- Honor `session_disclaimer_mode` (`off` / `once` / `every_session`) with a lightweight acknowledgment dialog.
- Persist “once” acknowledgment locally (no network).
- Keep wording aligned with `TERMS_OF_USE.md` / About disclaimer.

## Phase 3 — Release-policy UX

- When `release_policy_enabled`, surface proceed / CWP / Form4 allow flags in Single Form helper copy (advisory only).
- Optional soft warnings when a form path is outside the store’s recorded policy — **must not** invent new Actual/Potential Error codes without owner approval.

## Phase 4 — Sell packaging defaults

- Customer assemble script / license kit can ship `product_mode=sell` and required CWP policy.
- First-run wizard may pre-prompt CWP Yes/No + disclaimer mode for sell builds.
- README / CUSTOMER_README checklist for “complete setup before first transfer day.”

## Phase 5 — Support / ops

- Support tab shows sell-setup gap summary for remote help.
- Shared profile publish includes sell keys (already syncable in Phase 1).
- Windows smoke: Settings save validation, landing banner, Single Form verify gates.

## Non-goals (all phases unless owner approves)

- Changing existing compliance finding codes, severities, exceptions, or Box 17 behavior.
- Cloud OCR / transmitting compliance PDFs.
- Syncing FFL, EIN, passwords, or license keys via settings profiles.
