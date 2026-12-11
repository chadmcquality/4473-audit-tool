"""v1.3.41 — Support / master folder / FFL match / Form4 toggle / 3310.12 / password."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import MagicMock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "parsers"))
sys.path.insert(0, str(ROOT / "config"))

from settings_manager import (  # noqa: E402
    check_password,
    check_recovery_pin,
    set_password,
    set_recovery_pin,
    load_settings,
    factory_password_hint,
)
from master_folder import copy_report_bundle, save_rule_feedback, master_root  # noqa: E402
from nfa_email import missing_form4_email_text, ffl_matches, normalize_ffl  # noqa: E402
from batch_summary import check_3310_12_required, BatchSummary  # noqa: E402
from audit_engine import run_audit, Finding  # noqa: E402
from form4473_parser import Form4473, FirearmLine  # noqa: E402
from report_generator import generate_report, _files_for_txn  # noqa: E402


def _form(**kwargs):
    f = Form4473()
    f.source_filename = kwargs.pop("source_filename", "PF123456_test.pdf")
    f.source_path = kwargs.pop("source_path", "/tmp/PF123456_test.pdf")
    for k, v in kwargs.items():
        setattr(f, k, v)
    return f


class PasswordAndRecovery(unittest.TestCase):
    def test_factory_default_ai4473(self):
        self.assertTrue(check_password("ai4473", {}))
        self.assertFalse(check_password("1234", {}))
        self.assertIn("ai4473", factory_password_hint())

    def test_custom_password_and_recovery(self):
        s = {}
        set_password(s, "storepass")
        self.assertTrue(check_password("storepass", s))
        self.assertFalse(check_password("ai4473", s))
        set_recovery_pin(s, "9999")
        self.assertTrue(check_recovery_pin("9999", s))
        self.assertFalse(check_recovery_pin("0000", s))


class MasterFolder(unittest.TestCase):
    def test_copy_report_and_feedback(self):
        with tempfile.TemporaryDirectory() as td:
            master = Path(td) / "master"
            settings = {"master_audit_folder": str(master), "store_name": "PF1"}
            report = Path(td) / "audit_report.html"
            report.write_text("<html>ok</html>", encoding="utf-8")
            (Path(td) / "audit_report.debug.json").write_text("{}", encoding="utf-8")
            # Sidecar next to report using .html.debug.json naming from generator
            Path(str(report) + ".debug.json").write_text('{"ok":1}', encoding="utf-8")
            copied = copy_report_bundle(settings, str(report), label="bulk_PF1")
            self.assertTrue(copied)
            self.assertTrue(master_root(settings))
            path = save_rule_feedback(settings, {"export_type": "rule_feedback", "flags": []})
            self.assertTrue(path)
            self.assertTrue(Path(path).is_file())


class NfaEmailAndFfl(unittest.TestCase):
    def test_email_placeholder_includes_serial(self):
        text = missing_form4_email_text(
            serial="ABC123", make="ACME", model="X", ffl_number="1-2", ein_number="99",
            store_name="PF1", txn="PF0001",
        )
        self.assertIn("PLACEHOLDER", text)
        self.assertIn("ABC123", text)
        self.assertIn("PF1", text)

    def test_ffl_normalize_match(self):
        self.assertEqual(normalize_ffl("1-23-456"), "123456")
        self.assertTrue(ffl_matches("1-23-456", "123456"))
        self.assertFalse(ffl_matches("1-23-456", "999"))


class Form4ToggleAndFflAudit(unittest.TestCase):
    def test_ffl_mismatch_actual_error(self):
        form = _form(
            box33_ffl_number="9-99-99999",
            box36_date_transferred="01/15/2025",
            box23_certification_date="01/15/2025",
            box34_seller_name="Clerk",
            last_name="DOE", first_name="JANE",
            birth_date="01/01/1990",
            state="AZ",
            firearms=[FirearmLine(serial_number="S1", firearm_type="Pistol", manufacturer="X", model="Y", caliber="9")],
            category_handgun=True,
            total_firearms="one",
            box27a_date_transmitted="01/15/2025",
            box27b_ntn="NTN1",
            box27c_response="Proceed",
        )
        result = run_audit(form, [], configured_ffl="1-11-11111", business_state="AZ")
        codes = [f.code for f in result.findings]
        self.assertIn("ffl_number_mismatch", codes)

    def test_require_form4_off_needs_nics_or_cwp(self):
        form = _form(
            box28_nfa_exempt=True,
            box36_date_transferred="01/15/2025",
            box23_certification_date="01/15/2025",
            box34_seller_name="Clerk",
            last_name="DOE", first_name="JANE",
            birth_date="01/01/1990",
            state="AZ",
            firearms=[FirearmLine(serial_number="NFA1", firearm_type="Silencer", manufacturer="X", model="Y", caliber="9")],
            category_other=True,
            total_firearms="one",
        )
        result = run_audit(form, [], form4_records=[], require_form4_for_nfa=False, business_state="AZ")
        codes = [f.code for f in result.findings]
        self.assertIn("nfa_handgun_like_background_required", codes)
        self.assertNotIn("nfa_form4_missing", codes)


class BorderState331012(unittest.TestCase):
    def test_non_border_state_skips(self):
        form = _form(
            last_name="SMITH", first_name="A",
            box36_date_transferred="01/10/2025",
            firearms=[
                FirearmLine(serial_number="R1", firearm_type="Rifle", caliber="5.56"),
                FirearmLine(serial_number="R2", firearm_type="Rifle", caliber="5.56"),
            ],
        )
        result = MagicMock()
        result.transaction_number = "PF111"
        flags = check_3310_12_required([form], [result], business_state="NY")
        self.assertEqual(flags, [])

    def test_border_state_flags_two_rifles(self):
        form = _form(
            last_name="SMITH", first_name="A",
            box36_date_transferred="01/10/2025",
            firearms=[
                FirearmLine(serial_number="R1", firearm_type="Rifle", caliber="5.56"),
                FirearmLine(serial_number="R2", firearm_type="Rifle", caliber="5.56"),
            ],
        )
        result = MagicMock()
        result.transaction_number = "PF111"
        flags = check_3310_12_required([form], [result], business_state="AZ")
        self.assertEqual(len(flags), 1)
        self.assertEqual(flags[0]["form"], "3310.12")
        self.assertEqual(flags[0]["total_rifles"], 2)


class ReportExtras(unittest.TestCase):
    def test_files_for_txn_and_report_meta(self):
        self.assertEqual(
            _files_for_txn("PF123", {"PF123_a.pdf": "/a", "other.pdf": "/b", "x_PF123_scan.pdf": "/c"}),
            [("PF123_a.pdf", "/a"), ("x_PF123_scan.pdf", "/c")],
        )
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "r.html"
            summary = BatchSummary()
            summary.forms_requiring_3310_12 = [{
                "buyer": "SMITH A",
                "transactions": [{"txn": "PF1", "date": date(2025, 1, 10), "serials": ["R1", "R2"], "source_path": ""}],
                "date_from": "01/10/2025",
                "date_to": "01/10/2025",
                "total_rifles": 2,
            }]
            generate_report(
                summary, [], [], str(out),
                store_settings={"store_name": "PF1", "ffl_number": "1-2", "business_state": "AZ"},
                app_version="v1.3.41",
            )
            html = out.read_text(encoding="utf-8")
            self.assertIn("3310.12", html)
            self.assertIn("APP_VERSION_META = 'v1.3.41'", html)
            self.assertIn("STORE_NAME_META = 'PF1'", html)
            self.assertIn("FFL_NUMBER_META = '1-2'", html)
            self.assertIn("exportRuleFlags", html)


if __name__ == "__main__":
    unittest.main()
