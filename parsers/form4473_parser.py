"""
ATF Form 4473 Parser
Extracts fields from a digitally-filled ATF Form 4473 PDF (pages 1-3 only;
pages 4-7 are static instructions and contain no transaction data).

Approach: label-anchored extraction, not fixed coordinates. We search for the
form's known label text and pull the value located immediately after/below it.
This tolerates Bravo's e4473 layout being effectively fixed while remaining
resilient to minor revisions or spacing differences.
"""

import pdfplumber
import re
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class FirearmLine:
    manufacturer: str = ""
    model: str = ""
    serial_number: str = ""
    firearm_type: str = ""
    caliber: str = ""


@dataclass
class Form4473:
    transaction_number: str = ""  # "Transferor's/Seller's Transaction Number"
    skipped_unreadable: bool = False  # True if this form has no extractable text (handwritten/scanned)
    unreadable_reason: str = ""  # "no_text" or "no_table_grid" -- see classify_unreadable_reason()
    source_filename: str = ""
    source_path: str = ""  # full path to the original PDF, used to link to it from the HTML report

    # Section A
    firearms: list = field(default_factory=list)  # list[FirearmLine]
    total_firearms: str = ""
    is_pawn_redemption: bool = False
    is_private_party_transfer: bool = False

    # Section B - buyer info
    last_name: str = ""
    first_name: str = ""
    middle_name: str = ""
    address_number_street: str = ""
    city: str = ""
    state: str = ""
    zip_code: str = ""
    county: str = ""

    place_of_birth_city_state: str = ""
    place_of_birth_foreign_country: str = ""
    birth_date: str = ""  # Box 15, MM/DD/YYYY

    ssn: str = ""
    upin: str = ""

    citizenship_usa: bool = False
    citizenship_other_country: str = ""
    alien_number: str = ""  # Box 20

    middle_name_is_initial_only: bool = False  # detect trailing "IO"

    # Section B signature/cert
    box23_certification_date: str = ""

    # Section C
    category_handgun: bool = False
    category_long_gun: bool = False
    category_other: bool = False

    box26a_id_type: str = ""
    box26a_id_number: str = ""
    box26a_id_expiration: str = ""
    box26b_supplemental: str = ""  # Box 26.b supplemental ID/address documentation text

    # Firearm category (box 24) -- already have category_handgun/long_gun/other above
    # but we need the actual firearm TYPE strings from Section A for the handgun-state check

    box27a_date_transmitted: str = ""
    box27b_ntn: str = ""
    box27c_response: str = ""  # Proceed / Denied / Cancelled / Delayed

    box27d_used: bool = False
    box27d_response: str = ""
    box27d_response_date: str = ""
    # BSCA under-21 additional delay (Box 27.d)
    box27d_under21_delay_notice: bool = False
    box27d_under21_notice_date: str = ""  # date notice received
    box27d_under21_may_transfer_date: str = ""  # optional date on form
    box27d_under21_no_response_10_days: bool = False

    # Section B certification questions 21.a–21.n → {"21a": "Yes"|"No"|""}
    question_answers: dict = field(default_factory=dict)

    box28_nfa_exempt: bool = False

    box29_permit_exempt: bool = False
    box29_permit_type: str = ""
    box29_permit_number: str = ""
    box29_permit_expiration: str = ""

    # Section D
    box30_signature_present: bool = False
    box31_recertification_date: str = ""

    # Section E
    box32_transferor_name: str = ""
    box33_ffl_number: str = ""
    box34_seller_name: str = ""
    box36_date_transferred: str = ""

    nontransfer_watermark: bool = False
    source_pages: list = field(default_factory=list)
    raw_text_by_page: dict = field(default_factory=dict)


def _clean(text: Optional[str]) -> str:
    if not text:
        return ""
    text = text.replace("(cid:415)", "ti")
    text = re.sub(r"[ \t]+", " ", text)
    return text.strip()


# Spelled Box 6 counts used by Bravo e4473 (including multi-gun / continuation).
_BOX6_NUMBER_WORDS = (
    "ZERO|ONE|TWO|THREE|FOUR|FIVE|SIX|SEVEN|EIGHT|NINE|TEN|"
    "ELEVEN|TWELVE|THIRTEEN|FOURTEEN|FIFTEEN|SIXTEEN|SEVENTEEN|EIGHTEEN|NINETEEN|"
    "TWENTY(?:[- ]?(?:ONE|TWO|THREE|FOUR|FIVE|SIX|SEVEN|EIGHT|NINE))?|"
    "THIRTY(?:[- ]?(?:ONE|TWO|THREE|FOUR|FIVE|SIX|SEVEN|EIGHT|NINE))?|"
    "FORTY(?:[- ]?(?:ONE|TWO|THREE|FOUR|FIVE|SIX|SEVEN|EIGHT|NINE))?"
)

_BOX6_WORD_TO_INT = {
    "ZERO": 0, "ONE": 1, "TWO": 2, "THREE": 3, "FOUR": 4, "FIVE": 5,
    "SIX": 6, "SEVEN": 7, "EIGHT": 8, "NINE": 9, "TEN": 10,
    "ELEVEN": 11, "TWELVE": 12, "THIRTEEN": 13, "FOURTEEN": 14, "FIFTEEN": 15,
    "SIXTEEN": 16, "SEVENTEEN": 17, "EIGHTEEN": 18, "NINETEEN": 19,
    "TWENTY": 20, "THIRTY": 30, "FORTY": 40,
}


def box6_word_to_int(value: str) -> Optional[int]:
    """Convert a Bravo spelled Box 6 value (e.g. THIRTY, TWENTY ONE) to int."""
    parts = re.findall(r"[A-Z]+", (value or "").upper())
    if not parts:
        return None
    if len(parts) == 1:
        return _BOX6_WORD_TO_INT.get(parts[0])
    if len(parts) == 2 and parts[0] in ("TWENTY", "THIRTY", "FORTY"):
        tens = _BOX6_WORD_TO_INT.get(parts[0])
        ones = _BOX6_WORD_TO_INT.get(parts[1])
        if tens is not None and ones is not None and 1 <= ones <= 9:
            return tens + ones
    return None


def _find_after_label(text: str, label_pattern: str, stop_pattern: str = r"\n|$") -> str:
    """Find text immediately following a label, up to a stop pattern."""
    match = re.search(label_pattern + r"\s*(.*?)" + stop_pattern, text, re.IGNORECASE | re.DOTALL)
    return _clean(match.group(1)) if match else ""


def classify_unreadable_reason(pdf_path: str) -> str:
    """
    For a PDF that already failed is_text_extractable(), figures out *why*
    for a clearer report message: a truly blank/handwritten scan (no text
    layer at all) is a different situation from a page that has a
    substantial but unreliable text layer with no real table grid behind
    it (e.g. an old scan that got OCR'd and given a flattened text layer
    by whatever scanner/printer produced it -- looks fine on screen, but
    the embedded text can be garbled and there's no vector-drawn table for
    Section A extraction to anchor on).
    """
    with pdfplumber.open(pdf_path) as pdf:
        for page in pdf.pages[:3]:
            text = page.extract_text()
            if text and len(text.strip()) > 100:
                return "no_table_grid"
    return "no_text"


