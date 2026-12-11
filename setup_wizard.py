"""
First-run setup wizard (v1.3.37).

Collects store name, business state, Shared Audit Folder (Google Drive /
network), license key, and Terms of Use acceptance. Persists into settings.json
via settings_manager — does not alter compliance audit rules.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox
import tkinter as tk
from tkinter import ttk

try:
    from settings_manager import load_settings, save_settings
except ImportError:
    from config.settings_manager import load_settings, save_settings

try:
    from license_manager import evaluate_license, load_policy, needs_setup
except ImportError:
    from license_manager import evaluate_license, load_policy, needs_setup  # type: ignore

C_BG = "#0d1117"
C_DARK = "#e8eaf0"
C_GREY = "#7f8c9a"
C_BLUE = "#4fa3e3"
C_CARD = "#161b22"
C_BORDER = "#30363d"
C_GREEN = "#3fb950"
C_RED = "#f85149"

US_STATE_CODES = [
    "AL", "AK", "AZ", "AR", "CA", "CO", "CT", "DE", "FL", "GA", "HI", "ID", "IL",
    "IN", "IA", "KS", "KY", "LA", "ME", "MD", "MA", "MI", "MN", "MS", "MO", "MT",
    "NE", "NV", "NH", "NJ", "NM", "NY", "NC", "ND", "OH", "OK", "OR", "PA", "RI",
    "SC", "SD", "TN", "TX", "UT", "VT", "VA", "WA", "WV", "WI", "WY", "DC",
]


def _terms_excerpt(app_dir: Path) -> str:
    path = Path(app_dir) / "TERMS_OF_USE.md"
    if path.exists():
        try:
            text = path.read_text(encoding="utf-8")
            # Keep the wizard readable
            return text.strip()[:6000]
        except Exception:
            pass
    return (
        "4473 / A&D Audit Tool is a local compliance aid only. It does not approve "
        "transfers, replace NICS, or provide legal advice. Gun Book Audit — Beta is "
        "not Standard Bulk Form Check. See TERMS_OF_USE.md shipped with this build."
    )


class SetupWizard(tk.Toplevel):
    """Modal first-run wizard."""

    def __init__(self, parent, app_dir, settings: dict | None = None):
        super().__init__(parent)
        self.app_dir = Path(app_dir)
        self.settings = dict(settings or load_settings(self.app_dir))
        self.policy = load_policy(self.app_dir)
        self.completed = False

        self.title("First-Run Setup — 4473 Audit Tool")
        self.geometry("640x620")
        self.resizable(True, True)
        self.configure(bg=C_BG)
        try:
            self.transient(parent)
        except Exception:
            pass
        try:
            self.grab_set()
        except Exception:
            pass

        self._store_var = tk.StringVar(value=self.settings.get("store_name") or "")
        self._state_var = tk.StringVar(
            value=(self.settings.get("business_state") or "AZ").upper()
        )
        self._folder_var = tk.StringVar(
            value=self.settings.get("shared_audit_folder") or ""
        )
        self._license_var = tk.StringVar(value=self.settings.get("license_key") or "")
        self._enforce_var = tk.BooleanVar(
            value=bool(self.settings.get("license_enforced"))
            or bool(self.policy.get("enforce"))
        )
        self._terms_var = tk.BooleanVar(value=bool(self.settings.get("terms_accepted")))

        self._build()

    def _build(self):
        tk.Label(
            self,
            text="First-Run Setup",
            font=("Segoe UI", 16, "bold"),
            bg=C_BG,
            fg=C_DARK,
        ).pack(anchor="w", padx=20, pady=(16, 4))
        tk.Label(
            self,
            text=(
                "Configure store identity, the Shared Audit Folder (Google Drive / "
                "network), license, and accept the Terms before auditing."
            ),
            font=("Segoe UI", 9),
            bg=C_BG,
            fg=C_GREY,
            wraplength=580,
            justify="left",
        ).pack(anchor="w", padx=20, pady=(0, 12))

        form = tk.Frame(self, bg=C_BG)
        form.pack(fill="x", padx=20)

        def _label(text):
            tk.Label(
                form, text=text, bg=C_BG, fg=C_GREY, font=("Segoe UI", 9)
            ).pack(anchor="w", pady=(8, 2))

        _label("Store Name (PF1 / PF2 / PF3)")
        tk.Entry(form, textvariable=self._store_var, font=("Segoe UI", 11)).pack(
            fill="x"
        )

        _label("State of Business (FFL location)")
        ttk.Combobox(
            form,
            textvariable=self._state_var,
            values=US_STATE_CODES,
            state="readonly",
            width=8,
        ).pack(anchor="w")

        _label("Shared Audit Folder (Google Drive / network)")
        folder_row = tk.Frame(form, bg=C_BG)
        folder_row.pack(fill="x")
        tk.Entry(folder_row, textvariable=self._folder_var, font=("Segoe UI", 10)).pack(
            side="left", fill="x", expand=True
        )
        tk.Button(
            folder_row,
            text="Browse",
            command=self._browse,
            cursor="hand2",
            bg=C_CARD,
            fg=C_DARK,
            relief="flat",
            padx=10,
        ).pack(side="left", padx=(8, 0))

        _label("License Key")
        tk.Entry(form, textvariable=self._license_var, font=("Consolas", 10)).pack(
            fill="x"
        )
        tk.Checkbutton(
            form,
            text="Enforce license at startup",
            variable=self._enforce_var,
            bg=C_BG,
            fg=C_DARK,
            activebackground=C_BG,
            selectcolor=C_CARD,
            font=("Segoe UI", 9),
        ).pack(anchor="w", pady=(6, 0))

        _label("Terms of Use")
        terms_frame = tk.Frame(form, bg=C_BORDER)
        terms_frame.pack(fill="both", expand=True, pady=(0, 4))
        terms = tk.Text(
            terms_frame,
            height=10,
            wrap="word",
            bg=C_CARD,
            fg=C_DARK,
            relief="flat",
            font=("Segoe UI", 8),
        )
        terms.pack(fill="both", expand=True, padx=1, pady=1)
        terms.insert("1.0", _terms_excerpt(self.app_dir))
        terms.configure(state="disabled")

        tk.Checkbutton(
            form,
            text="I accept the Terms of Use",
            variable=self._terms_var,
            bg=C_BG,
            fg=C_DARK,
            activebackground=C_BG,
            selectcolor=C_CARD,
            font=("Segoe UI", 10),
        ).pack(anchor="w", pady=(8, 4))

        btn_row = tk.Frame(self, bg=C_BG)
        btn_row.pack(fill="x", padx=20, pady=16)
        tk.Button(
            btn_row,
            text="Save & Continue",
            command=self._save,
            cursor="hand2",
            bg=C_GREEN,
            fg="white",
            relief="flat",
            font=("Segoe UI", 11, "bold"),
            padx=14,
            pady=6,
        ).pack(side="left")
        tk.Button(
            btn_row,
            text="Quit",
            command=self._quit,
            cursor="hand2",
            bg=C_CARD,
            fg=C_DARK,
            relief="flat",
            padx=12,
            pady=6,
        ).pack(side="left", padx=8)

    def _browse(self):
        path = filedialog.askdirectory(
            parent=self, title="Select Shared Audit Folder (Google Drive / network)"
        )
        if path:
            self._folder_var.set(path)

    def _quit(self):
        self.completed = False
        self.destroy()

    def _save(self):
        store = (self._store_var.get() or "").strip()
        state = (self._state_var.get() or "").strip().upper()
        folder = (self._folder_var.get() or "").strip()
        license_key = (self._license_var.get() or "").strip()
        enforce = bool(self._enforce_var.get())
        terms = bool(self._terms_var.get())

        if self.policy.get("require_store_name", True) and not store:
            messagebox.showerror("Setup", "Store name is required.", parent=self)
            return
        if self.policy.get("require_business_state", True) and not state:
            messagebox.showerror("Setup", "Business state is required.", parent=self)
            return
        if self.policy.get("require_shared_folder", True) and not folder:
            messagebox.showerror(
                "Setup",
                "Shared Audit Folder (Google Drive / network) is required.",
                parent=self,
            )
            return
        if self.policy.get("require_terms", True) and not terms:
            messagebox.showerror(
                "Setup", "You must accept the Terms of Use to continue.", parent=self
            )
            return

        updated = dict(self.settings)
        updated["store_name"] = store
        updated["business_state"] = state
        updated["shared_audit_folder"] = folder
        updated["license_key"] = license_key
        updated["license_enforced"] = enforce
        updated["terms_accepted"] = terms
        if terms:
            updated["terms_accepted_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        updated["setup_complete"] = True

        if enforce or self.policy.get("enforce"):
            status = evaluate_license(
                license_key,
                app_dir=self.app_dir,
                settings=updated,
                policy=self.policy,
            )
            if not status.ok:
                messagebox.showerror(
                    "License",
                    status.message or "License is required while enforcement is on.",
                    parent=self,
                )
                return

        try:
            save_settings(self.app_dir, updated)
        except Exception as exc:
            messagebox.showerror("Setup", f"Could not save settings:\n{exc}", parent=self)
            return

        self.settings = updated
        if needs_setup(self.app_dir, updated, policy=self.policy):
            messagebox.showerror(
                "Setup",
                "Setup is still incomplete. Check required fields and license.",
                parent=self,
            )
            return

        self.completed = True
        self.destroy()


def run_setup_wizard(parent, app_dir, settings: dict | None = None) -> bool:
    """Open the wizard modally. Returns True when setup completed successfully."""
    wizard = SetupWizard(parent, app_dir, settings=settings)
    try:
        parent.wait_window(wizard)
    except Exception:
        wizard.wait_window()
    return bool(getattr(wizard, "completed", False))
