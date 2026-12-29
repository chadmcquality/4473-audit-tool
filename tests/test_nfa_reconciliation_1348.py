"""v1.3.48 — NFA Transfer Reconciliation. Synthetic fixtures only."""

import copy
import csv
import io
import os
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT, ROOT / "parsers", ROOT / "config"):
    sys.path.insert(0, str(p))

import nfa_reconciliation as nr  # noqa: E402
from ad_book_parser import ADRecord  # noqa: E402
from audit_engine import run_audit  # noqa: E402
from batch_summary import build_batch_summary  # noqa: E402
from form4473_parser import FirearmLine, Form4473  # noqa: E402
from form4_parser import Form4Record  # noqa: E402
from nfa_reconciliation_report import render_section  # noqa: E402

D = "11/5/2026"
FULL = ["nics_verified", "no_form4"]


def ad(serial="00123", d=D, t="SILENCER", name="TESTER, ALPHA", **kw):
    base = dict(manufacturer="ACME ARMS", model="Q1", serial_number=serial, firearm_type=t, caliber="9MM",
                receipt_date="01/02/2026", disposition_date=d, disposition_name=name if d else "",
                disposed_between_start="01/01/2026", disposed_between_end="12/31/2026",
                source_page=2, source_row=1, source_digest="abc")
    base.update(kw)
    return ADRecord(**base)


def line(serial="00123", t="SILENCER"):
    return FirearmLine("ACME ARMS", "Q1", serial, t, "9MM")


def form(serial="00123", d=D, t="SILENCER", kind="nics", last="TESTER", txn="PF1000001", **kw):
    f = Form4473(transaction_number=txn, source_filename=f"{txn}_E4473.pdf", source_path=f"/synthetic/{txn}_E4473.pdf",
                 firearms=[line(serial, t)], total_firearms="one", last_name=last, first_name="ALPHA",
                 birth_date="01/01/1990", state="AZ", citizenship_usa=True, category_other=True,
                 box23_certification_date=d, box26a_id_type="AZ DL", box26a_id_number="D0000000",
                 box26a_id_expiration="01/01/2030", box36_date_transferred=d)
    if kind == "nics":
        f.box27a_date_transmitted, f.box27b_ntn, f.box27c_response = d, "9ZZ" + txn[-6:], "Proceed"
    elif kind == "cwp":
        f.box29_permit_exempt, f.box29_permit_type, f.box29_permit_number = True, "AZ CWP", "PERMIT777"
    elif kind == "nfa":
        f.box28_nfa_exempt = True
    for k, v in kw.items():
        setattr(f, k, v)
    return f


def hw(name="scan_20261105.pdf"):
    return Form4473(skipped_unreadable=True, source_filename=name, source_path=f"/synthetic/{name}")


def f4(serial="00123", name="ALPHA TESTER", ctrl="2026001"):
    return Form4Record(source_path=f"/synthetic/f4_{ctrl}.pdf", source_filename=f"f4_{ctrl}.pdf",
                       atf_control_number=ctrl, transferee_name=name, manufacturer="ACME ARMS",
                       firearm_type="SILENCER", caliber="9MM", model="Q1", serial_number=serial)


def run(recs, forms=(), f4s=(), status=nr.F4_APPROVED, **kw):
    forms, f4s = list(forms), list(f4s)
    res = [run_audit(f, recs, form4_records=f4s) for f in forms]
    summ = build_batch_summary(recs, res, forms, form4_records=f4s)
    return nr.reconcile(recs, forms, res, f4s, summary=summ,
                        form4_status={x.source_path: status for x in f4s}, **kw)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = nr.ReviewStore(self.tmp.name)

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def one(self, *a, **k):
        recs = run(*a, **k)["records"]
        self.assertEqual(len(recs), 1)
        return recs[0]

    def approve(self, rec, dec=FULL, **kw):
        kw.setdefault("registration", nr.REG_VERIFIED)
        return nr.effective(rec, self.store.save_review(rec, dec, **kw))