def is_text_extractable(pdf_path_or_page) -> bool:
    """
    Quick check: does this PDF have real extractable text?
    Accepts EITHER a file path string OR a pdfplumber Page object.

    A character count alone isn't enough — some scanned forms have an OCR
    text layer. We require both substantial text AND at least one detectable
    table grid (which genuine Bravo digital exports always have on page 1).
    """
    try:
        if isinstance(pdf_path_or_page, str) or hasattr(pdf_path_or_page, '__fspath__'):
            # File path — open and check first 3 pages
            with pdfplumber.open(str(pdf_path_or_page)) as pdf:
                pages_to_check = pdf.pages[:3]
                for page in pages_to_check:
                    text = page.extract_text()
                    if text and len(text.strip()) > 100 and page.find_tables():
                        return True
            return False
        else:
            # Already a pdfplumber Page object
            text = pdf_path_or_page.extract_text()
            return bool(text and len(text.strip()) > 100 and
                        pdf_path_or_page.find_tables())
    except Exception:
        return False


def _get_column_x_bounds(page) -> dict:
    """
    Get the real column x-boundaries from the firearm table's own cell grid
    (not from header label text position, since data is left-aligned within
    a cell and can start well before where the header label's text begins).
    """
    bounds = {}
    for t in page.find_tables():
        try:
            first_row_text = t.extract()[0]
        except (IndexError, TypeError):
            continue
        if not any(c and "Serial Number" in c for c in first_row_text if c):
            continue
        header_cells = t.rows[0].cells
        col_names = ["manufacturer", "model", "serial", "type", "caliber"]
        for name, cell in zip(col_names, header_cells):
            if cell:
                bounds[name] = {"x0": cell[0], "x1": cell[2]}
        break
    return bounds


def _extract_cell_by_position(page, column_bounds: dict, column: str, anchor_top: float,
                               window: float = 11.0, above: float = 4.0,
                               row_top=None, row_bottom=None) -> str:
    """
    Collect all words belonging to one column within a vertical window
    around a known anchor row position, using the column's real cell grid
    boundaries (x0/x1) rather than text order. This correctly reconstructs
    multi-line wrapped cell text (e.g. caliber wrapping to 2 lines) even
    when pdfplumber's linear text order places the wrapped line before or
    after the rest of the row.

    `window` controls how many points BELOW anchor_top are included.
    `above` controls how many points ABOVE anchor_top are included (kept
    small to exclude header label rows that sit just above the data row).
    """
    if column not in column_bounds:
        return ""
    x_min = column_bounds[column]["x0"]
    x_max = column_bounds[column]["x1"]

    words = page.extract_words()
    matched = []
    for w in words:
        if row_top is not None and row_bottom is not None:
            # Prefer the actual table row, not a guessed window around a
            # repeated type (PISTOL, RIFLE, etc.). The center of each word
            # must be inside this row, even when its text wraps.
            midpoint = (w["top"] + w["bottom"]) / 2
            if midpoint < row_top or midpoint >= row_bottom:
                continue
        else:
            if w["top"] < anchor_top - above:
                continue
            if w["top"] > anchor_top + window:
                continue
        word_center = (w["x0"] + w["x1"]) / 2
        if word_center < x_min or word_center >= x_max:
            continue
        matched.append(w)
    matched.sort(key=lambda w: (round(w["top"]), w["x0"]))
    return _clean(" ".join(w["text"] for w in matched))


def parse_4473(pdf_path: str) -> Form4473:
    """
    Parse an ATF Form 4473 PDF into a Form4473 object.

    Pages 1-3 hold all transaction data. Pages 4-7 are static notices/
    instructions and are ignored. If the transaction involved more than 3
    firearms, Page 8 is a Continuation Sheet (ATF Form 5300.9A) with
    additional firearm lines using the same 5-column layout -- this is
    auto-detected and merged into `firearms` if the PDF has 8+ pages.
    """
    form = Form4473()
    form.source_filename = pdf_path.split("/")[-1]
    form.source_path = pdf_path

    if not is_text_extractable(pdf_path):
        form.skipped_unreadable = True
        form.unreadable_reason = classify_unreadable_reason(pdf_path)
        return form

    with pdfplumber.open(pdf_path) as pdf:
        total_pages = len(pdf.pages)
        pages_to_process = pdf.pages[:3]  # only pages 1-3 ever have core data

        for page_num, page in enumerate(pages_to_process, start=1):
            red = [c for c in page.chars if c.get("non_stroking_color") == (1.0, 0.0, 0.0)]
            red_blob = "".join(c["text"] for c in red).upper().replace(" ", "")
            if len(red) >= 20 and "INCOMPLETE" in red_blob:
                form.nontransfer_watermark = True
                page = page.filter(lambda o: not (o.get("object_type") == "char" and o.get("non_stroking_color") == (1.0, 0.0, 0.0)))
            text = _clean(page.extract_text() or "")
            # Also catch diagonal cancelled overlays that survive as ordinary text
            # (scans/OCR or non-pure-red stamps), not only the Bravo red watermark.
            compact = re.sub(r"[^A-Z]", "", text.upper())
            if (
                "INCOMPLETE" in compact
                or "NOTTRANSFERRED" in compact
                or "TRANSACTIONCANCELLED" in compact
                or "TRANSACTIONCANCELED" in compact
            ):
                form.nontransfer_watermark = True
            form.raw_text_by_page[page_num] = text
            form.source_pages.append(page_num)

            if page_num == 1:
                _parse_page1(page, text, form)
            elif page_num == 2:
                _parse_page2(page, text, form)
            elif page_num == 3:
                _parse_page3(page, text, form)

        # Page 8+ (index 7+) = ATF 5300.9A continuation sheet(s) for 4+ firearms.
        # Large transfers can append multiple continuation pages (e.g. 30 firearms).
        for cont_index in range(7, total_pages):
            extra_firearms = parse_continuation_sheet(pdf_path, cont_index)
            if not extra_firearms:
                continue
            form.firearms.extend(extra_firearms)
            form.source_pages.append(cont_index + 1)

    # De-dupe identical serial rows (ghost/repeated table extraction) while
    # preserving first-seen order. Distinct serials are kept.
    seen_serials = set()
    deduped = []
    for fl in form.firearms:
        key = re.sub(r"\s+", "", (fl.serial_number or "")).upper()
        if not key or key in seen_serials:
            continue
        seen_serials.add(key)
        deduped.append(fl)
    form.firearms = deduped

    # Post-process: middle name "IO" detection
    if re.search(r'"?\bIO\b"?', form.middle_name, re.IGNORECASE):
        form.middle_name_is_initial_only = True

    return form


