"""v1.3.42 — open-day Brady / under-21 delay, settings sync, parse coverage."""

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

from open_days import (  # noqa: E402
    standard_brady_allowed_date,
    under21_additional_delay_allowed_date,
    normalize_open_weekdays,
    open_days_label,
)
from settings_sync import publish_profile, apply_remote_profiles, SYNCABLE_KEYS  # noqa: E402
from parse_coverage import coverage_summary, assess_parse_coverage  # noqa: E402
from audit_engine import run_audit  # noqa: E402
from form4473_parser import Form4473, FirearmLine, _parse_page3  # noqa: E402


class OpenDayMath(unittest.TestCase):
    def test_mon_delay_fri_allowed(self):
        # Mon contact → Tue1 Wed2 Thu3 → Fri allowed
        self.assertEqual(
            standard_brady_allowed_date(date(2026, 1, 5), (0, 1, 2, 3, 4, 5)),
            date(2026, 1, 9),
        )

    def test_thu_delay_sun_closed_tue_allowed(self):
        # Thu contact, Mon–Sat open → Fri1 Sat2 Mon3 → Tue allowed (day 4)
        self.assertEqual(
            standard_brady_allowed_date(date(2026, 1, 8), (0, 1, 2, 3, 4, 5)),
            date(2026, 1, 13),
        )

    def test_under21_ten_open_days(self):
        allowed = under21_additional_delay_allowed_date(date(2026, 1, 5), (0, 1, 2, 3, 4, 5))
        self.assertEqual(allowed, date(2026, 1, 17))

    def test_normalize_names(self):
        self.assertEqual(normalize_open_weekdays(["Mon", "Wed", "Fri"]), (0, 2, 4))
        self.assertIn("Mon", open_days_label((0, 5)))


class Under21Parse(unittest.TestCase):
    def test_notice_checkbox_and_10day(self):
        form = Form4473()
        text = (
            "27.d. Prior to transfer the following response(s)\n"
            "X\nNotice of additional delay of transferee under 21 years of age "
            "received on 01/10/2026. Transfer of the firearm may occur on 01/24/2026\n"
            "X\nNo response was provided within 10 business days after additional "
            "delay for transferee/buyer under 21 years of age.\n"
            "28. NFA\n"
        )
        _parse_page3(None, text, form)
        self.assertTrue(form.box27d_under21_delay_notice)
        self.assertEqual(form.box27d_under21_notice_date, "01/10/2026")
        self.assertEqual(form.box27d_under21_may_transfer_date, "01/24/2026")
        self.assertTrue(form.box27d_under21_no_response_10_days)
        self.assertTrue(form.box27d_used)


class BradyAudit(unittest.TestCase):
    def _base(self, **kwargs):
        f = Form4473()
        f.source_filename = "PF1.pdf"
        f.last_name = "DOE"
        f.first_name = "JANE"
        f.birth_date = "01/01/1990"
        f.state = "AZ"
        f.box23_certification_date = "01/05/2026"
        f.box27a_date_transmitted = "01/05/2026"
        f.box27b_ntn = "12345ABC"
        f.box27c_response = "Delayed"
        f.box34_seller_name = "Clerk"
        f.total_firearms = "one"
        f.firearms = [FirearmLine(serial_number="S1", firearm_type="Pistol",
                                  manufacturer="X", model="Y", caliber="9")]
        f.category_handgun = True
        f.box26a_id_type = "DRIVER LICENSE"
        f.box26a_id_number = "D1234567"
        f.box26a_id_expiration = "01/01/2030"
        f.citizenship_usa = True
        for k, v in kwargs.items():
            setattr(f, k, v)
        return f

    def test_early_transfer_actual_error(self):
        form = self._base(
            box27d_used=True,
            box27d_response="No response within 3 business days",
            box36_date_transferred="01/07/2026",  # before Fri 1/9
        )
        result = run_audit(form, [], business_state="AZ", open_weekdays=(0, 1, 2, 3, 4, 5))
        codes = [f.code for f in result.findings]
        self.assertIn("brady_early_transfer", codes)

    def test_under21_early_transfer(self):
        form = self._base(
            box27d_used=True,
            box27d_under21_delay_notice=True,
            box27d_under21_notice_date="01/08/2026",
            box27d_under21_no_response_10_days=True,
            box36_date_transferred="01/10/2026",
        )
        result = run_audit(form, [], business_state="AZ", open_weekdays=(0, 1, 2, 3, 4, 5))
        codes = [f.code for f in result.findings]
        self.assertIn("brady_under21_early_transfer", codes)

    def test_on_time_ok(self):
        form = self._base(
            box27d_used=True,
            box27d_response="No response within 3 business days",
            box36_date_transferred="01/09/2026",
            box31_recertification_date="01/09/2026",
        )
        result = run_audit(form, [], business_state="AZ", open_weekdays=(0, 1, 2, 3, 4, 5))
        codes = [f.code for f in result.findings]
        self.assertNotIn("brady_early_transfer", codes)


class SettingsSync(unittest.TestCase):
    def test_publish_all_and_pull(self):
        with tempfile.TemporaryDirectory() as td:
            shared = Path(td) / "shared"
            shared.mkdir()
            publisher = {
                "store_name": "PF1",
                "open_weekdays": [0, 1, 2, 3, 4],  # closed Sat+Sun
                "require_form4_for_nfa": False,
                "shared_audit_folder": str(shared),
                "ffl_number": "SHOULD-NOT-SYNC",
                "settings_password_hash": "abc",
                "settings_profile_version": 0,
                "applied_settings_profile_version": 0,
            }
            path = publish_profile(str(shared), publisher, target="all")
            self.assertTrue(Path(path).is_file())
            data = json.loads(Path(path).read_text(encoding="utf-8"))
            self.assertEqual(data["settings_profile_version"], 1)
            self.assertIn("open_weekdays", data["settings"])
            self.assertNotIn("ffl_number", data["settings"])

            consumer = {
                "store_name": "PF2",
                "open_weekdays": [0, 1, 2, 3, 4, 5],
                "require_form4_for_nfa": True,
                "ffl_number": "KEEP-ME",
                "applied_settings_profile_version": 0,
                "settings_profile_version": 0,
            }
            result = apply_remote_profiles(consumer, str(shared))
            self.assertTrue(result["updated"])
            self.assertEqual(consumer["open_weekdays"], [0, 1, 2, 3, 4])
            self.assertFalse(consumer["require_form4_for_nfa"])
            self.assertEqual(consumer["ffl_number"], "KEEP-ME")
            self.assertEqual(consumer["applied_settings_profile_version"], 1)


class ParseCoverage(unittest.TestCase):
    def test_summary_counts(self):
        form = Form4473()
        form.box36_date_transferred = "01/01/2026"
        form.box27a_date_transmitted = "01/01/2026"
        cov = coverage_summary(form)
        self.assertGreater(cov["checked"], 5)
        self.assertTrue(cov["gaps"])


if __name__ == "__main__":
    unittest.main()
