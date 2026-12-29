"""
NFA Transfer Reconciliation — A&D-driven inventory and documentation workflow.

This module only READS parsed A&D records, 4473s, Form 4s and audit results.
Its categories are workflow classifications. They never create, change or
suppress compliance findings, and nothing here edits a source PDF or A&D row.

The API is independent of the Bulk Check screen so Gun Book Audit Beta can
call the same functions (see reconcile_gunbook_workspace).
"""

from __future__ import annotations

import csv
import hashlib
import html
import io
import json
import os
import re
import shutil
import sqlite3
from datetime import date, datetime
from pathlib import Path

from ad_book_parser import _disposition_content_key, dedupe_ad_records, is_dealer_disposition
from audit_engine import (
    _box29_permit_wording_valid, _calibers_match, _cancelled_label, _dates_equal,
    _final_nics_response, _is_cancelled_or_denied, _names_match, _nfa_text_soft_match,
    _norm, _norm_loose, _norm_nospace, _parse_date_safe,
)

SCHEMA_VERSION = 1
GUIDANCE_DATE = date(2026, 10, 9)

REFERENCES = [
    ("ATF Update to NFA Transfer Guidance",
     "https://www.atf.gov/firearms/update-to-nfa-transfer-guidance"),
    ("ATF Brady Permit Chart",
     "https://www.atf.gov/rules-and-regulations/laws-alcohol-tobacco-firearms-and-explosives/gun-control-act/brady-law/brady-permit-chart"),
    ("Arizona Revised Statutes 13-3101", "https://www.azleg.gov/ars/13/03101.htm"),
]
PURPOSE = (
    "This workflow reconciles NFA items in the A&D book with the transfer paperwork on file. "
    "ATF's October 9, 2026 guidance covers silencers, short-barreled rifles, short-barreled "
    "shotguns and any other weapons; machine guns and destructive devices remain fully subject "
    "to the NFA. GCA requirements (Form 4473 and a NICS check unless exempt) and state-law "
    "requirements, including A.R.S. 13-3101, still apply. A missing Form 4 does not by itself "
    "mean an item qualifies for removal from the NFA registry. These categories are workflow "
    "classifications and do not change any compliance rule."
)

# ── Firearm classes ──────────────────────────────────────────────────────────
SILENCER, SBR, SBS, AOW = "Silencer", "Short-Barreled Rifle", "Short-Barreled Shotgun", "Any Other Weapon"
MG, DD, UNCERTAIN = "Machine Gun", "Destructive Device", "Uncertain"
COVERED_CLASSES = (SILENCER, SBR, SBS, AOW)
RESTRICTED_CLASSES = (MG, DD)
NFA_CLASSES = COVERED_CLASSES + RESTRICTED_CLASSES

_CLASS_PATTERNS = [
    (SILENCER, r"SILENCERS?|SUPPRESSORS?"),
    (SBR, r"SBR|SHORT ?BARREL(?:L?ED)? RIFLES?"),
    (SBS, r"SBS|SHORT ?BARREL(?:L?ED)? SHOTGUNS?"),
    (AOW, r"AOW|ANY OTHER WEAPON"),
    (MG, r"MACHINE ?GUNS?"),
    (DD, r"DESTRUCTIVE DEVICES?"),
]
# ATF two-letter NFA codes. Matched only as the whole type field.
_ATF_CODES = {"SI": SILENCER, "SR": SBR, "SS": SBS, "AW": AOW, "MG": MG, "DD": DD}
_UNCERTAIN_PATTERN = (
    r"NFA|CLASS ?(?:3|III)|TITLE ?(?:2|II)|SHORT ?BARREL(?:L?ED)?|SHORT BBL|DESTRUCTIVE|"
    r"MUFFLER|MODERATOR|FULL ?AUTO|FULLY AUTOMATIC|SELECT(?:IVE)? FIRE|SUB ?MACHINE|"
    r"MG|DD|SIL|SUPP|GRENADE LAUNCHER"
)

# ── Categories ───────────────────────────────────────────────────────────────
CAT_NICS, CAT_CWP, CAT_FORM4, CAT_HW, CAT_DEALER = "nics", "cwp", "form4", "handwritten", "dealer"
CAT_OTHER, CAT_MISSING, CAT_CONFLICT, CAT_INVENTORY, CAT_VOID = (
    "other", "missing", "conflict", "inventory", "voided")
CATEGORIES = {
    CAT_NICS: "Electronic 4473 — NICS, no Form 4 located",
    CAT_CWP: "Electronic 4473 — AZ CWP, no Form 4 located",
    CAT_FORM4: "Approved Form 4 located",
    CAT_HW: "Handwritten 4473 — Needs Review",
    CAT_OTHER: "Other Documented Disposition",
    CAT_MISSING: "Missing or Unavailable Documentation",
    CAT_CONFLICT: "Conflicting Evidence",
    CAT_DEALER: "Dealer Transfer",
    CAT_INVENTORY: "Still in Inventory",
    CAT_VOID: "Voided Record",
}
CATEGORIES = {k: CATEGORIES[k] for k in (
    CAT_NICS, CAT_CWP, CAT_FORM4, CAT_HW, CAT_DEALER, CAT_OTHER, CAT_MISSING,
    CAT_CONFLICT, CAT_INVENTORY, CAT_VOID)}
EXCLUDED_CATEGORIES = (CAT_DEALER, CAT_INVENTORY, CAT_VOID)
UNRESOLVED_CATEGORIES = (CAT_HW, CAT_MISSING, CAT_CONFLICT)

FMT_E, FMT_HW, FMT_F4, FMT_AD, FMT_OTHER, FMT_NONE = (
    "Electronic 4473", "Handwritten 4473", "Form 4 only", "A&D entry only",
    "Other document", "None")
FORMATS = (FMT_E, FMT_HW, FMT_F4, FMT_AD, FMT_OTHER, FMT_NONE)

M_NICS, M_CWP, M_NFA, M_OTHER, M_CONFLICT, M_UNKNOWN, M_NA = (
    "NICS", "AZ CWP", "NFA approval exemption", "Other", "Conflicting", "Unknown", "N/A")
METHODS = (M_NICS, M_CWP, M_NFA, M_OTHER, M_CONFLICT, M_UNKNOWN, M_NA)

R_UNREVIEWED, R_REVIEWED, R_NEEDED, R_UNABLE, R_RECONSIDER, R_NA = (
    "Not reviewed", "Reviewed", "Documentation needed", "Unable to verify",
    "Reconsideration required", "N/A")
REVIEW_STATUSES = (R_UNREVIEWED, R_REVIEWED, R_NEEDED, R_UNABLE, R_RECONSIDER, R_NA)

