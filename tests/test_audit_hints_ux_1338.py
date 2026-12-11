"""v1.3.38: near-serial hints, scrubber fix, skipped-scan hints, coverage gate."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "parsers"))
sys.path.insert(0, str(ROOT / "config"))

from ad_book_parser import ADRecord  # noqa: E402
from activity_ledger import write_outgoing_verification_event, load_activity_events  # noqa: E402
from audit_debug_export import build_audit_debug_export, _scrub_text, _collect_pii_values  # noqa: E402
from audit_engine import run_audit  # noqa: E402
from batch_summary import build_batch_summary  # noqa: E402
from form4473_parser import Form4473, FirearmLine  # noqa: E402
from report_generator import generate_report  # noqa: E402
from serial_hints import find_near_serial_ad_hints, serials_similar  # noqa: E402


class NearSerialHints(unittest.TestCase):
    def test_similar_in_window(self):
        self.assertTrue(serials_similar("SOS123", "SPS123"))
        ads = [
            ADRecord(
                serial_number="SPS12345", manufacturer="RETAY", model="X",
                disposition_date="09/17/2026", source_page=10, source_row=2,
            ),
            ADRecord(
                serial_number="ZZZ999", manufacturer="OTHER", model="Y",
                disposition_date="09/17/2026", source_page=11, source_row=1,
            ),
            ADRecord(
                serial_number="SPS99999", manufacturer="FAR", model="Z",
                disposition_date="01/01/2020", source_page=1, source_row=1,
            ),
        ]
        hints = find_near_serial_ad_hints(
            "SOS12345", ads, transfer_date="09/17/2026", day_window=3,
        )
        self.assertEqual(len(hints), 1)
        self.assertEqual(hints[0]["serial"], "SPS12345")

    def test_hint_appended_when_no_exact_match(self):
        form = Form4473(
            transaction_number="T1",
            source_filename="T1.pdf",
            box36_date_transferred="09/17/2026",
            firearms=[FirearmLine(
                manufacturer="RETAY", model="X", serial_number="SOS12345",
                firearm_type="Pistol", caliber="9",
            )],
        )
        ad = ADRecord(
            manufacturer="RETAY", model="X", serial_number="SPS12345",
            firearm_type="Pistol", caliber="9",
            disposition_date="09/17/2026", source_page=4, source_row=1,
        )
        result = run_audit(form, [ad])
        msgs = " ".join(f.message for f in result.findings)
        self.assertIn("exact match still required", msgs.lower())
        self.assertIn("SPS12345", msgs)


class ScrubberFix(unittest.TestCase):
    def test_does_not_eat_page_or_model_substrings(self):
        form = Form4473(
            last_name="PAGE", first_name="VALID",
            address_number_street="1 MAIN",
            firearms=[FirearmLine(
                manufacturer="SILENCERCO", model="TITANIUM",
                serial_number="ABC12345", firearm_type="Silencer", caliber="9",
            )],
        )
        pii = _collect_pii_values([form], [])
        text = (
            "A&D page 12 row 3 — model TITANIUM is valid; "
            "serial ABC12345 unmatched"
        )
        scrubbed = _scrub_text(text, pii)
        self.assertIn("page", scrubbed.lower())
        self.assertIn("valid", scrubbed.lower())
        self.assertIn("TITANIUM", scrubbed)
        self.assertIn("ABC12345", scrubbed)

    def test_still_redacts_buyer_name(self):
        form = Form4473(
            last_name="LACKEY", first_name="BAYLOR",
            address_number_street="31515 N 44TH ST",
            firearms=[FirearmLine(
                manufacturer="GLOCK", model="19", serial_number="XY99",
                firearm_type="Pistol", caliber="9",
            )],
        )
        ad = ADRecord(
            serial_number="XY99", manufacturer="GLOCK", model="19",
            disposition_name="BAYLOR LACKEY",
            disposition_address="31515 N 44TH ST",
            disposition_date="09/17/2026",
        )
        payload = build_audit_debug_export(
            build_batch_summary([ad], [run_audit(form, [ad])], [form]),
            [form], [run_audit(form, [ad])], ad_records=[ad],
            version="v1.3.38",
        )
        blob = json.dumps(payload)
        self.assertNotIn("LACKEY", blob)
        self.assertIn("XY99", blob)


class SkippedScanHints(unittest.TestCase):
    def test_same_day_skipped_filename_on_unmatched(self):
        ad = ADRecord(
            serial_number="NOMATCH1", manufacturer="GLOCK", model="19",
            firearm_type="Pistol", caliber="9",
            disposition_date="09/17/2026", disposition_name="BUYER",
            disposition_address="1 MAIN", source_page=2, source_row=1,
        )
        skipped = Form4473(
            source_filename="scan_20260917_handwritten.pdf",
            skipped_unreadable=True,
        )
        summary = build_batch_summary([ad], [], [skipped])
        self.assertEqual(len(summary.missing_4473_detail), 1)
        detail = summary.missing_4473_detail[0]
        self.assertTrue(detail.get("skipped_file_hints"))
        self.assertIn("scan_20260917_handwritten.pdf", detail["reason"])


class UnmatchedReportUx(unittest.TestCase):
    def test_copy_bravo_and_open_ad_controls(self):
        ad = ADRecord(
            serial_number="NOMATCH2", manufacturer="SIG", model="P365",
            firearm_type="Pistol", caliber="9",
            disposition_date="09/17/2026", disposition_name="BUYER",
            disposition_address="2 MAIN", source_page=7, source_row=3,
        )
        skipped = Form4473(
            source_filename="20260917_scan.pdf",
            skipped_unreadable=True,
        )
        summary = build_batch_summary([ad], [], [skipped])
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "report.html"
            generate_report(
                summary, [skipped], [], str(out),
                ad_path="/tmp/ad.pdf", ad_records=[ad],
            )
            html = out.read_text(encoding="utf-8")
            self.assertIn("Copy for Bravo", html)
            self.assertIn("Copy Full Line", html)
            self.assertIn("Open A&amp;D page", html)
            self.assertIn("#page=7", html)
            self.assertIn("Same-day skipped scan", html)


class CoverageGate(unittest.TestCase):
    def test_no_fallback_when_serial_verify_required(self):
        with tempfile.TemporaryDirectory() as tmp:
            form = Form4473(
                transaction_number="TX1",
                box36_date_transferred="09/17/2026",
                firearms=[FirearmLine(
                    manufacturer="GLOCK", model="19", serial_number="OUT1",
                    firearm_type="Pistol", caliber="9",
                )],
            )
            path = write_outgoing_verification_event(
                tmp, store="PF3", mode="single",
                verifications=[], forms=[form],
                allow_form_fallback=False,
            )
            self.assertIsNone(path)
            path2 = write_outgoing_verification_event(
                tmp, store="PF3", mode="single",
                verifications=[], forms=[form],
                allow_form_fallback=True,
            )
            self.assertIsNotNone(path2)
            events = load_activity_events(tmp)["events"]
            self.assertEqual(len(events), 1)
            self.assertEqual(events[0]["firearms"][0]["serial"], "OUT1")


if __name__ == "__main__":
    unittest.main()
