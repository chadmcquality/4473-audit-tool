"""Local-only independent incoming serial verification."""
import os
import sys
import sqlite3
import tkinter as tk
from tkinter import ttk, messagebox
from pathlib import Path
from datetime import datetime
import json


def log_path():
    return Path(os.environ.get('LOCALAPPDATA', str(Path.home()))) / 'PawnCo' / 'Incoming Firearm Checks' / 'checks.sqlite3'


def save_check(rows, entered, initials, store='', path=None):
    initials = initials.strip().upper()
    if not initials or not rows or len(rows) != len(entered):
        raise ValueError('Complete all entries and employee initials.')
    if any(not s.strip() or '\n' in s or '\r' in s for _, s in rows) or any(not s.strip() or '\n' in s or '\r' in s for s in entered):
        raise ValueError('Enter one serial per row.')
    results = [dict(name=name, expected=expected, entered=actual, match=expected.strip().upper() == actual.strip().upper()) for (name, expected), actual in zip(rows, entered)]
    path = Path(path or log_path())
    path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(path) as db:
        db.execute('CREATE TABLE IF NOT EXISTS checks (id INTEGER PRIMARY KEY, timestamp TEXT NOT NULL, employee TEXT NOT NULL, store TEXT NOT NULL, results TEXT NOT NULL)')
        db.execute('INSERT INTO checks(timestamp,employee,store,results) VALUES (?,?,?,?)', (datetime.now().astimezone().isoformat(), initials, store, json.dumps(results)))
    return results