DECISIONS = {
    "nics_verified": "NICS documentation verified",
    "cwp_verified": "AZ CWP documentation verified",
    "form4_approved": "Approved Form 4 located",
    "other_doc": "Other transfer documentation located",
    "no_form4": "No Form 4 located after review",
    "still_needed": "Documentation still needed",
    "unable": "Unable to verify",
    "incorrect": "Incorrect association",
}
REG_UNVERIFIED, REG_VERIFIED = "Not verified", "Registration status verified"
REG_STATUSES = (REG_UNVERIFIED, REG_VERIFIED)
STAGE_NONE, STAGE_PENDING, STAGE_PREPARED, STAGE_REPORTED = (
    "Not started", "Pending further review", "Report prepared", "Previously reported")
STAGES = (STAGE_NONE, STAGE_PENDING, STAGE_PREPARED, STAGE_REPORTED)

REPORT_COLUMNS = ("Date of Transfer", "Manufacturer / Importer", "Model", "Type",
                  "Caliber / Gauge", "Serial Number")

# Field mappings by 4473 revision. The parser reads the May 2020+ layout.
_MODERN = {"nics_date": "27.a", "ntn": "27.b", "nics_response": "27.c",
           "nics_later": "27.d", "nfa_exempt": "28", "permit_exempt": "29",
           "transfer_date": "36", "supported": True}
FORM_REVISIONS = {
    "2020-05": dict(_MODERN, label="May 2020"),
    "2022-12": dict(_MODERN, label="December 2022"),
    "2023-08": dict(_MODERN, label="August 2023"),
    "modern": dict(_MODERN, label="2020+ layout"),
    "legacy": {"label": "Pre-2020 layout", "nics_date": "19.a", "ntn": "19.b",
               "nics_response": "19.c", "nics_later": "19.d", "nfa_exempt": "20",
               "permit_exempt": "21", "transfer_date": "33", "supported": False},
}
_MONTHS = {m: i for i, m in enumerate(
    "JANUARY FEBRUARY MARCH APRIL MAY JUNE JULY AUGUST SEPTEMBER OCTOBER NOVEMBER DECEMBER".split(), 1)}


def detect_form_revision(form) -> str:
    text = "\n".join(str(t or "") for t in (getattr(form, "raw_text_by_page", None) or {}).values())
    m = re.search(r"Revised\s+([A-Za-z]+)\s+(20\d\d)", text, re.I)
    if not m or m.group(1).upper() not in _MONTHS:
        return "modern"
    year, month = int(m.group(2)), _MONTHS[m.group(1).upper()]
    if (year, month) < (2020, 5):
        return "legacy"
    key = f"{year}-{month:02d}"
    return key if key in FORM_REVISIONS else "modern"


def _basename(path: str) -> str:
    return re.split(r"[\\/]", str(path or ""))[-1]


def _hash(obj) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, default=str).encode()).hexdigest()


def fmt_date(value) -> str:
    d = value if isinstance(value, date) else _parse_date_safe(value or "")
    return d.strftime("%m/%d/%Y") if d else ""


def classify_nfa_type(firearm_type: str) -> tuple[str, str]:
    """Classify from the documented TYPE field only. Returns (class, reason)."""
    text = re.sub(r"[^A-Z0-9]+", " ", (firearm_type or "").upper()).strip()
    if not text:
        return "", ""
    if text in _ATF_CODES:
        return _ATF_CODES[text], ""
    hits = [c for c, pat in _CLASS_PATTERNS if re.search(rf"\b(?:{pat})\b", text)]
    if len(hits) == 1:
        return hits[0], ""
    if len(hits) > 1:
        return UNCERTAIN, f"Type '{firearm_type}' names more than one NFA class."
    if re.search(rf"\b(?:{_UNCERTAIN_PATTERN})\b", text):
        return UNCERTAIN, f"Type '{firearm_type}' may be an NFA item but is not a recognized type."
    return "", ""


def stable_record_id(record) -> str:
    """Content identity of one A&D row, independent of file path, page and row."""
    return "ad-" + _hash(list(_disposition_content_key(record)))[:24]


# ── Form 4 approval ──────────────────────────────────────────────────────────
F4_APPROVED, F4_PENDING, F4_DENIED, F4_UNVERIFIED = "approved", "pending", "unapproved", "unverified"
_DATE = r"\d{1,2}[/-]\d{1,2}[/-]\d{2,4}"


def detect_form4_status(text: str) -> str:
    """Conservative approval reading. Printed form labels alone never count."""
    t = (text or "").upper()
    status = r"(?:APPLICATION |FORM |EFORMS? )?STATUS\s*[:\-]\s*"
    if re.search(status + r"(?:DISAPPROVED|DENIED|REJECTED|WITHDRAWN|CANCEL+ED|REVOKED|VOID)", t) or \
            re.search(r"(?:\[X\]|☒|☑|✔|(?:^|\s)X)\s*DISAPPROVED", t) or \
            re.search(r"^\s*DISAPPROVED\s*$", t, re.M):
        return F4_DENIED
    if re.search(status + r"(?:PENDING|SUBMITTED|IN PROCESS|IN PROGRESS|DRAFT|RECEIVED|UNDER REVIEW)", t) or \
            re.search(r"PENDING RESEARCH|SUBMITTED\s*/\s*IN PROCESS|^\s*NOT (?:YET )?APPROVED\s*$", t, re.M) or \
            re.search(r"^\s*(?:PENDING|DRAFT)\s*$", t, re.M):
        return F4_PENDING
    if re.search(status + r"APPROVED\b", t) or \
            re.search(rf"(?:APPROVAL DATE|DATE APPROVED|APPROVED ON|APPROVED DATE)\s*[:\-]?\s*{_DATE}", t) or \
            re.search(rf"\bAPPROVED\s*[:\-]?\s*{_DATE}", t) or \
            re.search(r"(?:\[X\]|☒|☑|✔|(?:^|\s)X)\s*APPROVED\b", t) or \
            re.search(r"^\s*APPROVED\s*$", t, re.M):
        return F4_APPROVED
    return F4_UNVERIFIED


def read_form4_status(path: str) -> str:
    """Read approval status from a Form 4 PDF (safe to run in a worker)."""
    try:
        import pdfplumber
        with pdfplumber.open(path) as pdf:
            parts = [(p.extract_text() or "") for p in pdf.pages[:2]]
            for p in pdf.pages[:2]:
                for a in (getattr(p, "annots", None) or []):
                    if a.get("contents"):
                        parts.append(str(a["contents"]))
        return detect_form4_status("\n".join(parts))
    except Exception:
        return F4_UNVERIFIED


# ── Evidence ─────────────────────────────────────────────────────────────────
def _buyer(form) -> str:
    return f"{form.last_name} {form.first_name} {form.middle_name}".strip()


def _name_words(value):
    return {w for w in _norm_loose(value).split() if w != "NMN"}


def _form_key(form) -> str:
    return _hash([_norm(form.transaction_number), _buyer(form), form.box36_date_transferred,
                  form.box23_certification_date, form.box27b_ntn, _final_nics_response(form),
                  bool(form.box28_nfa_exempt), bool(form.box29_permit_exempt),
                  form.box29_permit_number, bool(getattr(form, "nontransfer_watermark", False)),
                  sorted(_norm(fl.serial_number) for fl in form.firearms)])[:16]


