"""Reusable Tkinter workspace for NFA Transfer Reconciliation."""

import os
import sys
import tempfile
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import nfa_reconciliation as nr


def open_local(path, page=None):
    if not path or not os.path.exists(path):
        raise FileNotFoundError(f"File not found:\n{path or '(no path recorded)'}")
    if page and int(page) > 1 and str(path).lower().endswith(".pdf"):
        webbrowser.open(Path(path).resolve().as_uri() + f"#page={int(page)}")
    elif sys.platform.startswith("win"):
        os.startfile(str(path))  # type: ignore[attr-defined]
    else:
        webbrowser.open(Path(path).resolve().as_uri())


class NFAReconciliationWindow(tk.Toplevel):
    def __init__(self, parent, snapshot=None, store=None, snap_id=None):
        super().__init__(parent)
        self.title("NFA Transfer Reconciliation")
        w = min(1320, self.winfo_screenwidth() - 40)
        h = min(900, self.winfo_screenheight() - 80)
        self.geometry(f"{w}x{h}")
        self.minsize(900, 600)
        self.store = store or nr.ReviewStore()
        self.snapshot = snapshot or {"records": [], "start": "", "end": "", "outside_range": 0}
        self.view, self.bucket, self.current, self.docs = [], "applicable", None, []
        self.protocol("WM_DELETE_WINDOW", self.close)
        self._build()
        self._load_snapshot_list(snap_id)
        self.refresh()

    def close(self):
        self.store.close()
        self.destroy()

    # ── layout ──
    def _build(self):
        top = ttk.Frame(self, padding=6)
        top.pack(fill="x")
        ttk.Label(top, text="Saved reconciliation:").pack(side="left")
        self.snap_box = ttk.Combobox(top, state="readonly", width=60)
        self.snap_box.pack(side="left", padx=6)
        self.snap_box.bind("<<ComboboxSelected>>", self._switch)
        self.range_lbl = ttk.Label(top, text="")
        self.range_lbl.pack(side="left", padx=6)
        ttk.Button(top, text="Purpose & references", command=self._about).pack(side="right")

        grid = ttk.Frame(self, padding=(6, 0))
        grid.pack(fill="x")
        self.tiles = {}
        items = nr.DASHBOARD + [("queue", "Review queue"), ("restricted", "Machine gun / DD")]
        for i, (k, _) in enumerate(items):
            b = tk.Button(grid, text="", width=22, relief="groove", command=lambda k=k: self.select_bucket(k))
            b.grid(row=i // 5, column=i % 5, sticky="ew", padx=2, pady=2)
            grid.columnconfigure(i % 5, weight=1)
            self.tiles[k] = b
        self.tile_labels = dict(items)

        bar = ttk.Frame(self, padding=6)
        bar.pack(fill="x")
        self.f = {}
        for key, label, width in (("start", "From", 11), ("end", "To", 11)):
            ttk.Label(bar, text=label).pack(side="left")
            self.f[key] = tk.StringVar()
            e = ttk.Entry(bar, textvariable=self.f[key], width=width)
            e.pack(side="left", padx=(2, 8))
            e.bind("<Return>", lambda _e: self.fill())
        for key, label, vals, width in (
                ("nfa_class", "Type", nr.NFA_CLASSES + (nr.UNCERTAIN, "Not NFA"), 18),
                ("method", "Method", nr.METHODS, 14), ("fmt", "Format", nr.FORMATS, 14),
                ("status", "Review", nr.REVIEW_STATUSES, 16)):
            ttk.Label(bar, text=label).pack(side="left")
            self.f[key] = tk.StringVar(value="All")
            cb = ttk.Combobox(bar, textvariable=self.f[key], values=("All",) + tuple(vals), state="readonly", width=width)
            cb.pack(side="left", padx=(2, 8))
            cb.bind("<<ComboboxSelected>>", lambda _e: self.fill())
        ttk.Button(bar, text="Apply", command=self.fill).pack(side="left")
        ttk.Button(bar, text="Clear", command=self.clear_filters).pack(side="left", padx=4)

        self.nb = ttk.Notebook(self)
        self.nb.pack(fill="both", expand=True, padx=6, pady=4)
        rec_tab, rep_tab = ttk.Frame(self.nb), ttk.Frame(self.nb)
        self.nb.add(rec_tab, text="Records & review")
        self.nb.add(rep_tab, text="Reviewed report")

        pane = ttk.PanedWindow(rec_tab, orient="vertical")
        pane.pack(fill="both", expand=True)
        cols = (("date", "Transfer date", 90), ("period", "Guidance period", 120), ("make", "Manufacturer", 130),
                ("model", "Model", 100), ("type", "Type", 100), ("cal", "Caliber", 70), ("serial", "Serial", 110),
                ("cat", "Category", 260), ("fmt", "Format", 110), ("method", "Method", 100), ("status", "Review", 140))
        frame, self.tree = self._tree(pane, cols, "browse")
        pane.add(frame, weight=1)
        self.tree.bind("<<TreeviewSelect>>", lambda _e: self._on_select())

        detail = ttk.Frame(pane, padding=4)
        pane.add(detail, weight=2)
        left, right = ttk.Frame(detail), ttk.Frame(detail)
        left.pack(side="left", fill="both", expand=True, padx=(0, 8))
        right.pack(side="left", fill="both", expand=True)

        self.info = tk.Text(left, height=11, wrap="word", font=("Segoe UI", 9))
        self.info.pack(fill="both", expand=True)
        ttk.Label(left, text="Candidate supporting documents (select those you relied on):").pack(anchor="w", pady=(4, 0))
        self.doc_list = tk.Listbox(left, height=5, selectmode="extended", exportselection=False)
        self.doc_list.pack(fill="x")
        self.doc_list.bind("<Double-Button-1>", lambda _e: self.open_doc())
        row = ttk.Frame(left)
        row.pack(fill="x", pady=4)
        ttk.Button(row, text="Open Original PDF", command=self.open_doc).pack(side="left")
        ttk.Button(row, text="Open A&D Source", command=self.open_ad).pack(side="left", padx=4)
        ttk.Button(row, text="Add supporting document…", command=self.add_doc).pack(side="left")
        self.show_pool = tk.BooleanVar()
        ttk.Checkbutton(row, text="Show all handwritten files", variable=self.show_pool,
                        command=self._fill_docs).pack(side="left", padx=6)

        box = ttk.LabelFrame(right, text="Manual review", padding=4)
        box.pack(fill="both", expand=True)
        self.dec = {}
        for i, (k, lbl) in enumerate(nr.DECISIONS.items()):
            self.dec[k] = tk.BooleanVar()
            ttk.Checkbutton(box, text=lbl, variable=self.dec[k]).grid(row=i // 2, column=i % 2, sticky="w", padx=4)
        opts = ttk.Frame(box)
        opts.grid(row=4, column=0, columnspan=2, sticky="ew", pady=4)
        self.o = {}
        for i, (key, label, vals) in enumerate((
                ("format", "Document format", ("(keep)", nr.FMT_HW, nr.FMT_E, nr.FMT_F4, nr.FMT_OTHER)),
                ("nfa_class", "Confirmed NFA class", ("(keep)",) + nr.NFA_CLASSES + ("Not NFA",)),
                ("registration", "Registration", nr.REG_STATUSES), ("stage", "Report status", nr.STAGES))):
            ttk.Label(opts, text=label).grid(row=(i // 2) * 2, column=i % 2, sticky="w", padx=4)
            self.o[key] = tk.StringVar(value=vals[0])
            ttk.Combobox(opts, textvariable=self.o[key], values=vals, state="readonly", width=26).grid(
                row=(i // 2) * 2 + 1, column=i % 2, sticky="w", padx=4, pady=1)
        ttk.Label(box, text="Review notes (internal):").grid(row=5, column=0, sticky="w")
        self.notes = tk.Text(box, height=4, wrap="word", width=40)
        self.notes.grid(row=6, column=0, columnspan=2, sticky="nsew")
        box.rowconfigure(6, weight=1)
        row = ttk.Frame(box)
        row.grid(row=7, column=0, columnspan=2, sticky="w", pady=4)
        self.save_btn = ttk.Button(row, text="Save review", command=self.save)
        self.save_btn.pack(side="left")
        self.rev_btn = ttk.Button(row, text="Reverse review", command=self.reverse)
        self.rev_btn.pack(side="left", padx=4)
        ttk.Button(row, text="History", command=self.show_history).pack(side="left")

        row = ttk.Frame(rep_tab, padding=6)
        row.pack(fill="x")
        for text, cmd in (("Copy Reviewed Report", lambda: self.copy(False)),
                          ("Copy selected rows", lambda: self.copy(True)),
                          ("Export CSV…", self.export_csv), ("Printable report", self.print_report),
                          ("Mark: Report prepared", lambda: self.mark(nr.STAGE_PREPARED)),
                          ("Mark: Previously reported", lambda: self.mark(nr.STAGE_REPORTED))):
            ttk.Button(row, text=text, command=cmd).pack(side="left", padx=3)
        ttk.Label(rep_tab, padding=(8, 0), wraplength=1100, text=(
            "Included only after NICS or AZ CWP is verified, 'No Form 4 located after review' is confirmed, "
            "and registration status is verified. Machine guns, destructive devices, transfers before 10/09/2026, "
            "dealer transfers and unresolved records are excluded. Nothing is sent automatically.")).pack(anchor="w")
        frame, self.rep = self._tree(rep_tab, [(str(i), c, 160) for i, c in enumerate(nr.REPORT_COLUMNS)], "extended")
        frame.pack(fill="both", expand=True, padx=6, pady=6)
        self.msg = ttk.Label(self, text="", padding=(8, 2))
        self.msg.pack(fill="x")

    def _tree(self, parent, cols, mode):
        frame = ttk.Frame(parent)
        t = ttk.Treeview(frame, columns=[c[0] for c in cols], show="headings", selectmode=mode, height=8)
        for k, lbl, w in cols:
            t.heading(k, text=lbl)
            t.column(k, width=w, stretch=True)
        t.tag_configure("restricted", background="#ffe8cc")
        t.tag_configure("reconsider", background="#ffd6d6")
        sb = ttk.Scrollbar(frame, orient="vertical", command=t.yview)
        t.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        t.pack(side="left", fill="both", expand=True)
        return frame, t

    # ── data ──
    def _load_snapshot_list(self, snap_id):
        self.snaps = self.store.list_snapshots()
        self.snap_box["values"] = [f"{s['created'].replace('T', ' ')}  {s['label']}" for s in self.snaps]
        for i, s in enumerate(self.snaps):
            if s["snap_id"] == snap_id:
                self.snap_box.current(i)

    def _switch(self, _e=None):
        i = self.snap_box.current()
        if i >= 0:
            self.snapshot = self.store.load_snapshot(self.snaps[i]["snap_id"])
            self.current = None
            self.refresh()

    def refresh(self):
        self.view = nr.build_view(self.snapshot, self.store)
        self.raw = {r["id"]: r for r in self.snapshot["records"]}
        self.by_id = {v["id"]: v for v in self.view}
        for k, b in self.tiles.items():
            n = sum(1 for v in self.view if nr.in_bucket(v, k))
            b.config(text=f"{n}  {self.tile_labels[k]}", bg="#cfe8ff" if k == self.bucket else "#f0f0f0")
        s, e = self.snapshot.get("start"), self.snapshot.get("end")
        self.range_lbl.config(text=(f"Audit range {nr.fmt_date(s)} – {nr.fmt_date(e)}" if s else "All dates")
                              + f"   ({self.snapshot.get('outside_range', 0)} outside range)")
        self.rep.delete(*self.rep.get_children())
        for v in self.view:
            for r in nr.report_rows([v]):
                self.rep.insert("", "end", iid=v["id"], values=r)
        self.fill()
        self._show(self.current if self.current in self.by_id else None)

    def select_bucket(self, k):
        self.bucket = k
        for key, b in self.tiles.items():
            b.config(bg="#cfe8ff" if key == k else "#f0f0f0")
        self.nb.select(0)
        self.fill()

    def clear_filters(self):
        for k, var in self.f.items():
            var.set("" if k in ("start", "end") else "All")
        self.fill()

    def fill(self):
        args = {k: ("" if v.get() == "All" else v.get().strip()) for k, v in self.f.items()}
        for k in ("start", "end"):
            if args[k] and not nr.fmt_date(args[k]):
                self.msg.config(text="Enter filter dates as MM/DD/YYYY.")
                return
        rows = nr.filter_view(self.view, self.bucket, **args)
        self.tree.delete(*self.tree.get_children())
        for v in rows:
            tag = ("reconsider",) if v["status"] == nr.R_RECONSIDER else \
                ("restricted",) if v["nfa_class"] in nr.RESTRICTED_CLASSES else ()
            self.tree.insert("", "end", iid=v["id"], tags=tag, values=(
                nr.fmt_date(v["disposition_date"]) or v["disposition_date"], v["period"], v["manufacturer"],
                v["model"], v["type"], v["caliber"], v["serial"], v["category_label"], v["format"],
                v["method"], v["status"]))
        if self.current and self.tree.exists(self.current):
            self.tree.selection_set(self.current)
        self.msg.config(text=f"{len(rows)} record(s) shown — {self.tile_labels.get(self.bucket, '')}")

    def _on_select(self):
        sel = self.tree.selection()
        if sel and sel[0] != self.current:
            self._show(sel[0])

    def _show(self, rid):
        self.current = rid
        v = self.by_id.get(rid)
        self.info.config(state="normal")
        self.info.delete("1.0", "end")
        self.notes.delete("1.0", "end")
        rev = (v or {}).get("review") or {}
        for k, var in self.dec.items():
            var.set(k in rev.get("decisions", []))
        self.o["format"].set(rev.get("format") or "(keep)")
        self.o["nfa_class"].set(rev.get("nfa_class") or "(keep)")
        self.o["registration"].set(rev.get("registration", nr.REG_UNVERIFIED))
        self.o["stage"].set(rev.get("stage", nr.STAGE_NONE))
        editable = bool(v) and v["auto_category"] not in nr.EXCLUDED_CATEGORIES
        self.save_btn.config(state="normal" if editable else "disabled")
        self.rev_btn.config(state="normal" if editable and rev else "disabled")
        if not v:
            self.info.insert("end", "Select a record to review it.")
        else:
            lines = [
                f"A&D disposition date: {nr.fmt_date(v['disposition_date']) or v['disposition_date'] or '—'}  {v['period']}",
                f"Manufacturer / importer: {v['manufacturer']}    Model: {v['model']}",
                f"Firearm type: {v['type'] or '(blank)'}  [{v['nfa_class']}]    Caliber / gauge: {v['caliber']}",
                f"Serial number: {v['serial']}    Transaction: {v['transaction'] or '—'}",
                f"A&D source: page {v['ad_page']}, row {v['ad_row']}    Record ID: {v['id']}",
                f"Category: {v['category_label']}",
                f"Format: {v['format']}    Method: {v['method']}    Review: {v['status']}"
                + (f"    4473 revision: {v['revision']}" if v["revision"] else ""),
                f"Documentation status: {v['documentation']}",
            ]
            if v["form4_absence"]:
                lines.append(f"Form 4: {v['form4_absence']}")
            lines += [f"• {x}" for x in [v["class_note"], *v["conflicts"], *v["issues"], *v["evidence"]] if x]
            if v["status"] == nr.R_RECONSIDER:
                lines.append("EVIDENCE CHANGED since the last review. Check the documents and save again.")
            if rev:
                lines.append(f"Last review: {rev['timestamp']}    Notes: {rev.get('notes') or '—'}")
            lines.append("In reviewed report." if v["in_report"] else "Not in report: " + "; ".join(v["blockers"]))
            self.info.insert("end", "\n".join(lines))
            self.notes.insert("end", rev.get("notes", ""))
        self.info.config(state="disabled")
        self._fill_docs()

    def _fill_docs(self):
        self.doc_list.delete(0, "end")
        v = self.by_id.get(self.current)
        self.docs = []
        if not v:
            return
        self.docs = list(v["docs"]) + self.store.attachments(v["id"])
        chosen = {e.get("key") for e in (v.get("review") or {}).get("evidence", [])}
        have = {d["key"] for d in self.docs}
        for d in self.snapshot.get("handwritten_pool", []):
            if d["key"] not in have and (self.show_pool.get() or d["key"] in chosen):
                self.docs.append(d)
        for i, d in enumerate(self.docs):
            self.doc_list.insert("end", f"{d['label']} — {d['name']}")
            if d["key"] in chosen:
                self.doc_list.selection_set(i)

    # ── actions ──
    def _open(self, path, page=None):
        try:
            open_local(path, page)
        except Exception as exc:
            messagebox.showerror("Open file", str(exc), parent=self)

    def open_doc(self):
        if not self.docs:
            messagebox.showinfo("Open Original PDF", "No supporting document is linked to this record.", parent=self)
            return
        sel = self.doc_list.curselection()
        d = self.docs[sel[0] if sel else 0]
        self._open(d["path"], d.get("page"))

    def open_ad(self):
        v = self.by_id.get(self.current)
        if v:
            self._open(v["ad_path"], v["ad_page"])

    def add_doc(self, path=None):
        if not self.current:
            return
        path = path or filedialog.askopenfilename(parent=self, title="Add supporting document")
        if not path:
            return
        keep = {self.docs[i]["key"] for i in self.doc_list.curselection()}
        try:
            keep.add(self.store.add_attachment(self.current, path)["key"])
        except OSError as exc:
            messagebox.showerror("Add document", str(exc), parent=self)
            return
        self._fill_docs()
        self.doc_list.selection_clear(0, "end")
        for i, d in enumerate(self.docs):
            if d["key"] in keep:
                self.doc_list.selection_set(i)

    def save(self):
        rec = self.raw.get(self.current)
        if not rec:
            return
        opt = {k: ("" if v.get() == "(keep)" else v.get()) for k, v in self.o.items()}
        try:
            self.store.save_review(
                rec, [k for k, v in self.dec.items() if v.get()], self.notes.get("1.0", "end").strip(),
                evidence=[self.docs[i] for i in self.doc_list.curselection()], doc_format=opt["format"],
                nfa_class=opt["nfa_class"], registration=opt["registration"], stage=opt["stage"])
        except ValueError as exc:
            messagebox.showwarning("Review not saved", str(exc), parent=self)
            return
        self.refresh()
        self.msg.config(text="Review saved locally.")

    def reverse(self):
        if self.current and messagebox.askyesno(
                "Reverse review", "Remove this manual review? Its history is kept.", parent=self):
            self.store.reverse(self.current)
            self.refresh()

    def show_history(self):
        if not self.current:
            return
        win = tk.Toplevel(self)
        win.title("Review history")
        t = tk.Text(win, width=100, height=24, wrap="word")
        t.pack(fill="both", expand=True)
        for h in self.store.history(self.current):
            dec = ", ".join(nr.DECISIONS.get(d, d) for d in h.get("decisions", []))
            refs = ", ".join(e.get("name", "") for e in h.get("evidence", []))
            t.insert("end", f"{h['timestamp']}  {h['action'].upper()}\n  {dec}\n  {h.get('registration', '')}  "
                            f"{h.get('stage', '')}\n  Evidence: {refs or '—'}\n  Notes: {h.get('notes') or '—'}\n\n")
        t.config(state="disabled")

    def _rows(self, selected=False):
        rows = nr.report_rows(self.view, self.rep.selection() if selected else None)
        if not rows:
            messagebox.showinfo("Reviewed report", "No reviewed report rows to export.", parent=self)
        return rows

    def copy(self, selected=False):
        rows = self._rows(selected)
        if rows:
            self.clipboard_clear()
            self.clipboard_append(nr.to_tsv(rows))
            self.update()
            self.msg.config(text=f"Copied {len(rows)} row(s). Paste into Excel or Google Sheets.")

    def export_csv(self, path=None):
        rows = self._rows()
        if not rows:
            return
        path = path or filedialog.asksaveasfilename(parent=self, defaultextension=".csv",
                                                    initialfile="nfa_reviewed_report.csv", filetypes=[("CSV", "*.csv")])
        if path:
            with open(path, "w", encoding="utf-8-sig", newline="") as fh:
                fh.write(nr.to_csv(rows))
            self.msg.config(text=f"Saved {len(rows)} row(s) to {path}")

    def print_report(self):
        rows = self._rows()
        if rows:
            fd, path = tempfile.mkstemp(prefix="nfa_report_", suffix=".html")
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(nr.to_printable_html(rows, auto_print=True))
            webbrowser.open(Path(path).as_uri())

    def mark(self, stage):
        ids = list(self.rep.selection()) or list(self.rep.get_children())
        if ids and messagebox.askyesno("Report status", f"Mark {len(ids)} row(s) as '{stage}'?", parent=self):
            for i in ids:
                self.store.set_stage(self.raw[i], stage)
            self.refresh()

    def _about(self):
        win = tk.Toplevel(self)
        win.title("Purpose & references")
        ttk.Label(win, text=nr.PURPOSE, wraplength=520, padding=10).pack()
        for name, url in nr.REFERENCES:
            ttk.Button(win, text=name, command=lambda u=url: webbrowser.open(u)).pack(fill="x", padx=10, pady=3)