class Classification(Base):
    def test_types(self):
        for t, c in [("Silencer", nr.SILENCER), ("SUPPRESSOR", nr.SILENCER), ("Short-barreled rifle", nr.SBR),
                     ("SBR", nr.SBR), ("SHORT BARREL SHOTGUN", nr.SBS), ("SBS", nr.SBS),
                     ("Any other weapon", nr.AOW), ("AOW", nr.AOW), ("MACHINEGUN", nr.MG),
                     ("Machine Gun", nr.MG), ("Destructive Device", nr.DD)]:
            self.assertEqual(nr.classify_nfa_type(t)[0], c, t)
        self.assertEqual(self.one([ad(t="Suppressor")])["type"], "Suppressor")

    def test_atf_two_letter_codes(self):
        for t, c in [("SI", nr.SILENCER), ("SR", nr.SBR), ("ss", nr.SBS), ("AW", nr.AOW),
                     ("MG", nr.MG), ("DD", nr.DD)]:
            self.assertEqual(nr.classify_nfa_type(t)[0], c, t)
        self.assertEqual(nr.classify_nfa_type("SS RIFLE")[0], "")
        r = self.one([ad(t="SI")], [form(t="SILENCER")])
        self.assertEqual((r["type"], r["category"]), ("SI", nr.CAT_NICS))

    def test_model_name_ignored(self):
        self.assertEqual(run([ad(t="RIFLE", model="SBR SUPPRESSOR")])["records"], [])

    def test_uncertain_goes_to_queue(self):
        v = nr.effective(self.one([ad(t="CLASS 3")]))
        self.assertEqual(v["nfa_class"], nr.UNCERTAIN)
        self.assertTrue(v["in_queue"])

    def test_date_range(self):
        snap = run([ad("A1"), ad("B2", d="03/01/2026"), ad("C3", d="")],
                   date_bounds=(date(2026, 11, 1), date(2026, 11, 30)))
        self.assertEqual({r["serial"] for r in snap["records"]}, {"A1", "C3"})
        self.assertEqual(snap["outside_range"], 1)


