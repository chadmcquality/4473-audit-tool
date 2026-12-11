"""
NICS Background Check Paste Parser

Handles all four copy formats Bravo produces:
  1. "Search Request Details" full card (label: value on separate lines)
  2. Compact 3-column row (NTN  Name  Date / transfer / expiry / status)
  3. Wide table row (all fields tab-separated on one long line)
  4. "Transaction Information" post-submission card (Delayed format)
"""

import re
from dataclasses import dataclass, field
from datetime import datetime, date, timedelta


# ── data class ──────────────────────────────────────────────────────────────
@dataclass
class NicsRecord:
    ntn: str = ""
    status: str = ""          # Proceed / Delayed / Denied / Cancelled
    created_date: str = ""    # MM/DD/YYYY or datetime string
    transfer_date: str = ""   # blank if not yet set
    expiration_date: str = "" # 30-day NICS validity window
    last_name: str = ""
    first_name: str = ""
    middle_name: str = ""
    submit_user: str = ""
    raw_text: str = ""        # original block for debugging

    # ── derived helpers ──────────────────────────────────────────────────────
    def created_date_obj(self):
        for fmt in ("%m/%d/%Y %I:%M %p", "%m/%d/%Y %I:%M:%S %p",
                    "%m/%d/%Y", "%m/%d/%y %I:%M %p", "%m/%d/%y",
                    "%b %d, %Y %I:%M:%S %p", "%b %d, %Y %I:%M %p"):
            try:
                return datetime.strptime(self.created_date.strip(), fmt)
            except (ValueError, AttributeError):
                continue
        return None

    def expiration_date_obj(self):
        for fmt in ("%m/%d/%Y %I:%M %p", "%m/%d/%Y", "%m/%d/%y"):
            try:
                return datetime.strptime(self.expiration_date.strip(), fmt)
            except (ValueError, AttributeError):
                continue
        return None

    def transfer_date_obj(self):
        if not self.transfer_date or self.transfer_date.lower() in ("not assigned", ""):
            return None
        for fmt in ("%m/%d/%Y", "%m/%d/%y"):
            try:
                return datetime.strptime(self.transfer_date.strip(), fmt)
            except (ValueError, AttributeError):
                continue
        return None

    def brady_transfer_allowed_date(self, open_weekdays=None, *, under21_additional_delay: bool = False):
        """
        For a Delayed transaction: earliest date transfer is legally allowed.
        Counts open weekdays from Settings (default Mon–Sat). Under-21
        additional delay uses 10 open days from NICS contact (BSCA).
        """
        created = self.created_date_obj()
        if not created:
            return None
        try:
            from open_days import (
                normalize_open_weekdays, DEFAULT_OPEN_WEEKDAYS,
                standard_brady_allowed_date, under21_additional_delay_allowed_date,
            )
            days = normalize_open_weekdays(
                open_weekdays if open_weekdays is not None else DEFAULT_OPEN_WEEKDAYS
            )
            if under21_additional_delay:
                return under21_additional_delay_allowed_date(created.date(), days)
            return standard_brady_allowed_date(created.date(), days)
        except Exception:
            # Fallback: legacy Mon–Sat / Sunday skip
            d = created.date()
            bd_count = 0
            need = 10 if under21_additional_delay else 3
            while bd_count < need:
                d += timedelta(days=1)
                if d.weekday() != 6:
                    bd_count += 1
            d += timedelta(days=1)
            while d.weekday() == 6:
                d += timedelta(days=1)
            return d

    def buyer_name(self):
        parts = [self.last_name, self.first_name]
        return " ".join(p for p in parts if p and p.lower() not in ("not supplied", ""))


# ── NTN pattern ─────────────────────────────────────────────────────────────
_NTN_RE = re.compile(r'\b(\d{4,6}[A-Z0-9]{3,6})\b')


def _clean_val(s: str) -> str:
    s = s.strip()
    if s.lower() in ("not supplied", "not assigned", "n/a", ""):
        return ""
    return s


def _find_date(text: str):
    """Return the first recognisable date string in text."""
    patterns = [
        r'\d{1,2}/\d{1,2}/\d{4}\s+\d{1,2}:\d{2}(?::\d{2})?\s*[AP]M',
        r'\d{1,2}/\d{1,2}/\d{2,4}',
        r'[A-Za-z]{3}\s+\d{1,2},\s+\d{4}\s+\d{1,2}:\d{2}(?::\d{2})?\s*[AP]M',
    ]
    for p in patterns:
        m = re.search(p, text, re.IGNORECASE)
        if m:
            return m.group(0).strip()
    return ""


