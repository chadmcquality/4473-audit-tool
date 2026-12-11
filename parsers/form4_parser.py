"""
ATF Form 4 (5320.4) Parser
Parses NFA Firearm Transfer/Registration ("Form 4") PDFs -- the attachment
that should accompany any 4473 where Box 28 (NFA exempt) is checked.

Matching key to a 4473 / A&D book record: Serial Number (item 4.g).

Two known PDF text-extraction quirks this parser specifically works around
(verified against a real sample export, not guessed):

1. Item 2 (transferee's full legal name and address) is rendered as a
   "comb" style fillable field -- each character is its own separately
   positioned glyph in the PDF content stream, which makes pdfplumber's
   normal word-grouping treat every letter as its own "word" (e.g. "TYLER
   JAMES KING" extracts as a scrambled sequence of single letters
   interleaved with the address line below it). Fixed by reconstructing
   text directly from page.chars, clustered by rounded top-position into
   physical lines, with a space inserted wherever the horizontal gap
   between adjacent characters exceeds a normal-kerning threshold.

2. Item 4 (firearm description)'s "e/f/g" row (barrel length / overall
   length / serial number) reuses the SAME vertical divider x-positions as
   the "a/b/c/d" row above it, even though the column widths look
   different (item a's wide manufacturer/address cell spans down through
   both rows, with e/f/g sharing only the x-range previously used by
   b/c/d). Verified directly against the real vector divider lines
   (page.vertical_edges), not assumed from header label positions, which
   are unreliable here since label text length varies independently of
   actual cell width.
"""

import pdfplumber
import re
from dataclasses import dataclass
from collections import defaultdict


@dataclass
class Form4Record:
    source_path: str = ""
    source_filename: str = ""

    atf_control_number: str = ""

    transferee_name: str = ""
    transferee_address: str = ""
    transferee_city_state_zip: str = ""

    manufacturer: str = ""
    firearm_type: str = ""
    caliber: str = ""
    model: str = ""
    barrel_length: str = ""
    overall_length: str = ""
    serial_number: str = ""

    transferee_dob: str = ""
    transferee_state_of_birth: str = ""
    transferee_country_of_birth: str = ""

    parse_warnings: list = None

    def __post_init__(self):
        if self.parse_warnings is None:
            self.parse_warnings = []


def _clean(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "")).strip()


def _reconstruct_comb_lines(page, top_min: float, top_max: float, x_min: float,
                             space_gap_threshold: float = 2.0) -> list:
    """Reconstructs text lines from raw characters rather than pdfplumber's
    word grouping, for comb-style fillable fields where every character is
    a separately positioned glyph (see module docstring, point 1)."""
    chars = [c for c in page.chars if top_min <= c["top"] <= top_max and c["x0"] >= x_min]
    if not chars:
        return []

    lines = defaultdict(list)
    for c in chars:
        lines[round(c["top"])].append(c)

    result = []
    for top in sorted(lines.keys()):
        line_chars = sorted(lines[top], key=lambda c: c["x0"])
        text = ""
        prev_x1 = None
        for c in line_chars:
            if prev_x1 is not None and (c["x0"] - prev_x1) > space_gap_threshold:
                text += " "
            text += c["text"]
            prev_x1 = c["x1"]
        cleaned = text.strip()
        if cleaned:
            result.append(cleaned)
    return result


def _find_word(words: list, *substrings: str, after_top: float = 0):
    """Finds the first word (after a given top position) whose text
    contains ALL the given substrings (case-sensitive, since these are
    label fragments with known fixed casing on this form)."""
    for w in words:
        if w["top"] < after_top:
            continue
        if all(s in w["text"] for s in substrings):
            return w
    return None


def _column_edges_near(page, top: float, band: float = 45.0, x_min: float = None, x_max: float = None) -> list:
    """Returns sorted x-positions of vertical divider lines found within a
    band below the given top position -- ground truth for column
    boundaries (see module docstring, point 2). Using the real lines
    avoids the header-label-length trap: a long label like 'e. Barrel
    length (inches)(If any)' can span most of its cell's width, so the
    label's own x0 says nothing reliable about where the cell actually
    starts or ends.

    Lines are rounded to the nearest whole point and deduped -- PDF table
    borders are frequently drawn as 2 near-identical overlapping line
    segments (e.g. 238.8 and 239.0 for what's visually one single divider),
    which would otherwise fragment a column into multiple empty slices.
    If x_min/x_max are given (the actual span of real data words in this
    row), edges at or beyond that span are excluded -- those are the
    table's outer borders, not meaningful interior dividers, and including
    them just adds harmless-looking but index-shifting empty columns.
    """
    xs = set()
    for e in page.vertical_edges:
        if top - 2 <= e["top"] <= top + band:
            x = round(e["x0"])
            if x_min is not None and x <= x_min:
                continue
            if x_max is not None and x >= x_max:
                continue
            xs.add(x)
    return sorted(xs)


def _bucket_index(x0: float, edges: list) -> int:
    """Given a sorted list of divider x-positions, returns which column
    index a given x-position falls into (same half-open-interval logic
    used in _bucket_words_by_columns)."""
    bounds = [-1] + edges + [999999]
    for i in range(len(bounds) - 1):
        if bounds[i] <= x0 < bounds[i + 1]:
            return i
    return len(bounds) - 2


def _bucket_words_by_columns(words: list, top_min: float, top_max: float, edges: list) -> list:
    """Groups words within a y-band into columns defined by the given
    sorted divider x-positions, returns one joined string per column
    (left-to-right), using each word's left edge (x0) against
    [edge[i], edge[i+1]) -- consistent with the column-bucketing approach
    used elsewhere in this project for table-grid extraction."""
    bounds = [-1] + edges + [999999]
    columns = ["" for _ in range(len(bounds) - 1)]
    row_words = sorted(
        [w for w in words if top_min <= w["top"] <= top_max],
        key=lambda w: w["x0"]
    )
    for w in row_words:
        idx = _bucket_index(w["x0"], edges)
        columns[idx] = (columns[idx] + " " + w["text"]).strip()
    return columns


