"""
Bulk backup eligibility helpers.

Classifies / explains why files are kept for audit vs purged from primary
4473 totals. Does not change compliance Actual/Potential Error rules.
"""

from __future__ import annotations

import os
import re

# Non-4473 junk that often lands in Bravo / Windows backup dumps.
JUNK_FILENAME_TOKENS = (
    "TERMS_OF_USE", "TERMS OF USE", "PRIVACY", "INSTRUCTIONS_ONLY",
    "ATF_NOTICE", "NOTICE_ONLY", "README", "THUMBS", "DESKTOP.INI",
    "LICENSE_AGREEMENT", "SAMPLE_TEMPLATE", "BLANK_TEMPLATE",
    "HOW_TO_", "INSTALL_NOTES", "CHANGELOG", "RELEASE_NOTES",
    "SCREENSHOT", "TRAINING_SLIDE", "POWERPOINT", ".TMP",
)

# Correction / scan sheets: keep for txn linking, not primary audit forms.
SUPPORTING_FILENAME_TOKENS = (
    "CORRECTION_AFFIDAVIT", "CORRECTION AFFIDAVIT", "4473_CORRECTION",
    "CORRECTION_SHEET", "CORRECTION SHEET", "SUPPORTING_DOC",
    "SUPPLEMENTAL_STATEMENT", "AFFIDAVIT", "AMENDMENT_SHEET",
    "CORR_SHEET", "CORRECTIONFORM", "CORRECTION_FORM",
)

SCAN_FILENAME_TOKENS = (
    "HANDWRITTEN", "HAND_WRITTEN", "SCANNED", "_SCAN_", "-SCAN-",
    "SCAN_", "_SCAN.", "CAMERA", "WHATSAPP", "IMG_", "PHOTO_",
    "PHONE_SCAN", "COUNTER_FORM", "MOBILE_SCAN", "CAMSCANNER",
)

REASON_LABELS = {
    "not_pdf": "Not a PDF",
    "junk_filename": "Purged — junk / non-form filename",
    "supporting_not_primary_4473": "Supporting/correction sheet (linked, not primary audit)",
    "scan_or_correction_unverified": "Scan/correction candidate (kept for linking)",
    "not_4473_content": "Purged — content is not a 4473 / Form 4 / 3310 / A&D",
    "superseded": "Superseded by a newer re-export of the same transaction",
    "handwritten_unreadable": "Handwritten / unreadable — manual review",
    "form4": "Form 4 (NFA) attachment",
    "3310": "ATF 3310 multiple-sale report",
    "ad_book": "A&D / gun book export",
    "4473_audited": "Audited as 4473",
}


def reason_label(code: str) -> str:
    return REASON_LABELS.get(code or "", code or "Unclassified")


def looks_like_junk_filename(filename: str) -> bool:
    upper = (filename or "").upper()
    return any(tok in upper for tok in JUNK_FILENAME_TOKENS)


def looks_like_supporting_filename(filename: str) -> bool:
    upper = (filename or "").upper()
    return any(tok in upper for tok in SUPPORTING_FILENAME_TOKENS)


def looks_like_scan_filename(filename: str) -> bool:
    upper = (filename or "").upper()
    return any(tok in upper for tok in SCAN_FILENAME_TOKENS)


def build_eligibility_stats(
    *,
    audited: int = 0,
    handwritten: int = 0,
    supporting: int = 0,
    purged: int = 0,
    superseded: int = 0,
    form4: int = 0,
    form3310: int = 0,
    ad_books: int = 0,
) -> dict:
    """Aggregate counts for report summary / purge card."""
    total_selected = (
        audited + handwritten + supporting + purged + superseded + form4 + form3310 + ad_books
    )
    return {
        "total_selected": total_selected,
        "audited": audited,
        "handwritten": handwritten,
        "supporting": supporting,
        "purged": purged,
        "superseded": superseded,
        "form4": form4,
        "form3310": form3310,
        "ad_books": ad_books,
        "eligible_primary_4473": audited + handwritten,
        "purged_or_supporting": purged + supporting + superseded,
    }


# Underscores are word chars in Python regex, so avoid \b around PF ids.
_TXN_IN_NAME = re.compile(r"(?<![A-Za-z0-9])(PF\d{6,15})(?![A-Za-z0-9])", re.I)


def txn_from_filename(filename: str) -> str:
    m = _TXN_IN_NAME.search(os.path.basename(filename or ""))
    return m.group(1).upper() if m else ""
