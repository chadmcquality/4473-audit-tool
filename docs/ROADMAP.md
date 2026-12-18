# Development roadmap (Cursor migration)

Owner backlog / recommended order. Guidance only — not a claim items are finished in v1.3.24/25. Live status: `DEVELOPMENT_STATUS.md`.

Compliance-rule lock and Box 17 Actual Error remain mandatory for every change.

## Recommended order

1. Baseline + lock rules — **done** for docs/baseline; keep protecting rules.
2. Verify prior parser corrections (A&D dupes, voids, watermark, 30-gun, names/addresses, versions, attachments, unmatched reasons, overlapping A&D).
3. Gun Book Audit Beta — **Phase 1–2 started in v1.3.28** (saved workspaces + A&D import). Phase 3+ incremental docs / reconcile / finalize still outstanding.
4. Reconciliation + full file manifest + attachment classification — **partial (v1.3.39–40 purge/manifest/attachments)**; overlapping A&D + Gun Book reconcile still open.
5. Persistent reviews / backups / migrations — **not started**.
6. Performance (configurable bulk workers v1.3.39) + updater diagnostics — **partial**; Windows timing still needed.
7. Real-document Windows verification + full-year sanitized run — **outstanding**.
8. Build/release EXE + sales package — **source ZIP + `SALES_AND_ROLLOUT.md` / assemble script ready (v1.3.40)**; compliance disclaimer (v1.3.44) + sell settings Phase 1 (v1.3.45, see `docs/SELL_SETUP_ROADMAP.md`) + first-run window resizable/scrollable (v1.3.47); Windows EXE still built on your PC, then publish EXE+`version.txt`.

## Confirmed owner policies (post-baseline)

- **Blank Box 36 ⇒ cancelled / not completed**, even if NICS still looks open/pending and there is no watermark. Watermark alone also ⇒ cancelled.
- **Electronic Box 6 count mismatch** is not an Actual Error (Bravo auto-fills Box 6); Potential Error / extraction diagnostic only.
- **Box 17 populated** remains Actual Error.
- **Box 29** still requires business-state **and** CWP / Concealed Weapons Permit wording.

## GitHub layout note

`chadmcquality/4473-audit-tool` **main** historically holds store-update artifacts only (`4473_Audit_Tool.exe` + `version.txt`).

Source lives on feature/source branches. Cloud agent push was blocked (GitHub auth declined). Push from your PC when ready. Do **not** bump published `version.txt` on main until a matching Windows EXE is uploaded.
