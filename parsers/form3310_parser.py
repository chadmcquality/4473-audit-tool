"""
ATF Form 3310.4 Parser
Parses "Report of Multiple Sale or Other Disposition of Pistols and Revolvers" PDFs.

Used to verify that a submitted 3310.4 actually covers the transactions flagged
by the 3310 requirement check in batch_summary.py.

Key fields extracted:
  - report_date
  - ffl_number
  - dealer_name / dealer_address
  - transferee_name
  - firearms: list of {manufacturer, importer, model, serial, type, caliber, date_transferred}
  - transferee_address
  - id_type / id_state / date_of_birth
"""

import re
import pdfplumber
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Form3310Record:
    source_path: str = ""
    source_filename: str = ""

    report_date: str = ""
    ffl_number: str = ""
    dealer_name: str = ""

    transferee_name: str = ""
    transferee_last: str = ""
    transferee_first: str = ""

    firearms: list = field(default_factory=list)  # list of dicts
    serials: list  = field(default_factory=list)   # serial numbers for quick matching

    id_type: str = ""
    id_state: str = ""
    date_of_birth: str = ""

    parse_warnings: list = field(default_factory=list)


def _clean(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "")).strip()


def parse_3310(pdf_path: str) -> Form3310Record:
    record = Form3310Record()
    record.source_path    = pdf_path
    record.source_filename = Path(pdf_path).name

    try:
        with pdfplumber.open(pdf_path) as pdf:
            if not pdf.pages:
                record.parse_warnings.append("PDF has no pages.")
                return record

            page = pdf.pages[0]
            text = page.extract_text() or ""

            # 1. Report date
            date_m = re.search(r"1\.\s*Date of Report\s*\n(\d{1,2}/\d{1,2}/\d{4})", text)
            if date_m:
                record.report_date = date_m.group(1)

            # 2a. FFL number
            ffl_m = re.search(r"2a\.\s*Federal Firearms Licensee.*?Number\s*\n([\d\-A-Za-z]+)", text)
            if ffl_m:
                record.ffl_number = ffl_m.group(1).strip()

            # 2b. Dealer name (first line after the address header)
            name_m = re.search(r"2b\..*?address.*?\)\n([^\n]+)\n", text, re.DOTALL | re.IGNORECASE)
            if name_m:
                record.dealer_name = _clean(name_m.group(1))

            # 3. Firearm table — use pdfplumber table extraction
            firearms = []
            serials  = []
            tables = page.find_tables()
            for t in tables:
                rows = t.extract()
                if not rows:
                    continue
                # Identify the firearm table by header content
                header_text = " ".join(str(c) for c in rows[0] if c).upper()
                if "SERIAL" not in header_text and "MODEL" not in header_text:
                    continue
                for row in rows[1:]:
                    cells = [_clean(c) for c in row]
                    if len(cells) < 4:
                        continue
                    # Table columns: Importer(if any) | Model | Serial | Type | Caliber
                    # Manufacturer is NOT in the table cells — it's in the text to the left
                    # We'll use the raw text extraction below for manufacturer
                    importer = cells[0] if len(cells) > 0 else ""
                    model    = cells[1] if len(cells) > 1 else ""
                    serial   = cells[2] if len(cells) > 2 else ""
                    ftype    = cells[3] if len(cells) > 3 else ""
                    caliber  = cells[4] if len(cells) > 4 else ""
                    if not serial:
                        continue
                    firearms.append({
                        "manufacturer": "",   # filled below from text
                        "importer":     importer,
                        "model":        model,
                        "serial":       serial,
                        "type":         ftype,
                        "caliber":      caliber,
                        "date_transferred": "",
                    })
                    serials.append(serial.upper().replace(" ", ""))

            # Extract manufacturer + date_transferred from the text since they
            # sit outside the detectable table columns in this form's layout.
            # Pattern: "MANUFACTURER [IMPORTER] MODEL SERIAL Type CALIBER DATE"
            firearm_section_m = re.search(
                r"3\.\s*Any combination.*?Transferred\s*\n(.*?)4\.\s*Transferee",
                text, re.DOTALL
            )
            if firearm_section_m:
                fw_text = firearm_section_m.group(1)
                # Each row: manufacturer line has the date at the end
                for line in fw_text.strip().split("\n"):
                    line = line.strip()
                    if not line:
                        continue
                    date_at_end = re.search(r"(\d{1,2}/\d{1,2}/\d{4})\s*$", line)
                    if not date_at_end:
                        continue
                    row_date = date_at_end.group(1)
                    # Try to match this line's serial to a firearm we already found
                    for fw in firearms:
                        if fw["serial"] and fw["serial"].upper() in line.upper():
                            fw["date_transferred"] = row_date
                            # Manufacturer is everything before the importer/model
                            # Best effort: first word(s) before the importer text
                            if fw["importer"]:
                                imp_pos = line.upper().find(fw["importer"].upper())
                                if imp_pos > 0:
                                    fw["manufacturer"] = _clean(line[:imp_pos])
                            elif fw["model"]:
                                mod_pos = line.upper().find(fw["model"].upper())
                                if mod_pos > 0:
                                    fw["manufacturer"] = _clean(line[:mod_pos])
                            break

            record.firearms = firearms
            record.serials  = serials

            # 4. Transferee name: "Last, First, Middle"
            tee_m = re.search(r"4\.\s*Transferee.*?Name.*?\n([^\n]+)\n", text, re.DOTALL)
            if tee_m:
                raw_name = _clean(tee_m.group(1))
                record.transferee_name = raw_name
                parts = [p.strip() for p in raw_name.split(",")]
                if len(parts) >= 2:
                    record.transferee_last  = parts[0].upper()
                    record.transferee_first = parts[1].upper()

            # 9/10/11: ID type, state, DOB
            id_tables = [t for t in tables if any(
                "ID" in " ".join(str(c) for c in (r or []) if c).upper()
                for r in t.extract()[:3]
            )]
            for t in id_tables:
                for row in t.extract():
                    cells = [_clean(c) for c in (row or []) if c]
                    joined = " ".join(cells)
                    id_m  = re.search(r"Type.*?ID\s*(\w+)", joined, re.IGNORECASE)
                    st_m  = re.search(r"ID State\s*(\w{2})", joined, re.IGNORECASE)
                    dob_m = re.search(r"Date of Birth\s*(\d{4}-\d{2}-\d{2}|\d{1,2}/\d{1,2}/\d{4})", joined, re.IGNORECASE)
                    if id_m:  record.id_type     = id_m.group(1)
                    if st_m:  record.id_state     = st_m.group(1)
                    if dob_m: record.date_of_birth = dob_m.group(1)

    except Exception as e:
        record.parse_warnings.append(f"Parse error: {e}")

    return record


if __name__ == "__main__":
    import sys, json
    from dataclasses import asdict
    path = sys.argv[1] if len(sys.argv) > 1 else "/mnt/user-data/uploads/E3310_4.PDF"
    r = parse_3310(path)
    print(json.dumps(asdict(r), indent=2))
