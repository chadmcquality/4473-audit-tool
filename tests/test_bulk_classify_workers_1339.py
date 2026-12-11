"""v1.3.39 — bulk eligibility, attachments markers, worker tuning, Gun Book parse."""

from __future__ import annotations

import pickle
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from batch_filter import (
    _classify_by_filename,
    filter_and_resolve,
    is_likely_4473,
)
from worker_tuning import (
    clamp_bulk_workers,
    suggest_bulk_workers,
    DEFAULT_BULK_WORKERS,
    MIN_BULK_WORKERS,
    MAX_BULK_WORKERS,
)
from report_generator import _ATTACHMENT_PAGE_MARKERS
from gunbook_beta import AuditRegistry, GunBookWorkspace


class FilenameEligibility(unittest.TestCase):
    def test_bravo_e4473_still_4473(self):
        self.assertEqual(
            _classify_by_filename("PF300014616_20260115_1433_E4473.pdf"),
            "4473",
        )

    def test_junk_and_supporting(self):
        self.assertEqual(_classify_by_filename("TERMS_OF_USE.pdf"), "junk")
        self.assertEqual(
            _classify_by_filename("PF300014616_CORRECTION_AFFIDAVIT.pdf"),
            "supporting",
        )

    def test_filter_skips_junk_keeps_supporting(self):
        paths = [
            "/tmp/PF300014616_20260115_1433_E4473.pdf",
            "/tmp/TERMS_OF_USE.pdf",
            "/tmp/PF300014616_CORRECTION_SHEET.pdf",
            "/tmp/random_other.pdf",
        ]
        with patch("batch_filter.is_likely_form4", return_value=False), \
             patch("batch_filter.is_likely_ad_book", return_value=False), \
             patch("batch_filter.is_likely_4473", return_value=False):
            result = filter_and_resolve(paths, single_mode=False)
        self.assertIn(paths[0], result.final_paths)
        self.assertIn("TERMS_OF_USE.pdf", result.non_4473_skipped)
        self.assertEqual(result.skipped_reasons.get("TERMS_OF_USE.pdf"), "junk_filename")
        self.assertTrue(any(p.endswith("CORRECTION_SHEET.pdf") for p in result.supporting_paths))
        self.assertIn("random_other.pdf", result.non_4473_skipped)


class SpanishTitleGate(unittest.TestCase):
    def test_spanish_title_counts_as_4473(self):
        class FakePage:
            def extract_text(self):
                return "ATF Form 4473\nRegistro de Transacción de Armas de Fuego\nSección A"

        class FakePdf:
            pages = [FakePage()]
            def __enter__(self): return self
            def __exit__(self, *a): return False

        with patch("batch_filter.pdfplumber.open", return_value=FakePdf()):
            self.assertTrue(is_likely_4473("/tmp/spanish.pdf"))


class AttachmentMarkers(unittest.TestCase):
    def test_spanish_and_form4_markers_listed(self):
        joined = " ".join(_ATTACHMENT_PAGE_MARKERS)
        self.assertIn("HOJA DE CORRECCION", joined)
        self.assertIn("FORM 5320.4", joined)
        self.assertIn("DECLARACION JURADA", joined)


class WorkerTuning(unittest.TestCase):
    def test_clamp_and_suggest(self):
        self.assertEqual(clamp_bulk_workers(1), MIN_BULK_WORKERS)
        self.assertEqual(clamp_bulk_workers(99), MAX_BULK_WORKERS)
        self.assertEqual(clamp_bulk_workers("nope"), DEFAULT_BULK_WORKERS)
        self.assertEqual(suggest_bulk_workers(2), 2)
        self.assertEqual(suggest_bulk_workers(4), 4)
        self.assertEqual(suggest_bulk_workers(8), 7)
        self.assertLessEqual(suggest_bulk_workers(32), MAX_BULK_WORKERS)


class GunBookParsePhase3(unittest.TestCase):
    def test_parse_marks_outside_range_without_pii_payload(self):
        with tempfile.TemporaryDirectory() as tmp:
            reg = AuditRegistry(Path(tmp))
            a = reg.create("Parse Test", "PF1", "01/01/2026", "01/31/2026")
            ws = GunBookWorkspace(a.db_path)
            pdf = Path(tmp) / "PF300099999_20260215_1200_E4473.pdf"
            pdf.write_bytes(b"%PDF-1.4 synthetic")

            class FakeFirearm:
                serial_number = "X1"

            class FakeForm:
                skipped_unreadable = False
                unreadable_reason = ""
                transaction_number = "PF300099999"
                box36_date_transferred = "02/15/2026"
                firearms = [FakeFirearm()]

            r = ws.import_documents([str(pdf)])
            self.assertEqual(r["unique_new"], 1)

            import form4473_parser
            real = form4473_parser.parse_4473
            form4473_parser.parse_4473 = lambda path: FakeForm()
            try:
                with patch("batch_filter.is_likely_4473", return_value=True), \
                     patch("batch_filter.is_likely_form4", return_value=False):
                    out = ws.parse_registered_documents()
            finally:
                form4473_parser.parse_4473 = real

            self.assertEqual(out["parsed_outside_range"], 1)
            doc = ws.list_documents()[0]
            self.assertEqual(doc["parse_status"], "parsed_outside_range")
            row = ws.db.execute(
                "SELECT payload FROM files WHERE file_id=?", (doc["file_id"],)
            ).fetchone()
            payload = pickle.loads(row["payload"])
            self.assertEqual(payload["transaction_number"], "PF300099999")
            self.assertEqual(payload["serials"], ["X1"])
            self.assertNotIn("buyer_name", payload)
            self.assertNotIn("address", payload)
            ws.close()
            reg.close()


if __name__ == "__main__":
    unittest.main()