# ── Format 1 & 4: label/value card ──────────────────────────────────────────
def _parse_card(text: str) -> NicsRecord | None:
    """
    Handles "Search Request Details" and "Transaction Information" cards
    where fields appear as label on one line, value on the next.
    """
    def _get(label):
        m = re.search(rf'(?i){re.escape(label)}\s*\n([^\n]+)', text)
        return _clean_val(m.group(1)) if m else ""

    ntn = _get("NTN")
    if not ntn:
        # Try inline e.g. "NTN 10456PSM7"
        m = re.search(r'\bNTN\s+(\d{4,6}[A-Z0-9]{3,6})\b', text)
        ntn = m.group(1) if m else ""
    if not ntn:
        return None

    # Status: may be in "Status" field or in a sentence like
    # "The status of this search request is:\nDelayed"
    status = _get("Status")
    if not status:
        m = re.search(r'status of this search request is:?\s*\n?\s*(Proceed|Delayed|Denied|Cancelled)',
                      text, re.IGNORECASE)
        status = m.group(1).capitalize() if m else ""
    # Also catch status at end of message line
    if not status:
        m = re.search(r'\b(Proceed|Delayed|Denied|Cancelled)\b', text, re.IGNORECASE)
        status = m.group(1).capitalize() if m else ""

    r = NicsRecord(
        ntn             = ntn,
        status          = status,
        created_date    = _get("Created Date"),
        transfer_date   = _get("Transfer Date"),
        expiration_date = _get("Expiration Date"),
        last_name       = _get("Last Name"),
        first_name      = _get("First Name"),
        middle_name     = _get("Middle Name"),
        submit_user     = _get("Submit User") or _get("Submitted By"),
        raw_text        = text,
    )
    return r if r.ntn else None


# ── Format 2: compact multi-line block ───────────────────────────────────────
def _parse_compact(block: str) -> NicsRecord | None:
    """
    NTN   Name     Date
    submit_user
    transfer_date
    expiration_date  time
    Status
    """
    lines = [l.strip() for l in block.strip().splitlines() if l.strip()]
    if not lines:
        return None

    # First line: NTN  Name  Created-Date
    first = lines[0]
    ntn_m = _NTN_RE.search(first)
    if not ntn_m:
        return None
    ntn = ntn_m.group(1)

    # Name: "Last, First" between NTN and date
    name_m = re.search(r'([A-Z][a-z]+),\s+([A-Z][a-z]+)', first)
    last, first_name = (name_m.group(1), name_m.group(2)) if name_m else ("", "")

    created = _find_date(first)

    # Remaining lines: user, transfer date, expiry date+time, status
    status = ""
    transfer = ""
    expiry   = ""
    for line in lines[1:]:
        if re.match(r'(Proceed|Delayed|Denied|Cancelled)$', line, re.IGNORECASE):
            status = line.capitalize()
        elif re.match(r'\d{1,2}/\d{1,2}/\d{2,4}', line):
            if not transfer:
                transfer = line.split()[0]
            elif not expiry:
                expiry = line.split()[0]

    return NicsRecord(
        ntn=ntn, status=status, created_date=created,
        transfer_date=transfer, expiration_date=expiry,
        last_name=last, first_name=first_name, raw_text=block,
    )


# ── Format 3: wide single-line table row ─────────────────────────────────────
def _parse_table_row(line: str) -> NicsRecord | None:
    """
    10456MNFM  Not Supplied  ...  Proceed  10/09/2026  Not Assigned  09/09/2026 ...
    Fields are whitespace-separated, many may be "Not Supplied" / "Not Assigned".
    """
    ntn_m = _NTN_RE.match(line.strip())
    if not ntn_m:
        return None
    ntn = ntn_m.group(1)

    status_m = re.search(r'\b(Proceed|Delayed|Denied|Cancelled)\b', line, re.IGNORECASE)
    status = status_m.group(1).capitalize() if status_m else ""

    # Dates: find all date-like tokens — in table rows the first full date
    # after status is usually transfer date; last cluster is created date
    dates = re.findall(
        r'\b\d{1,2}/\d{1,2}/\d{4}(?:\s+\d{1,2}:\d{2}(?::\d{2})?\s*[AP]M)?\b',
        line, re.IGNORECASE)
    transfer   = _clean_val(dates[0]) if len(dates) > 0 else ""
    created    = _clean_val(dates[-1]) if len(dates) >= 2 else ""

    return NicsRecord(
        ntn=ntn, status=status, created_date=created,
        transfer_date=transfer, expiration_date="",
        raw_text=line,
    )


# ── Main entry point ─────────────────────────────────────────────────────────
_4473_COPY_INDICATORS = (
    "27.a. Date the transferee",
    "27.b The NICS or State transaction number",
    "transmitted to NICS or the appropriate State agency",
    "27.c. The response initially provided by NICS",
    "Month Day Year",
    "The firearm(s) may be transferred on",
    "27.d. Prior to transfer the following response",
    "27.e. After the firearm was transferred",
)