def _f4_key(f4) -> str:
    return _hash([f4.atf_control_number, _norm_nospace(f4.serial_number), _norm(f4.transferee_name),
                  _norm(f4.manufacturer), _norm(f4.model), f4.transferee_dob])[:16]


def _doc(kind, path, label, key="", fmt="", strong=True, page=None, usable=True):
    return {"kind": kind, "path": path or "", "name": _basename(path), "label": label,
            "key": key or _basename(path).upper(), "format": fmt, "strong": strong,
            "page": page, "usable": usable}


def _form_evidence(form) -> dict:
    rev = detect_form_revision(form)
    mapping = FORM_REVISIONS[rev]
    ntn = (form.box27b_ntn or "").strip()
    resp = _norm(_final_nics_response(form))
    any_nics = bool(ntn or form.box27a_date_transmitted or form.box27c_response or form.box27d_used)
    nics_done = bool(ntn) and (resp in ("PROCEED", "OVERTURNED") or resp.startswith("NO RESPONSE"))
    cwp_box = bool(form.box29_permit_exempt)
    cwp_az = cwp_box and _box29_permit_wording_valid(form.box29_permit_type, "AZ")
    cwp_done = cwp_az and bool((form.box29_permit_number or "").strip())
    nfa = bool(form.box28_nfa_exempt)
    ev, issues, conflicts = [], [], []
    if any_nics:
        ev.append(f"NICS transaction evidence (Box {mapping['ntn']}/{mapping['nics_response']}: "
                  f"{_final_nics_response(form) or 'no response recorded'})")
    if cwp_az:
        ev.append(f"Arizona CWP exemption evidence (Box {mapping['permit_exempt']})")
    elif cwp_box:
        ev.append(f"Other permit exemption evidence (Box {mapping['permit_exempt']})")
    if nfa:
        ev.append(f"NFA approval exemption evidence (Box {mapping['nfa_exempt']})")
    if sum([any_nics, cwp_box, nfa]) > 1:
        conflicts.append("More than one background-check method is marked on the 4473.")
        method = M_CONFLICT
    elif any_nics:
        method = M_NICS
        if not nics_done:
            issues.append("NICS evidence is incomplete (needs a transaction number and a final response).")
    elif cwp_az:
        method = M_CWP
        if not cwp_done:
            issues.append("AZ CWP exemption has no permit number recorded.")
    elif cwp_box:
        method = M_OTHER
        issues.append("Permit exemption is not recognized as an Arizona CWP.")
    elif nfa:
        method = M_NFA
    else:
        method = M_UNKNOWN
        issues.append("No background-check evidence found on the 4473.")
    if not mapping["supported"]:
        issues.append(f"4473 revision ({mapping['label']}) is not supported for automatic reading.")
    return {"revision": mapping["label"], "method": method, "evidence": ev,
            "issues": issues, "conflicts": conflicts, "nfa": nfa}


def _f4_mismatches(f4, record, form=None, line=None) -> list:
    ref = line or record
    out = []
    if ref.manufacturer and f4.manufacturer and not _nfa_text_soft_match(ref.manufacturer, f4.manufacturer):
        out.append("manufacturer")
    if ref.model and f4.model and not _nfa_text_soft_match(ref.model, f4.model):
        out.append("model")
    if ref.caliber and f4.caliber and not _calibers_match(ref.caliber, f4.caliber):
        out.append("caliber")
    name = _buyer(form) if form is not None else record.disposition_name
    if f4.transferee_name and _name_words(name) != _name_words(f4.transferee_name):
        out.append("transferee name")
    if form is not None and f4.transferee_dob and form.birth_date and \
            not _dates_equal(form.birth_date, f4.transferee_dob):
        out.append("date of birth")
    return out


_OTHER_DOC = re.compile(r"(?<![A-Z0-9])(?:FORM[ _-]?(?:5320\.?)?5|5320\.5|5320\.20|FORM[ _-]?9|5320\.9|"
                        r"SEIZURE|DESTROYED|DESTRUCTION|EVIDENCE[ _-]RECEIPT|ABANDON\w*)(?![0-9])")
_DEALER_DOC = re.compile(r"(?<![A-Z0-9])(?:FORM[ _-]?(?:5320\.?)?3|5320\.3)(?![0-9])")
_FORM4_DOC = re.compile(r"(?<![A-Z0-9])(?:FORM[ _-]?4|5320\.?4)(?![0-9])")


def _links(name, txn, serial) -> bool:
    up = name.upper()
    if txn and len(txn) >= 6 and txn.upper() in up:
        return True
    s = (serial or "").strip().upper()
    return len(s) >= 4 and bool(re.search(rf"(?<![A-Z0-9]){re.escape(s)}(?![A-Z0-9])", up))


def default_date_bounds(ad_records):
    """Union of every 'Disposed between' header, else the existing inferred range."""
    from batch_summary import detect_ad_date_bounds
    starts, ends = [], []
    for r in ad_records:
        s, e = _parse_date_safe(r.disposed_between_start), _parse_date_safe(r.disposed_between_end)
        if s and e:
            starts.append(s)
            ends.append(e)
    if starts:
        return min(starts), max(ends)
    return detect_ad_date_bounds(ad_records)


def guidance_period(d) -> str:
    if not d:
        return "Unknown"
    return "Before 10/09/2026" if d < GUIDANCE_DATE else "On/after 10/09/2026"


