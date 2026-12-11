"""
PII-free shared activity ledger (v1.3.36).

Writes small JSON activity events to the configured Shared Audit Folder so
stores can check daily / date-range coverage without exporting buyer PII.

Allowed fields only: store, computer, initials/employee, serials, make/model,
txn, pass/fail/match, timestamps, event type/dates, and similar operational
metadata. Never store buyer name/address/DOB/SSN/UPIN/ID numbers.

All write helpers swallow errors and return False on failure (including when
the shared folder is unset).
"""

from __future__ import annotations

import html
import json
import os
import re
import socket
from datetime import date, datetime
from pathlib import Path
from typing import Any, Iterable, Optional

# Explicit denylist — scrubbed from every payload before write/load normalize.
PII_KEYS = frozenset(
    {
        "buyer_name",
        "buyer",
        "name",
        "first_name",
        "last_name",
        "middle_name",
        "address",
        "disposition_name",
        "disposition_address",
        "receipt_source",
        "dob",
        "date_of_birth",
        "birth_date",
        "ssn",
        "social_security",
        "upin",
        "id_number",
        "id_num",
        "drivers_license",
        "driver_license",
        "dl_number",
        "state_id",
        "passport",
        "alien_number",
        "a_number",
        "country",
        "citizenship",
        "phone",
        "email",
        "permit_number",
        "ntn",  # NICS transaction number can identify a person in context
    }
)

_EVENT_PREFIX = "activity_"


def _computer_name() -> str:
    for key in ("COMPUTERNAME", "HOSTNAME"):
        val = (os.environ.get(key) or "").strip()
        if val:
            return val
    try:
        return socket.gethostname() or ""
    except Exception:
        return ""


def _parse_date(value: Any) -> Optional[date]:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    s = str(value).strip()
    if not s:
        return None
    for fmt in ("%m/%d/%Y", "%Y-%m-%d", "%m-%d-%Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    # ISO datetime
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).date()
    except ValueError:
        return None


def _norm_serial(serial: Any) -> str:
    return re.sub(r"\s+", "", str(serial or "")).strip().upper()


def scrub_pii(obj: Any) -> Any:
    """Recursively drop denylisted keys from dict/list structures."""
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            key = str(k)
            if key.lower() in PII_KEYS or key in PII_KEYS:
                continue
            out[key] = scrub_pii(v)
        return out
    if isinstance(obj, list):
        return [scrub_pii(x) for x in obj]
    return obj


def write_activity_event(
    shared_folder: str,
    event_type: str,
    payload: Optional[dict] = None,
    *,
    store_name: str = "",
) -> bool:
    """
    Write one scrubbed activity JSON file under shared_folder.
    Returns True on success, False when folder unset / unwritable / any error.
    Never raises.
    """
    try:
        folder = (shared_folder or "").strip()
        if not folder:
            return False
        path = Path(folder)
        path.mkdir(parents=True, exist_ok=True)

        ts = datetime.now()
        record = {
            "event_type": str(event_type or "activity"),
            "store": (store_name or "").strip() or "Unknown",
            "computer": _computer_name(),
            "timestamp": ts.strftime("%Y-%m-%d %H:%M:%S"),
            "event_date": ts.strftime("%Y-%m-%d"),
        }
        if payload:
            record.update(scrub_pii(dict(payload)))
        record = scrub_pii(record)

        store_slug = re.sub(r"[^\w\-]+", "_", record.get("store") or "store").strip("_") or "store"
        type_slug = re.sub(r"[^\w\-]+", "_", str(event_type or "activity")).strip("_") or "activity"
        fname = f"{_EVENT_PREFIX}{type_slug}_{ts.strftime('%Y%m%d_%H%M%S')}_{store_slug}.json"
        (path / fname).write_text(json.dumps(record, indent=2), encoding="utf-8")
        return True
    except Exception:
        return False


