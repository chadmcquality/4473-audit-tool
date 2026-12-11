"""
Batch Filtering / Version Resolution

Two jobs, run before the actual audit:

1. Filter out PDFs that aren't 4473 forms at all (other paperwork that
   accidentally ended up in the same folder).

2. Group multiple files that represent the SAME transaction (a form that
   was corrected, voided, or redone) and keep only the final/most-recent
   version for actual auditing -- the earlier versions are disregarded but
   still listed in the report for transparency.

Grouping is based on the TRANSACTION NUMBER PREFIX in the filename only
(e.g. "PF300009573"), not the full filename or any embedded timestamp.
Multiple error/voided/corrected re-exports of the same transaction can
share an identical or near-identical filename (sometimes only
distinguished by an OS-appended "(1)", "(2)" suffix), so the filename's
timestamp portion can't be trusted to determine which is the final
version.

Instead, within a group, the file with the LATEST ON-DISK MODIFICATION
TIME is treated as the final version -- this reflects the actual order
the files were saved/downloaded onto this computer (error version
saved first, correction saved later).
"""

import re
import os
import pdfplumber
from dataclasses import dataclass, field


# Bravo filenames: TRANSACTION_YYYYMMDD_HHMM_E4473.pdf or
# TRANSACTIONYYYYMMDDHHMM_E4473.pdf. Windows duplicate suffixes are allowed.
# The timestamp describes export time, NEVER the actual transfer date.
BRAVO_NAME = re.compile(
    r"^(?P<transaction>PF\d+)[_ -]?(?P<date>20\d{6})[_ -]?(?P<time>[01]\d[0-5]\d|2[0-3][0-5]\d)[_ -]+E4473(?:\s*\(\d+\))?\.pdf$",
    re.IGNORECASE,
)


def parse_bravo_filename(filename: str):
    """Return validated transaction/date/time metadata, or None for unknown names."""
    from datetime import datetime
    match = BRAVO_NAME.fullmatch(os.path.basename(filename))
    if not match:
        return None
    try:
        stamp = datetime.strptime(match.group('date') + match.group('time'), '%Y%m%d%H%M')
    except ValueError:
        return None
    return {'transaction': match.group('transaction').upper(), 'exported_at': stamp}


def _pdf_transaction(path):
    """Read the printed transaction ID; a filename must not override a conflicting PDF."""
    try:
        with pdfplumber.open(path) as pdf:
            if not pdf.pages:
                return None
            page = pdf.pages[0]
            # Only top-of-page transaction header; avoid unrelated IDs elsewhere.
            text = page.crop((0, 0, page.width, min(page.height, 230))).extract_text() or ''
            candidates = re.findall(r'\bPF\d{6,15}\b', text, re.I)
            return candidates[0].upper() if candidates else None
    except Exception:
        return None


@dataclass
class FilterResult:
    final_paths: list = field(default_factory=list)        # 4473 files to actually audit
    non_4473_skipped: list = field(default_factory=list)    # filenames that aren't 4473s or Form 4s at all
    skipped_reasons: dict = field(default_factory=dict)    # filename -> short eligibility reason
    supporting_paths: list = field(default_factory=list)   # correction/scan sheets kept for linking, not audited alone
    superseded: dict = field(default_factory=dict)
    version_warnings: list = field(default_factory=list)          # transaction_id -> list of older filenames disregarded
    form4_paths: list = field(default_factory=list)         # Form 4 (5320.4) NFA attachment files, auto-detected
    form3310_files: list = field(default_factory=list)      # ATF Form 3310.4 / 3310.12 filenames (for count)
    form3310_paths: list = field(default_factory=list)      # ATF Form 3310.4 full paths (for parsing)
    ad_book_paths: list = field(default_factory=list)     # Auto-detected A&D book PDF paths (may be multiple)


