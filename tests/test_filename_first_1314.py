import unittest
from unittest.mock import patch
from parsers.batch_filter import select_final_versions

class FilenameFirstTests(unittest.TestCase):
    def test_unique_files_are_not_opened(self):
        files = ['/tmp/PF100029952202607281433_E4473.pdf', '/tmp/PF100029953202607281433_E4473.pdf']
        with patch('parsers.batch_filter._pdf_transaction') as printed, patch('parsers.batch_filter._has_box36') as box:
            result = select_final_versions(files)
        self.assertEqual(result.final_paths, files)
        printed.assert_not_called()
        box.assert_not_called()

    def test_newest_completed_wins_and_older_versions_preserved(self):
        old = '/tmp/PF100029952202607281100_E4473.pdf'
        middle = '/tmp/PF100029952202607281200_E4473.pdf'
        new = '/tmp/PF100029952202607281300_E4473.pdf'
        calls = []
        def check(path):
            calls.append(path)
            return path in (old, middle)
        with patch('parsers.batch_filter._pdf_transaction', return_value='PF100029952'), patch('parsers.batch_filter._has_box36', side_effect=check):
            result = select_final_versions([old, new, middle])
        self.assertEqual(calls, [new, middle, old])
        self.assertEqual(result.final_paths, [middle])
        self.assertEqual(set(result.superseded['PF100029952']), {old.split('/')[-1], new.split('/')[-1]})
        self.assertTrue(result.version_warnings)

    def test_no_completed_version_selects_newest_with_warning(self):
        a='/tmp/PF100029952202607281433_E4473.pdf'
        b='/tmp/PF100029952202607281600_E4473.pdf'
        with patch('parsers.batch_filter._pdf_transaction', return_value=None), patch('parsers.batch_filter._has_box36', return_value=False):
            result=select_final_versions([a,b])
        self.assertEqual(result.final_paths, [b])
        self.assertIn('none has a readable Box 36', result.version_warnings[0])

if __name__ == '__main__': unittest.main()