def write_incoming_event(
    shared_folder: str,
    *,
    store_name: str = "",
    initials: str = "",
    items: Optional[Iterable[dict]] = None,
    timestamp: str = "",
) -> bool:
    """Log an incoming firearm serial verification (no buyer PII)."""
    try:
        serials = []
        rows = []
        for item in items or []:
            if not isinstance(item, dict):
                continue
            serial = (
                item.get("serial")
                or item.get("expected")
                or item.get("serial_number")
                or ""
            )
            serial = _norm_serial(serial)
            if not serial:
                continue
            serials.append(serial)
            rows.append(
                {
                    "serial": serial,
                    "entered": _norm_serial(item.get("entered") or item.get("serial_entered") or ""),
                    "match": bool(item.get("match", item.get("pass", False))),
                    "make": str(item.get("make") or item.get("manufacturer") or ""),
                    "model": str(item.get("model") or ""),
                }
            )
        payload = {
            "initials": (initials or "").strip().upper(),
            "serials": serials,
            "items": rows,
            "pass": all(r.get("match") for r in rows) if rows else False,
            "fail": any(not r.get("match") for r in rows),
            "count": len(rows),
        }
        if timestamp:
            payload["timestamp"] = timestamp
        return write_activity_event(
            shared_folder, "incoming", payload, store_name=store_name
        )
    except Exception:
        return False


def write_outgoing_verification_event(
    shared_folder: str,
    *,
    store_name: str = "",
    initials: str = "",
    verifications: Optional[Iterable[dict]] = None,
) -> bool:
    """Log single-form outgoing serial / related verifications (PII scrubbed)."""
    try:
        serials = []
        items = []
        employee = (initials or "").strip().upper()
        for v in verifications or []:
            if not isinstance(v, dict):
                continue
            clean = scrub_pii(dict(v))
            serial = _norm_serial(
                clean.get("serial_on_4473")
                or clean.get("serial")
                or clean.get("serial_entered")
                or ""
            )
            if serial:
                serials.append(serial)
            if not employee:
                employee = str(clean.get("employee") or clean.get("initials") or "").strip().upper()
            items.append(
                {
                    "type": clean.get("type") or "serial",
                    "txn": clean.get("txn") or clean.get("transaction_number") or "",
                    "serial": serial,
                    "serial_entered": _norm_serial(clean.get("serial_entered") or ""),
                    "make": clean.get("make") or "",
                    "model": clean.get("model") or "",
                    "match": bool(clean.get("match", False)),
                    "timestamp": clean.get("timestamp") or "",
                }
            )
        payload = {
            "initials": employee,
            "serials": serials,
            "items": items,
            "pass": all(i.get("match") for i in items) if items else False,
            "fail": any(not i.get("match") for i in items),
            "count": len(items),
        }
        return write_activity_event(
            shared_folder, "outgoing_verification", payload, store_name=store_name
        )
    except Exception:
        return False


def write_bulk_audit_event(
    shared_folder: str,
    *,
    store_name: str = "",
    forms: Optional[Iterable[Any]] = None,
    summary: Any = None,
    operator: str = "",
) -> bool:
    """
    Log a completed bulk audit. Skips forms with blank Box 36 (not transferred).
    """
    try:
        items = []
        serials = []
        for form in forms or []:
            box36 = getattr(form, "box36_date_transferred", None)
            if box36 is None and isinstance(form, dict):
                box36 = form.get("box36_date_transferred")
            if not str(box36 or "").strip():
                continue
            txn = getattr(form, "transaction_number", None)
            if txn is None and isinstance(form, dict):
                txn = form.get("transaction_number")
            txn = str(txn or "")
            firearms = getattr(form, "firearms", None)
            if firearms is None and isinstance(form, dict):
                firearms = form.get("firearms")
            for fa in firearms or []:
                if isinstance(fa, dict):
                    serial = _norm_serial(fa.get("serial_number") or fa.get("serial") or "")
                    make = str(fa.get("manufacturer") or fa.get("make") or "")
                    model = str(fa.get("model") or "")
                else:
                    serial = _norm_serial(getattr(fa, "serial_number", "") or "")
                    make = str(getattr(fa, "manufacturer", "") or "")
                    model = str(getattr(fa, "model", "") or "")
                if not serial:
                    continue
                serials.append(serial)
                items.append(
                    {
                        "serial": serial,
                        "make": make,
                        "model": model,
                        "txn": txn,
                        "box36": str(box36).strip(),
                    }
                )

        payload = {
            "initials": (operator or "").strip().upper(),
            "serials": serials,
            "items": items,
            "count": len(items),
            "forms_included": len({i.get("txn") for i in items if i.get("txn")}),
        }
        if summary is not None:
            payload["ad_date_range"] = str(getattr(summary, "ad_date_range", "") or "")
            payload["good_count"] = int(getattr(summary, "good_count", 0) or 0)
            payload["actual_error_count"] = int(
                getattr(summary, "actual_error_count", 0) or 0
            )
            payload["potential_error_count"] = int(
                getattr(summary, "potential_error_count", 0) or 0
            )
        return write_activity_event(
            shared_folder, "bulk_audit", payload, store_name=store_name
        )
    except Exception:
        return False


