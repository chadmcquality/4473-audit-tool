"""v1.3.33/1.3.35: A&D ↔ 4473 alignment and unmatched-reason wording."""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "parsers"))
sys.path.insert(0, str(ROOT / "config"))

from ad_book_parser import ADRecord  # noqa: E402
import batch_summary as bs  # noqa: E402


def _rec(**kwargs) -> ADRecord:
    base = dict(
        manufacturer="GLOCK",
        model="19",
        serial_number="ABC12345",
        receipt_date="01/01/2024",
        disposition_date="02/15/2024",
        disposition_name="JANE DOE",
        source_page=1,
        source_row=1,
        voided=False,
    )
    base.update(kwargs)
    return ADRecord(**base)


def _form():
    return SimpleNamespace(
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


def test_already_paired_reason_clarifies_single_4473():
    """When a ghost/extra A&D line remains, reason must not imply a second 4473."""
    live = _rec(source_page=10, source_row=2)
    ghost = _rec(source_page=2, source_row=8)
    form = _form()
    result = SimpleNamespace(
        findings=[],
        matched_ad_page=10,
        transaction_number="TXN-1",
        source_path="/tmp/4473_jane.pdf",
        matched_ad_keys=[
            {
                "serial": "ABC12345",
                "disposition_date": "02/15/2024",
                "source_page": 10,
                "source_row": 2,
            }
        ],
        has_matched_form4=False,
        matched_form4=None,
        status="GOOD",
        scenario="",
        outside_ad_range=False,
        skipped_unreadable=False,
        unreadable_reason="",
    )
    bs.check_3310_required = lambda *a, **k: []
    summary = bs.build_batch_summary([live, ghost], [result], [form])
    assert summary.ad_no_matching_4473 == 1
    assert len(summary.missing_4473_detail) == 1
    reason = summary.missing_4473_detail[0]["reason"]
    assert "Only one completed 4473 exists for this serial" in reason
    assert "already paired to a different A&D line" in reason
    assert "not a second 4473" in reason
    assert "This message does not mean a second 4473 exists" in reason
    # Old wording that implied a second form / generic duplicate-only advice
    assert "Completed 4473 with this serial already paired to another A&D disposition" not in reason


def test_matched_live_line_not_unmatched():
    live = _rec(source_page=10, source_row=2)
    form = _form()
    result = SimpleNamespace(
        findings=[],
        matched_ad_page=10,
        transaction_number="TXN-1",
        source_path="/tmp/4473_jane.pdf",
        matched_ad_keys=[
            {
                "serial": "ABC12345",
                "disposition_date": "02/15/2024",
                "source_page": 10,
                "source_row": 2,
            }
        ],
        has_matched_form4=False,
        matched_form4=None,
        status="GOOD",
        scenario="",
        outside_ad_range=False,
        skipped_unreadable=False,
        unreadable_reason="",
    )
    bs.check_3310_required = lambda *a, **k: []
    summary = bs.build_batch_summary([live], [result], [form])
    assert summary.ad_no_matching_4473 == 0
    assert summary.missing_4473_detail == []
    assert summary.ad_disposed_via_4473 == 1
