"""
Auto-updater for the 4473 Audit Tool.

All audit/customer/firearm data remains local. This module only checks the
public GitHub version file and downloads a replacement application EXE.
"""

import threading
import urllib.request
import urllib.parse
import os
import sys
import subprocess
import tempfile
from pathlib import Path

GITHUB_USER = "chadmcquality"
GITHUB_REPO = "4473-audit-tool"
VERSION_URL = f"https://raw.githubusercontent.com/{GITHUB_USER}/{GITHUB_REPO}/main/version.txt"
EXE_URL = f"https://raw.githubusercontent.com/{GITHUB_USER}/{GITHUB_REPO}/main/4473_Audit_Tool.exe"
TIMEOUT = 8
MIN_EXE_BYTES = 5_000_000


def _parse_version(v: str) -> tuple:
    try:
        return tuple(int(x) for x in v.strip().lstrip("v").split("."))
    except Exception:
        return (0, 0, 0)


def _request(url: str):
    return urllib.request.Request(
        url,
        headers={
            "User-Agent": "4473-audit-tool-updater",
            "Cache-Control": "no-cache",
            "Pragma": "no-cache",
        },
    )


def check_for_update(current_version: str, on_update_available,
                     on_up_to_date=None, on_error=None):
    """Check public GitHub version.txt asynchronously; never send audit data."""
    def _check():
        try:
            url = VERSION_URL + "?current=" + urllib.parse.quote(current_version)
            with urllib.request.urlopen(_request(url), timeout=TIMEOUT) as resp:
                latest = resp.read().decode().strip()
            if not latest or _parse_version(latest) == (0, 0, 0):
                raise ValueError("GitHub returned an invalid version number")
            if _parse_version(latest) > _parse_version(current_version):
                on_update_available(latest)
            elif on_up_to_date:
                on_up_to_date(latest)
        except Exception as exc:
            if on_error:
                on_error(str(exc))

    threading.Thread(target=_check, daemon=True).start()


def download_and_replace(current_exe: Path, new_version: str,
                         on_progress=None, on_done=None, on_error=None):
    """Download a fresh EXE, validate it, then stage an atomic-ish replacement."""
    # Resolve on the calling thread so the worker never shadows the argument.
    target_exe = Path(current_exe).resolve()

    def _download():
        tmp_path = None
        try:
            if on_progress:
                on_progress("Downloading update…")

            # IMPORTANT: version-specific query prevents GitHub/raw/CDN caching from
            # returning the previous executable after version.txt has already changed.
            url = EXE_URL + "?release=" + urllib.parse.quote(new_version)
            req = _request(url)

            tmp_fd, tmp_path = tempfile.mkstemp(suffix=".exe", prefix="4473_update_")
            os.close(tmp_fd)

            with urllib.request.urlopen(req, timeout=180) as resp:
                total = int(resp.headers.get("Content-Length", 0))
                downloaded = 0
                with open(tmp_path, "wb") as f:
                    while True:
                        chunk = resp.read(65536)
                        if not chunk:
                            break
                        f.write(chunk)
                        downloaded += len(chunk)
                        if on_progress and total:
                            on_progress(f"Downloading… {int(downloaded / total * 100)}%")

            size = os.path.getsize(tmp_path)
            if size < MIN_EXE_BYTES:
                raise RuntimeError(f"Downloaded update is unexpectedly small ({size:,} bytes).")
            with open(tmp_path, "rb") as f:
                if f.read(2) != b"MZ":
                    raise RuntimeError("Downloaded update is not a valid Windows executable.")

            # Keep one previous EXE for Support → Revert last version.
            prev_exe = target_exe.with_name("4473_Audit_Tool.prev.exe")
            prev_ver = target_exe.with_name("previous_version.txt")
            # Best-effort snapshot before the batch replaces the live EXE.
            try:
                import shutil
                if target_exe.is_file():
                    shutil.copy2(target_exe, prev_exe)
            except Exception:
                pass

            bat = Path(tempfile.gettempdir()) / f"4473_update_{os.getpid()}.bat"
            # The helper is outside the install directory and runs after the EXE exits.
            # Windows can retain a file handle briefly after process exit; retry the copy.
            bat.write_text(
                '@echo off\n'
                'setlocal EnableExtensions DisableDelayedExpansion\n'
                f'set "PID={os.getpid()}"\n'
                f'set "SRC={tmp_path}"\n'
                f'set "DST={target_exe}"\n'
                f'set "PREV={prev_exe}"\n'
                f'set "PREVVER={prev_ver}"\n'
                f'set "NEWVER={new_version}"\n'
                'set "LOG=%TEMP%\\4473_update_last.log"\n'
                'echo Updating 4473 Audit Tool > "%LOG%"\n'
                ':wait\n'
                'tasklist /fi "PID eq %PID%" /nh 2>nul | findstr /r /c:"[ ]%PID%[ ]" >nul\n'
                'if not errorlevel 1 (timeout /t 1 /nobreak >nul & goto wait)\n'
                'if exist "%DST%" copy /b /y "%DST%" "%PREV%" >>"%LOG%" 2>&1\n'
                'set /a RETRIES=0\n'
                ':retry\n'
                'copy /b /y "%SRC%" "%DST%" >>"%LOG%" 2>&1\n'
                'if not errorlevel 1 goto copied\n'
                'set /a RETRIES+=1\n'
                'if %RETRIES% GEQ 15 goto failed\n'
                'timeout /t 2 /nobreak >nul\n'
                'goto retry\n'
                ':copied\n'
                'for %%A in ("%DST%") do if %%~zA LSS 5000000 goto failed\n'
                'echo %NEWVER%> "%PREVVER%"\n'
                'echo Replacement complete >>"%LOG%"\n'
                'start "" /d "%~dp0" "%DST%" >>"%LOG%" 2>&1\n'
                'if errorlevel 1 echo WARNING: Automatic restart failed; reopen the tool manually. >>"%LOG%"\n'
                'del /q "%SRC%" >nul 2>&1\n'
                'del /q "%~f0" >nul 2>&1\n'
                'exit /b 0\n'
                ':failed\n'
                'echo ERROR: Could not replace executable; check permissions or antivirus. >>"%LOG%"\n'
                'del /q "%SRC%" >nul 2>&1\n'
                'del /q "%~f0" >nul 2>&1\n'
                'exit /b 1\n',
                encoding="ascii",
            )

            if on_done:
                on_done(str(bat))
        except Exception as e:
            if tmp_path:
                try:
                    os.remove(tmp_path)
                except OSError:
                    pass
            if on_error:
                on_error(str(e))

    threading.Thread(target=_download, daemon=True).start()


def launch_updater_and_exit(bat_path: str):
    subprocess.Popen(
        ["cmd.exe", "/c", bat_path],
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    os._exit(0)
