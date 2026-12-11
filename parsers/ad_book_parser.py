"""
A&D Book Parser
Extracts firearm transaction records from Bravo Store Systems A&D Book PDF exports.

The A&D book PDF contains one table per "Selected Firearms Involved in E4473
Transaction" block. Each row in that table is one firearm's full lifecycle
record: description, receipt info, and disposition info.

Key field for matching to a 4473: Serial Number (column 3 of the firearm
description block).
"""

import pdfplumber
import re
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class ADRecord:
    """One row from the A&D book = one firearm's full record."""
    store_name: str = ""
    store_id: str = ""
    ffl_number: str = ""
    e4473_transaction: str = ""
    disposed_between_start: str = ""  # literal header date range this export claims to cover, e.g. "6/1/2026"
    disposed_between_end: str = ""

    manufacturer: str = ""
    model: str = ""
    serial_number: str = ""
    firearm_type: str = ""
    caliber: str = ""

    receipt_date: str = ""
    receipt_source: str = ""  # name/address of nonlicensee OR licensee info

    disposition_date: str = ""
    disposition_name: str = ""
    disposition_address: str = ""

    source_page: int = 0
    source_row: int = 0
    source_digest: str = ""
    raw_row: list = field(default_factory=list)
    voided: bool = False  # True if a strikethrough line was detected over this row


def _clean_text(text: Optional[str]) -> str:
    """Normalize whitespace and fix known PDF font-encoding artifacts."""
    if not text:
        return ""
    # (cid:415) is a ligature artifact for "ti" seen in Bravo exports (e.g. "transaction")
    text = text.replace("(cid:415)", "ti")
    text = re.sub(r"\s+", " ", text).strip()
    return text


def _extract_header_info(full_text: str) -> dict:
    """Pull store name, FFL number, E4473 transaction ID, and the literal
    'Disposed between X and Y' date range from page header text."""
    info = {"store_name": "", "ffl_number": "", "e4473_transaction": "",
            "disposed_between_start": "", "disposed_between_end": ""}

    # Store name is typically the first line, e.g. "PAWNCO 3"
    first_line_match = re.search(r"^([A-Z0-9 ]+?)\s+ATF A & D Book", full_text, re.MULTILINE)
    if first_line_match:
        info["store_name"] = first_line_match.group(1).strip()

    ffl_match = re.search(r"Store FFL #\s*([\d\-A-Z]+)", full_text)
    if ffl_match:
        info["ffl_number"] = ffl_match.group(1).strip()

    txn_match = re.search(r"E4473 Transaction\s*=\s*(\S+)", full_text)
    if txn_match:
        info["e4473_transaction"] = txn_match.group(1).strip()

    # This is the literal, ground-truth range the export itself claims to
    # cover -- e.g. "Disposed between 6/1/2026 and 6/24/2026". Prefer this
    # over inferring a range from the data rows: a firearm logged in this
    # export can have a much older *receipt* date (e.g. taken into
    # inventory months earlier) while still having a disposition date
    # squarely inside the real covered window, and including receipt dates
    # in a min/max calculation wrongly stretches the apparent range back to
    # whenever the oldest item in inventory was received.
    disposed_match = re.search(
        r"Disposed between\s+(\d{1,2}/\d{1,2}/\d{4})\s+and\s+(\d{1,2}/\d{1,2}/\d{4})",
        full_text
    )
    if disposed_match:
        info["disposed_between_start"] = disposed_match.group(1)
        info["disposed_between_end"] = disposed_match.group(2)

    return info


