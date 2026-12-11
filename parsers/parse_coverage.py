"""Inventory of Form 4473 boxes/fields the parser is expected to extract.

Used by audit/report to flag gaps (blank vs unreadable) without changing
compliance severity for completed-field rules. Informational / potential only.
"""

from __future__ import annotations

from dataclasses import dataclass, fields as dc_fields


# Logical inventory: (field_attr, box_label, section, required_when)
# required_when: always | completed_transfer | nics_path | delayed_path | nfa | cwp | under21_delay
FIELD_INVENTORY = [
    ("transaction_number", "Txn # / Seller's Transaction Number", "Header", "always"),
    ("total_firearms", "Box 6 Total Firearms", "A", "always"),
    ("firearms", "Section A firearm lines", "A", "always"),
    ("last_name", "Box 9 Last Name", "B", "always"),
    ("first_name", "Box 9 First Name", "B", "always"),
    ("address_number_street", "Box 10 Address", "B", "always"),
    ("city", "Box 10 City", "B", "always"),
    ("state", "Box 10 State", "B", "always"),
    ("zip_code", "Box 10 ZIP", "B", "always"),
    ("county", "Box 10 County", "B", "always"),
    ("place_of_birth_city_state", "Box 11 Place of Birth", "B", "always"),
    ("birth_date", "Box 15 Birth Date", "B", "always"),
    ("ssn", "Box 16 SSN", "B", "optional"),
    ("upin", "Box 17 UPIN", "B", "optional"),
    ("citizenship_usa", "Box 19 Citizenship USA", "B", "always"),
    ("alien_number", "Box 20 Alien Number", "B", "alien"),
    ("question_answers", "Questions 21.a–21.n (Yes/No)", "B", "completed_transfer"),
    ("box23_certification_date", "Box 23 Certification Date", "B", "completed_transfer"),
    ("category_handgun", "Box 24 Handgun", "C", "always"),
    ("category_long_gun", "Box 24 Long Gun", "C", "always"),
    ("category_other", "Box 24 Other", "C", "always"),
    ("box26a_id_type", "Box 26.a ID Type", "C", "completed_transfer"),
    ("box26a_id_number", "Box 26.a ID Number", "C", "completed_transfer"),
    ("box26a_id_expiration", "Box 26.a ID Expiration", "C", "completed_transfer"),
    ("box27a_date_transmitted", "Box 27.a NICS Date", "C", "nics_path"),
    ("box27b_ntn", "Box 27.b NTN", "C", "nics_path"),
    ("box27c_response", "Box 27.c Initial Response", "C", "nics_path"),
    ("box27d_response", "Box 27.d Later Response", "C", "delayed_path"),
    ("box27d_under21_delay_notice", "Box 27.d Under-21 Additional Delay", "C", "under21_delay"),
    ("box27d_under21_notice_date", "Box 27.d Under-21 Notice Date", "C", "under21_delay"),
    ("box28_nfa_exempt", "Box 28 NFA Exempt", "C", "nfa"),
    ("box29_permit_exempt", "Box 29 Permit Exempt", "C", "cwp"),
    ("box31_recertification_date", "Box 31 Recertification Date", "D", "delayed_path"),
    ("box32_transferor_name", "Box 32 Transferor Name", "E", "completed_transfer"),
    ("box33_ffl_number", "Box 33 FFL Number", "E", "completed_transfer"),
    ("box34_seller_name", "Box 34 Seller Name", "E", "completed_transfer"),
    ("box36_date_transferred", "Box 36 Date Transferred", "E", "completed_transfer"),
]


@dataclass
class CoverageItem:
    attr: str
    label: str
    section: str
    status: str  # ok | blank | missing_attr | empty_list
    required_when: str


def _is_blank(form, attr: str) -> str:
    if not hasattr(form, attr):
        return "missing_attr"
    val = getattr(form, attr)
    if attr == "firearms":
        return "empty_list" if not val else "ok"
    if attr == "question_answers":
        if not isinstance(val, dict) or not val:
            return "blank"
        return "ok"
    if isinstance(val, bool):
        return "ok"  # False is a valid extracted state for checkboxes
    if val is None:
        return "blank"
    if isinstance(val, str) and not val.strip():
        return "blank"
    return "ok"


def context_flags(form) -> set[str]:
    flags = {"always", "optional"}
    if getattr(form, "skipped_unreadable", False):
        return flags
    box36 = (getattr(form, "box36_date_transferred", "") or "").strip()
    if box36:
        flags.add("completed_transfer")
    if getattr(form, "box28_nfa_exempt", False):
        flags.add("nfa")
    else:
        flags.add("nics_path")
    if getattr(form, "box29_permit_exempt", False):
        flags.add("cwp")
        flags.discard("nics_path")
    if getattr(form, "box27d_used", False) or (getattr(form, "box27c_response", "") or "").upper() == "DELAYED":
        flags.add("delayed_path")
    if getattr(form, "box27d_under21_delay_notice", False):
        flags.add("under21_delay")
    if getattr(form, "citizenship_other_country", "") and not getattr(form, "citizenship_usa", True):
        flags.add("alien")
    return flags


def assess_parse_coverage(form) -> list[CoverageItem]:
    ctx = context_flags(form)
    items = []
    for attr, label, section, when in FIELD_INVENTORY:
        if when not in ctx and when not in ("always", "optional"):
            continue
        status = _is_blank(form, attr)
        items.append(CoverageItem(attr, label, section, status, when))
    return items


def coverage_gaps(form, *, include_optional: bool = False) -> list[CoverageItem]:
    gaps = []
    for item in assess_parse_coverage(form):
        if item.status == "ok":
            continue
        if item.required_when == "optional" and not include_optional:
            continue
        gaps.append(item)
    return gaps


def coverage_summary(form) -> dict:
    items = assess_parse_coverage(form)
    gaps = [i for i in items if i.status != "ok" and i.required_when != "optional"]
    return {
        "checked": len(items),
        "ok": sum(1 for i in items if i.status == "ok"),
        "gaps": [
            {"attr": i.attr, "label": i.label, "section": i.section, "status": i.status}
            for i in gaps
        ],
    }
