"""Daily / date-range shared activity coverage UI (PII-free ledger)."""

import html
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from datetime import datetime
from pathlib import Path
import sys
import webbrowser

SCRIPT_DIR = Path(__file__).parent
sys.path.insert(0, str(SCRIPT_DIR / "parsers"))

from activity_ledger import load_activity_events, build_range_coverage, _parse_date  # noqa: E402


C_GREEN = "#00d4aa"
C_BLUE = "#4fa3e3"
C_RED = "#ff4757"
C_DARK = "#e8eaf0"
C_GREY = "#7f8c9a"
C_BG = "#0d1117"
C_CARD = "#161b22"
C_BORDER = "#30363d"


class ActivityCoverageWindow(tk.Toplevel):
    """
    Read the shared Google Drive / network ledger and show whether
    incoming checks and outgoing audits cover a day or date range.
    Optional A&D PDF compare for acquired vs disposed serials.
    """

    def __init__(self, parent, settings: dict):
        super().__init__(parent)
        self.title("Daily / Range Coverage")
        self.geometry("760x640")
        self.minsize(640, 480)
        self.configure(bg=C_BG)
        self.settings = settings
        self._ad_path = None
        self._last_lines = []
        self._last_report = None

        tk.Label(
            self, text="DAILY / RANGE COVERAGE",
            font=("Segoe UI", 16, "bold"), bg=C_BG, fg=C_DARK,
        ).pack(pady=(14, 2))
        tk.Label(
            self,
            text="Uses the shared folder from Settings (Google Drive / network).\n"
                 "Ledger has no customer names, addresses, DOB, SSN, UPIN, or ID numbers.",
            font=("Segoe UI", 9), bg=C_BG, fg=C_GREY, justify="center",
        ).pack(pady=(0, 8))

        form = tk.Frame(self, bg=C_BG)
        form.pack(fill="x", padx=18)

        today = datetime.now().strftime("%m/%d/%Y")
        tk.Label(form, text="Start date (MM/DD/YYYY)", bg=C_BG, fg=C_GREY).grid(row=0, column=0, sticky="w")
        tk.Label(form, text="End date (MM/DD/YYYY)", bg=C_BG, fg=C_GREY).grid(row=0, column=1, sticky="w", padx=(12, 0))
        self.start_var = tk.StringVar(value=today)
        self.end_var = tk.StringVar(value=today)
        tk.Entry(form, textvariable=self.start_var, width=16, font=("Segoe UI", 11)).grid(row=1, column=0, sticky="w", pady=4)
        tk.Entry(form, textvariable=self.end_var, width=16, font=("Segoe UI", 11)).grid(row=1, column=1, sticky="w", padx=(12, 0), pady=4)

        ad_row = tk.Frame(self, bg=C_BG)
        ad_row.pack(fill="x", padx=18, pady=8)
        tk.Button(
            ad_row, text="Optional: Select A&D PDF", font=("Segoe UI", 10),
            command=self._select_ad, cursor="hand2",
        ).pack(side="left")
        self.ad_lbl = tk.Label(ad_row, text="No A&D loaded (ledger-only view)", bg=C_BG, fg=C_GREY, anchor="w")
        self.ad_lbl.pack(side="left", padx=10, fill="x", expand=True)

        btn_row = tk.Frame(self, bg=C_BG)
        btn_row.pack(pady=8)
        tk.Button(
            btn_row, text="▶  Check Coverage", font=("Segoe UI", 11, "bold"),
            bg=C_BLUE, fg=C_BG, width=18, cursor="hand2", command=self._run,
        ).pack(side="left", padx=6)
        tk.Button(
            btn_row, text="Export Report…", font=("Segoe UI", 10, "bold"),
            bg=C_CARD, fg=C_DARK, width=16, cursor="hand2", command=self._export,
        ).pack(side="left", padx=6)

        tk.Frame(self, bg=C_BORDER, height=1).pack(fill="x", padx=18, pady=4)

        wrap = tk.Frame(self, bg=C_BG)
        wrap.pack(fill="both", expand=True, padx=18, pady=(0, 12))
        self.output = tk.Text(
            wrap, bg=C_CARD, fg=C_DARK, wrap="word", font=("Consolas", 10),
            relief="flat", padx=8, pady=8,
        )
        scroll = ttk.Scrollbar(wrap, command=self.output.yview)
        self.output.configure(yscrollcommand=scroll.set)
        self.output.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        self.output.insert("end", "Enter a date or range, optionally load an A&D book, then Check Coverage.\n")
        self.output.configure(state="disabled")

    def _select_ad(self):
        path = filedialog.askopenfilename(title="Select A&D Book PDF", filetypes=[("PDF files", "*.pdf")])
        if path:
            self._ad_path = path
            self.ad_lbl.config(text=Path(path).name, fg=C_DARK)

    def _run(self):
        start = _parse_date(self.start_var.get())
        end = _parse_date(self.end_var.get())
        if not start or not end:
            messagebox.showerror("Dates", "Enter start and end as MM/DD/YYYY.", parent=self)
            return
        if end < start:
            messagebox.showerror("Dates", "End date must be on or after start date.", parent=self)
            return

        shared = (self.settings.get("shared_audit_folder") or "").strip()
        loaded = load_activity_events(shared)
        if loaded["error"]:
            messagebox.showwarning("Shared folder", loaded["error"], parent=self)
            return

        ad_records = None
        if self._ad_path:
            try:
                from ad_book_parser import parse_ad_book
                ad_records = parse_ad_book(self._ad_path)
            except Exception as exc:
                messagebox.showerror("A&D parse error", str(exc), parent=self)
                return

        report = build_range_coverage(
            loaded["events"], start=start, end=end, ad_records=ad_records,
        )
        self._render(report)

    def _render(self, report: dict):
        lines = []
        lines.append(f"Range: {report['start']} – {report['end']}")
        lines.append(f"Shared ledger events in range: {report['event_count']}")
        lines.append(f"  Incoming checks: {report['incoming_event_count']}")
        lines.append(f"  Outgoing audits/verifies: {report['outgoing_event_count']}")
        comps = ", ".join(report.get("computers") or []) or "(none)"
        lines.append(f"Computers seen: {comps}")
        lines.append("")

        if not report.get("ad_compared"):
            lines.append("LEDGER ONLY (no A&D loaded)")
            lines.append(f"Incoming serials checked: {len(report['incoming_serials_checked'])}")
            for s in report["incoming_serials_checked"][:40]:
                lines.append(f"  IN  {s}")
            if len(report["incoming_serials_checked"]) > 40:
                lines.append(f"  … +{len(report['incoming_serials_checked']) - 40} more")
            lines.append(f"Outgoing serials checked: {len(report['outgoing_serials_checked'])}")
            for s in report["outgoing_serials_checked"][:40]:
                lines.append(f"  OUT {s}")
            if len(report["outgoing_serials_checked"]) > 40:
                lines.append(f"  … +{len(report['outgoing_serials_checked']) - 40} more")
            lines.append("")
            lines.append("Tip: load an A&D PDF to compare against guns taken in / released.")
        else:
            acq = report.get("acquired") or []
            disp = report.get("disposed") or []
            miss_in = report.get("acquired_missing_check") or []
            miss_out = report.get("disposed_missing_audit") or []
            lines.append("COMPARED TO A&D BOOK")
            lines.append(
                f"Taken in (receipt date in range): {len(acq)}  |  "
                f"checked: {report.get('acquired_checked_count', 0)}  |  "
                f"MISSING check: {len(miss_in)}"
            )
            lines.append(
                f"Released to buyers (disposition in range): {len(disp)}  |  "
                f"audited/verified: {report.get('disposed_checked_count', 0)}  |  "
                f"MISSING audit: {len(miss_out)}"
            )
            dealer = report.get("dealer_disposed") or []
            if dealer:
                lines.append(f"Dealer transfers in range (separate): {len(dealer)}")
            lines.append("")
            if miss_in:
                lines.append("Missing incoming serial verification:")
                for row in miss_in:
                    lines.append(
                        f"  ✗ {row['serial']}  {row.get('manufacturer','')} {row.get('model','')}  "
                        f"acq {row.get('receipt_date','')}  p.{row.get('page','?')}"
                    )
            else:
                lines.append("✓ All acquisitions in range have an incoming check event.")
            lines.append("")
            if miss_out:
                lines.append("Missing outgoing audit / serial verification:")
                for row in miss_out:
                    lines.append(
                        f"  ✗ {row['serial']}  {row.get('manufacturer','')} {row.get('model','')}  "
                        f"disp {row.get('disposition_date','')}  p.{row.get('page','?')}"
                    )
            else:
                lines.append("✓ All buyer dispositions in range have an outgoing audit/verify event.")

        lines.append("")
        lines.append("Recent events in range:")
        for ev in (report.get("events") or [])[-25:]:
            guns = ev.get("firearms") or []
            lines.append(
                f"  {ev.get('completed_at','')}  {ev.get('direction','')}  "
                f"{ev.get('event_type','')}  pc={ev.get('computer','')}  "
                f"emp={ev.get('employee','') or '-'}  guns={len(guns)}  "
                f"txn={ev.get('transaction_number','') or '-'}"
            )

        self._last_lines = lines
        self._last_report = report
        self.output.configure(state="normal")
        self.output.delete("1.0", "end")
        self.output.insert("end", "\n".join(lines))
        self.output.configure(state="disabled")

    def _export(self):
        if not self._last_lines:
            messagebox.showinfo(
                "Export",
                "Run Check Coverage first, then export.",
                parent=self,
            )
            return
        store = (self.settings.get("store_name") or "store").strip() or "store"
        default = f"coverage_{store}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.html"
        path = filedialog.asksaveasfilename(
            parent=self,
            title="Export coverage report",
            defaultextension=".html",
            initialfile=default,
            filetypes=[("HTML report", "*.html"), ("All files", "*.*")],
        )
        if not path:
            return
        try:
            write_coverage_html(
                path,
                store=store,
                lines=self._last_lines,
                report=self._last_report or {},
            )
        except Exception as exc:
            messagebox.showerror("Export failed", str(exc), parent=self)
            return
        if messagebox.askyesno(
            "Exported",
            f"Saved:\n{path}\n\nOpen now? (Print → Save as PDF from the browser if needed)",
            parent=self,
        ):
            webbrowser.open(f"file://{path}")