# ── Reconciliation ───────────────────────────────────────────────────────────
def reconcile(ad_records, forms=None, results=None, form4_records=None, *, summary=None,
              date_bounds=None, ad_sources=None, form4_status=None, supporting_paths=None,
              other_paths=None, superseded=None, version_warnings=None, attachments=None,
              business_state="AZ", source_ids=None) -> dict:
    """Build a JSON-serializable reconciliation snapshot.

    ad_sources: {sha256: path} for Open A&D Source. form4_status: {path: status}.
    """
    from batch_summary import build_batch_summary
    forms, results = list(forms or []), list(results or [])
    form4_records = list(form4_records or [])
    form4_status = form4_status or {}
    ad_sources = ad_sources or {}
    source_ids = source_ids or {}
    attachments = attachments or {}
    if summary is None or not hasattr(summary, "ad_form_matches"):
        built = build_batch_summary(list(ad_records), results, forms,
                                    form4_records=form4_records, business_state=business_state)
        pairs = built.ad_form_matches
        summary = summary or built
    else:
        pairs = summary.ad_form_matches
    if supporting_paths is None:
        supporting_paths = getattr(summary, "supporting_paths", []) or []
    if superseded is None:
        superseded = getattr(summary, "superseded_versions", {}) or {}
    if version_warnings is None:
        version_warnings = getattr(summary, "version_warnings", []) or []
    if date_bounds is None:
        date_bounds = default_date_bounds(ad_records)
    start, end = date_bounds if date_bounds else (None, None)

    matched = {stable_record_id(r): (f, res) for r, f, res in pairs}
    records = dedupe_ad_records(list(ad_records))

    # Index documents once.
    f4_by_serial, seen = {}, set()
    for f4 in form4_records:
        k = _f4_key(f4)
        st = form4_status.get(f4.source_path) or getattr(f4, "approval_status", "") or F4_UNVERIFIED
        if (k, st) in seen or not _norm_nospace(f4.serial_number):
            continue
        seen.add((k, st))
        f4_by_serial.setdefault(_norm_nospace(f4.serial_number), []).append((f4, k, st))
    cancelled, completed, handwritten = {}, {}, []
    seen = set()
    for f in forms:
        if f.skipped_unreadable:
            p = f.source_path or f.source_filename
            if _basename(p).upper() not in seen:
                seen.add(_basename(p).upper())
                handwritten.append(p)
            continue
        k = _form_key(f)
        if k in seen:
            continue
        seen.add(k)
        target = cancelled if _is_cancelled_or_denied(f) else completed
        for fl in f.firearms:
            target.setdefault(_norm(fl.serial_number), []).append(f)
    support = list(dict.fromkeys(supporting_paths or []))
    others = list(dict.fromkeys(other_paths or []))

    live_by_serial = {}
    for r in records:
        if not r.voided and (r.disposition_date or "").strip() and not is_dealer_disposition(r):
            live_by_serial.setdefault(_norm_nospace(r.serial_number), []).append(r)

    out, outside = [], 0
    for r in records:
        rid = stable_record_id(r)
        serial = _norm(r.serial_number)
        f4s = f4_by_serial.get(_norm_nospace(r.serial_number), [])
        form, _res = matched.get(rid, (None, None))
        line = next((fl for fl in form.firearms if _norm(fl.serial_number) == serial), None) if form else None

        cls, why = classify_nfa_type(r.firearm_type)
        line_cls = classify_nfa_type(line.firearm_type)[0] if line else ""
        if not cls:
            # Only documented type evidence on another record can raise a question.
            if line_cls in NFA_CLASSES:
                cls, why = UNCERTAIN, f"A&D type is '{r.firearm_type or 'blank'}' but the matched 4473 says '{line.firearm_type}'."
            elif f4s and not r.voided:
                cls, why = UNCERTAIN, f"A&D type is '{r.firearm_type or 'blank'}' but a Form 4 has this serial."
            else:
                continue

        disp_raw = (r.disposition_date or "").strip()
        d = _parse_date_safe(disp_raw)
        rec_d = _parse_date_safe(r.receipt_date)
        if start and end:
            if (d and not (start <= d <= end)) or (not disp_raw and rec_d and rec_d > end):
                outside += 1
                continue

        txn = (form.transaction_number if form else "") or r.e4473_transaction or ""
        rec = {
            "id": rid, "source_record_id": source_ids.get(rid, ""),
            "manufacturer": r.manufacturer or "", "model": r.model or "",
            "serial": r.serial_number or "", "type": r.firearm_type or "",
            "caliber": r.caliber or "", "nfa_class": cls, "class_note": why,
            "receipt_date": r.receipt_date or "", "disposition_date": disp_raw,
            "date_iso": d.isoformat() if d else "", "period": guidance_period(d) if disp_raw else "",
            "voided": bool(r.voided), "transaction": txn,
            "ad_path": ad_sources.get(r.source_digest, ""), "ad_page": r.source_page or 0,
            "ad_row": r.source_row or 0, "store": r.store_name or "",
            "lifecycle": "voided" if r.voided else ("disposed" if disp_raw else "inventory"),
            "category": CAT_MISSING, "format": FMT_NONE, "method": M_UNKNOWN,
            "documentation": "", "form4_state": "none", "revision": "",
            "evidence": [], "issues": [], "conflicts": [], "docs": [], "incomplete": False,
        }
        out.append(rec)

        if r.voided:
            rec.update(category=CAT_VOID, format=FMT_AD, method=M_NA, documentation="Voided A&D entry")
            continue
        has_disp_text = bool((r.disposition_name or "").strip() or (r.disposition_address or "").strip())
        if not disp_raw and not has_disp_text:
            rec.update(category=CAT_INVENTORY, format=FMT_AD, method=M_NA, documentation="No disposition recorded")
            continue
        if is_dealer_disposition(r):
            rec.update(category=CAT_DEALER, format=FMT_AD, method=M_NA, lifecycle="disposed",
                       documentation="Dealer disposition on A&D (excluded)")
            rec["evidence"].append("Dealer disposition evidence on the A&D entry")
            continue

        docs, ev, issues, conflicts = rec["docs"], rec["evidence"], rec["issues"], rec["conflicts"]
        if not d:
            rec.update(lifecycle="disposed", incomplete=True)
            issues.append("A&D disposition date is missing or unreadable.")

        # Superseded / competing versions
        for name in (superseded.get(txn.upper()) or superseded.get(txn) or []) if txn else []:
            folder = os.path.dirname(form.source_path) if form and form.source_path else ""
            docs.append(_doc("superseded", os.path.join(folder, name) if folder else name,
                             "Superseded version (not used)", usable=False))
            ev.append("Superseded transaction version on file")
        if txn and any(w.upper().startswith(txn.upper() + ":") and
                       ("multiple completed" in w or "have completed" in w) for w in version_warnings):
            conflicts.append("Multiple completed versions of this transaction exist.")

        fe = None
        if form is not None:
            fe = _form_evidence(form)
            rec.update(format=FMT_E, method=fe["method"], revision=fe["revision"])
            docs.insert(0, _doc("e4473", form.source_path or form.source_filename,
                                f"Electronic 4473 {txn}".strip(), key=_form_key(form), fmt=FMT_E))
            ev.extend(fe["evidence"])
            issues.extend(fe["issues"])
            conflicts.extend(fe["conflicts"])
            if _is_cancelled_or_denied(form):
                rec["incomplete"] = True
                conflicts.append("Matched 4473 is cancelled, denied or incomplete.")
            fd = _parse_date_safe(form.box36_date_transferred)
            if d and fd != d:
                conflicts.append(f"4473 transfer date ({form.box36_date_transferred or 'blank'}) differs from the A&D date.")
            if not _names_match(_buyer(form), r.disposition_name):
                conflicts.append("4473 buyer name does not match the A&D disposition name.")
            if line and cls in NFA_CLASSES and line.firearm_type and line_cls != cls:
                conflicts.append(f"4473 type '{line.firearm_type}' differs from A&D type '{r.firearm_type}'.")
            if txn and any(o.transaction_number == txn and _form_key(o) != _form_key(form)
                           for o in completed.get(serial, [])):
                conflicts.append("Two different completed 4473s share this transaction number.")
        else:
            for c in cancelled.get(serial, []):
                label = _cancelled_label(c)
                same = bool(r.disposition_name) and _names_match(_buyer(c), r.disposition_name)
                docs.append(_doc("cancelled", c.source_path or c.source_filename,
                                 f"{label} 4473 {c.transaction_number} (not a completed transfer)",
                                 key=_form_key(c), fmt=FMT_E, strong=same, usable=False))
                if same:
                    rec["incomplete"] = True
                    conflicts.append(f"The only 4473 for this buyer is {label.lower()} or incomplete.")
                else:
                    ev.append(f"{label} 4473 for another buyer ignored")

        # Form 4
        chosen = f4s
        if len(f4s) > 1:
            who = _name_words(_buyer(form) if form else r.disposition_name)
            mine = [x for x in f4s if _name_words(x[0].transferee_name) == who]
            approved = [x for x in mine if x[2] == F4_APPROVED]
            chosen = approved if len(approved) == 1 else (mine or f4s)
        f4_state = "none"
        for f4, k, st in f4s:
            docs.append(_doc("form4", f4.source_path or f4.source_filename,
                             f"Form 4 {f4.atf_control_number} ({st})".replace("  ", " "),
                             key=f"{k}:{st}", fmt=FMT_F4))
        if len(chosen) > 1:
            f4_state = "conflict"
            conflicts.append("More than one Form 4 matches this serial.")
        elif chosen:
            f4, k, f4_state = chosen[0]
            mism = _f4_mismatches(f4, r, form, line)
            siblings = [s for s in live_by_serial.get(_norm_nospace(r.serial_number), []) if s is not r]
            if mism and "transferee name" in mism and any(
                    _name_words(s.disposition_name) == _name_words(f4.transferee_name) for s in siblings):
                f4_state = "none"  # belongs to another disposition of the same serial
                docs[:] = [x for x in docs if x["kind"] != "form4"]
            elif mism:
                f4_state = "conflict"
                conflicts.append("Form 4 differs from this record: " + ", ".join(mism) + ".")
            elif siblings and any(_name_words(s.disposition_name) == _name_words(r.disposition_name) for s in siblings):
                f4_state = "conflict"
                conflicts.append("One Form 4 could belong to several dispositions to the same buyer.")
            elif f4_state == F4_APPROVED:
                ev.append("Matching approved Form 4")
            elif f4_state == F4_PENDING:
                issues.append("Form 4 is pending and is not treated as approved.")
            elif f4_state == F4_DENIED:
                issues.append("Form 4 is disapproved or withdrawn and is not treated as approved.")
            else:
                issues.append("Form 4 found, but its approval could not be read automatically.")
        rec["form4_state"] = f4_state

        # Other documents
        other_doc = dealer_doc = False
        for p in support + others:
            name = _basename(p)
            if not _links(name, txn, r.serial_number):
                continue
            up = name.upper()
            if _DEALER_DOC.search(up):
                dealer_doc = True
                docs.append(_doc("other", p, "Form 3 (dealer transfer) document", fmt=FMT_OTHER))
            elif _OTHER_DOC.search(up):
                other_doc = True
                docs.append(_doc("other", p, "Other transfer document", fmt=FMT_OTHER))
                ev.append("Other applicable documentation")
            elif _FORM4_DOC.search(up) and f4_state == "none":
                rec["form4_state"] = f4_state = F4_UNVERIFIED
                docs.append(_doc("form4", p, "Possible Form 4 (unread)", fmt=FMT_F4))
                issues.append("A possible Form 4 file is linked but was not read.")
            elif p in support:
                docs.append(_doc("supporting", p, "Supporting / correction document", fmt=FMT_OTHER))
                ev.append("Supporting or correction document linked")
        if form is not None:
            # "NFA firearm" alone can appear in 4473 instructions, so require the
            # same markers the existing Form 4 detector uses.
            pages = [(pg, "Form 4") for pg, txt in (getattr(form, "raw_text_by_page", None) or {}).items()
                     if "ATF CONTROL NUMBER" in (txt or "").upper() and "5320.4" in (txt or "")]
            pages += [(pg, lb) for pg, lb in (attachments.get(form.source_path, []) or []) if "Supporting" in lb]
            for page, label in pages:
                if "Form 4" in label and f4_state == "none":
                    rec["form4_state"] = f4_state = F4_UNVERIFIED
                    docs.append(_doc("form4", form.source_path, f"Possible Form 4 inside 4473 PDF (page {page})",
                                     key=f"{_form_key(form)}:{page}", fmt=FMT_F4, page=page))
                    issues.append("A possible Form 4 page is inside the 4473 PDF.")
                elif "Supporting" in label:
                    docs.append(_doc("supporting", form.source_path, f"{label} (page {page})",
                                     key=f"{_form_key(form)}:{page}", fmt=FMT_OTHER, page=page))

        hw = False
        stamp = d.strftime("%Y%m%d") if d else ""
        for p in handwritten:
            name = _basename(p)
            if _links(name, txn, r.serial_number):
                docs.append(_doc("handwritten", p, "Handwritten 4473 (linked by filename)", fmt=FMT_HW))
                hw = True
            elif form is None and stamp and (stamp in name or stamp in p):
                docs.append(_doc("handwritten", p, "Handwritten 4473 (same-day filename)", fmt=FMT_HW, strong=False))
                hw = True

        # Primary category
        if dealer_doc and form is None and f4_state == "none" and not conflicts:
            rec.update(category=CAT_DEALER, format=FMT_OTHER, method=M_NA,
                       documentation="Form 3 dealer transfer (excluded)")
            ev.append("Dealer disposition evidence (Form 3)")
        elif conflicts:
            rec.update(category=CAT_CONFLICT, documentation="Conflicting evidence")
        elif f4_state == F4_APPROVED and not rec["incomplete"]:
            rec.update(category=CAT_FORM4, documentation="Approved Form 4")
            if form is None:
                rec["format"] = FMT_F4
        elif f4_state in (F4_PENDING, F4_DENIED, F4_UNVERIFIED):
            label = {F4_PENDING: "Pending Form 4", F4_DENIED: "Unapproved Form 4"}.get(
                f4_state, "Form 4 approval unverified")
            rec.update(category=CAT_MISSING, documentation=label)
            if form is None:
                rec["format"] = FMT_F4
        elif fe is not None:
            if fe["nfa"]:
                issues.append("4473 claims an NFA approval exemption but no Form 4 was located.")
            if issues:
                rec.update(category=CAT_MISSING, documentation="Insufficient 4473 evidence")
            elif fe["method"] == M_NICS:
                rec.update(category=CAT_NICS, documentation="4473; no Form 4 located in imported documents")
            else:
                rec.update(category=CAT_CWP, documentation="4473; no Form 4 located in imported documents")
        elif rec["incomplete"]:
            rec.update(category=CAT_MISSING, documentation="Incomplete A&D disposition")
        elif other_doc:
            rec.update(category=CAT_OTHER, format=FMT_OTHER, method=M_OTHER,
                       documentation="Other transfer documentation")
        elif hw:
            rec.update(category=CAT_HW, format=FMT_HW, documentation="Handwritten candidate; needs review")
        else:
            rec.update(category=CAT_MISSING, documentation="No documentation located")
            issues.append("No supporting documentation was located.")
        if issues and not conflicts:
            ev.append("Insufficient evidence")
        if conflicts:
            ev.append("Conflicting evidence")

    for rec in out:
        rec["evidence"] = list(dict.fromkeys(rec["evidence"]))
        rec["fingerprint"] = _hash([
            rec["category"], rec["nfa_class"], rec["method"], rec["format"], rec["form4_state"],
            rec["incomplete"], sorted(rec["conflicts"]), sorted(rec["issues"]),
            sorted({x["key"] for x in rec["docs"] if x["strong"] and x["kind"] != "superseded"}),
        ])[:20]
    out.sort(key=lambda x: (x["date_iso"] or "9999", x["serial"], x["id"]))
    return {"schema": SCHEMA_VERSION, "created": datetime.now().isoformat(timespec="seconds"),
            "start": start.isoformat() if start else "", "end": end.isoformat() if end else "",
            "outside_range": outside, "records": out,
            "handwritten_pool": [_doc("handwritten", p, "Handwritten 4473 in this batch",
                                      fmt=FMT_HW, strong=False) for p in handwritten]}


