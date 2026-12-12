"""
4473 / A&D Audit Tool - Desktop App

Fully local -- no network calls, no data leaves this machine.
"""

import sys
import os
import webbrowser
import threading
import queue
import time
import traceback
from datetime import datetime
from pathlib import Path

import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from tkinter import simpledialog


SCRIPT_DIR = Path(__file__).parent
sys.path.insert(0, str(SCRIPT_DIR / "parsers"))

APP_DIR = Path(sys.executable).parent if getattr(sys, "frozen", False) else SCRIPT_DIR

from ad_book_parser import parse_ad_book
from form4473_parser import parse_4473
from form4_parser import parse_form4
from audit_engine import run_audit
from batch_summary import build_batch_summary, detect_ad_date_bounds
from report_generator import generate_report
from batch_filter import filter_and_resolve

sys.path.insert(0, str(SCRIPT_DIR / "config"))
from settings_manager import (
    load_settings, save_settings, check_password, check_recovery_pin,
    set_password, set_recovery_pin, factory_password_hint,
)
from audit_log import write_audit_log, check_coverage
from updater import check_for_update, download_and_replace, launch_updater_and_exit

from incoming_check import IncomingCheck
from audit_recovery import Project, isolated, Cancelled, ReusableWorker, ParallelWorkers
from gunbook_beta_ui import GunBookBetaHub
from activity_coverage_ui import ActivityCoverageWindow
from activity_ledger import (
    write_outgoing_verification_event,
    write_bulk_audit_event,
    write_ffl_verify_event,
)
from setup_wizard import SetupWizard
from license_manager import (
    evaluate_license,
    save_license_key_file,
    parse_license,
    license_status,
    needs_setup,
)

VERSION = "v1.3.45"
US_STATE_CODES = tuple("AL AK AZ AR CA CO CT DE FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY DC".split())

# ── colours — dark high-tech theme ──────────────────────────────────────────
C_GREEN   = "#00d4aa"       # cyan-green accent
C_BLUE    = "#4fa3e3"       # electric blue
C_RED     = "#ff4757"       # alert red
C_DARK    = "#e8eaf0"       # light text on dark bg
C_GREY    = "#7f8c9a"       # muted text
C_BG      = "#0d1117"       # near-black background
C_CARD    = "#161b22"       # card surface
C_BORDER  = "#30363d"       # subtle borders
C_PURPLE  = "#bd93f9"       # purple accent (NICS)
C_GOLD    = "#f39c12"       # warning amber