def is_likely_ad_book(pdf_path: str) -> bool:
    """
    Returns True if this PDF looks like a Bravo A&D book export.
    Checks filename patterns first (fast), then page-1 content (slower fallback).
    """
    import os
    filename = os.path.basename(pdf_path).upper()
    filename_no_ext = os.path.splitext(filename)[0]

    # Common user-assigned names for A&D exports: "AD 07", "AD ALL", "A&D JULY",
    # "ADBOOK", "ACQUISITION", "BOOK", "FIREARMS LOG", etc.
    _AD_FILENAME_PATTERNS = (
        "_AD_", "A&D", "A AND D", "A_AND_D", "ADBOOK", "AD BOOK",
        "ACQUISITION", "DISPOSITION", "_ADR", "FIREARMS LOG",
        "GUN BOOK", "GUNBOOK", "BOUND BOOK", "BOUNDBOOK",
    )
    # Also catch short names like "AD 07", "AD ALL", "AD_ALL", "AD_2026"
    # where the filename STARTS with "AD" followed by a space, dash, or digit
    import re as _re
    if any(p in filename for p in _AD_FILENAME_PATTERNS):
        return True
    if _re.match(r"AD[\s_\-]", filename_no_ext):
        return True

    # Content fallback — open the PDF and look for Bravo A&D markers
    try:
        with pdfplumber.open(pdf_path) as pdf:
            if not pdf.pages:
                return False
            text = pdf.pages[0].extract_text() or ""
            upper = text.upper()
            # Real Bravo A&D export headers — "ATF A & D Book" is the most
            # common. "Acquisition and Disposition" appears in some exports.
            return any(phrase in upper for phrase in (
                "A & D BOOK",
                "A&D BOOK",
                "ACQUISITION AND DISPOSITION",
                "ACQUISITION & DISPOSITION",
                "ATF A & D",
                "ATF A&D",
                "BOUND BOOK",
                "FIREARMS ACQUISITION",
            ))
    except Exception:
        return False


def is_likely_4473(pdf_path: str) -> bool:
    """
    Quick gate: does page 1 contain the standard 4473 title text?
    If a page has substantial text but it's NOT a 4473 (some other document
    type entirely), we want to skip it rather than try to audit garbage.
    Files with little/no text (handwritten/scanned 4473s) still pass this
    check as "likely a 4473" -- that's handled separately by the
    handwritten/unreadable detection in form4473_parser.
    """
    try:
        with pdfplumber.open(pdf_path) as pdf:
            if not pdf.pages:
                return False
            text = pdf.pages[0].extract_text() or ""
            if len(text.strip()) < 50:
                # Little/no text -- could be a scanned/handwritten 4473.
                # Let it through; form4473_parser will flag it as unreadable.
                return True
            # English Bravo title + Spanish e4473 title / section markers.
            if "Firearms Transaction Record" in text:
                return True
            if "Registro de Transacci" in text:
                return True
            if "4473" in text and ("Secci" in text or "Sección" in text or "Seccion" in text):
                return True
            return False
    except Exception:
        return False


def is_likely_form4(pdf_path: str) -> bool:
    """
    Quick gate: does page 1 look like an ATF Form 4 (5320.4) NFA transfer/
    registration application? Keyed on two markers that appear on every
    Form 4 but not on a 4473: the form's own title ('NFA Firearm') and
    the NFA-specific ATF Control Number field.
    """
    try:
        with pdfplumber.open(pdf_path) as pdf:
            if not pdf.pages:
                return False
            text = pdf.pages[0].extract_text() or ""
            return ("NFA Firearm" in text or "5320.4" in text) and "ATF Control Number" in text
    except Exception:
        return False


