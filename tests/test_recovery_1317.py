import os, sys, tempfile, time, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'parsers'))
from audit_recovery import Project, isolated
class Recovery(unittest.TestCase):
    def test_timeout_then_continue(self):
        with self.assertRaises(TimeoutError): isolated('time','sleep',(5,),.3)
        self.assertEqual(isolated('operator','add',(2,3),5),5)
    def test_checkpoint(self):
        with tempfile.TemporaryDirectory() as d:
            f=Path(d)/'a.txt'; f.write_text('test')
            p=Project(Path(d)/'p.sqlite3'); p.add([str(f)],'form')
            self.assertEqual(p.parse('os.path','basename',str(f),5,None),'a.txt'); p.close()
            p=Project(Path(d)/'p.sqlite3'); self.assertEqual(p.paths('form'),[str(f)])
            self.assertEqual(p.parse('os.path','basename',str(f),0,None),'a.txt'); p.close()
if __name__=='__main__': unittest.main()
