"""
Gun Book Audit — Beta UI (Tkinter).

Separate from Standard Bulk Audit. Phase 1 workspace management + Phase 2 A&D import.
Does not alter compliance rules.
"""

from __future__ import annotations

import threading
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk
from pathlib import Path

from gunbook_beta import AuditRegistry, GunBookWorkspace, STORES


# Match main_app palette
C_GREEN = "#00d4aa"
C_BLUE = "#4fa3e3"
C_RED = "#ff4757"
C_DARK = "#e8eaf0"
C_GREY = "#7f8c9a"
C_BG = "#0d1117"
C_CARD = "#161b22"
C_BORDER = "#30363d"


class GunBookBetaHub:
    """Landing list for Beta audits + open workspace dashboard."""

    def __init__(self, root, app_dir: Path, version: str, on_back):
        self.root = root
        self.app_dir = Path(app_dir)
        self.version = version
        self.on_back = on_back
        self.registry = AuditRegistry(self.app_dir)
        self._show_archived = tk.BooleanVar(value=False)
        self._filter_store = tk.StringVar(value="ALL")
        self._build_list()

    def _clear(self):
        for w in self.root.winfo_children():
            w.destroy()

    def _build_list(self):
        self._clear()
        self.root.configure(bg=C_BG)
        self.root.geometry("920x620")
        self.root.resizable(True, True)
        self.root.minsize(760, 520)

        tk.Label(
            self.root,
            text="GUN BOOK AUDIT — BETA",
            font=("Segoe UI", 16, "bold"),
            bg=C_BG,
            fg=C_GREEN,
        ).pack(pady=(12, 2))
        tk.Label(
            self.root,
            text=f"{self.version} · BETA preview — not a finished compliance product yet",
            bg=C_BG,
            fg="#f8b84e",
            font=("Segoe UI", 9, "bold"),
        ).pack()
        tk.Label(
            self.root,
            text="Saved workspaces only · Separate from Standard Bulk Audit · Features may change",
            bg=C_BG,
            fg=C_GREY,
            font=("Segoe UI", 8),
        ).pack()

        top = tk.Frame(self.root, bg=C_BG)
        top.pack(fill="x", padx=16, pady=8)
        tk.Button(top, text="← Back", command=self._back, bg=C_CARD, fg=C_GREY).pack(side="left")
        tk.Button(
            top, text="＋ Create New Audit", command=self._create_dialog,
            bg=C_GREEN, fg="#0d1117", font=("Segoe UI", 10, "bold"),
        ).pack(side="left", padx=8)
        tk.Button(top, text="Restore from Backup…", command=self._restore_backup, bg=C_CARD, fg=C_DARK).pack(side="left", padx=4)
        tk.Checkbutton(
            top, text="Show archived", variable=self._show_archived,
            command=self._refresh_table, bg=C_BG, fg=C_GREY, selectcolor=C_CARD,
            activebackground=C_BG, activeforeground=C_DARK,
        ).pack(side="right")

        filt = tk.Frame(self.root, bg=C_BG)
        filt.pack(fill="x", padx=16)
        tk.Label(filt, text="Store filter:", bg=C_BG, fg=C_GREY).pack(side="left")
        store_box = ttk.Combobox(
            filt, textvariable=self._filter_store, values=["ALL", *STORES],
            width=8, state="readonly",
        )
        store_box.pack(side="left", padx=6)
        store_box.bind("<<ComboboxSelected>>", lambda e: self._refresh_table())

        cols = (
            "name", "store", "period", "updated", "applicable",
            "verified", "unresolved", "coverage", "status", "covstat",
        )
        self.tree = ttk.Treeview(self.root, columns=cols, show="headings", height=16)
        headings = {
            "name": "Audit name",
            "store": "Store",
            "period": "Audit period",
            "updated": "Last updated",
            "applicable": "Applicable",
            "verified": "Verified",
            "unresolved": "Unresolved",
            "coverage": "Coverage %",
            "status": "Workspace",
            "covstat": "Coverage status",
        }
        widths = {
            "name": 180, "store": 50, "period": 150, "updated": 120,
            "applicable": 70, "verified": 70, "unresolved": 80,
            "coverage": 80, "status": 70, "covstat": 180,
        }
        for c in cols:
            self.tree.heading(c, text=headings[c], command=lambda col=c: self._sort_by(col))
            self.tree.column(c, width=widths[c], anchor="w")
        self.tree.pack(fill="both", expand=True, padx=16, pady=8)
        self.tree.bind("<Double-1>", lambda e: self._open_selected())

        actions = tk.Frame(self.root, bg=C_BG)
        actions.pack(fill="x", padx=16, pady=(0, 12))
        for label, cmd in (
            ("Open", self._open_selected),
            ("Rename", self._rename_selected),
            ("Archive", self._archive_selected),
            ("Restore archived", self._unarchive_selected),
            ("Backup locally", self._backup_selected),
            ("Delete…", self._delete_selected),
        ):
            tk.Button(actions, text=label, command=cmd, bg=C_CARD, fg=C_DARK).pack(side="left", padx=3)

        self._sort_col = "updated"
        self._sort_desc = True
        self._refresh_table()

        # Remember last opened — offer button, do not auto-open unrelated audit
        last_id = self.registry.get_pref("last_opened_audit_id")
        if last_id and self.registry.get(last_id):
            last = self.registry.get(last_id)
            tip = tk.Frame(self.root, bg=C_BG)
            tip.pack(fill="x", padx=16, pady=(0, 10))
            tk.Label(
                tip,
                text=f"Last opened: {last.name} ({last.store})",
                bg=C_BG, fg=C_GREY, font=("Segoe UI", 8),
            ).pack(side="left")
            tk.Button(
                tip, text="Reopen last",
                command=lambda: self._open_audit(last.id),
                bg=C_CARD, fg=C_BLUE, font=("Segoe UI", 8),
            ).pack(side="left", padx=8)

    def _back(self):
        self.registry.close()
        self.on_back()

    def _refresh_table(self):
        for i in self.tree.get_children():
            self.tree.delete(i)
        rows = self.registry.list_audits(include_archived=self._show_archived.get())
        store_f = self._filter_store.get()
        if store_f and store_f != "ALL":
            rows = [r for r in rows if r.store == store_f]

        def key(r):
            col = self._sort_col
            val = getattr(r, {
                "name": "name",
                "store": "store",
                "period": "start_date",
                "updated": "updated_at",
                "applicable": "applicable_dispositions",
                "verified": "verified_dispositions",
                "unresolved": "unresolved_dispositions",
                "coverage": "coverage_pct",
                "status": "status",
                "covstat": "coverage_status",
            }.get(col, "updated_at"))
            return val

        rows = sorted(rows, key=key, reverse=self._sort_desc)
        for r in rows:
            period = f"{r.start_date}–{r.end_date}"
            self.tree.insert(
                "",
                "end",
                iid=r.id,
                values=(
                    r.name,
                    r.store,
                    period,
                    r.updated_at,
                    r.applicable_dispositions,
                    r.verified_dispositions,
                    r.unresolved_dispositions,
                    f"{r.coverage_pct:.0f}%",
                    r.status,
                    r.coverage_status,
                ),
            )

    def _sort_by(self, col):
        if self._sort_col == col:
            self._sort_desc = not self._sort_desc
        else:
            self._sort_col = col
            self._sort_desc = col in ("updated", "applicable", "unresolved", "coverage")
        self._refresh_table()

    def _selected_id(self):
        sel = self.tree.selection()
        return sel[0] if sel else None

    def _create_dialog(self):
        win = tk.Toplevel(self.root)
        win.title("Create New Gun Book Audit")
        win.configure(bg=C_BG)
        win.geometry("440x300")
        win.transient(self.root)
        win.grab_set()

        def row(label, width=18):
            f = tk.Frame(win, bg=C_BG)
            f.pack(fill="x", padx=16, pady=4)
            tk.Label(f, text=label, width=width, anchor="w", bg=C_BG, fg=C_GREY).pack(side="left")
            return f

        name_var = tk.StringVar()
        store_var = tk.StringVar(value="PF1")
        start_var = tk.StringVar()
        end_var = tk.StringVar()
        notes_var = tk.StringVar()

        e = tk.Entry(row("Audit name"), textvariable=name_var, width=32)
        e.pack(side="left", fill="x", expand=True)
        e.focus_set()
        ttk.Combobox(
            row("Store"), textvariable=store_var, values=list(STORES), width=10, state="readonly"
        ).pack(side="left")
        tk.Entry(row("Start (MM/DD/YYYY)"), textvariable=start_var, width=16).pack(side="left")
        tk.Entry(row("End (MM/DD/YYYY)"), textvariable=end_var, width=16).pack(side="left")
        tk.Entry(row("Notes"), textvariable=notes_var, width=32).pack(side="left", fill="x", expand=True)

        def save():
            try:
                summary = self.registry.create(
                    name=name_var.get(),
                    store=store_var.get(),
                    start_date=start_var.get(),
                    end_date=end_var.get(),
                    notes=notes_var.get(),
                )
            except Exception as exc:
                messagebox.showerror("Cannot create audit", str(exc), parent=win)
                return
            win.destroy()
            self._refresh_table()
            self._open_audit(summary.id)

        btns = tk.Frame(win, bg=C_BG)
        btns.pack(fill="x", padx=16, pady=16)
        tk.Button(
            btns, text="Create", command=save, bg=C_GREEN, fg="#0d1117", font=("Segoe UI", 10, "bold")
        ).pack(side="right")
        tk.Button(btns, text="Cancel", command=win.destroy, bg=C_CARD, fg=C_DARK).pack(side="right", padx=8)

    def _open_selected(self):
        aid = self._selected_id()
        if aid:
            self._open_audit(aid)

    def _open_audit(self, audit_id: str):
        summary = self.registry.get(audit_id)
        if not summary:
            messagebox.showerror("Missing", "Audit not found.")
            return
        if not Path(summary.db_path).is_file():
            messagebox.showerror("Missing database", f"Workspace file not found:\n{summary.db_path}")
            return
        self.registry.touch_opened(audit_id)
        GunBookBetaDashboard(
            self.root,
            app_dir=self.app_dir,
            version=self.version,
            registry=self.registry,
            audit_id=audit_id,
            on_back=self._build_list,
        )

    def _rename_selected(self):
        aid = self._selected_id()
        if not aid:
            return
        cur = self.registry.get(aid)
        new_name = simpledialog.askstring("Rename audit", "New name:", initialvalue=cur.name, parent=self.root)
        if new_name:
            try:
                self.registry.rename(aid, new_name)
                self._refresh_table()
            except Exception as exc:
                messagebox.showerror("Rename failed", str(exc))

    def _archive_selected(self):
        aid = self._selected_id()
        if not aid:
            return
        self.registry.set_status(aid, "archived")
        self._refresh_table()

    def _unarchive_selected(self):
        aid = self._selected_id()
        if not aid:
            return
        self.registry.set_status(aid, "active")
        self._refresh_table()

    def _backup_selected(self):
        aid = self._selected_id()
        if not aid:
            return
        try:
            path = self.registry.backup(aid)
            messagebox.showinfo("Backup saved", f"Local backup created:\n{path}")
        except Exception as exc:
            messagebox.showerror("Backup failed", str(exc))

    def _restore_backup(self):
        path = filedialog.askopenfilename(
            title="Select Gun Book Audit backup (.sqlite3)",
            filetypes=[("SQLite backup", "*.sqlite3"), ("All files", "*.*")],
            initialdir=str(Path(self.app_dir) / "Gun Book Audits" / "backups"),
        )
        if not path:
            return
        name = simpledialog.askstring(
            "Restore as",
            "Name for the restored audit (creates a NEW workspace; does not overwrite):",
            parent=self.root,
        )
        try:
            summary = self.registry.restore_backup(path, new_name=name)
            self._refresh_table()
            messagebox.showinfo("Restored", f"Created new audit:\n{summary.name}")
        except Exception as exc:
            messagebox.showerror("Restore failed", str(exc))

    def _delete_selected(self):
        aid = self._selected_id()
        if not aid:
            return
        cur = self.registry.get(aid)
        if not messagebox.askyesno(
            "Delete audit?",
            f"Delete saved audit '{cur.name}'?\n\n"
            "This removes the workspace database only.\n"
            "Original PDF files are NOT deleted.",
            parent=self.root,
        ):
            return
        self.registry.delete(aid)
        self._refresh_table()


