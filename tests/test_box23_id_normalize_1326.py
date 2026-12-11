"""v1.3.26: Box 23 layout-tolerant extraction + ID type spacing normalization."""
import unittest

from form4473_parser import (
    normalize_id_type_text,
    _extract_mdy_near_label,
    Form4473,
    FirearmLine,
)
from audit_engine import run_audit


class IdTypeNormalize(unittest.TestCase):
    def test_letter_spacing_and_variants(self):
        self.assertEqual(normalize_id_type_text("AZ D N L"), "AZ DL")
        self.assertEqual(normalize_id_type_text("AZ STATE IS N SUED ID"), "AZ STATE ISSUED ID")
        self.assertEqual(normalize_id_type_text("US PASSP N ORT"), "USA PASSPORT")
        self.assertEqual(normalize_id_type_text("arizona driver's license"), "ARIZONA DRIVER LICENSE")
        self.assertEqual(normalize_id_type_text("AZ Drivers Licence"), "AZ DRIVER LICENSE")
        self.assertEqual(normalize_id_type_text("AZ DL"), "AZ DL")

    def test_spaced_id_no_longer_actual_error(self):
        f = Form4473(
            box26a_id_type="AZ D N L",
            box26a_id_number="A" * 8,
            box26a_id_expiration="1/1/2030",
            box23_certification_date="1/2/2026",
            box27a_date_transmitted="1/2/2026",
            box36_date_transferred="1/2/2026",
            box27c_response="Proceed",
            state="AZ",
            last_name="DOE",
            first_name="JANE",
            firearms=[FirearmLine(serial_number="S1", manufacturer="A", model="B",
                                  firearm_type="RIFLE", caliber="22")],
        )
        r = run_audit(f, [], business_state="AZ")
        self.assertFalse(any(x.code == "id_type_unrecognized" for x in r.findings),
                         [x.code for x in r.findings])


class Box23Extract(unittest.TestCase):
    def test_shared_line_with_box22(self):
        text = (
            "22. Transferee's/Buyer's Signature 23. Certification Date\n"
            "Month Day Year\n"
            "8 11 2026\n"
            "Section C - Must Be Completed By Transferor/Seller\n"
            "24. Category\n"
        )
        self.assertEqual(_extract_mdy_near_label(
            text, r"23\.\s*Certification Date", r"\n\s*Section C\b|\n\s*24\."
        ), "8/11/2026")

    def test_watermark_prefix_on_month(self):
        text = (
            "22. Signature 23. Certification Date\n"
            "AMonth Day Year\n"
            "7 16 2025\n"
            "Section C - Must Be Completed\n"
            "24. Category\n"
        )
        self.assertEqual(_extract_mdy_near_label(
            text, r"23\.\s*Certification Date", r"\n\s*Section C\b|\n\s*24\."
        ), "7/16/2025")

    def test_blank_23_with_36_is_parse_failure_not_actual_mismatch(self):
        f = Form4473(
            box23_certification_date="",
            box27a_date_transmitted="1/2/2026",
            box36_date_transferred="1/2/2026",
            box34_seller_name="SELLER NAME",
            box27c_response="Proceed",
            last_name="DOE",
            first_name="JANE",
            firearms=[FirearmLine(serial_number="S1", manufacturer="A", model="B",
                                  firearm_type="RIFLE", caliber="22")],
        )
        r = run_audit(f, [], business_state="AZ")
        self.assertTrue(any(x.code == "box23_parse_failure" for x in r.findings))
        self.assertFalse(any(
            x.code == "date_mismatch_required_scenario" and x.severity == "actual_error"
            for x in r.findings
        ), [ (x.code, x.severity) for x in r.findings ])


if __name__ == "__main__":
    unittest.main()
