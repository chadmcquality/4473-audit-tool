"""v1.3.27: HTML report includes find/filter controls for error types."""
import tempfile
import unittest
from pathlib import Path

from form4473_parser import Form4473, FirearmLine
from audit_engine import run_audit
from report_generator import generate_report
from batch_summary import build_batch_summary


class ReportFilters(unittest.TestCase):
    def test_report_contains_filter_controls(self):
        form = Form4473(
            source_filename="PF1000.pdf",
            last_name="DOE",
            first_name="JANE",
            box23_certification_date="1/2/2026",
            box27a_date_transmitted="1/2/2026",
            box36_date_transferred="1/2/2026",
            box27c_response="Proceed",
            box26a_id_type="UNKNOWN ID TYPE XYZ",
            box26a_id_number="12345",
            box26a_id_expiration="1/1/2030",
            state="AZ",
            firearms=[FirearmLine(serial_number="ABC123", manufacturer="A",
                                  model="B", firearm_type="RIFLE", caliber="22")],
        )
        result = run_audit(form, [], business_state="AZ")
        forms = [form]
        results = [result]
        summary = build_batch_summary([], results, forms)
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "report.html"
            generate_report(summary, forms, results, str(out), ad_path="", ad_records=[])
            html = out.read_text(encoding="utf-8")
        self.assertIn("Find &amp; Filter", html)
        self.assertIn('id="filter-status"', html)
        self.assertIn('id="filter-code"', html)
        self.assertIn('id="filter-keyword"', html)
        self.assertIn('id="filter-sort"', html)
        self.assertIn("data-codes=", html)
        self.assertIn("ERROR_TYPES", html)
        self.assertIn("setupFormFilters", html)


if __name__ == "__main__":
    unittest.main()