class Categories(Base):
    def test_nics(self):
        r = self.one([ad()], [form()])
        self.assertEqual((r["category"], r["format"], r["method"]), (nr.CAT_NICS, nr.FMT_E, nr.M_NICS))
        self.assertFalse(nr.effective(r)["in_report"])

    def test_cwp(self):
        self.assertEqual(self.one([ad()], [form(kind="cwp")])["category"], nr.CAT_CWP)

    def test_approved_form4(self):
        r = self.one([ad()], [form(kind="nfa")], [f4()])
        self.assertEqual(r["category"], nr.CAT_FORM4)
        self.assertIn("Matching approved Form 4", r["evidence"])

    def test_nics_and_form4(self):
        r = self.one([ad()], [form()], [f4()])
        self.assertEqual((r["category"], r["method"]), (nr.CAT_FORM4, nr.M_NICS))
        self.assertTrue(any("NICS" in e for e in r["evidence"]))

    def test_pending_and_unverified_form4(self):
        for st in (nr.F4_PENDING, nr.F4_DENIED, nr.F4_UNVERIFIED):
            r = self.one([ad()], [form()], [f4()], status=st)
            self.assertEqual(r["category"], nr.CAT_MISSING)
            self.assertTrue(nr.effective(r)["in_queue"])
            self.assertEqual(self.approve(r, ["nics_verified"])["category"], nr.CAT_MISSING)

    def test_status_detection(self):
        self.assertEqual(nr.detect_form4_status("Status: APPROVED"), nr.F4_APPROVED)
        self.assertEqual(nr.detect_form4_status("APPROVED\n10/01/2026"), nr.F4_APPROVED)
        self.assertEqual(nr.detect_form4_status("Status: Pending Research"), nr.F4_PENDING)
        self.assertEqual(nr.detect_form4_status("Status: Disapproved"), nr.F4_DENIED)
        self.assertEqual(nr.detect_form4_status("Approved (With the following conditions, if any)\n"
                                                "Disapproved (For the following reasons)"), nr.F4_UNVERIFIED)

    def test_conflict(self):
        r = self.one([ad()], [form()], [f4(name="OTHER PERSON")])
        self.assertEqual(r["category"], nr.CAT_CONFLICT)
        r = self.one([ad()], [form(box29_permit_exempt=True, box29_permit_type="AZ CWP", box29_permit_number="1")])
        self.assertEqual(r["category"], nr.CAT_CONFLICT)
        self.assertFalse(nr.effective(r)["in_report"])

    def test_missing_dealer_inventory_void(self):
        snap = run([ad("A1"), ad("B2", name="SOME GUN SHOP"), ad("C3", d=""), ad("D4", voided=True)])
        cats = {r["serial"]: r["category"] for r in snap["records"]}
        self.assertEqual(cats, {"A1": nr.CAT_MISSING, "B2": nr.CAT_DEALER, "C3": nr.CAT_INVENTORY, "D4": nr.CAT_VOID})
        c = nr.counts(nr.build_view(snap))
        self.assertEqual((c["total"], c["applicable"], c["dealer"]), (4, 1, 1))
        for r in snap["records"]:
            if r["serial"] != "A1":
                with self.assertRaises(ValueError):
                    self.store.save_review(r, FULL)

    def test_other_doc(self):
        r = self.one([ad()], other_paths=["/synthetic/FORM5_00123.pdf"])
        self.assertEqual(r["category"], nr.CAT_OTHER)

    def test_repeated_serial(self):
        snap = run([ad(), ad(d="12/01/2026", name="SAMPLE, ALPHA", source_row=2)],
                   [form(), form(d="12/01/2026", last="SAMPLE", txn="PF1000002", kind="cwp")])
        self.assertEqual([r["category"] for r in snap["records"]], [nr.CAT_NICS, nr.CAT_CWP])
        self.assertNotEqual(snap["records"][0]["id"], snap["records"][1]["id"])

    def test_duplicate_imports(self):
        r = self.one([ad(), ad(source_digest="zzz", source_page=9)],
                     [form(), form(source_path="/other/copy.pdf")], [f4(), f4()])
        self.assertEqual(r["category"], nr.CAT_FORM4)

    def test_multi_firearm(self):
        f = form(firearms=[line(), line("B2"), line("C3", "PISTOL")], total_firearms="three")
        snap = run([ad(), ad("B2"), ad("C3", t="PISTOL")], [f])
        self.assertEqual([r["category"] for r in snap["records"]], [nr.CAT_NICS, nr.CAT_NICS])

    def test_cancelled(self):
        f = form(box36_date_transferred="")
        r = self.one([ad()], [f])
        self.assertEqual(r["category"], nr.CAT_CONFLICT)
        self.assertFalse(self.approve(r)["in_report"])
        r = self.one([ad()], [form(last="ELSE", box27c_response="Denied")])
        self.assertEqual(r["category"], nr.CAT_MISSING)

    def test_incomplete_nics(self):
        self.assertEqual(self.one([ad()], [form(box27c_response="Delayed")])["category"], nr.CAT_MISSING)

    def test_versions_and_revisions(self):
        r = self.one([ad()], [form()], superseded={"PF1000001": ["old.pdf"]})
        self.assertIn("superseded", [d["kind"] for d in r["docs"]])
        r = self.one([ad()], [form()], version_warnings=["PF1000001: multiple completed versions; review"])
        self.assertEqual(r["category"], nr.CAT_CONFLICT)
        self.assertEqual(nr.detect_form_revision(form(raw_text_by_page={1: "Revised August 2023"})), "2023-08")
        r = self.one([ad()], [form(raw_text_by_page={1: "Revised October 2016"})])
        self.assertEqual(r["category"], nr.CAT_MISSING)


