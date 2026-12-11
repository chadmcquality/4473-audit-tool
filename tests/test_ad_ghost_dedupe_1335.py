"""v1.3.35: collapse parser ghost A&D rows that are not real book duplicates."""
import unittest
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "parsers"))
sys.path.insert(0, str(ROOT / "config"))

from ad_book_parser import ADRecord, dedupe_ad_records  # noqa: E402
from batch_summary import build_batch_summary, detect_duplicate_ad_entries  # noqa: E402
from audit_engine import run_audit  # noqa: E402
from form4473_parser import Form4473, FirearmLine  # noqa: E402


def _ad(**kw):
    defaults = dict(
        manufacturer="SMITH & WESSON",
        model="M&P 9 M2.0",
        serial_number="NCP1901",
        firearm_type="Pistol",
        caliber="9MM",
        receipt_date="11/5/2025",
        disposition_date="10/1/2026",
        disposition_name="BUYER ONE",
        disposition_address="1 MAIN ST",
        source_page=1,
        source_row=2,
        voided=False,
    )
    defaults.update(kw)
    return ADRecord(**defaults)


def _form(**kw):
    defaults = dict(
        last_name="ONE", first_name="BUYER", middle_name="",
        address_number_street="1 MAIN ST", city="PHOENIX",
        state="AZ", zip_code="85001", box27c_response="Proceed",
        transaction_number="PF300015500",
        source_filename="PF300015500.pdf",
        source_path="/tmp/PF300015500.pdf",
        box36_date_transferred="10/1/2026",
        firearms=[FirearmLine(
            manufacturer="SMITH & WESSON", model="M&P 9 M2.0",
            serial_number="NCP1901", firearm_type="PISTOL", caliber="9MM",
        )],
    )
    defaults.update(kw)
    return Form4473(**defaults)


class ADGhostDedupeTests(unittest.TestCase):
    def test_dedupe_keeps_real_page_not_earlier_ghost(self):
        ghost = _ad(source_page=1, source_row=8, serial_number="66G417275",
                    manufacturer="SIG SAUER", model="P365X",
                    disposition_date="10/3/2026")
        real = _ad(source_page=3, source_row=13, serial_number="66G417275",
                   manufacturer="SIG SAUER", model="P365X",
                   disposition_date="10/3/2026")
        out = dedupe_ad_records([ghost, real])
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0].source_page, 3)
        self.assertEqual(out[0].source_row, 13)

    def test_dedupe_same_page_keeps_later_row(self):
        ghost = _ad(source_page=1, source_row=3, serial_number="NDN9346")
        real = _ad(source_page=1, source_row=4, serial_number="NDN9346")
        out = dedupe_ad_records([ghost, real])
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0].source_row, 4)

    def test_voided_and_live_both_kept(self):
        voided = _ad(source_page=16, source_row=3, voided=True,
                     serial_number="B06307", manufacturer="GENESIS ARMS LLC",
                     model="GEN-12", disposition_date="9/22/2026")
        live = _ad(source_page=63, source_row=7, voided=False,
                   serial_number="B06307", manufacturer="GENESIS ARMS LLC",
                   model="GEN-12", disposition_date="9/22/2026")
        out = dedupe_ad_records([voided, live])
        self.assertEqual(len(out), 2)

    def test_different_disposition_dates_kept(self):
        first = _ad(serial_number="CELD833", disposition_date="9/1/2026",
                    receipt_date="8/14/2026", source_page=49, source_row=4)
        second = _ad(serial_number="CELD833", disposition_date="11/16/2026",
                     receipt_date="10/28/2026", source_page=75, source_row=5)
        out = dedupe_ad_records([first, second])
        self.assertEqual(len(out), 2)

    def test_ghost_no_longer_creates_false_unmatched(self):
        form = _form()
        real = _ad(source_page=1, source_row=2)
        ghost = _ad(source_page=1, source_row=2)  # exact clone
        ghost2 = _ad(source_page=1, source_row=9)  # wrong-row ghost
        records = dedupe_ad_records([real, ghost, ghost2])
        self.assertEqual(len(records), 1)
        result = run_audit(form, records)
        summary = build_batch_summary(records, [result], [form])
        self.assertEqual(summary.ad_no_matching_4473, 0)
        self.assertEqual(summary.ad_disposed_via_4473, 1)
        self.assertEqual(detect_duplicate_ad_entries(records), [])

    def test_export_style_ghost_batch_collapses(self):
        """Reconstruct the AtfOfficialReport false-duplicate pattern."""
        rows = [
            _ad(serial_number="NCP1901", source_page=1, source_row=2),
            _ad(serial_number="NCP1901", source_page=1, source_row=2),
            _ad(serial_number="NDN9346", source_page=1, source_row=3),
            _ad(serial_number="NDN9346", source_page=1, source_row=4),
            _ad(serial_number="66G417275", manufacturer="SIG", model="P365X",
                disposition_date="10/3/2026", source_page=1, source_row=8),
            _ad(serial_number="66G417275", manufacturer="SIG", model="P365X",
                disposition_date="10/3/2026", source_page=3, source_row=13),
        ]
        out = dedupe_ad_records(rows)
        self.assertEqual(len(out), 3)
        by_serial = {r.serial_number: r for r in out}
        self.assertEqual(by_serial["NDN9346"].source_row, 4)
        self.assertEqual(by_serial["66G417275"].source_page, 3)
        self.assertEqual(detect_duplicate_ad_entries(out), [])


if __name__ == "__main__":
    unittest.main()
