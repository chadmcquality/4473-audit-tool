import unittest
from unittest.mock import patch
from parsers.batch_filter import parse_bravo_filename, select_final_versions

class FilenameVersionTests(unittest.TestCase):
    def test_formats(self):
        for name in ('PF100029952202607281433_E4473.pdf', 'PF100029952_20260728_1433_E4473 (2).pdf'):
            self.assertEqual(parse_bravo_filename(name)['transaction'], 'PF100029952')
        self.assertIsNone(parse_bravo_filename('PF100029952202699991433_E4473.pdf'))

    def test_completed_beats_newer_cancelled(self):
        a='/tmp/PF100029952202607281433_E4473.pdf'
        b='/tmp/PF100029952202607281600_E4473.pdf'
        with patch('parsers.batch_filter._pdf_transaction', return_value='PF100029952'), patch('parsers.batch_filter._has_box36', side_effect=lambda p:p==a):
            r=select_final_versions([a,b])
        self.assertEqual(r.final_paths,[a])

    def test_conflict_not_grouped(self):
        a='/tmp/PF100029952202607281433_E4473.pdf'
        b='/tmp/PF100029952202607281600_E4473.pdf'
        with patch('parsers.batch_filter._pdf_transaction', side_effect=['PF100029952','PF200000001']):
            r=select_final_versions([a,b])
        self.assertEqual(len(r.final_paths),2)
        self.assertTrue(r.version_warnings)

if __name__=='__main__': unittest.main()