def write_ffl_verify_event(
    shared_folder: str,
    *,
    store_name: str = "",
    initials: str = "",
    verifications: Optional[Iterable[dict]] = None,
) -> bool:
    """Log FFL transfer serial verification results (PII scrubbed)."""
    try:
        serials = []
        items = []
        employee = (initials or "").strip().upper()
        for v in verifications or []:
            if not isinstance(v, dict):
                continue
            clean = scrub_pii(dict(v))
            serial = _norm_serial(
                clean.get("serial_on_4473")
                or clean.get("serial")
                or clean.get("serial_entered")
                or ""
            )
            if serial:
                serials.append(serial)
            if not employee:
                employee = str(clean.get("employee") or clean.get("initials") or "").strip().upper()
            items.append(
                {
                    "serial": serial,
                    "serial_entered": _norm_serial(clean.get("serial_entered") or ""),
                    "make": clean.get("make") or "",
                    "model": clean.get("model") or "",
                    "txn": clean.get("txn") or "",
                    "match": bool(clean.get("match", False)),
                    "timestamp": clean.get("timestamp") or "",
                }
            )
        payload = {
            "initials": employee,
            "serials": serials,
            "items": items,
            "pass": all(i.get("match") for i in items) if items else False,
            "fail": any(not i.get("match") for i in items),
            "count": len(items),
        }
        return write_activity_event(
            shared_folder, "ffl_verify", payload, store_name=store_name
        )
    except Exception:
        return False