# ── Persistence ──────────────────────────────────────────────────────────────
def default_store_dir() -> Path:
    return Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "PawnCo" / "NFA Reconciliation"


def validate_decisions(decisions, rec=None) -> None:
    s = set(decisions)
    unknown = s - set(DECISIONS)
    if unknown:
        raise ValueError(f"Unknown decision: {', '.join(sorted(unknown))}")
    if {"nics_verified", "cwp_verified"} <= s:
        raise ValueError("Choose either NICS or AZ CWP, not both.")
    if {"form4_approved", "no_form4"} <= s:
        raise ValueError("'Approved Form 4 located' and 'No Form 4 located after review' cannot both be selected.")
    if "other_doc" in s and s & {"nics_verified", "cwp_verified", "form4_approved"}:
        raise ValueError("'Other transfer documentation' cannot be combined with NICS, CWP or Form 4.")
    if s & {"still_needed", "unable"} and s & {"nics_verified", "cwp_verified", "form4_approved", "other_doc"}:
        raise ValueError("A record cannot be both verified and still needed / unable to verify.")
    if {"still_needed", "unable"} <= s:
        raise ValueError("Choose either 'Documentation still needed' or 'Unable to verify'.")
    if rec is not None and rec["category"] in EXCLUDED_CATEGORIES:
        raise ValueError(f"{CATEGORIES[rec['category']]} records are excluded from review.")


