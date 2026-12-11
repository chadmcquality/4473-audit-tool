# Deploying 4473_Audit_Tool to multiple computers

## Step 1 — Build the .exe (do this ONCE, on any one Windows computer with Python installed)

1. Make sure Python 3.10+ is installed on that one computer.
2. Open Command Prompt, `cd` into the `4473_audit` folder (where `main_app.py` lives).
3. Double-click `build_exe.bat`, or run it from Command Prompt:
   ```
   build_exe.bat
   ```
4. Wait for it to finish (a minute or two). It will print:
   ```
   Done. Your standalone app is at: dist\4473_Audit_Tool.exe
   ```
5. That single file -- `dist\4473_Audit_Tool.exe` -- is everything. It has
   Python and every dependency baked in.

## Step 2 — Deploy to PF1 / PF2 / PF3

1. Copy `4473_Audit_Tool.exe` to each store's computer (USB drive, shared
   network folder, email, however's easiest).
2. Put it anywhere you like on that computer -- Desktop is fine.
3. Double-click it to run. No installation step, no Python needed on
   those machines at all.

## How updates work going forward

When we make a fix or add a feature to the tool:
1. I update the source files and hand them back to you.
2. You re-run `build_exe.bat` on your one build computer.
3. You copy the new `4473_Audit_Tool.exe` to each store, replacing the old
   one (same filename, just overwrite it).

Each store's `reports/` folder (saved next to the .exe) is untouched by
this -- it's a separate folder, not inside the .exe file, so past audit
reports are never lost when you swap in a new version.

## Notes

- Each store should have its own copy of the .exe and run its own audits
  independently against its own A&D book/4473s -- that's already how the
  tool is meant to work.
- First launch on a fresh Windows computer may trigger a brief Windows
  Defender / SmartScreen warning ("Windows protected your PC") since the
  .exe isn't digitally signed. Click "More info" -> "Run anyway". This is
  normal for any unsigned executable and doesn't mean anything is wrong
  with the file.
- The .exe is fully self-contained and offline -- no network calls, no
  data leaves the machine it's run on, same as the original tool.
