"""
A&D Book Parser
Extracts firearm transaction records from Bravo Store Systems A&D Book PDF exports.

The A&D book PDF contains one table per "Selected Firearms Involved in E4473
Transaction" block. Each row in that table is one firearm's full lifecycle
record: description, receipt info, and disposition info.

Key field for matching to a 4473: Serial Number (column 3 of the firearm
description block).
"""
from __future__ import annotations

import hashlib
import re
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class ADRecord:
    """One row from the A&D book = one firearm's full record."""

    store_name: str = ""
    store_id: str = ""
    ffl_number: str = ""
    e4473_transaction: str = ""
    disposed_between_start: str = ""
    disposed_between_end: str = ""
    manufacturer: str = ""
    model: str = ""
    serial_number: str = ""
    firearm_type: str = ""
    caliber: str = ""
    receipt_date: str = ""
    receipt_source: str = ""
    disposition_date: str = ""
    disposition_name: str = ""
    disposition_address: str = ""
    source_page: int = 0
    source_row: int = 0
    source_digest: str = ""
    raw_row: list = field(default_factory=list)
    voided: bool = False


def _clean_text(text: Optional[str]) -> str:
    """Normalize whitespace and fix known PDF font-encoding artifacts."""
    if not text:
        return ""
    text = text.replace("(cid:415)", "ti")
    text = re.sub(r"\s+", " ", text).strip()
    return text


