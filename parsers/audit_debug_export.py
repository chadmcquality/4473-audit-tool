"""
Privacy-scrubbed audit debug export.

Produces a JSON payload you can save and share for mismatch debugging.
Includes firearm / transaction / finding structure. Excludes customer PII
(names, addresses, DOB, SSN, UPIN, ID numbers, alien numbers, etc.).
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import json
import re
from typing import Any, Iterable, Optional


# Fields never copied into the export (buyer / customer identifiers).
_CUSTOMER_FORM_FIELDS = (
    "last_name", "first_name", "middle_name",
    "address_number_street", "city", "state", "zip_code", "county",
    "place_of_birth_city_state", "place_of_birth_foreign_country",
    "birth_date", "ssn", "upin", "alien_number",
    "box26a_id_number", "box26b_supplemental",
    "citizenship_other_country",
)

_REDACT = "[REDACTED]"

# Single-token values that must never be scrubbed even if they collide with a
# buyer/street fragment (was wiping "page", "valid", model substrings, etc.).
_PROTECTED_TOKENS = {
    "PAGE", "ROW", "VALID", "VOIDED", "VOID", "SCANNED", "SERIAL", "MODEL",
    "MAKE", "FORM", "AUDIT", "ERROR", "ACTUAL", "POTENTIAL", "MATCH", "DATE",
    "DISP", "ACQ", "BOOK", "RECORD", "RECORDS", "FIREARM", "PISTOL", "RIFLE",
    "SHOTGUN", "SUPPRESSOR", "SILENCER", "CALIBER", "GAUGE", "TYPE", "HINT",
    "EXACT", "REQUIRED", "LIVE", "RANGE", "HANDWRITTEN", "CORRECTION", "PDF",
    "TITANIUM", "TITANTIUM", "OBSIDIAN", "SPARROW",
}


def _basename(path: str) -> str:
    if not path:
        return ""
    try:
        return Path(path).name
    except Exception:
        return str(path).rsplit("/", 1)[-1].rsplit("\\", 1)[-1]


def _norm_token(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "")).strip()


def _collect_pii_values(forms: list, ad_records: Optional[list]) -> list[str]:
    """Gather concrete customer strings to scrub out of free-text findings."""
    values: list[str] = []
    for form in forms or []:
        for field in _CUSTOMER_FORM_FIELDS:
            val = _norm_token(getattr(form, field, "") or "")
            # Skip tiny / protected tokens so scrubbing does not wipe
            # structural words like "page" or 2-letter state codes.
            if len(val) >= 4 and val.upper() not in _PROTECTED_TOKENS:
                values.append(val)
        # Full-name variants often appear in finding text.
        parts = [
            _norm_token(getattr(form, "last_name", "")),
            _norm_token(getattr(form, "first_name", "")),
            _norm_token(getattr(form, "middle_name", "")),
        ]
        parts = [p for p in parts if p]
        if len(parts) >= 2:
            values.append(" ".join(parts))
            values.append(f"{parts[0]}, {' '.join(parts[1:])}")
            values.append(f"{parts[1]} {parts[0]}")
    for r in ad_records or []:
        for field in ("disposition_name", "disposition_address", "receipt_source"):
            val = _norm_token(getattr(r, field, "") or "")
            if len(val) >= 4 and val.upper() not in _PROTECTED_TOKENS:
                values.append(val)
    # Longest first so multi-word names redact before fragments.
    uniq = sorted({v for v in values if v}, key=len, reverse=True)
    return uniq


def _scrub_text(text: str, pii_values: Iterable[str]) -> str:
    if not text:
        return ""
    out = str(text)
    for val in pii_values:
        if not val:
            continue
        if val.upper() in _PROTECTED_TOKENS:
            continue
        # Multi-word: literal replace. Single token: word-boundary only so
        # name fragments cannot eat insides of words like TITANIUM / valid.
        if " " in val or "," in val:
            pattern = re.compile(re.escape(val), re.IGNORECASE)
        else:
            if len(val) < 4:
                continue
            pattern = re.compile(r"\b" + re.escape(val) + r"\b", re.IGNORECASE)
        out = pattern.sub(_REDACT, out)
    # Extra safety for SSN-like patterns only (do not eat firearm serials).
    out = re.sub(r"\b\d{3}-\d{2}-\d{4}\b", _REDACT, out)
    return out


def _firearm_dict(fl) -> dict:
    return {
        "manufacturer": getattr(fl, "manufacturer", "") or "",
        "model": getattr(fl, "model", "") or "",
        "serial_number": getattr(fl, "serial_number", "") or "",
        "firearm_type": getattr(fl, "firearm_type", "") or "",
        "caliber": getattr(fl, "caliber", "") or "",
    }


def _finding_dict(finding, pii_values: list[str]) -> dict:
    return {
        "severity": getattr(finding, "severity", "") or "",
        "code": getattr(finding, "code", "") or "",
        "box_reference": getattr(finding, "box_reference", "") or "",
        "message": _scrub_text(getattr(finding, "message", "") or "", pii_values),
    }


def _matched_ad_key_public(key: dict) -> dict:
    return {
        "serial": key.get("serial") or "",
        "disposition_date": key.get("disposition_date") or "",
        "source_page": key.get("source_page") or 0,
        "source_row": key.get("source_row") or 0,
        # disposition_name intentionally omitted (customer PII)
    }


def build_audit_debug_export(
    summary,
    forms: list,
    results: list,
    ad_records: Optional[list] = None,
    *,
    version: str = "",
    report_identity: str = "",
    ad_path: str = "",
) -> dict[str, Any]:
    """Build a shareable, customer-PII-free audit debug payload."""
    from ad_book_parser import is_dealer_disposition

    pii_values = _collect_pii_values(forms, ad_records)
    forms = forms or []
    results = results or []

    form_rows = []
    for form, result in zip(forms, results):
        findings = [
            _finding_dict(f, pii_values)
            for f in (getattr(result, "findings", None) or [])
        ]
        form_rows.append({
            "transaction_number": getattr(result, "transaction_number", None)
                or getattr(form, "transaction_number", "") or "",
            "source_filename": _basename(getattr(form, "source_filename", "") or ""),
            "status": getattr(result, "status", "") or "",
            "scenario": getattr(result, "scenario", "") or "",
            "outside_ad_range": bool(getattr(result, "outside_ad_range", False)),
            "skipped_unreadable": bool(getattr(form, "skipped_unreadable", False)),
            "unreadable_reason": getattr(form, "unreadable_reason", "") or "",
            "box23_certification_date": getattr(form, "box23_certification_date", "") or "",
            "box36_date_transferred": getattr(form, "box36_date_transferred", "") or "",
            "box27a_date_transmitted": getattr(form, "box27a_date_transmitted", "") or "",
            "box27b_ntn": getattr(form, "box27b_ntn", "") or "",
            "box27c_response": getattr(form, "box27c_response", "") or "",
            "box27d_used": bool(getattr(form, "box27d_used", False)),
            "box27d_response": getattr(form, "box27d_response", "") or "",
            "box27d_response_date": getattr(form, "box27d_response_date", "") or "",
            "category_handgun": bool(getattr(form, "category_handgun", False)),
            "category_long_gun": bool(getattr(form, "category_long_gun", False)),
            "category_other": bool(getattr(form, "category_other", False)),
            "box28_nfa_exempt": bool(getattr(form, "box28_nfa_exempt", False)),
            "box29_permit_exempt": bool(getattr(form, "box29_permit_exempt", False)),
            # ID type only (not number); helps debug ID-rule issues without PII.
            "box26a_id_type": getattr(form, "box26a_id_type", "") or "",
            "box26a_id_expiration": getattr(form, "box26a_id_expiration", "") or "",
            "nontransfer_watermark": bool(getattr(form, "nontransfer_watermark", False)),
            "is_pawn_redemption": bool(getattr(form, "is_pawn_redemption", False)),
            "is_private_party_transfer": bool(getattr(form, "is_private_party_transfer", False)),
            "total_firearms": getattr(form, "total_firearms", "") or "",
            "firearms": [_firearm_dict(fl) for fl in (getattr(form, "firearms", None) or [])],
            "matched_ad_page": getattr(result, "matched_ad_page", None),
            "matched_ad_keys": [
                _matched_ad_key_public(k)
                for k in (getattr(result, "matched_ad_keys", None) or [])
            ],
            "has_matched_form4": bool(getattr(result, "matched_form4", None)),
            "findings": findings,
            "actual_error_count": sum(
                1 for f in findings if f.get("severity") == "actual_error"
            ),
            "potential_error_count": sum(
                1 for f in findings if f.get("severity") == "potential_error"
            ),
        })

    ad_rows = []
    for r in ad_records or []:
        ad_rows.append({
            "manufacturer": getattr(r, "manufacturer", "") or "",
            "model": getattr(r, "model", "") or "",
            "serial_number": getattr(r, "serial_number", "") or "",
            "firearm_type": getattr(r, "firearm_type", "") or "",
            "caliber": getattr(r, "caliber", "") or "",
            "receipt_date": getattr(r, "receipt_date", "") or "",
            "disposition_date": getattr(r, "disposition_date", "") or "",
            "source_page": getattr(r, "source_page", 0) or 0,
            "source_row": getattr(r, "source_row", 0) or 0,
            "voided": bool(getattr(r, "voided", False)),
            "is_dealer_disposition": bool(is_dealer_disposition(r)),
            "has_disposition_name": bool(_norm_token(getattr(r, "disposition_name", ""))),
            "has_disposition_address": bool(_norm_token(getattr(r, "disposition_address", ""))),
            "has_receipt_source": bool(_norm_token(getattr(r, "receipt_source", ""))),
            # customer name/address intentionally omitted
        })

    unmatched = []
    for d in getattr(summary, "missing_4473_detail", None) or []:
        unmatched.append({
            "serial": d.get("serial") or "",
            "manufacturer": d.get("manufacturer") or "",
            "model": d.get("model") or "",
            "caliber": d.get("caliber") or "",
            "type": d.get("type") or "",
            "receipt_date": d.get("receipt_date") or "",
            "disposition_date": d.get("disposition_date") or "",
            "source_page": d.get("source_page"),
            "source_row": d.get("source_row"),
            "reason": _scrub_text(d.get("reason") or "", pii_values),
            # disposition_name / address / full_line with address omitted
            "full_line_firearm": (
                f"{d.get('manufacturer') or '—'} | {d.get('model') or '—'} | "
                f"SN {d.get('serial') or '—'} | {d.get('type') or '—'} | "
                f"{d.get('caliber') or '—'} || "
                f"Acq {d.get('receipt_date') or '—'} || "
                f"Disp {d.get('disposition_date') or '—'} || "
                f"A&D p.{d.get('source_page') or '?'} row {d.get('source_row') or '?'}"
            ),
        })

    summary_block = {
        "ad_date_range": getattr(summary, "ad_date_range", "") or "",
        "total_ad_lines": getattr(summary, "total_ad_lines", 0) or 0,
        "ad_firearms_disposed": getattr(summary, "ad_firearms_disposed", 0) or 0,
        "ad_disposed_via_4473": getattr(summary, "ad_disposed_via_4473", 0) or 0,
        "ad_disposed_to_dealer": getattr(summary, "ad_disposed_to_dealer", 0) or 0,
        "ad_no_matching_4473": getattr(summary, "ad_no_matching_4473", 0) or 0,
        "total_4473_files_provided": getattr(summary, "total_4473_files_provided", 0) or 0,
        "total_4473_processed": getattr(summary, "total_4473_processed", 0) or 0,
        "total_handwritten_skipped": getattr(summary, "total_handwritten_skipped", 0) or 0,
        "good_count": getattr(summary, "good_count", 0) or 0,
        "forms_with_actual_errors": getattr(summary, "forms_with_actual_errors", 0) or 0,
        "forms_with_potential_errors": getattr(summary, "forms_with_potential_errors", 0) or 0,
        "not_transferred_count": getattr(summary, "not_transferred_count", 0) or 0,
        "outside_ad_range_count": getattr(summary, "outside_ad_range_count", 0) or 0,
        "nfa_forms_count": getattr(summary, "nfa_forms_count", 0) or 0,
        "form4_count": getattr(summary, "form4_count", 0) or 0,
        "form3310_count": getattr(summary, "form3310_count", 0) or 0,
        "extra_4473_no_ad_match_count": len(getattr(summary, "extra_4473_no_ad_match", None) or []),
        "extra_4473_no_ad_match": list(getattr(summary, "extra_4473_no_ad_match", None) or []),
        "duplicate_ad_entry_count": len(getattr(summary, "duplicate_ad_entries", None) or []),
        "duplicate_ad_entries": [
            _scrub_text(x, pii_values)
            for x in (getattr(summary, "duplicate_ad_entries", None) or [])
        ],
        "duplicate_ntn_numbers": list(getattr(summary, "duplicate_ntn_numbers", None) or []),
        "failed_pdfs": [
            {"file": _basename(p), "reason": reason}
            for p, reason in (getattr(summary, "failed_pdfs", None) or [])
        ],
    }

    return {
        "export_type": "audit_debug_scrubbed",
        "privacy": {
            "customer_pii_excluded": True,
            "excluded": [
                "buyer name", "buyer address", "city/state/zip/county",
                "DOB", "SSN", "UPIN", "ID number", "alien number",
                "A&D disposition name/address", "A&D receipt source text",
                "full local file paths",
            ],
            "included": [
                "transaction numbers", "NTN", "firearm make/model/serial/type/caliber",
                "transfer/disposition dates", "A&D page/row", "statuses",
                "finding codes/severities with scrubbed messages",
                "summary counts", "match keys (serial/date/page/row)",
            ],
            "note": (
                "Share this file for mismatch debugging. Customer identity fields "
                "are omitted; firearm and audit structure are kept."
            ),
        },
        "meta": {
            "version": version or "",
            "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "report_identity": report_identity or "",
            "ad_book_filename": _basename(ad_path),
        },
        "summary": summary_block,
        "unmatched_ad_no_4473": unmatched,
        "forms": form_rows,
        "ad_records": ad_rows,
    }


def write_audit_debug_export(payload: dict, output_path: str) -> str:
    """Write JSON to disk; returns the path written."""
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return str(path)


def build_and_write_audit_debug_export(
    summary,
    forms: list,
    results: list,
    output_path: str,
    ad_records: Optional[list] = None,
    **kwargs,
) -> tuple[dict, str]:
    payload = build_audit_debug_export(
        summary, forms, results, ad_records=ad_records, **kwargs
    )
    written = write_audit_debug_export(payload, output_path)
    return payload, written