def load_activity_events(shared_folder: str) -> list[dict]:
    """Load all activity_*.json records from the shared folder (best-effort)."""
    events: list[dict] = []
    try:
        folder = (shared_folder or "").strip()
        if not folder:
            return events
        path = Path(folder)
        if not path.exists():
            return events
        for f in sorted(path.glob(f"{_EVENT_PREFIX}*.json")):
            try:
                data = json.loads(f.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    data = scrub_pii(data)
                    data["_source_file"] = f.name
                    events.append(data)
            except Exception:
                continue
    except Exception:
        return events
    return events


def filter_events_by_date(
    events: Iterable[dict],
    start: Any,
    end: Any,
) -> list[dict]:
    """Keep events whose event_date / timestamp / item box36 falls in [start, end]."""
    start_d = _parse_date(start)
    end_d = _parse_date(end)
    if start_d and end_d and start_d > end_d:
        start_d, end_d = end_d, start_d
    out = []
    for ev in events or []:
        if not isinstance(ev, dict):
            continue
        d = (
            _parse_date(ev.get("event_date"))
            or _parse_date(ev.get("timestamp"))
            or None
        )
        if d is None:
            # Fall back to any item box36 / date fields
            for item in ev.get("items") or []:
                if isinstance(item, dict):
                    d = _parse_date(item.get("box36") or item.get("date") or item.get("timestamp"))
                    if d:
                        break
        if d is None:
            continue
        if start_d and d < start_d:
            continue
        if end_d and d > end_d:
            continue
        out.append(ev)
    return out


def _serials_from_events(
    events: Iterable[dict],
    *,
    event_types: Optional[set[str]] = None,
) -> set[str]:
    found: set[str] = set()
    for ev in events or []:
        if not isinstance(ev, dict):
            continue
        et = str(ev.get("event_type") or "")
        if event_types is not None and et not in event_types:
            continue
        for s in ev.get("serials") or []:
            ns = _norm_serial(s)
            if ns:
                found.add(ns)
        for item in ev.get("items") or []:
            if not isinstance(item, dict):
                continue
            ns = _norm_serial(
                item.get("serial")
                or item.get("serial_on_4473")
                or item.get("expected")
                or ""
            )
            if ns:
                found.add(ns)
    return found


def _is_buyer_disposition(record: Any) -> bool:
    """True when disposition looks like a retail/buyer out (not dealer/FFL)."""
    try:
        from ad_book_parser import is_dealer_disposition

        if is_dealer_disposition(record):
            return False
    except Exception:
        pass
    # No disposition date → not an out
    disp = getattr(record, "disposition_date", "") or ""
    if isinstance(record, dict):
        disp = record.get("disposition_date") or ""
    return bool(str(disp).strip())


def build_range_coverage(
    events: Iterable[dict],
    start: Any,
    end: Any,
    ad_records: Optional[Iterable[Any]] = None,
) -> dict:
    """
    Compare activity events to an optional A&D book for a date range.

    A&D mapping:
      - receipt_date in range → expected incoming (in)
      - disposition_date in range for buyer outs → expected outgoing (out)

    Returns missing_in / missing_out lists (serial + date) plus covered sets.
    """
    start_d = _parse_date(start)
    end_d = _parse_date(end)
    if start_d and end_d and start_d > end_d:
        start_d, end_d = end_d, start_d

    ranged_events = filter_events_by_date(events, start_d, end_d)
    in_serials = _serials_from_events(ranged_events, event_types={"incoming"})
    out_serials = _serials_from_events(
        ranged_events,
        event_types={"outgoing_verification", "bulk_audit", "ffl_verify"},
    )
    # If type filter yields nothing but events exist without types, fall back broadly
    if not in_serials and not out_serials:
        all_serials = _serials_from_events(ranged_events, event_types=None)
        in_serials = set(all_serials)
        out_serials = set(all_serials)

    missing_in: list[dict] = []
    missing_out: list[dict] = []
    covered_in: list[dict] = []
    covered_out: list[dict] = []

    for rec in ad_records or []:
        if isinstance(rec, dict):
            serial = _norm_serial(rec.get("serial_number") or rec.get("serial") or "")
            receipt = rec.get("receipt_date") or ""
            disposition = rec.get("disposition_date") or ""
            voided = bool(rec.get("voided"))
            make = rec.get("manufacturer") or rec.get("make") or ""
            model = rec.get("model") or ""
        else:
            serial = _norm_serial(getattr(rec, "serial_number", "") or "")
            receipt = getattr(rec, "receipt_date", "") or ""
            disposition = getattr(rec, "disposition_date", "") or ""
            voided = bool(getattr(rec, "voided", False))
            make = getattr(rec, "manufacturer", "") or ""
            model = getattr(rec, "model", "") or ""
        if voided or not serial:
            continue

        receipt_d = _parse_date(receipt)
        if receipt_d and start_d and end_d and start_d <= receipt_d <= end_d:
            row = {
                "serial": serial,
                "receipt_date": str(receipt),
                "make": make,
                "model": model,
                "direction": "in",
            }
            if serial in in_serials:
                covered_in.append(row)
            else:
                missing_in.append(row)

        disp_d = _parse_date(disposition)
        if (
            disp_d
            and start_d
            and end_d
            and start_d <= disp_d <= end_d
            and _is_buyer_disposition(rec)
        ):
            row = {
                "serial": serial,
                "disposition_date": str(disposition),
                "make": make,
                "model": model,
                "direction": "out",
            }
            if serial in out_serials:
                covered_out.append(row)
            else:
                missing_out.append(row)

    return {
        "start": start_d.isoformat() if start_d else "",
        "end": end_d.isoformat() if end_d else "",
        "events_in_range": len(ranged_events),
        "missing_in": missing_in,
        "missing_out": missing_out,
        "covered_in": covered_in,
        "covered_out": covered_out,
        "missing_serials": [r["serial"] for r in missing_in]
        + [r["serial"] for r in missing_out],
    }


def _html_esc(value: Any) -> str:
    return html.escape(str(value or ""), quote=True)


def build_coverage_report_html(
    result: dict,
    *,
    store_name: str = "",
    start_text: str = "",
    end_text: str = "",
    ad_filename: str = "",
) -> str:
    """Build a PII-free HTML coverage report from build_range_coverage output."""
    missing_in = result.get("missing_in") or []
    missing_out = result.get("missing_out") or []
    covered_in = result.get("covered_in") or []
    covered_out = result.get("covered_out") or []
    generated = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    def _rows(items, date_key: str) -> str:
        if not items:
            return "<tr><td colspan='4'><em>None</em></td></tr>"
        parts = []
        for row in items:
            parts.append(
                "<tr>"
                f"<td>{_html_esc(row.get('serial'))}</td>"
                f"<td>{_html_esc(row.get(date_key))}</td>"
                f"<td>{_html_esc(row.get('make'))}</td>"
                f"<td>{_html_esc(row.get('model'))}</td>"
                "</tr>"
            )
        return "".join(parts)

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<title>Daily / Range Coverage Report</title>
<style>
  body {{ font-family: Segoe UI, Arial, sans-serif; background:#0d1117; color:#e8eaf0;
         margin:24px; }}
  h1 {{ color:#4fa3e3; }}
  h2 {{ margin-top:28px; color:#e8eaf0; }}
  .meta {{ color:#7f8c9a; margin-bottom:18px; }}
  table {{ border-collapse:collapse; width:100%; margin-top:8px; }}
  th, td {{ border:1px solid #30363d; padding:6px 8px; text-align:left; }}
  th {{ background:#161b22; }}
  .note {{ color:#7f8c9a; font-size:12px; margin-top:24px; }}
</style>
</head>
<body>
<h1>Daily / Range Coverage Report</h1>
<div class="meta">
  <div>Store: {_html_esc(store_name) or "(not set)"}</div>
  <div>Range: {_html_esc(start_text)} → {_html_esc(end_text)}</div>
  <div>Normalized: {_html_esc(result.get("start"))} → {_html_esc(result.get("end"))}</div>
  <div>A&amp;D PDF: {_html_esc(ad_filename) or "(none)"}</div>
  <div>Events in range: {_html_esc(result.get("events_in_range", 0))}</div>
  <div>Generated: {_html_esc(generated)}</div>
</div>
<h2>Missing IN (receipt) — {len(missing_in)}</h2>
<table>
  <tr><th>Serial</th><th>Receipt date</th><th>Make</th><th>Model</th></tr>
  {_rows(missing_in, "receipt_date")}
</table>
<h2>Missing OUT (buyer disposition) — {len(missing_out)}</h2>
<table>
  <tr><th>Serial</th><th>Disposition date</th><th>Make</th><th>Model</th></tr>
  {_rows(missing_out, "disposition_date")}
</table>
<h2>Covered IN — {len(covered_in)}</h2>
<table>
  <tr><th>Serial</th><th>Receipt date</th><th>Make</th><th>Model</th></tr>
  {_rows(covered_in, "receipt_date")}
</table>
<h2>Covered OUT — {len(covered_out)}</h2>
<table>
  <tr><th>Serial</th><th>Disposition date</th><th>Make</th><th>Model</th></tr>
  {_rows(covered_out, "disposition_date")}
</table>
<p class="note">
  PII-free report: serials / make / model / dates / store only.
  Buyer name, address, DOB, SSN, UPIN, and ID numbers are not included.
</p>
</body>
</html>
"""
