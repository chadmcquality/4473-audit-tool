# Sales & rollout checklist (owner)

Use this when packaging the tool for a paying store. **Ship EXE only** — never the source ZIP.

## What the customer gets

```
4473_Audit_Tool.exe
version.txt                 (same version as the EXE)
license.key                 (per-store key from tools/issue_license.py)
license.policy.json         ({"enforce": true})
TERMS_OF_USE.md
CUSTOMER_README.txt         (optional short install notes)
```

Do **not** include: Python source, `tools/issue_license.py`, signing secrets, real 4473/A&D PDFs, or audit databases.

## Owner steps (each release)

1. Build on Windows Python 3.13 x64: `build_exe.bat`
2. Smoke-test `dist\4473_Audit_Tool.exe` (Single Form, Bulk sample, Settings, license)
3. Bump / confirm `version.txt` matches `VERSION` in `main_app.py`
4. Issue store key:
   ```
   py -3.13 tools/issue_license.py --store PF3 --out packaging\out\PF3\license.key
   ```
5. Assemble folder with `py -3.13 tools/assemble_customer_package.py --store PF3 --exe dist\4473_Audit_Tool.exe`
6. Publish **distribution** GitHub/update folder: EXE + `version.txt` only (updater)
7. Deliver the full customer folder privately (Drive / USB / email) with their `license.key`

## First-run at the store

Live store edition (v1.3.46+): launch opens the home screen with factory defaults. There is no first-run Terms page.

1. Copy folder to the store PC (not Desktop temp — use a permanent path)
2. Launch EXE
3. Settings → set store name, state, and Shared Audit Folder if needed
4. Settings → **Test this PC** for bulk worker count (Single Form stays at 1)
5. Run one Single Form + one small Bulk smoke audit with synthetic/local samples

## License notes

- Keys are store-bound HMAC strings (`4473LIC1.…`)
- Paid builds ship `license.policy.json` with `"enforce": true`
- Source/dev runs do not hard-lock unless `4473_REQUIRE_LICENSE=1` or enforce is on
- Optional `--min-version` on issue forces stores onto a patched build

## After sale support

- Updates: bump EXE + `version.txt` on the distribution channel; store apps prompt to update
- Do not ask stores to paste real 4473 text into chat / AI tools
- For noisy bulk dumps: use Eligibility / Purge section in the HTML report + file manifest

## Related docs

- `COMMERCIAL_PROTECTION.md` — anti-copy practical limits
- `TERMS_OF_USE.md` — customer terms (no reverse engineer / AI clone)
- `BUILD_AND_UPDATE.md` — Windows build
- `DATA_SECURITY.md` — local-only compliance data
