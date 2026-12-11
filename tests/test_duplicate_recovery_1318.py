import unittest
from types import SimpleNamespace
from parsers.batch_filter import select_final_versions, _classify_by_filename

class DuplicateRecovery(unittest.TestCase):
    def test_newest_first_timeout_and_cancelled(self):
        paths=[f'/tmp/PF10003530320260603{t}_E4473.pdf' for t in ('1219','1220','1222','1345')]
        calls=[]; failures=[]; progress=[]
        def reader(module,name,path):
            calls.append(path)
            self.assertEqual(name,'parse_4473')
            if path==paths[3]: raise TimeoutError('20 seconds')
            return SimpleNamespace(transaction_number='PF100035303', skipped_unreadable=False, box27d_used=False, box27c_response='Cancelled' if path==paths[2] else 'Proceed', box36_date_transferred='6/3/2026' if path!=paths[0] else '')
        r=select_final_versions(paths, reader=reader, failures=failures, progress=lambda *a:progress.append(a))
        self.assertEqual(calls,paths[::-1]); self.assertEqual(r.final_paths,[paths[1]])
        self.assertEqual(failures[0][0],paths[3]); self.assertTrue(any('Duplicate' in a[0] for a in progress))
        self.assertNotIn(paths[3].split('/')[-1],r.superseded['PF100035303'])
    def test_type_suffix(self):
        self.assertEqual(_classify_by_filename('PF10003310202606031054_E4473.pdf'),'4473')
        self.assertEqual(_classify_by_filename('PF100035299202606031141_E3310.4.pdf'),'3310')
        self.assertIsNone(_classify_by_filename('PF100035710202606101256_Scanned_2026.pdf'))