# ╔══════════════════════════════════════════════════════╗
# ║          Serial Verification Window                  ║
# ╚══════════════════════════════════════════════════════╝
class SerialVerificationWindow(tk.Toplevel):
    """
    Modal window for physical serial number verification.

    Shows ALL unverified firearms as a list so the employee can pick
    whichever one they are holding -- no forced order. Each firearm shows
    Make / Model / Type / Caliber only (NO serial number visible).
    Clicking one opens the entry screen for that specific firearm.
    """

    MAX_ATTEMPTS = 5

    def __init__(self, parent, firearms_to_verify: list):
        super().__init__(parent)
        self.title("Serial Number Verification")
        self.geometry("600x560")
        self.resizable(False, False)
        self.grab_set()
        self.focus_force()

        self.firearms     = firearms_to_verify
        self.verifications = []
        # track per-firearm: None = pending, dict = done
        self.results_map  = {i: None for i in range(len(firearms_to_verify))}
        self.current_idx  = None   # which firearm is open for entry
        self.attempts     = 0

        self._build_ui()
        self.protocol("WM_DELETE_WINDOW", self._on_close_attempt)
        self._show_list()

    def _on_close_attempt(self):
        """Block silent skip via window X while items remain unverified."""
        pending = sum(1 for v in self.results_map.values() if v is None)
        if pending:
            if not messagebox.askyesno(
                "Verification incomplete",
                f"{pending} item(s) still need verification.\n\n"
                "Closing now will leave those serial/checks unfinished and they "
                "will NOT count as completed coverage.\n\n"
                "Close anyway?",
                parent=self,
            ):
                return
        self.grab_release()
        self.destroy()

    # ── top-level layout ──────────────────────────────────────────────────────
    def _build_ui(self):
        self.header = tk.Label(self, text="Physical Serial Number Verification",
                               font=("Segoe UI", 14, "bold"))
        self.header.pack(pady=(16, 2))
        self.subheader = tk.Label(self,
                                  text="Select a firearm you are holding to verify its serial number.",
                                  font=("Segoe UI", 9), fg=C_GREY)
        self.subheader.pack(pady=(0, 8))

        self.counter_label = tk.Label(self, text="", font=("Segoe UI", 10, "bold"), fg=C_BLUE)
        self.counter_label.pack()

        # ── LIST FRAME ────────────────────────────────────────────────────────
        self.list_frame = tk.Frame(self)

        tk.Label(self.list_frame, text="Click a firearm to verify it:",
                 font=("Segoe UI", 10, "bold")).pack(anchor="w", padx=20, pady=(8, 4))

        canvas_wrap = tk.Frame(self.list_frame)
        canvas_wrap.pack(fill="both", expand=True, padx=16, pady=4)

        self.canvas = tk.Canvas(canvas_wrap, highlightthickness=0)
        scrollbar = ttk.Scrollbar(canvas_wrap, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=scrollbar.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        self.list_inner = tk.Frame(self.canvas)
        self.canvas_window = self.canvas.create_window((0, 0), window=self.list_inner, anchor="nw")
        self.list_inner.bind("<Configure>",
                             lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>",
                         lambda e: self.canvas.itemconfig(self.canvas_window, width=e.width))

        self.done_btn_list = tk.Button(
            self.list_frame, text="✓ Complete — View Report",
            font=("Segoe UI", 11, "bold"), bg=C_GREEN, fg="white",
            width=24, state="disabled", command=self._done
        )
        self.done_btn_list.pack(pady=10)

        # ── ENTRY FRAME ───────────────────────────────────────────────────────
        self.entry_frame = tk.Frame(self)

        self.back_btn = tk.Button(self.entry_frame, text="← Back to list",
                                  font=("Segoe UI", 9), fg=C_BLUE,
                                  relief="flat", cursor="hand2",
                                  command=self._show_list)
        self.back_btn.pack(anchor="w", padx=20, pady=(8, 0))

        self.entry_desc  = tk.Label(self.entry_frame, text="",
                                    font=("Segoe UI", 12, "bold"),
                                    wraplength=520, justify="center")
        self.entry_desc.pack(pady=(12, 4))
        self.entry_txn   = tk.Label(self.entry_frame, text="",
                                    font=("Segoe UI", 9), fg=C_GREY)
        self.entry_txn.pack()

        ttk.Separator(self.entry_frame).pack(fill="x", padx=24, pady=10)

        self._prompt_label = tk.Label(self.entry_frame, text="Enter serial number from firearm:",
                 font=("Segoe UI", 10))
        self._prompt_label.pack()
        self._form_date_hint = tk.Label(self.entry_frame, text="",
                 font=("Segoe UI", 9), fg="#0969da", wraplength=480)
        self._form_date_hint.pack(pady=(0, 2))
        self.serial_entry = tk.Entry(self.entry_frame, font=("Segoe UI", 15, "bold"),
                                     justify="center", width=28)
        self.serial_entry.pack(pady=6)
        self.serial_entry.bind("<Return>", lambda e: self._submit())

        init_row = tk.Frame(self.entry_frame)
        init_row.pack(pady=4)
        tk.Label(init_row, text="Employee initials:",
                 font=("Segoe UI", 10)).pack(side="left", padx=(0, 8))
        self.initials_entry = tk.Entry(init_row, font=("Segoe UI", 12, "bold"),
                                       justify="center", width=6)
        self.initials_entry.pack(side="left")

        self.submit_btn = tk.Button(
            self.entry_frame, text="Submit  ↵",
            font=("Segoe UI", 11, "bold"),
            bg=C_BLUE, fg="white", width=18, command=self._submit
        )
        self.submit_btn.pack(pady=10)

        self.result_label   = tk.Label(self.entry_frame, text="",
                                       font=("Segoe UI", 13, "bold"))
        self.result_label.pack(pady=4)
        self.attempts_label = tk.Label(self.entry_frame, text="",
                                       font=("Segoe UI", 9), fg=C_GREY)
        self.attempts_label.pack()

        self.action_frame = tk.Frame(self.entry_frame)
        self.action_frame.pack(pady=6)

        self.retry_btn = tk.Button(self.action_frame, text="Try Again",
                                   font=("Segoe UI", 10), width=12,
                                   command=self._retry)
        self.no_match_btn = tk.Button(self.action_frame,
                                      text="Record as NO MATCH →",
                                      font=("Segoe UI", 9), fg=C_RED, width=22,
                                      command=self._record_no_match)
        self.back_after_btn = tk.Button(self.action_frame,
                                        text="← Back to list",
                                        font=("Segoe UI", 10, "bold"),
                                        bg=C_GREEN, fg="white", width=18,
                                        command=self._show_list)

        # ── NICS CHECK FRAME ─────────────────────────────────────────────────
        self.nics_frame = tk.Frame(self)

        self.nics_back_btn = tk.Button(self.nics_frame, text="← Back to list",
                                       font=("Segoe UI", 9), fg=C_BLUE,
                                       relief="flat", cursor="hand2",
                                       command=self._show_list)
        self.nics_back_btn.pack(anchor="w", padx=20, pady=(8, 0))

        self.nics_header = tk.Label(self.nics_frame, text="",
                                    font=("Segoe UI", 12, "bold"), wraplength=540)
        self.nics_header.pack(pady=(10, 2))

        self.nics_sub = tk.Label(self.nics_frame, text="",
                                 font=("Segoe UI", 9), fg="#444", wraplength=520)
        self.nics_sub.pack(pady=(0, 8))

        ttk.Separator(self.nics_frame).pack(fill="x", padx=24, pady=6)

        tk.Label(self.nics_frame,
                 text="Paste the NICS website result below using the Paste from Clipboard button, then click Check:",
                 font=("Segoe UI", 10)).pack(pady=(2, 4))

        nics_text_frame = tk.Frame(self.nics_frame)
        nics_text_frame.pack(fill="x", padx=20, pady=2)
        self.nics_text = tk.Text(nics_text_frame, height=7, font=("Segoe UI", 9),
                                 wrap="word", relief="solid", bd=1)
        nics_scroll = ttk.Scrollbar(nics_text_frame, orient="vertical",
                                    command=self.nics_text.yview)
        self.nics_text.configure(yscrollcommand=nics_scroll.set)
        # Paste-only evidence box: employees cannot type/edit NICS evidence manually.
        # Content can only be loaded by the Paste from Clipboard button below.
        self.nics_text.bind("<Key>", lambda e: "break")
        self.nics_text.bind("<<Paste>>", lambda e: "break")
        self.nics_text.bind("<<Cut>>", lambda e: "break")
        self.nics_text.bind("<Button-2>", lambda e: "break")
        self.nics_text.pack(side="left", fill="both", expand=True)
        nics_scroll.pack(side="right", fill="y")

        nics_btn_row = tk.Frame(self.nics_frame)
        nics_btn_row.pack(pady=6)
        tk.Button(nics_btn_row, text="📋 Paste from Clipboard",
                  font=("Segoe UI", 10), width=20, cursor="hand2",
                  command=self._nics_paste_clipboard).pack(side="left", padx=6)
        tk.Button(nics_btn_row, text="✓ Check",
                  font=("Segoe UI", 10, "bold"), width=10,
                  bg="#6f42c1", fg="white", cursor="hand2",
                  command=self._nics_submit).pack(side="left", padx=6)
        tk.Button(nics_btn_row, text="✕ Clear",
                  font=("Segoe UI", 10), width=8, cursor="hand2",
                  command=lambda: (self.nics_text.delete("1.0", tk.END),
                                   self.nics_result.config(text=""),
                                   self.nics_status_header.config(text=""))).pack(side="left", padx=6)

        # Initials for NICS check
        nics_init_row = tk.Frame(self.nics_frame)
        nics_init_row.pack(pady=2)
        tk.Label(nics_init_row, text="Employee initials:",
                 font=("Segoe UI", 10)).pack(side="left", padx=(0, 8))
        self.nics_initials = tk.Entry(nics_init_row, font=("Segoe UI", 12, "bold"),
                                      justify="center", width=6)
        self.nics_initials.pack(side="left")

        # Bold status header — shown large when result has critical issues
        self.nics_status_header = tk.Label(self.nics_frame, text="",
                                           font=("Segoe UI", 14, "bold"),
                                           wraplength=520)
        self.nics_status_header.pack(pady=(10, 2), padx=20, fill="x")

        self.nics_result = tk.Label(self.nics_frame, text="",
                                    font=("Segoe UI", 10), wraplength=520,
                                    justify="left", anchor="nw")
        self.nics_result.pack(pady=6, padx=20, fill="both", expand=True)

        self.nics_back_after = tk.Button(self.nics_frame, text="← Back to list",
                                         font=("Segoe UI", 10, "bold"),
                                         bg=C_GREEN, fg="white", width=18,
                                         command=self._show_list)
        self.nics_back_after.pack_forget()

        # ── QUESTION FRAME (alien doc: is this a permanent resident card?) ────
        self.question_frame = tk.Frame(self)

        self.q_back_btn = tk.Button(self.question_frame, text="← Back to list",
                                    font=("Segoe UI", 9), fg=C_BLUE,
                                    relief="flat", cursor="hand2",
                                    command=self._show_list)
        self.q_back_btn.pack(anchor="w", padx=20, pady=(8, 0))

        self.q_desc = tk.Label(self.question_frame, text="",
                                font=("Segoe UI", 12, "bold"),
                                wraplength=520, justify="center")
        self.q_desc.pack(pady=(14, 6))

        self.q_context = tk.Label(self.question_frame, text="",
                                   font=("Segoe UI", 10), fg="#444",
                                   wraplength=500, justify="center")
        self.q_context.pack(pady=(0, 10))

        ttk.Separator(self.question_frame).pack(fill="x", padx=24, pady=8)

        tk.Label(self.question_frame,
                 text="Is the document presented a Permanent Resident Card (Green Card)?",
                 font=("Segoe UI", 11, "bold"), wraplength=500).pack(pady=10)

        q_btn_row = tk.Frame(self.question_frame)
        q_btn_row.pack(pady=8)

        self.q_yes_btn = tk.Button(
            q_btn_row, text="✓  Yes — Permanent Resident Card",
            font=("Segoe UI", 11, "bold"), bg=C_GREEN, fg="white",
            width=28, cursor="hand2", command=self._alien_doc_is_green_card
        )
        self.q_yes_btn.pack(pady=4)

        self.q_no_btn = tk.Button(
            q_btn_row, text="✗  No — Other Document Type",
            font=("Segoe UI", 11, "bold"), bg=C_RED, fg="white",
            width=28, cursor="hand2", command=self._alien_doc_not_green_card
        )
        self.q_no_btn.pack(pady=4)

    # ── view switching ────────────────────────────────────────────────────────
    def _show_list(self):
        self.entry_frame.pack_forget()
        self.question_frame.pack_forget()
        self.nics_frame.pack_forget()
        self._rebuild_list()
        self.list_frame.pack(fill="both", expand=True)
        self._update_counter()

    def _show_entry(self, idx: int):
        self.list_frame.pack_forget()
        self.question_frame.pack_forget()
        self.current_idx = idx
        self.attempts    = 0
        fa      = self.firearms[idx]
        fa_type = fa.get("type", "serial")

        # Alien doc: show the Yes/No question first before the date entry
        if fa_type == "alien_doc":
            country = fa.get("country", "Non-US")
            an      = fa.get("alien_number", "")
            self.q_desc.config(text="Non-US Citizenship — Document Verification")
            self.q_context.config(
                text=f"Box 19 shows non-US citizen (Country: {country}).\n"
                     f"Box 20 recorded alien/admission number: {an or '(none recorded)'}.\n\n"
                     f"Physically inspect the document the buyer presented."
            )
            self.question_frame.pack(fill="both", expand=True)
            self._update_counter()
            return

        # Form 4 verify: if the Form 4 was readable, auto-verify now
        if fa_type == "form4_verify":
            if fa.get("f4_readable"):
                # Auto-verified — no manual step needed
                ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                fw_desc = " / ".join(filter(None, [fa.get("make"), fa.get("model"), fa.get("firearm_type"), fa.get("caliber")])) or "NFA Item"
                record = {
                    "type":             "form4_verify",
                    "txn":              fa.get("txn", ""),
                    "date":             fa.get("date", ""),
                    "firearm_desc":     fw_desc,
                    "serial_on_4473":   fa.get("serial_on_4473", ""),
                    "serial_entered":   fa.get("f4_serial", ""),
                    "f4_serial":        fa.get("f4_serial", ""),
                    "match":            True,
                    "auto_verified":    True,
                    "employee":         "AUTO",
                    "timestamp":        ts,
                    "attempts":         0,
                }
                self.results_map[idx] = record
                self.verifications.append(record)
                self._show_list()
                return
            # Not readable — need two-step manual entry
            # Show the first step entry screen with custom prompt
            fw_desc = " / ".join(filter(None, [fa.get("make"), fa.get("model"), fa.get("firearm_type"), fa.get("caliber")])) or "NFA Item"
            desc   = f"NFA Item: {fw_desc}"
            prompt = "Step 1 of 2 — Enter serial number from the physical NFA firearm:"
            self.entry_desc.config(text=desc)
            self.entry_txn.config(text=f"Transaction: {fa.get('txn','')}  |  Date: {fa.get('date','')}")
            if hasattr(self, "_prompt_label"):
                self._prompt_label.config(text=prompt)
            if hasattr(self, "_form_date_hint"):
                self._form_date_hint.config(
                    text="A second step will ask for the serial from the Form 4 document.",
                    fg="#0969da"
                )
            self.serial_entry.config(state="normal")
            self.serial_entry.delete(0, tk.END)
            self.initials_entry.delete(0, tk.END)
            self.submit_btn.config(state="normal")
            self.result_label.config(text="")
            self.attempts_label.config(text="")
            for w in self.action_frame.winfo_children():
                w.pack_forget()
            self.entry_frame.pack(fill="both", expand=True)
            self.serial_entry.focus_set()
            self._update_counter()
            self._f4_step = 1          # track which step we're on
            self._f4_physical_serial = ""
            return
        self._f4_step = None

        # NICS check — show the paste frame instead of the serial entry frame
        if fa_type == "nics_check":
            self.list_frame.pack_forget()
            self.entry_frame.pack_forget()
            self.question_frame.pack_forget()
            ntn = fa.get("ntn", "")
            buyer = fa.get("buyer_name", "")
            self.nics_header.config(
                text=f"NICS Verification — NTN: {ntn}  |  {fa.get('txn','')}  |  {fa.get('date','')}"
            )
            self.nics_sub.config(
                text=f"Buyer: {buyer}    Box 27a: {fa.get('box27a','')}    "
                     f"Box 27c recorded: {fa.get('box27c','')}    "
                     f"Box 36 transfer: {fa.get('box36','(not yet transferred)')}"
            )
            # Always reset so employee can re-check / correct
            self.nics_text.delete("1.0", tk.END)
            self.nics_initials.delete(0, tk.END)
            self.nics_result.config(text="")
            self.nics_status_header.config(text="")
            self.nics_back_after.pack_forget()
            self.nics_frame.pack(fill="both", expand=True)
            self.nics_text.focus_set()
            self._update_counter()
            return
        if fa_type == "cwp":
            pt   = fa.get("permit_type", "CWP")
            pn   = fa.get("permit_number", "")
            desc = f"CWP / Permit: {pt}" + (f"  —  #{pn}" if pn else "")
            prompt = "Enter expiration date from CWP card  (MM/DD/YYYY):"
        elif fa_type == "alien_doc":
            country = fa.get("country", "Non-US")
            an      = fa.get("alien_number", "")
            desc    = f"Alien/Admission #: {an}  |  Country: {country}"
            prompt  = "Enter expiration date from document  (MM/DD/YYYY):"
        else:
            desc   = " / ".join(filter(None, [
                fa.get("make"), fa.get("model"),
                fa.get("firearm_type"), fa.get("caliber")
            ])) or "(no description)"
            prompt = "Enter serial number from firearm:"

        self.entry_desc.config(text=desc)
        self.entry_txn.config(text=f"Transaction: {fa.get('txn','')}  |  Date: {fa.get('date','')}")
        if hasattr(self, "_prompt_label"):
            self._prompt_label.config(text=prompt)
        # CRITICAL: must set state=normal BEFORE calling delete — Tkinter
        # silently ignores delete() on a disabled Entry widget, leaving the
        # previous serial number still visible when the CWP date screen opens.
        self.serial_entry.config(state="normal")
        self.serial_entry.delete(0, tk.END)
        self.initials_entry.delete(0, tk.END)
        self.submit_btn.config(state="normal")
        self.result_label.config(text="")
        self.attempts_label.config(text="")
        # Show the date that was recorded on the 4473 as a hint for CWP/alien
        if hasattr(self, "_form_date_hint"):
            exp_on_form = fa.get("expiration_on_form", "")
            if fa_type in ("cwp", "alien_doc") and exp_on_form:
                self._form_date_hint.config(
                    text=f"Date recorded on 4473: {exp_on_form}  —  Entered date must match this and must not be expired.",
                    fg="#0969da"
                )
            else:
                self._form_date_hint.config(text="")
        for w in self.action_frame.winfo_children():
            w.pack_forget()
        self.entry_frame.pack(fill="both", expand=True)
        self.serial_entry.focus_set()
        self._update_counter()

    def _alien_doc_is_green_card(self):
        """Employee confirmed it IS a Permanent Resident Card — proceed to date entry."""
        self.question_frame.pack_forget()
        fa = self.firearms[self.current_idx]
        fa_type = fa.get("type", "alien_doc")
        # Now fall through to the regular date-entry flow
        country = fa.get("country", "Non-US")
        an      = fa.get("alien_number", "")
        desc    = f"Permanent Resident Card  |  Country: {country}" + (f"  |  #{an}" if an else "")
        prompt  = "Enter expiration date from Permanent Resident Card  (MM/DD/YYYY):"
        self.entry_desc.config(text=desc)
        self.entry_txn.config(text=f"Transaction: {fa.get('txn','')}  |  Date: {fa.get('date','')}")
        if hasattr(self, "_prompt_label"):
            self._prompt_label.config(text=prompt)
        exp_on_form = fa.get("expiration_on_form", "")
        if hasattr(self, "_form_date_hint") and exp_on_form:
            self._form_date_hint.config(
                text=f"Date recorded on 4473: {exp_on_form}  —  Entered date must match and not be expired.",
                fg="#0969da"
            )
        self.serial_entry.config(state="normal")
        self.serial_entry.delete(0, tk.END)
        self.initials_entry.delete(0, tk.END)
        self.submit_btn.config(state="normal")
        self.result_label.config(text="")
        self.attempts_label.config(text="")
        for w in self.action_frame.winfo_children():
            w.pack_forget()
        self.entry_frame.pack(fill="both", expand=True)
        self.serial_entry.focus_set()

    def _alien_doc_not_green_card(self):
        """Employee confirmed it is NOT a Permanent Resident Card — flag the transfer."""
        fa = self.firearms[self.current_idx]
        ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        # Record as a hard failure — transfer should not proceed
        record = {
            "type":               "alien_doc",
            "txn":                fa.get("txn", ""),
            "date":               fa.get("date", ""),
            "firearm_desc":       f"Non-US Citizen — NOT Permanent Resident Card | Country: {fa.get('country','')}",
            "serial_on_4473":     "",
            "serial_entered":     "N/A — not a Permanent Resident Card",
            "match":              False,
            "expired":            False,
            "date_matches_form":  False,
            "expiration_on_form": fa.get("expiration_on_form", ""),
            "expiration_entered": "",
            "employee":           "",
            "timestamp":          ts,
            "attempts":           1,
            "not_eligible":       True,
        }
        self.results_map[self.current_idx] = record
        self.verifications.append(record)
        self.question_frame.pack_forget()
        messagebox.showerror(
            "Transfer Cannot Proceed",
            "The buyer's document is NOT a Permanent Resident Card.\n\n"
            "Non-immigrant aliens are generally prohibited from purchasing "
            "or possessing firearms under 18 U.S.C. § 922(g)(5)(B).\n\n"
            "The firearm should NOT be transferred to this buyer.\n\n"
            "This has been recorded in the audit report.",
            parent=self
        )
        self._show_list()

    def _show_entry_direct(self, idx: int):
        """Go directly to date/serial entry, bypassing the alien_doc question screen.
           Used internally after the green card question is answered."""
        pass  # handled inline in _alien_doc_is_green_card

    def _rebuild_list(self):
        for w in self.list_inner.winfo_children():
            w.destroy()

        for idx, fa in enumerate(self.firearms):
            done   = self.results_map[idx]
            fa_type = fa.get("type", "serial")
            if fa_type == "cwp":
                pt = fa.get("permit_type", "CWP")
                pn = fa.get("permit_number", "")
                desc = f"CWP / Permit Verification — {pt}" + (f"  #{pn}" if pn else "")
            elif fa_type == "alien_doc":
                country = fa.get("country", "Non-US")
                an = fa.get("alien_number", "")
                desc = f"Alien/Admission Number Verification — {country}" + (f"  #{an}" if an else "")
            elif fa_type == "nics_check":
                ntn = fa.get("ntn", "")
                desc = f"NICS Check — NTN: {ntn}"
            elif fa_type == "form4_verify":
                fw = " / ".join(filter(None, [fa.get("make"), fa.get("model"),
                                              fa.get("firearm_type"), fa.get("caliber")])) or "NFA Item"
                if fa.get("f4_readable"):
                    desc = f"🔫 Form 4 — Auto-Verified  |  {fw}"
                else:
                    desc = f"🔫 Form 4 — Manual Verify Required  |  {fw}"
            else:
                desc = " / ".join(filter(None, [
                    fa.get("make"), fa.get("model"),
                    fa.get("firearm_type"), fa.get("caliber")
                ])) or "(no description)"
            txn    = fa.get("txn", "")

            row = tk.Frame(self.list_inner, bd=1, relief="groove", pady=6)
            row.pack(fill="x", padx=8, pady=4)

            if done is None:
                # Pending — clickable button
                btn = tk.Button(
                    row, text=f"  {desc}  |  {txn}",
                    font=("Segoe UI", 10), anchor="w", justify="left",
                    bg="#e8f4fd", relief="flat", cursor="hand2",
                    wraplength=440,
                    command=lambda i=idx: self._show_entry(i)
                )
                btn.pack(fill="x", padx=8)
                # Show appropriate pending label per type
                fa_type = fa.get("type", "serial")
                if fa_type == "cwp":
                    pending_text = "⬤ Pending — enter CWP expiration date"
                elif fa_type == "alien_doc":
                    pending_text = "⬤ Pending — verify Permanent Resident Card"
                elif fa_type == "nics_check":
                    pending_text = "⬤ Pending — paste NICS result to verify"
                elif fa_type == "form4_verify":
                    if fa.get("f4_readable"):
                        pending_text = "⬤ Pending — Form 4 readable, tap to confirm"
                    else:
                        pending_text = "⬤ Pending — Form 4 not attached, enter serials manually"
                else:
                    pending_text = "⬤ Pending — tap to verify serial"
                tk.Label(row, text=pending_text,
                         font=("Segoe UI", 8), fg=C_BLUE, bg="#e8f4fd").pack(anchor="w", padx=12)
            elif done["match"]:
                tk.Label(row, text=f"  ✓  {desc}",
                         font=("Segoe UI", 10), fg=C_GREEN,
                         anchor="w", wraplength=460).pack(fill="x", padx=8)
                tk.Label(row, text=f"  Verified by {done['employee']} at {done['timestamp']}",
                         font=("Segoe UI", 8), fg=C_GREY, anchor="w").pack(fill="x", padx=12)
            else:
                tk.Label(row, text=f"  ✗  {desc}",
                         font=("Segoe UI", 10), fg=C_RED,
                         anchor="w", wraplength=460).pack(fill="x", padx=8)
                tk.Label(row, text=f"  NO MATCH — recorded by {done['employee']} at {done['timestamp']}",
                         font=("Segoe UI", 8), fg=C_RED, anchor="w").pack(fill="x", padx=12)

        all_done = all(v is not None for v in self.results_map.values())
        self.done_btn_list.config(state="normal" if all_done else "disabled")

    def _update_counter(self):
        total  = len(self.firearms)
        done   = sum(1 for v in self.results_map.values() if v is not None)
        self.counter_label.config(text=f"{done} of {total} items verified")

    # ── entry actions ─────────────────────────────────────────────────────────
    def _submit(self):
        typed    = self.serial_entry.get().strip()
        initials = self.initials_entry.get().strip().upper()
        fa       = self.firearms[self.current_idx]
        fa_type  = fa.get("type", "serial")

        if not typed:
            msg = ("Please enter the expiration date (MM/DD/YYYY)."
                   if fa_type in ("cwp", "alien_doc")
                   else "Please type the serial number from the firearm.")
            messagebox.showwarning("Entry Required", msg, parent=self)
            return
        if not initials:
            messagebox.showwarning("Enter Initials",
                                   "Please enter employee initials.", parent=self)
            return

        self.attempts += 1
        ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        # ── Form 4 verify (two-step: physical firearm serial then Form 4 doc serial) ──
        if fa_type == "form4_verify":
            typed_upper = typed.strip().upper()
            if not typed_upper:
                messagebox.showwarning("Entry Required", "Please type the serial number.", parent=self)
                return
            if not initials:
                messagebox.showwarning("Enter Initials", "Please enter employee initials.", parent=self)
                return
            self.attempts += 1
            step = getattr(self, "_f4_step", 1)

            if step == 1:
                # Step 1 complete — store physical serial, move to step 2
                self._f4_physical_serial = typed_upper
                self._f4_initials        = initials
                # Show step 2
                if hasattr(self, "_prompt_label"):
                    self._prompt_label.config(text="Step 2 of 2 — Enter serial number from the Form 4 document:")
                if hasattr(self, "_form_date_hint"):
                    self._form_date_hint.config(
                        text=f"Physical firearm serial entered: {typed_upper}  —  Now check the Form 4 paper document.",
                        fg="#444"
                    )
                self.serial_entry.config(state="normal")
                self.serial_entry.delete(0, tk.END)
                self.result_label.config(text="Step 1 recorded ✓  Now enter the Form 4 serial.", fg="#444")
                self.attempts_label.config(text="")
                self.serial_entry.focus_set()
                self._f4_step = 2
                return

            else:
                # Step 2 complete — compare physical vs Form 4
                f4_doc_serial   = typed_upper
                physical_serial = self._f4_physical_serial
                match           = physical_serial.replace(" ", "") == f4_doc_serial.replace(" ", "")
                fw_desc = self.entry_desc.cget("text")
                ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

                if match:
                    result_text  = f"✓  MATCH — Serials agree ({f4_doc_serial})"
                    result_color = C_GREEN
                else:
                    result_text  = f"✗  MISMATCH — Firearm: {physical_serial}  |  Form 4: {f4_doc_serial}"
                    result_color = C_RED

                record = {
                    "type":             "form4_verify",
                    "txn":              fa.get("txn", ""),
                    "date":             fa.get("date", ""),
                    "firearm_desc":     fw_desc,
                    "serial_on_4473":   fa.get("serial_on_4473", ""),
                    "serial_entered":   f"Firearm: {physical_serial} | Form 4: {f4_doc_serial}",
                    "f4_serial":        f4_doc_serial,
                    "physical_serial":  physical_serial,
                    "match":            match,
                    "auto_verified":    False,
                    "employee":         initials,
                    "timestamp":        ts,
                    "attempts":         self.attempts,
                }
                self.results_map[self.current_idx] = record
                self.verifications.append(record)
                self.result_label.config(text=result_text, fg=result_color)
                self.serial_entry.config(state="disabled")
                self.submit_btn.config(state="disabled")
                self.attempts_label.config(text="")
                for w in self.action_frame.winfo_children():
                    w.pack_forget()
                self.back_after_btn.pack(in_=self.action_frame, side="left", padx=6)
                self.after(1200, self._show_list)
                return

        
        if fa_type in ("cwp", "alien_doc"):
            import re as _re
            date_str = typed.strip()
            dm = _re.match(r"(\d{1,2})/(\d{1,2})/(\d{4})", date_str)
            if not dm:
                messagebox.showwarning("Invalid Date",
                                       "Please enter the date as MM/DD/YYYY  (e.g. 06/15/2028).",
                                       parent=self)
                self.attempts -= 1
                return
            from datetime import date as _date
            try:
                exp_date  = _date(int(dm.group(3)), int(dm.group(1)), int(dm.group(2)))
                today     = _date.today()
                expired   = exp_date < today
            except ValueError:
                messagebox.showwarning("Invalid Date", "That date is not valid.", parent=self)
                self.attempts -= 1
                return

            label     = "CWP" if fa_type == "cwp" else "Document"
            item_desc = self.entry_desc.cget("text")

            # Check if the entered date matches what was recorded on the 4473
            exp_on_form = fa.get("expiration_on_form", "").strip()
            date_matches_form = True
            if exp_on_form:
                # Normalize both to MM/DD/YYYY for comparison
                try:
                    form_dm = _re.match(r"(\d{1,2})/(\d{1,2})/(\d{4})", exp_on_form)
                    if form_dm:
                        form_date_obj = _date(int(form_dm.group(3)), int(form_dm.group(1)), int(form_dm.group(2)))
                        date_matches_form = (exp_date == form_date_obj)
                    else:
                        date_matches_form = True  # can't compare, don't penalize
                except Exception:
                    date_matches_form = True

            if expired:
                result_text  = f"✗  {label.upper()} EXPIRED — expiration date has passed"
                result_color = C_RED
                match        = False
            elif not date_matches_form:
                result_text  = (f"⚠  DATE MISMATCH — card shows {date_str} "
                                f"but 4473 recorded {exp_on_form}")
                result_color = C_RED
                match        = False
            else:
                result_text  = f"✓  {label.upper()} VALID  (expires {date_str})"
                result_color = C_GREEN
                match        = True

            record = {
                "type":               fa_type,
                "txn":                fa.get("txn", ""),
                "date":               fa.get("date", ""),
                "firearm_desc":       item_desc,
                "serial_on_4473":     "",
                "serial_entered":     date_str,
                "match":              match,
                "expired":            expired,
                "date_matches_form":  date_matches_form,
                "expiration_on_form": exp_on_form,
                "expiration_entered": date_str,
                "employee":           initials,
                "timestamp":          ts,
                "attempts":           self.attempts,
            }
            self.results_map[self.current_idx] = record
            self.verifications.append(record)
            self.result_label.config(text=result_text, fg=result_color)
            self.serial_entry.config(state="disabled")
            self.submit_btn.config(state="disabled")
            self.attempts_label.config(text="")
            for w in self.action_frame.winfo_children():
                w.pack_forget()
            self.back_after_btn.pack(in_=self.action_frame, side="left", padx=6)
            self.after(1400, self._show_list)

        # ── serial number items ───────────────────────────────────────────────
        else:
            typed_upper = typed.upper()
            expected    = (fa.get("serial_on_4473") or "").strip().upper()
            match       = typed_upper.replace(" ", "") == expected.replace(" ", "")

            if match:
                record = {
                    "type":           "serial",
                    "txn":            fa.get("txn", ""),
                    "date":           fa.get("date", ""),
                    "firearm_desc":   self.entry_desc.cget("text"),
                    "serial_on_4473": expected,
                    "serial_entered": typed_upper,
                    "match":          True,
                    "employee":       initials,
                    "timestamp":      ts,
                    "attempts":       self.attempts,
                }
                self.results_map[self.current_idx] = record
                self.verifications.append(record)
                self.result_label.config(text="✓  MATCH", fg=C_GREEN)
                self.serial_entry.config(state="disabled")
                self.submit_btn.config(state="disabled")
                self.attempts_label.config(text="")
                for w in self.action_frame.winfo_children():
                    w.pack_forget()
                self.back_after_btn.pack(in_=self.action_frame, side="left", padx=6)
                self.after(900, self._show_list)
            else:
                self.result_label.config(text="✗  NO MATCH", fg=C_RED)
                self.attempts_label.config(
                    text=f"Attempt {self.attempts} of {self.MAX_ATTEMPTS} — check the serial and try again")
                for w in self.action_frame.winfo_children():
                    w.pack_forget()
                self.retry_btn.pack(in_=self.action_frame, side="left", padx=4)
                if self.attempts >= self.MAX_ATTEMPTS:
                    self.no_match_btn.pack(in_=self.action_frame, side="left", padx=4)

    def _nics_paste_clipboard(self):
        try:
            text = self.clipboard_get()
            self.nics_text.delete("1.0", tk.END)
            self.nics_text.insert("1.0", text)
        except tk.TclError:
            messagebox.showinfo("Clipboard", "Nothing in clipboard.", parent=self)

    def _nics_submit(self):
        from nics_parser import parse_nics_paste
        from datetime import date as _date, datetime as _dt

        pasted = self.nics_text.get("1.0", "end-1c").strip()
        initials = self.nics_initials.get().strip().upper()
        if not pasted:
            messagebox.showwarning("Empty", "Paste NICS text first.", parent=self)
            return
        if not initials:
            messagebox.showwarning("Initials", "Enter employee initials.", parent=self)
            return

        fa = self.firearms[self.current_idx]
        expected_ntn = fa.get("ntn", "").strip().upper()

        records = parse_nics_paste(pasted)
        ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        if not records:
            self.nics_result.config(
                text="✗  No NICS records found in the pasted text — check the format and try again.",
                fg=C_RED)
            return

        # Detect 4473-copy error
        if records[0].ntn == "__4473_COPY__":
            self.nics_status_header.config(
                text="✗  COPIED FROM 4473 — NOT ACCEPTED", fg=C_RED)
            self.nics_result.config(
                text="NTN must be copied from the FBI NICS E-Check website only.\n"
                     "Open the NICS site, find the transaction, and copy the result from there.\n"
                     "Do not copy from Box 27 on the 4473 form.",
                fg=C_RED)
            return

        # Find the matching record by NTN
        rec = next((r for r in records if r.ntn.upper() == expected_ntn), None)
        if not rec:
            # Try any record if only one and NTN looks similar
            rec = records[0]

        lines = []
        overall_match = True

        # NTN match
        if rec.ntn.upper() == expected_ntn:
            lines.append(f"✓ NTN matches: {rec.ntn}")
        else:
            lines.append(f"⚠ NTN mismatch — form has {expected_ntn}, NICS shows {rec.ntn}")
            overall_match = False

        # Status
        status = rec.status.lower()
        if status == "proceed":
            lines.append(f"\u2713 Status: PROCEED")
        elif status in ("open", "delayed"):
            # Use NICS-provided Brady date if available (more accurate than calculation)
            nics_brady_str = rec.transfer_date  # NICS websites store Brady date in transfer_date
            brady = None
            if nics_brady_str and nics_brady_str.strip() not in ("Not Assigned", ""):
                try:
                    from datetime import datetime as _dt2
                    brady = _dt2.strptime(nics_brady_str.strip().split()[0], "%m/%d/%Y").date()
                except Exception:
                    pass
            if not brady:
                try:
                    _s = load_settings(APP_DIR)
                    brady = rec.brady_transfer_allowed_date(
                        open_weekdays=_s.get("open_weekdays"),
                    )
                except Exception:
                    brady = rec.brady_transfer_allowed_date()
            today = _date.today()
            if status == "open":
                tag = "OPEN (No NICS response within open-day window)"
            else:
                tag = "DELAYED"
            if brady:
                if today >= brady:
                    lines.append(f"\u2713 Status: {tag} \u2014 Brady date {brady.strftime('%m/%d/%Y')} passed, transfer allowed")
                else:
                    remaining = (brady - today).days
                    lines.append(f"\u23f3 Status: {tag} \u2014 Brady date {brady.strftime('%m/%d/%Y')} ({remaining} day(s) remaining, cannot transfer yet)")
                    overall_match = False
            else:
                lines.append(f"\u23f3 Status: {tag} \u2014 Check Brady date before transfer")
                overall_match = False
        elif status in ("denied", "cancelled"):
            lines.append(f"\u2717 Status: {rec.status.upper()} \u2014 transfer cannot proceed")
            overall_match = False
        else:
            lines.append(f"Status: {rec.status or '(unknown)'}")


        # Created date vs Box 27a
        box27a = fa.get("box27a", "")
        if rec.created_date and box27a:
            try:
                nics_d = rec.created_date_obj()
                form_d = _dt.strptime(box27a, "%m/%d/%Y")
                if nics_d and nics_d.date() == form_d.date():
                    lines.append(f"✓ Created date matches Box 27a ({box27a})")
                else:
                    created_str = nics_d.strftime('%m/%d/%Y') if nics_d else rec.created_date
                    lines.append(f"⚠ Date mismatch — NICS created {created_str}, Box 27a says {box27a}")
                    overall_match = False
            except Exception:
                pass

        # Expiration check vs Box 36
        exp = rec.expiration_date_obj()
        box36 = fa.get("box36", "")
        if exp:
            if exp.date() < _date.today() and not box36:
                lines.append(f"⚠ NICS expires {rec.expiration_date} — new check required before transfer")
                overall_match = False
            elif box36:
                try:
                    xfer_d = _dt.strptime(box36, "%m/%d/%Y")
                    if xfer_d > exp:
                        lines.append(f"✗ Transfer date {box36} is AFTER NICS expiration {rec.expiration_date}")
                        overall_match = False
                    else:
                        lines.append(f"✓ Transfer date {box36} is within NICS window (expires {rec.expiration_date})")
                except Exception:
                    pass

        result_text = "\n".join(lines)
        result_color = C_GREEN if overall_match else C_RED

        # Bold header shown prominently above the detail lines
        if overall_match:
            header_text  = "✓  NICS VERIFIED — PROCEED"
            header_color = C_GREEN
        elif any("DENIED" in l or "CANCELLED" in l for l in lines):
            header_text  = "✗  DENIED / CANCELLED — DO NOT TRANSFER"
            header_color = C_RED
        elif any("MISMATCH" in l.upper() for l in lines):
            header_text  = "⚠  NTN OR DATE MISMATCH — VERIFY BEFORE TRANSFER"
            header_color = C_RED
        elif any("DELAYED" in l.upper() for l in lines):
            header_text  = "⏳  DELAYED — CHECK BRADY DATE BEFORE TRANSFER"
            header_color = "#856404"
        else:
            header_text  = "⚠  ISSUES FOUND — REVIEW DETAILS BELOW"
            header_color = C_RED

        self.nics_status_header.config(text=header_text, fg=header_color)
        self.nics_result.config(text=result_text, fg=result_color)

        # Record the result
        record = {
            "type":           "nics_check",
            "txn":            fa.get("txn", ""),
            "date":           fa.get("date", ""),
            "firearm_desc":   f"NICS Check — NTN: {expected_ntn}",
            "serial_on_4473": expected_ntn,
            "serial_entered": rec.ntn,
            "match":          overall_match,
            "nics_status":    rec.status,
            "nics_created":   rec.created_date,
            "nics_expiry":    rec.expiration_date,
            "employee":       initials,
            "timestamp":      ts,
            "attempts":       1,
            "result_detail":  result_text,
        }
        self.results_map[self.current_idx] = record
        self.verifications.append(record)
        self.nics_back_after.pack(pady=8)
        if overall_match:
            self.after(1500, self._show_list)

    def _retry(self):
        self.result_label.config(text="")
        self.attempts_label.config(text="")
        for w in self.action_frame.winfo_children():
            w.pack_forget()
        self.serial_entry.config(state="normal")
        self.serial_entry.delete(0, tk.END)
        self.submit_btn.config(state="normal")
        self.serial_entry.focus_set()

    def _record_no_match(self):
        fa       = self.firearms[self.current_idx]
        typed    = self.serial_entry.get().strip().upper()
        initials = self.initials_entry.get().strip().upper()
        record   = {
            "type":           fa.get("type", "serial"),
            "txn":            fa.get("txn", ""),
            "date":           fa.get("date", ""),
            "firearm_desc":   self.entry_desc.cget("text"),
            "serial_on_4473": (fa.get("serial_on_4473") or "").strip().upper(),
            "serial_entered": typed,
            "match":          False,
            "employee":       initials,
            "timestamp":      datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "attempts":       self.attempts,
        }
        self.results_map[self.current_idx] = record
        self.verifications.append(record)
        self._show_list()

    def _done(self):
        self.grab_release()
        self.destroy()
# ╔══════════════════════════════════════════════════════╗
# ║            NICS Paste Verification Window            ║
# ╚══════════════════════════════════════════════════════╝
class NicsCheckWindow(tk.Toplevel):
    """
    Standalone window for verifying pasted NICS background check results.
    Handles all four Bravo copy formats automatically.
    Employee pastes text, clicks Analyze, sees results.
    """

    def __init__(self, parent, loaded_forms: list = None, loaded_results: list = None):
        super().__init__(parent)
        self.title("NICS Background Check Verification")
        self.geometry("720x580")
        self.resizable(True, True)
        self.loaded_forms   = loaded_forms   or []
        self.loaded_results = loaded_results or []

        self._build_ui()

    def _build_ui(self):
        self.configure(bg=C_BG)

        tk.Label(self, text="NICS Background Check Verification",
                 font=("Segoe UI", 14, "bold"), bg=C_BG).pack(pady=(16, 2))
        tk.Label(self,
                 text="Use Paste from Clipboard — manual typing/editing is disabled.\n"
                      "Paste one NICS website record or many at once.",
                 font=("Segoe UI", 9), fg=C_GREY, bg=C_BG, justify="center").pack()

        # Paste area
        paste_frame = tk.Frame(self, bg=C_BG)
        paste_frame.pack(fill="x", padx=20, pady=(10, 4))

        self.text_area = tk.Text(paste_frame, height=10, font=("Segoe UI", 9),
                                 wrap="word", relief="solid", bd=1)
        scroll = ttk.Scrollbar(paste_frame, orient="vertical", command=self.text_area.yview)
        self.text_area.configure(yscrollcommand=scroll.set)
        # Paste-only evidence box. Keyboard typing, Ctrl+V, cut, and middle-click
        # paste are blocked; only the explicit clipboard button can populate it.
        self.text_area.bind("<Key>", lambda e: "break")
        self.text_area.bind("<<Paste>>", lambda e: "break")
        self.text_area.bind("<<Cut>>", lambda e: "break")
        self.text_area.bind("<Button-2>", lambda e: "break")
        self.text_area.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")

        # Placeholder hint text
        hint = "Paste NICS transaction text here…"
        self.text_area.insert("1.0", hint)
        self.text_area.config(fg="#aaa")
        def _on_focus_in(e):
            if self.text_area.get("1.0", "end-1c") == hint:
                self.text_area.delete("1.0", tk.END)
                self.text_area.config(fg=C_DARK)
        def _on_focus_out(e):
            if not self.text_area.get("1.0", "end-1c").strip():
                self.text_area.insert("1.0", hint)
                self.text_area.config(fg="#aaa")
        self.text_area.bind("<FocusIn>", _on_focus_in)
        self.text_area.bind("<FocusOut>", _on_focus_out)

        # Buttons
        btn_row = tk.Frame(self, bg=C_BG)
        btn_row.pack(pady=8)

        tk.Button(btn_row, text="📋 Paste from Clipboard",
                  font=("Segoe UI", 10), width=22, cursor="hand2",
                  command=self._paste_clipboard).pack(side="left", padx=8)
        tk.Button(btn_row, text="✓ Analyze",
                  font=("Segoe UI", 10, "bold"), width=14,
                  bg="#6f42c1", fg="white", cursor="hand2",
                  command=self._analyze).pack(side="left", padx=8)
        tk.Button(btn_row, text="Clear",
                  font=("Segoe UI", 10), width=8, cursor="hand2",
                  command=self._clear).pack(side="left", padx=8)

        # Results area
        ttk.Separator(self, orient="horizontal").pack(fill="x", padx=20, pady=4)
        self.result_label = tk.Label(self, text="Paste NICS text above and click Analyze.",
                                     font=("Segoe UI", 9), fg=C_GREY, bg=C_BG)
        self.result_label.pack()

        res_frame = tk.Frame(self, bg=C_BG)
        res_frame.pack(fill="both", expand=True, padx=20, pady=(4, 16))
        self.result_text = tk.Text(res_frame, height=10, font=("Segoe UI", 9),
                                   wrap="word", relief="solid", bd=1, state="disabled",
                                   bg="#f9f9f9")
        res_scroll = ttk.Scrollbar(res_frame, orient="vertical", command=self.result_text.yview)
        self.result_text.configure(yscrollcommand=res_scroll.set)
        self.result_text.pack(side="left", fill="both", expand=True)
        res_scroll.pack(side="right", fill="y")

        # Configure text tags for colouring
        self.result_text.tag_configure("ok",   foreground=C_GREEN, font=("Segoe UI", 9, "bold"))
        self.result_text.tag_configure("warn", foreground="#856404", font=("Segoe UI", 9, "bold"))
        self.result_text.tag_configure("err",  foreground=C_RED,   font=("Segoe UI", 9, "bold"))
        self.result_text.tag_configure("hdr",  font=("Segoe UI", 10, "bold"))
        self.result_text.tag_configure("dim",  foreground=C_GREY)

    def _paste_clipboard(self):
        try:
            text = self.clipboard_get()
            self.text_area.config(fg=C_DARK)
            self.text_area.delete("1.0", tk.END)
            self.text_area.insert("1.0", text)
        except tk.TclError:
            messagebox.showinfo("Clipboard", "Nothing in clipboard.", parent=self)

    def _clear(self):
        self.text_area.delete("1.0", tk.END)
        self._write_result([])

    def _analyze(self):
        from nics_parser import parse_nics_paste
        text = self.text_area.get("1.0", "end-1c").strip()
        if not text or text == "Paste NICS transaction text here…":
            messagebox.showwarning("Empty", "Paste some NICS text first.", parent=self)
            return

        records = parse_nics_paste(text)
        if not records:
            self.result_label.config(text="No NICS records detected — check the pasted text.", fg=C_RED)
            return
        if records[0].ntn == "__4473_COPY__":
            self.result_label.config(
                text="✗ Text copied from the 4473 form — must use NICS website only.", fg=C_RED)
            self._write_result([])
            return

        self.result_label.config(
            text=f"{len(records)} NICS record(s) found.", fg=C_DARK)
        self._write_result(records)

    def _write_result(self, records):
        from datetime import date as _date
        self.result_text.config(state="normal")
        self.result_text.delete("1.0", tk.END)

        if not records:
            self.result_text.config(state="disabled")
            return

        # Build NTN → 4473 form lookup for cross-reference
        form_by_ntn = {}
        for form in self.loaded_forms:
            if form.box27b_ntn:
                form_by_ntn[form.box27b_ntn.strip().upper()] = form

        for r in records:
            # Header
            self.result_text.insert(tk.END, f"NTN {r.ntn}  —  {r.buyer_name() or 'Buyer unknown'}\n", "hdr")

            # Status
            if r.status.lower() == "proceed":
                self.result_text.insert(tk.END, "  ✓ Status: PROCEED\n", "ok")
            elif r.status.lower() == "delayed":
                self.result_text.insert(tk.END, "  ⏳ Status: DELAYED\n", "warn")
            elif r.status.lower() in ("denied", "cancelled"):
                self.result_text.insert(tk.END, f"  ✗ Status: {r.status.upper()}\n", "err")
            elif r.status:
                self.result_text.insert(tk.END, f"  Status: {r.status}\n")

            # Dates
            if r.created_date:
                self.result_text.insert(tk.END, f"  Created:     {r.created_date}\n", "dim")
            if r.transfer_date:
                self.result_text.insert(tk.END, f"  Transfer:    {r.transfer_date}\n", "dim")
            if r.expiration_date:
                self.result_text.insert(tk.END, f"  Expires:     {r.expiration_date}\n", "dim")

            # Expiry warning
            exp = r.expiration_date_obj()
            if exp and exp.date() < _date.today():
                self.result_text.insert(tk.END, "  ✗ NICS EXPIRED — new background check required\n", "err")
            elif exp:
                days_left = (exp.date() - _date.today()).days
                if days_left <= 3:
                    self.result_text.insert(tk.END, f"  ⚠ NICS expires in {days_left} day(s)\n", "warn")

            # Delayed Brady window
            if r.status.lower() == "delayed":
                try:
                    _s = load_settings(APP_DIR)
                    brady = r.brady_transfer_allowed_date(open_weekdays=_s.get("open_weekdays"))
                except Exception:
                    brady = r.brady_transfer_allowed_date()
                if brady:
                    today = _date.today()
                    if today >= brady:
                        self.result_text.insert(tk.END,
                            f"  ✓ Brady window passed ({brady.strftime('%m/%d/%Y')}) — transfer allowed if no denial received\n", "ok")
                    else:
                        days_left = (brady - today).days
                        self.result_text.insert(tk.END,
                            f"  ⏳ Brady date {brady.strftime('%m/%d/%Y')} — {days_left} day(s) remaining before transfer allowed\n", "warn")

            # Cross-reference with loaded 4473 forms
            matched_form = form_by_ntn.get(r.ntn.upper())
            if matched_form:
                self.result_text.insert(tk.END, f"  📋 Matched to 4473 #{matched_form.transaction_number}\n", "ok")
                # Created date vs Box 27a
                if r.created_date and matched_form.box27a_date_transmitted:
                    try:
                        from datetime import datetime as _dt
                        nics_dt = r.created_date_obj()
                        form_dt = _dt.strptime(matched_form.box27a_date_transmitted, "%m/%d/%Y")
                        if nics_dt and nics_dt.date() != form_dt.date():
                            self.result_text.insert(tk.END,
                                f"  ⚠ Date mismatch: NICS created {nics_dt.strftime('%m/%d/%Y')}, "
                                f"Box 27a says {matched_form.box27a_date_transmitted}\n", "warn")
                        else:
                            self.result_text.insert(tk.END,
                                f"  ✓ Date match: NICS created matches Box 27a ({matched_form.box27a_date_transmitted})\n", "ok")
                    except Exception:
                        pass
                # Status vs Box 27c
                form_status = (matched_form.box27c_response or "").strip().lower()
                nics_status = r.status.lower()
                if form_status and nics_status and form_status != nics_status:
                    self.result_text.insert(tk.END,
                        f"  ⚠ Status mismatch: NICS shows {r.status}, 4473 Box 27c shows {matched_form.box27c_response}\n", "warn")
                # Box 36 vs expiry
                if matched_form.box36_date_transferred and exp:
                    try:
                        from datetime import datetime as _dt
                        xfer = _dt.strptime(matched_form.box36_date_transferred, "%m/%d/%Y")
                        if xfer > exp:
                            self.result_text.insert(tk.END,
                                f"  ✗ Transfer date {matched_form.box36_date_transferred} is AFTER NICS expiration {r.expiration_date} — invalid\n", "err")
                        else:
                            self.result_text.insert(tk.END,
                                f"  ✓ Transfer date {matched_form.box36_date_transferred} is within NICS window\n", "ok")
                    except Exception:
                        pass
            elif self.loaded_forms:
                self.result_text.insert(tk.END, f"  No matching 4473 loaded for NTN {r.ntn}\n", "dim")

            self.result_text.insert(tk.END, "\n")

        self.result_text.config(state="disabled")


# ╔══════════════════════════════════════════════════════╗
# ║                Settings Window                       ║
# ╚══════════════════════════════════════════════════════╝
class SettingsWindow(tk.Toplevel):
    def __init__(self, parent, app_dir: Path, on_save=None):
        super().__init__(parent)
        self.title("Settings")
        self.geometry("600x760")
        self.resizable(True, True)
        self.minsize(540, 520)
        self.configure(bg=C_BG)
        self.app_dir = app_dir
        self.on_save = on_save
        self._authenticated = False
        self._build_login()

    def _build_login(self):
        self._clear()
        tk.Label(self, text="Settings — Enter Password",
                 font=("Segoe UI", 14, "bold"), bg=C_BG, fg=C_DARK).pack(pady=(40, 8))
        self.pw_entry = tk.Entry(self, show="●", font=("Segoe UI", 13),
                                 justify="center", width=20)
        self.pw_entry.pack(pady=8)
        self.pw_entry.bind("<Return>", lambda e: self._login())
        self.pw_entry.focus_set()
        self.pw_err = tk.Label(self, text="", fg=C_RED, bg=C_BG, font=("Segoe UI", 9))
        self.pw_err.pack()
        tk.Button(self, text="Unlock", font=("Segoe UI", 11, "bold"),
                  bg=C_BLUE, fg=C_BG, width=14, cursor="hand2",
                  command=self._login).pack(pady=12)
        tk.Button(self, text="Forgot password…", font=("Segoe UI", 9),
                  fg=C_BLUE, bg=C_BG, relief="flat", cursor="hand2",
                  command=self._forgot_password).pack()
        tk.Label(self, text=factory_password_hint(), font=("Segoe UI", 8),
                 bg=C_BG, fg=C_GREY, wraplength=420).pack(pady=(6, 0))

    def _login(self):
        pw = self.pw_entry.get().strip()
        self._settings = load_settings(self.app_dir)
        if check_password(pw, self._settings):
            self._authenticated = True
            self._build_settings()
        else:
            self.pw_err.config(text="Incorrect password.")

    def _forgot_password(self):
        self._settings = load_settings(self.app_dir)
        if not (self._settings.get("settings_recovery_hash") or "").strip():
            messagebox.showinfo(
                "Forgot password",
                factory_password_hint()
                + "\n\nNo recovery PIN is set yet. After you unlock Settings, set a recovery PIN.",
                parent=self,
            )
            return
        pin = simpledialog.askstring("Recovery PIN", "Enter recovery PIN:", show="*", parent=self)
        if pin is None:
            return
        if check_recovery_pin(pin, self._settings):
            self._authenticated = True
            self._build_settings()
            messagebox.showinfo(
                "Unlocked",
                "Settings unlocked via recovery PIN. Change your password before leaving Settings.",
                parent=self,
            )
        else:
            messagebox.showerror("Forgot password", "Recovery PIN did not match.", parent=self)

    def _show_tip(self, key: str):
        from sell_setup import tip_for
        text = tip_for(key) or "No tip available."
        messagebox.showinfo("Setting tip", text, parent=self)

    def _tip_row(self, parent, key: str, label: str, widget_builder):
        """Label + (i) tip button, then call widget_builder(parent)."""
        hdr = tk.Frame(parent, bg=C_BG)
        hdr.pack(anchor="w", padx=30, fill="x")
        tk.Label(hdr, text=label, font=("Segoe UI", 10, "bold"),
                 bg=C_BG, fg=C_GREY).pack(side="left")
        tk.Button(
            hdr, text="(i)", font=("Segoe UI", 8), width=3, cursor="hand2",
            fg=C_BLUE, bg=C_BG, relief="flat",
            command=lambda k=key: self._show_tip(k),
        ).pack(side="left", padx=4)
        widget_builder(parent)

    def _build_settings(self):
        self._clear()
        s = self._settings

        # Scrollable body (sell Phase 1 adds several sections).
        outer = tk.Frame(self, bg=C_BG)
        outer.pack(fill="both", expand=True)
        canvas = tk.Canvas(outer, bg=C_BG, highlightthickness=0)
        scroll = tk.Scrollbar(outer, orient="vertical", command=canvas.yview)
        body = tk.Frame(canvas, bg=C_BG)
        body.bind(
            "<Configure>",
            lambda e: canvas.configure(scrollregion=canvas.bbox("all")),
        )
        canvas.create_window((0, 0), window=body, anchor="nw")
        canvas.configure(yscrollcommand=scroll.set)
        canvas.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")

        def _on_mousewheel(event):
            canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

        canvas.bind_all("<MouseWheel>", _on_mousewheel)
        self._settings_canvas = canvas

        tk.Label(body, text="⚙  Settings", font=("Segoe UI", 14, "bold"),
                 bg=C_BG, fg=C_DARK).pack(pady=(20, 4))

        # ── Product / sell mode ──────────────────────────────────────────
        tk.Frame(body, bg=C_BORDER, height=1).pack(fill="x", padx=30, pady=6)

        def _product_widgets(p):
            from sell_setup import normalize_product_mode
            self._product_mode_var = tk.StringVar(
                value=normalize_product_mode(s.get("product_mode", "internal"))
            )
            ttk.Combobox(
                p, textvariable=self._product_mode_var, state="readonly", width=14,
                values=("internal", "sell"),
            ).pack(anchor="w", padx=30, pady=4)

        self._tip_row(body, "product_mode", "Product mode", _product_widgets)

        def _disclaimer_widgets(p):
            from sell_setup import normalize_disclaimer_mode
            self._disclaimer_mode_var = tk.StringVar(
                value=normalize_disclaimer_mode(s.get("session_disclaimer_mode", "off"))
            )
            ttk.Combobox(
                p, textvariable=self._disclaimer_mode_var, state="readonly", width=16,
                values=("off", "once", "every_session"),
            ).pack(anchor="w", padx=30, pady=4)

        self._tip_row(
            body, "session_disclaimer_mode", "Session disclaimer mode", _disclaimer_widgets
        )

        def _cwp_policy_widgets(p):
            from sell_setup import cwp_transfers_allowed
            cur = cwp_transfers_allowed(s)
            display = {"yes": "Yes", "no": "No", "": "(not set)"}.get(cur, "(not set)")
            self._cwp_allowed_var = tk.StringVar(value=display)
            ttk.Combobox(
                p, textvariable=self._cwp_allowed_var, state="readonly", width=12,
                values=("(not set)", "Yes", "No"),
            ).pack(anchor="w", padx=30, pady=4)
            tk.Label(
                p,
                text="Required Yes/No when Product mode = sell.",
                font=("Segoe UI", 8), bg=C_BG, fg=C_GREY,
            ).pack(anchor="w", padx=30)

        self._tip_row(
            body, "cwp_transfers_allowed", "CWP transfers allowed (store policy)",
            _cwp_policy_widgets,
        )

        # ── Verification toggles ─────────────────────────────────────────
        tk.Frame(body, bg=C_BORDER, height=1).pack(fill="x", padx=30, pady=6)
        tk.Label(body, text="Feature Toggles", font=("Segoe UI", 10, "bold"),
                 bg=C_BG, fg=C_GREY).pack(anchor="w", padx=30)

        self._vars = {}
        toggles = [
            ("ntn_verify_enabled",       "NTN verify — NICS paste / NTN match (Single Form)"),
            ("prc_verify_enabled",       "PRC verify — physical serial reconciliation (Single Form)"),
            ("cwp_check_enabled",        "CWP / Permit verification step (Single Form)"),
            ("serial_verify_enabled",    "Serial number physical verification (Single Form)"),
            ("nics_paste_check_enabled", "NICS paste check (Single Form)"),
            ("require_form4_for_nfa",    "Require Form 4 for NFA items (unchecked = handgun-like: 21+, same state, CWP or NICS)"),
        ]
        for key, label in toggles:
            var = tk.BooleanVar(value=bool(s.get(key, True)))
            self._vars[key] = var
            f = tk.Frame(body, bg=C_BG); f.pack(fill="x", padx=30, pady=3)
            tk.Checkbutton(f, text=label, variable=var,
                           font=("Segoe UI", 10), bg=C_BG, fg=C_DARK,
                           selectcolor=C_CARD, activebackground=C_BG,
                           activeforeground=C_DARK).pack(side="left", anchor="w")
            if key in ("ntn_verify_enabled", "prc_verify_enabled",
                       "cwp_check_enabled", "serial_verify_enabled",
                       "nics_paste_check_enabled"):
                tk.Button(
                    f, text="(i)", font=("Segoe UI", 8), width=3, cursor="hand2",
                    fg=C_BLUE, bg=C_BG, relief="flat",
                    command=lambda k=key: self._show_tip(k),
                ).pack(side="left", padx=4)

        # ── Release pack ─────────────────────────────────────────────────
        tk.Frame(body, bg=C_BORDER, height=1).pack(fill="x", padx=30, pady=8)

        def _release_master(p):
            self._release_policy_var = tk.BooleanVar(
                value=bool(s.get("release_policy_enabled", False))
            )
            row = tk.Frame(p, bg=C_BG); row.pack(fill="x", padx=30, pady=3)
            tk.Checkbutton(
                row, text="Enable release-path policy pack",
                variable=self._release_policy_var,
                font=("Segoe UI", 10), bg=C_BG, fg=C_DARK,
                selectcolor=C_CARD, activebackground=C_BG, activeforeground=C_DARK,
            ).pack(side="left", anchor="w")

        self._tip_row(body, "release_policy_enabled", "Release pack", _release_master)

        self._release_allow_vars = {}
        for key, label in (
            ("release_allow_proceed", "Allow NICS Proceed release path"),
            ("release_allow_cwp", "Allow CWP / permit-exempt release path"),
            ("release_allow_form4", "Allow Form 4 / NFA release path"),
        ):
            var = tk.BooleanVar(value=bool(s.get(key, True)))
            self._release_allow_vars[key] = var
            f = tk.Frame(body, bg=C_BG); f.pack(fill="x", padx=30, pady=2)
            tk.Checkbutton(
                f, text=label, variable=var,
                font=("Segoe UI", 9), bg=C_BG, fg=C_DARK,
                selectcolor=C_CARD, activebackground=C_BG, activeforeground=C_DARK,
            ).pack(side="left", anchor="w")
            tk.Button(
                f, text="(i)", font=("Segoe UI", 8), width=3, cursor="hand2",
                fg=C_BLUE, bg=C_BG, relief="flat",
                command=lambda k=key: self._show_tip(k),
            ).pack(side="left", padx=4)

        tk.Frame(body, bg=C_BORDER, height=1).pack(fill="x", padx=30, pady=8)
        tk.Label(body, text="Bulk Audit Speed (parser workers)",
                 font=("Segoe UI", 10, "bold"), bg=C_BG, fg=C_GREY).pack(anchor="w", padx=30)
        tk.Label(
            body,
            text="Standard Bulk only. Single Form Check always uses 1 worker so it stays clean.\n"
                 "Basic PCs: try 4–8. Stronger PCs: 10–16. Max 24.",
            font=("Segoe UI", 8), bg=C_BG, fg=C_GREY, justify="left",
        ).pack(anchor="w", padx=30)
        from worker_tuning import DEFAULT_BULK_WORKERS, MIN_BULK_WORKERS, MAX_BULK_WORKERS, clamp_bulk_workers
        self._workers_var = tk.IntVar(
            value=clamp_bulk_workers(s.get("bulk_parser_workers", DEFAULT_BULK_WORKERS))
        )
        wrow = tk.Frame(body, bg=C_BG); wrow.pack(fill="x", padx=30, pady=4)
        tk.Spinbox(
            wrow, from_=MIN_BULK_WORKERS, to=MAX_BULK_WORKERS, width=6,
            textvariable=self._workers_var, font=("Segoe UI", 11),
        ).pack(side="left")
        tk.Button(
            wrow, text="Test this PC", font=("Segoe UI", 9), cursor="hand2",
            command=self._probe_workers,
        ).pack(side="left", padx=8)
        self._workers_hint = tk.Label(body, text="", font=("Segoe UI", 8),
                                      bg=C_BG, fg=C_GREY, wraplength=460, justify="left")
        self._workers_hint.pack(anchor="w", padx=30, pady=(0, 4))

        tk.Label(body, text="Store Name (PF1 / PF2 / PF3)",
                 font=("Segoe UI", 10, "bold"), bg=C_BG, fg=C_GREY).pack(anchor="w", padx=30)
        self._store_var = tk.StringVar(value=s.get("store_name", ""))
        tk.Entry(body, textvariable=self._store_var, font=("Segoe UI", 11),
                 width=12).pack(anchor="w", padx=30, pady=4)

        tk.Label(body, text="State of Business (FFL location)",
                 font=("Segoe UI", 10, "bold"), bg=C_BG, fg=C_GREY).pack(anchor="w", padx=30)
        self._business_state_var = tk.StringVar(value=s.get("business_state", "AZ"))
        ttk.Combobox(body, textvariable=self._business_state_var, state="readonly", width=10,
                     values=US_STATE_CODES).pack(anchor="w", padx=30, pady=4)

        tk.Label(body, text="Shared Audit Folder (Google Drive / network)",
                 font=("Segoe UI", 10, "bold"), bg=C_BG, fg=C_GREY).pack(anchor="w", padx=30)
        tk.Label(body,
                 text="Point every store PC at the same synced folder. Writes PII-free\n"
                      "coverage events only (serials/txn/store/PC/initials — no buyer info).",
                 font=("Segoe UI", 8), bg=C_BG, fg=C_GREY, justify="left").pack(anchor="w", padx=30)
        self._folder_var = tk.StringVar(value=s.get("shared_audit_folder", ""))
        f2 = tk.Frame(body, bg=C_BG); f2.pack(fill="x", padx=30, pady=4)
        tk.Entry(f2, textvariable=self._folder_var, font=("Segoe UI", 9),
                 width=38).pack(side="left")
        tk.Button(f2, text="Browse", font=("Segoe UI", 9), cursor="hand2",
                  command=self._browse_folder).pack(side="left", padx=6)

        tk.Label(body, text="Days FFL / State offices are open (Brady delay counting)",
                 font=("Segoe UI", 10, "bold"), bg=C_BG, fg=C_GREY).pack(anchor="w", padx=30, pady=(8, 0))
        tk.Label(
            body,
            text="Only checked weekdays count toward 3-day Brady and under-21 10-day delays.\n"
                 "Example: closed Sunday — Thu delay → Fri=1, Mon=2, Tue=3, Wed allowed.",
            font=("Segoe UI", 8), bg=C_BG, fg=C_GREY, justify="left",
        ).pack(anchor="w", padx=30)
        from open_days import WEEKDAY_NAMES, normalize_open_weekdays
        open_set = set(normalize_open_weekdays(s.get("open_weekdays")))
        self._open_day_vars = []
        odrow = tk.Frame(body, bg=C_BG); odrow.pack(anchor="w", padx=30, pady=4)
        for i, name in enumerate(WEEKDAY_NAMES):
            var = tk.BooleanVar(value=(i in open_set))
            self._open_day_vars.append(var)
            tk.Checkbutton(
                odrow, text=name, variable=var, font=("Segoe UI", 9),
                bg=C_BG, fg=C_DARK, selectcolor=C_CARD,
                activebackground=C_BG, activeforeground=C_DARK,
            ).pack(side="left", padx=2)

        tk.Label(body, text="Shared settings profiles (push to one / all stores)",
                 font=("Segoe UI", 10, "bold"), bg=C_BG, fg=C_GREY).pack(anchor="w", padx=30, pady=(8, 0))
        tk.Label(
            body,
            text="Publishes syncable settings (open days, Form4 toggle, workers, support text, sell keys, …)\n"
                 "to Shared Audit Folder → settings_profiles/. Does NOT sync passwords, license, FFL/EIN, or PC paths.",
            font=("Segoe UI", 8), bg=C_BG, fg=C_GREY, justify="left",
        ).pack(anchor="w", padx=30)
        prow = tk.Frame(body, bg=C_BG); prow.pack(anchor="w", padx=30, pady=4)
        tk.Button(prow, text="Publish to ALL stores", font=("Segoe UI", 9), cursor="hand2",
                  command=lambda: self._publish_settings("all")).pack(side="left", padx=4)
        tk.Button(prow, text="Publish to THIS store", font=("Segoe UI", 9), cursor="hand2",
                  command=lambda: self._publish_settings("store")).pack(side="left", padx=4)
        tk.Button(prow, text="Pull updates now", font=("Segoe UI", 9), cursor="hand2",
                  command=self._pull_settings).pack(side="left", padx=4)
        applied = s.get("applied_settings_profile_version", 0) or 0
        local_v = s.get("settings_profile_version", 0) or 0
        self._profile_lbl = tk.Label(
            body,
            text=f"Local profile v{local_v} · applied v{applied}",
            font=("Segoe UI", 8), bg=C_BG, fg=C_GREY,
        )
        self._profile_lbl.pack(anchor="w", padx=30)

        tk.Label(body, text="FFL number (matched to Box 33 on every form)",
                 font=("Segoe UI", 10, "bold"), bg=C_BG, fg=C_GREY).pack(anchor="w", padx=30, pady=(8, 0))
        self._ffl_var = tk.StringVar(value=s.get("ffl_number", ""))
        tk.Entry(body, textvariable=self._ffl_var, font=("Segoe UI", 10),
                 width=28).pack(anchor="w", padx=30, pady=2)
        tk.Label(body, text="EIN number (for NFA email / store identity)",
                 font=("Segoe UI", 10, "bold"), bg=C_BG, fg=C_GREY).pack(anchor="w", padx=30, pady=(6, 0))
        self._ein_var = tk.StringVar(value=s.get("ein_number", ""))
        tk.Entry(body, textvariable=self._ein_var, font=("Segoe UI", 10),
                 width=28).pack(anchor="w", padx=30, pady=2)

        tk.Label(body, text="This PC role",
                 font=("Segoe UI", 10, "bold"), bg=C_BG, fg=C_GREY).pack(anchor="w", padx=30, pady=(8, 0))
        tk.Label(
            body,
            text="daily_use = counters (Single/Pre-check). backup_hub = the PC with the full daily backup dump.\n"
                 "Does not block features — only labels + Support guidance.",
            font=("Segoe UI", 8), bg=C_BG, fg=C_GREY, justify="left",
        ).pack(anchor="w", padx=30)
        self._pc_role_var = tk.StringVar(value=s.get("pc_role", "daily_use") or "daily_use")
        ttk.Combobox(
            body, textvariable=self._pc_role_var, state="readonly", width=18,
            values=("daily_use", "backup_hub"),
        ).pack(anchor="w", padx=30, pady=4)

        tk.Label(body, text="Master Audit Folder (reports / debug / rule feedback copies)",
                 font=("Segoe UI", 10, "bold"), bg=C_BG, fg=C_GREY).pack(anchor="w", padx=30, pady=(8, 0))
        self._master_var = tk.StringVar(value=s.get("master_audit_folder", ""))
        mrow = tk.Frame(body, bg=C_BG); mrow.pack(fill="x", padx=30, pady=4)
        tk.Entry(mrow, textvariable=self._master_var, font=("Segoe UI", 9), width=38).pack(side="left")
        tk.Button(mrow, text="Browse", font=("Segoe UI", 9), cursor="hand2",
                  command=self._browse_master).pack(side="left", padx=6)

        tk.Label(body, text="Support tab fields",
                 font=("Segoe UI", 10, "bold"), bg=C_BG, fg=C_GREY).pack(anchor="w", padx=30, pady=(8, 0))
        self._support_contact_var = tk.StringVar(value=s.get("support_contact", ""))
        self._support_guides_var = tk.StringVar(value=s.get("support_guides_path", ""))
        self._support_remote_var = tk.StringVar(value=s.get("support_remote_url", ""))
        tk.Entry(body, textvariable=self._support_contact_var, font=("Segoe UI", 9), width=52).pack(anchor="w", padx=30, pady=2)
        tk.Label(body, text="Contact / phone / email", font=("Segoe UI", 8), bg=C_BG, fg=C_GREY).pack(anchor="w", padx=30)
        grow = tk.Frame(body, bg=C_BG); grow.pack(fill="x", padx=30, pady=2)
        tk.Entry(grow, textvariable=self._support_guides_var, font=("Segoe UI", 9), width=38).pack(side="left")
        tk.Button(grow, text="Guides…", font=("Segoe UI", 9), command=self._browse_guides).pack(side="left", padx=6)
        tk.Entry(body, textvariable=self._support_remote_var, font=("Segoe UI", 9), width=52).pack(anchor="w", padx=30, pady=2)
        tk.Label(body, text="TeamViewer / remote help URL", font=("Segoe UI", 8), bg=C_BG, fg=C_GREY).pack(anchor="w", padx=30)

        tk.Label(body, text="Settings password / recovery PIN",
                 font=("Segoe UI", 10, "bold"), bg=C_BG, fg=C_GREY).pack(anchor="w", padx=30, pady=(10, 0))
        self._new_pw_var = tk.StringVar()
        self._new_pw2_var = tk.StringVar()
        self._recovery_var = tk.StringVar()
        tk.Entry(body, textvariable=self._new_pw_var, show="●", font=("Segoe UI", 10), width=20).pack(anchor="w", padx=30, pady=2)
        tk.Label(body, text="New password (blank = keep current)", font=("Segoe UI", 8), bg=C_BG, fg=C_GREY).pack(anchor="w", padx=30)
        tk.Entry(body, textvariable=self._new_pw2_var, show="●", font=("Segoe UI", 10), width=20).pack(anchor="w", padx=30, pady=2)
        tk.Label(body, text="Confirm new password", font=("Segoe UI", 8), bg=C_BG, fg=C_GREY).pack(anchor="w", padx=30)
        tk.Entry(body, textvariable=self._recovery_var, show="●", font=("Segoe UI", 10), width=20).pack(anchor="w", padx=30, pady=2)
        tk.Label(body, text="Set/replace recovery PIN (for Forgot password)", font=("Segoe UI", 8), bg=C_BG, fg=C_GREY).pack(anchor="w", padx=30)

        tk.Label(body, text="License key (per-store)",
                 font=("Segoe UI", 10, "bold"), bg=C_BG, fg=C_GREY).pack(anchor="w", padx=30, pady=(8, 0))
        self._license_var = tk.StringVar(value=s.get("license_key", ""))
        tk.Entry(body, textvariable=self._license_var, font=("Segoe UI", 9),
                 width=52).pack(anchor="w", padx=30, pady=4)
        self._enforce_var = tk.BooleanVar(value=bool(s.get("license_enforced")))
        tk.Checkbutton(
            body, text="Enforce license on this PC (paid installs / license.policy.json also enforces)",
            variable=self._enforce_var, font=("Segoe UI", 9), bg=C_BG, fg=C_DARK,
            selectcolor=C_CARD, activebackground=C_BG, activeforeground=C_DARK,
            wraplength=460, justify="left",
        ).pack(anchor="w", padx=30, pady=2)

        tk.Frame(body, bg=C_BORDER, height=1).pack(fill="x", padx=30, pady=8)
        btn_row = tk.Frame(body, bg=C_BG); btn_row.pack(pady=4)
        tk.Button(btn_row, text="Save", font=("Segoe UI", 11, "bold"),
                  bg=C_GREEN, fg=C_BG, width=14, cursor="hand2",
                  command=self._save).pack(side="left", padx=8)
        tk.Button(btn_row, text="Cancel", font=("Segoe UI", 10),
                  width=10, cursor="hand2",
                  command=self.destroy).pack(side="left", padx=8)

    def _browse_folder(self):
        path = filedialog.askdirectory(title="Select Shared Audit Folder")
        if path:
            self._folder_var.set(path)

    def _browse_master(self):
        path = filedialog.askdirectory(title="Select Master Audit Folder")
        if path:
            self._master_var.set(path)

    def _browse_guides(self):
        path = filedialog.askopenfilename(
            title="Select guides PDF/folder shortcut",
            filetypes=[("All files", "*.*"), ("PDF", "*.pdf")],
        )
        if path:
            self._support_guides_var.set(path)

    def _publish_settings(self, target: str):
        # Persist current UI values first (open days etc.) then publish.
        from sell_setup import (
            cwp_transfers_allowed,
            normalize_disclaimer_mode,
            normalize_product_mode,
        )
        self._settings["open_weekdays"] = [i for i, v in enumerate(self._open_day_vars) if v.get()]
        self._settings["shared_audit_folder"] = self._folder_var.get().strip()
        self._settings["store_name"] = self._store_var.get().strip()
        self._settings["business_state"] = self._business_state_var.get().strip().upper()
        self._settings["require_form4_for_nfa"] = bool(self._vars.get("require_form4_for_nfa").get()) if "require_form4_for_nfa" in self._vars else True
        for key, var in self._vars.items():
            self._settings[key] = bool(var.get())
        self._settings["product_mode"] = normalize_product_mode(self._product_mode_var.get())
        self._settings["session_disclaimer_mode"] = normalize_disclaimer_mode(
            self._disclaimer_mode_var.get()
        )
        cwp_ui = (self._cwp_allowed_var.get() or "").strip().lower()
        if cwp_ui.startswith("yes"):
            self._settings["cwp_transfers_allowed"] = "yes"
        elif cwp_ui.startswith("no"):
            self._settings["cwp_transfers_allowed"] = "no"
        else:
            self._settings["cwp_transfers_allowed"] = ""
        self._settings["cwp_transfers_allowed"] = cwp_transfers_allowed(self._settings)
        self._settings["release_policy_enabled"] = bool(self._release_policy_var.get())
        for key, var in self._release_allow_vars.items():
            self._settings[key] = bool(var.get())
        self._settings["support_contact"] = self._support_contact_var.get().strip()
        self._settings["support_guides_path"] = self._support_guides_var.get().strip()
        self._settings["support_remote_url"] = self._support_remote_var.get().strip()
        try:
            from settings_sync import publish_profile
            path = publish_profile(
                self._settings.get("shared_audit_folder", ""),
                self._settings,
                target=target,
            )
            save_settings(self.app_dir, self._settings)
            if self.on_save:
                self.on_save(self._settings)
            messagebox.showinfo(
                "Settings published",
                f"Published profile v{self._settings.get('settings_profile_version')} to:\n{path}",
                parent=self,
            )
            self._profile_lbl.config(
                text=f"Local profile v{self._settings.get('settings_profile_version', 0)} · "
                     f"applied v{self._settings.get('applied_settings_profile_version', 0)}"
            )
        except Exception as exc:
            messagebox.showerror("Publish failed", str(exc), parent=self)

    def _pull_settings(self):
        folder = self._folder_var.get().strip() or self._settings.get("shared_audit_folder", "")
        try:
            from settings_sync import apply_remote_profiles
            result = apply_remote_profiles(self._settings, folder)
            if result.get("updated"):
                save_settings(self.app_dir, self._settings)
                if self.on_save:
                    self.on_save(self._settings)
                messagebox.showinfo("Settings updated", result.get("message", "Updated."), parent=self)
                self._build_settings()
            else:
                messagebox.showinfo("Settings", result.get("message", "No updates."), parent=self)
        except Exception as exc:
            messagebox.showerror("Pull failed", str(exc), parent=self)

    def _probe_workers(self):
        from worker_tuning import probe_bulk_workers, clamp_bulk_workers
        self._workers_hint.config(text="Probing this PC…")
        self.update_idletasks()
        try:
            result = probe_bulk_workers()
            self._workers_var.set(clamp_bulk_workers(result["suggested"]))
            self._workers_hint.config(text=result["note"])
        except Exception as exc:
            self._workers_hint.config(text=f"Probe failed: {exc}")

    def _save(self):
        from sell_setup import (
            cwp_transfers_allowed,
            normalize_disclaimer_mode,
            normalize_product_mode,
            validate_sell_settings,
        )
        s = self._settings
        for key, var in self._vars.items():
            s[key] = bool(var.get())
        s["product_mode"] = normalize_product_mode(self._product_mode_var.get())
        s["session_disclaimer_mode"] = normalize_disclaimer_mode(
            self._disclaimer_mode_var.get()
        )
        cwp_ui = (self._cwp_allowed_var.get() or "").strip().lower()
        if cwp_ui.startswith("yes"):
            s["cwp_transfers_allowed"] = "yes"
        elif cwp_ui.startswith("no"):
            s["cwp_transfers_allowed"] = "no"
        else:
            s["cwp_transfers_allowed"] = ""
        s["release_policy_enabled"] = bool(self._release_policy_var.get())
        for key, var in self._release_allow_vars.items():
            s[key] = bool(var.get())
        from worker_tuning import clamp_bulk_workers, DEFAULT_BULK_WORKERS
        s["bulk_parser_workers"] = clamp_bulk_workers(
            self._workers_var.get(), DEFAULT_BULK_WORKERS
        )
        s["business_state"] = self._business_state_var.get().strip().upper()
        s["store_name"]          = self._store_var.get().strip()
        s["shared_audit_folder"] = self._folder_var.get().strip()
        s["open_weekdays"] = [i for i, v in enumerate(self._open_day_vars) if v.get()]
        if not s["open_weekdays"]:
            messagebox.showerror(
                "Open days",
                "Select at least one open weekday for Brady delay counting.",
                parent=self,
            )
            return
        s["ffl_number"] = self._ffl_var.get().strip()
        s["ein_number"] = self._ein_var.get().strip()
        s["pc_role"] = self._pc_role_var.get().strip() or "daily_use"
        s["master_audit_folder"] = self._master_var.get().strip()
        s["support_contact"] = self._support_contact_var.get().strip()
        s["support_guides_path"] = self._support_guides_var.get().strip()
        s["support_remote_url"] = self._support_remote_var.get().strip()
        new_pw = self._new_pw_var.get().strip()
        new_pw2 = self._new_pw2_var.get().strip()
        if new_pw or new_pw2:
            if new_pw != new_pw2:
                messagebox.showerror("Password", "New password and confirmation do not match.", parent=self)
                return
            try:
                set_password(s, new_pw)
            except ValueError as exc:
                messagebox.showerror("Password", str(exc), parent=self)
                return
        recovery = self._recovery_var.get().strip()
        if recovery:
            try:
                set_recovery_pin(s, recovery)
            except ValueError as exc:
                messagebox.showerror("Recovery PIN", str(exc), parent=self)
                return
        s["license_key"] = self._license_var.get().strip()
        s["license_enforced"] = bool(self._enforce_var.get())
        if s["license_key"]:
            try:
                payload = parse_license(s["license_key"])
                status = license_status(
                    payload, app_version=VERSION, store_name=s["store_name"],
                )
                if not status["ok"]:
                    messagebox.showwarning("License", status["reason"], parent=self)
                else:
                    save_license_key_file(self.app_dir, s["license_key"])
            except ValueError as exc:
                messagebox.showwarning("License", str(exc), parent=self)
        err = validate_sell_settings(s)
        if err:
            messagebox.showerror("Sell setup", err, parent=self)
            return
        s["cwp_transfers_allowed"] = cwp_transfers_allowed(s)
        s["setup_completed"] = True
        if s.get("terms_accepted") is False:
            # Saving from Settings does not auto-accept terms; wizard does.
            pass
        save_settings(self.app_dir, s)
        if self.on_save:
            self.on_save(s)
        messagebox.showinfo("Saved", "Settings saved.", parent=self)
        self.destroy()

    def _clear(self):
        try:
            if getattr(self, "_settings_canvas", None):
                self._settings_canvas.unbind_all("<MouseWheel>")
        except Exception:
            pass
        for w in self.winfo_children():
            w.destroy()


# ╔══════════════════════════════════════════════════════╗
# ║           Audit Coverage Check Window                ║
# ╚══════════════════════════════════════════════════════╝

class PreSubmitWindow(tk.Toplevel):
    """Review a partially completed digital 4473 without A&D reconciliation."""
    def __init__(self, parent, settings):
        super().__init__(parent)
        self.title("Pre-Submit 4473 Check — NOT a transfer approval")
        self.geometry("850x660")
        self.configure(bg=C_BG)
        self.settings = settings
        tk.Label(self, text="PRE-SUBMIT 4473 CHECK", font=("Segoe UI", 16, "bold"),
                 bg=C_BG, fg=C_PURPLE).pack(pady=(16, 3))
        tk.Label(self, text="Buyer Section B + identification Section C (26.a/26.b) only. No A&D, NICS or transfer required.",
                 bg=C_BG, fg=C_GREY).pack()
        tk.Button(self, text="Select Partially Completed 4473 PDF", command=self._select,
                  font=("Segoe UI", 11), bg=C_PURPLE, fg="#000000").pack(pady=15)
        self.status = tk.Label(self, text="No PDF selected", bg=C_BG, fg=C_GREY)
        self.status.pack()
        frame = tk.Frame(self, bg=C_BG); frame.pack(fill="both", expand=True, padx=18, pady=10)
        self.output = tk.Text(frame, bg=C_CARD, fg=C_DARK, wrap="word", font=("Consolas", 10))
        scroll = tk.Scrollbar(frame, command=self.output.yview)
        self.output.configure(yscrollcommand=scroll.set)
        self.output.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        self.output.insert("end", "Pre-submit checks are preliminary. Missing or unreadable fields require review.\n"
                         "This does NOT replace a full audit, identity inspection, NICS, or transfer verification.")
        self.output.config(state="disabled")

    def _select(self):
        path = filedialog.askopenfilename(parent=self, title="Select unfinished 4473", filetypes=[("PDF", "*.pdf")])
        if not path:
            return
        try:
            from pre_submit import check_pre_submit
            form = parse_4473(path)
            issues = check_pre_submit(form, self.settings.get("business_state", "AZ"))
            self.status.config(text=Path(path).name)
            self.output.config(state="normal")
            self.output.delete("1.0", "end")
            self.output.insert("end", "PRE-SUBMIT ONLY — NOT A FULL AUDIT OR TRANSFER AUTHORIZATION\n")
            self.output.insert("end", f"Business state: {self.settings.get('business_state', 'AZ')}\n")
            self.output.insert("end", f"Transaction: {form.transaction_number or 'Not assigned'}\n\n")
            if issues:
                for i, (severity, box, message) in enumerate(issues, 1):
                    self.output.insert("end", f"{i}. [{severity}] Box {box}: {message}\n\n")
            else:
                self.output.insert("end", "No pre-submit issues detected in extractable fields.\n")
            self.output.insert("end", "\nAlways inspect original PDF and complete the normal transfer audit afterward.")
            self.output.config(state="disabled")
        except Exception as exc:
            messagebox.showerror("Pre-Submit Check", f"Could not inspect PDF: {exc}", parent=self)

class CoverageCheckWindow(tk.Toplevel):
    def __init__(self, parent, settings: dict):
        super().__init__(parent)
        self.title("Audit Coverage Check")
        self.geometry("620x460")
        self.resizable(True, True)
        self.configure(bg=C_BG)
        self.settings = settings
        self._build_ui()

    def _build_ui(self):
        tk.Label(self, text="Audit Coverage Check",
                 font=("Segoe UI", 14, "bold"), bg=C_BG, fg=C_DARK).pack(pady=(20, 2))
        tk.Label(self,
                 text="Upload an A&D export to check whether a completed audit exists\n"
                      "for that date range in the shared folder.",
                 font=("Segoe UI", 9), fg=C_GREY, bg=C_BG, justify="center").pack()

        f = tk.Frame(self, bg=C_BG); f.pack(fill="x", padx=20, pady=12)
        tk.Button(f, text="Select A&D Book PDF", font=("Segoe UI", 10),
                  width=24, cursor="hand2",
                  command=self._select_ad).pack(side="left")
        self.ad_lbl = tk.Label(f, text="No file selected",
                               fg=C_GREY, bg=C_BG, anchor="w")
        self.ad_lbl.pack(side="left", padx=10, fill="x", expand=True)

        self.check_btn = tk.Button(self, text="▶  Check Coverage",
                                   font=("Segoe UI", 11, "bold"),
                                   bg=C_BLUE, fg=C_BG, width=20, cursor="hand2",
                                   state="disabled", command=self._check)
        self.check_btn.pack(pady=8)

        tk.Frame(self, bg=C_BORDER, height=1).pack(fill="x", padx=20, pady=6)

        self.result_frame = tk.Frame(self, bg=C_BG)
        self.result_frame.pack(fill="both", expand=True, padx=20, pady=4)

        self._ad_path = None

    def _select_ad(self):
        path = filedialog.askopenfilename(
            title="Select A&D Book PDF", filetypes=[("PDF files", "*.pdf")])
        if path:
            self._ad_path = path
            self.ad_lbl.config(text=Path(path).name, fg=C_DARK)
            self.check_btn.config(state="normal")

    def _check(self):
        from ad_book_parser import parse_ad_book
        from batch_summary import detect_ad_date_range
        for w in self.result_frame.winfo_children():
            w.destroy()

        try:
            ad_records  = parse_ad_book(self._ad_path)
            ad_range    = detect_ad_date_range(ad_records)
            shared_path = self.settings.get("shared_audit_folder", "")
            result      = check_coverage(shared_path, ad_range)
        except Exception as e:
            tk.Label(self.result_frame, text=f"Error: {e}",
                     fg=C_RED, bg=C_BG, font=("Segoe UI", 10)).pack()
            return

        # Header
        if result["error"]:
            color, icon = C_RED, "✗"
            msg = result["error"]
        elif result["covered"]:
            color, icon = C_GREEN, "✓"
            log = result["logs"][0]
            msg = (f"Audit found — completed {log['completed']} "
                   f"by {log.get('operator','unknown')}  |  "
                   f"{log.get('forms_processed',0)} forms  |  "
                   f"{log.get('error_count',0)} errors")
        else:
            color, icon = C_RED, "✗"
            msg = "No completed audit found covering this date range."

        tk.Label(self.result_frame,
                 text=f"{icon}  A&D Range: {ad_range}",
                 font=("Segoe UI", 12, "bold"), fg=color, bg=C_BG).pack(pady=(4, 2))
        tk.Label(self.result_frame, text=msg,
                 font=("Segoe UI", 10), fg=color, bg=C_BG,
                 wraplength=560, justify="left").pack(pady=2)

        if result["all_logs"]:
            tk.Label(self.result_frame, text="All audits on record:",
                     font=("Segoe UI", 9, "bold"), fg=C_GREY, bg=C_BG).pack(anchor="w", pady=(10, 2))
            for log in result["all_logs"]:
                line = (f"  {log['completed']}  |  {log.get('ad_date_range','?')}  |  "
                        f"{log.get('forms_processed',0)} forms  |  "
                        f"errors: {log.get('error_count',0)}  |  {log.get('operator','')}")
                matched = log in result["logs"]
                tk.Label(self.result_frame, text=line,
                         font=("Segoe UI", 8),
                         fg=C_GREEN if matched else C_GREY,
                         bg=C_BG, anchor="w").pack(anchor="w")


# ╔══════════════════════════════════════════════════════╗
# ║           FFL Transfer Check Window                  ║
# ╚══════════════════════════════════════════════════════╝
class FflTransferWindow(tk.Toplevel):
    """
    Loads an A&D book, splits entries into FFL transfers vs needs-4473,
    then runs serial verification on the confirmed FFL transfers.
    """
    _FFL_PATTERN = r'\b\d{1,2}-\d{2}-\d{3}-\d{2}-[A-Z0-9]{2}-\d{5}\b'

    def __init__(self, parent, settings: dict):
        super().__init__(parent)
        self.title("FFL Transfer Check")
        self.geometry("660x520")
        self.resizable(True, True)
        self.configure(bg=C_BG)
        self.settings = settings
        self._ad_path = None
        self._build_ui()

    def _build_ui(self):
        tk.Label(self, text="FFL Transfer Check",
                 font=("Segoe UI", 14, "bold"), bg=C_BG, fg=C_DARK).pack(pady=(20, 2))
        tk.Label(self,
                 text="Upload an A&D book — the tool splits FFL transfers from\n"
                      "regular sales and verifies serials on FFL entries.",
                 font=("Segoe UI", 9), fg=C_GREY, bg=C_BG, justify="center").pack()

        f = tk.Frame(self, bg=C_BG); f.pack(fill="x", padx=20, pady=12)
        tk.Button(f, text="Select A&D Book PDF", font=("Segoe UI", 10),
                  width=24, cursor="hand2",
                  command=self._select_ad).pack(side="left")
        self.ad_lbl = tk.Label(f, text="No file selected", fg=C_GREY, bg=C_BG)
        self.ad_lbl.pack(side="left", padx=10)

        self.scan_btn = tk.Button(self, text="▶  Scan A&D Book",
                                  font=("Segoe UI", 11, "bold"),
                                  bg=C_BLUE, fg=C_BG, width=20, cursor="hand2",
                                  state="disabled", command=self._scan)
        self.scan_btn.pack(pady=6)

        tk.Frame(self, bg=C_BORDER, height=1).pack(fill="x", padx=20, pady=6)

        self.results_area = tk.Frame(self, bg=C_BG)
        self.results_area.pack(fill="both", expand=True, padx=20)

    def _select_ad(self):
        path = filedialog.askopenfilename(
            title="Select A&D Book PDF", filetypes=[("PDF files", "*.pdf")])
        if path:
            self._ad_path = path
            self.ad_lbl.config(text=Path(path).name, fg=C_DARK)
            self.scan_btn.config(state="normal")

    def _scan(self):
        import re
        from ad_book_parser import parse_ad_book
        for w in self.results_area.winfo_children():
            w.destroy()

        try:
            ad_records = parse_ad_book(self._ad_path)
        except Exception as e:
            tk.Label(self.results_area, text=f"Error reading A&D: {e}",
                     fg=C_RED, bg=C_BG).pack(); return

        non_voided   = [r for r in ad_records if not r.voided and r.serial_number]
        ffl_entries  = []
        needs_4473   = []
        ambiguous    = []

        for r in non_voided:
            name = (r.disposition_name or "").strip()
            addr = (r.disposition_address or "").strip()
            # FFL number in the name/address field
            has_ffl = bool(re.search(self._FFL_PATTERN, name + " " + addr))
            has_address = bool(re.search(
                r'\d+\s+[A-Z].*(?:ST|AVE|DR|RD|LN|BLVD|WAY|CT|PL)\b',
                addr.upper()))
            if has_ffl:
                ffl_entries.append(r)
            elif addr and has_address:
                needs_4473.append(r)
            else:
                ambiguous.append(r)

        # Summary
        tk.Label(self.results_area,
                 text=f"FFL Transfers: {len(ffl_entries)}  |  "
                      f"Needs 4473: {len(needs_4473)}  |  "
                      f"Ambiguous: {len(ambiguous)}",
                 font=("Segoe UI", 11, "bold"), fg=C_DARK, bg=C_BG).pack(pady=4)

        if needs_4473:
            tk.Label(self.results_area,
                     text=f"⚠  {len(needs_4473)} entries have a name+address — a 4473 is required for these. "
                          f"Run them through Bulk Form Check.",
                     font=("Segoe UI", 9), fg=C_RED, bg=C_BG,
                     wraplength=580, justify="left").pack(anchor="w", pady=2)

        if ambiguous:
            tk.Label(self.results_area,
                     text=f"⚠  {len(ambiguous)} entries are ambiguous (name only, no FFL number or address) — manual review needed.",
                     font=("Segoe UI", 9), fg="#f39c12", bg=C_BG,
                     wraplength=580, justify="left").pack(anchor="w", pady=2)

        if not ffl_entries:
            tk.Label(self.results_area,
                     text="No FFL transfer entries found to verify.",
                     fg=C_GREY, bg=C_BG, font=("Segoe UI", 10)).pack(pady=8)
            return

        # Build verification list for FFL entries
        to_verify = []
        for r in ffl_entries:
            to_verify.append({
                "txn":            r.serial_number,
                "date":           r.disposition_date or "",
                "make":           r.manufacturer or "",
                "model":          r.model or "",
                "firearm_type":   r.firearm_type or "",
                "caliber":        r.caliber or "",
                "serial_on_4473": r.serial_number,
                "source_path":    self._ad_path,
                "disposition_to": r.disposition_name or "",
            })

        tk.Button(self.results_area,
                  text=f"▶  Start Serial Verification ({len(ffl_entries)} firearms)",
                  font=("Segoe UI", 11, "bold"),
                  bg=C_GREEN, fg=C_BG, width=40, cursor="hand2",
                  command=lambda: self._run_verify(to_verify)).pack(pady=12)

    def _run_verify(self, to_verify):
        win = SerialVerificationWindow(self, to_verify)
        self.wait_window(win)
        if win.verifications:
            matched  = sum(1 for v in win.verifications if v["match"])
            total    = len(win.verifications)
            folder = (self.settings.get("shared_audit_folder") or "").strip()
            store = self.settings.get("store_name", "")
            if folder:
                write_ffl_verify_event(folder, store=store, verifications=win.verifications)
            messagebox.showinfo(
                "FFL Verification Complete",
                f"{matched}/{total} serials verified as matching.\n"
                f"{'All good ✓' if matched == total else 'Discrepancies found — review results.'}",
                parent=self
            )


# ╔══════════════════════════════════════════════════════╗
# ║          Manual Counter Verify Window                ║
# ╚══════════════════════════════════════════════════════╝
class ManualVerifyWindow(tk.Toplevel):
    """
    For handwritten / counter forms — paste the A&D release page text,
    the tool extracts serials and queues up Serial + NICS + CWP verification.
    """
    def __init__(self, parent, settings: dict):
        super().__init__(parent)
        self.title("Manual Counter Verify")
        self.geometry("660x540")
        self.resizable(True, True)
        self.configure(bg=C_BG)
        self.settings = settings
        self._build_ui()

    def _build_ui(self):
        tk.Label(self, text="Manual Counter Verify",
                 font=("Segoe UI", 14, "bold"), bg=C_BG, fg=C_DARK).pack(pady=(18, 2))
        tk.Label(self,
                 text="Paste the A&D release/disposition page text from Bravo below.",
                 font=("Segoe UI", 9), fg=C_GREY, bg=C_BG).pack()

        # A&D paste area
        paste_frame = tk.Frame(self, bg=C_BG)
        paste_frame.pack(fill="x", padx=20, pady=10)
        self.ad_text = tk.Text(paste_frame, height=8, font=("Segoe UI", 9),
                               wrap="word", relief="solid", bd=1)
        scroll = ttk.Scrollbar(paste_frame, orient="vertical", command=self.ad_text.yview)
        self.ad_text.configure(yscrollcommand=scroll.set)
        self.ad_text.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")

        paste_btn_row = tk.Frame(self, bg=C_BG); paste_btn_row.pack(pady=4)
        tk.Button(paste_btn_row, text="📋 Paste from Clipboard",
                  font=("Segoe UI", 9), width=20, cursor="hand2",
                  command=self._paste_clipboard).pack(side="left", padx=6)

        # Options
        opts = tk.Frame(self, bg=C_BG); opts.pack(fill="x", padx=24, pady=6)
        self.nics_var = tk.BooleanVar(value=True)
        self.cwp_var  = tk.BooleanVar(value=False)
        tk.Checkbutton(opts, text="NTN / NICS check required",
                       variable=self.nics_var, font=("Segoe UI", 10),
                       bg=C_BG, fg=C_DARK, selectcolor=C_CARD,
                       activebackground=C_BG).pack(anchor="w")
        tk.Checkbutton(opts, text="CWP / Permit exempt (verify not expired)",
                       variable=self.cwp_var, font=("Segoe UI", 10),
                       bg=C_BG, fg=C_DARK, selectcolor=C_CARD,
                       activebackground=C_BG).pack(anchor="w", pady=(4, 0))

        ttk.Separator(self, orient="horizontal").pack(fill="x", padx=20, pady=10)

        tk.Button(self, text="▶  Start Verification",
                  font=("Segoe UI", 12, "bold"),
                  bg=C_GREEN, fg=C_BG, width=24, cursor="hand2",
                  command=self._start).pack(pady=4)

        self.status_lbl = tk.Label(self, text="", font=("Segoe UI", 9),
                                   fg=C_RED, bg=C_BG, wraplength=600)
        self.status_lbl.pack(pady=4)

    def _paste_clipboard(self):
        try:
            text = self.clipboard_get()
            self.ad_text.delete("1.0", tk.END)
            self.ad_text.insert("1.0", text)
        except tk.TclError:
            messagebox.showinfo("Clipboard", "Nothing in clipboard.", parent=self)

    def _parse_ad_paste(self, text: str) -> list:
        """
        Extract firearm entries from pasted A&D release page text.
        Bravo A&D release pages show lines like:
          Serial | Make | Model | Type | Caliber | Date | Disposed To
        Returns list of dicts with make/model/serial/type/caliber.
        """
        import re
        entries = []
        lines = text.strip().splitlines()
        # Look for lines containing an obvious serial number pattern
        # (alphanumeric, 4-20 chars, not all letters)
        serial_re = re.compile(r'\b([A-Z0-9]{4,20})\b')
        for line in lines:
            stripped = line.strip()
            if not stripped:
                continue
            # Skip header lines
            if any(h in stripped for h in
                   ("Serial", "Make", "Model", "Caliber", "Type",
                    "Disposition", "Receipt", "Manufacturer", "Importer")):
                continue
            serials = serial_re.findall(stripped.upper())
            if not serials:
                continue
            # Use all tokens to guess fields by position
            tokens = stripped.split()
            entry = {
                "serial_on_4473": serials[0] if serials else "",
                "make":  tokens[0] if len(tokens) > 0 else "",
                "model": tokens[1] if len(tokens) > 1 else "",
                "firearm_type": "",
                "caliber": "",
                "txn":  "Manual",
                "date": "",
            }
            entries.append(entry)
        return entries

    def _start(self):
        text = self.ad_text.get("1.0", "end-1c").strip()
        if not text:
            self.status_lbl.config(text="Paste the A&D release page text first.")
            return

        entries = self._parse_ad_paste(text)
        if not entries:
            self.status_lbl.config(
                text="No firearm entries found in pasted text. "
                     "Make sure you pasted the A&D disposition page from Bravo.")
            return

        to_verify = []
        for e in entries:
            # Serial verification for every firearm
            to_verify.append({"type": "serial", **e})

        if self.nics_var.get():
            # One NICS check item — employee pastes result
            to_verify.append({
                "type":      "nics_check",
                "txn":       "Manual",
                "date":      "",
                "ntn":       "",   # employee pastes full NICS text — NTN parsed from it
                "box27a":    "",
                "box27c":    "",
                "box36":     "",
                "buyer_name":"",
            })

        if self.cwp_var.get():
            to_verify.append({
                "type":         "cwp",
                "txn":          "Manual",
                "date":         "",
                "permit_type":  "CWP",
                "permit_number":"",
                "expiration_on_form": "",
            })

        self.withdraw()
        win = SerialVerificationWindow(self, to_verify)
        self.wait_window(win)
        self.destroy()


# ╔══════════════════════════════════════════════════════╗
# ║                  Main App                            ║
# ╚══════════════════════════════════════════════════════╝
class AuditCancelled(Exception):
    """Raised at safe checkpoints between PDF files."""


class AuditApp:
    def __init__(self, root):
        self.root = root
        self.root.title(f"4473 / A&D Compliance Audit Tool  {VERSION}")
        self.root.geometry("640x560")
        self.root.resizable(False, False)
        self.root.configure(bg=C_BG)

        self.mode = None          # 'single' or 'bulk'
        self.ad_path = None
        self.form_paths = []
        self.verification_results = []
        self._matrix_running = False
        self._last_forms   = []
        self._last_results = []
        self._settings     = load_settings(APP_DIR)
        self._update_banner = None   # holds the banner frame when update available
        self._license_info = None
        # Soft-pull shared settings profiles (open days, toggles, …) if Shared folder set
        try:
            from settings_sync import apply_remote_profiles
            folder = self._settings.get("shared_audit_folder", "")
            if folder:
                result = apply_remote_profiles(self._settings, folder)
                if result.get("updated"):
                    save_settings(APP_DIR, self._settings)
        except Exception:
            pass

        if not self._run_startup_gates():
            return

        self._show_landing()

        # Background update check — runs silently, shows banner if newer version found
        check_for_update(VERSION, self._on_update_available)

    def _run_startup_gates(self) -> bool:
        """First-run wizard + optional license enforcement. Return False if app should exit."""
        if needs_setup(self._settings):
            wiz = SetupWizard(self.root, APP_DIR, self._settings, US_STATE_CODES)
            self.root.wait_window(wiz)
            if not wiz.result:
                self.root.destroy()
                return False
            self._settings.update(wiz.result)
            if self._settings.get("license_key"):
                try:
                    save_license_key_file(APP_DIR, self._settings["license_key"])
                except Exception:
                    pass
            save_settings(APP_DIR, self._settings)

        info = evaluate_license(APP_DIR, self._settings, VERSION)
        self._license_info = info
        if not info.get("can_continue", True):
            messagebox.showerror(
                "License required",
                info.get("reason") or "A valid store license is required to use this app.",
                parent=self.root,
            )
            self.root.destroy()
            return False
        if info.get("present") and not info.get("ok"):
            messagebox.showwarning("License", info.get("reason") or "License issue.", parent=self.root)
        return True

    def _check_updates_manually(self):
        """User-initiated update check, with visible success/failure feedback."""
        if getattr(self, "_manual_update_check_running", False):
            return
        self._manual_update_check_running = True
        btn = getattr(self, "_check_update_btn", None)
        if btn and btn.winfo_exists():
            btn.configure(text="Checking for updates…", state="disabled")

        def finish():
            self._manual_update_check_running = False
            button = getattr(self, "_check_update_btn", None)
            if button and button.winfo_exists():
                button.configure(text="↻ Check for Updates", state="normal")

        def available(latest):
            def show():
                finish()
                self._show_update_banner(latest)
            self.root.after(0, show)

        def current(latest):
            def show():
                finish()
                messagebox.showinfo("Check for Updates",
                                    f"You're up to date (v{VERSION}).\nLatest published version: {latest}",
                                    parent=self.root)
            self.root.after(0, show)

        def failed(error):
            def show():
                finish()
                messagebox.showwarning("Update Check Failed",
                    "Could not check GitHub for updates. Your installed app has not changed.\n\n"
                    + error + "\n\nCheck your connection and try again.", parent=self.root)
            self.root.after(0, show)

        check_for_update(VERSION, available, current, failed)

    def _on_update_available(self, new_version: str):
        self.root.after(0, lambda: self._show_update_banner(new_version))

    def _show_update_banner(self, new_version: str):
        """Prominent, dismissible update prompt; never blocks auditing after dismissal."""
        if getattr(self, "_update_dialog", None) and self._update_dialog.winfo_exists():
            return
        dlg = tk.Toplevel(self.root)
        self._update_dialog = dlg
        dlg.title("4473 Audit Tool — Update Available")
        dlg.configure(bg=C_BG)
        dlg.geometry("510x285")
        dlg.resizable(False, False)
        dlg.transient(self.root)
        dlg.grab_set()
        dlg.protocol("WM_DELETE_WINDOW", dlg.destroy)
        tk.Label(dlg, text="SOFTWARE UPDATE AVAILABLE", bg=C_BG, fg=C_GREEN,
                 font=("Segoe UI", 17, "bold")).pack(pady=(24, 8))
        tk.Label(dlg, text=f"Current version: {VERSION}     New version: {new_version}",
                 bg=C_BG, fg="white", font=("Segoe UI", 12)).pack(pady=6)
        tk.Label(dlg, text="Update now to get the latest fixes and audit checks.\n"
                 "You can dismiss this reminder and continue working.",
                 bg=C_BG, fg="#c9d1d9", font=("Segoe UI", 10), justify="center").pack(pady=9)
        status = tk.StringVar(value="")
        buttons = tk.Frame(dlg, bg=C_BG)
        buttons.pack(pady=(9, 4))
        update_btn = tk.Button(buttons, text="UPDATE NOW", font=("Segoe UI", 12, "bold"),
                 bg="#238636", fg="white", width=16,
                 command=lambda: self._do_update(new_version, dlg, status, update_btn))
        update_btn.pack(side="left", padx=8)
        tk.Button(buttons, text="REMIND ME LATER", font=("Segoe UI", 10),
                  bg="#30363d", fg="white", width=17,
                  command=dlg.destroy).pack(side="left", padx=8)
        tk.Label(dlg, textvariable=status, bg=C_BG, fg="#f8b84e",
                 font=("Segoe UI", 10), wraplength=470).pack(pady=5)
        dlg.lift()
        dlg.focus_force()

    def _do_update(self, new_version: str, dialog, status, button):
        if not getattr(sys, "frozen", False):
            messagebox.showinfo("Update", "Auto-update works in the compiled Windows EXE only.",
                                parent=dialog)
            return
        button.config(state="disabled")
        status.set("Downloading update…")

        def _progress(msg):
            self.root.after(0, lambda m=msg: status.set(m) if dialog.winfo_exists() else None)

        def _done(bat_path):
            def _finish():
                if dialog.winfo_exists():
                    status.set(f"Version {new_version} downloaded. Restarting…")
                self.root.after(600, lambda: launch_updater_and_exit(bat_path))
            self.root.after(0, _finish)

        def _error(msg):
            def _show_error():
                if dialog.winfo_exists():
                    status.set("Update failed. Your current app is unchanged.")
                    button.config(state="normal")
                    messagebox.showerror("Update failed", msg, parent=dialog)
            self.root.after(0, _show_error)

        download_and_replace(Path(sys.executable), new_version, _progress, _done, _error)

    def _open_nics_window(self):
        loaded_forms   = getattr(self, "_last_forms",   [])
        loaded_results = getattr(self, "_last_results", [])
        NicsCheckWindow(self.root, loaded_forms, loaded_results)

    def _open_settings(self):
        def _on_settings_saved(s):
            self._settings = s
            # Refresh landing so MUST COMPLETE SETUP banner updates after sell setup.
            if self.mode is None:
                self._show_landing()
        SettingsWindow(self.root, APP_DIR, on_save=_on_settings_saved)

    def _open_support(self):
        from support_ui import SupportWindow
        SupportWindow(self.root, APP_DIR, self._settings, version=VERSION)

    def _open_coverage_check(self):
        CoverageCheckWindow(self.root, self._settings)

    def _open_activity_coverage(self):
        ActivityCoverageWindow(self.root, self._settings)

    def _open_ffl_transfer(self):
        FflTransferWindow(self.root, self._settings)

    # ── Landing screen ────────────────────────────────────────────────────────
    def _license_banner_text(self) -> str:
        info = getattr(self, "_license_info", None) or {}
        store = (self._settings.get("store_name") or "").strip() or "store unset"
        if info.get("present") and info.get("ok"):
            payload = info.get("payload") or {}
            exp = (payload.get("expires") or "").strip() or "no expiry"
            return f"Licensed · {store} · expires {exp}"
        if info.get("present") and not info.get("ok"):
            return f"License problem · {info.get('reason') or 'invalid key'}"
        if info.get("enforced"):
            return "License required"
        return f"{store} · unlicensed build (dev / internal OK)"

    def _show_about(self):
        info = getattr(self, "_license_info", None) or evaluate_license(APP_DIR, self._settings, VERSION)
        payload = info.get("payload") or {}
        lines = [
            f"PawnCo 4473 / A&D Compliance Audit Tool {VERSION}",
            "",
            "Local-only compliance checks. Customer/firearm records stay on this PC.",
            "Do not send real 4473/A&D PDFs to AI tools or cloud OCR.",
            "",
            "DISCLAIMER",
            "Helper / double-check only — not legal advice.",
            "You remain responsible for federal, state, and local law.",
            "Always fully review the original 4473; missed errors remain yours.",
            "Completed NICS/POC (or valid exemption) required before firearm release.",
            "Software is provided AS IS; authors are NOT LIABLE.",
            "",
            f"Store: {self._settings.get('store_name') or '(not set)'}",
            f"License: {info.get('reason') or 'n/a'}",
        ]
        if payload:
            lines.append(f"License store: {payload.get('store') or ''}")
            lines.append(f"Issued: {payload.get('issued') or ''}")
            lines.append(f"Expires: {payload.get('expires') or 'never'}")
        lines.extend([
            "",
            "Commercial distribution: EXE + version.txt + license.key only.",
            "See TERMS_OF_USE.md and SALES_AND_ROLLOUT.md (owner docs).",
            "",
            "© PawnCo. All rights reserved.",
        ])
        messagebox.showinfo("About / License", "\n".join(lines), parent=self.root)

    def _show_landing(self):
        self._clear_root()
        self.mode = None
        self.root.configure(bg=C_BG)
        self.root.geometry("660x520")
        self.root.resizable(True, True)
        self.root.minsize(540, 400)
        tk.Label(self.root, text="4473 / A&D COMPLIANCE AUDIT", font=("Segoe UI", 17, "bold"), bg=C_BG, fg=C_DARK).pack(pady=(10, 2))
        tk.Label(self.root, text=f"{VERSION} · Local compliance checks", bg=C_BG, fg=C_GREY).pack()
        tk.Label(
            self.root, text=self._license_banner_text(),
            bg=C_BG, fg=C_BLUE, font=("Segoe UI", 8),
        ).pack(pady=(0, 2))
        tk.Label(
            self.root,
            text="Helper tool only — you must know the law. Double-check aid; always review the original 4473; background check required before release.",
            bg=C_BG, fg=C_GREY, font=("Segoe UI", 8), wraplength=620,
        ).pack(pady=(0, 4))
        # Sell-mode setup banner — only when product_mode=sell and gaps remain.
        try:
            from sell_setup import is_sell_mode, sell_setup_gaps
            if is_sell_mode(self._settings):
                gaps = sell_setup_gaps(self._settings)
                if gaps:
                    banner = tk.Frame(self.root, bg=C_RED)
                    banner.pack(fill="x", padx=18, pady=(0, 6))
                    tk.Label(
                        banner,
                        text="MUST COMPLETE SETUP",
                        font=("Segoe UI", 11, "bold"),
                        bg=C_RED, fg="#ffffff",
                    ).pack(pady=(4, 0))
                    tk.Label(
                        banner,
                        text=" · ".join(gaps[:3]) + ("…" if len(gaps) > 3 else ""),
                        font=("Segoe UI", 8),
                        bg=C_RED, fg="#ffffff", wraplength=600,
                    ).pack(pady=(0, 4))
        except Exception:
            pass
        grid = tk.Frame(self.root, bg=C_BG)
        grid.pack(fill="both", expand=True, padx=18, pady=8)
        for c in range(2): grid.columnconfigure(c, weight=1, uniform="main")
        for r in range(2): grid.rowconfigure(r, weight=1)
        actions = [("Single Form Check", lambda: self._show_audit("single")),
                   ("Pre-Form Check", self._open_pre_submit),
                   ("Incoming Firearm Check", lambda: IncomingCheck(self.root, self._settings)),
                   ("FFL Transfer Check", self._open_ffl_transfer)]
        for i,(label,cmd) in enumerate(actions):
            tk.Button(grid,text=label,command=cmd,font=("Segoe UI",12,"bold"),bg=C_CARD,fg=C_BLUE,activebackground=C_BORDER,activeforeground=C_DARK,wraplength=230).grid(row=i//2,column=i%2,sticky="nsew",padx=4,pady=4)
        footer = tk.Frame(self.root,bg=C_BG)
        footer.pack(fill="x",padx=18,pady=(0,10))
        actions = [
            ("Bulk Form Check", lambda: self._show_audit("bulk")),
            ("Gun Book Audit — Beta", self._open_gunbook_beta),
            ("Manual Counter Verify", self._open_manual_verify),
            ("Daily / Range Coverage", self._open_activity_coverage),
            ("Audit Coverage Check", self._open_coverage_check),
            ("Past Audit Reports", self._open_reports_folder),
            ("Support", self._open_support),
            ("Check for Updates", self._check_updates_manually),
            ("Settings", self._open_settings),
            ("About / License", self._show_about),
        ]
        for c in range(3): footer.columnconfigure(c,weight=1,uniform="small")
        for i,(label,cmd) in enumerate(actions):
            btn=tk.Button(footer,text=label,command=cmd,font=("Segoe UI",9),bg=C_CARD,fg=C_DARK,wraplength=155)
            btn.grid(row=i//3,column=i%3,sticky="ew",padx=4,pady=4)
            if label == "Check for Updates":
                self._check_update_btn = btn

    def _open_gunbook_beta(self):
        GunBookBetaHub(
            self.root,
            app_dir=APP_DIR,
            version=VERSION,
            on_back=self._show_landing,
        )

    def _open_pre_submit(self):
        PreSubmitWindow(self.root, self._settings)

    def _open_manual_verify(self):
        ManualVerifyWindow(self.root, self._settings)

    def _show_audit(self, mode: str):
        self.mode = mode
        self._project_path = None
        self.ad_path = None
        self.form_paths = []
        self.verification_results = []
        self._clear_root()

        self.root.configure(bg=C_BG)
        self.root.geometry("760x690")
        pad = {"padx": 20, "pady": 6}

        # Header strip
        mode_color = C_BLUE if mode == "single" else C_GREEN
        hdr = tk.Frame(self.root, bg=mode_color, height=4)
        hdr.pack(fill="x")

        tk.Label(self.root,
                 text=f"{'SINGLE FORM CHECK' if mode == 'single' else 'BULK FORM CHECK'}",
                 font=("Segoe UI", 15, "bold"),
                 bg=C_BG, fg=mode_color).pack(pady=(14, 2))

        tk.Label(self.root,
                 text=f"4473 / A&D Compliance Audit  ·  {VERSION}",
                 font=("Segoe UI", 8), fg=C_GREY, bg=C_BG).pack()

        # back button
        back = tk.Button(self.root, text="← Back", font=("Segoe UI", 9),
                         fg=C_GREY, bg=C_BG, relief="flat", cursor="hand2",
                         activeforeground=C_BLUE, activebackground=C_BG,
                         command=lambda: self._show_landing() if not (getattr(self, "_audit_worker", None) and self._audit_worker.is_alive()) else messagebox.showwarning("Audit running", "Cancel the audit before leaving."))
        back.pack(anchor="w", padx=20, pady=(4, 0))

        # Single combined file picker (both modes)
        f1 = tk.Frame(self.root, bg=C_BG); f1.pack(fill="x", **pad)
        tk.Button(f1, text="Select All Files", width=26,
                  command=self._select_all_files).pack(side="left")
        self.form_label = tk.Label(f1, text="No files selected", fg=C_GREY, bg=C_BG, anchor="w")
        self.form_label.pack(side="left", padx=10, fill="x", expand=True)

        tk.Label(self.root, bg=C_BG,
                 text="Select A&D book + 4473s + Form 4s + 3310s all together — auto-detected.",
                 font=("Segoe UI", 8), fg=C_GREY).pack()

        # Bulk mode also gets separate A&D / forms pickers
        if mode == "bulk":
            sep_label = tk.Label(self.root, text="— or select separately —",
                                 font=("Segoe UI", 8), fg=C_GREY, bg=C_BG)
            sep_label.pack(pady=(6, 0))

            f2 = tk.Frame(self.root, bg=C_BG); f2.pack(fill="x", padx=20, pady=3)
            tk.Button(f2, text="Select A&D Book PDF", width=26,
                      command=self._select_ad).pack(side="left")
            self.ad_label = tk.Label(f2, text="No file selected", fg=C_GREY, bg=C_BG, anchor="w")
            self.ad_label.pack(side="left", padx=10, fill="x", expand=True)

            f3 = tk.Frame(self.root, bg=C_BG); f3.pack(fill="x", padx=20, pady=3)
            tk.Button(f3, text="Select 4473 / Form 4 / 3310 Files", width=26,
                      command=self._select_forms).pack(side="left")
            self.forms_only_label = tk.Label(f3, text="No files selected", fg=C_GREY, bg=C_BG, anchor="w")
            self.forms_only_label.pack(side="left", padx=10, fill="x", expand=True)
        else:
            self.ad_label        = None
            self.forms_only_label = None

        if mode == "bulk":
            pf = tk.Frame(self.root, bg=C_BG); pf.pack(fill="x", padx=20, pady=4)
            tk.Button(pf, text="New Saved Audit", command=self._new_project).pack(side="left", padx=3)
            tk.Button(pf, text="Open Saved Audit", command=self._open_project).pack(side="left", padx=3)
            self.project_label = tk.Label(pf, text="One-time audit", bg=C_BG, fg=C_GREY)
            self.project_label.pack(side="left", padx=5)
            tk.Label(
                self.root,
                text=("Tip: use New/Open Saved Audit to keep one A&D book and add 4473 batches over time. "
                      "Duplicate versions are de-duped; forms outside the A&D date range are marked Outside "
                      "(not treated as missing A&D). Full Gun Book Beta checklist tab is not shipped yet."),
                font=("Segoe UI", 8), fg=C_GREY, bg=C_BG, wraplength=700, justify="left",
            ).pack(padx=20, anchor="w")
            self.retry_timeout = tk.BooleanVar(value=False)
            tk.Checkbutton(self.root, text="Retry unresolved files (60 seconds instead of 20)", variable=self.retry_timeout, bg=C_BG, fg=C_GREY, selectcolor=C_CARD).pack()
        # run button
        btn_color = C_BLUE if mode == "single" else C_GREEN
        self.run_button = tk.Button(
            self.root, text="▶  RUN AUDIT", font=("Segoe UI", 12, "bold"),
            bg=btn_color, fg=C_BG, width=22, height=2,
            command=self._run_clicked
        )
        self.run_button.pack(pady=(12, 4))
        self.cancel_button = tk.Button(self.root, text="Save & Pause Audit" if mode == "bulk" else "Cancel Audit", state="disabled",
                                       command=self._cancel_audit)
        self.cancel_button.pack(pady=(0, 6))
        if mode == "bulk":
            self.partial_button = tk.Button(self.root, text="Finish Audit Now (Partial)", state="disabled", command=self._request_partial)
            self.partial_button.pack(pady=(0, 4))

        self.status_label = tk.Label(self.root, text="", fg=C_GREY, bg=C_BG,
                                     wraplength=560, justify="left", font=("Segoe UI", 9))
        self.status_label.pack(pady=4, padx=20, fill="x")

        self.progress = ttk.Progressbar(self.root, mode="determinate", length=500, maximum=100)
        self.progress_detail = tk.Label(self.root, text="", fg=C_GREY, bg=C_BG,
                                         font=("Segoe UI", 9))
        self.progress_detail.pack(pady=2)
        self.progress.pack(pady=8)

        tk.Label(self.root,
                 text="Report opens in your browser when complete.",
                 font=("Segoe UI", 8), fg="#999", bg=C_BG).pack(side="bottom", pady=4)

        self.reports_link = tk.Label(
            self.root, text="View past reports folder",
            font=("Segoe UI", 8, "underline"), fg=C_BLUE, bg=C_BG, cursor="hand2"
        )
        self.reports_link.pack(side="bottom", pady=(0, 6))
        self.reports_link.bind("<Button-1>", lambda e: self._open_reports_folder())

    # ── File selection ────────────────────────────────────────────────────────
    def _select_all_files(self):
        paths = filedialog.askopenfilenames(
            title="Select A&D Book PDF + all 4473 / Form 4 / 3310 files",
            filetypes=[("PDF files", "*.pdf")]
        )
        if paths:
            self.form_paths = list(paths)
            self.ad_path    = None   # reset; auto-detected from the pool
            count = len(paths)
            self.form_label.config(text=f"{count} file(s) selected", fg=C_DARK)

    def _select_ad(self):
        path = filedialog.askopenfilename(
            title="Select A&D Book PDF", filetypes=[("PDF files", "*.pdf")])
        if path:
            self.ad_path = path
            if self.ad_label:
                self.ad_label.config(text=os.path.basename(path), fg=C_DARK)

    def _select_forms(self):
        paths = filedialog.askopenfilenames(
            title="Select 4473 / Form 4 / 3310 PDFs",
            filetypes=[("PDF files", "*.pdf")])
        if paths:
            # Merge with any existing form_paths from the combined picker
            existing = [p for p in self.form_paths if p not in paths]
            self.form_paths = existing + list(paths)
            if self.forms_only_label:
                self.forms_only_label.config(text=f"{len(paths)} file(s) selected", fg=C_DARK)
            self.form_label.config(
                text=f"{len(self.form_paths)} file(s) total", fg=C_DARK)

    def _new_project(self):
        folder = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "PawnCo" / "Audit Projects"
        folder.mkdir(parents=True, exist_ok=True)
        path = filedialog.asksaveasfilename(initialdir=folder, defaultextension=".sqlite3", filetypes=[("Audit project", "*.sqlite3")])
        if path:
            self._project_path = path
            self.project_label.config(text=Path(path).stem)

    def _open_project(self):
        folder = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "PawnCo" / "Audit Projects"
        path = filedialog.askopenfilename(initialdir=folder, filetypes=[("Audit project", "*.sqlite3")])
        if not path: return
        project = Project(path)
        try:
            self.form_paths = project.paths("form")
            books = project.paths("ad")
            self.ad_path = books[0] if books else None
        finally: project.close()
        self._project_path = path
        self.project_label.config(text=Path(path).stem)
        self.form_label.config(text=f"{len(self.form_paths)} saved files")
        if self.ad_path: self.ad_label.config(text=os.path.basename(self.ad_path))

    # ── Run ───────────────────────────────────────────────────────────────────
    def _run_clicked(self):
        if getattr(self, "_audit_worker", None) and self._audit_worker.is_alive():
            return
        if not self.form_paths:
            messagebox.showwarning("Missing Files", "Please select your files first.")
            return
        self._timeout = 60 if self.mode == "bulk" and self.retry_timeout.get() else 20
        if self.mode == "bulk":
            if not self._project_path:
                folder = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "PawnCo" / "Audit Projects"
                self._project_path = str(folder / ("Audit_" + datetime.now().strftime("%Y%m%d_%H%M%S_%f") + ".sqlite3"))
                self.project_label.config(text=Path(self._project_path).stem)
            project = Project(self._project_path)
            try:
                project.add(self.form_paths, "form")
                if self.ad_path: project.add([self.ad_path], "ad")
                self.form_paths = project.paths("form")
            finally: project.close()
        self._audit_cancel = threading.Event()
        self._partial_requested = threading.Event()
        if self.mode == "bulk": self.partial_button.config(state="normal")
        self._audit_events = queue.Queue()
        self._audit_last_count = (0, 100)
        self._audit_started = time.monotonic()
        self._stage_started = self._audit_started
        self.run_button.config(state="disabled")
        self.cancel_button.config(state="normal")
        self.progress.config(value=0)
        self.status_label.config(text="Preparing audit...", fg=C_GREY)
        from worker_tuning import clamp_bulk_workers, DEFAULT_BULK_WORKERS
        self._bulk_workers = (
            clamp_bulk_workers(self._settings.get("bulk_parser_workers", DEFAULT_BULK_WORKERS))
            if self.mode == "bulk" else 1
        )
        speed = f" | Workers: {self._bulk_workers}" if self.mode == "bulk" else " | Workers: 1"
        self.progress_detail.config(text="0% | Elapsed: 0:00" + speed)
        # All PDF parsing and matching runs off the Tk UI thread.
        self._audit_worker = threading.Thread(target=self._audit_background, daemon=True)
        self._audit_worker.start()
        self.root.after(100, self._poll_audit_events)

    def _request_partial(self):
        self._partial_requested.set()
        self.partial_button.config(state="disabled")
        self.status_label.config(text="Partial report requested; finishing current bounded batch...", fg=C_GOLD)

    def _cancel_audit(self):
        self._audit_cancel.set()
        self.cancel_button.config(state="disabled")
        self.status_label.config(text="Cancel requested. Stopping current PDF worker...", fg=C_GOLD)

    def _audit_background(self):
        try:
            data = self._run_pipeline(progress=lambda stage, done, total:
                                      self._audit_events.put(("progress", stage, done, total)),
                                      cancel=self._audit_cancel)
            self._audit_events.put(("complete", data))
        except (AuditCancelled, Cancelled, InterruptedError):
            self._audit_events.put(("cancelled",))
        except Exception as exc:
            self._audit_events.put(("error", str(exc), traceback.format_exc()))

    def _poll_audit_events(self):
        try:
            while True:
                event = self._audit_events.get_nowait()
                if event[0] == "progress":
                    _, stage, done, total = event
                    percent = round(100 * done / max(total, 1))
                    self.progress.config(value=percent)
                    self.status_label.config(text=stage, fg=C_GREY)
                    self._audit_last_count = (done, total)
                    self._stage_started = time.monotonic()
                elif event[0] == "complete":
                    self.cancel_button.config(state="disabled")
                    if self.mode == "bulk": self.partial_button.config(state="disabled")
                    self._finish_pipeline(*event[1])
                    return
                elif event[0] == "cancelled":
                    self.cancel_button.config(state="disabled")
                    if self.mode == "bulk": self.partial_button.config(state="disabled")
                    self.run_button.config(state="normal")
                    self.status_label.config(text="Audit paused. Completed PDF parsing saved. Run Audit to resume.", fg=C_GOLD)
                    return
                elif event[0] == "error":
                    self.cancel_button.config(state="disabled")
                    if self.mode == "bulk": self.partial_button.config(state="disabled")
                    self.run_button.config(state="normal")
                    self.status_label.config(text="Audit failed: " + event[1], fg=C_RED)
                    messagebox.showerror("Audit Error", event[1])
                    return
        except queue.Empty:
            pass
        elapsed = int(time.monotonic() - self._audit_started)
        done, total = getattr(self, "_audit_last_count", (0, 1))
        workers = getattr(self, "_bulk_workers", 1 if self.mode != "bulk" else 10)
        self.progress_detail.config(
            text=(
                f"{done:,} / {total:,} | Elapsed: {elapsed//60}:{elapsed%60:02d} | "
                f"Workers: {workers} | "
                f"Stage: {int(time.monotonic()-getattr(self, '_stage_started', self._audit_started))}s"
            )
        )
        self.root.after(150, self._poll_audit_events)

    def _finish_pipeline(self, report_path, forms, results, ad_records, form4_records, summary, parsed_ad_path):
        self.ad_path = parsed_ad_path
        self.progress.config(value=100)
        self.run_button.config(state="normal")
        try:
            if self.mode == "single":
                # Build list of items to verify (skip skipped/handwritten forms).
                # Three types of items can appear:
                #  'serial'    -- physical serial on firearm vs 4473
                #  'cwp'       -- CWP expiration date when Box 29 is used
                #  'alien_doc' -- alien/admission number expiration when Box 19 is non-USA
                to_verify = []
                for form, result in zip(forms, results):
                    if form.skipped_unreadable:
                        continue
                    txn  = result.transaction_number or form.source_filename
                    date = form.box36_date_transferred or form.box23_certification_date or ""

                    # Firearm serial number verifications (Settings toggle + PRC pack)
                    if (self._settings.get("serial_verify_enabled", True)
                            and self._settings.get("prc_verify_enabled", True)):
                        for fl in form.firearms:
                            if fl.serial_number:
                                to_verify.append({
                                    "type":           "serial",
                                    "txn":            txn,
                                    "date":           date,
                                    "make":           fl.manufacturer,
                                    "model":          fl.model,
                                    "firearm_type":   fl.firearm_type,
                                    "caliber":        fl.caliber,
                                    "serial_on_4473": fl.serial_number,
                                    "source_path":    form.source_path,
                                })

                    # CWP verification (Box 29 checked) — also under PRC pack
                    if (self._settings.get("cwp_check_enabled", True)
                            and self._settings.get("prc_verify_enabled", True)
                            and getattr(form, "box29_permit_exempt", False)):
                        to_verify.append({
                            "type":         "cwp",
                            "txn":          txn,
                            "date":         date,
                            "permit_type":  getattr(form, "box29_permit_type", "") or "CWP",
                            "permit_number": getattr(form, "box29_permit_number", ""),
                            "expiration_on_form": getattr(form, "box29_permit_expiration", ""),
                        })

                    # Alien/admission number verification (Box 19 non-USA + Box 20 populated)
                    if (self._settings.get("prc_verify_enabled", True)
                            and not getattr(form, "citizenship_usa", True)
                            and getattr(form, "citizenship_other_country", "")
                            and getattr(form, "alien_number", "")):
                        to_verify.append({
                            "type":         "alien_doc",
                            "txn":          txn,
                            "date":         date,
                            "country":      getattr(form, "citizenship_other_country", ""),
                            "alien_number": getattr(form, "alien_number", ""),
                        })

                    # NICS paste verification — required when form has an NTN
                    # and is NOT a CWP exempt (CWP has its own check above).
                    # Box 28 NFA exempt is also skipped here since the NFA
                    # approval process IS the background check.
                    # Gated by ntn_verify_enabled (sell Phase 1) + legacy paste toggle.
                    ntn = getattr(form, "box27b_ntn", "").strip()
                    is_cwp     = getattr(form, "box29_permit_exempt", False)
                    is_nfa     = getattr(form, "box28_nfa_exempt", False)
                    if (self._settings.get("nics_paste_check_enabled", True)
                            and self._settings.get("ntn_verify_enabled", True)
                            and ntn and not is_cwp and not is_nfa):
                        to_verify.append({
                            "type":          "nics_check",
                            "txn":           txn,
                            "date":          date,
                            "ntn":           ntn,
                            "box27a":        getattr(form, "box27a_date_transmitted", ""),
                            "box27c":        getattr(form, "box27c_response", ""),
                            "box36":         form.box36_date_transferred or "",
                            "buyer_name":    f"{getattr(form,'last_name','')} {getattr(form,'first_name','')}".strip(),
                        })

                    # Form 4 verification (Box 28 / NFA) — only when Settings require Form 4
                    if (self._settings.get("require_form4_for_nfa", True)
                            and self._settings.get("prc_verify_enabled", True)
                            and getattr(form, "box28_nfa_exempt", False)):
                        for fl in form.firearms:
                            if not fl.serial_number:
                                continue
                            matched_f4 = result.matched_form4
                            f4_serial  = (matched_f4.serial_number or "").strip() if matched_f4 else ""
                            f4_readable = bool(matched_f4 and f4_serial)
                            to_verify.append({
                                "type":           "form4_verify",
                                "txn":            txn,
                                "date":           date,
                                "make":           fl.manufacturer,
                                "model":          fl.model,
                                "firearm_type":   fl.firearm_type,
                                "caliber":        fl.caliber,
                                "serial_on_4473": fl.serial_number,
                                "f4_serial":      f4_serial,
                                "f4_readable":    f4_readable,
                                "f4_path":        matched_f4.source_path if matched_f4 else "",
                            })

                if to_verify:
                    self.status_label.config(
                        text=f"Audit complete. Opening verification ({len(to_verify)} item(s))...")
                    self.root.update()
                    win = SerialVerificationWindow(self.root, to_verify)
                    self.root.wait_window(win)
                    self.verification_results = win.verifications
                else:
                    self.status_label.config(text="Audit complete. No items to verify.")

            # Regenerate report with verification results embedded
            if self.mode == "single":
                generate_report(
                    summary, forms, results, report_path,
                    ad_path=self.ad_path,
                    form4_records=form4_records,
                    ad_records=ad_records,
                    verification_results=self.verification_results,
                    store_settings=self._settings,
                    app_version=VERSION,
                )

            self.status_label.config(text=f"Done!  Report: {report_path}", fg=C_DARK)
            # Cache forms for NICS cross-reference window
            self._last_forms   = forms
            self._last_results = results
            # Shared folder ledger (PII-free) + legacy bulk coverage JSON
            store  = self._settings.get("store_name", "")
            folder = self._settings.get("shared_audit_folder", "")
            if self.mode == "bulk" and not getattr(summary, "project_provisional", False) and not getattr(summary, "failed_pdfs", []):
                write_audit_log(folder, store, summary)
                write_bulk_audit_event(
                    folder, store=store, summary=summary, forms=forms,
                    report_name=Path(report_path).name if report_path else "",
                )
            elif self.mode == "single":
                # When Settings require serial verify, only count coverage from
                # completed verification rows — closing the window early / skip
                # must not fall back to form serials.
                serial_required = (
                    self._settings.get("serial_verify_enabled", True)
                    and self._settings.get("prc_verify_enabled", True)
                )
                write_outgoing_verification_event(
                    folder,
                    store=store,
                    mode="single",
                    verifications=self.verification_results or [],
                    report_name=Path(report_path).name if report_path else "",
                    forms=forms,
                    allow_form_fallback=not serial_required,
                )
            # Optional master audit folder copies (reports + debug)
            try:
                from master_folder import copy_report_bundle, write_index_line
                copied = copy_report_bundle(
                    self._settings, report_path,
                    label=f"{self.mode}_{store or 'store'}",
                )
                for path in copied:
                    write_index_line(self._settings, "report", path, note=self.mode or "")
            except Exception:
                pass
            webbrowser.open(f"file://{report_path}")

        except Exception as e:
            self.status_label.config(text=f"Error: {e}", fg=C_RED)
            messagebox.showerror("Audit Error", str(e))
            self.run_button.config(state="normal")

    def _run_pipeline(self, progress=None, cancel=None):
        project = Project(self._project_path) if self.mode == "bulk" else None
        # Single Form stays at 1 worker. Bulk uses Settings → bulk_parser_workers.
        from worker_tuning import clamp_bulk_workers, DEFAULT_BULK_WORKERS
        if self.mode == "bulk":
            count = clamp_bulk_workers(
                getattr(self, "_bulk_workers", None)
                or self._settings.get("bulk_parser_workers", DEFAULT_BULK_WORKERS)
            )
        else:
            count = 1
        self._bulk_workers = count
        worker = ParallelWorkers(count)
        try:
            return self._run_pipeline_impl(progress, cancel, project, worker.call, worker.submit)
        finally:
            try: worker.close()
            finally:
                if project: project.close()

    def _run_pipeline_impl(self, progress=None, cancel=None, project=None, runner=isolated, submit=None):
        progress = progress or (lambda stage, done, total: None)
        cancel = cancel or threading.Event()
        def checkpoint():
            if cancel.is_set():
                raise AuditCancelled()
        partial = getattr(self, "_partial_requested", threading.Event())
        failures = []
        parsed = {}
        log_dir = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "PawnCo" / "Audit Diagnostics"
        log_dir.mkdir(parents=True, exist_ok=True)
        log_path = log_dir / ("audit_" + datetime.now().strftime("%Y%m%d_%H%M%S_%f") + ".log")
        original_progress = progress
        def progress(stage, done, total):
            with log_path.open("a", encoding="utf-8") as log:
                log.write(f"{datetime.now().isoformat()} {done}/{total} {stage}\n")
            original_progress(stage, done, total)

        prefetched_errors = {}
        def prefetch(module, name, paths):
            if submit is None: return
            from concurrent.futures import as_completed
            paths = list(dict.fromkeys(paths))
            for start in range(0, len(paths), 20):
                checkpoint()
                pending = {}
                for path in paths[start:start+20]:
                    k = (module, name, os.path.abspath(path))
                    if k in parsed or k in prefetched_errors: continue
                    try:
                        ck = project.cache_key(module,name,path) if project else None
                        found,value = project.lookup(ck) if project else (False,None)
                        if found: parsed[k] = value; continue
                        pending[submit(module,name,(path,),self._timeout,cancel)] = (path,k,ck)
                    except Exception as exc: prefetched_errors[k] = exc
                for future in as_completed(pending):
                    path,k,ck = pending[future]
                    try:
                        value = future.result()
                        if project: project.save(ck,path,name,value)
                        parsed[k] = value
                    except Cancelled: continue
                    except Exception as exc:
                        if project: project.fail(path,name,exc)
                        prefetched_errors[k] = exc
                checkpoint()
        def read(module, name, path, timeout=None):
            timeout = timeout or self._timeout
            key = (module, name, os.path.abspath(path))
            if key in prefetched_errors: raise prefetched_errors[key]
            if key in parsed: return parsed[key]
            value = project.parse(module, name, path, timeout, cancel, runner=runner) if project else runner(module, name, (path,), timeout, cancel)
            if name == "parse_4473": parsed[key] = value
            return value
        progress("Identifying files and duplicate versions", 0, 100)
        checkpoint()
        filter_result  = filter_and_resolve(self.form_paths, single_mode=(self.mode == "single"),
                                            progress=lambda stage, done, total: progress(stage,
                                                min(4, int(4 * done / max(total, 1))), 100),
                                            cancel=cancel, reader=read, failures=failures, prefetch=prefetch)

        # A&D books: auto-detected from selected files + explicit manual path
        # If an A&D was explicitly selected via the separate picker, use it
        # directly and don't try to detect A&D books from the forms files
        # (avoids accidentally treating a form as an A&D book).
        if self.ad_path:
            ad_paths = list(dict.fromkeys([self.ad_path] + (project.paths("ad") if project else [])))
            # Still include any auto-detected ones from combined picker
            for p in filter_result.ad_book_paths:
                if p not in ad_paths:
                    ad_paths.append(p)
        else:
            ad_paths = filter_result.ad_book_paths or []

        if not ad_paths:
            raise ValueError(
                "No A&D book was found in the selected files.\n\n"
                "Make sure to include your A&D Book PDF alongside the 4473 files. "
                "The tool auto-detects it by filename or content."
            )
        progress("Parsing A&D books", 5, 100)
        checkpoint()
        # Parse and merge all A&D books
        ad_records = []
        seen_ad_digests = set()
        for ap in ad_paths:
            checkpoint()
            with open(ap, "rb") as source:
                digest = __import__("hashlib").sha256(source.read()).hexdigest()
            if digest in seen_ad_digests:
                continue
            seen_ad_digests.add(digest)
            progress(f"Parsing A&D: {os.path.basename(ap)}", 5, 100)
            ad_records.extend(read("ad_book_parser", "parse_ad_book", ap, 1800))
        # Collapse exact page/row clones, then content-identical parser ghosts
        # (same serial/buyer/dates with a wrong page/row from overlapping tables).
        from ad_book_parser import dedupe_ad_records
        ad_records = list({(r.source_digest, r.source_page, r.source_row): r for r in ad_records}.values())
        ad_records = dedupe_ad_records(ad_records)
        ad_date_bounds = detect_ad_date_bounds(ad_records)
        if project: project.add(ad_paths, "ad")
        def attachments(module, name, paths):
            records = []
            for p in paths:
                checkpoint()
                progress(f"Reading attachment: {os.path.basename(p)}", 10, 100)
                try: records.append(read(module, name, p))
                except Cancelled: raise
                except Exception as exc: failures.append((p, str(exc)))
            return records
        form4_records = attachments("form4_parser", "parse_form4", filter_result.form4_paths)

        from form3310_parser import parse_3310
        form3310_records = attachments("form3310_parser", "parse_3310", filter_result.form3310_paths)

        forms, results = [], []
        total_forms = len(filter_result.final_paths)
        for i, path in enumerate(filter_result.final_paths):
            checkpoint()
            if partial.is_set():
                failures.extend((p, "Not audited: partial report requested") for p in filter_result.final_paths[i:])
                break
            progress(f"Parsing {i+1:,} / {total_forms:,}: {os.path.basename(path)}",
                     12 + int(76 * i / max(total_forms, 1)), 100)
            if i % 20 == 0: prefetch("form4473_parser", "parse_4473", filter_result.final_paths[i:i+20])
            try:
                form = read("form4473_parser", "parse_4473", path)
            except Cancelled: raise
            except Exception as exc:
                failures.append((path, str(exc)))
                continue
            progress(f"Checking compliance {i+1:,}/{total_forms:,}: {os.path.basename(path)}", 12 + int(76 * i / max(total_forms, 1)), 100)
            result = run_audit(
                form, ad_records,
                ad_date_bounds=ad_date_bounds,
                form4_records=form4_records,
                business_state=self._settings.get("business_state", "AZ"),
                configured_ffl=self._settings.get("ffl_number", ""),
                require_form4_for_nfa=bool(self._settings.get("require_form4_for_nfa", True)),
                open_weekdays=self._settings.get("open_weekdays"),
            )
            forms.append(form)
            results.append(result)

        checkpoint()
        progress("PDF parsing checkpoint saved; reconciling A&D", 90, 100)
        summary = build_batch_summary(
            ad_records, results, forms,
            form4_records=form4_records,
            form3310_files=filter_result.form3310_files,
            form3310_records=form3310_records,
            business_state=self._settings.get("business_state", "AZ"),
        )
        summary.non_4473_skipped    = filter_result.non_4473_skipped
        summary.supporting_files = [os.path.basename(p) for p in (filter_result.supporting_paths or [])]
        summary.supporting_paths = list(filter_result.supporting_paths or [])
        summary.skipped_reasons = dict(getattr(filter_result, "skipped_reasons", {}) or {})
        summary.superseded_versions = filter_result.superseded
        summary.version_warnings = filter_result.version_warnings
        summary.form3310_files = list(filter_result.form3310_files or [])
        summary.ad_book_files = [os.path.basename(p) for p in (ad_paths or [])]
        from eligibility import build_eligibility_stats
        audited_n = sum(1 for f in forms if not f.skipped_unreadable)
        hw_n = sum(1 for f in forms if f.skipped_unreadable)
        summary.eligibility_stats = build_eligibility_stats(
            audited=audited_n,
            handwritten=hw_n,
            supporting=len(summary.supporting_files),
            purged=len(summary.non_4473_skipped or []),
            superseded=sum(len(v) for v in (summary.superseded_versions or {}).values()),
            form4=len(filter_result.form4_paths or []),
            form3310=len(filter_result.form3310_files or []),
            ad_books=len(ad_paths or []),
        )
        summary.failed_pdfs = failures
        summary.project_provisional = bool(project)
        if failures: summary.version_warnings.append("INCOMPLETE AUDIT: unresolved PDF failures; retry using the saved project.")

        reports_dir = APP_DIR / "4473 Audit Tool Results" / ("Single Reports" if self.mode == "single" else "Bulk Reports")
        reports_dir.mkdir(parents=True, exist_ok=True)
        ts          = datetime.now().strftime("%Y%m%d_%H%M%S")
        report_path = str(reports_dir / (f"audit_project_{Path(project.path).stem}_{__import__('hashlib').sha256(str(project.path).encode()).hexdigest()[:10]}.html" if project else f"audit_report_{ts}.html"))

        checkpoint()
        if self.mode == "bulk":
            # Scan attachments before rendering so failures appear in the report.
            good = [f for f, r in zip(forms, results) if r.status == "GOOD"]
            evidence = {}
            for i, form in enumerate(good):
                checkpoint()
                path = form.source_path
                if partial.is_set():
                    failures.extend((f.source_path, "Attachment check not completed: partial report requested") for f in good[i:])
                    break
                progress(f"Checking attachments {i+1}/{len(good)}: {os.path.basename(path)}", 91 + int(7*i/max(1,len(good))), 100)
                if i % 20 == 0: prefetch("report_generator", "attachment_evidence_strict", [f.source_path for f in good[i:i+20]])
                try:
                    evidence[path] = read("report_generator", "attachment_evidence_strict", path)
                except Cancelled: raise
                except Exception as exc:
                    failures.append((path, "Attachment review: " + str(exc)))
            checkpoint()
            if failures and not any("INCOMPLETE AUDIT" in w for w in summary.version_warnings):
                summary.version_warnings.append("INCOMPLETE AUDIT: unresolved PDF failures; retry using the saved project.")
            if partial.is_set():
                summary.version_warnings.append("PARTIAL AUDIT: stopped by user; unfinished checks are not cleared.")
                report_path = report_path.replace(".html", "_partial_" + ts + ".html")
            progress("Rendering HTML report", 98, 100)
            temp_path = report_path + ".tmp.html"
            try:
                generate_report(summary, forms, results, temp_path, ad_path=ad_paths[0],
                                form4_records=form4_records, ad_records=ad_records,
                                attachment_reader=lambda path: evidence.get(path, []),
                                report_identity=Path(report_path).stem,
                                store_settings=self._settings,
                                app_version=VERSION)
                checkpoint()
                os.replace(temp_path, report_path)
            finally:
                if os.path.exists(temp_path): os.unlink(temp_path)
            progress("Report saved", 100, 100)
        else:
            progress("Preparing report", 98, 100)
        return report_path, forms, results, ad_records, form4_records, summary, ad_paths[0]

    # ── Helpers ───────────────────────────────────────────────────────────────
    def _open_reports_folder(self):
        results_dir = APP_DIR / "4473 Audit Tool Results"
        results_dir.mkdir(parents=True, exist_ok=True)
        webbrowser.open(f"file://{results_dir}")
        link = getattr(self, "reports_link", None)
        if link is not None and link.winfo_exists():
            link.config(text=f"Results folder: {results_dir}")

    def _clear_root(self):
        self._matrix_running = False   # stop any running animation
        for w in self.root.winfo_children():
            w.destroy()


def main():
    root = tk.Tk()
    root.configure(bg=C_BG)
    AuditApp(root)
    root.mainloop()


if __name__ == "__main__":
    import multiprocessing
    multiprocessing.freeze_support()
    main()
