# BUILD_AND_UPDATE.md

## Windows development setup

1. Install **Python 3.13 x64** on the build PC only (`py -3.13`).
2. Clone/copy this source folder.
3. `py -3.13 -m pip install -r requirements.txt`
4. Run from source: `py -3.13 main_app.py`

Store computers do **not** need Python when using the EXE.

## Dependencies

From `requirements.txt`:

- pdfplumber
- pyspellchecker

Build additionally installs PyInstaller and pulls cryptography (preflight in `build_exe.bat`).

## Building from the source ZIP (owner workflow)

1. Extract the release ZIP on the Windows build PC.
2. Run `build_exe.bat`.
3. Smoke-test `dist\4473_Audit_Tool.exe` locally.
4. For **store updates**: copy EXE + matching `version.txt` into the GitHub distribution/update folder.
5. For **paid customer delivery**:  
   `py -3.13 tools\assemble_customer_package.py --store PF3 --exe dist\4473_Audit_Tool.exe`  
   See `SALES_AND_ROLLOUT.md`.

See `BUILD_FROM_ZIP.txt` in the ZIP root for the short checklist.

## Building the executable

Run `build_exe.bat` on the Windows build PC.

It:

1. Requires Python 3.13 64-bit
2. Creates a clean `.buildvenv`
3. Installs requirements + PyInstaller
4. Prefights tkinter/pdfplumber/cryptography
5. Builds onefile windowed `dist\4473_Audit_Tool.exe`

**Do not publish until you smoke-test the new EXE locally** (open sample PDFs, NICS paste, update dialog optional).

## Version management

Update **both**:

- `VERSION` in `main_app.py`
- `version.txt`

Mismatch breaks updater comparisons and support diagnostics.

## GitHub software releases (distribution repo)

Typical owner workflow (desktop `4473-audit-tool` update folder):

1. Build EXE on the build PC
2. Copy `4473_Audit_Tool.exe` into the GitHub distribution folder
3. Set `version.txt` to the new version
4. Commit and push **only** those distribution artifacts (never audit PDFs/results)

Updater URLs (`updater.py`):

- `https://raw.githubusercontent.com/chadmcquality/4473-audit-tool/main/version.txt`
- `https://raw.githubusercontent.com/chadmcquality/4473-audit-tool/main/4473_Audit_Tool.exe`

## Source repository vs distribution repository

- **Source development** may live in this project tree with full Python sources and docs.
- **Store updates** historically use a thin GitHub repo with EXE + `version.txt`.
- Do not push customer records to either remote.
- Do not push this cloud agent’s work to a remote without owner approval.

## Database backups / rollback

- Bulk project SQLite DBs: back up before major upgrades; cache keys are versioned (`1.3.24:`)
- Incoming checks DB: `%LOCALAPPDATA%\PawnCo\Incoming Firearm Checks\`
- HTML reports: `4473 Audit Tool Results\` next to the EXE
- Rollback: keep the previous EXE + matching `version.txt`; replace manually if updater fails

## Troubleshooting

| Problem | Action |
| --- | --- |
| Build fails on Python 3.14 | Use 3.13 x64 only |
| Missing cryptography rust binding | Clean `.buildvenv` and rebuild via `build_exe.bat` |
| Updater downloads old EXE | Version query params bust CDN cache; confirm both files pushed |
| Locked EXE on replace | Updater retries; see `%TEMP%\4473_update_last.log` |
| SmartScreen | Unsigned EXE — expected for internal builds |