class GunBookBetaDashboard:
    """Open workspace: A&D import + placeholders for later phases."""

    def __init__(self, root, app_dir, version, registry: AuditRegistry, audit_id: str, on_back):
        self.root = root
        self.app_dir = Path(app_dir)
        self.version = version
        self.registry = registry
        self.audit_id = audit_id
        self.on_back = on_back
        self.summary = registry.get(audit_id)
        self.ws = GunBookWorkspace(self.summary.db_path)
        self._busy = False
        self._build()

    def _clear(self):
        for w in self.root.winfo_children():
            w.destroy()

    def _build(self):
        self._clear()
        self.root.configure(bg=C_BG)
        self.root.geometry("900x640")
        s = self.registry.get(self.audit_id)
        self.summary = s

        tk.Label(
            self.root,
            text=s.name,
            font=("Segoe UI", 15, "bold"),
            bg=C_BG,
            fg=C_DARK,
        ).pack(pady=(10, 0))
        tk.Label(
            self.root,
            text=(
                f"Gun Book Audit — Beta  ·  {s.store}  ·  {s.start_date}–{s.end_date}  ·  {self.version}"
            ),
            bg=C_BG,
            fg=C_GREY,
            font=("Segoe UI", 8),
        ).pack()

        top = tk.Frame(self.root, bg=C_BG)
        top.pack(fill="x", padx=16, pady=8)
        tk.Button(top, text="← Audits list", command=self._back_list, bg=C_CARD, fg=C_GREY).pack(side="left")

        actions = tk.Frame(self.root, bg=C_BG)
        actions.pack(fill="x", padx=16, pady=4)
        tk.Button(
            actions, text="Import / Update A&D Book", command=self._import_ad,
            bg=C_GREEN, fg="#0d1117", font=("Segoe UI", 10, "bold"),
        ).pack(side="left", padx=3)
        tk.Button(
            actions, text="Add Documents", command=self._add_docs,
            bg=C_CARD, fg=C_DARK,
        ).pack(side="left", padx=3)
        tk.Button(
            actions, text="Parse Registered Docs", command=self._parse_docs,
            bg=C_CARD, fg=C_DARK,
        ).pack(side="left", padx=3)
        tk.Button(actions, text="Refresh counts", command=self._refresh, bg=C_CARD, fg=C_DARK).pack(side="left", padx=3)
        tk.Button(actions, text="Backup", command=self._backup, bg=C_CARD, fg=C_DARK).pack(side="left", padx=3)

        self.status = tk.Label(self.root, text="", bg=C_BG, fg=C_BLUE, font=("Segoe UI", 9))
        self.status.pack(anchor="w", padx=16)

        self.cards = tk.Frame(self.root, bg=C_BG)
        self.cards.pack(fill="both", expand=True, padx=16, pady=8)

        self.detail = tk.Text(
            self.root, height=10, bg=C_CARD, fg=C_DARK, insertbackground=C_DARK,
            relief="flat", font=("Consolas", 9), wrap="word",
        )
        self.detail.pack(fill="x", padx=16, pady=(0, 12))
        self._refresh()

    def _back_list(self):
        self.ws.close()
        self.on_back()

    def _tile(self, parent, title, value, subtitle=""):
        f = tk.Frame(parent, bg=C_CARD, highlightbackground=C_BORDER, highlightthickness=1)
        f.pack(side="left", fill="both", expand=True, padx=4, pady=4)
        tk.Label(f, text=title, bg=C_CARD, fg=C_GREY, font=("Segoe UI", 8)).pack(anchor="w", padx=10, pady=(8, 0))
        tk.Label(f, text=str(value), bg=C_CARD, fg=C_DARK, font=("Segoe UI", 16, "bold")).pack(anchor="w", padx=10)
        if subtitle:
            tk.Label(f, text=subtitle, bg=C_CARD, fg=C_GREY, font=("Segoe UI", 8)).pack(anchor="w", padx=10, pady=(0, 8))
        else:
            tk.Label(f, text=" ", bg=C_CARD).pack(pady=(0, 8))

    def _refresh(self):
        counts = self.ws.compute_ad_counts()
        self.ws.refresh_registry_stats(self.registry)
        self.summary = self.registry.get(self.audit_id)

        for w in self.cards.winfo_children():
            w.destroy()
        row1 = tk.Frame(self.cards, bg=C_BG)
        row1.pack(fill="x")
        self._tile(row1, "Physical A&D rows", counts["physical_rows"])
        self._tile(row1, "Voided", counts["voided_rows"])
        self._tile(row1, "Non-voided", counts["non_voided_rows"])
        self._tile(row1, "Applicable dispositions", counts["applicable_dispositions"],
                   "Within selected audit dates; excludes voided / blank disp.")

        row2 = tk.Frame(self.cards, bg=C_BG)
        row2.pack(fill="x")
        self._tile(row2, "Verified matches", counts["verified_dispositions"], "Phase 5 — not started")
        self._tile(row2, "Unresolved", counts["unresolved_dispositions"])
        self._tile(row2, "Unique documents", counts["unique_documents"], "Registered by hash")
        self._tile(row2, "Coverage", f"{counts['coverage_pct']:.0f}%", self.summary.coverage_status)

        sources = self.ws.list_ad_sources()
        docs = self.ws.list_documents(limit=40)
        lines = [
            f"Selected audit period: {self.summary.start_date} – {self.summary.end_date}",
            f"Actual A&D date range: {counts.get('ad_book_range') or '(none imported yet)'}",
            f"Coverage status: {self.summary.coverage_status}",
            f"Dispositions outside period: {counts.get('dispositions_outside_period', 0)}",
            f"Records without dispositions: {counts.get('records_without_dispositions', 0)}",
            "",
            "A&D sources:",
        ]
        if not sources:
            lines.append("  (none yet — use Import / Update A&D Book)")
        for src in sources:
            lines.append(
                f"  • {src['filename']}  |  {src['record_count']} rows  |  "
                f"imported {src['imported_at']}  |  sha {src['sha256'][:12]}…"
            )
        lines.extend(["", "Registered documents (Add Documents):"])
        if not docs:
            lines.append("  (none yet — add 4473 / attachment PDFs here across sessions)")
        for doc in docs:
            lines.append(
                f"  • {doc['filename']}  |  {doc.get('classification') or '?'} / "
                f"{doc.get('parse_status') or 'registered'}  |  "
                f"imported {doc['imported_at']}  |  sha {doc['sha256'][:12]}…"
            )
        warn = counts.get("coverage_warning") or ""
        if warn:
            lines.extend(["", "⚠ " + warn])
        lines.extend(
            [
                "",
                "Phase 3: Add Documents → Parse Registered Docs (txn + Box 36 range tags).",
                "Duplicates and outside-range forms stay registered but are marked.",
                "Still outstanding:",
                "  Phase 5 — bidirectional reconciliation dashboard",
                "  Phase 8 — Finalize Full Audit / unresolved disposition report",
                "",
                "Standard Bulk Audit is unchanged and still available from the main menu.",
            ]
        )
        self.detail.configure(state="normal")
        self.detail.delete("1.0", "end")
        self.detail.insert("1.0", "\n".join(lines))
        self.detail.configure(state="disabled")
        self.status.config(text="Ready.")

    def _import_ad(self):
        if self._busy:
            return
        path = filedialog.askopenfilename(
            title="Select A&D / Gun Book PDF",
            filetypes=[("PDF files", "*.pdf")],
        )
        if not path:
            return
        self._busy = True
        self.status.config(text="Importing A&D book…")

        def work():
            try:
                result = self.ws.import_ad_book(path)
                self.ws.refresh_registry_stats(self.registry)
                self.root.after(0, lambda: self._import_done(result, None))
            except Exception as exc:
                self.root.after(0, lambda: self._import_done(None, exc))

        threading.Thread(target=work, daemon=True).start()

    def _import_done(self, result, exc):
        self._busy = False
        if exc:
            messagebox.showerror("A&D import failed", str(exc))
            self.status.config(text="Import failed.")
            return
        self._refresh()
        messagebox.showinfo("A&D import", result.get("message", "Done."))
        self.status.config(text=result.get("message", "Done."))

    def _add_docs(self):
        if self._busy:
            return
        paths = filedialog.askopenfilenames(
            title="Select 4473 / attachment PDFs to register",
            filetypes=[("PDF files", "*.pdf"), ("All files", "*.*")],
        )
        if not paths:
            return
        self._busy = True
        self.status.config(text=f"Registering {len(paths)} document(s)…")

        def work():
            try:
                result = self.ws.import_documents(list(paths))
                self.ws.refresh_registry_stats(self.registry)
                self.root.after(0, lambda: self._docs_done(result, None))
            except Exception as exc:
                self.root.after(0, lambda: self._docs_done(None, exc))

        threading.Thread(target=work, daemon=True).start()

    def _docs_done(self, result, exc):
        self._busy = False
        if exc:
            messagebox.showerror("Add Documents failed", str(exc))
            self.status.config(text="Add Documents failed.")
            return
        self._refresh()
        messagebox.showinfo("Add Documents", result.get("message", "Done."))
        self.status.config(text=result.get("message", "Done."))

    def _parse_docs(self):
        if self._busy:
            return
        docs = self.ws.list_documents(limit=5)
        if not docs:
            messagebox.showinfo("Parse Registered Docs", "Add Documents first.")
            return
        self._busy = True
        self.status.config(text="Parsing registered documents…")

        def work():
            try:
                result = self.ws.parse_registered_documents()
                self.ws.refresh_registry_stats(self.registry)
                self.root.after(0, lambda: self._parse_docs_done(result, None))
            except Exception as exc:
                self.root.after(0, lambda: self._parse_docs_done(None, exc))

        threading.Thread(target=work, daemon=True).start()

    def _parse_docs_done(self, result, exc):
        self._busy = False
        if exc:
            messagebox.showerror("Parse Registered Docs failed", str(exc))
            self.status.config(text="Parse failed.")
            return
        self._refresh()
        messagebox.showinfo("Parse Registered Docs", result.get("message", "Done."))
        self.status.config(text=result.get("message", "Done."))

    def _backup(self):
        try:
            path = self.registry.backup(self.audit_id)
            messagebox.showinfo("Backup saved", str(path))
        except Exception as exc:
            messagebox.showerror("Backup failed", str(exc))
