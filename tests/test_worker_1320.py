import sys, unittest, threading
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'parsers'))
from audit_recovery import ReusableWorker, Cancelled
class WorkerTests(unittest.TestCase):
    def test_reuse_recycle_timeout(self):
        w=ReusableWorker(2)
        try:
            a=w.call('os','getpid',(),5)
            self.assertEqual(a,w.call('os','getpid',(),5))
            self.assertNotEqual(a,w.call('os','getpid',(),5))
            with self.assertRaises(TimeoutError): w.call('time','sleep',(5,),.2)
            self.assertEqual(w.call('operator','add',(2,3),5),5)
        finally: w.close()
    def test_cancel(self):
        w=ReusableWorker(); e=threading.Event(); e.set()
        try:
            with self.assertRaises(Cancelled): w.call('time','sleep',(5,),5,e)
        finally: w.close()
