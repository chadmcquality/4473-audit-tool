"""Gun Book Audit Beta — Phase 1 workspace + Phase 2 A&D storage (synthetic)."""
import tempfile
import unittest
from pathlib import Path
from datetime import date

from gunbook_beta import AuditRegistry, GunBookWorkspace, file_sha256


class FakeAD:
    def __init__(self, **kw):
        self.source_page = kw.get("source_page", 1)
        self.source_row = kw.get("source_row", 1)
        self.serial_number = kw.get("serial_number", "S1")
        self.manufacturer = kw.get("manufacturer", "MAKE")
        self.model = kw.get("model", "MODEL")
        self.caliber = kw.get("caliber", "9")
        self.firearm_type = kw.get("firearm_type", "Pistol")
        self.receipt_date = kw.get("receipt_date", kw.get("acquisition_date", "01/01/2026"))
        self.acquisition_date = kw.get("acquisition_date", "")
        self.disposition_date = kw.get("disposition_date", "01/15/2026")
        self.disposition_name = kw.get("disposition_name", "DOE JOHN")
        self.disposition_address = kw.get("disposition_address", "1 MAIN")
        self.voided = kw.get("voided", False)
        self.disposed_between_start = kw.get("disposed_between_start", "01/01/2026")
        self.disposed_between_end = kw.get("disposed_between_end", "12/31/2026")


class Phase1Workspace(unittest.TestCase):
    def test_create_list_archive_backup_restore_delete(self):
        with tempfile.TemporaryDirectory() as tmp:
            reg = AuditRegistry(Path(tmp))
            a = reg.create(
                name="PF1 — Test Annual",
                store="PF1",
                start_date="01/01/2026",
                end_date="12/31/2026",
                notes="synthetic",
            )
            self.assertTrue(Path(a.db_path).is_file())
            self.assertEqual(len(reg.list_audits()), 1)

            reg.rename(a.id, "PF1 — Renamed")
            self.assertEqual(reg.get(a.id).name, "PF1 — Renamed")

            reg.set_status(a.id, "archived")
            self.assertEqual(len(reg.list_audits(include_archived=False)), 0)
            self.assertEqual(len(reg.list_audits(include_archived=True)), 1)
            reg.set_status(a.id, "active")

            bak = reg.backup(a.id)
            self.assertTrue(bak.is_file())
            restored = reg.restore_backup(str(bak), new_name="Restored Copy")
            self.assertNotEqual(restored.id, a.id)
            self.assertEqual(len(reg.list_audits()), 2)

            # Delete does not require source PDFs; only workspace DB removed
            path = Path(a.db_path)
            reg.delete(a.id)
            self.assertFalse(path.exists())
            self.assertIsNone(reg.get(a.id))
            reg.close()

    def test_ad_import_counts_and_duplicate_hash(self):
        with tempfile.TemporaryDirectory() as tmp:
            reg = AuditRegistry(Path(tmp))
            a = reg.create("AD Test", "PF2", "01/01/2026", "12/31/2026")
            ws = GunBookWorkspace(a.db_path)

            # Write a tiny fake PDF bytes file for hashing; parser is stubbed.
            pdf = Path(tmp) / "ad.pdf"
            pdf.write_bytes(b"%PDF-1.4 synthetic ad book bytes for hash")

            records = [
                FakeAD(source_page=1, source_row=1, serial_number="A1", disposition_date="02/01/2026"),
                FakeAD(source_page=1, source_row=2, serial_number="A2", voided=True, disposition_date="02/02/2026"),
                FakeAD(source_page=2, source_row=1, serial_number="A3", disposition_date=""),  # no disp
                FakeAD(source_page=2, source_row=2, serial_number="A4", disposition_date="01/01/2025"),  # outside
            ]

            import gunbook_beta as gb

            original = gb.__dict__.get("parse_ad_book", None)

            def fake_parse(path):
                return records

            # Patch via import inside method: monkeypatch ad_book_parser used by import_ad_book
            import ad_book_parser
            real = ad_book_parser.parse_ad_book
            ad_book_parser.parse_ad_book = fake_parse
            try:
                result = ws.import_ad_book(str(pdf))
                self.assertEqual(result["status"], "imported")
                counts = result["counts"]
                self.assertEqual(counts["physical_rows"], 4)
                self.assertEqual(counts["voided_rows"], 1)
                self.assertEqual(counts["non_voided_rows"], 3)
                # applicable = non-voided with disposition inside period => A1 only
                self.assertEqual(counts["applicable_dispositions"], 1)
                self.assertEqual(counts["records_without_dispositions"], 1)
                self.assertEqual(counts["dispositions_outside_period"], 1)

                # Identical content hash -> duplicate_source, no row inflation
                result2 = ws.import_ad_book(str(pdf))
                self.assertEqual(result2["status"], "duplicate_source")
                counts2 = ws.compute_ad_counts()
                self.assertEqual(counts2["physical_rows"], 4)

                ws.refresh_registry_stats(reg)
                summary = reg.get(a.id)
                self.assertEqual(summary.physical_rows, 4)
                self.assertEqual(summary.applicable_dispositions, 1)

                # Bravo maps receipt_date into acquisition_date column
                row = ws.db.execute(
                    "SELECT acquisition_date FROM ad_records WHERE serial_number=?",
                    ("A1",),
                ).fetchone()
                self.assertEqual(row["acquisition_date"], "01/01/2026")
            finally:
                ad_book_parser.parse_ad_book = real
                ws.close()
                reg.close()

    def test_add_documents_hash_dedupe(self):
        with tempfile.TemporaryDirectory() as tmp:
            reg = AuditRegistry(Path(tmp))
            a = reg.create("Docs Test", "PF1", "01/01/2026", "12/31/2026")
            ws = GunBookWorkspace(a.db_path)
            pdf1 = Path(tmp) / "form_a.pdf"
            pdf2 = Path(tmp) / "form_b.pdf"
            pdf1.write_bytes(b"%PDF-1.4 unique-a")
            pdf2.write_bytes(b"%PDF-1.4 unique-b")
            r1 = ws.import_documents([str(pdf1), str(pdf2)])
            self.assertEqual(r1["unique_new"], 2)
            self.assertEqual(r1["duplicates"], 0)
            # Re-add same content under a new name
            pdf1b = Path(tmp) / "form_a_copy.pdf"
            pdf1b.write_bytes(b"%PDF-1.4 unique-a")
            r2 = ws.import_documents([str(pdf1b), str(pdf2)])
            self.assertEqual(r2["unique_new"], 0)
            self.assertEqual(r2["duplicates"], 2)
            counts = ws.compute_ad_counts()
            self.assertEqual(counts["unique_documents"], 2)
            docs = ws.list_documents()
            self.assertEqual(len(docs), 2)
            ws.close()
            reg.close()


if __name__ == "__main__":
    unittest.main()