def _parse_page1(page, text: str, form: Form4473):
    # Detect Spanish form — "Sección A" is the Spanish section header
    is_spanish = ("Secci" in text and "Número de serie" in text) or \
                 "Sección A" in text

    # Transaction number: e.g. "PF300009573" -- 2-4 uppercase letters + 6+ digits
    txn_match = re.search(r"\b([A-Z]{2,4}\d{6,})\b", text[:1200])
    if txn_match:
        form.transaction_number = txn_match.group(1)

    # Firearm table: use extract_tables() for Model/Serial/Type (reliable),
    # then pull Manufacturer and Caliber from the raw text line since pdfplumber's
    # table grid doesn't capture those two columns on this layout.
    column_bounds = _get_column_x_bounds(page)
    words = page.extract_words()
    type_word_positions: dict = {}
    for w in words:
        type_word_positions.setdefault(w["text"], []).append(w["top"])
    for k in type_word_positions:
        type_word_positions[k].sort()

    # Both English and Spanish serial number header labels
    _SERIAL_HEADERS = ("Serial Number", "Número de serie", "Numero de serie")

    tables = page.extract_tables()
    table_objects = page.find_tables()
    for table in tables:
        header_text = " ".join(_clean(c) for row in table[:1] for c in row if c)
        if not any(h in header_text for h in _SERIAL_HEADERS):
            continue
        # Align text with its own geometric row, never a different firearm
        # that happens to share the same type. Some PDF templates omit the
        # outer manufacturer/caliber cell borders; those columns are still
        # bounded horizontally by the header grid.
        matched_table = next((t for t in table_objects
                              if t.extract() == table), None)
        for row_idx, row in enumerate(table[1:4], start=1):
            cells = [_clean(c) for c in row]
            serial = cells[2] if len(cells) > 2 else ""
            model = cells[1] if len(cells) > 1 else ""
            ftype = cells[3] if len(cells) > 3 else ""
            if not serial:
                continue

            # Anchor row position using the Type word's vertical position.
            # Falls back to the first word of ftype (for multi-word types
            # like "SHORT BARRELED\nSHOTGUN" which are never a single key
            # in type_word_positions) and then to the serial number's word
            # position (always reliable -- serial is extracted by the table
            # parser and always sits on the same row as manufacturer/caliber).
            anchor_top = None
            if ftype and ftype in type_word_positions and type_word_positions[ftype]:
                anchor_top = type_word_positions[ftype].pop(0)

            if anchor_top is None and ftype:
                first_word = ftype.split()[0] if ftype.split() else ftype
                if first_word in type_word_positions and type_word_positions[first_word]:
                    anchor_top = type_word_positions[first_word][0]

            if anchor_top is None and serial:
                serial_words = [w for w in words if w["text"] == serial]
                if serial_words:
                    anchor_top = serial_words[0]["top"]

            row_top = row_bottom = None
            if matched_table is not None and row_idx < len(matched_table.rows):
                geometric_row = matched_table.rows[row_idx]
                valid_cells = [c for c in geometric_row.cells if c]
                if valid_cells:
                    row_top = min(c[1] for c in valid_cells)
                    row_bottom = max(c[3] for c in valid_cells)
            if anchor_top is not None:
                manufacturer = _extract_cell_by_position(
                    page, column_bounds, "manufacturer", anchor_top,
                    row_top=row_top, row_bottom=row_bottom)
                manufacturer = re.sub(r"\b\d{1,2}\.\s*", "", manufacturer).strip()
                caliber = _extract_cell_by_position(
                    page, column_bounds, "caliber", anchor_top,
                    row_top=row_top, row_bottom=row_bottom)
            else:
                manufacturer, caliber = "", ""

            # Fallback: when column bounds are empty (Spanish/non-standard layout),
            # the full row lands on one text line:
            #   "1. Q HONEY BADGER AK4010 PISTOL 300 BLK"
            # Use serial, model, and type as anchors to extract the flanking fields.
            if (not manufacturer or not caliber) and serial and model and ftype:
                row_match = re.search(
                    r"\d+\.\s+(.+?)\s+" +
                    re.escape(model) + r"\s+" +
                    re.escape(serial) + r"\s+" +
                    re.escape(ftype) + r"\s+([^\n]+)",
                    text, re.IGNORECASE
                )
                if row_match:
                    if not manufacturer:
                        manufacturer = _clean(row_match.group(1))
                    if not caliber:
                        caliber = _clean(row_match.group(2))


            form.firearms.append(FirearmLine(
                manufacturer=manufacturer, model=model, serial_number=serial,
                firearm_type=ftype, caliber=caliber,
            ))
        break

    # Bravo auto-fills Box 6 as a spelled number immediately before "8. Check".
    # Large multi-gun transfers use ELEVEN..THIRTY(+); older regex stopped at TEN
    # and left total_firearms blank on those forms.
    total_match = re.search(
        r"\b(" + _BOX6_NUMBER_WORDS + r")\b\s+8\.", text, re.IGNORECASE
    )
    if total_match:
        form.total_firearms = re.sub(r"[- ]+", " ", total_match.group(1)).strip().upper()

    # Box 7 pawn redemption detection.
    # In Bravo's e4473 PDF layout, Box 6 (total firearms count) and Box 7
    # (pawn redemption check) run together in the text. The layout is:
    #   "7. Check if any part of this transaction is a pawn redemption."
    #   "[X]"                        <- only present when box IS checked
    #   "Record Line Number(s) From Question 1:"
    #   "[1]"                        <- line number only present when checked
    #   "ONE 8. Check if..."
    #
    # We use three independent signals -- any one is enough:
    #   1. An 'X' appears on its own line between "pawn redemption" and the
    #      Record Line Number header.
    #   2. A digit (line number) appears after "Record Line Number(s)" but
    #      BEFORE "8. Check if".
    #   3. An 'X' appears anywhere in the narrow text block between Box 7
    #      and Box 8 labels.

    # Signal 1: X on own line right after the pawn redemption label
    _pawn_sig1 = re.search(
        r"pawn redemption[.\s]*\n\s*X\b",
        text, re.IGNORECASE
    )
    # Signal 2: line number recorded in the Record Line Number field
    _pawn_sig2 = re.search(
        r"Record Line Number\(s\).*?From Question 1:?\s*\n\s*\d",
        text, re.IGNORECASE | re.DOTALL
    )
    # Signal 3: X anywhere inside the Box-7-to-Box-8 text block
    _box7_to_8 = re.search(
        r"7\.\s*Check if any part of this transaction is a pawn redemption\.(.*?)"
        r"8\.\s*Check if any part",
        text, re.DOTALL | re.IGNORECASE
    )
    _pawn_sig3 = bool(_box7_to_8 and re.search(r"\bX\b", _box7_to_8.group(1)))

    form.is_pawn_redemption = bool(_pawn_sig1 or _pawn_sig2 or _pawn_sig3)
    private_party_match = re.search(r"ONE\s+8\. Check if any part.*?private party transfer\.\s*(X)?", text, re.DOTALL)
    form.is_private_party_transfer = False  # Bravo layout places no checkbox marker text we can reliably detect yet; default unchecked unless explicitly confirmed

    # Buyer name -- single line directly after the Last/First/Middle Name header.
    # Very long legal names may put many tokens on one line; keep the full line
    # text for matching even when Last/First/Middle segmentation is imperfect.
    name_match = re.search(
        r"Last Name \(including suffix.*?First Name\s+Middle Name\s*\n([^\n]+)",
        text, re.DOTALL
    )
    if not name_match and is_spanish:
        # Spanish: "Apellido ... Nombre Segundo nombre\nLAST FIRST MIDDLE"
        name_match = re.search(
            r"Apellido\s*\(Incluyendo sufijo.*?Nombre\s+Segundo nombre\s*\n([^\n]+)",
            text, re.DOTALL | re.IGNORECASE
        )
    if name_match:
        name_line = _clean(name_match.group(1))
        # Stop if the next section label leaked onto the same extraction line.
        name_line = re.split(
            r"\s+10\.\s+Current State of Residence|\s+Current State of Residence|"
            r"\s+10\.\s+Estado Actual de Residencia|\s+Estado Actual de Residencia",
            name_line, maxsplit=1
        )[0].strip()
        parts = name_line.split()
        if len(parts) >= 3:
            form.last_name = parts[0]
            form.first_name = parts[1]
            form.middle_name = " ".join(parts[2:])
        elif len(parts) == 2:
            form.last_name = parts[0]
            form.first_name = parts[1]
            form.middle_name = ""
        elif len(parts) == 1:
            form.last_name = parts[0]

    # Box 10 address: Bravo may put the checkbox X BEFORE Unknown, rather
    # than before Yes. Anchor to the Box 10 header and the following Box 11
    # label; never depend on the checked city-limits option to find the state.
    # This avoids a false blank-residency warning for otherwise valid forms.
    address_section = re.search(
        r"10\. Current State of Residence and Address.*?"
        r"Number and Street Address\s+City\s+Reside in City Limits\?\s+"
        r"State\s+ZIP Code\s+County/Parish/Borough\s*\n"
        r"([^\n]+)", text, re.IGNORECASE | re.DOTALL
    )
    if not address_section and is_spanish:
        # Spanish Bravo inserts short legend/fragment lines between the Box 10
        # column headers and the real address data. Pick the first line that
        # contains State + ZIP (and usually a street number), stopping at Box 11.
        box10 = re.search(
            r"10\.\s*Estado Actual de Residencia y Direcci[oó]n([\s\S]*?)(?=\n\s*11\.|\n\s*Lugar de nacimiento)",
            text, re.IGNORECASE,
        )
        if box10:
            chosen = ""
            for line in box10.group(1).splitlines():
                s = line.strip()
                if not s:
                    continue
                if not re.search(r"\b[A-Z]{2}\s+\d{5}(?:-\d{4})?\b", s):
                    continue
                # Prefer lines that look like street data (leading number).
                if re.match(r"\d+\s+\S+", s) or " X " in f" {s} ":
                    chosen = s
                    break
                if not chosen:
                    chosen = s
            if chosen:
                class _Addr:
                    def group(self, _n):
                        return chosen
                address_section = _Addr()
    if address_section:
        address_line = address_section.group(1).strip()
        # Drop leaked checkbox legend fragments that sometimes appear alone.
        if re.fullmatch(r"(?:X\s+)?(?:Yes|No|Unknown|S[ií]|Desconocido)(?:\s+(?:X\s+)?(?:Yes|No|Unknown|S[ií]|Desconocido))*",
                        address_line, re.IGNORECASE):
            address_line = ""
        addr_match = re.fullmatch(
            r"(?P<street_city>.+?)\s+"
            r"(?:(?:X\s+)?(?:Yes|S[ií])\s+(?:X\s+)?No\s+(?:X\s+)?(?:Unknown|Desconocido))\s+"
            r"(?P<state>[A-Z]{2})\s+(?P<zip>\d{5}(?:-\d{4})?)\s+"
            r"(?P<county>[A-Z][A-Z .'-]*)", address_line, re.IGNORECASE
        ) if address_line else None
        if not addr_match and address_line:
            # Spanish exports often omit ZIP header text and only mark one
            # city-limits option with X, e.g. "... CITY X AZ 85140 COUNTY".
            addr_match = re.fullmatch(
                r"(?P<street_city>.+?)\s+"
                r"(?:X\s+)?(?:Yes|No|Unknown|S[ií]|Desconocido)?\s*"
                r"(?P<state>[A-Z]{2})\s+(?P<zip>\d{5}(?:-\d{4})?)\s+"
                r"(?P<county>[A-Z][A-Z .'-]*)",
                address_line, re.IGNORECASE,
            )
        if addr_match:
            street_and_city = addr_match.group('street_city').strip()
            # Strip trailing Yes/No/Unknown/Sí leftovers from street_city.
            street_and_city = re.sub(
                r"\s+(?:X\s+)?(?:Yes|No|Unknown|S[ií]|Desconocido)(?:\s+(?:X\s+)?(?:Yes|No|Unknown|S[ií]|Desconocido))*\s*$",
                "", street_and_city, flags=re.IGNORECASE
            ).strip()
            form.state = addr_match.group('state').upper()
            form.zip_code = addr_match.group('zip')
            form.county = _clean(addr_match.group('county'))
            multiword_cities = ["SAN TAN VALLEY", "QUEEN CREEK", "CAVE CREEK", "SIERRA VISTA",
                                "APACHE JUNCTION", "FOUNTAIN HILLS", "PARADISE VALLEY", "SUN CITY WEST",
                                "SUN CITY", "LITCHFIELD PARK", "EL MIRAGE", "NEW RIVER", "RIO VERDE"]
            city_found = next((city for city in multiword_cities
                               if street_and_city.upper().endswith(' ' + city)), None)
            if city_found:
                form.address_number_street = street_and_city[:-len(city_found)].strip()
                form.city = city_found
            else:
                parts = street_and_city.rsplit(' ', 1)
                if len(parts) == 2:
                    form.address_number_street, form.city = parts

    # Place of birth + height/weight/DOB merged on one data line, e.g.
    # "PHOENIX, AZ In. 10 140 6 25 2002"
    pob_match = re.search(
        r"^([A-Za-z .]+,\s*[A-Z]{2})\s+In\.\s+\d+\s+\d+\s+(\d{1,2})\s+(\d{1,2})\s+(\d{4})\s*$",
        text, re.MULTILINE
    )
    if not pob_match and is_spanish:
        # Spanish uses "Pies" (often glued to the height digit: "Pies5") and may
        # interleave sex/weight tokens before Month Day Year.
        pob_match = re.search(
            r"^([A-Za-z .]+,\s*[A-Z]{2})\s+(?:\S+\s+){1,8}(\d{1,2})\s+(\d{1,2})\s+(19\d{2}|20\d{2})\s*$",
            text, re.MULTILINE,
        )
    if pob_match:
        form.place_of_birth_city_state = _clean(pob_match.group(1))
        form.birth_date = f"{pob_match.group(2)}/{pob_match.group(3)}/{pob_match.group(4)}"
    else:
        foreign_pob_match = re.search(
            r"^([A-Za-z ]+)\s+In\.\s+\d+\s+\d+\s+(\d{1,2})\s+(\d{1,2})\s+(\d{4})\s*$",
            text, re.MULTILINE
        )
        if not foreign_pob_match and is_spanish:
            foreign_pob_match = re.search(
                r"^([A-Za-z ]+)\s+Pies\s*\d*\s+.*?(\d{1,2})\s+(\d{1,2})\s+(\d{4})\s*$",
                text, re.MULTILINE | re.IGNORECASE,
            )
        if foreign_pob_match:
            form.place_of_birth_foreign_country = _clean(foreign_pob_match.group(1))
            form.birth_date = f"{foreign_pob_match.group(2)}/{foreign_pob_match.group(3)}/{foreign_pob_match.group(4)}"

    # SSN / UPIN -- may appear on their own line, or both on the same line
    # if the buyer/store recorded both (e.g. "526-99-9479 V0015VFW").
    ssn_block_match = re.search(
        r"Database Identification \(AMD ID\) \(if applicable\)\s*\n(.*?)\n(?:18\.|$)",
        text, re.DOTALL
    )
    if not ssn_block_match and is_spanish:
        # Spanish Box 16/17 block before ethnicity 18.a
        ssn_block_match = re.search(
            r"(?:AMD ID|Identificaci[oó]n de la base de datos)[^\n]*\n(.*?)\n(?:18\.|$)",
            text, re.DOTALL | re.IGNORECASE,
        )
    if ssn_block_match:
        block_text = ssn_block_match.group(1).strip()
        ssn_pattern_match = re.search(r"\d{3}-?\d{2}-?\d{4}", block_text)
        if ssn_pattern_match:
            form.ssn = ssn_pattern_match.group(0)
            remainder = (block_text[:ssn_pattern_match.start()] + block_text[ssn_pattern_match.end():]).strip()
            remainder = re.sub(r"\s+", " ", remainder).strip()
            if remainder:
                form.upin = remainder
        elif block_text:
            form.upin = re.sub(r"\s+", " ", block_text).strip()

    if re.search(r"X\s*United States of America", text):
        form.citizenship_usa = True
    elif is_spanish and re.search(
        r"X\s*Estados Unidos de Am[eé]rica|X\s*EE\.\s*UU\.", text, re.IGNORECASE
    ):
        form.citizenship_usa = True

    other_country_match = re.search(
        r"Other Country/Countries \(Specify\):\s*(\S.*?)(?=\n\d+\.|\n$)", text
    )
    if not other_country_match and is_spanish:
        other_country_match = re.search(
            r"Otros Pa[ií]s/Pa[ií]ses \(Especifique\):\s*(\S.*?)(?=\n\d+\.|\n$)",
            text, re.IGNORECASE,
        )
    if other_country_match:
        candidate = _clean(other_country_match.group(1))
        if candidate and not candidate.startswith("20."):
            form.citizenship_other_country = candidate

    alien_match = re.search(
        r"\(AR#, USCIS#, or I94#\):\s*(\S.*?)\n", text
    )
    if not alien_match and is_spanish:
        alien_match = re.search(
            r"\(AR#, #?USCIS, o I94#\):\s*(\S.*?)\n", text, re.IGNORECASE
        )
    if alien_match:
        candidate = _clean(alien_match.group(1))
        if candidate and not candidate.startswith("21."):
            form.alien_number = candidate


