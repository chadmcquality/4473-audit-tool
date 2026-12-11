"""v1.3.30: address CIR/CR alias, Form 4 soft-match, watermark blank-36 routing.

UPIN Box 17 Actual Error remains untouched (locked compliance rule).
"""
import unittest

from form4473_parser import Form4473, FirearmLine
from audit_engine import run_audit, _nfa_text_soft_match, _calibers_match
from ad_book_parser import ADRecord


def _form(**kw):
    defaults = dict(
        last_name="DOE",
        first_name="JANE",
        address_number_street="39173 N KELLEY CIR",
        city="QUEEN CREEK",
        state="AZ",
        zip_code="85140",
        box23_certification_date="1/2/2026",
        box27a_date_transmitted="1/2/2026",
        box36_date_transferred="1/2/2026",
        box27c_response="Proceed",
        box26a_id_type="AZ DL",
        box26a_id_number="A1234567",
        box26a_id_expiration="1/1/2030",
        firearms=[FirearmLine(serial_number="S1", manufacturer="RUGGED SUPPRESSORS",
                              model="M1", firearm_type="SILENCER", caliber="7.62MM")],
    )
    defaults.update(kw)
    return Form4473(**defaults)


class AddressAliases(unittest.TestCase):
    def test_cir_vs_cr_not_address_actual_error(self):
        form = _form()
        ad = ADRecord(
            serial_number="S1",
            manufacturer="RUGGED SUPPRESSORS",
            model="M1",
            caliber="7.62MM",
            firearm_type="SILENCER",
            disposition_date="1/2/2026",
            disposition_name="DOE JANE",
            disposition_address="39173 N KELLEY CR QUEEN CREEK AZ 85140",
        )
        r = run_audit(form, [ad], business_state="AZ")
        addr_errs = [f for f in r.findings
                     if f.code == "name_address_mismatch_ad_book" and "address" in f.message.lower()]
        self.assertFalse(addr_errs, [f.message for f in r.findings])


class Form4SoftMatch(unittest.TestCase):
    def test_helpers(self):
        self.assertTrue(_nfa_text_soft_match("RUGGED SUPPRESSORS", "RUGGED"))
        self.assertTrue(_calibers_match("7.62MM", "7.62"))
        self.assertFalse(_nfa_text_soft_match("RUGGED SUPPRESSORS", "SILENCERCO"))


class WatermarkBlank36(unittest.TestCase):
    def test_watermark_skips_blank36_safety_net_actual(self):
        form = _form(
            box36_date_transferred="",
            nontransfer_watermark=True,
            box27c_response="Cancelled",
        )
        ad = ADRecord(
            serial_number="S1",
            manufacturer="RUGGED SUPPRESSORS",
            model="M1",
            caliber="7.62MM",
            firearm_type="SILENCER",
            disposition_date="1/2/2026",
            disposition_name="DOE JANE",
            disposition_address="39173 N KELLEY CIR QUEEN CREEK AZ 85140",
        )
        r = run_audit(form, [ad], business_state="AZ")
        self.assertFalse(any(f.code == "box36_missing_confirmed_disposition" for f in r.findings))
        self.assertTrue(any(f.code == "cancelled_watermark_not_transfer_evidence" for f in r.findings))

    def test_blank36_without_watermark_still_safety_net(self):
        form = _form(
            box36_date_transferred="",
            nontransfer_watermark=False,
            box27c_response="",
        )
        ad = ADRecord(
            serial_number="S1",
            manufacturer="RUGGED SUPPRESSORS",
            model="M1",
            caliber="7.62MM",
            firearm_type="SILENCER",
            disposition_date="1/2/2026",
            disposition_name="DOE JANE",
            disposition_address="39173 N KELLEY CIR QUEEN CREEK AZ 85140",
        )
        r = run_audit(form, [ad], business_state="AZ")
        self.assertTrue(any(f.code == "box36_missing_confirmed_disposition" for f in r.findings))


class UpinUntouched(unittest.TestCase):
    def test_upin_still_actual_error(self):
        form = _form(upin="V00160L1")
        r = run_audit(form, [], business_state="AZ")
        self.assertTrue(any(
            f.code == "upin_populated" and f.severity == "actual_error"
            for f in r.findings
        ))


if __name__ == "__main__":
    unittest.main()
