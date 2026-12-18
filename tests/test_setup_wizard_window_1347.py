"""v1.3.47 — first-run setup window is resizable, scrollable, screen-fitted.

Source / file reads only. Do not import setup_wizard (tkinter may be missing).
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class SetupWizardWindowSource(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.src = (ROOT / "setup_wizard.py").read_text(encoding="utf-8")

    def test_title_and_terms_unchanged(self):
        self.assertIn('self.title("4473 Audit Tool — First-Run Setup")', self.src)
        self.assertIn("FIRST-RUN SETUP", self.src)
        self.assertIn("TERMS_SHORT = (", self.src)
        self.assertIn('"COMPLIANCE DISCLAIMER:', self.src)
        self.assertIn("def _save(self):", self.src)
        self.assertIn("def _quit(self):", self.src)
        self.assertIn("def _browse(self):", self.src)

    def test_resizable_minsize_and_scroll(self):
        self.assertIn("self.resizable(True, True)", self.src)
        self.assertNotIn("self.resizable(False, False)", self.src)
        self.assertTrue(
            "self.minsize(520, 420)" in self.src
            or "self.minsize(_MIN_W, _MIN_H)" in self.src,
            "minsize must be 520x420",
        )
        self.assertIn("520", self.src)
        self.assertIn("420", self.src)
        self.assertIn("tk.Canvas", self.src)
        self.assertIn("ttk.Scrollbar", self.src)
        self.assertIn("MouseWheel", self.src)

    def test_buttons_packed_bottom(self):
        self.assertIn("Save & Continue", self.src)
        self.assertIn('text="Quit"', self.src)
        self.assertRegex(self.src, r'btns\.pack\(\s*side=["\']bottom["\']')
        save_at = self.src.index("Save & Continue")
        bottom_at = self.src.index('side="bottom"')
        self.assertLess(bottom_at, save_at + 80)

    def test_screen_fitted_geometry(self):
        self.assertIn("winfo_screenwidth", self.src)
        self.assertIn("winfo_screenheight", self.src)
        self.assertNotIn('self.geometry("580x620")', self.src)

    def test_form_body_inside_canvas(self):
        canvas_at = self.src.index("tk.Canvas")
        store_at = self.src.index("Store name")
        self.assertLess(canvas_at, store_at)
        scroll_at = self.src.index("ttk.Scrollbar")
        self.assertGreater(scroll_at, 0)


class VersionBump1347(unittest.TestCase):
    def test_version_files(self):
        src = (ROOT / "main_app.py").read_text(encoding="utf-8")
        m = re.search(r'VERSION = "v(1\.3\.\d+)"', src)
        self.assertIsNotNone(m, "VERSION must be v1.3.x")
        ver = (ROOT / "version.txt").read_text(encoding="utf-8").strip()
        self.assertEqual(ver, "1.3.47")
        self.assertEqual(m.group(1), "1.3.47")

    def test_docs_mention_window_fix(self):
        changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
        self.assertIn("1.3.47", changelog)
        testing = (ROOT / "TESTING.md").read_text(encoding="utf-8")
        self.assertIn("test_setup_wizard_window_1347.py", testing)
        status = (ROOT / "DEVELOPMENT_STATUS.md").read_text(encoding="utf-8")
        self.assertIn("1.3.47", status)
        guide = (ROOT / "USER_GUIDE.md").read_text(encoding="utf-8")
        self.assertIn("1.3.47", guide)


if __name__ == "__main__":
    unittest.main()