# Column headers from the NICS website table view — when these appear as a
# block the actual data is on the last line(s), not in the headers themselves.
_NICS_COLUMN_HEADERS = {
    # Table row format headers
    "NTN", "Last Name", "First Name", "Middle Name", "Cadence Code",
    "Submitted By", "Retrieved By", "Status", "Expiration Date",
    "Brady Transfer Date", "Created Date", "Retrieved Date", "Status Date",
    "FFL RDS Key", "Misc. Info", "Print?",
    # Column-value format headers  
    "Subject name", "Create date", "Submit User", "Print", "Status retrieval",
    "FFL RDS KEY", "Transfer Date", "Date of Birth", "Place of Birth",
    "Social Security No", "UPIN", "Miscellaneous No", "Miscellaneous Field",
    "State of Residence", "Citizenship", "Country of Citizenship",
    "Country of Citizenship 2", "Country of Citizenship 3",
    "Purpose ID", "Sex", "Height", "Weight", "Race and/or Ethnicity",
    "Cadence (Ex. Jr., Sr., III)", "Not Retrieved", "Not Supplied",
}

_STATUS_WORDS = {"Proceed", "Delayed", "Denied", "Cancelled", "Open",
                 "PROCEED", "DELAYED", "DENIED", "CANCELLED", "OPEN"}

def _norm_status(s: str) -> str:
    """Normalize status — 'Open' means Delayed with Brady date passed."""
    s = s.strip().capitalize()
    if s == "Open":
        return "Open"   # kept separate so UI can show "Brady date passed"
    return s if s in ("Proceed", "Delayed", "Denied", "Cancelled") else s


def _parse_column_value_block(text: str) -> "NicsRecord | None":
    """
    Handles the format where column headers appear first (one per line),
    then the actual data values appear in the same order below them.

    Example:
        NTN
        Subject name
        Create date
        ...
        10453Y93X         <- NTN value
        Luman, Jeremy...  <- name
        Sep 5, 2026 4:38:27 PM
        cody.smith4
        9/11/2026         <- Brady transfer date
        10/5/2026 4:38 PM <- expiration
        Open              <- status
    """
    lines = [l.strip() for l in text.strip().splitlines() if l.strip()]

    # Split into header block and data block:
    # headers come first; the data block starts at the first NTN-like token
    # that is NOT itself a known column header name.
    ntn_idx = -1
    for i, line in enumerate(lines):
        if (line not in _NICS_COLUMN_HEADERS and
                _NTN_RE.match(line) and
                not re.match(r'^[A-Za-z ]+$', line)):   # must have digits
            ntn_idx = i
            break

    if ntn_idx < 0:
        return None

    ntn  = lines[ntn_idx]
    rest = [l for l in lines[ntn_idx + 1:] if l not in ("Print Details", "Print")]

    name    = ""
    created = ""
    brady   = ""
    expiry  = ""
    status  = ""

    for val in rest:
        if not name and "," in val and not re.search(r'\d{4}', val):
            name = val
        elif not created and re.match(r'[A-Za-z]{3}\s+\d+,\s+\d{4}', val):
            created = val
        elif not created and re.match(r'\d{1,2}/\d{1,2}/\d{4}\s+\d{1,2}:\d{2}', val):
            created = val
        elif not status and val.strip() in _STATUS_WORDS:
            status = _norm_status(val.strip())
        elif not brady and re.match(r'\d{1,2}/\d{1,2}/\d{4}$', val.strip()):
            brady = val.strip()
        elif not expiry and re.match(r'\d{1,2}/\d{1,2}/\d{4}', val.strip()):
            expiry = val.strip().split()[0]

    r = NicsRecord(
        ntn=ntn, status=status,
        created_date=created,
        transfer_date=brady,
        expiration_date=expiry,
        raw_text=text,
    )
    if name and "," in name:
        parts = name.split(",", 1)
        r.last_name  = parts[0].strip().upper()
        r.first_name = parts[1].strip().split()[0].upper() if parts[1].strip() else ""
    return r


def _is_copied_from_4473(text: str) -> bool:
    hits = sum(1 for phrase in _4473_COPY_INDICATORS if phrase.lower() in text.lower())
    return hits >= 2


