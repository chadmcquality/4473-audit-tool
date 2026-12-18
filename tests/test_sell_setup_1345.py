"""v1.3.45 — sell settings Phase 1 (helpers, defaults, sync keys, UI source)."""

from __future__ import annotations

import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "parsers"))
sys.path.insert(0, str(ROOT / "config"))

from sell_setup import (  # noqa: E402
    SETTING_TIPS,
    BASIC_CHECK_KEYS,
    SELL_SYNCABLE_KEYS,
    is_sell_mode,
    cwp_transfers_allowed,
    default_basic_checks_ok,
    sell_setup_gaps,
    sell_setup_blocking_gaps,
    validate_sell_settings,
    normalize_product_mode,
    normalize_disclaimer_mode,
)
from settings_manager import load_settings, _DEFAULTS  # noqa: E402
from settings_sync import SYNCABLE_KEYS, publish_profile  # noqa: E402


class Defaults(unittest.TestCase):
    def test_sell_defaults(self):
        self.assertTrue(_DEFAULTS["ntn_verify_enabled"])
        self.assertTrue(_DEFAULTS["prc_verify_enabled"])
        self.assertEqual(_DEFAULTS["cwp_transfers_allowed"], "")
        self.assertEqual(_DEFAULTS["product_mode"], "internal")
        self.assertFalse(_DEFAULTS["release_policy_enabled"])
        self.assertTrue(_DEFAULTS["release_allow_proceed"])
        self.assertTrue(_DEFAULTS["release_allow_cwp"])
        self.assertTrue(_DEFAULTS["release_allow_form4"])
        self.assertEqual(_DEFAULTS["session_disclaimer_mode"], "off")

    def test_load_merges_defaults(self):
        with tempfile.TemporaryDirectory() as td:
            s = load_settings(Path(td))
        self.assertTrue(s["ntn_verify_enabled"])
        self.assertEqual(s["product_mode"], "internal")


class SellSetupHelpers(unittest.TestCase):
    def test_tips_cover_keys(self):
        for key in (
            "ntn_verify_enabled",
            "prc_verify_enabled",
            "cwp_transfers_allowed",
            "product_mode",
            "release_policy_enabled",
            "session_disclaimer_mode",
        ):
            self.assertIn(key, SETTING_TIPS)
            self.assertTrue(SETTING_TIPS[key].strip())

    def test_is_sell_mode(self):
        self.assertFalse(is_sell_mode({"product_mode": "internal"}))
        self.assertTrue(is_sell_mode({"product_mode": "sell"}))
        self.assertTrue(is_sell_mode({"product_mode": "SELL"}))
        self.assertFalse(is_sell_mode({}))

    def test_cwp_normalize(self):
        self.assertEqual(cwp_transfers_allowed({"cwp_transfers_allowed": ""}), "")
        self.assertEqual(cwp_transfers_allowed({"cwp_transfers_allowed": "yes"}), "yes")
        self.assertEqual(cwp_transfers_allowed({"cwp_transfers_allowed": "No"}), "no")
        self.assertEqual(cwp_transfers_allowed({"cwp_transfers_allowed": True}), "yes")

    def test_basic_checks(self):
        ok = {k: True for k in BASIC_CHECK_KEYS}
        self.assertTrue(default_basic_checks_ok(ok))
        bad = dict(ok)
        bad["ntn_verify_enabled"] = False
        self.assertFalse(default_basic_checks_ok(bad))

    def test_gaps_only_in_sell_mode(self):
        self.assertEqual(sell_setup_gaps({"product_mode": "internal"}), [])
        self.assertEqual(sell_setup_blocking_gaps({"product_mode": "internal"}), [])
        sell = {
            "product_mode": "sell",
            "cwp_transfers_allowed": "",
            "store_name": "",
            "business_state": "AZ",
            "session_disclaimer_mode": "off",
            **{k: True for k in BASIC_CHECK_KEYS},
        }
        gaps = sell_setup_gaps(sell)
        self.assertTrue(any("CWP" in g for g in gaps))
        self.assertTrue(any("Store name" in g for g in gaps))
        blocking = sell_setup_blocking_gaps(sell)
        self.assertTrue(any("CWP" in g for g in blocking))
        self.assertTrue(any("Store name" in g for g in blocking))

    def test_gaps_clear_when_configured(self):
        sell = {
            "product_mode": "sell",
            "cwp_transfers_allowed": "yes",
            "store_name": "PF1",
            "business_state": "AZ",
            "session_disclaimer_mode": "once",
            **{k: True for k in BASIC_CHECK_KEYS},
        }
        self.assertEqual(sell_setup_gaps(sell), [])
        self.assertEqual(sell_setup_blocking_gaps(sell), [])

    def test_validate_sell_settings(self):
        s = {
            "product_mode": "sell",
            "cwp_transfers_allowed": "",
            "session_disclaimer_mode": "off",
            **{k: True for k in BASIC_CHECK_KEYS},
        }
        err = validate_sell_settings(s)
        self.assertIsNotNone(err)
        self.assertIn("CWP", err)
        s["cwp_transfers_allowed"] = "yes"
        self.assertIsNone(validate_sell_settings(s))
        s["ntn_verify_enabled"] = False
        self.assertIsNotNone(validate_sell_settings(s))

    def test_normalize_modes(self):
        self.assertEqual(normalize_product_mode("SELL"), "sell")
        self.assertEqual(normalize_product_mode("x"), "internal")
        self.assertEqual(normalize_disclaimer_mode("every_session"), "every_session")
        self.assertEqual(normalize_disclaimer_mode("always"), "every_session")
        self.assertEqual(normalize_disclaimer_mode("bogus"), "off")


