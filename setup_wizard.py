"""First-run setup wizard: Terms accept + store + shared folder."""

from __future__ import annotations

import tkinter as tk
from tkinter import filedialog, messagebox
from pathlib import Path

C_GREEN = "#00d4aa"
C_BLUE = "#4fa3e3"
C_RED = "#ff4757"
C_DARK = "#e8eaf0"
C_GREY = "#7f8c9a"
C_BG = "#0d1117"
C_CARD = "#161b22"
C_BORDER = "#30363d"

TERMS_SHORT = (
    "COMPLIANCE DISCLAIMER: You (the FFL) remain fully responsible for federal, "
    "state, and local law. This tool is a helper / double-check only — not legal "
    "advice. Always fully review the original 4473. Any missed error remains your "
    "responsibility. Federal law requires a completed NICS/POC background check "
    "(or a valid exemption) before firearm release; this tool does not authorize "
    "transfers. THE SOFTWARE IS PROVIDED AS IS; AUTHORS ARE NOT LIABLE. You may "
    "not copy, resell, reverse engineer, or use AI to recreate a competing product. "
    "Customer 4473/A&D data stays on your computers unless you choose a shared "
    "coverage folder (PII-free events only). Full terms: TERMS_OF_USE.md."
)


class SetupWizard(tk.Toplevel):
    """Modal first-run / incomplete-setup wizard."""

    def __init__(self, parent, app_dir: Path, settings: dict, us_states: tuple):
        super().__init__(parent)
        self.title("4473 Audit Tool — First-Run Setup")
        self.geometry("580x620")
        self.resizable(False, False)
        self.configure(bg=C_BG)
        self.transient(parent)
        self.grab_set()
        self.app_dir = Path(app_dir)
        self.settings = dict(settings)
        self.us_states = us_states
        self.result = None

        tk.Label(
            self, text="FIRST-RUN SETUP", font=("Segoe UI", 16, "bold"),
            bg=C_BG, fg=C_DARK,
        ).pack(pady=(16, 4))
        tk.Label(
            self,
            text="Do this once on each computer. Same shared folder on every PC.",
            bg=C_BG, fg=C_GREY, font=("Segoe UI", 9),
        ).pack()

        body = tk.Frame(self, bg=C_BG)
        body.pack(fill="both", expand=True, padx=22, pady=10)

        tk.Label(body, text="1. Store name (PF1 / PF2 / PF3…)", bg=C_BG, fg=C_GREY,
                 font=("Segoe UI", 10, "bold")).pack(anchor="w")
        self.store_var = tk.StringVar(value=self.settings.get("store_name", ""))
        tk.Entry(body, textvariable=self.store_var, font=("Segoe UI", 12), width=18).pack(anchor="w", pady=4)

        tk.Label(body, text="2. State of business (FFL location)", bg=C_BG, fg=C_GREY,
                 font=("Segoe UI", 10, "bold")).pack(anchor="w", pady=(10, 0))
        self.state_var = tk.StringVar(value=self.settings.get("business_state", "AZ") or "AZ")
        tk.OptionMenu(body, self.state_var, *self.us_states).pack(anchor="w", pady=4)

        tk.Label(body, text="3. Shared coverage folder (Google Drive sync path)", bg=C_BG, fg=C_GREY,
                 font=("Segoe UI", 10, "bold")).pack(anchor="w", pady=(10, 0))
        tk.Label(
            body,
            text="Example: C:\\Users\\You\\Google Drive\\4473 Audit Logs\\PF3\n"
                 "Every store PC must use this same folder. No customer names are written there.",
            bg=C_BG, fg=C_GREY, font=("Segoe UI", 8), justify="left",
        ).pack(anchor="w")
        row = tk.Frame(body, bg=C_BG)
        row.pack(fill="x", pady=4)
        self.folder_var = tk.StringVar(value=self.settings.get("shared_audit_folder", ""))
        tk.Entry(row, textvariable=self.folder_var, font=("Segoe UI", 9), width=42).pack(side="left")
        tk.Button(row, text="Browse", command=self._browse, font=("Segoe UI", 9)).pack(side="left", padx=6)

        tk.Label(body, text="4. License key (optional unless you received one)", bg=C_BG, fg=C_GREY,
                 font=("Segoe UI", 10, "bold")).pack(anchor="w", pady=(10, 0))
        self.license_var = tk.StringVar(value=self.settings.get("license_key", ""))
        tk.Entry(body, textvariable=self.license_var, font=("Segoe UI", 9), width=52).pack(anchor="w", pady=4)

        self.accept_var = tk.BooleanVar(value=bool(self.settings.get("terms_accepted")))
        tk.Checkbutton(
            body,
            text="I accept compliance responsibility, background-check requirements before release, and the Terms of Use (no copying / no AI recreation)",
            variable=self.accept_var, bg=C_BG, fg=C_DARK, selectcolor=C_CARD,
            activebackground=C_BG, activeforeground=C_DARK, wraplength=520, justify="left",
        ).pack(anchor="w", pady=(12, 4))
        tk.Label(body, text=TERMS_SHORT, bg=C_BG, fg=C_GREY, font=("Segoe UI", 8),
                 wraplength=520, justify="left").pack(anchor="w")

        btns = tk.Frame(self, bg=C_BG)
        btns.pack(pady=12)
        tk.Button(
            btns, text="Save & Continue", font=("Segoe UI", 11, "bold"),
            bg=C_GREEN, fg=C_BG, width=16, command=self._save,
        ).pack(side="left", padx=8)
        tk.Button(
            btns, text="Quit", font=("Segoe UI", 10), width=10, command=self._quit,
        ).pack(side="left", padx=8)

        self.protocol("WM_DELETE_WINDOW", self._quit)
        self.wait_visibility()
        self.focus_force()

    def _browse(self):
        path = filedialog.askdirectory(title="Select shared Google Drive / network folder")
        if path:
            self.folder_var.set(path)

    def _quit(self):
        self.result = None
        self.destroy()

    def _save(self):
        store = self.store_var.get().strip()
        if not store:
            messagebox.showerror("Store name", "Enter a store name (e.g. PF3).", parent=self)
            return
        if not self.accept_var.get():
            messagebox.showerror("Terms", "Accept the Terms of Use to continue.", parent=self)
            return
        folder = self.folder_var.get().strip()
        if not folder:
            if not messagebox.askyesno(
                "Shared folder",
                "No shared folder set.\n\n"
                "Multi-PC daily coverage will not sync until you set one.\n"
                "Continue anyway?",
                parent=self,
            ):
                return
        self.result = {
            "store_name": store,
            "business_state": self.state_var.get().strip().upper() or "AZ",
            "shared_audit_folder": folder,
            "license_key": self.license_var.get().strip(),
            "terms_accepted": True,
            "setup_completed": True,
        }
        self.destroy()


# needs_setup lives in license_manager (no tkinter) for headless tests.