def _has_box36(path: str) -> bool:
    """
    Returns True if Box 36 (Date Transferred) has a real date filled in.

    Ground-truth layout confirmed from real Bravo e4473 exports:

      Page 3 (PDF index 2), Section E area:
        "36. Date Transferred  Month  Day  Year"   <- label row
        "CODY MUNSELL"                             <- Box 34 seller name
        "7 8 2026"                                 <- Box 36 date (when filled)
        "REMINDER - By the Close of Business..."   <- page footer

      On a cancelled/restarted form the date line is absent:
        "36. Date Transferred  Month  Day  Year"
        "CODY MUNSELL"
        "REMINDER - By the Close of Business..."

    So the date appears AFTER the seller name, not immediately after "Year".
    We look in a ~120-character window after "Year" (enough to span the
    seller name line + the date line) and check for M D YYYY digits.
    """
    try:
        import pdfplumber as _pdfplumber, re as _re
        with _pdfplumber.open(path) as pdf:
            for page in pdf.pages[1:5]:
                text = page.extract_text() or ""
                if "Date Transferred" not in text:
                    continue
                # Anchor to Section E so we only look at Box 36's area
                sec_e_start = text.find("34. Transferor")
                if sec_e_start == -1:
                    sec_e_start = max(0, len(text) - 600)
                section_e = text[sec_e_start:]
                year_pos = section_e.rfind("Year")
                if year_pos == -1:
                    continue
                # Window: seller name is ~30 chars, date is ~10 chars,
                # so 120 chars after "Year" captures both.
                window = section_e[year_pos + 4: year_pos + 120]
                if _re.search(r"\b\d{1,2}\s+\d{1,2}\s+20\d{2}\b", window):
                    return True
        return False
    except Exception:
        return False