class Review(Base):
    def test_handwritten(self):
        r = self.one([ad()], [hw()])
        self.assertEqual(r["category"], nr.CAT_HW)
        self.assertTrue(nr.effective(r)["in_queue"])
        v = self.approve(r, ["cwp_verified", "no_form4"], evidence=r["docs"])
        self.assertEqual((v["category"], v["format"]), (nr.CAT_CWP, nr.FMT_HW))
        self.assertTrue(v["category_label"].startswith("Handwritten 4473"))
        self.assertTrue(v["in_report"])

    def test_report_gates(self):
        r = self.one([ad()], [form()])
        self.assertFalse(self.approve(r, ["nics_verified"])["in_report"])
        self.assertFalse(self.approve(r, registration=nr.REG_UNVERIFIED)["in_report"])
        self.assertFalse(self.approve(r, stage=nr.STAGE_PENDING)["in_report"])
        self.assertFalse(self.approve(r, stage=nr.STAGE_REPORTED)["in_report"])
        self.assertFalse(self.approve(r, ["unable"])["in_report"])
        self.assertEqual(self.approve(r, ["incorrect"])["category"], nr.CAT_MISSING)
        self.assertTrue(self.approve(r)["in_report"])
        with self.assertRaises(ValueError):
            self.store.save_review(r, ["form4_approved", "no_form4"])

    def test_restricted_and_dates(self):
        for t in ("MACHINE GUN", "DESTRUCTIVE DEVICE"):
            r = self.one([ad(t=t)], [form(t=t)])
            self.assertFalse(self.approve(r)["in_report"])
            with self.assertRaises(ValueError):
                self.store.save_review(r, FULL, nfa_class=nr.SBR)
        self.assertFalse(self.approve(self.one([ad(d="10/08/2026")], [form(d="10/08/2026")]))["in_report"])
        self.assertTrue(self.approve(self.one([ad(d="10/09/2026")], [form(d="10/09/2026")]))["in_report"])

    def test_persistence_and_reconsideration(self):
        snap = run([ad()], [form()])
        r = snap["records"][0]
        self.store.save_snapshot("s1", "x", snap)
        self.approve(r, notes="checked")
        self.store.close()
        self.store = nr.ReviewStore(self.tmp.name)
        v = nr.build_view(self.store.load_snapshot("s1"), self.store)[0]
        self.assertEqual((v["notes"], v["in_report"]), ("checked", True))
        again = run([ad(source_page=7), ad("Z9")], [form(source_path="/moved/a.pdf")])
        self.assertTrue(nr.build_view(again, self.store)[0]["in_report"])
        changed = run([ad()], [form()], [f4()])
        v = nr.build_view(changed, self.store)[0]
        self.assertEqual((v["status"], v["in_report"], v["notes"]), (nr.R_RECONSIDER, False, "checked"))
        self.store.reverse(r["id"])
        self.assertIsNone(self.store.current(r["id"]))
        self.assertEqual(len(self.store.history(r["id"])), 2)

    def test_attachment(self):
        src = Path(self.tmp.name) / "doc.pdf"
        src.write_bytes(b"synthetic")
        a = self.store.add_attachment("id1", src)
        self.store.add_attachment("id1", src)
        self.assertEqual(len(self.store.attachments("id1")), 1)
        self.assertNotEqual(a["path"], str(src))
        self.assertEqual(src.read_bytes(), b"synthetic")

    def test_export(self):
        snap = run([ad(), ad("B2")], [form()])
        self.approve(snap["records"][0], notes="SECRETNOTE")
        view = nr.build_view(snap, self.store)
        rows = nr.report_rows(view, [v["id"] for v in view])
        tsv = nr.to_tsv(rows)
        self.assertEqual(tsv, "Date of Transfer\tManufacturer / Importer\tModel\tType\tCaliber / Gauge\tSerial Number"
                              "\r\n11/05/2026\tACME ARMS\tQ1\tSILENCER\t9MM\t00123")
        self.assertEqual(list(csv.reader(io.StringIO(nr.to_csv(rows))))[1][5], "00123")
        for out in (tsv, nr.to_csv(rows), nr.to_printable_html(rows)):
            for bad in ("SECRETNOTE", "TESTER", "9ZZ"):
                self.assertNotIn(bad, out)
        self.assertIn('id="nfa-reconciliation"', render_section(snap, view))


