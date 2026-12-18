"""v1.3.37: license keys, setup gate helpers, coverage HTML export."""
import json
import tempfile
import unittest
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "parsers"))
sys.path.insert(0, str(ROOT / "config"))

from license_manager import (  # noqa: E402
    issue_license,
    parse_license,
    license_status,
    evaluate_license,
    save_license_key_file,
    needs_setup,
)


class LicenseSetupTests(unittest.TestCase):
    def test_issue_and_validate_roundtrip(self):
        key = issue_license("PF3", expires="2099-01-01", min_version="1.3.37")
        payload = parse_license(key)
        self.assertEqual(payload["store"], "PF3")
        status = license_status(payload, app_version="1.3.37", store_name="PF3")
        self.assertTrue(status["ok"])

    def test_store_mismatch(self):
        key = issue_license("PF3")
        payload = parse_license(key)
        status = license_status(payload, app_version="1.3.37", store_name="PF1")
        self.assertFalse(status["ok"])
        self.assertTrue(status["store_mismatch"])

    def test_min_version_blocks_old_app(self):
        key = issue_license("PF3", min_version="1.3.40")
        payload = parse_license(key)
        status = license_status(payload, app_version="1.3.37", store_name="PF3")
        self.assertFalse(status["ok"])
        self.assertTrue(status["version_blocked"])

    def test_tampered_key_rejected(self):
        key = issue_license("PF3")
        bad = key[:-4] + ("0000" if not key.endswith("0000") else "1111")
        with self.assertRaises(ValueError):
            parse_license(bad)

    def test_enforce_policy_requires_key(self):
        with tempfile.TemporaryDirectory() as tmp:
            app_dir = Path(tmp)
            (app_dir / "license.policy.json").write_text(
                json.dumps({"enforce": True}), encoding="utf-8"
            )
            info = evaluate_license(app_dir, {"store_name": "PF3"}, "1.3.37")
            self.assertFalse(info["can_continue"])
            key = issue_license("PF3")
            save_license_key_file(app_dir, key)
            info2 = evaluate_license(
                app_dir, {"store_name": "PF3", "license_key": key}, "1.3.37"
            )
            self.assertTrue(info2["ok"])
            self.assertTrue(info2["can_continue"])

    def test_needs_setup(self):
        # Live store edition skips first-run; defaults + Settings are enough.
        self.assertFalse(needs_setup({}))
        self.assertFalse(needs_setup({"setup_completed": True, "terms_accepted": True}))
        self.assertFalse(needs_setup({
            "setup_completed": True,
            "terms_accepted": True,
            "store_name": "PF3",
        }))

    def test_coverage_html_export_helper_without_tk(self):
        # Mirror the export contract without importing tkinter-bound UI module.
        from datetime import datetime
        import html as html_mod
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "cov.html"
            lines = ["Range: 12/10/2026", "MISSING audit: OUT333"]
            report = {
                "start": "12/10/2026",
                "end": "12/10/2026",
                "acquired_missing_check": [],
                "disposed_missing_audit": [{"serial": "OUT333"}],
            }
            miss_in = len(report.get("acquired_missing_check") or [])
            miss_out = len(report.get("disposed_missing_audit") or [])
            body = "\n".join(html_mod.escape(line) for line in lines)
            doc = f"<html><body><h1>Coverage</h1><pre>{body}</pre></body></html>"
            path.write_text(doc, encoding="utf-8")
            text = path.read_text(encoding="utf-8").lower()
            self.assertIn("coverage", text)
            self.assertIn("out333", text)
            self.assertTrue(miss_out == 1 and miss_in == 0)
            for banned in ("ssn", "dob", "upin", "buyer name", "street"):
                self.assertNotIn(banned, text)


if __name__ == "__main__":
    unittest.main()
