"""v1.3.44 — sell-package compliance disclaimer surfaces (file reads only).

Version pins accept any 1.3.x so later sell-settings bumps (e.g. 1.3.45) do not
break this regression suite.
"""

from __future__ import annotations

import re
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_VERSION_RE = re.compile(r"1\.3\.\d+")


class TermsOfUseDisclaimer(unittest.TestCase):
    def test_required_sections_and_themes(self):
        text = (ROOT / "TERMS_OF_USE.md").read_text(encoding="utf-8")
        lowered = text.lower()
        self.assertIn("## 4. Compliance responsibility (important)", text)
        self.assertIn("## 5. Background checks before release", text)
        self.assertIn("## 6. No warranty / limitation of liability", text)
        self.assertIn("federal", lowered)
        self.assertIn("state", lowered)
        self.assertIn("local", lowered)
        self.assertIn("double-check", lowered)
        self.assertIn("helper", lowered)
        self.assertIn("always fully review the original 4473", lowered)
        self.assertIn("remains your responsibility", lowered)
        self.assertIn("nics", lowered)
        self.assertIn("authorize transfers", lowered)
        self.assertIn("as is", lowered)
        self.assertIn("not liable", lowered)


class SetupWizardSourceDisclaimer(unittest.TestCase):
    def test_terms_short_and_checkbox_without_importing_tk(self):
        # Do not import setup_wizard — it pulls tkinter (missing on Linux agents).
        src = (ROOT / "setup_wizard.py").read_text(encoding="utf-8")
        self.assertTrue(src.split("TERMS_SHORT", 1)[1].lstrip().startswith("= ("))
        # TERMS_SHORT string value must start with COMPLIANCE DISCLAIMER:
        start = src.index('TERMS_SHORT = (')
        snippet = src[start:start + 400]
        self.assertIn('"COMPLIANCE DISCLAIMER:', snippet)
        self.assertIn("background check", src.lower())
        self.assertIn("not liable", src.lower())
        self.assertIn("as is", src.lower())
        self.assertIn("federal", src.lower())
        self.assertIn("state", src.lower())
        self.assertIn("local", src.lower())
        self.assertIn('self.geometry("580x620")', src)
        self.assertIn("compliance responsibility", src.lower())
        self.assertIn("background-check", src.lower())
        self.assertIn("no copying", src.lower())


class CustomerReadmeDisclaimer(unittest.TestCase):
    def test_important_responsibility_block(self):
        text = (ROOT / "packaging" / "CUSTOMER_README.txt").read_text(encoding="utf-8")
        self.assertIn("IMPORTANT — YOUR RESPONSIBILITY", text)
        lowered = text.lower()
        self.assertIn("federal", lowered)
        self.assertIn("helper", lowered)
        self.assertIn("not legal advice", lowered)
        self.assertIn("original 4473", lowered)
        self.assertIn("background check", lowered)
        self.assertIn("as is", lowered)
        self.assertIn("not liable", lowered)


class MainAppDisclaimerSurfaces(unittest.TestCase):
    def test_version_about_disclaimer_and_landing(self):
        src = (ROOT / "main_app.py").read_text(encoding="utf-8")
        m = re.search(r'VERSION = "v(1\.3\.\d+)"', src)
        self.assertIsNotNone(m, "VERSION must be v1.3.x")
        self.assertIn('"DISCLAIMER"', src)
        self.assertIn("Helper / double-check only — not legal advice.", src)
        self.assertIn("NOT LIABLE", src)
        self.assertIn("Helper tool only — you must know the law", src)
        self.assertIn("background check required before release", src.lower())
        ver = (ROOT / "version.txt").read_text(encoding="utf-8").strip()
        self.assertRegex(ver, r"^1\.3\.\d+$")
        self.assertEqual(ver, m.group(1))


class ReportFooterDisclaimer(unittest.TestCase):
    def test_footer_themes_in_generator_and_output(self):
        src = (ROOT / "parsers" / "report_generator.py").read_text(encoding="utf-8")
        self.assertIn("Helper tool only", src)
        self.assertIn("not legal advice", src)
        self.assertIn("Background check required before release", src)
        self.assertIn("Authors not liable", src)
        self.assertIn("TERMS_OF_USE.md", src)

        from batch_summary import BatchSummary
        from report_generator import generate_report

        summary = BatchSummary(ad_date_range="01/01/2026 - 01/31/2026")
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "r.html"
            generate_report(summary, [], [], str(out))
            html = out.read_text(encoding="utf-8")
        self.assertIn("Helper tool only", html)
        self.assertIn("not legal advice", html)
        self.assertIn("Background check required before release", html)
        self.assertIn("Authors not liable", html)
        self.assertIn("TERMS_OF_USE.md", html)


class DocsMentionDisclaimer(unittest.TestCase):
    def test_sales_changelog_readme(self):
        sales = (ROOT / "SALES_AND_ROLLOUT.md").read_text(encoding="utf-8")
        self.assertIn("Customer legal disclaimer", sales)
        self.assertIn("IMPORTANT — YOUR RESPONSIBILITY", sales)
        changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
        self.assertRegex(changelog, _VERSION_RE)
        self.assertIn("compliance disclaimer", changelog.lower())
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertRegex(readme, _VERSION_RE)
        testing = (ROOT / "TESTING.md").read_text(encoding="utf-8")
        self.assertIn("test_sell_disclaimer_1344.py", testing)
        status = (ROOT / "DEVELOPMENT_STATUS.md").read_text(encoding="utf-8")
        self.assertRegex(status, _VERSION_RE)


if __name__ == "__main__":
    unittest.main()