def select_final_versions(file_paths: list, progress=None, cancel=None, reader=None, failures=None, prefetch=None) -> FilterResult:
    """Filename-first grouping; only inspect PDF contents for duplicate candidates.

    Export timestamps order versions, not legal transfers. Completed versions
    are preferred, but competing completed versions are flagged for review.
    """
    def read(fn, path):
        return reader('batch_filter', fn.__name__, path) if reader else fn(path)
    result = FilterResult()
    groups = {}
    total = len(file_paths)
    for i, path in enumerate(file_paths, 1):
        if cancel and cancel.is_set():
            raise InterruptedError('Audit canceled during duplicate identification')
        filename = os.path.basename(path)
        meta = parse_bravo_filename(filename)
        key = ('transaction', meta['transaction']) if meta else ('standalone', os.path.abspath(path))
        groups.setdefault(key, []).append((path, filename, meta))
        if progress and (i % 25 == 0 or i == total):
            progress('Grouping filenames: {:,} / {:,}'.format(i, total), i, total)

    if prefetch:
        candidates = [e[0] for entries in groups.values() if len(entries)>1 for e in entries]
        if candidates:
            if progress: progress("Parallel duplicate parsing", total, total)
            prefetch("form4473_parser", "parse_4473", candidates)
    for key, entries in groups.items():
        if cancel and cancel.is_set():
            raise InterruptedError('Audit canceled during duplicate identification')
        if len(entries) == 1:
            # Single file: normal audit parses it later; no unnecessary PDF open.
            result.final_paths.append(entries[0][0])
            continue

        if reader:
            # Use the same full parser as the audit, with the same cached result.
            # Inspect all duplicate candidates to preserve conflict detection.
            ordered = sorted(entries, key=lambda e: (e[2]['exported_at'], e[1]), reverse=True)
            valid, completed = [], []
            for index, entry in enumerate(ordered, 1):
                if cancel and cancel.is_set():
                    raise InterruptedError('Audit canceled during duplicate identification')
                if progress:
                    progress(f'Duplicate {key[1]} ({index}/{len(ordered)}): {entry[1]}', total, total)
                try:
                    form = reader('form4473_parser', 'parse_4473', entry[0])
                except Exception as exc:
                    if cancel and cancel.is_set(): raise
                    if failures is None: raise
                    failures.append((entry[0], str(exc)))
                    result.version_warnings.append(f'Unresolved duplicate: {entry[1]}')
                    continue
                printed = form.transaction_number.strip().upper()
                if form.skipped_unreadable or not printed or printed != key[1]:
                    result.final_paths.append(entry[0])
                    result.version_warnings.append(f'{entry[1]}: unreadable or unverified transaction; audited separately.')
                    continue
                valid.append(entry)
                response = form.box27d_response if form.box27d_used else form.box27c_response
                if form.box36_date_transferred and response.strip().upper() not in ('DENIED', 'CANCELLED', 'CANCELED'):
                    completed.append(entry)
            if valid:
                chosen = (completed or valid)[0]
                result.final_paths.append(chosen[0])
                result.superseded[key[1]] = [e[1] for e in valid if e != chosen]
                if len(completed) > 1:
                    result.version_warnings.append(f'{key[1]}: multiple completed versions; review for conflicting transfers.')
                elif not completed:
                    result.version_warnings.append(f'{key[1]}: no completed eligible version; selected newest for audit.')
            continue

        # Only duplicate candidates require PDF reads. Cross-check printed
        # transaction IDs to avoid incorrectly merging unrelated records.
        verified = []
        for entry in entries:
            try: printed = read(_pdf_transaction, entry[0])
            except Exception as exc:
                if cancel and cancel.is_set(): raise
                if failures is None: raise
                failures.append((entry[0], str(exc)))
                result.version_warnings.append(f"Unresolved duplicate: {entry[1]}")
                continue
            if printed and printed != key[1]:
                result.final_paths.append(entry[0])
                result.version_warnings.append(
                    '{}: filename transaction {} conflicts with printed {}; '
                    'audited separately.'.format(entry[1], key[1], printed))
            else:
                verified.append(entry)
        if not verified:
            continue
        if len(verified) == 1:
            result.final_paths.append(verified[0][0])
            continue

        # Newest first; check Box 36 in that order, stopping on the first
        # completed version for selection. Continue checking remaining versions
        # only to detect competing completed transfers requiring manual review.
        ordered = sorted(verified, key=lambda e: (e[2]['exported_at'], e[1]), reverse=True)
        chosen = None
        completed = []
        for entry in ordered:
            if cancel and cancel.is_set():
                raise InterruptedError('Audit canceled during duplicate identification')
            try: completed_box = read(_has_box36, entry[0])
            except Exception as exc:
                if cancel and cancel.is_set(): raise
                if failures is None: raise
                failures.append((entry[0], str(exc)))
                result.version_warnings.append(f"Unresolved duplicate: {entry[1]}")
                continue
            if completed_box:
                completed.append(entry)
                if chosen is None:
                    chosen = entry
        if chosen is None:
            chosen = ordered[0]
            result.version_warnings.append(
                '{}: {} versions; none has a readable Box 36. Selected {} '
                'for normal audit; transfer status must be reviewed.'.format(
                    key[1], len(verified), chosen[1]))
        elif len(completed) > 1:
            result.version_warnings.append(
                '{}: {} versions have completed Box 36. Selected newest completed '
                '{}; review other completed versions for conflicting transfers '
                'and verify against A&D.'.format(key[1], len(completed), chosen[1]))
        result.final_paths.append(chosen[0])
        result.superseded[key[1]] = [e[1] for e in verified if e[0] != chosen[0]]
    return result


# Non-4473 junk that often lands in backup dumps (filename only).
_JUNK_FILENAME_TOKENS = (
    "TERMS_OF_USE", "TERMS OF USE", "PRIVACY", "INSTRUCTIONS_ONLY",
    "ATF_NOTICE", "NOTICE_ONLY", "README", "THUMBS", "DESKTOP.INI",
    "LICENSE_AGREEMENT", "SAMPLE_TEMPLATE", "BLANK_TEMPLATE",
)