def _extract_mdy_near_label(text: str, label_regex: str, stop_regex: str) -> str:
    """Extract M D YYYY after a label, tolerant of Bravo layout and watermark crumbs.

    Box 22 and Box 23 often share one text line. Watermark letters can stick to
    'Month' (e.g. 'AMonth Day Year'). Date digits may sit on one line or wrap.
    """
    section = re.search(label_regex + r"([\s\S]*?)(?=" + stop_regex + r")", text, re.IGNORECASE)
    if not section:
        return ""
    block = section.group(1)
    # Strip watermark letter(s) stuck to Month/Mes heading.
    block = re.sub(r"(?i)[A-Z]{0,3}Month\s+Day\s+Year", "Month Day Year", block)
    block = re.sub(r"(?i)[A-Z]{0,3}Mes\s+D[ií]a\s+A[nñ]o", "Mes Dia Ano", block)
    # Drop lone single-letter watermark lines.
    lines = []
    for line in block.splitlines():
        s = line.strip()
        if not s:
            continue
        if re.fullmatch(r"[A-Za-z]", s):
            continue
        lines.append(s)
    candidates = list(lines[:6])
    candidates += [" ".join(lines[i:i + 3]) for i in range(min(4, max(0, len(lines) - 2)))]
    for line in candidates:
        # Ignore the heading itself if it still appears.
        if re.search(r"(?i)month\s+day\s+year|mes\s+d", line) and not re.search(r"\d", line):
            continue
        m = re.search(r"(?<!\d)(\d{1,2})\s+(\d{1,2})\s+(20\d{2})(?!\d)", line)
        if not m:
            m = re.search(r"(?<!\d)(\d{1,2})/(\d{1,2})/(20\d{2})(?!\d)", line)
        if not m:
            continue
        try:
            from datetime import date as _date
            _date(int(m.group(3)), int(m.group(1)), int(m.group(2)))
            return f"{int(m.group(1))}/{int(m.group(2))}/{m.group(3)}"
        except ValueError:
            continue
    return ""


