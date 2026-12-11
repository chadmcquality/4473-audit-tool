"""v1.3.34: privacy-scrubbed audit debug export."""
import json
import tempfile
import unittest
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "parsers"))
sys.path.insert(0, str(ROOT / "config"))

from ad_book_parser import ADRecord  # noqa: E402
from audit_debug_export import build_audit_debug_export  # noqa: E402
from audit_engine import run_audit  # noqa: E402
from batch_summary import build_batch_summary  # noqa: E402
from form4473_parser import Form4473, FirearmLine  # noqa: E402
from report_generator import generate_report  # noqa: E402


class AuditDebugExportTests(unittest.TestCase):
    def _sample(self):
        form = Form4473(
            transaction_number="PF300014616",
            source_filename="PF300014616.pdf",
            source_path="/tmp/secret-user/PF300014616.pdf",
            last_name="LACKEY", first_name="BAYLOR", middle_name="CORBAN",
            address_number_street="31515 N 44TH ST",
            city="CAVE CREEK", state="AZ", zip_code="85331",
            birth_date="4/13/2001", ssn="123-45-6789", upin="ABC123",
            box26a_id_type="AZ DL", box26a_id_number="D10343781",
            box27c_response="Proceed",
            box36_date_transferred="9/17/2026",
            firearms=[FirearmLine(
                manufacturer="BAIKAL K.B.I.", model="IJ-70",
                serial_number="J044449", firearm_type="PISTOL",
                caliber="9MM MAKAROV",
            )],
        )
        ad = ADRecord(
            manufacturer="BAIKAL K.B.I.", model="IJ-70", serial_number="J044449",
            firearm_type="Pistol", caliber="9MM MAKAROV",
            disposition_date="9/17/2026",
            disposition_name="BAYLOR CORBAN LACKEY",
            disposition_address="31515 N 44TH ST, CAVE CREEK AZ 85331",
            source_page=25, source_row=1,
        )
        result = run_audit(form, [ad])
        summary = build_batch_summary([ad], [result], [form])
        return form, result, ad, summary

    def test_export_excludes_customer_pii_keeps_firearm(self):
        form, result, ad, summary = self._sample()
        payload = build_audit_debug_export(
            summary, [form], [result], ad_records=[ad],
            version="v1.3.34", report_identity="test",
            ad_path="/tmp/secret-user/ad.pdf",
        )
        blob = json.dumps(payload)
        self.assertEqual(payload["export_type"], "audit_debug_scrubbed")
        self.assertTrue(payload["privacy"]["customer_pii_excluded"])
        self.assertIn("J044449", blob)
        self.assertIn("BAIKAL", blob)
        self.assertIn("PF300014616", blob)
        for needle in (
            "LACKEY", "BAYLOR", "31515", "CAVE CREEK",
            "123-45-6789", "D10343781", "ABC123", "4/13/2001",
            "secret-user",
        ):
            self.assertNotIn(needle, blob)
        form_row = payload["forms"][0]
        self.assertEqual(form_row["firearms"][0]["serial_number"], "J044449")
        self.assertNotIn("last_name", form_row)
        self.assertNotIn("address_number_street", form_row)
        ad_row = payload["ad_records"][0]
        self.assertNotIn("disposition_name", ad_row)
        self.assertNotIn("disposition_address", ad_row)
        self.assertTrue(ad_row["has_disposition_name"])

    def test_report_writes_debug_sidecar_and_download_hook(self):
        form, result, ad, summary = self._sample()
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "audit_report_test.html"
            generate_report(
                summary, [form], [result], str(out),
                ad_path="/tmp/ad.pdf", ad_records=[ad],
                report_identity="audit_report_test",
            )
            html = out.read_text(encoding="utf-8")
            sidecar = Path(str(out)[:-5] + ".debug.json")
            self.assertTrue(sidecar.exists())
            data = json.loads(sidecar.read_text(encoding="utf-8"))
            self.assertEqual(data["export_type"], "audit_debug_scrubbed")
            self.assertIn("downloadAuditDebugExport", html)
            self.assertIn("Save Audit Debug JSON", html)
            self.assertIn("AUDIT_DEBUG_EXPORT", html)
            self.assertNotIn("LACKEY", sidecar.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