def _get_voided_row_y_ranges(page) -> list:
    """Detect Bravo A&D rows that are visibly struck through.

    Important: PDF text extraction still returns the text from a lined-out row,
    so duplicate detection cannot rely on extracted text alone.  We inspect the
    vector drawing lines and only treat a horizontal line as a strikeout when it
    actually crosses several words in the row.  This deliberately avoids using
    ordinary table borders as a void signal.
    """
    from collections import defaultdict

    words = page.extract_words() or []
    y_groups = defaultdict(list)
    for line in getattr(page, "lines", []) or []:
        if abs(line["top"] - line["bottom"]) < 0.75:
            y_groups[round((line["top"] + line["bottom"]) / 2, 1)].append(line)

    voided_ranges = []
    for y, segments in y_groups.items():
        # Count words whose printed glyph box is actually crossed by the line.
        # A table border normally sits between rows and crosses zero words;
        # Bravo's correction strikeout runs through the text itself.
        crossed_words = 0
        crossed_columns = set()
        for w in words:
            if not (w["top"] - 0.75 <= y <= w["bottom"] + 0.75):
                continue
            for seg in segments:
                sx0, sx1 = sorted((seg["x0"], seg["x1"]))
                if sx1 >= w["x0"] and sx0 <= w["x1"]:
                    crossed_words += 1
                    crossed_columns.add(round(w["x0"] / 40))
                    break

        # Require the line to cross real content in multiple areas of the row.
        # This supports both Bravo exports made from many short line segments
        # and exports that encode the strikeout as one long vector line.
        if crossed_words >= 3 and len(crossed_columns) >= 2:
            voided_ranges.append((y - 6, y + 6))

    return voided_ranges


def _row_is_voided(row_top: float, row_bottom: float, voided_ranges: list) -> bool:
    for (v_top, v_bottom) in voided_ranges:
        if v_top <= row_bottom and v_bottom >= row_top:
            return True
    return False


def _norm_ad_key_part(value: Optional[str]) -> str:
    return re.sub(r"\s+", " ", (value or "")).strip().upper()


def _disposition_content_key(record: ADRecord) -> tuple:
    """Identity of one live disposition, ignoring parser page/row artifacts."""
    return (
        _norm_ad_key_part(record.serial_number),
        _norm_ad_key_part(record.disposition_date),
        _norm_ad_key_part(record.disposition_name),
        _norm_ad_key_part(record.receipt_date),
        _norm_ad_key_part(record.manufacturer),
        _norm_ad_key_part(record.model),
        bool(record.voided),
    )


def dedupe_ad_records(records: list[ADRecord]) -> list[ADRecord]:
    """
    Drop parser ghost copies of the same live disposition.

    Bravo PDFs sometimes yield overlapping/mis-indexed table extractions that
    invent a second row for the same serial + buyer + dates with a wrong
    page/row. Those ghosts are not second book entries (and are usually not
    voided). Keep one copy of each identical disposition content key.

    When clones disagree on page/row, keep the highest (page, row) — observed
    ghosts usually claim an earlier/wrong location than the real line.
    Voided vs non-voided copies of the same serial are both kept.
    """
    best: dict[tuple, ADRecord] = {}
    order: list[tuple] = []
    for record in records:
        key = _disposition_content_key(record)
        current = best.get(key)
        if current is None:
            best[key] = record
            order.append(key)
            continue
        current_loc = (current.source_page or 0, current.source_row or 0)
        new_loc = (record.source_page or 0, record.source_row or 0)
        if new_loc >= current_loc:
            best[key] = record
    return [best[key] for key in order]


def _firearm_tables_on_page(page) -> list:
    """Return firearm tables on a page, suppressing overlapping duplicates."""
    tables = []
    for table_obj in page.find_tables() or []:
        extracted = table_obj.extract() or []
        header_row_idx = None
        for idx, row in enumerate(extracted):
            row_text = " ".join(_clean_text(c) for c in row if c)
            if "Serial Number" in row_text:
                header_row_idx = idx
                break
        if header_row_idx is None:
            continue
        tables.append((table_obj, extracted, header_row_idx))

    if len(tables) <= 1:
        return tables

    # Prefer non-overlapping tables; if two overlap heavily, keep the larger one.
    kept = []
    for candidate in sorted(tables, key=lambda t: (-len(t[1]), t[0].bbox[1], t[0].bbox[0])):
        c_bbox = candidate[0].bbox
        overlaps = False
        for existing, _, _ in kept:
            e_bbox = existing.bbox
            x_overlap = min(c_bbox[2], e_bbox[2]) - max(c_bbox[0], e_bbox[0])
            y_overlap = min(c_bbox[3], e_bbox[3]) - max(c_bbox[1], e_bbox[1])
            if x_overlap > 20 and y_overlap > 20:
                overlaps = True
                break
        if not overlaps:
            kept.append(candidate)
    return kept


