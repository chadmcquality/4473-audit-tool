"""
Shared activity ledger — multi-PC coverage without customer PII.

Writes small JSON event files into the configured shared folder
(Google Drive sync path, network share, etc.). Events contain only:
store, computer, employee initials, timestamps, firearm identifiers,
transaction numbers, and pass/fail. No buyer name/address/DOB/SSN/UPIN/ID.

Filename: event_YYYYMMDD_HHMMSS_<store>_<type>_<shortid>.json
"""

from __future__ import annotations

import json
import re
import socket
import uuid
from datetime import datetime, date
from pathlib import Path
from typing import Optional


SCHEMA = "activity_event_v1"
PRIVACY_NOTE = "no_customer_pii"


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "")).strip().upper()


def _parse_date(s: str) -> Optional[date]:
    for fmt in ("%m/%d/%Y", "%Y-%m-%d", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.strptime((s or "").strip()[:19].replace("T", " "), fmt.replace("T", " ")).date()
        except (ValueError, AttributeError, TypeError):
            continue
    # ISO with offset: 2026-12-10T21:00:00-07:00
    try:
        return datetime.fromisoformat((s or "").strip().replace("Z", "+00:00")).date()
    except (ValueError, AttributeError, TypeError):
        return None


def _computer_name() -> str:
    try:
        return socket.gethostname() or "unknown-pc"
    except Exception:
        return "unknown-pc"


def _safe_store(store: str) -> str:
    raw = (store or "store").strip() or "store"
    return re.sub(r"[^\w\-]+", "_", raw)[:40]


def _firearm_entry(
    serial: str = "",
    manufacturer: str = "",
    model: str = "",
    match=None,
    activity_date: str = "",
) -> dict:
    return {
        "serial": _norm(serial),
        "manufacturer": (manufacturer or "").strip()[:80],
        "model": (model or "").strip()[:80],
        "match": None if match is None else bool(match),
        "activity_date": (activity_date or "").strip(),
    }


def write_activity_event(
    shared_folder: str,
    *,
    event_type: str,
    direction: str,
    store: str = "",
    employee: str = "",
    mode: str = "",
    transaction_number: str = "",
    report_name: str = "",
    firearms: list = None,
    extra: dict = None,
) -> Optional[Path]:
    """
    Append one PII-free activity event to the shared folder.
    Returns the written path, or None if folder unset / write failed.
    Never raises — must not break audits.
    """
    if not shared_folder:
        return None
    try:
        folder = Path(shared_folder)
        folder.mkdir(parents=True, exist_ok=True)
        ts = datetime.now().astimezone()
        guns = []
        for item in firearms or []:
            if isinstance(item, dict):
                guns.append(_firearm_entry(
                    serial=item.get("serial") or item.get("serial_number") or item.get("serial_on_4473") or "",
                    manufacturer=item.get("manufacturer") or item.get("make") or "",
                    model=item.get("model") or "",
                    match=item.get("match"),
                    activity_date=item.get("activity_date") or item.get("date") or item.get("disposition_date") or "",
                ))
        guns = [g for g in guns if g["serial"]]
        record = {
            "schema": SCHEMA,
            "privacy": PRIVACY_NOTE,
            "event_id": str(uuid.uuid4()),
            "event_type": event_type,
            "direction": direction,
            "completed_at": ts.isoformat(timespec="seconds"),
            "store": (store or "").strip(),
            "computer": _computer_name(),
            "employee": _norm(employee)[:12],
            "mode": mode or "",
            "transaction_number": (transaction_number or "").strip(),
            "report_name": (report_name or "").strip(),
            "firearms": guns,
            "summary": {
                "firearm_count": len(guns),
                "all_match": all(g.get("match") for g in guns) if guns and all(g.get("match") is not None for g in guns) else None,
            },
        }
        if extra:
            # Only allow non-PII operational keys
            for key in ("ad_date_range", "forms_processed", "good_count", "error_count", "potential_count", "missing_ad"):
                if key in extra:
                    record[key] = extra[key]
        short = uuid.uuid4().hex[:8]
        fname = (
            f"event_{ts.strftime('%Y%m%d_%H%M%S')}_"
            f"{_safe_store(store)}_{event_type}_{short}.json"
        )
        path = folder / fname
        path.write_text(json.dumps(record, indent=2), encoding="utf-8")
        return path
    except Exception:
        return None


def load_activity_events(shared_folder: str) -> dict:
    """
    Load all activity events from the shared folder.
    Returns {"events": [...], "error": str|None}
    """
    if not shared_folder:
        return {"events": [], "error": "No shared folder configured. Set it in Settings (Google Drive / network path)."}
    folder = Path(shared_folder)
    if not folder.exists():
        return {"events": [], "error": f"Shared folder not found: {shared_folder}"}

    events = []
    for path in sorted(folder.glob("event_*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                continue
            data["_source_file"] = path.name
            events.append(data)
        except Exception:
            continue
    return {"events": events, "error": None}


def filter_events_by_date(events: list, start: date, end: date) -> list:
    out = []
    for ev in events:
        completed = _parse_date(ev.get("completed_at", ""))
        gun_dates = [_parse_date(g.get("activity_date", "")) for g in (ev.get("firearms") or [])]
        gun_dates = [d for d in gun_dates if d]
        # Include if completed in range OR any firearm activity_date in range
        if completed and start <= completed <= end:
            out.append(ev)
            continue
        if any(start <= d <= end for d in gun_dates):
            out.append(ev)
    return out


def _serials_from_events(events: list, directions: set = None) -> dict:
    """Map serial -> list of event snippets that covered it."""
    covered = {}
    for ev in events:
        if directions and ev.get("direction") not in directions:
            continue
        for gun in ev.get("firearms") or []:
            serial = _norm(gun.get("serial", ""))
            if not serial or serial in {"NONE", "N/A", "NA", "-"}:
                continue
            covered.setdefault(serial, []).append({
                "event_type": ev.get("event_type"),
                "direction": ev.get("direction"),
                "completed_at": ev.get("completed_at"),
                "computer": ev.get("computer"),
                "employee": ev.get("employee"),
                "transaction_number": ev.get("transaction_number"),
                "match": gun.get("match"),
                "source_file": ev.get("_source_file"),
            })
    return covered


def build_range_coverage(
    events: list,
    *,
    start: date,
    end: date,
    ad_records: list = None,
) -> dict:
    """
    Build a day/range coverage report.

    Without A&D: summarizes ledger activity only.
    With A&D: compares acquisitions (receipt_date in range) and
    non-dealer dispositions (disposition_date in range) to ledger events.
    """
    from ad_book_parser import is_dealer_disposition

    ranged = filter_events_by_date(events, start, end)
    incoming_events = [e for e in ranged if e.get("direction") == "in"]
    outgoing_events = [e for e in ranged if e.get("direction") in {"out", "dealer_out"}]

    in_covered = _serials_from_events(incoming_events, {"in"})
    out_covered = _serials_from_events(outgoing_events, {"out", "dealer_out"})

    result = {
        "start": start.strftime("%m/%d/%Y"),
        "end": end.strftime("%m/%d/%Y"),
        "event_count": len(ranged),
        "incoming_event_count": len(incoming_events),
        "outgoing_event_count": len(outgoing_events),
        "computers": sorted({e.get("computer") or "?" for e in ranged}),
        "incoming_serials_checked": sorted(in_covered.keys()),
        "outgoing_serials_checked": sorted(out_covered.keys()),
        "ad_compared": bool(ad_records),
        "acquired": [],
        "acquired_missing_check": [],
        "disposed": [],
        "disposed_missing_audit": [],
        "dealer_disposed": [],
        "events": ranged,
    }

    if not ad_records:
        return result

    acquired = []
    disposed = []
    dealer = []
    for r in ad_records:
        if getattr(r, "voided", False):
            continue
        serial = _norm(getattr(r, "serial_number", ""))
        if not serial:
            continue
        receipt = _parse_date(getattr(r, "receipt_date", "") or "")
        disp = _parse_date(getattr(r, "disposition_date", "") or "")
        row = {
            "serial": serial,
            "manufacturer": getattr(r, "manufacturer", "") or "",
            "model": getattr(r, "model", "") or "",
            "receipt_date": getattr(r, "receipt_date", "") or "",
            "disposition_date": getattr(r, "disposition_date", "") or "",
            "page": getattr(r, "source_page", 0),
            "row": getattr(r, "source_row", 0),
        }
        if receipt and start <= receipt <= end:
            acquired.append(row)
        if disp and start <= disp <= end:
            if is_dealer_disposition(r):
                dealer.append(row)
            else:
                disposed.append(row)

    result["acquired"] = acquired
    result["disposed"] = disposed
    result["dealer_disposed"] = dealer
    result["acquired_missing_check"] = [a for a in acquired if a["serial"] not in in_covered]
    result["disposed_missing_audit"] = [d for d in disposed if d["serial"] not in out_covered]
    result["acquired_checked_count"] = sum(1 for a in acquired if a["serial"] in in_covered)
    result["disposed_checked_count"] = sum(1 for d in disposed if d["serial"] in out_covered)
    return result


def write_incoming_event(shared_folder: str, store: str, employee: str, results: list) -> Optional[Path]:
    firearms = []
    for r in results or []:
        firearms.append({
            "serial": r.get("expected") or r.get("serial") or "",
            "manufacturer": r.get("name") or "",
            "model": "",
            "match": r.get("match"),
            "activity_date": datetime.now().strftime("%m/%d/%Y"),
        })
    return write_activity_event(
        shared_folder,
        event_type="incoming_check",
        direction="in",
        store=store,
        employee=employee,
        mode="incoming",
        firearms=firearms,
    )


def write_outgoing_verification_event(
    shared_folder: str,
    *,
    store: str,
    mode: str,
    verifications: list,
    report_name: str = "",
    transaction_number: str = "",
    forms: list = None,
    allow_form_fallback: bool = True,
) -> Optional[Path]:
    """Write coverage for physical serial / Form 4 verifies.

    Prefer verification rows with firearm serials. When verification was skipped
    or empty, optionally fall back to transferred form firearm serials
    (allow_form_fallback=True). Pass False when Settings require serial verify
    so incomplete/skipped verify does not tick outgoing coverage.
    """
    firearms = []
    employees = []
    skip_types = {"nics", "cwp", "alien", "nics_paste", "permit", "nics_check"}
    for v in verifications or []:
        vtype = v.get("type")
        if vtype in skip_types:
            continue
        serial = v.get("serial_on_4473") or v.get("serial") or ""
        if not serial:
            continue
        firearms.append({
            "serial": serial,
            "manufacturer": v.get("make") or "",
            "model": v.get("firearm_desc") or v.get("model") or "",
            "match": v.get("match"),
            "activity_date": v.get("date") or "",
        })
        if v.get("employee"):
            employees.append(str(v.get("employee")))

    if not firearms and allow_form_fallback:
        for form in forms or []:
            box36 = getattr(form, "box36_date_transferred", "") or ""
            if not box36:
                continue
            for fl in getattr(form, "firearms", None) or []:
                firearms.append({
                    "serial": getattr(fl, "serial_number", "") or "",
                    "manufacturer": getattr(fl, "manufacturer", "") or "",
                    "model": getattr(fl, "model", "") or "",
                    "match": True,
                    "activity_date": box36,
                })

    if not firearms:
        return None

    emp = employees[0] if employees else ""
    txn = transaction_number or ""
    if not txn and verifications:
        txn = verifications[0].get("txn") or ""
    if not txn and forms:
        txn = getattr(forms[0], "transaction_number", "") or ""
    return write_activity_event(
        shared_folder,
        event_type="outgoing_serial_verify",
        direction="out",
        store=store,
        employee=emp,
        mode=mode,
        transaction_number=txn,
        report_name=report_name,
        firearms=firearms,
    )


def write_bulk_audit_event(
    shared_folder: str,
    *,
    store: str,
    summary,
    forms: list = None,
    report_name: str = "",
) -> Optional[Path]:
    firearms = []
    for form in forms or []:
        if getattr(form, "skipped_unreadable", False):
            continue
        if getattr(form, "nontransfer_watermark", False):
            continue
        box36 = getattr(form, "box36_date_transferred", "") or ""
        if not box36:
            continue
        txn = getattr(form, "transaction_number", "") or ""
        for fl in getattr(form, "firearms", None) or []:
            firearms.append({
                "serial": getattr(fl, "serial_number", "") or "",
                "manufacturer": getattr(fl, "manufacturer", "") or "",
                "model": getattr(fl, "model", "") or "",
                "match": True,
                "activity_date": box36,
                "transaction_number": txn,
            })
    return write_activity_event(
        shared_folder,
        event_type="bulk_audit_complete",
        direction="out",
        store=store,
        employee="",
        mode="bulk",
        report_name=report_name,
        firearms=firearms,
        extra={
            "ad_date_range": getattr(summary, "ad_date_range", ""),
            "forms_processed": getattr(summary, "total_4473_processed", 0),
            "good_count": getattr(summary, "good_count", 0),
            "error_count": getattr(summary, "forms_with_actual_errors", 0),
            "potential_count": getattr(summary, "forms_with_potential_errors", 0),
            "missing_ad": getattr(summary, "ad_no_matching_4473", 0),
        },
    )


def write_ffl_verify_event(
    shared_folder: str,
    *,
    store: str,
    verifications: list,
) -> Optional[Path]:
    firearms = []
    employees = []
    for v in verifications or []:
        serial = v.get("serial_on_4473") or v.get("txn") or ""
        if not serial:
            continue
        firearms.append({
            "serial": serial,
            "manufacturer": v.get("make") or "",
            "model": v.get("model") or v.get("firearm_desc") or "",
            "match": v.get("match"),
            "activity_date": v.get("date") or "",
        })
        if v.get("employee"):
            employees.append(str(v.get("employee")))
    return write_activity_event(
        shared_folder,
        event_type="ffl_transfer_verify",
        direction="dealer_out",
        store=store,
        employee=employees[0] if employees else "",
        mode="ffl",
        firearms=firearms,
    )