def parse_form4(pdf_path: str) -> Form4Record:
    record = Form4Record()
    record.source_path = pdf_path
    record.source_filename = pdf_path.split("/")[-1]

    with pdfplumber.open(pdf_path) as pdf:
        if not pdf.pages:
            record.parse_warnings.append("PDF has no pages.")
            return record
        page1 = pdf.pages[0]
        text1 = page1.extract_text() or ""

        # ATF Control Number (top of form, before "Prior ATF Control Number:" appears later)
        ctrl_match = re.search(r"ATF Control Number\s+(\d+)", text1)
        if ctrl_match:
            record.atf_control_number = ctrl_match.group(1)

        # ---- Item 2: transferee name + address (comb-style field) ----
        all_words1 = page1.extract_words()
        item2_header = _find_word(all_words1, "fulllegalname")
        item2_marker = _find_word(all_words1, "2.")
        if item2_header:
            x_min_item2 = (item2_marker["x0"] if item2_marker else item2_header["x0"]) + 5
            lines = _reconstruct_comb_lines(
                page1, top_min=item2_header["top"] + 5, top_max=item2_header["top"] + 45,
                x_min=x_min_item2
            )
            if len(lines) >= 1:
                record.transferee_name = lines[0]
            if len(lines) >= 2:
                record.transferee_address = lines[1]
            if len(lines) >= 3:
                record.transferee_city_state_zip = lines[2]
            if not lines:
                record.parse_warnings.append("Could not extract Item 2 (transferee name/address).")
        else:
            record.parse_warnings.append("Could not locate Item 2 header on page 1.")

        # ---- Item 4: firearm description ----
        words1 = all_words1
        a_header = _find_word(words1, "a.")
        b_header = _find_word(words1, "FirearmType")
        c_header = _find_word(words1, "Caliber")
        d_header = _find_word(words1, "d.", after_top=(b_header["top"] - 5) if b_header else 0)
        if a_header and b_header and c_header and d_header:
            row1_x_min = a_header["x0"] - 2
            row1_x_max = d_header["x0"] + 200  # generous; no column after d
            row1_edges = _column_edges_near(page1, b_header["top"] - 1, x_min=row1_x_min, x_max=row1_x_max)
            man_idx = _bucket_index(a_header["x0"], row1_edges)
            type_idx = _bucket_index(b_header["x0"], row1_edges)
            cal_idx = _bucket_index(c_header["x0"], row1_edges)
            model_idx = _bucket_index(d_header["x0"], row1_edges)
            row1_cols = _bucket_words_by_columns(words1, b_header["top"] + 12, b_header["top"] + 35, row1_edges)
            try:
                record.manufacturer = _clean(row1_cols[man_idx])
                record.firearm_type = _clean(row1_cols[type_idx])
                record.caliber = _clean(row1_cols[cal_idx])
                record.model = _clean(row1_cols[model_idx])
            except IndexError:
                record.parse_warnings.append("Item 4 a-d row column mapping failed; verify manually.")
        else:
            record.parse_warnings.append("Could not locate all of Item 4's a-d headers on page 1.")

        e_header = _find_word(words1, "Barrel")
        f_header = _find_word(words1, "Overall")
        g_header = _find_word(words1, "Serial")
        if e_header and f_header and g_header:
            row2_x_min = e_header["x0"] - 2
            row2_x_max = g_header["x0"] + 200  # generous; no column after g
            row2_edges = _column_edges_near(page1, e_header["top"] - 1, x_min=row2_x_min, x_max=row2_x_max)
            barrel_idx = _bucket_index(e_header["x0"], row2_edges)
            overall_idx = _bucket_index(f_header["x0"], row2_edges)
            serial_idx = _bucket_index(g_header["x0"], row2_edges)
            # Data row only -- stop short of the "h. Additional description"
            # line below, which would otherwise get swept into this band.
            row2_cols = _bucket_words_by_columns(words1, e_header["top"] + 8, e_header["top"] + 20, row2_edges)
            try:
                record.barrel_length = _clean(row2_cols[barrel_idx])
                record.overall_length = _clean(row2_cols[overall_idx])
                record.serial_number = _clean(row2_cols[serial_idx])
            except IndexError:
                record.parse_warnings.append("Item 4 e-g row column mapping failed; verify manually.")
        else:
            record.parse_warnings.append("Could not locate all of Item 4's e-g headers on page 1.")

        if not record.serial_number:
            record.parse_warnings.append("Serial number could not be extracted -- this record cannot be matched.")

        # ---- 17b/17c/17d: date of birth, state of birth, country of birth (page 2) ----
        if len(pdf.pages) >= 2:
            text2 = pdf.pages[1].extract_text() or ""
            dob_match = re.search(
                r"17b\. Date of birth:.*?\n\s*(\d{1,2}/\d{1,2}/\d{4})\s+(\S+)\s+(.+?)$",
                text2, re.MULTILINE
            )
            if dob_match:
                record.transferee_dob = dob_match.group(1)
                record.transferee_state_of_birth = dob_match.group(2)
                record.transferee_country_of_birth = _clean(dob_match.group(3))

    return record


if __name__ == "__main__":
    import sys
    import json
    from dataclasses import asdict

    path = sys.argv[1] if len(sys.argv) > 1 else "/mnt/user-data/uploads/PF300002356202605191202_silencer.pdf"
    result = parse_form4(path)
    print(json.dumps(asdict(result), indent=2))