def normalize_id_type_text(value: str) -> str:
    """Repair Bravo letter-spacing / mid-word wraps in Box 26.a ID type text.

    Examples: 'AZ D N L' -> 'AZ DL'; 'AZ STATE IS N SUED ID' -> 'AZ STATE ISSUED ID';
    'US PASSP N ORT' -> 'US PASSPORT'. Also accepts common spelling variants.
    """
    if not value:
        return ""
    s = _clean(value).upper()
    s = s.replace("'", "")
    # Mid-word ' N ' insertion from PDF/watermark artifacts.
    prev = None
    while prev != s:
        prev = s
        s = re.sub(r"\b([A-Z]{2,})\s+N\s+([A-Z]{2,})\b", r"\1\2", s)
        s = re.sub(r"\b([A-Z])\s+N\s+([A-Z])\b", r"\1\2", s)
    # Collapse runs of single-letter tokens: D L -> DL, A Z -> AZ
    tokens = s.split()
    out = []
    buf = []
    for tok in tokens:
        if len(tok) == 1 and tok.isalpha():
            buf.append(tok)
            continue
        if buf:
            out.append("".join(buf))
            buf = []
        out.append(tok)
    if buf:
        out.append("".join(buf))
    s = " ".join(out)
    s = re.sub(r"\s+", " ", s).strip()
    # Common Bravo / spelling variants -> canonical phrases used in rules_config.
    replacements = [
        (r"\bDRIVERS?\s+LICEN[CS]E\b", "DRIVER LICENSE"),
        (r"\bDRIVER'?S\s+LICEN[CS]E\b", "DRIVER LICENSE"),
        (r"\bLICEN[CS]E\b", "LICENSE"),
        (r"\bARIZ\b", "ARIZONA"),
        (r"\bAZDNL\b", "AZ DL"),
        (r"\bAZDL\b", "AZ DL"),
        (r"\bAZ\s+DNL\b", "AZ DL"),
        (r"\bAZ\s+DLDL\b", "AZ DL"),
        (r"\bSTATE\s+ISSUED\s+I\s*D\b", "STATE ISSUED ID"),
        (r"\bUS\s*A?\s*PASSPORT\b", "USA PASSPORT"),
        (r"\bUSPASSPORT\b", "USA PASSPORT"),
    ]
    for pat, repl in replacements:
        s = re.sub(pat, repl, s)
    return re.sub(r"\s+", " ", s).strip()


