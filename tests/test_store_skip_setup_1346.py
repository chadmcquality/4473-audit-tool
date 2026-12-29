"""v1.3.46 — live store edition opens with defaults and skips first-run setup."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "config"))

from license_manager import needs_setup  # noqa: E402
from settings_manager import load_settings, _DEFAULTS  # noqa: E402


class StoreSkipFirstRun(unittest.TestCase):
    def test_needs_setup_always_false(self):
        self.assertFalse(needs_setup({}))
        self.assertFalse(needs_setup({"store_name": ""}))
        self.assertFalse(needs_setup({"setup_completed": False, "terms_accepted": False}))

    def test_main_app_does_not_launch_wizard(self):
        src = (ROOT / "main_app.py").read_text(encoding="utf-8")
        self.assertNotIn("SetupWizard", src)
        self.assertNotIn("from setup_wizard import", src)
        self.assertIn("Live store skips first-run setup", src)
        version = (ROOT / "version.txt").read_text(encoding="utf-8").strip()
        self.assertIn(f'VERSION = "v{version}"', src)
        self.assertGreaterEqual(tuple(map(int, version.split("."))), (1, 3, 46))

    def test_factory_defaults_unchanged(self):
        self.assertEqual(_DEFAULTS["business_state"], "AZ")
        self.assertTrue(_DEFAULTS["cwp_check_enabled"])
        self.assertTrue(_DEFAULTS["serial_verify_enabled"])
        self.assertTrue(_DEFAULTS["nics_paste_check_enabled"])
        self.assertEqual(_DEFAULTS["open_weekdays"], [0, 1, 2, 3, 4, 5])
        self.assertEqual(_DEFAULTS["store_name"], "")
        self.assertEqual(_DEFAULTS["shared_audit_folder"], "")

    def test_existing_settings_are_kept(self):
        with tempfile.TemporaryDirectory() as tmp:
            app_dir = Path(tmp)
            (app_dir / "settings.json").write_text(
                '{"store_name": "PF1", "shared_audit_folder": "D:\\\\Audit", "business_state": "AZ"}',
                encoding="utf-8",
            )
            loaded = load_settings(app_dir)
        self.assertEqual(loaded["store_name"], "PF1")
        self.assertEqual(loaded["shared_audit_folder"], "D:\\Audit")
        self.assertEqual(loaded["business_state"], "AZ")
        self.assertTrue(loaded["serial_verify_enabled"])


if __name__ == "__main__":
    unittest.main()