class Integration(Base):
    def test_compliance_unchanged(self):
        recs = [ad(t="SBR", d="09/01/2026")]
        f = form(t="SBR", d="09/01/2026")
        res = run_audit(f, recs, form4_records=[])
        codes = {x.code: x.severity for x in res.findings}
        self.assertEqual(codes.get("nfa_box28_required"), "actual_error")
        self.assertEqual(codes.get("nfa_form4_required"), "actual_error")
        before = copy.deepcopy((res, recs, f))
        summ = build_batch_summary(recs, [res], [f], form4_records=[])
        s_before = copy.deepcopy({k: v for k, v in vars(summ).items()})
        nr.reconcile(recs, [f], [res], [], summary=summ)
        self.assertEqual((res, recs, f), before)
        self.assertEqual(vars(summ), s_before)

    def test_gunbook_adapter(self):
        from gunbook_beta import AuditRegistry, GunBookWorkspace
        reg = AuditRegistry(Path(self.tmp.name))
        a = reg.create("T", "PF1", "11/01/2026", "11/30/2026")
        ws = GunBookWorkspace(a.db_path)
        pdf = Path(self.tmp.name) / "ad.pdf"
        pdf.write_bytes(b"%PDF synthetic")
        with mock.patch("ad_book_parser.parse_ad_book", return_value=[ad(), ad("B2", d="02/01/2026", source_row=2)]):
            ws.import_ad_book(str(pdf))
        snap = nr.reconcile_gunbook_workspace(ws, [form()])
        self.assertEqual(len(snap["records"]), 1)
        self.assertEqual(snap["records"][0]["category"], nr.CAT_NICS)
        self.assertTrue(snap["records"][0]["source_record_id"])
        ws.close()
        reg.close()

    def test_bulk_pipeline_and_ui(self):
        try:
            import tkinter as tk
            root = tk.Tk()
        except Exception as exc:
            self.skipTest(f"no display: {exc}")
        root.withdraw()
        try:
            import main_app
            from batch_filter import FilterResult
            from nfa_reconciliation_ui import NFAReconciliationWindow
            tmp = Path(self.tmp.name)
            book = tmp / "book.pdf"
            book.write_bytes(b"synthetic")
            app = main_app.AuditApp.__new__(main_app.AuditApp)
            app.mode, app.ad_path, app.form_paths, app._settings, app._timeout = "bulk", str(book), ["x.pdf"], {}, 5
            runner = lambda m, n, a, t, c: {"parse_ad_book": [ad()], "parse_4473": form()}.get(n, [])
            with mock.patch.dict(os.environ, {"LOCALAPPDATA": str(tmp)}), \
                    mock.patch.object(main_app, "APP_DIR", tmp), \
                    mock.patch.object(main_app, "filter_and_resolve", return_value=FilterResult(final_paths=["x.pdf"])):
                out = app._run_pipeline_impl(runner=runner)
                self.assertIn('id="nfa-reconciliation"', Path(out[0]).read_text(encoding="utf-8"))
                store = nr.ReviewStore()
                snap = store.load_snapshot(app._nfa_snap_id)
                win = NFAReconciliationWindow(root, snap, store=store, snap_id=app._nfa_snap_id)
                win._show(snap["records"][0]["id"])
                for k in FULL:
                    win.dec[k].set(True)
                win.o["registration"].set(nr.REG_VERIFIED)
                win.save()
                self.assertEqual(len(win.rep.get_children()), 1)
                win.copy()
                self.assertIn("00123", win.clipboard_get())
                win.export_csv(str(tmp / "o.csv"))
                win.close()
        finally:
            root.destroy()


if __name__ == "__main__":
    unittest.main()