# Correction / scan sheets: keep for linking, do not treat as primary e4473 alone.
_SUPPORTING_FILENAME_TOKENS = (
    "CORRECTION_AFFIDAVIT", "CORRECTION AFFIDAVIT", "4473_CORRECTION",
    "CORRECTION_SHEET", "CORRECTION SHEET", "SUPPORTING_DOC",
    "SUPPLEMENTAL_STATEMENT", "AFFIDAVIT", "AMENDMENT_SHEET",
)

_SCAN_FILENAME_TOKENS = (
    "HANDWRITTEN", "HAND_WRITTEN", "SCANNED", "_SCAN_", "-SCAN-",
    "SCAN_", "_SCAN.", "CAMERA", "WHATSAPP", "IMG_", "PHOTO_",
    "PHONE_SCAN", "COUNTER_FORM",
)


def _classify_by_filename(filename: str):
    """
    Fast filename-based classifier — no disk access, no pdfplumber.
    Returns one of: '3310', 'form4', 'ad_book', '4473', 'supporting',
    'junk', or None (unknown).

    Bravo exports use highly distinctive filename patterns so the vast
    majority of files are classified here without ever opening the PDF.
    Returning None means fall back to the slower content-based checks.
    """
    upper = filename.upper()

    # ATF Form 3310.4 / 3310.12 multiple-sale reports
    if parse_bravo_filename(filename):
        return "4473"
    if re.search(r"(?:^|[_ -])(?:E|FORM)?3310(?:[. _-]|$)", upper):
        return "3310"

    # ATF Form 4 (NFA transfer) — Bravo exports as FORM53204 or similar.
    # Do NOT use bare "5320" — Bravo 4473 transaction numbers frequently
    # contain those digits (e.g. PF200023453202... has "5320" embedded in it)
    # which causes every such 4473 to be misclassified as a Form 4.
    if any(x in upper for x in ("FORM53204", "FORM5320", "_FORM4", "NFA_TRANSFER", "5320.4", "ATF5320")):
        return "form4"

    # Bravo A&D book exports — distinctive keyword patterns.
    # Also catches common user-assigned names like "AD 07", "AD ALL",
    # "A&D JULY", "GUN BOOK", "BOUND BOOK", "FIREARMS LOG", etc.
    _ad_patterns = (
        "_AD_", "A&D", "A AND D", "A_AND_D", "ADBOOK", "AD BOOK",
        "ACQUISITION", "DISPOSITION", "_ADR_", "FIREARMS LOG",
        "GUN BOOK", "GUNBOOK", "BOUND BOOK", "BOUNDBOOK",
    )
    if any(x in upper for x in _ad_patterns):
        return "ad_book"
    # Short names starting with "AD" followed by space/dash/underscore/digit
    import re as _re
    upper_stem = os.path.splitext(upper)[0]
    if _re.match(r"AD[\s_\-\d]", upper_stem):
        return "ad_book"

    # Bravo e4473 exports always end with _E4473.pdf
    if upper.endswith("_E4473.PDF") or "_E4473" in upper or upper.endswith("4473.PDF"):
        return "4473"

    # Pure junk / non-forms that inflate handwritten + outside-range counts.
    if any(tok in upper for tok in _JUNK_FILENAME_TOKENS):
        return "junk"

    # Correction / affidavit sheets — link later; not a primary audit form.
    if any(tok in upper for tok in _SUPPORTING_FILENAME_TOKENS):
        return "supporting"

    # Explicit scan/handwritten markers without Bravo E4473 naming —
    # still unknown for content, but tagged when content check passes.
    if any(tok in upper for tok in _SCAN_FILENAME_TOKENS):
        return None

    return None  # filename doesn't tell us — need content check