class ReviewStore:
    """Local SQLite store. Reviews are append-only events keyed by stable A&D id."""

    def __init__(self, folder=None):
        self.folder = Path(folder) if folder else default_store_dir()
        self.folder.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(self.folder / "nfa_reconciliation.sqlite3"), timeout=15)
        self.db.row_factory = sqlite3.Row
        with self.db:
            self.db.executescript("""
            CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT);
            CREATE TABLE IF NOT EXISTS review_events(
                seq INTEGER PRIMARY KEY AUTOINCREMENT, record_id TEXT NOT NULL,
                created TEXT NOT NULL, action TEXT NOT NULL, payload TEXT NOT NULL);
            CREATE INDEX IF NOT EXISTS idx_ev ON review_events(record_id, seq);
            CREATE TABLE IF NOT EXISTS attachments(
                record_id TEXT NOT NULL, sha256 TEXT NOT NULL, name TEXT NOT NULL,
                stored TEXT NOT NULL, added TEXT NOT NULL, PRIMARY KEY(record_id, sha256));
            CREATE TABLE IF NOT EXISTS snapshots(
                snap_id TEXT PRIMARY KEY, label TEXT, created TEXT, payload TEXT);
            """)
            self.db.execute("INSERT OR IGNORE INTO meta VALUES('schema', ?)", (str(SCHEMA_VERSION),))

    def close(self):
        self.db.close()

    def _event(self, rid, action, payload):
        now = datetime.now().astimezone().isoformat(timespec="seconds")
        with self.db:
            self.db.execute("INSERT INTO review_events(record_id,created,action,payload) VALUES(?,?,?,?)",
                            (rid, now, action, json.dumps(payload)))
        return now

    def history(self, rid) -> list:
        rows = self.db.execute("SELECT * FROM review_events WHERE record_id=? ORDER BY seq", (rid,))
        return [dict(json.loads(r["payload"]), action=r["action"], timestamp=r["created"], seq=r["seq"])
                for r in rows]

    def all_current(self) -> dict:
        cur = {}
        for r in self.db.execute("SELECT * FROM review_events ORDER BY seq"):
            if r["action"] == "reverse":
                cur.pop(r["record_id"], None)
            else:
                cur[r["record_id"]] = dict(json.loads(r["payload"]), timestamp=r["created"])
        return cur

    def current(self, rid):
        h = self.history(rid)
        return h[-1] if h and h[-1]["action"] != "reverse" else None

    def save_review(self, rec, decisions, notes="", evidence=None, doc_format="",
                    nfa_class="", registration=REG_UNVERIFIED, stage=STAGE_NONE):
        decisions = [k for k in DECISIONS if k in set(decisions)]
        validate_decisions(decisions, rec)
        if registration not in REG_STATUSES or stage not in STAGES:
            raise ValueError("Unknown registration or report status.")
        if nfa_class and nfa_class not in NFA_CLASSES + ("Not NFA",):
            raise ValueError("Unknown NFA class.")
        if rec["nfa_class"] in RESTRICTED_CLASSES and nfa_class and nfa_class != rec["nfa_class"]:
            raise ValueError("Machine gun and destructive device classes cannot be reclassified.")
        refs = [{"name": e.get("name", ""), "path": e.get("path", ""), "key": e.get("key", ""),
                 "kind": e.get("kind", "")} for e in (evidence or [])]
        if not doc_format and rec["format"] in (FMT_NONE, FMT_F4):
            doc_format = next((e["format"] for e in (evidence or []) if e.get("format") in (FMT_HW, FMT_E)), "")
        payload = {"decisions": decisions, "notes": notes or "", "evidence": refs,
                   "format": doc_format or "", "nfa_class": nfa_class or "",
                   "registration": registration, "stage": stage,
                   "fingerprint": rec["fingerprint"], "auto_category": rec["category"]}
        self._event(rec["id"], "save", payload)
        return self.current(rec["id"])

    def set_stage(self, rec, stage):
        cur = self.current(rec["id"])
        if not cur:
            raise ValueError("Save a review first.")
        if cur["fingerprint"] != rec["fingerprint"]:
            raise ValueError("Evidence changed. Reconsider this review first.")
        if stage not in STAGES:
            raise ValueError("Unknown report status.")
        payload = {k: v for k, v in cur.items() if k not in ("action", "timestamp", "seq")}
        payload["stage"] = stage
        self._event(rec["id"], "stage", payload)

    def reverse(self, rid, notes=""):
        if self.current(rid):
            self._event(rid, "reverse", {"notes": notes})

    def add_attachment(self, rid, path) -> dict:
        """Copy a supporting file into local storage; the original is untouched."""
        src = Path(path)
        digest = hashlib.sha256(src.read_bytes()).hexdigest()
        stored = f"{digest[:20]}{src.suffix.lower()}"
        folder = self.folder / "attachments"
        folder.mkdir(exist_ok=True)
        if not (folder / stored).exists():
            shutil.copyfile(src, folder / stored)
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO attachments VALUES(?,?,?,?,?)",
                            (rid, digest, src.name, stored, datetime.now().isoformat(timespec="seconds")))
        return next(a for a in self.attachments(rid) if a["key"] == digest)

    def attachments(self, rid) -> list:
        out = []
        for r in self.db.execute("SELECT * FROM attachments WHERE record_id=? ORDER BY added", (rid,)):
            d = _doc("attachment", str(self.folder / "attachments" / r["stored"]),
                     "Added supporting document", key=r["sha256"], fmt=FMT_OTHER)
            d["name"] = r["name"]
            out.append(d)
        return out

    def save_snapshot(self, snap_id, label, snapshot):
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO snapshots VALUES(?,?,?,?)",
                            (snap_id, label, snapshot["created"], json.dumps(snapshot)))

    def list_snapshots(self) -> list:
        return [dict(r) for r in self.db.execute(
            "SELECT snap_id,label,created FROM snapshots ORDER BY created DESC, rowid DESC")]

    def load_snapshot(self, snap_id):
        r = self.db.execute("SELECT payload FROM snapshots WHERE snap_id=?", (snap_id,)).fetchone()
        return json.loads(r["payload"]) if r else None


