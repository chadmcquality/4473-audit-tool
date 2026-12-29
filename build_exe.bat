@echo off
setlocal EnableExtensions
cd /d "%~dp0"

echo ============================================================
echo 4473 Audit Tool - CLEAN Windows build
echo Required build runtime: Python 3.13 64-bit
echo Store computers do NOT need Python installed.
echo ============================================================
echo.

REM Force Python 3.13. Do not silently build with 3.14/current Python.
py -3.13 -c "import sys,struct; assert sys.version_info[:2] == (3,13); assert struct.calcsize('P')*8 == 64; print('Using:', sys.version)" >nul 2>&1
if errorlevel 1 (
  echo ERROR: Python 3.13 64-bit was not found.
  echo Install Python 3.13 x64 on THIS BUILD COMPUTER, then run this file again.
  echo Do NOT install Python on store computers.
  pause
  exit /b 1
)

REM Always build in an isolated environment so another Python install cannot contaminate the EXE.
if exist ".buildvenv" rmdir /s /q ".buildvenv"
if exist "build" rmdir /s /q "build"
if exist "dist" rmdir /s /q "dist"
if exist "4473_Audit_Tool.spec" del /q "4473_Audit_Tool.spec"

py -3.13 -m venv .buildvenv
if errorlevel 1 goto :fail
call .buildvenv\Scripts\activate.bat
python -m pip install --upgrade pip setuptools wheel
if errorlevel 1 goto :fail
python -m pip install -r requirements.txt pyinstaller
if errorlevel 1 goto :fail

REM Confirm the packages that have caused incomplete one-file builds can import before packaging.
python -c "import tkinter, pdfplumber, pdfminer, cryptography; from cryptography.hazmat.bindings import _rust; print('Dependency preflight OK')"
if errorlevel 1 goto :fail

IF EXIST "icon.ico" (
  SET ICON_FLAG=--icon "icon.ico"
) ELSE (
  SET ICON_FLAG=
)

REM --collect-all cryptography is intentional: cryptography contains compiled Rust bindings.
REM Explicit PDF package collection prevents hidden/runtime imports from being omitted.
pyinstaller --clean --noconfirm --onefile --windowed ^
  --name "4473_Audit_Tool" ^
  %ICON_FLAG% ^
  --add-data "config;config" ^
  --paths "parsers" ^
  --collect-data spellchecker ^
  --collect-all cryptography ^
  --collect-all pdfminer ^
  --collect-all pdfplumber ^
  --hidden-import ad_book_parser ^
  --hidden-import form4473_parser ^
  --hidden-import audit_engine ^
  --hidden-import batch_summary ^
  --hidden-import report_generator ^
  --hidden-import batch_filter ^
  --hidden-import audit_recovery ^
  --hidden-import form4_parser ^
  --hidden-import form3310_parser ^
  --hidden-import spell_check ^
  --hidden-import nics_parser ^
  --hidden-import pre_submit ^
  --hidden-import audit_log ^
  --hidden-import settings_manager ^
  --hidden-import incoming_check ^
  --hidden-import updater ^
  --hidden-import gunbook_beta ^
  --hidden-import gunbook_beta_ui ^
  --hidden-import worker_tuning ^
  --hidden-import eligibility ^
  --hidden-import serial_hints ^
  --hidden-import activity_ledger ^
  --hidden-import activity_coverage_ui ^
  --hidden-import audit_debug_export ^
  --hidden-import license_manager ^
  --hidden-import setup_wizard ^
  --hidden-import support_ui ^
  --hidden-import master_folder ^
  --hidden-import nfa_email ^
  --hidden-import open_days ^
  --hidden-import settings_sync ^
  --hidden-import parse_coverage ^
  --hidden-import nfa_reconciliation ^
  --hidden-import nfa_reconciliation_report ^
  --hidden-import nfa_reconciliation_ui ^
  main_app.py
if errorlevel 1 goto :fail

if not exist "dist\4473_Audit_Tool.exe" goto :fail
for %%I in ("dist\4473_Audit_Tool.exe") do echo Built %%~zI bytes: %%~fI

echo.
echo SUCCESS.
echo Next: smoke-test dist\4473_Audit_Tool.exe on THIS PC.
echo Then assemble a customer folder with:
echo   py -3.13 tools\assemble_customer_package.py --store PF3 --exe dist\4473_Audit_Tool.exe
echo Or publish updater artifacts only: EXE + version.txt (see SALES_AND_ROLLOUT.md).
echo IMPORTANT: version.txt must match the EXE version. Never publish real 4473/A-and-D PDFs.
echo.
pause
exit /b 0

:fail
echo.
echo BUILD FAILED. Nothing should be published to GitHub.
pause
exit /b 1
