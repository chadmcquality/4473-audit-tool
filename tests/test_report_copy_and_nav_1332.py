"""v1.3.32: copy buttons + report identification helpers."""
import tempfile
import unittest
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "parsers"))
sys.path.insert(0, str(ROOT / "config"))

from ad_book_parser import ADRecord  # noqa: E402
from batch_summary import build_batch_summary  # noqa: E402
from report_generator import _copy_serial_button, generate_report  # noqa: E402


class ReportCopyAndNavTests(unittest.TestCase):
    def test_copy_button_uses_data_copy_not_inline_js_string(self):
        btn = _copy_serial_button('AB"C&1')
        self.assertIn('data-copy=', btn)
        self.assertIn('onclick="copyAuditSerial(this)"', btn)
        self.assertNotIn("copyAuditSerial(&quot;", btn)

    def test_report_has_full_line_nav_and_file_safe_copy(self):
        ad = ADRecord(
            manufacturer="ACME", model="X1", serial_number="SN999",
            firearm_type="RIFLE", caliber="223",
            receipt_date="01/05/2026", receipt_source="VENDOR",
            disposition_date="02/10/2026", disposition_name="DOE",
            disposition_address="9 OAK", source_page=12, source_row=3,
        )
        summary = build_batch_summary([ad], [], [])
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "r.html"
            generate_report(
                summary, [], [], str(out),
                ad_path="/tmp/fake-ad.pdf", ad_records=[ad],
            )
            html = out.read_text(encoding="utf-8")
        self.assertIn('id="ad-nomatch-full-lines"', html)
        self.assertIn("Copy All Unmatched Serials", html)
        self.assertIn("A&amp;D Page", html)
        self.assertIn("report-jump", html)
        self.assertIn('data-copy="SN999"', html)
        self.assertIn('location.protocol === "file:"', html)
        self.assertIn('id="per-form-detail"', html)
        self.assertIn('data-filter-status="ACTUAL ERROR"', html)


if __name__ == "__main__":
    unittest.main()
