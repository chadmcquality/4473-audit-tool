"""v1.3.35: collapse parser ghost A&D clones; avoid false unmatched rows."""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "parsers"))
sys.path.insert(0, str(ROOT / "config"))

from ad_book_parser import ADRecord, dedupe_ad_records  # noqa: E402
import batch_summary as bs  # noqa: E402
from batch_summary import detect_duplicate_ad_entries  # noqa: E402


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


def _form_and_result():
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
    return form, result


def test_ghost_clones_collapse_to_highest_page_row():
    live = _rec(source_page=12, source_row=4)
    ghost_a = _rec(source_page=3, source_row=9)
    ghost_b = _rec(source_page=12, source_row=1)
    out = dedupe_ad_records([ghost_a, live, ghost_b])
    assert len(out) == 1
    assert out[0].source_page == 12
    assert out[0].source_row == 4


def test_voided_and_live_both_kept():
    live = _rec(voided=False, source_page=5, source_row=2)
    voided = _rec(voided=True, source_page=5, source_row=1)
    out = dedupe_ad_records([live, voided])
    assert len(out) == 2
    assert {(r.voided, r.source_row) for r in out} == {(False, 2), (True, 1)}


def test_different_disposition_dates_kept():
    a = _rec(disposition_date="02/15/2024", source_page=1, source_row=1)
    b = _rec(disposition_date="03/01/2024", source_page=2, source_row=1)
    out = dedupe_ad_records([a, b])
    assert len(out) == 2


def test_placeholder_serials_skipped_in_duplicate_detection():
    rows = [
        _rec(serial_number="NONE", disposition_name="A", source_page=1, source_row=1),
        _rec(serial_number="NONE", disposition_name="B", source_page=1, source_row=2),
        _rec(serial_number="N/A", disposition_name="C", source_page=2, source_row=1),
        _rec(serial_number="NA", disposition_name="D", source_page=2, source_row=2),
        _rec(serial_number="-", disposition_name="E", source_page=3, source_row=1),
        _rec(serial_number="-", disposition_name="F", source_page=3, source_row=2),
    ]
    assert detect_duplicate_ad_entries(rows) == []


def test_no_false_unmatched_after_ghost_collapse():
    """One real A&D line + ghost clone + one 4473 must not invent unmatched."""
    live = _rec(source_page=10, source_row=2)
    ghost = _rec(source_page=2, source_row=8)
    ad_records = dedupe_ad_records([ghost, live])
    assert len(ad_records) == 1

    form, result = _form_and_result()
    bs.check_3310_required = lambda *a, **k: []
    summary = bs.build_batch_summary(ad_records, [result], [form])
    assert summary.ad_no_matching_4473 == 0
    assert summary.missing_4473_detail == []
    assert summary.ad_disposed_via_4473 == 1