# ── Effective view ───────────────────────────────────────────────────────────
def category_label(cat, fmt="") -> str:
    label = CATEGORIES[cat]
    if cat in (CAT_NICS, CAT_CWP) and fmt and fmt != FMT_E:
        prefix = fmt if fmt != FMT_NONE else "Reviewed"
        return label.replace("Electronic 4473", prefix)
    return label


def effective(rec, review=None) -> dict:
    """Combine automatic classification with the latest manual review."""
    v = dict(rec)
    v.update(auto_category=rec["category"], review=review, notes=(review or {}).get("notes", ""),
             decisions=[], registration=REG_UNVERIFIED, stage=STAGE_NONE,
             status=R_NA if rec["category"] in EXCLUDED_CATEGORIES else R_UNREVIEWED,
             form4_absence="No Form 4 located in imported documents" if rec["form4_state"] == "none"
             and rec["category"] not in EXCLUDED_CATEGORIES else "")
    if review and rec["category"] not in EXCLUDED_CATEGORIES:
        s = set(review.get("decisions", []))
        v.update(decisions=list(s), registration=review.get("registration", REG_UNVERIFIED),
                 stage=review.get("stage", STAGE_NONE))
        if review.get("fingerprint") != rec["fingerprint"]:
            v["status"] = R_RECONSIDER
        else:
            if review.get("format"):
                v["format"] = review["format"]
            if review.get("nfa_class") and rec["nfa_class"] not in RESTRICTED_CLASSES:
                v["nfa_class"] = review["nfa_class"]
            if "incorrect" in s:
                v.update(category=CAT_MISSING, method=M_UNKNOWN, documentation="Association rejected by reviewer")
                if not review.get("format"):
                    v["format"] = FMT_NONE
            if "nics_verified" in s:
                v["method"] = M_NICS
            elif "cwp_verified" in s:
                v["method"] = M_CWP
            if "form4_approved" in s:
                v.update(category=CAT_FORM4, status=R_REVIEWED, form4_absence="",
                         documentation="Approved Form 4 (reviewer)")
                if v["method"] in (M_UNKNOWN, M_CONFLICT):
                    v["method"] = M_NFA
            elif "other_doc" in s:
                v.update(category=CAT_OTHER, status=R_REVIEWED, method=M_OTHER,
                         documentation="Other transfer documentation (reviewer)")
                if v["format"] == FMT_NONE:
                    v["format"] = FMT_OTHER
            elif s & {"nics_verified", "cwp_verified"}:
                if rec["form4_state"] != "none" and not s & {"no_form4", "incorrect"}:
                    v.update(category=CAT_MISSING, status=R_NEEDED,
                             documentation="Form 4 on file; confirm its status")
                else:
                    v.update(category=CAT_NICS if "nics_verified" in s else CAT_CWP, status=R_REVIEWED,
                             documentation="4473 verified by reviewer")
            elif "still_needed" in s:
                v["status"] = R_NEEDED
            elif "unable" in s:
                v["status"] = R_UNABLE
            elif "no_form4" in s and v["category"] in (CAT_NICS, CAT_CWP, CAT_OTHER):
                v["status"] = R_REVIEWED
            if "no_form4" in s:
                v["form4_absence"] = "No Form 4 confirmed after manual review"
    v["category_label"] = category_label(v["category"], v["format"])
    v["applicable"] = v["category"] not in EXCLUDED_CATEGORIES and v["nfa_class"] != "Not NFA"
    v["blockers"] = report_blockers(v)
    v["in_report"] = not v["blockers"]
    v["in_queue"] = v["applicable"] and (
        v["status"] in (R_RECONSIDER, R_NEEDED, R_UNABLE) or v["stage"] == STAGE_PENDING
        or (v["status"] != R_REVIEWED and (v["category"] in UNRESOLVED_CATEGORIES
                                           or v["format"] == FMT_HW or v["nfa_class"] == UNCERTAIN))
        or v["nfa_class"] == UNCERTAIN)
    return v


def report_blockers(v) -> list:
    b = []
    if v["category"] in EXCLUDED_CATEGORIES:
        return [f"{CATEGORIES[v['category']]} records are excluded"]
    if v["nfa_class"] in RESTRICTED_CLASSES:
        b.append(f"{v['nfa_class']} is outside the 10/09/2026 guidance")
    elif v["nfa_class"] not in COVERED_CLASSES:
        b.append("NFA class is not confirmed")
    d = _parse_date_safe(v["disposition_date"])
    if not d or v["incomplete"]:
        b.append("Incomplete or cancelled transaction")
    elif d < GUIDANCE_DATE:
        b.append("Transfer before 10/09/2026 guidance")
    if v["status"] != R_REVIEWED:
        b.append(f"Review status: {v['status']}")
    if v["category"] not in (CAT_NICS, CAT_CWP):
        b.append("Needs verified NICS or AZ CWP documentation with no Form 4")
    s = set(v["decisions"])
    if not s & {"nics_verified", "cwp_verified"}:
        b.append("NICS or AZ CWP not manually verified")
    if "no_form4" not in s:
        b.append("'No Form 4 located after review' not confirmed")
    if v["registration"] != REG_VERIFIED:
        b.append("Registration status not verified")
    if v["stage"] in (STAGE_PENDING, STAGE_REPORTED):
        b.append(v["stage"])
    if not (v["serial"] or "").strip():
        b.append("Serial number missing")
    return b


