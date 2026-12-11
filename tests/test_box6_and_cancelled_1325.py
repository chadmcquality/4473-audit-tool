"""v1.3.25 regressions: Box 6 spelled counts, cancelled policy, long-name match."""
import unittest
from types import SimpleNamespace

from form4473_parser import box6_word_to_int, Form4473, FirearmLine
from audit_engine import (
    detect_scenario,
    run_audit,
    _names_match,
    Finding,
)


class Box6Words(unittest.TestCase):
    def test_basic_and_compound(self):
        self.assertEqual(box6_word_to_int("ONE"), 1)
        self.assertEqual(box6_word_to_int("TEN"), 10)
        self.assertEqual(box6_word_to_int("THIRTY"), 30)
        self.assertEqual(box6_word_to_int("TWENTY ONE"), 21)
        self.assertEqual(box6_word_to_int("twenty-two"), 22)
        self.assertIsNone(box6_word_to_int(""))
        self.assertIsNone(box6_word_to_int("XYZ"))


class CancelledPolicy(unittest.TestCase):
    def _form(self, **kwargs):
        f = Form4473()
        for k, v in kwargs.items():
            setattr(f, k, v)
        return f

    def test_blank_36_is_cancelled_scenario(self):
        f = self._form(box36_date_transferred="", box27a_date_transmitted="1/2/2026",
                       box27c_response="Proceed")
        self.assertEqual(detect_scenario(f), "scenario_denied_or_cancelled")

    def test_watermark_is_cancelled_scenario(self):
        f = self._form(box36_date_transferred="", nontransfer_watermark=True,
                       box27c_response="Delayed", box27d_used=True, box27d_response="Proceed")
        self.assertEqual(detect_scenario(f), "scenario_denied_or_cancelled")

    def test_cancelled_status_not_good(self):
        f = self._form(
            box36_date_transferred="",
            box23_certification_date="1/2/2026",
            box27a_date_transmitted="1/2/2026",
            box27c_response="Proceed",
            firearms=[FirearmLine(serial_number="ABC123", manufacturer="X",
                                  model="Y", firearm_type="PISTOL", caliber="9")],
            last_name="DOE", first_name="JANE",
        )
        result = run_audit(f, [])
        self.assertEqual(result.scenario, "scenario_denied_or_cancelled")
        self.assertEqual(result.status, "NOT TRANSFERRED")
        self.assertTrue(any(x.code == "transaction_denied_or_cancelled" for x in result.findings))
        self.assertFalse(any(x.code == "serial_mismatch_ad_book" for x in result.findings))
        # Completed-transfer field audits (ID, age, etc.) must not run.
        self.assertFalse(any(x.code == "id_type_unrecognized" for x in result.findings))


class NameMatchLong(unittest.TestCase):
    def test_cyclic_and_midword_wrap(self):
        # Synthetic tokens only — no real customer names.
        form = "ALPHA BETA GAMMA DELTA SUPERCALIFRAGILISTIC"
        ad = "GAMMA DELTA SUPERCALIFRAG ILISTIC ALPHA- BETA"
        self.assertTrue(_names_match(form, ad))

    def test_firearm_count_mismatch_is_potential_not_actual(self):
        f = Form4473(
            total_firearms="ONE",
            box36_date_transferred="1/2/2026",
            box23_certification_date="1/2/2026",
            box27a_date_transmitted="1/2/2026",
            box27c_response="Proceed",
            last_name="DOE", first_name="JOHN",
            firearms=[
                FirearmLine(serial_number="S1", manufacturer="A", model="B",
                            firearm_type="RIFLE", caliber="22"),
                FirearmLine(serial_number="S2", manufacturer="A", model="C",
                            firearm_type="RIFLE", caliber="22"),
            ],
        )
        result = run_audit(f, [])
        mismatches = [x for x in result.findings if x.code == "firearm_count_mismatch"]
        self.assertEqual(len(mismatches), 1)
        self.assertEqual(mismatches[0].severity, "potential_error")


if __name__ == "__main__":
    unittest.main()