def _parse_certification_questions(text: str, form: Form4473) -> None:
    """Best-effort Yes/No extraction for questions 21.a–21.n (English/Spanish)."""
    answers = {}
    # Bravo e4473 often prints: "21.a. ...\nX Yes   No" or "Yes  X No"
    for letter in list("abcdefghijklmn"):
        key = f"21{letter}"
        # Slice from this question to the next question / Box 22 / Section C
        nxt = letter.encode()[0] + 1
        next_letter = chr(nxt) if nxt <= ord("n") else None
        if next_letter:
            boundary = rf"(?=21\.{next_letter}\.|22\.|Section C|Secci[oó]n C|$)"
        else:
            boundary = rf"(?=22\.|Section C|Secci[oó]n C|$)"
        block_m = re.search(
            rf"21\.{letter}\.[\s\S]{{0,500}}?{boundary}",
            text,
            re.IGNORECASE,
        )
        if not block_m:
            continue
        block = block_m.group(0)
        if re.search(r"X\s*Yes|X\s*S[ií]\b", block, re.IGNORECASE):
            answers[key] = "Yes"
        elif re.search(r"X\s*No|X\s*No\b", block, re.IGNORECASE):
            answers[key] = "No"
        elif re.search(r"\bYes\s+X\b|\bS[ií]\s+X\b", block, re.IGNORECASE):
            answers[key] = "Yes"
        elif re.search(r"\bNo\s+X\b", block, re.IGNORECASE):
            answers[key] = "No"
    form.question_answers = answers


def _parse_page2(page, text: str, form: Form4473):
    is_spanish = "Secci" in text and ("Fecha de certificación" in text or "27.a. Incluya" in text)

    _parse_certification_questions(text, form)

    # Box 23 certification date — layout-tolerant (shared line with Box 22, etc.)
    form.box23_certification_date = _extract_mdy_near_label(
        text,
        r"23\.\s*Certification Date",
        r"\n\s*Section C\b|\n\s*24\.",
    )
    if not form.box23_certification_date and is_spanish:
        form.box23_certification_date = _extract_mdy_near_label(
            text,
            r"23\.\s*Fecha de certificaci[oó]n",
            r"\n\s*Secci[oó]n C\b|\n\s*24\.",
        )
    if not form.box23_certification_date:
        # Last-resort legacy pattern (still used by some exports).
        cert_match = re.search(
            r"23\. Certification Date\s*\nMonth\s+Day\s+Year\s*\n(\d{1,2})\s+(\d{1,2})\s+(\d{4})",
            text,
        )
        if cert_match:
            m, d, y = cert_match.groups()
            form.box23_certification_date = f"{int(m)}/{int(d)}/{y}"

    # Category (box 24)
    cat_match = re.search(r"24\. Category.*?\n(.*?Handgun.*?)\n", text, re.DOTALL)
    if not cat_match and is_spanish:
        # Spanish Bravo marks "X Armas cortas" (handguns/revolvers); "pistolas"
        # often appears only on the following parenthetical line.
        cat_match = re.search(
            r"24\.\s*Categor[ií]a.*?\n([^\n]*(?:Armas cortas|pistola|Handgun)[^\n]*)\n",
            text, re.DOTALL | re.IGNORECASE,
        )
    if cat_match:
        cat_line = cat_match.group(1)
        if (
            re.search(r"X\s*Handgun", cat_line)
            or re.search(r"X\s*pistola", cat_line, re.IGNORECASE)
            or re.search(r"X\s*Armas cortas", cat_line, re.IGNORECASE)
        ):
            form.category_handgun = True
        if (
            re.search(r"X\s*Long Gun", cat_line)
            or re.search(r"X\s*arma larga", cat_line, re.IGNORECASE)
            or re.search(r"X\s*Armas largas", cat_line, re.IGNORECASE)
        ):
            form.category_long_gun = True
        if re.search(r"X\s*Other Firearm", cat_line) or re.search(
            r"X\s*Otras armas de fuego", cat_line, re.IGNORECASE
        ):
            form.category_other = True

    # Box 26.a ID — English and Spanish
    id_match = re.search(
        r"Issuing Authority and Type of Identification\s+Number on Identification\s+Expiration Date.*?\n"
        r"Month\s+Day\s+Year\s*\n"
        r"(.+?)\s+(\S+)\s*\n"
        r"(\d{1,2})\s+(\d{1,2})\s+(\d{4})",
        text, re.DOTALL
    )
    if not id_match:
        # Spanish: "Autoridad que lo expide e índole del documento"
        id_match = re.search(
            r"Autoridad que lo expide.*?\n"
            r"[^\n]*\n"
            r"(.+?)\s+(\S+)\s*\n"
            r"(\d{1,2})\s+(\d{1,2})\s+(\d{4})",
            text, re.DOTALL
        )
    if id_match:
        form.box26a_id_type = normalize_id_type_text(id_match.group(1))
        form.box26a_id_number = id_match.group(2)
        m, d, y = id_match.group(3), id_match.group(4), id_match.group(5)
        form.box26a_id_expiration = f"{m}/{d}/{y}"

    # Box 26.b supplemental
    box26b_match = re.search(r"26\.b\.\s+Supplemental.*?\n(.*?)26\.c\.", text, re.DOTALL)
    if not box26b_match and is_spanish:
        box26b_match = re.search(r"26\.b\.\s+Documento.*?\n(.*?)26\.c\.", text, re.DOTALL)
    if box26b_match:
        form.box26b_supplemental = _clean(re.sub(r"\s+", " ", box26b_match.group(1)))

    # Box 27.a/27.b: read ONLY the bounded NICS field, never a date from
    # another part of the form. PDF text extraction can put the NTN between
    # the Month/Day/Year heading and the date, or wrap those lines.
    nics_section = re.search(r"27\.a\.?[\s\S]*?(?=27\.c\.?)", text, re.IGNORECASE)
    if nics_section:
        block = nics_section.group(0)
        heading = re.search(r"\bMonth\s+Day\s+Year\b|\bMes\s+D[ií]a\s+A[nñ]o\b", block, re.IGNORECASE)
        if heading:
            after_heading = block[heading.end():]
            lines = [line.strip() for line in after_heading.splitlines() if line.strip()]
            # The Bravo e4473 PDF can interleave the 27.b NTN before the
            # 27.a date, or split the three date values onto separate lines.
            # Stay inside 27.a/27.b and never borrow a date from 27.c onward.
            date_candidates = list(lines[:5])
            date_candidates += [" ".join(lines[i:i+3]) for i in range(min(3, len(lines)-2))]
            for line in date_candidates:
                m = re.fullmatch(r"(\d{1,2})\s+(\d{1,2})\s+(\d{4})", line)
                if m:
                    try:
                        from datetime import date as _date
                        _date(int(m.group(3)), int(m.group(1)), int(m.group(2)))
                        form.box27a_date_transmitted = f"{int(m.group(1))}/{int(m.group(2))}/{m.group(3)}"
                    except ValueError:
                        pass
                    break
            # NTN is a separate value. Do not interpret date fragments as NTN.
            for line in lines[:5]:
                if re.fullmatch(r"[A-Za-z0-9-]{6,30}", line) and not re.fullmatch(r"\d{4}", line):
                    form.box27b_ntn = line
                    break

    # Box 27.c response — English and Spanish.
    # Bound to 27.c so later 27.d/27.e labels (Aprobado/Denegado) do not win.
    # Spanish Bravo uses feminine "Aprobada" on some exports (not only "Aprobado").
    _nics_initial = re.search(r"27\.c\.[\s\S]{0,240}?(?=27\.d\.|28\.|$)", text, re.IGNORECASE)
    _nics_blob = _nics_initial.group(0) if _nics_initial else text
    if re.search(r"X\s*Proceed", _nics_blob):
        form.box27c_response = "Proceed"
    elif re.search(r"X\s*Aprobad[oa]", _nics_blob, re.IGNORECASE):
        form.box27c_response = "Proceed"
    elif re.search(r"X\s*Denied", _nics_blob):
        form.box27c_response = "Denied"
    elif re.search(r"X\s*Negado|X\s*Denegad[oa]", _nics_blob, re.IGNORECASE):
        form.box27c_response = "Denied"
    elif re.search(r"X\s*Cancelled", _nics_blob) or re.search(r"X\s*Canceled", _nics_blob):
        form.box27c_response = "Cancelled"
    elif re.search(r"X\s*Cancelad[oa]", _nics_blob, re.IGNORECASE):
        form.box27c_response = "Cancelled"
    elif re.search(r"X\s*Delayed", _nics_blob):
        form.box27c_response = "Delayed"
    elif re.search(r"X\s*Demorad[oa]|X\s*Atrasad[oa]", _nics_blob, re.IGNORECASE):
        form.box27c_response = "Delayed"


