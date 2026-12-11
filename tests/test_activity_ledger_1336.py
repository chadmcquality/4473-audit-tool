"""v1.3.36: PII-free activity ledger + range coverage."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "parsers"))
sys.path.insert(0, str(ROOT / "config"))
sys.path.insert(0, str(ROOT))

from activity_ledger import (  # noqa: E402
    PII_KEYS,
    build_range_coverage,
    load_activity_events,
    scrub_pii,
    write_activity_event,
    write_bulk_audit_event,
    write_ffl_verify_event,
    write_incoming_event,
    write_outgoing_verification_event,
)


def _assert_no_pii(obj):
    if isinstance(obj, dict):
        for k, v in obj.items():
            assert str(k).lower() not in {p.lower() for p in PII_KEYS}, f"PII key present: {k}"
            assert k not in PII_KEYS, f"PII key present: {k}"
            _assert_no_pii(v)
    elif isinstance(obj, list):
        for item in obj:
            _assert_no_pii(item)


def test_scrub_and_write_have_no_pii_keys(tmp_path):
    payload = {
        "buyer_name": "JANE DOE",
        "address": "1 Main St",
        "dob": "01/01/1990",
        "ssn": "123-45-6789",
        "upin": "U123",
        "id_number": "D1234567",
        "serials": ["ABC123"],
        "make": "GLOCK",
        "model": "19",
        "txn": "TXN-1",
        "pass": True,
        "initials": "CM",
    }
    cleaned = scrub_pii(payload)
    assert "buyer_name" not in cleaned
    assert "ssn" not in cleaned
    assert cleaned["serials"] == ["ABC123"]

    ok = write_activity_event(
        str(tmp_path),
        "outgoing_verification",
        payload,
        store_name="PF1",
    )
    assert ok is True
    files = list(tmp_path.glob("activity_*.json"))
    assert len(files) == 1
    data = json.loads(files[0].read_text(encoding="utf-8"))
    _assert_no_pii(data)
    assert data["store"] == "PF1"
    assert "ABC123" in data["serials"]
    assert "computer" in data
    assert "timestamp" in data


def test_unset_folder_is_noop():
    assert write_activity_event("", "incoming", {"serials": ["X"]}) is False
    assert write_incoming_event("", items=[{"serial": "X", "match": True}]) is False
    assert write_outgoing_verification_event("", verifications=[{"serial": "X"}]) is False
    assert write_bulk_audit_event("", forms=[]) is False
    assert write_ffl_verify_event("", verifications=[{"serial": "X"}]) is False
    assert load_activity_events("") == []


def test_bulk_skips_blank_box36(tmp_path):
    forms = [
        SimpleNamespace(
            transaction_number="TXN-BLANK",
            box36_date_transferred="",
            firearms=[
                SimpleNamespace(manufacturer="GLOCK", model="19", serial_number="SKIPME")
            ],
        ),
        SimpleNamespace(
            transaction_number="TXN-OK",
            box36_date_transferred="03/01/2024",
            firearms=[
                SimpleNamespace(manufacturer="SIG", model="P320", serial_number="KEEPME")
            ],
        ),
    ]
    assert write_bulk_audit_event(str(tmp_path), store_name="PF2", forms=forms) is True
    events = load_activity_events(str(tmp_path))
    assert len(events) == 1
    serials = events[0].get("serials") or []
    assert "KEEPME" in serials
    assert "SKIPME" not in serials
    _assert_no_pii(events[0])


def test_coverage_missing_in_and_out(tmp_path):
    # Incoming covers IN1 only; outgoing covers OUT1 only.
    assert write_incoming_event(
        str(tmp_path),
        store_name="PF1",
        initials="AB",
        items=[{"serial": "IN1", "entered": "IN1", "match": True}],
    )
    # Force event_date onto known days via raw write for OUT coverage date alignment
    write_activity_event(
        str(tmp_path),
        "outgoing_verification",
        {
            "serials": ["OUT1"],
            "items": [{"serial": "OUT1", "match": True}],
            "event_date": "2024-03-15",
            "timestamp": "2024-03-15 10:00:00",
        },
        store_name="PF1",
    )
    # Patch the incoming file event_date as well
    for f in tmp_path.glob("activity_incoming_*.json"):
        data = json.loads(f.read_text(encoding="utf-8"))
        data["event_date"] = "2024-03-10"
        data["timestamp"] = "2024-03-10 09:00:00"
        f.write_text(json.dumps(data), encoding="utf-8")

    ad_records = [
        SimpleNamespace(
            serial_number="IN1",
            receipt_date="03/10/2024",
            disposition_date="",
            disposition_name="",
            disposition_address="",
            manufacturer="GLOCK",
            model="19",
            voided=False,
        ),
        SimpleNamespace(
            serial_number="IN_MISSING",
            receipt_date="03/11/2024",
            disposition_date="",
            disposition_name="",
            disposition_address="",
            manufacturer="SW",
            model="MP",
            voided=False,
        ),
        SimpleNamespace(
            serial_number="OUT1",
            receipt_date="01/01/2024",
            disposition_date="03/15/2024",
            disposition_name="JANE DOE",
            disposition_address="1 Main",
            manufacturer="SIG",
            model="P365",
            voided=False,
        ),
        SimpleNamespace(
            serial_number="OUT_MISSING",
            receipt_date="01/02/2024",
            disposition_date="03/16/2024",
            disposition_name="JOHN SMITH",
            disposition_address="2 Main",
            manufacturer="RUG",
            model="SEC",
            voided=False,
        ),
        # Dealer disposition should not count as buyer out
        SimpleNamespace(
            serial_number="DEALER1",
            receipt_date="01/03/2024",
            disposition_date="03/16/2024",
            disposition_name="OTHER FFL 1-23-456-78-9A-12345",
            disposition_address="FFL #1-23-456-78-9A-12345",
            manufacturer="GLOCK",
            model="17",
            voided=False,
        ),
    ]

    events = load_activity_events(str(tmp_path))
    coverage = build_range_coverage(events, "03/01/2024", "03/31/2024", ad_records=ad_records)

    missing_in = {r["serial"] for r in coverage["missing_in"]}
    missing_out = {r["serial"] for r in coverage["missing_out"]}
    covered_in = {r["serial"] for r in coverage["covered_in"]}
    covered_out = {r["serial"] for r in coverage["covered_out"]}

    assert "IN1" in covered_in
    assert "IN_MISSING" in missing_in
    assert "OUT1" in covered_out
    assert "OUT_MISSING" in missing_out
    assert "DEALER1" not in missing_out
    assert "DEALER1" not in covered_out

    # Coverage output itself must not leak A&D buyer PII fields
    for row in coverage["missing_in"] + coverage["missing_out"]:
        assert "disposition_name" not in row
        assert "buyer_name" not in row
        assert "address" not in row