def _parse_header_plus_data(text: str) -> list:
    """Table row format: headers block then single long data line."""
    lines = [l.strip() for l in text.strip().splitlines()]
    records = []
    for line in lines:
        if not line or line in _NICS_COLUMN_HEADERS:
            continue
        ntn_m = _NTN_RE.match(line)
        if ntn_m and re.search(r'\b(Proceed|Delayed|Denied|Cancelled|Open)\b', line, re.IGNORECASE):
            r = _parse_table_row(line)
            if r:
                dates_no_time = re.findall(r'\b(\d{1,2}/\d{1,2}/\d{4})(?!\s+\d)', line)
                if dates_no_time:
                    r.expiration_date = dates_no_time[0]
                datetimes = re.findall(
                    r'\b(\d{1,2}/\d{1,2}/\d{4}\s+\d{1,2}:\d{2}(?::\d{2})?\s*[AP]M)\b',
                    line, re.IGNORECASE)
                if datetimes:
                    r.created_date = datetimes[0]
                records.append(r)
    return records


def _has_nics_website_evidence(text: str) -> bool:
    """Reject a bare NTN or hand-typed imitation.

    A valid verification paste must contain enough surrounding NICS E-Check
    transaction structure to establish that it is a copied result, not merely
    the NTN from Box 27b. This is intentionally format-based and fully local.
    """
    t = text.lower()
    # Known NICS card/table labels. Require at least two independent markers.
    markers = (
        "search request details", "transaction information", "subject name",
        "create date", "created date", "expiration date", "brady transfer date",
        "status retrieval", "submit user", "submitted by", "transfer date",
        "last name", "first name", "ffl rds key",
    )
    hits = sum(1 for m in markers if m in t)
    if hits >= 2:
        return True

    # Compact copied-result format may not carry headers. For that format,
    # require an NTN plus a NICS status plus a recognizable date. A bare NTN,
    # NTN+status, or NTN copied from the 4473 therefore cannot verify.
    has_ntn = bool(_NTN_RE.search(text))
    has_status = bool(re.search(r'\b(Proceed|Delayed|Denied|Cancelled|Open)\b', text, re.I))
    has_date = bool(re.search(r'\b\d{1,2}/\d{1,2}/\d{2,4}\b|\b[A-Za-z]{3}\s+\d{1,2},\s+\d{4}\b', text))
    return has_ntn and has_status and has_date


def parse_nics_paste(text: str) -> list:
    """
    Parse one or more NICS records from pasted text.
    Returns a list of NicsRecord objects, OR a list containing one
    special sentinel record with ntn='__4473_COPY__' if the pasted
    text appears to have been copied from the 4473 form itself.
    """
    if not text or not text.strip():
        return []

    if _is_copied_from_4473(text):
        sentinel = NicsRecord()
        sentinel.ntn = "__4473_COPY__"
        return [sentinel]

    # Never accept a bare NTN (or other under-specified text) as NICS evidence.
    # Verification requires surrounding NICS E-Check result structure.
    if not _has_nics_website_evidence(text):
        return []

    # Column-value format: headers then values on separate lines (not single row)
    if any(h in text for h in ("Subject name", "Create date", "Status retrieval")):
        r = _parse_column_value_block(text)
        if r and r.ntn:
            return [r]

    # Table row format: headers block then single long data line
    if any(h in text for h in ("Expiration Date", "Brady Transfer Date", "FFL RDS Key")):
        header_records = _parse_header_plus_data(text)
        if header_records:
            return header_records

    records = []
    seen_ntns = set()

    # Split on "Search Request Details" or "Transaction Information" headers
    # to handle multiple records pasted at once.
    blocks = re.split(
        r'(?=(?:Search Request Details|Transaction Information)\s*\n)',
        text, flags=re.IGNORECASE
    )
    if len(blocks) == 1:
        # No card headers — may be compact or table rows
        blocks = [text]

    for block in blocks:
        block = block.strip()
        if not block:
            continue

        r = None

        # Try card format first (has label\nvalue pattern)
        if re.search(r'\bNTN\b', block, re.IGNORECASE):
            r = _parse_card(block)

        # Fall back to compact multi-line block
        if not r:
            # Each compact record starts with a line containing an NTN
            for sub in re.split(r'\n{2,}', block):
                sub = sub.strip()
                if not sub:
                    continue
                first_line = sub.splitlines()[0] if sub.splitlines() else sub
                ntn_m = _NTN_RE.search(first_line)
                if not ntn_m:
                    continue
                # If it's a single long line (table row format), use that parser
                if len(sub.splitlines()) == 1 and len(sub) > 80:
                    candidate = _parse_table_row(sub)
                else:
                    candidate = _parse_compact(sub)
                    # If compact parse didn't get a status, try table row
                    if candidate and not candidate.status:
                        alt = _parse_table_row(first_line)
                        if alt and alt.status:
                            candidate = alt
                if candidate and candidate.ntn and candidate.ntn not in seen_ntns:
                    seen_ntns.add(candidate.ntn)
                    records.append(candidate)
            continue

        if r and r.ntn and r.ntn not in seen_ntns:
            seen_ntns.add(r.ntn)
            records.append(r)

    return records