def _parse_page3(page, text: str, form: Form4473):
    # Box 27.d (delayed response received later) -- only flag if there's an actual
    # checked response on this page (not just the printed instructional text).
    for resp in ["Proceed", "Denied", "Cancelled", "Overturned"]:
        resp_match = re.search(rf"X\s*\n?\s*{resp}\s+(\d{{1,2}}/\d{{1,2}}/\d{{4}})", text)
        if resp_match:
            form.box27d_used = True
            form.box27d_response = resp
            form.box27d_response_date = resp_match.group(1)
            break
    else:
        # "No response was provided within 3 business days." is a valid
        # Box 27.d outcome with no date field at all -- the loop above only
        # ever checked Proceed/Denied/Cancelled/Overturned (each of which
        # requires a date immediately after it), so this option was never
        # detected and box27d_used silently stayed False, causing the
        # wrong scenario (same-day proceed) to be applied to a genuinely
        # delayed-then-resigned transaction.
        if re.search(r"X\s*\n?\s*No response was provided within 3 business days", text):
            form.box27d_used = True
            form.box27d_response = "No response within 3 business days"

    # Under-21 additional delay notice (BSCA) — may appear with or without other 27.d marks
    u21 = re.search(
        r"X\s*\n?\s*Notice of additional delay of transferee under\s*21"
        r".{0,80}?received on\s*"
        r"(?:\(date\))?\s*"
        r"(\d{1,2}/\d{1,2}/\d{2,4})?",
        text,
        re.IGNORECASE | re.DOTALL,
    )
    if not u21:
        # Checked line without requiring the trailing date on the same match
        if re.search(
            r"X\s*\n?\s*Notice of additional delay of transferee under\s*21",
            text,
            re.IGNORECASE,
        ):
            form.box27d_under21_delay_notice = True
            form.box27d_used = True
            date_near = re.search(
                r"Notice of additional delay of transferee under\s*21.{0,120}?"
                r"(\d{1,2}/\d{1,2}/\d{2,4})",
                text,
                re.IGNORECASE | re.DOTALL,
            )
            if date_near:
                form.box27d_under21_notice_date = date_near.group(1)
    else:
        form.box27d_under21_delay_notice = True
        form.box27d_used = True
        if u21.group(1):
            form.box27d_under21_notice_date = u21.group(1)

    may_xfer = re.search(
        r"Notice of additional delay of transferee under\s*21.{0,200}?"
        r"(?:Transfer of the firearm may occur on|may be transferred on)\s*"
        r"(\d{1,2}/\d{1,2}/\d{2,4})",
        text,
        re.IGNORECASE | re.DOTALL,
    )
    if may_xfer:
        form.box27d_under21_may_transfer_date = may_xfer.group(1)

    if re.search(
        r"X\s*\n?\s*No response was provided within\s*10\s*business days"
        r".{0,160}?under\s*21",
        text,
        re.IGNORECASE | re.DOTALL,
    ):
        form.box27d_under21_no_response_10_days = True
        form.box27d_used = True
        if not form.box27d_response:
            form.box27d_response = "No response within 10 business days (under 21)"

    box28_block_match = re.search(r"28\.\s*(.*?)29\.", text, re.DOTALL)
    if box28_block_match and re.search(r"^\s*X\s*$", box28_block_match.group(1), re.MULTILINE):
        form.box28_nfa_exempt = True

    box29_block_match = re.search(r"29\.\s*(.*?)Issuing State and Permit Type", text, re.DOTALL)
    if box29_block_match and re.search(r"^\s*X\s*$", box29_block_match.group(1), re.MULTILINE):
        form.box29_permit_exempt = True

    permit_line_match = re.search(
        r"Issuing State and Permit Type\s+Date of Issuance.*?Permit Number.*?\n"
        r"(\S.*?)\s+(\d{1,2}/\d{1,2}/\d{4})\s+(\d{1,2}/\d{1,2}/\d{4})\s+(\S+)",
        text, re.DOTALL
    )
    if permit_line_match:
        form.box29_permit_type = _clean(permit_line_match.group(1))
        form.box29_permit_expiration = permit_line_match.group(3)
        form.box29_permit_number = permit_line_match.group(4)

    # Box 31 Recertification Date -- only present if Section D was actually filled in;
    # the header always prints "Month Day Year" even when blank, so require digits after.
    recert_match = re.search(
        r"31\. Recertification Date\s*\nMonth\s+Day\s+Year\s*\n(\d{1,2})\s+(\d{1,2})\s+(\d{4})",
        text
    )
    if not recert_match:
        # Spanish: "31. Fecha de la recertificación\nMes Día Año\nM D YYYY"
        recert_match = re.search(
            r"31\.\s*Fecha de la recertificaci[oó]n\s*\n[^\n]*\n(\d{1,2})\s+(\d{1,2})\s+(\d{4})",
            text
        )
    if recert_match:
        m, d, y = recert_match.group(1), recert_match.group(2), recert_match.group(3)
        form.box31_recertification_date = f"{m}/{d}/{y}"

    # Box 32 / 33 — transferor name + FFL number (matched to Settings).
    box33_match = re.search(
        r"33\.\s*Federal Firearms License Number[^\n]*\n([^\n]+)",
        text, re.IGNORECASE,
    )
    if not box33_match:
        box33_match = re.search(
            r"33\.\s*N[uú]mero de licencia federal[^\n]*\n([^\n]+)",
            text, re.IGNORECASE,
        )
    if box33_match:
        form.box33_ffl_number = _clean(box33_match.group(1))
        form.box33_ffl_number = re.split(
            r"\s{2,}|\b34\.", form.box33_ffl_number
        )[0].strip()

    box32_match = re.search(
        r"32\.\s*Transferor.?s?.?/Seller.?s? Name[^\n]*\n([^\n]+)",
        text, re.IGNORECASE,
    )
    if box32_match:
        form.box32_transferor_name = _clean(box32_match.group(1))

    # Box 34 seller name + Box 36 date transferred:
    # "34. Transferor's/Seller's Name (please print) 35. ... 36. Date Transferred
    #  Month Day Year
    #  CODY SMITH
    #  6 23 2026"
    seller_name_match = re.search(
        r"34\. Transferor.s/Seller.s Name \(please print\).*?\n"
        r"Month\s+Day\s+Year\s*\n"
        r"([A-Z][A-Za-z .]+?)\s*\n",
        text, re.DOTALL
    )
    if not seller_name_match:
        # Spanish: "34. Nombre del transferidor/vendedor (letra de molde)"
        seller_name_match = re.search(
            r"34\. Nombre del transferidor.*?\n"
            r"[^\n]*\n"
            r"([A-Z][A-Za-z .]+?)\s*\n",
            text, re.DOTALL
        )
    if seller_name_match:
        form.box34_seller_name = _clean(seller_name_match.group(1))

    transferred_date_match = re.search(
        rf"{re.escape(form.box34_seller_name)}\s*\n(\d{{1,2}})\s+(\d{{1,2}})\s+(\d{{4}})",
        text
    ) if form.box34_seller_name else None

    # Spanish Box 36: "36. Fecha de entrega\nMes Día Año\nM D YYYY"
    if not transferred_date_match:
        transferred_date_match = re.search(
            r"36\.\s*Fecha de entrega\s*\n[^\n]*\n(\d{1,2})\s+(\d{1,2})\s+(\d{4})",
            text
        )
    # English Box 36 direct search as final fallback
    if not transferred_date_match:
        transferred_date_match = re.search(
            r"36\. Date Transferred.*?\n[^\n]*\n(\d{1,2})\s+(\d{1,2})\s+(\d{4})",
            text, re.DOTALL
        )

    if transferred_date_match:
        m, d, y = transferred_date_match.group(1), transferred_date_match.group(2), transferred_date_match.group(3)
        form.box36_date_transferred = f"{m}/{d}/{y}"


