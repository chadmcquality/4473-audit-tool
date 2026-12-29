"""v1.3.49 — owner-approved NFA rule changes. Synthetic fixtures only."""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "parsers"))

from audit_engine import load_rules, run_audit  # noqa: E402
from form4473_parser import FirearmLine, Form4473  # noqa: E402
from form4_parser import Form4Record  # noqa: E402

OLD, NEW = "10/08/2026", "10/09/2026"


def codes(t="SBR", d=NEW, kind="nics", f4s=(), **kw):
    f = Form4473(transaction_number="PF1000001", source_filename="x.pdf",
                 firearms=[FirearmLine("ACME", "Q1", "00123", t, "9MM")], total_firearms="one",
                 last_name="TESTER", first_name="ALPHA", birth_date="01/01/1990", state="AZ",
                 box23_certification_date=d, box36_date_transferred=d, category_other=True)
    if kind == "nics":
        f.box27a_date_transmitted, f.box27b_ntn, f.box27c_response = d, "9ZZ000001", "Proceed"
    elif kind == "cwp":
        f.box29_permit_exempt, f.box29_permit_type, f.box29_permit_number = True, "AZ CWP", "P1"
    elif kind == "nfa":
        f.box28_nfa_exempt = True
    for k, v in kw.items():
        setattr(f, k, v)
    return {x.code: x.severity for x in run_audit(f, [], form4_records=list(f4s)).findings}


class NfaRules(unittest.TestCase):
    def test_after_guidance(self):
        for t in ("SBR", "SBS", "AOW", "SHORT-BARRELED RIFLE"):
            for kind in ("nics", "cwp"):
                c = codes(t, kind=kind)
                for code in ("nfa_box28_required", "nfa_form4_required", "nfa_background_required"):
                    self.assertNotIn(code, c)

    def test_background_required(self):
        self.assertEqual(codes(kind="none")["nfa_background_required"], "actual_error")
        self.assertIn("nfa_background_required", codes(box27c_response="Delayed"))
        self.assertNotIn("nfa_background_required",
                         codes(box27c_response="Delayed", box27d_used=True, box27d_response="Proceed"))
        self.assertIn("nfa_background_required", str(load_rules()))

    def test_voluntary_box28_still_needs_form4(self):
        c = codes(kind="nfa")
        self.assertIn("nfa_form4_missing", c)
        self.assertNotIn("nfa_form4_required", c)

    def test_before_guidance_and_unreadable(self):
        for d in (OLD, "garbage"):
            c = codes(d=d)
            self.assertIn("nfa_box28_required", c)
            self.assertIn("nfa_form4_required", c)

    def test_hyphenated(self):
        for t in ("SHORT-BARRELED RIFLE", "Short-Barrel Shotgun"):
            self.assertIn("nfa_box28_required", codes(t, OLD))

    def test_mg_dd(self):
        for t in ("MACHINE GUN", "MACHINEGUN", "Destructive Device"):
            for d in (OLD, NEW):
                c = codes(t, d)
                self.assertEqual(c["nfa_box28_required"], "actual_error")
                self.assertEqual(c["nfa_form4_required"], "actual_error")
        c = codes("MACHINE GUN", kind="nfa", f4s=[Form4Record(serial_number="00123")])
        self.assertNotIn("nfa_box28_required", c)
        self.assertNotIn("nfa_form4_required", c)

    def test_atf_two_letter_codes(self):
        from batch_summary import build_batch_summary
        self.assertEqual(codes("SI", kind="none")["silencer_nics_verify"], "potential_error")
        for t in ("SR", "ss", "AW"):
            self.assertIn("nfa_box28_required", codes(t, OLD))
            self.assertIn("nfa_form4_required", codes(t, OLD))
            self.assertIn("nfa_background_required", codes(t, kind="none"))
            self.assertNotIn("nfa_box28_required", codes(t))
        for t in ("MG", "DD"):
            self.assertIn("nfa_box28_required", codes(t))
            self.assertIn("nfa_form4_required", codes(t))
        for t in ("SI", "SR", "SS", "AW", "MG", "DD"):
            self.assertIn("restricted_firearm_transfer_nonresident", codes(t, state="NV"))
            f = Form4473(firearms=[FirearmLine(serial_number="1", firearm_type=t)], box36_date_transferred=NEW)
            self.assertEqual(build_batch_summary([], [run_audit(f, [])], [f]).nfa_forms_count, 1)
        self.assertNotIn("nfa_box28_required", codes("CLASSIC", OLD))

    def test_other_types_unchanged(self):
        for t in ("RIFLE", "SILENCER", "PISTOL"):
            c = codes(t, kind="none")
            self.assertFalse({"nfa_box28_required", "nfa_form4_required", "nfa_background_required"} & set(c))


if __name__ == "__main__":
    unittest.main()