def _extract_header_info(full_text: str) -> dict:
    """Pull store name, FFL number, E4473 transaction ID, and the literal
    'Disposed between X and Y' date range from page header text."""
    info = {
        "store_name": "",
        "ffl_number": "",
        "e4473_transaction": "",
        "disposed_between_start": "",
        "disposed_between_end": "",
    }
    first_line_match = re.search(
        r"^([A-Z0-9 ]+?)\s+ATF A & D Book", full_text, re.MULTILINE
    )
    if first_line_match:
        info["store_name"] = first_line_match.group(1).strip()
    ffl_match = re.search(r"Store FFL #\s*([\d\-A-Z]+)", full_text)
    if ffl_match:
        info["ffl_number"] = ffl_match.group(1).strip()
    txn_match = re.search(r"E4473 Transaction\s*=\s*(\S+)", full_text)
    if txn_match:
        info["e4473_transaction"] = txn_match.group(1).strip()
    disposed_match = re.search(
        r"Disposed between\s+(\d{1,2}/\d{1,2}/\d{4})\s+and\s+(\d{1,2}/\d{1,2}/\d{4})",
        full_text,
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
    words = page.extract_words() or []
    y_groups = defaultdict(list)
    for line in getattr(page, "lines", None) or []:
        if abs(line["top"] - line["bottom"]) >= 0.75:
            continue
        y_groups[round((line["top"] + line["bottom"]) / 2, 1)].append(line)

    voided_ranges = []
    for y, segments in y_groups.items():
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
        if crossed_words >= 3 and len(crossed_columns) >= 2:
            voided_ranges.append((y - 6, y + 6))
    return voided_ranges


def _row_is_voided(row_top: float, row_bottom: float, voided_ranges) -> bool:
    for v_top, v_bottom in voided_ranges:
        if v_top <= row_bottom and v_bottom >= row_top:
            return True
    return False


def _bbox_area(bbox) -> float:
    x0, top, x1, bottom = bbox
    return max(0.0, x1 - x0) * max(0.0, bottom - top)


def _bboxes_overlap(a, b, iou_threshold: float = 0.45) -> bool:
    ax0, atop, ax1, abottom = a
    bx0, btop, bx1, bbottom = b
    ix0, itop = max(ax0, bx0), max(atop, btop)
    ix1, ibottom = min(ax1, bx1), min(abottom, bbottom)
    iw, ih = max(0.0, ix1 - ix0), max(0.0, ibottom - itop)
    inter = iw * ih
    if inter <= 0:
        return False
    union = _bbox_area(a) + _bbox_area(b) - inter
    if union <= 0:
        return False
    return (inter / union) >= iou_threshold


def _table_has_serial_header(table) -> bool:
    if not table:
        return False
    for row in table:
        row_text = " ".join(_clean_text(c) for c in row)
        if "Serial Number" in row_text:
            return True
    return False


def _firearm_tables_on_page(page) -> list:
    """Return firearm tables on a page, suppressing overlapping ghost copies.

    Bravo exports can yield multiple pdfplumber table detections for the same
    physical grid. Overlapping clones produce parser "ghost" A&D rows with the
    same serial/buyer/dates but a wrong page/row. Keep the largest non-overlapping
    firearm tables only.
    """
    candidates = []
    for table_obj in page.find_tables() or []:
        try:
            table = table_obj.extract()
        except Exception:
            continue
        if not _table_has_serial_header(table):
            continue
        candidates.append(table_obj)

    candidates.sort(key=lambda t: _bbox_area(t.bbox), reverse=True)
    kept = []
    for table_obj in candidates:
        if any(_bboxes_overlap(table_obj.bbox, k.bbox) for k in kept):
            continue
        kept.append(table_obj)
    # Preserve reading order (top-to-bottom, then left-to-right)
    kept.sort(key=lambda t: (round(t.bbox[1], 1), round(t.bbox[0], 1)))
    return kept


def _ad_dedupe_key(record: ADRecord) -> tuple:
    return (
        _clean_text(record.serial_number).upper(),
        _clean_text(record.disposition_date),
        _clean_text(record.disposition_name).upper(),
        _clean_text(record.receipt_date),
        _clean_text(record.manufacturer).upper(),
        _clean_text(record.model).upper(),
        bool(record.voided),
    )


def dedupe_ad_records(records: list) -> list:
    """Collapse parser ghost clones of the same A&D firearm line.

    Keyed by serial + disposition_date + disposition_name + receipt_date +
    manufacturer + model + voided. Among clones, keep the highest
    (source_page, source_row) so the surviving row matches the live grid.
    Voided and live copies of the same serial are different keys and both kept.
    """
    if not records:
        return []
    best: dict[tuple, ADRecord] = {}
    order: list[tuple] = []
    for record in records:
        key = _ad_dedupe_key(record)
        if key not in best:
            best[key] = record
            order.append(key)
            continue
        current = best[key]
        if (record.source_page, record.source_row) > (
            current.source_page,
            current.source_row,
        ):
            best[key] = record
    return [best[k] for k in order]


def parse_ad_book(pdf_path) -> list:
    """
    Parse an A&D book PDF (Bravo Store Systems export) into a list of ADRecord.

    Handles multiple firearm rows per page and multiple pages per file, since
    a "week at a time" pull (30-40 records) will likely span many pages, each
    potentially with its own header block (one per E4473 transaction).
    """
    import pdfplumber

    records: list[ADRecord] = []
    with open(pdf_path, "rb") as f:
        digest = hashlib.sha256(f.read()).hexdigest()

    with pdfplumber.open(pdf_path) as pdf:
        for page_num, page in enumerate(pdf.pages, start=1):
            full_text = _clean_text(page.extract_text() or "")
            if not full_text:
                continue
            header_info = _extract_header_info(full_text)
            voided_ranges = _get_voided_row_y_ranges(page)

            for table_obj in _firearm_tables_on_page(page):
                table = table_obj.extract()
                if not table:
                    continue

                header_row_idx = None
                for idx, row in enumerate(table):
                    row_text = " ".join(_clean_text(c) for c in row)
                    if "Serial Number" in row_text:
                        header_row_idx = idx
                        break
                if header_row_idx is None:
                    continue

                data_rows = table[header_row_idx + 1 :]
                for row_idx, raw_row in enumerate(
                    data_rows, start=header_row_idx + 1
                ):
                    cells = [_clean_text(c) for c in raw_row]
                    if not any(cells):
                        continue
                    if len(cells) < 10:
                        cells = cells + [""] * (10 - len(cells))
                    if not cells[2]:
                        continue

                    top, bottom = table_obj.rows[row_idx].bbox[1:3]
                    is_voided = any(
                        lo <= bottom and hi >= top for lo, hi in voided_ranges
                    )
                    record = ADRecord(
                        store_name=header_info["store_name"],
                        ffl_number=header_info["ffl_number"],
                        e4473_transaction=header_info["e4473_transaction"],
                        disposed_between_start=header_info[
                            "disposed_between_start"
                        ],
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


_FFL_PATTERN = re.compile(
    r"\b\d[\w]*-[\w]+-[\w]+-[\w]+-[\w]+-[\w]+\b|FFL\s*#?\s*[\w\-]{6,}",
    re.IGNORECASE,
)


def is_dealer_disposition(record: ADRecord) -> bool:
    """Returns True if this A&D disposition looks like a transfer to another
    FFL dealer (rather than a retail sale to a private buyer). Checks for:
    - An FFL number pattern in the disposition name or address
    - Common dealer-transfer keywords
    """
    name = record.disposition_name or ""
    address = record.disposition_address or ""
    combined = f"{name} {address}".upper()
    if _FFL_PATTERN.search(combined):
        return True
    dealer_keywords = (
        "FFL",
        "FIREARMS LICENSE",
        "PAWNCO",
        "GUN SHOP",
        "ARMORY",
        "SPORTING GOODS",
        "SHOOTING SPORTS",
        "FIREARMS INC",
        "ARMS LLC",
    )
    return any(k in combined for k in dealer_keywords)


if __name__ == "__main__":
    import json
    import sys

    path = sys.argv[1] if len(sys.argv) > 1 else "/mnt/user-data/uploads/a_d_test.pdf"
    results = parse_ad_book(path)
    print(f"Parsed {len(results)} record(s) from {path}\n")
    for r in results:
        print(json.dumps(r.__dict__, indent=2))
