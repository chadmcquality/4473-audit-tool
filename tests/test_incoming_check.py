import unittest, tempfile, os, sqlite3, json, tkinter as tk
from pathlib import Path
from unittest.mock import patch
from incoming_check import IncomingCheck, save_check, log_path

class IncomingTests(unittest.TestCase):
    def test_save_and_validation(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'checks.db'
            with self.assertRaises(ValueError): save_check([('', 'ABC')], ['ABC'], '', path=p)
            self.assertFalse(p.exists())
            r=save_check([('Test A','ABC-1'),('','XYZ')], ['abc-1','XY2'], 'ab', path=p)
            self.assertEqual([x['match'] for x in r],[True,False])
            with sqlite3.connect(p) as db:
                self.assertEqual(db.execute('select employee from checks').fetchone()[0],'AB')
    def test_ui(self):
        root=tk.Tk()
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ,{'LOCALAPPDATA':d}):
            w=IncomingCheck(root,{'store_name':'TEST'}); root.update()
            n,s,f=w.rows[0]; n.set('Test A'); field=[x for x in f.winfo_children() if isinstance(x, __import__('tkinter').ttk.Entry)][1]
            field.insert(0,'bad'); self.assertEqual(s.get(),'')
            w.clipboard_clear(); w.clipboard_append('ABC-1'); w.paste(s)
            w.add(); w.clipboard_clear(); w.clipboard_append('XYZ'); w.paste(w.rows[1][1]); w.verify(); root.update()
            self.assertEqual(len(w.entries),2); e=w.entries[0]; e.event_generate('<<Paste>>'); root.update(); self.assertEqual(e.get(),'')
            e.insert(0,'ABC-1'); w.entries[1].insert(0,'XY2'); w.initials.insert(0,'AB'); w.finish(); root.update()
            self.assertTrue(log_path().exists()); self.assertFalse(w.expected)
        root.destroy()
if __name__=='__main__': unittest.main()