def write_coverage_html(path, *, store: str, lines: list, report: dict) -> None:
    """Manager-printable HTML (use browser Print → PDF). No customer PII."""
    body = "\n".join(html.escape(line) for line in lines)
    miss_in = len(report.get("acquired_missing_check") or [])
    miss_out = len(report.get("disposed_missing_audit") or [])
    status = "GAPS FOUND" if (miss_in or miss_out) else "COVERAGE LOOKS COMPLETE / LEDGER VIEW"
    doc = f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"/>
<title>Coverage {html.escape(store)} {html.escape(str(report.get('start','')))}–{html.escape(str(report.get('end','')))}</title>
<style>
body{{font-family:Segoe UI,Arial,sans-serif;margin:24px;color:#111}}
h1{{font-size:20px;margin:0 0 6px}}
.meta{{color:#555;margin-bottom:16px}}
pre{{white-space:pre-wrap;background:#f6f8fa;border:1px solid #d0d7de;padding:14px;font-size:12px}}
.badge{{display:inline-block;padding:4px 10px;border-radius:4px;background:#eee;font-weight:600}}
.gap{{background:#ffebe9;color:#a40e26}}
.ok{{background:#dafbe1;color:#1a7f37}}
@media print{{body{{margin:12px}} .noprint{{display:none}}}}
</style></head><body>
<h1>4473 Audit Tool — Daily / Range Coverage</h1>
<div class="meta">Store: {html.escape(store)} · Generated: {html.escape(datetime.now().isoformat(timespec='seconds'))}<br/>
No customer names/addresses/DOB/SSN/UPIN/ID are included.</div>
<div class="badge {'gap' if (miss_in or miss_out) else 'ok'}">{html.escape(status)}</div>
<pre>{body}</pre>
<p class="noprint">Tip: File → Print → Save as PDF.</p>
</body></html>"""
    Path(path).write_text(doc, encoding="utf-8")
