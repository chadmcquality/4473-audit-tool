"""v1.3.36: shared PII-free activity ledger + range coverage."""
import json
import tempfile
import unittest
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "parsers"))
sys.path.insert(0, str(ROOT / "config"))

from activity_ledger import (  # noqa: E402
    write_activity_event,
    write_incoming_event,
    write_outgoing_verification_event,
    write_bulk_audit_event,
    load_activity_events,
    build_range_coverage,
    PRIVACY_NOTE,
)
from ad_book_parser import ADRecord  # noqa: E402
from form4473_parser import Form4473, FirearmLine  # noqa: E402
from batch_summary import BatchSummary  # noqa: E402


class ActivityLedgerTests(unittest.TestCase):
    def test_incoming_event_has_no_customer_pii_keys(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write_incoming_event(
                tmp, "PF3", "JD",
                [{"name": "Rack gun", "expected": "ABC123", "entered": "ABC123", "match": True}],
            )
            self.assertIsNotNone(path)
            data = json.loads(path.read_text(encoding="utf-8"))
            blob = json.dumps(data).lower()
            for banned in ("address", "dob", "ssn", "upin", "buyer", "driver", "license"):
                self.assertNotIn(banned, blob)
            self.assertEqual(data["privacy"], PRIVACY_NOTE)
            self.assertEqual(data["direction"], "in")
            self.assertEqual(data["firearms"][0]["serial"], "ABC123")

    def test_range_coverage_flags_missing_incoming_and_outgoing(self):
        with tempfile.TemporaryDirectory() as tmp:
            today = date.today()
            today_s = today.strftime("%m/%d/%Y")
            write_incoming_event(
                tmp, "PF3", "AB",
                [{"name": "", "expected": "IN111", "entered": "IN111", "match": True}],
            )
            write_outgoing_verification_event(
                tmp,
                store="PF3",
                mode="single",
                verifications=[{
                    "type": "serial",
                    "txn": "PF1",
                    "date": today_s,
                    "serial_on_4473": "OUT222",
                    "match": True,
                    "employee": "CD",
                    "firearm_desc": "GLOCK 19",
                }],
            )
            events = load_activity_events(tmp)["events"]
            ads = [
                ADRecord(
                    serial_number="IN111", manufacturer="GLOCK", model="19",
                    receipt_date=today_s, disposition_date="12/15/2026",
                    disposition_name="SOME BUYER", disposition_address="1 MAIN",
                ),
                ADRecord(
                    serial_number="IN999", manufacturer="RUGER", model="10/22",
                    receipt_date=today_s, disposition_date="",
                    disposition_name="", disposition_address="",
                ),
                ADRecord(
                    serial_number="OUT222", manufacturer="SIG", model="P365",
                    receipt_date="11/01/2026", disposition_date=today_s,
                    disposition_name="OTHER BUYER",
                    disposition_address="2 MAIN",
                ),
                ADRecord(
                    serial_number="OUT333", manufacturer="S&W", model="MP",
                    receipt_date="11/01/2026", disposition_date=today_s,
                    disposition_name="THIRD", disposition_address="3 MAIN",
                ),
            ]
            report = build_range_coverage(
                events, start=today, end=today, ad_records=ads
            )
            self.assertEqual(report["acquired_checked_count"], 1)
            self.assertEqual(len(report["acquired_missing_check"]), 1)
            self.assertEqual(report["acquired_missing_check"][0]["serial"], "IN999")
            self.assertEqual(report["disposed_checked_count"], 1)
            self.assertEqual(len(report["disposed_missing_audit"]), 1)
            self.assertEqual(report["disposed_missing_audit"][0]["serial"], "OUT333")

    def test_bulk_event_skips_blank_box36(self):
        with tempfile.TemporaryDirectory() as tmp:
            forms = [
                Form4473(
                    transaction_number="PF_OK",
                    box36_date_transferred="12/10/2026",
                    firearms=[FirearmLine(serial_number="S1", manufacturer="A", model="B")],
                ),
                Form4473(
                    transaction_number="PF_BLANK",
                    box36_date_transferred="",
                    firearms=[FirearmLine(serial_number="S2", manufacturer="A", model="B")],
                ),
            ]
            summary = BatchSummary(ad_date_range="12/01/2026 - 12/10/2026", total_4473_processed=2)
            path = write_bulk_audit_event(tmp, store="PF3", summary=summary, forms=forms, report_name="x.html")
            data = json.loads(path.read_text(encoding="utf-8"))
            serials = [g["serial"] for g in data["firearms"]]
            self.assertEqual(serials, ["S1"])

    def test_unset_folder_is_noop(self):
        self.assertIsNone(write_activity_event("", event_type="x", direction="in"))


if __name__ == "__main__":
    unittest.main()
