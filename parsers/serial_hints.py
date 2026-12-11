"""Near-serial lookup hints for unmatched 4473 serials.

Hints never change match logic: exact serial match is still required.
They only suggest live A&D lines in-range that look similar, for human review
(often void/correct + handwritten upload cases).
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta
from typing import Optional


def _norm_serial(s: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", (s or "").upper())


def _parse_date(s: str):
    try:
        return datetime.strptime((s or "").strip(), "%m/%d/%Y").date()
    except Exception:
        return None


def _levenshtein(a: str, b: str) -> int:
    if a == b:
        return 0
    if not a:
        return len(b)
    if not b:
        return len(a)
    if abs(len(a) - len(b)) > 2:
        return 99
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, start=1):
        cur = [i]
        for j, cb in enumerate(b, start=1):
            ins = cur[j - 1] + 1
            delete = prev[j] + 1
            sub = prev[j - 1] + (0 if ca == cb else 1)
            cur.append(min(ins, delete, sub))
        prev = cur
    return prev[-1]


def serials_similar(a: str, b: str) -> bool:
    """True when serials are close but not identical (exact match already failed)."""
    na, nb = _norm_serial(a), _norm_serial(b)
    if not na or not nb or na == nb:
        return False
    if abs(len(na) - len(nb)) > 2:
        return False
    # Same length with one character different (SOS vs SPS)
    if len(na) == len(nb):
        diffs = sum(1 for x, y in zip(na, nb) if x != y)
        if diffs == 1:
            return True
    # One insertion/deletion / transposition within distance 2
    return _levenshtein(na, nb) <= 2


def find_near_serial_ad_hints(
    serial: str,
    ad_records: list,
    *,
    transfer_date: str = "",
    day_window: int = 3,
    limit: int = 3,
) -> list[dict]:
    """
    Find non-voided A&D rows with similar serials near the transfer date.

    Returns list of {serial, page, row, disposition_date, manufacturer, model, voided}.
    """
    target = _norm_serial(serial)
    if not target:
        return []
    xfer = _parse_date(transfer_date)
    scored = []
    for r in ad_records or []:
        if getattr(r, "voided", False):
            continue
        other = getattr(r, "serial_number", "") or ""
        if not serials_similar(serial, other):
            continue
        disp = _parse_date(getattr(r, "disposition_date", "") or "")
        # Prefer same/nearby disposition date when Box 36 is known
        date_penalty = 0
        if xfer and disp:
            delta = abs((disp - xfer).days)
            if delta > day_window:
                continue
            date_penalty = delta
        elif xfer and not disp:
            date_penalty = 50
        dist = _levenshtein(target, _norm_serial(other))
        scored.append((dist, date_penalty, {
            "serial": other,
            "page": getattr(r, "source_page", 0) or 0,
            "row": getattr(r, "source_row", 0) or 0,
            "disposition_date": getattr(r, "disposition_date", "") or "",
            "manufacturer": getattr(r, "manufacturer", "") or "",
            "model": getattr(r, "model", "") or "",
            "voided": False,
        }))
    scored.sort(key=lambda t: (t[0], t[1], t[2]["page"], t[2]["row"]))
    return [item for _, _, item in scored[:limit]]


def format_near_serial_hint(hints: list[dict]) -> str:
    if not hints:
        return ""
    parts = []
    for h in hints:
        loc = f"A&D p.{h.get('page') or '?'} row {h.get('row') or '?'}"
        disp = h.get("disposition_date") or "no disp date"
        parts.append(
            f"{h.get('serial')} ({loc}, disp {disp})"
        )
    return (
        " Hint (exact match still required): similar live A&D serial(s) in range — "
        + "; ".join(parts)
        + ". Often a void/correct in Bravo plus a handwritten correction PDF."
    )