def parse_continuation_sheet(pdf_path: str, page_index: int = 0) -> list[FirearmLine]:
    """
    Parse an ATF Form 5300.9A Continuation Sheet, used when a transaction
    involves more than 3 firearms (the main 4473 only has 3 lines in Section A).

    The continuation sheet repeats the same 5-column firearm description table
    (Manufacturer, Model, Serial Number, Type, Caliber) with rows numbered 4-29.
    Nothing else on this sheet needs to be cross-checked -- only these firearm
    lines get appended to the parent Form4473's `firearms` list.

    `page_index` lets the caller specify which page of a multi-page PDF holds
    the continuation sheet (e.g. page 8 if it's appended after the 7-page main form).
    Multiple continuation pages are supported for large transfers.
    """
    extra_firearms: list[FirearmLine] = []

    with pdfplumber.open(pdf_path) as pdf:
        if page_index >= len(pdf.pages):
            return extra_firearms
        page = pdf.pages[page_index]
        page_text = _clean(page.extract_text() or "")
        # Ignore non-continuation trailing pages (notices, blank templates, etc.)
        cont_marker = bool(re.search(
            r"Continuation Sheet|5300\.9A|Firearms Transaction Record",
            page_text, re.IGNORECASE
        ))
        if not cont_marker and "Serial Number" not in page_text:
            return extra_firearms
        column_bounds = _get_column_x_bounds(page)

        for table in page.find_tables():
            rows = table.extract()
            if not rows or not any(c and "Serial Number" in c for c in rows[0]):
                continue
            for idx, row in enumerate(rows[1:], 1):
                cells = [_clean(c) for c in row]
                if len(cells) < 5 or not cells[2]:
                    continue
                # Skip completely empty descriptive columns (blank template rows
                # that somehow retained a stray serial-like token).
                if not cells[1] and not cells[3] and not cells[4]:
                    continue
                top, bottom = table.rows[idx].bbox[1::2]
                manufacturer = _extract_cell_by_position(
                    page, column_bounds, "manufacturer", top, row_top=top, row_bottom=bottom)
                caliber = _extract_cell_by_position(
                    page, column_bounds, "caliber", top, row_top=top, row_bottom=bottom)
                extra_firearms.append(FirearmLine(
                    re.sub(r"^\d{1,2}\.\s*", "", manufacturer or cells[0]),
                    cells[1], cells[2], cells[3], caliber or cells[4],
                ))
            break

    return extra_firearms


def merge_continuation_sheets(form: Form4473, pdf_path: str, continuation_page_indices: list[int]):
    """
    Append firearm lines from one or more continuation sheet pages onto an
    already-parsed Form4473's firearms list. Use this when Box 6 (Total Number
    of Firearms) indicates more than 3 firearms were part of the transaction.
    """
    for idx in continuation_page_indices:
        form.firearms.extend(parse_continuation_sheet(pdf_path, idx))


if __name__ == "__main__":
    import sys
    path = sys.argv[1] if len(sys.argv) > 1 else "/mnt/user-data/uploads/sample_4473.pdf"
    result = parse_4473(path)
    print(result)
