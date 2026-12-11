"""Support tab: contact, guides, remote help, revert previous EXE."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import webbrowser
from pathlib import Path
import tkinter as tk
from tkinter import messagebox, filedialog

C_BG = "#f6f8fa"
C_DARK = "#24292f"
C_GREY = "#57606a"
C_BLUE = "#0969da"
C_CARD = "#ffffff"
C_BORDER = "#d0d7de"
C_GREEN = "#1a7f37"


class SupportWindow(tk.Toplevel):
    def __init__(self, parent, app_dir: Path, settings: dict, version: str = ""):
        super().__init__(parent)
        self.app_dir = Path(app_dir)
        self.settings = settings or {}
        self.version = version
        self.title("Support")
        self.geometry("560x520")
        self.configure(bg=C_BG)
        self.grab_set()

        tk.Label(self, text="Support", font=("Segoe UI", 16, "bold"),
                 bg=C_BG, fg=C_DARK).pack(pady=(16, 4))
        tk.Label(
            self,
            text="Local help links and update recovery. No customer 4473 data is uploaded.",
            font=("Segoe UI", 9), bg=C_BG, fg=C_GREY, wraplength=500, justify="left",
        ).pack(padx=20, anchor="w")

        body = tk.Frame(self, bg=C_BG)
        body.pack(fill="both", expand=True, padx=20, pady=10)

        self._section(body, "Contact")
        contact = (self.settings.get("support_contact") or "").strip() or (
            "(Set contact info in Settings → Support)"
        )
        tk.Label(body, text=contact, bg=C_BG, fg=C_DARK, justify="left",
                 wraplength=500, font=("Segoe UI", 10)).pack(anchor="w", pady=(0, 8))

        self._section(body, "Guides")
        guides = (self.settings.get("support_guides_path") or "").strip()
        grow = tk.Frame(body, bg=C_BG); grow.pack(fill="x", pady=(0, 8))
        tk.Label(grow, text=guides or "(Set a guides folder/file in Settings)",
                 bg=C_BG, fg=C_GREY, wraplength=360, justify="left").pack(side="left", fill="x", expand=True)
        tk.Button(grow, text="Open guides", command=self._open_guides,
                  bg=C_CARD, fg=C_BLUE, cursor="hand2").pack(side="right")

        self._section(body, "Remote help (TeamViewer / Quick Assist / etc.)")
        remote = (self.settings.get("support_remote_url") or "").strip()
        rrow = tk.Frame(body, bg=C_BG); rrow.pack(fill="x", pady=(0, 8))
        tk.Label(rrow, text=remote or "(Set remote help link in Settings)",
                 bg=C_BG, fg=C_GREY, wraplength=360, justify="left").pack(side="left", fill="x", expand=True)
        tk.Button(rrow, text="Open remote link", command=self._open_remote,
                  bg=C_CARD, fg=C_BLUE, cursor="hand2").pack(side="right")

        self._section(body, "Revert last app version")
        prev_exe = self.app_dir / "4473_Audit_Tool.prev.exe"
        prev_ver = self.app_dir / "previous_version.txt"
        prev_label = "No previous EXE saved yet."
        if prev_exe.is_file():
            ver = ""
            if prev_ver.is_file():
                try:
                    ver = prev_ver.read_text(encoding="utf-8").strip()
                except Exception:
                    ver = ""
            prev_label = (
                f"Previous build ready: {prev_exe.name}"
                + (f" (was v{ver})" if ver else "")
                + f"\nCurrent: {self.version}"
            )
        tk.Label(body, text=prev_label, bg=C_BG, fg=C_DARK, justify="left",
                 wraplength=500, font=("Segoe UI", 9)).pack(anchor="w")
        tk.Label(
            body,
            text="How it works: each successful update keeps a copy of the old EXE as "
                 "4473_Audit_Tool.prev.exe next to the app. Revert swaps that copy back.",
            bg=C_BG, fg=C_GREY, wraplength=500, justify="left", font=("Segoe UI", 8),
        ).pack(anchor="w", pady=(4, 6))
        tk.Button(
            body, text="Revert to previous EXE", command=self._revert_previous,
            bg=C_GREEN if prev_exe.is_file() else C_CARD,
            fg="#0d1117" if prev_exe.is_file() else C_GREY,
            state=("normal" if prev_exe.is_file() else "disabled"),
            font=("Segoe UI", 10, "bold"),
        ).pack(anchor="w", pady=(0, 10))

        self._section(body, "Master audit folder")
        master = (self.settings.get("master_audit_folder") or "").strip()
        mrow = tk.Frame(body, bg=C_BG); mrow.pack(fill="x", pady=(0, 8))
        tk.Label(mrow, text=master or "(Set Master Audit Folder in Settings)",
                 bg=C_BG, fg=C_GREY, wraplength=360, justify="left").pack(side="left", fill="x", expand=True)
        tk.Button(mrow, text="Open folder", command=self._open_master,
                  bg=C_CARD, fg=C_BLUE, cursor="hand2").pack(side="right")

        tk.Button(self, text="Close", command=self.destroy, width=12).pack(pady=12)

    def _section(self, parent, title: str):
        tk.Frame(parent, bg=C_BORDER, height=1).pack(fill="x", pady=(8, 4))
        tk.Label(parent, text=title, font=("Segoe UI", 10, "bold"),
                 bg=C_BG, fg=C_GREY).pack(anchor="w")

    def _open_guides(self):
        path = (self.settings.get("support_guides_path") or "").strip()
        if not path:
            messagebox.showinfo("Guides", "Set a guides path in Settings first.", parent=self)
            return
        p = Path(path)
        if not p.exists():
            messagebox.showerror("Guides", f"Path not found:\n{path}", parent=self)
            return
        try:
            if sys.platform.startswith("win"):
                os.startfile(str(p))  # type: ignore[attr-defined]
            else:
                webbrowser.open(p.as_uri())
        except Exception as exc:
            messagebox.showerror("Guides", str(exc), parent=self)

    def _open_remote(self):
        url = (self.settings.get("support_remote_url") or "").strip()
        if not url:
            messagebox.showinfo("Remote help", "Set a TeamViewer / remote URL in Settings.", parent=self)
            return
        webbrowser.open(url)

    def _open_master(self):
        path = (self.settings.get("master_audit_folder") or "").strip()
        if not path:
            messagebox.showinfo("Master folder", "Set Master Audit Folder in Settings.", parent=self)
            return
        p = Path(path)
        p.mkdir(parents=True, exist_ok=True)
        try:
            if sys.platform.startswith("win"):
                os.startfile(str(p))  # type: ignore[attr-defined]
            else:
                webbrowser.open(p.as_uri())
        except Exception as exc:
            messagebox.showerror("Master folder", str(exc), parent=self)

    def _revert_previous(self):
        if not getattr(sys, "frozen", False):
            messagebox.showinfo(
                "Revert",
                "Revert only applies to the installed EXE build.\n"
                "Source/dev runs do not swap executables.",
                parent=self,
            )
            return
        prev = self.app_dir / "4473_Audit_Tool.prev.exe"
        current = Path(sys.executable).resolve()
        if not prev.is_file():
            messagebox.showerror("Revert", "No previous EXE found.", parent=self)
            return
        if not messagebox.askyesno(
            "Revert last version",
            "This will replace the current EXE with the previous saved build and restart.\n\nContinue?",
            parent=self,
        ):
            return
        bat = Path(tempfile.gettempdir()) / f"4473_revert_{os.getpid()}.bat"
        bat.write_text(
            '@echo off\n'
            'setlocal EnableExtensions\n'
            f'set "PID={os.getpid()}"\n'
            f'set "SRC={prev}"\n'
            f'set "DST={current}"\n'
            ':wait\n'
            'tasklist /fi "PID eq %PID%" /nh 2>nul | findstr /r /c:"[ ]%PID%[ ]" >nul\n'
            'if not errorlevel 1 (timeout /t 1 /nobreak >nul & goto wait)\n'
            'copy /b /y "%SRC%" "%DST%"\n'
            'start "" "%DST%"\n'
            'del /q "%~f0"\n',
            encoding="ascii",
        )
        subprocess.Popen(
            ["cmd.exe", "/c", str(bat)],
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        os._exit(0)