def parse_ad_book(pdf_path: str) -> list[ADRecord]:
    """
    Parse an A&D book PDF (Bravo Store Systems export) into a list of ADRecord.

    Handles multiple firearm rows per page and multiple pages per file, since
    a "week at a time" pull (30-40 records) will likely span many pages, each
    potentially with its own header block (one per E4473 transaction).
    """
    records: list[ADRecord] = []

    import hashlib
    with open(pdf_path, "rb") as f:
        digest = hashlib.sha256(f.read()).hexdigest()
    with pdfplumber.open(pdf_path) as pdf:
        for page_num, page in enumerate(pdf.pages, start=1):
            full_text = _clean_text(page.extract_text() or "")
            if not full_text:
                continue  # skip blank/non-text pages defensively

            header_info = _extract_header_info(full_text)
            voided_ranges = _get_voided_row_y_ranges(page)

            # Map each serial number's text to its on-page y-positions (in order),
            # so we can tell which physical row instance is the voided/struck one
            # when the same serial appears more than once.
            words = page.extract_words()
            serial_positions: dict = {}
            for w in words:
                serial_positions.setdefault(w["text"], []).append((w["top"], w["bottom"]))
            for k in serial_positions:
                serial_positions[k].sort(key=lambda t: t[0])

            for table_obj, table, header_row_idx in _firearm_tables_on_page(page):
                data_rows = table[header_row_idx + 1:]
                for row_idx, raw_row in enumerate(data_rows, header_row_idx + 1):
                    cells = [_clean_text(c) for c in raw_row]
                    if not any(cells):
                        continue
                    if len(cells) < 10:
                        # Defensive: pad short rows rather than crash, flag via raw_row for review
                        cells += [""] * (10 - len(cells))

                    if not cells[2]:
                        continue
                    top, bottom = table_obj.rows[row_idx].bbox[1::2]
                    is_voided = any(top < (lo+hi)/2 < bottom for lo, hi in voided_ranges)

                    record = ADRecord(
                        store_name=header_info["store_name"],
                        ffl_number=header_info["ffl_number"],
                        e4473_transaction=header_info["e4473_transaction"],
                        disposed_between_start=header_info["disposed_between_start"],
                        disposed_between_end=header_info["disposed_between_end"],
                        manufacturer=cells[0],
                        model=cells[1],
                        serial_number=cells[2],
                        firearm_type=cells[3],
                        caliber=cells[4],
                        receipt_date=cells[5],
                        receipt_source=cells[6],
                        disposition_date=cells[7],
                        disposition_name=cells[8],
                        disposition_address=cells[9],
                        source_page=page_num,
                        source_row=row_idx,
                        source_digest=digest,
                        raw_row=cells,
                        voided=is_voided,
                    )
                    records.append(record)

    return dedupe_ad_records(records)


if __name__ == "__main__":
    import sys
    import json

    path = sys.argv[1] if len(sys.argv) > 1 else "/mnt/user-data/uploads/a_d_test.pdf"
    results = parse_ad_book(path)
    print(f"Parsed {len(results)} record(s) from {path}\n")
    for r in results:
        print(json.dumps(r.__dict__, indent=2))


# FFL number pattern -- catches standard format like 9-86-013-02-8K-18413
# and common variants (no dashes, partial dashes, mixed case)
_FFL_PATTERN = re.compile(
    r"\b\d[\w]*-[\w]+-[\w]+-[\w]+-[\w]+-[\w]+\b"   # standard dashed FFL
    r"|FFL\s*#?\s*[\w\-]{6,}",                       # explicit "FFL#" prefix
    re.IGNORECASE
)


def is_dealer_disposition(record) -> bool:
    """Returns True if this A&D disposition looks like a transfer to another
    FFL dealer (rather than a retail sale to a private buyer). Checks for:
    - An FFL number pattern in the disposition name or address
    - Common dealer-transfer keywords
    """
    combined = f"{record.disposition_name or ''} {record.disposition_address or ''}".upper()
    if _FFL_PATTERN.search(combined):
        return True
    # Explicit keywords that indicate dealer transfers
    dealer_keywords = ("FFL", "FIREARMS LICENSE", "PAWNCO", "GUN SHOP", "ARMORY",
                       "SPORTING GOODS", "SHOOTING SPORTS", "FIREARMS INC", "ARMS LLC")
    return any(k in combined for k in dealer_keywords)