class SyncableKeys(unittest.TestCase):
    def test_sell_keys_synced_not_secrets(self):
        for key in SELL_SYNCABLE_KEYS:
            self.assertIn(key, SYNCABLE_KEYS)
        for forbidden in (
            "ffl_number", "ein_number", "settings_password_hash",
            "license_key", "shared_audit_folder", "master_audit_folder",
        ):
            self.assertNotIn(forbidden, SYNCABLE_KEYS)

    def test_publish_includes_sell_keys(self):
        with tempfile.TemporaryDirectory() as td:
            settings = {
                "settings_profile_version": 0,
                "store_name": "PF1",
                "ntn_verify_enabled": True,
                "prc_verify_enabled": True,
                "cwp_transfers_allowed": "yes",
                "product_mode": "sell",
                "release_policy_enabled": False,
                "release_allow_proceed": True,
                "release_allow_cwp": True,
                "release_allow_form4": True,
                "session_disclaimer_mode": "once",
                "open_weekdays": [0, 1, 2, 3, 4],
            }
            path = publish_profile(td, settings, target="all")
            import json
            data = json.loads(Path(path).read_text(encoding="utf-8"))
            body = data.get("settings") or {}
            self.assertIn("ntn_verify_enabled", body)
            self.assertIn("cwp_transfers_allowed", body)
            self.assertIn("product_mode", body)
            self.assertNotIn("ffl_number", body)
            self.assertNotIn("settings_password_hash", body)
            self.assertNotIn("license_key", body)


class VersionAndUiSource(unittest.TestCase):
    def test_version_files(self):
        src = (ROOT / "main_app.py").read_text(encoding="utf-8")
        m = re.search(r'VERSION = "v(1\.3\.\d+)"', src)
        self.assertIsNotNone(m, "VERSION must be v1.3.x")
        ver = (ROOT / "version.txt").read_text(encoding="utf-8").strip()
        self.assertRegex(ver, r"^1\.3\.\d+$")
        self.assertEqual(ver, m.group(1))

    def test_main_app_sell_surfaces(self):
        src = (ROOT / "main_app.py").read_text(encoding="utf-8")
        self.assertIn("MUST COMPLETE SETUP", src)
        self.assertIn("ntn_verify_enabled", src)
        self.assertIn("prc_verify_enabled", src)
        self.assertIn("cwp_transfers_allowed", src)
        self.assertIn("release_policy_enabled", src)
        self.assertIn("session_disclaimer_mode", src)
        self.assertIn("product_mode", src)
        self.assertIn('text="(i)"', src)
        self.assertIn("validate_sell_settings", src)
        # Single Form gates
        self.assertRegex(src, r'get\("ntn_verify_enabled".*True')
        self.assertRegex(src, r'get\("prc_verify_enabled".*True')

    def test_build_exe_hidden_import(self):
        bat = (ROOT / "build_exe.bat").read_text(encoding="utf-8")
        self.assertIn("--hidden-import sell_setup", bat)

    def test_docs_mention(self):
        changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
        self.assertIn("1.3.45", changelog)
        self.assertIn("sell settings", changelog.lower())
        roadmap = (ROOT / "docs" / "SELL_SETUP_ROADMAP.md").read_text(encoding="utf-8")
        self.assertIn("Phase 1", roadmap)
        testing = (ROOT / "TESTING.md").read_text(encoding="utf-8")
        self.assertIn("test_sell_setup_1345.py", testing)


class DisclaimerVersionFlexible(unittest.TestCase):
    """Ensure 1344-style version pins are flexible after 1.3.45 bump."""

    def test_version_is_1_3_x(self):
        src = (ROOT / "main_app.py").read_text(encoding="utf-8")
        m = re.search(r'VERSION = "v(1\.3\.\d+)"', src)
        self.assertIsNotNone(m)
        ver = (ROOT / "version.txt").read_text(encoding="utf-8").strip()
        self.assertRegex(ver, r"^1\.3\.\d+$")
        self.assertEqual(ver, m.group(1))


if __name__ == "__main__":
    unittest.main()