def build_view(snapshot, store=None) -> list:
    cur = store.all_current() if store else {}
    return [effective(r, cur.get(r["id"])) for r in snapshot["records"]]


DASHBOARD = [
    ("total", "Total NFA records"), ("voided", "Voided records"), ("inventory", "Still in inventory"),
    ("applicable", "Applicable dispositions"), ("nics", "NICS documentation"),
    ("cwp", "AZ CWP documentation"), ("form4", "Approved Form 4"),
    ("handwritten", "Handwritten needing review"), ("dealer", "Dealer transfers (excluded)"),
    ("other", "Other dispositions"), ("missing", "Missing documentation"),
    ("conflict", "Conflicting evidence"), ("report", "Reviewed report"),
]


def in_bucket(v, bucket) -> bool:
    if bucket in ("", "total"):
        return True
    if bucket == "applicable":
        return v["applicable"]
    if bucket == "report":
        return v["in_report"]
    if bucket == "queue":
        return v["in_queue"]
    if bucket == "restricted":
        return v["nfa_class"] in RESTRICTED_CLASSES
    return v["category"] == bucket


def counts(view) -> dict:
    return {k: sum(1 for v in view if in_bucket(v, k)) for k, _ in DASHBOARD}


def filter_view(view, bucket="", start="", end="", nfa_class="", method="", fmt="", status=""):
    s, e = _parse_date_safe(start), _parse_date_safe(end)
    out = []
    for v in view:
        if not in_bucket(v, bucket):
            continue
        if s or e:
            d = _parse_date_safe(v["date_iso"])
            if not d or (s and d < s) or (e and d > e):
                continue
        if (nfa_class and v["nfa_class"] != nfa_class) or (method and v["method"] != method) or \
                (fmt and v["format"] != fmt) or (status and v["status"] != status):
            continue
        out.append(v)
    return out


# ── Export ───────────────────────────────────────────────────────────────────
def report_rows(view, selected_ids=None) -> list:
    """Six columns only. Ineligible records are dropped even if selected."""
    wanted = None if selected_ids is None else set(selected_ids)
    rows, seen = [], set()
    for v in view:
        if not v["in_report"] or report_blockers(v) or v["id"] in seen:
            continue
        if wanted is not None and v["id"] not in wanted:
            continue
        seen.add(v["id"])
        rows.append([fmt_date(v["disposition_date"]), v["manufacturer"], v["model"],
                     v["type"], v["caliber"], v["serial"]])
    return rows


def to_tsv(rows) -> str:
    clean = lambda c: re.sub(r"[\t\r\n]+", " ", str(c))
    return "\r\n".join("\t".join(clean(c) for c in row) for row in [REPORT_COLUMNS, *rows])


def to_csv(rows) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\r\n")
    w.writerow(REPORT_COLUMNS)
    w.writerows(rows)
    return buf.getvalue()


def to_printable_html(rows, auto_print=False) -> str:
    e = html.escape
    head = "".join(f"<th>{e(c)}</th>" for c in REPORT_COLUMNS)
    body = "".join("<tr>" + "".join(f"<td>{e(str(c))}</td>" for c in r) + "</tr>" for r in rows)
    script = "<script>window.onload=function(){window.print();}</script>" if auto_print else ""
    return ("<!DOCTYPE html><html><head><meta charset='utf-8'><title>NFA Reviewed Report</title>"
            "<style>body{font-family:Arial,sans-serif;margin:24px}table{border-collapse:collapse;width:100%}"
            "th,td{border:1px solid #444;padding:6px 8px;text-align:left;font-size:12px}th{background:#eee}"
            "@page{size:landscape}</style></head><body><h2>NFA Reviewed Report</h2>"
            f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>{script}</body></html>")


# ── Gun Book Audit Beta adapter ──────────────────────────────────────────────
def reconcile_gunbook_workspace(workspace, forms=None, results=None, form4_records=None, **kwargs) -> dict:
    """Run the same reconciliation over a GunBookWorkspace and its selected dates.

    Beta stores only summary payloads for 4473s, so callers pass parsed forms
    (and optionally results). Unreadable scans registered in Beta are included.
    """
    import pickle
    from audit_engine import run_audit
    from form4473_parser import Form4473
    sources = {s["source_id"]: s for s in workspace.list_ad_sources()}
    records, ids, paths = [], {}, {}
    for row in workspace.db.execute("SELECT record_id, source_id, payload FROM ad_records"):
        if not row["payload"]:
            continue
        r = pickle.loads(row["payload"])
        records.append(r)
        ids.setdefault(stable_record_id(r), row["record_id"])
        src = sources.get(row["source_id"])
        if src:
            paths[r.source_digest] = src["path"]
    start = _parse_date_safe(workspace.get_meta("start_date"))
    end = _parse_date_safe(workspace.get_meta("end_date"))
    bounds = (start, end) if start and end else None
    forms = list(forms or [])
    known = {f.source_path for f in forms}
    support = []
    for row in workspace.db.execute("SELECT path, filename, classification FROM files"):
        if row["classification"] == "4473_scan" and row["path"] not in known:
            forms.append(Form4473(skipped_unreadable=True, source_path=row["path"], source_filename=row["filename"]))
        elif row["classification"] == "supporting":
            support.append(row["path"])
    results = list(results or [])
    state = kwargs.get("business_state", "AZ")
    for f in forms[len(results):]:
        results.append(run_audit(f, records, ad_date_bounds=bounds, form4_records=form4_records,
                                 business_state=state))
    kwargs.setdefault("supporting_paths", support)
    return reconcile(records, forms, results, form4_records, date_bounds=bounds,
                     ad_sources=paths, source_ids=ids, **kwargs)


def run_for_bulk(ad_records, forms, results, form4_records, summary, *, ad_sources, all_paths,
                 attachments, business_state, snap_id, label, status_reader=read_form4_status, folder=None):
    """Bulk Check entry point: reconcile, persist the snapshot, render HTML."""
    from nfa_reconciliation_report import render_section
    statuses = {f4.source_path: status_reader(f4.source_path) for f4 in (form4_records or []) if f4.source_path}
    used = {f.source_path for f in forms} | set(statuses) | set(summary.supporting_paths or []) | set(ad_sources.values())
    others = [p for p in all_paths or [] if p not in used and str(p).lower().endswith(".pdf")]
    snap = reconcile(ad_records, forms, results, form4_records, summary=summary, ad_sources=ad_sources,
                     form4_status=statuses, other_paths=others, attachments=attachments,
                     business_state=business_state)
    store = ReviewStore(folder)
    try:
        store.save_snapshot(snap_id, label, snap)
        return snap, render_section(snap, build_view(snap, store))
    finally:
        store.close()
