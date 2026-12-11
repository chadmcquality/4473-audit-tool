import sys, unittest, tempfile
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'parsers'))
from report_generator import attachment_evidence_strict
from audit_recovery import Project
class Finalization(unittest.TestCase):
    def test_missing_attachment_is_failure(self):
        with self.assertRaises(FileNotFoundError): attachment_evidence_strict('/nonexistent.pdf')
    def test_invalid_pdf_is_failure(self):
        with tempfile.TemporaryDirectory() as d:
            f=Path(d)/'bad.pdf'; f.write_text('not a pdf')
            p=Project(Path(d)/'audit.sqlite3')
            try:
                with self.assertRaises(RuntimeError): p.parse('report_generator','attachment_evidence_strict',str(f),20,None)
                self.assertEqual(p.db.execute('select count(*) from failures').fetchone()[0],1)
            finally: p.close()
if __name__=='__main__': unittest.main()
