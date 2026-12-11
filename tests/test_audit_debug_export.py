"""Smoke test for privacy-scrubbed audit debug export (v1.3.34+)."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "parsers"))
sys.path.insert(0, str(ROOT / "config"))

from ad_book_parser import ADRecord  # noqa: E402
import batch_summary as bs  # noqa: E402
from audit_debug_export import build_audit_debug_export  # noqa: E402


def test_debug_export_scrubs_customer_name():
    ad = ADRecord(
        manufacturer="GLOCK",
        model="19",
        serial_number="ABC12345",
        disposition_date="02/15/2024",
        disposition_name="JANE DOE",
        source_page=1,
        source_row=1,
    )
    form = SimpleNamespace(
        transaction_number="TXN-1",
        source_filename="4473_jane.pdf",
        source_path="/tmp/4473_jane.pdf",
        box36_date_transferred="02/15/2024",
        box27b_ntn="12345678",
        box27c_response="PROCEED",
        skipped_unreadable=False,
        outside_ad_range=False,
        is_pawn_redemption=False,
        nontransfer_watermark="",
        firearms=[
            SimpleNamespace(
                manufacturer="GLOCK",
                model="19",
                serial_number="ABC12345",
                firearm_type="Pistol",
                caliber="9mm",
            )
        ],
        total_firearms=1,
        category_handgun=True,
        category_long_gun=False,
        category_other=False,
        box28_nfa_exempt=False,
        box29_permit_exempt=False,
        box26a_id_type="",
        box26a_id_expiration="",
        box23_certification_date="02/15/2024",
        box27a_date_transmitted="02/15/2024",
        box27d_used=False,
        box27d_response="",
        box27d_response_date="",
        last_name="DOE",
        first_name="JANE",
        middle_name="",
        is_private_party_transfer=False,
    )
    result = SimpleNamespace(
        findings=[
            SimpleNamespace(
                severity="potential_error",
                code="TEST",
                box_reference="27.c",
                message="Buyer JANE DOE response check",
            )
        ],
        matched_ad_page=1,
        transaction_number="TXN-1",
        source_path="/tmp/4473_jane.pdf",
        matched_ad_keys=[
            {
                "serial": "ABC12345",
                "disposition_date": "02/15/2024",
                "source_page": 1,
                "source_row": 1,
            }
        ],
        has_matched_form4=False,
        matched_form4=None,
        status="POTENTIAL ERROR",
        scenario="",
        outside_ad_range=False,
        skipped_unreadable=False,
        unreadable_reason="",
    )
    bs.check_3310_required = lambda *a, **k: []
    summary = bs.build_batch_summary([ad], [result], [form])
    payload = build_audit_debug_export(summary, [form], [result], [ad])
    blob = json.dumps(payload)
    assert "JANE DOE" not in blob
    assert "ABC12345" in blob
    assert "findings" in payload["forms"][0]