def filter_and_resolve(file_paths: list, single_mode: bool = False, progress=None, cancel=None, reader=None, failures=None, prefetch=None) -> FilterResult:
    """Full pipeline: auto-detect and separate Form 4s and 3310 reports from
    4473s, filter anything that's neither, then resolve superseded 4473 versions.

    single_mode=True: uses thorough content check on every file regardless of
    filename, and treats any unclassified PDF as a 4473 (user explicitly chose
    it). Slower but necessary when only 1-3 files are selected and the filename
    may not match any known pattern.

    single_mode=False (bulk): uses fast filename-first classification then falls
    back to content check only for unrecognised filenames."""
    def classify(fn, path):
        return reader('batch_filter', fn.__name__, path) if reader else fn(path)
    likely_4473_paths  = []
    form4_paths        = []
    form3310_files     = []
    form3310_paths     = []
    ad_book_candidates = []
    supporting_paths   = []
    unknown_paths      = []
    skipped            = []
    skipped_reasons    = {}

    for path in file_paths:
        filename = os.path.basename(path)
        if not filename.lower().endswith(".pdf"):
            skipped.append(filename)
            skipped_reasons[filename] = "not_pdf"
            continue

        # Always check for 3310 by filename first — very distinctive
        if _classify_by_filename(filename) == "3310":
            form3310_files.append(filename)
            form3310_paths.append(path)
            continue

        if single_mode:
            # In single mode do full content check on every file — speed doesn't
            # matter with only a few files and filenames are often custom.
            # IMPORTANT: check is_likely_4473 BEFORE is_likely_ad_book — a 4473
            # contains "Serial Number", "Manufacturer", "Caliber", "Importer" which
            # scores >= 3 hits in is_likely_ad_book and would be falsely grabbed.
            if is_likely_form4(path):
                form4_paths.append(path)
            elif is_likely_4473(path):
                likely_4473_paths.append(path)
            elif is_likely_ad_book(path):
                ad_book_candidates.append(path)
            else:
                # User explicitly chose this file for a single-form audit —
                # treat it as a 4473 rather than discarding it.
                likely_4473_paths.append(path)
        else:
            kind = _classify_by_filename(filename)
            if kind == "form4":
                form4_paths.append(path)
            elif kind == "ad_book":
                ad_book_candidates.append(path)
            elif kind == "4473":
                likely_4473_paths.append(path)
            elif kind == "junk":
                skipped.append(filename)
                skipped_reasons[filename] = "junk_filename"
            elif kind == "supporting":
                supporting_paths.append(path)
                skipped_reasons[filename] = "supporting_not_primary_4473"
            else:
                unknown_paths.append(path)

    # Bulk mode: content-check unrecognised filenames with isolated reads.
    for path in unknown_paths:
        if cancel and cancel.is_set(): raise InterruptedError('Audit cancelled')
        filename = os.path.basename(path)
        if progress: progress('Classifying: '+filename, 0, 1)
        try:
            if classify(is_likely_form4, path):
                form4_paths.append(path)
            elif classify(is_likely_ad_book, path):
                ad_book_candidates.append(path)
            elif classify(is_likely_4473, path):
                likely_4473_paths.append(path)
            else:
                # Filename looks like a scan/correction → keep for txn linking.
                upper = filename.upper()
                if any(tok in upper for tok in _SUPPORTING_FILENAME_TOKENS + _SCAN_FILENAME_TOKENS):
                    supporting_paths.append(path)
                    skipped_reasons[filename] = "scan_or_correction_unverified"
                else:
                    skipped.append(filename)
                    skipped_reasons[filename] = "not_4473_content"
        except Exception as exc:
            if cancel and cancel.is_set(): raise
            if failures is None: raise
            failures.append((path, str(exc)))

    result = select_final_versions(likely_4473_paths, progress=progress, cancel=cancel, reader=reader, failures=failures, prefetch=prefetch)
    result.non_4473_skipped = skipped
    result.skipped_reasons = skipped_reasons
    result.supporting_paths = supporting_paths
    result.form4_paths       = form4_paths
    result.form3310_files    = form3310_files
    result.form3310_paths    = form3310_paths
    # Use the first detected A&D book (there should only ever be one)
    result.ad_book_paths = ad_book_candidates
    return result
