# Commercial protection notes (owner)

Honest limits: **nothing fully stops** a determined person with your EXE or source from copying ideas into an AI chat. You raise the cost and create legal + practical friction.

## Do this for paying customers
1. **Ship EXE only** (+ `version.txt` + `license.key` + optional `license.policy.json`). Do **not** give customers the source ZIP.
2. **Per-store license keys** via `tools/issue_license.py` (keep that script private).
3. Paid folder includes `license.policy.json`:
   ```json
   {"enforce": true}
   ```
4. Sell / customer builds may show first-run Terms. **Live store edition skips that page** and opens with defaults; `TERMS_OF_USE.md` still ships with the source/package.
5. Optional: set `min_version` on licenses when you need stores on a patched build.

## Technical controls (help, not magic)
| Control | Effect |
|---|---|
| PyInstaller EXE only | Most users never see Python source |
| License HMAC keys | Stops casual sharing of one key across unrelated stores if store-bound |
| `license.policy.json` enforce | Hard-blocks unlicensed paid builds |
| Obfuscation (Nuitka/PyArmor) later | Raises reverse-engineering cost; still bypassable |
| Don’t publish rule docs / issuer secret | Limits “paste into ChatGPT” completeness |

## Legal controls (important)
- Terms of Use + purchase agreement forbidding reverse engineering and AI cloning
- Copyright notices in the app and reports
- Register/consult counsel for your state if you sell widely

## What does *not* work well
- Hoping “local app” alone prevents copying
- Extremely aggressive DRM that locks out honest FFLs offline
- Shipping source “for convenience” to every buyer

## Recommended sales package
```
4473_Audit_Tool.exe
version.txt
license.key          (per store)
license.policy.json  ({"enforce": true})
TERMS_OF_USE.md
```
