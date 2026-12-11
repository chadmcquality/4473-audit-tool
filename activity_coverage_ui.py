"""
Daily / Range Coverage window (v1.3.36+).

Compares PII-free activity ledger events in the Shared Audit Folder against an
optional A&D book PDF for a start/end date range, listing missing in/out serials.
v1.3.37 adds Export Report HTML (PII-free).
"""

from __future__ import annotations

import tkinter as tk
from datetime import date, datetime
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

try:
    from activity_ledger import (
        build_coverage_report_html,
        build_range_coverage,
        load_activity_events,
    )
except ImportError:
    from parsers.activity_ledger import (
        build_coverage_report_html,
        build_range_coverage,
        load_activity_events,
    )

# Re-export for callers/tests that imported from this module historically.
__all__ = [
    "ActivityCoverageWindow",
    "build_coverage_report_html",
    "open_activity_coverage",
]

# Same palette as main_app (avoid importing main_app — circular).
C_BG = "#0d1117"
C_DARK = "#e8eaf0"
C_GREY = "#7f8c9a"
C_BLUE = "#4fa3e3"
C_CARD = "#161b22"
C_BORDER = "#30363d"


def _today_str() -> str:
    return date.today().strftime("%m/%d/%Y")


def _parse_user_date(text: str):
    s = (text or "").strip()
    if not s:
        return None
    for fmt in ("%m/%d/%Y", "%Y-%m-%d", "%m-%d-%Y"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    return None


class ActivityCoverageWindow(tk.Toplevel):
    """Daily / date-range coverage checker against the shared activity ledger."""

    def __init__(self, parent, settings: dict | None = None):
        super().__init__(parent)
        self.settings = settings or {}
        self._ad_path = ""
        self._last_result = None
        self._last_start_text = ""
        self._last_end_text = ""
        self.title("Daily / Range Coverage")
        self.geometry("680x600")
        self.resizable(True, True)
        self.configure(bg=C_BG)
        self._build_ui()

    def _build_ui(self):
        tk.Label(
            self,
            text="Daily / Range Coverage",
            font=("Segoe UI", 16, "bold"),
            bg=C_BG,
            fg=C_DARK,
        ).pack(anchor="w", padx=20, pady=(16, 4))

        tk.Label(
            self,
            text=(
                "Compare activity ledger events in the Shared Audit Folder to a "
                "date range. Optionally load an A&D PDF to list missing incoming "
                "(receipt) and outgoing (buyer disposition) serials."
            ),
            font=("Segoe UI", 9),
            bg=C_BG,
            fg=C_GREY,
            wraplength=620,
            justify="left",
        ).pack(anchor="w", padx=20, pady=(0, 12))

        dates = tk.Frame(self, bg=C_BG)
        dates.pack(fill="x", padx=20)

        tk.Label(dates, text="Start date", bg=C_BG, fg=C_GREY, font=("Segoe UI", 9)).grid(
            row=0, column=0, sticky="w"
        )
        tk.Label(dates, text="End date", bg=C_BG, fg=C_GREY, font=("Segoe UI", 9)).grid(
            row=0, column=1, sticky="w", padx=(16, 0)
        )

        self._start_var = tk.StringVar(value=_today_str())
        self._end_var = tk.StringVar(value=_today_str())
        tk.Entry(
            dates, textvariable=self._start_var, width=14, font=("Segoe UI", 11)
        ).grid(row=1, column=0, sticky="w", pady=4)
        tk.Entry(
            dates, textvariable=self._end_var, width=14, font=("Segoe UI", 11)
        ).grid(row=1, column=1, sticky="w", padx=(16, 0), pady=4)

        ad_row = tk.Frame(self, bg=C_BG)
        ad_row.pack(fill="x", padx=20, pady=(12, 4))
        tk.Button(
            ad_row,
            text="Select A&D Book PDF (optional)",
            command=self._select_ad,
            cursor="hand2",
            bg=C_CARD,
            fg=C_DARK,
            activebackground=C_BORDER,
            relief="flat",
            padx=10,
            pady=4,
        ).pack(side="left")
        self._ad_label = tk.Label(
            ad_row, text="No A&D file selected", bg=C_BG, fg=C_GREY, font=("Segoe UI", 9)
        )
        self._ad_label.pack(side="left", padx=12)

        btn_row = tk.Frame(self, bg=C_BG)
        btn_row.pack(anchor="w", padx=20, pady=12)
        tk.Button(
            btn_row,
            text="▶  Check Coverage",
            command=self._check,
            cursor="hand2",
            bg=C_BLUE,
            fg="white",
            activebackground=C_BLUE,
            relief="flat",
            font=("Segoe UI", 11, "bold"),
            padx=14,
            pady=6,
        ).pack(side="left")
        tk.Button(
            btn_row,
            text="Export Report HTML",
            command=self._export_html,
            cursor="hand2",
            bg=C_CARD,
            fg=C_DARK,
            activebackground=C_BORDER,
            relief="flat",
            font=("Segoe UI", 10),
            padx=12,
            pady=6,
        ).pack(side="left", padx=(10, 0))

        self._summary = tk.Label(
            self, text="", bg=C_BG, fg=C_DARK, font=("Segoe UI", 10), justify="left"
        )
        self._summary.pack(anchor="w", padx=20)

        list_frame = tk.Frame(self, bg=C_BG)
        list_frame.pack(fill="both", expand=True, padx=20, pady=(8, 16))

        self._list = tk.Listbox(
            list_frame,
            bg=C_CARD,
            fg=C_DARK,
            selectbackground=C_BORDER,
            font=("Consolas", 10),
            relief="flat",
            highlightthickness=1,
            highlightbackground=C_BORDER,
        )
        scroll = ttk.Scrollbar(list_frame, orient="vertical", command=self._list.yview)
        self._list.configure(yscrollcommand=scroll.set)
        self._list.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")

    def _select_ad(self):
        path = filedialog.askopenfilename(
            parent=self,
            title="Select A&D Book PDF",
            filetypes=[("PDF files", "*.pdf"), ("All files", "*.*")],
        )
        if path:
            self._ad_path = path
            self._ad_label.config(text=Path(path).name, fg=C_DARK)

    def _load_ad_records(self):
        if not self._ad_path:
            return []
        try:
            from ad_book_parser import parse_ad_book
        except ImportError:
            from parsers.ad_book_parser import parse_ad_book
        return list(parse_ad_book(self._ad_path) or [])

    def _check(self):
        start = _parse_user_date(self._start_var.get())
        end = _parse_user_date(self._end_var.get())
        if not start or not end:
            messagebox.showerror(
                "Invalid dates",
                "Enter start and end dates as MM/DD/YYYY.",
                parent=self,
            )
            return

        folder = (self.settings.get("shared_audit_folder") or "").strip()
        if not folder:
            messagebox.showwarning(
                "Shared folder not set",
                "Set Shared Audit Folder (Google Drive / network) in Settings first.",
                parent=self,
            )
            return

        events = load_activity_events(folder)
        try:
            ad_records = self._load_ad_records()
        except Exception as exc:
            messagebox.showerror("A&D error", f"Could not read A&D PDF:\n{exc}", parent=self)
            return

        result = build_range_coverage(events, start, end, ad_records=ad_records or None)
        self._last_result = result
        self._last_start_text = self._start_var.get().strip()
        self._last_end_text = self._end_var.get().strip()
        missing_in = result.get("missing_in") or []
        missing_out = result.get("missing_out") or []

        if ad_records:
            summary = (
                f"Events in range: {result.get('events_in_range', 0)}  |  "
                f"Missing IN (receipt): {len(missing_in)}  |  "
                f"Missing OUT (buyer disposition): {len(missing_out)}"
            )
        else:
            summary = (
                f"Events in range: {result.get('events_in_range', 0)}  |  "
                "No A&D loaded — showing ledger activity only (no missing serials)."
            )
        self._summary.config(text=summary)

        self._list.delete(0, tk.END)
        if not ad_records:
            for ev in events:
                et = ev.get("event_type") or "?"
                ts = ev.get("timestamp") or ev.get("event_date") or ""
                serials = ", ".join((ev.get("serials") or [])[:8])
                self._list.insert(tk.END, f"{ts}  [{et}]  {serials}")
            if self._list.size() == 0:
                self._list.insert(tk.END, "(no activity events in shared folder)")
            return

        if not missing_in and not missing_out:
            self._list.insert(tk.END, "✓ All A&D serials in range have matching activity.")
            return

        for row in missing_in:
            self._list.insert(
                tk.END,
                f"MISSING IN   {row.get('serial')}  receipt {row.get('receipt_date')}  "
                f"{row.get('make')} {row.get('model')}".strip(),
            )
        for row in missing_out:
            self._list.insert(
                tk.END,
                f"MISSING OUT  {row.get('serial')}  disposed {row.get('disposition_date')}  "
                f"{row.get('make')} {row.get('model')}".strip(),
            )

    def _export_html(self):
        if not self._last_result:
            messagebox.showinfo(
                "Export Report HTML",
                "Run Check Coverage first, then export the report.",
                parent=self,
            )
            return
        default_name = (
            f"coverage_report_{date.today().isoformat()}.html"
        )
        path = filedialog.asksaveasfilename(
            parent=self,
            title="Export Coverage Report HTML",
            defaultextension=".html",
            initialfile=default_name,
            filetypes=[("HTML files", "*.html"), ("All files", "*.*")],
        )
        if not path:
            return
        store = (self.settings.get("store_name") or "").strip()
        ad_name = Path(self._ad_path).name if self._ad_path else ""
        html_text = build_coverage_report_html(
            self._last_result,
            store_name=store,
            start_text=self._last_start_text,
            end_text=self._last_end_text,
            ad_filename=ad_name,
        )
        try:
            Path(path).write_text(html_text, encoding="utf-8")
        except Exception as exc:
            messagebox.showerror(
                "Export failed", f"Could not write HTML report:\n{exc}", parent=self
            )
            return
        messagebox.showinfo(
            "Report saved", f"Coverage report saved:\n{path}", parent=self
        )


def open_activity_coverage(parent, settings: dict | None = None):
    """Helper used by main_app landing button."""
    win = ActivityCoverageWindow(parent, settings=settings)
    try:
        win.grab_set()
    except Exception:
        pass
    return win
