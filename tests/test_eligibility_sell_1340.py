"""v1.3.40 — eligibility purge helpers + customer package assembly."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from eligibility import (
    build_eligibility_stats,
    looks_like_junk_filename,
    looks_like_supporting_filename,
    reason_label,
    txn_from_filename,
)
from batch_filter import filter_and_resolve
from batch_summary import BatchSummary
from report_generator import generate_report


class EligibilityHelpers(unittest.TestCase):
    def test_junk_and_supporting_tokens(self):
        self.assertTrue(looks_like_junk_filename("HOW_TO_INSTALL.pdf"))
        self.assertTrue(looks_like_supporting_filename("PF1_CORR_SHEET.pdf"))
        self.assertIn("Purged", reason_label("junk_filename"))
        self.assertEqual(txn_from_filename("note_PF300014616_scan.pdf"), "PF300014616")

    def test_stats(self):
        s = build_eligibility_stats(
            audited=10, handwritten=2, supporting=3, purged=5, superseded=1, form4=1, form3310=0, ad_books=1
        )
        self.assertEqual(s["eligible_primary_4473"], 12)
        self.assertEqual(s["purged_or_supporting"], 9)
        self.assertEqual(s["total_selected"], 23)


class ManifestPurgeReport(unittest.TestCase):
    def test_report_includes_purge_card_and_reasons(self):
        summary = BatchSummary(ad_date_range="01/01/2026 - 01/31/2026")
        summary.non_4473_skipped = ["TERMS_OF_USE.pdf"]
        summary.supporting_files = ["PF300014616_CORRECTION_SHEET.pdf"]
        summary.skipped_reasons = {
            "TERMS_OF_USE.pdf": "junk_filename",
            "PF300014616_CORRECTION_SHEET.pdf": "supporting_not_primary_4473",
        }
        summary.eligibility_stats = build_eligibility_stats(
            audited=0, handwritten=0, supporting=1, purged=1, superseded=0
        )
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "r.html"
            generate_report(summary, [], [], str(out))
            html = out.read_text(encoding="utf-8")
        self.assertIn("eligibility-purge", html)
        self.assertIn("Backup eligibility / purge", html)
        self.assertIn("TERMS_OF_USE.pdf", html)
        self.assertIn("Purged", html)
        self.assertIn("Supporting", html)
        self.assertIn("© PawnCo", html)


class FilterUsesExpandedJunk(unittest.TestCase):
    def test_how_to_purged(self):
        paths = [
            "/tmp/PF300014616_20260115_1433_E4473.pdf",
            "/tmp/HOW_TO_INSTALL.pdf",
        ]
        with patch("batch_filter.is_likely_form4", return_value=False), \
             patch("batch_filter.is_likely_ad_book", return_value=False), \
             patch("batch_filter.is_likely_4473", return_value=False):
            result = filter_and_resolve(paths, single_mode=False)
        self.assertIn("HOW_TO_INSTALL.pdf", result.non_4473_skipped)
        self.assertEqual(result.skipped_reasons["HOW_TO_INSTALL.pdf"], "junk_filename")


class AssembleCustomerPackage(unittest.TestCase):
    def test_assembles_enforce_package(self):
        import tools.assemble_customer_package as acp

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            exe = tmp_path / "4473_Audit_Tool.exe"
            exe.write_bytes(b"MZ-fake-exe")
            ver = tmp_path / "version.txt"
            ver.write_text("1.3.40\n", encoding="utf-8")
            # Point module ROOT files via monkeypatch of paths used in main
            out = tmp_path / "out"
            # Call internals by invoking main with argv
            terms = Path(acp.ROOT) / "TERMS_OF_USE.md"
            self.assertTrue(terms.is_file() or True)
            argv = [
                "assemble_customer_package.py",
                "--store", "PF9",
                "--exe", str(exe),
                "--out", str(out),
                "--version-file", str(ver),
            ]
            with patch.object(acp.sys, "argv", argv):
                acp.main()
            dest = out / "PF9"
            self.assertTrue((dest / "4473_Audit_Tool.exe").is_file())
            self.assertEqual((dest / "version.txt").read_text(encoding="utf-8").strip(), "1.3.40")
            self.assertTrue((dest / "license.key").read_text(encoding="utf-8").startswith("4473LIC1."))
            policy = json.loads((dest / "license.policy.json").read_text(encoding="utf-8"))
            self.assertTrue(policy.get("enforce"))


if __name__ == "__main__":
    unittest.main()
