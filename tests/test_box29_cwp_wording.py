"""Box 29 permit wording: state alone is invalid; state + CWP required."""
import unittest

from form4473_parser import Form4473, FirearmLine
from audit_engine import run_audit, _box29_permit_wording_valid


class Box29CwpWording(unittest.TestCase):
    def test_wording_matrix_az(self):
        self.assertFalse(_box29_permit_wording_valid("ARIZONA", "AZ"))
        self.assertFalse(_box29_permit_wording_valid("AZ", "AZ"))
        self.assertFalse(_box29_permit_wording_valid("CWP", "AZ"))
        self.assertFalse(_box29_permit_wording_valid("AZ CCW", "AZ"))
        self.assertTrue(_box29_permit_wording_valid("AZ CWP", "AZ"))
        self.assertTrue(_box29_permit_wording_valid("CWP ARIZONA", "AZ"))
        self.assertTrue(_box29_permit_wording_valid("ARIZONA CONCEALED WEAPONS PERMIT", "AZ"))

    def test_arizona_only_is_actual_error(self):
        f = Form4473(
            box29_permit_exempt=True,
            box29_permit_type="ARIZONA",
            box29_permit_number="X" * 8,
            box29_permit_expiration="2/25/2030",
            box23_certification_date="1/2/2026",
            box36_date_transferred="1/2/2026",
            last_name="DOE",
            first_name="JANE",
            firearms=[FirearmLine(
                serial_number="S1", manufacturer="A", model="B",
                firearm_type="PISTOL", caliber="9",
            )],
        )
        result = run_audit(f, [], business_state="AZ")
        hits = [x for x in result.findings if x.code == "box29_invalid_permit_type"]
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0].severity, "actual_error")
        self.assertEqual(result.status, "ACTUAL ERROR")


if __name__ == "__main__":
    unittest.main()
