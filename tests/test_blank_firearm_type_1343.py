"""v1.3.43 — blank Section A firearm type is a Potential Error."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "parsers"))
sys.path.insert(0, str(ROOT / "config"))

from audit_engine import run_audit  # noqa: E402
from form4473_parser import Form4473, FirearmLine  # noqa: E402
from ad_book_parser import ADRecord  # noqa: E402


class BlankFirearmType(unittest.TestCase):
    def _completed(self, **kwargs):
        f = Form4473()
        f.source_filename = "PF1.pdf"
        f.transaction_number = "PF1001"
        f.last_name = "DOE"
        f.first_name = "JANE"
        f.birth_date = "01/01/1990"
        f.state = "AZ"
        f.box23_certification_date = "01/15/2026"
        f.box27a_date_transmitted = "01/15/2026"
        f.box27b_ntn = "12345ABC"
        f.box27c_response = "Proceed"
        f.box34_seller_name = "Clerk"
        f.box36_date_transferred = "01/15/2026"
        f.total_firearms = "one"
        f.firearms = [
            FirearmLine(
                serial_number="S1",
                firearm_type="",
                manufacturer="X",
                model="Y",
                caliber="9",
            )
        ]
        f.category_handgun = True
        f.box26a_id_type = "DRIVER LICENSE"
        f.box26a_id_number = "D1234567"
        f.box26a_id_expiration = "01/01/2030"
        f.citizenship_usa = True
        for k, v in kwargs.items():
            setattr(f, k, v)
        return f

    def test_blank_type_flags_potential_error(self):
        form = self._completed()
        result = run_audit(form, [], business_state="AZ")
        hits = [f for f in result.findings if f.code == "firearm_type_blank"]
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0].severity, "potential_error")

    def test_populated_type_no_flag(self):
        form = self._completed(
            firearms=[
                FirearmLine(
                    serial_number="S1",
                    firearm_type="Pistol",
                    manufacturer="X",
                    model="Y",
                    caliber="9",
                )
            ]
        )
        result = run_audit(form, [], business_state="AZ")
        codes = [f.code for f in result.findings]
        self.assertNotIn("firearm_type_blank", codes)

    def test_blank_with_ad_also_blank_still_flags(self):
        form = self._completed()
        ad = [
            ADRecord(
                serial_number="S1",
                manufacturer="X",
                model="Y",
                caliber="9",
                firearm_type="",
                disposition_date="01/15/2026",
                disposition_name="DOE JANE",
            )
        ]
        result = run_audit(form, ad, business_state="AZ")
        codes = [f.code for f in result.findings]
        self.assertIn("firearm_type_blank", codes)


if __name__ == "__main__":
    unittest.main()