class IncomingCheck(tk.Toplevel):
    def __init__(self, parent, settings):
        super().__init__(parent)
        self.title('Incoming Firearm Check')
        self.geometry('650x460')
        self.minsize(470, 320)
        self.transient(parent)
        self.settings = settings
        self.rows = []
        self.expected = []
        self.protocol('WM_DELETE_WINDOW', self.close)
        self.setup()

    def close(self):
        if self.expected or any(s.get() for _, s, _ in self.rows):
            if not messagebox.askyesno('Discard check?', 'Close without saving this unfinished check?', parent=self):
                return
        self.destroy()

    def layout(self, title, subtitle):
        for w in self.winfo_children(): w.destroy()
        ttk.Label(self, text=title, font=('Segoe UI', 15, 'bold')).pack(pady=(10, 3))
        ttk.Label(self, text=subtitle, wraplength=440).pack(pady=(0, 8))
        self.footer = ttk.Frame(self)
        self.footer.pack(side='bottom', fill='x', padx=12, pady=10)
        wrap = ttk.Frame(self); wrap.pack(fill='both', expand=True, padx=12)
        canvas = tk.Canvas(wrap, highlightthickness=0)
        scroll = ttk.Scrollbar(wrap, orient='vertical', command=canvas.yview)
        canvas.configure(yscrollcommand=scroll.set)
        scroll.pack(side='right', fill='y'); canvas.pack(side='left', fill='both', expand=True)
        self.body = ttk.Frame(canvas)
        item = canvas.create_window((0,0), window=self.body, anchor='nw')
        self.body.bind('<Configure>', lambda e: canvas.configure(scrollregion=canvas.bbox('all')))
        canvas.bind('<Configure>', lambda e: canvas.itemconfigure(item, width=e.width))
        self.body.columnconfigure(1, weight=1)

    def setup(self):
        self.rows = []; self.expected = []
        self.layout('Incoming Firearm Check', 'Paste each serial from your computer. Names are optional; use them to identify each row.')
        ttk.Button(self.footer, text='Add firearm', command=self.add).pack(side='left')
        ttk.Button(self.footer, text='Verify →', command=self.verify).pack(side='right')
        self.add()

    def add(self):
        i = len(self.rows)+1
        frame = ttk.LabelFrame(self.body, text=f'Firearm {i}', padding=6)
        frame.pack(fill='x', pady=4)
        frame.columnconfigure(1, weight=1)
        name, serial = tk.StringVar(), tk.StringVar()
        ttk.Label(frame, text='Name (optional)').grid(row=0,column=0,sticky='w')
        ttk.Entry(frame,textvariable=name).grid(row=0,column=1,columnspan=2,sticky='ew',padx=5)
        ttk.Label(frame,text='Serial number').grid(row=1,column=0,sticky='w')
        ttk.Entry(frame,textvariable=serial,state='readonly').grid(row=1,column=1,sticky='ew',padx=5,pady=4)
        ttk.Button(frame,text='Paste',command=lambda: self.paste(serial)).grid(row=1,column=2)
        self.rows.append((name,serial,frame))
        ttk.Button(frame,text='Remove',command=lambda: self.remove(frame)).grid(row=2,column=2)

    def remove(self, frame):
        if len(self.rows)==1: return
        self.rows = [r for r in self.rows if r[2] != frame]; frame.destroy()
        for i, (_,_,f) in enumerate(self.rows,1): f.configure(text=f'Firearm {i}')

    def paste(self, var):
        try: value = self.clipboard_get().strip()
        except tk.TclError: value = ''
        if not value or '\n' in value or '\r' in value or '\t' in value:
            messagebox.showerror('Invalid clipboard','Copy exactly one serial number.',parent=self); return
        var.set(value)

    def verify(self):
        rows = [(n.get().strip(),s.get()) for n,s,_ in self.rows]
        if any(not s for _,s in rows):
            messagebox.showerror('Missing serial','Paste a serial for every firearm.',parent=self); return
        self.expected = rows; self.rows = []
        self.layout('Verify physical serial numbers','Read each physical serial and type it manually. Original serials are hidden.')
        self.entries = []
        for i,(name,_) in enumerate(rows,1):
            ttk.Label(self.body,text=f'{i}. {name or "Firearm"}',wraplength=220).grid(row=i,column=0,sticky='w',pady=6,padx=4)
            entry = ttk.Entry(self.body)
            for event in ('<<Paste>>','<<PasteSelection>>','<<Drop>>','<Control-v>','<Control-V>','<Shift-Insert>','<Button-2>','<Button-3>','<Command-v>'):
                try: entry.bind(event,lambda e:'break')
                except tk.TclError: pass
            entry.grid(row=i,column=1,sticky='ew',padx=4); self.entries.append(entry)
        ttk.Label(self.footer,text='Employee initials:').pack(side='left')
        self.initials = ttk.Entry(self.footer,width=8); self.initials.pack(side='left',padx=6)
        self.submit = ttk.Button(self.footer,text='Check & save',command=self.finish); self.submit.pack(side='right')
        self.entries[0].focus_set()

    def finish(self):
        try: results = save_check(self.expected,[e.get() for e in self.entries],self.initials.get(),self.settings.get('store_name',''))
        except (ValueError,OSError,sqlite3.Error) as e:
            messagebox.showerror('Not saved',str(e),parent=self); return
        # Also append a PII-free event to the shared Google Drive / network folder
        # so multi-PC daily coverage can see this incoming check.
        shared = (self.settings.get('shared_audit_folder') or '').strip()
        shared_note = ''
        if shared:
            try:
                _root = Path(__file__).resolve().parent
                if str(_root / 'parsers') not in sys.path:
                    sys.path.insert(0, str(_root / 'parsers'))
                from activity_ledger import write_incoming_event
                path = write_incoming_event(shared, self.settings.get('store_name',''), self.initials.get(), results)
                shared_note = ' Shared ledger updated.' if path else ' Shared ledger folder could not be written.'
            except Exception:
                shared_note = ' Shared ledger write skipped.'
        else:
            shared_note = ' Set Shared Audit Folder in Settings to sync across PCs.'
        self.expected = []
        self.layout('Verification saved','All results, including mismatches, are saved locally.' + shared_note)
        for i,r in enumerate(results,1):
            ttk.Label(self.body,text=f'{i}. {r["name"] or "Firearm"}: '+('MATCH' if r['match'] else 'MISMATCH — review required'),foreground='green' if r['match'] else 'red',wraplength=430).pack(anchor='w',pady=5)
        ttk.Button(self.footer,text='New check',command=self.setup).pack(side='left')
        ttk.Button(self.footer,text='Close',command=self.destroy).pack(side='right')
