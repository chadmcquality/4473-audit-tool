"""v1.3.33: A&D reconciliation must agree with per-form audit pairing.

Regression: a form can show GOOD / Open A&D while its A&D row still appeared
under "No Matching 4473" because batch matching required an exact date only.
"""
import unittest
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "parsers"))
sys.path.insert(0, str(ROOT / "config"))

from ad_book_parser import ADRecord  # noqa: E402
from audit_engine import run_audit  # noqa: E402
from batch_summary import build_batch_summary  # noqa: E402
from form4473_parser import Form4473, FirearmLine  # noqa: E402


def _form(**kw):
    defaults = dict(
        last_name="LACKEY", first_name="BAYLOR", middle_name="CORBAN",
        address_number_street="31515 N 44TH ST", city="CAVE CREEK",
        state="AZ", zip_code="85331", box27c_response="Proceed",
    )
    defaults.update(kw)
    return Form4473(**defaults)


class AD4473MatchAlignmentTests(unittest.TestCase):
    def test_screenshot_serial_exact_dates_match(self):
        form = _form(
            transaction_number="PF300014616",
            source_filename="PF300014616.pdf",
            source_path="/tmp/PF300014616.pdf",
            box36_date_transferred="9/17/2026",
            firearms=[FirearmLine(
                manufacturer="BAIKAL K.B.I.", model="IJ-70",
                serial_number="J044449", firearm_type="PISTOL",
                caliber="9MM MAKAROV",
            )],
        )
        ad = ADRecord(
            manufacturer="BAIKAL K.B.I.", model="IJ-70", serial_number="J044449",
            firearm_type="Pistol", caliber="9MM MAKAROV",
            disposition_date="9/17/2026",
            disposition_name="BAYLOR CORBAN LACKEY",
            disposition_address="31515 N 44TH ST, CAVE CREEK AZ 85331",
            source_page=25, source_row=1,
        )
        result = run_audit(form, [ad])
        summary = build_batch_summary([ad], [result], [form])
        self.assertEqual(summary.ad_no_matching_4473, 0)
        self.assertEqual(summary.ad_disposed_via_4473, 1)
        self.assertTrue(result.matched_ad_keys)

    def test_date_mismatch_no_longer_orphans_ad_when_form_linked(self):
        form = _form(
            transaction_number="PF2",
            source_filename="PF2.pdf",
            source_path="/tmp/PF2.pdf",
            last_name="DOE", first_name="JOHN", middle_name="",
            address_number_street="1 MAIN", city="PHOENIX", zip_code="85001",
            box36_date_transferred="9/18/2026",
            firearms=[FirearmLine(
                manufacturer="SIG SAUER INC.", model="P365 X",
                serial_number="66E993934", firearm_type="PISTOL",
                caliber="9MMX19",
            )],
        )
        ad = ADRecord(
            manufacturer="SIG SAUER INC.", model="P365 X",
            serial_number="66E993934", firearm_type="Pistol", caliber="9MMX19",
            disposition_date="9/17/2026", disposition_name="JOHN DOE",
            disposition_address="1 MAIN PHOENIX AZ 85001",
            source_page=1, source_row=1,
        )
        result = run_audit(form, [ad])
        self.assertIsNotNone(result.matched_ad_page)
        summary = build_batch_summary([ad], [result], [form])
        self.assertEqual(summary.ad_no_matching_4473, 0)
        self.assertEqual(summary.ad_disposed_via_4473, 1)

    def test_resale_keeps_unpaired_older_disposition(self):
        form = _form(
            transaction_number="PF300014616",
            source_filename="PF300014616.pdf",
            source_path="/tmp/PF300014616.pdf",
            box36_date_transferred="9/17/2026",
            firearms=[FirearmLine(
                manufacturer="BAIKAL K.B.I.", model="IJ-70",
                serial_number="J044449", firearm_type="PISTOL",
                caliber="9MM MAKAROV",
            )],
        )
        older = ADRecord(
            manufacturer="BAIKAL K.B.I.", model="IJ-70", serial_number="J044449",
            firearm_type="Pistol", caliber="9MM MAKAROV",
            disposition_date="6/01/2026", disposition_name="SOMEONE ELSE",
            disposition_address="1 A ST PHOENIX AZ 85001",
            source_page=1, source_row=1,
        )
        current = ADRecord(
            manufacturer="BAIKAL K.B.I.", model="IJ-70", serial_number="J044449",
            firearm_type="Pistol", caliber="9MM MAKAROV",
            disposition_date="9/17/2026",
            disposition_name="BAYLOR CORBAN LACKEY",
            disposition_address="31515 N 44TH ST, CAVE CREEK AZ 85331",
            source_page=25, source_row=1,
        )
        result = run_audit(form, [older, current])
        summary = build_batch_summary([older, current], [result], [form])
        self.assertEqual(summary.ad_disposed_via_4473, 1)
        self.assertEqual(summary.ad_no_matching_4473, 1)
        self.assertEqual(summary.missing_4473_detail[0]["disposition_date"], "6/01/2026")
        self.assertIn("already paired to a different A&D line", summary.missing_4473_detail[0]["reason"])
        self.assertIn("not a second 4473", summary.missing_4473_detail[0]["reason"])


if __name__ == "__main__":
    unittest.main()
