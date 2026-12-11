"""Spanish e4473 parsing — Section B / category / 27.c (Aprobada)."""
import unittest
from pathlib import Path

from form4473_parser import parse_4473
from audit_engine import run_audit

SPANISH_SAMPLE = Path(
    "/home/ubuntu/.cursor/projects/agent-repos-pawn-co-dashboard/uploads/spanish_6662.pdf"
)


@unittest.skipUnless(SPANISH_SAMPLE.is_file(), "Spanish sample PDF not present in this environment")
class Spanish4473Sample(unittest.TestCase):
    def test_section_b_and_category_parse(self):
        form = parse_4473(str(SPANISH_SAMPLE))
        self.assertFalse(form.skipped_unreadable)
        self.assertTrue(form.last_name)
        self.assertTrue(form.first_name)
        self.assertEqual(form.state, "AZ")
        self.assertTrue(form.zip_code)
        self.assertTrue(form.city)
        self.assertTrue(form.address_number_street)
        self.assertTrue(form.birth_date)
        self.assertTrue(form.citizenship_usa)
        self.assertTrue(form.category_handgun)
        self.assertEqual(form.box27c_response, "Proceed")
        self.assertTrue(form.firearms)
        self.assertTrue(form.firearms[0].serial_number)

        result = run_audit(form, [], business_state="AZ")
        codes = {f.code for f in result.findings}
        # The prior false positive: handgun + blank Box 10 state.
        self.assertNotIn("restricted_firearm_residency_unreadable", codes)


class SpanishResponseWords(unittest.TestCase):
    def test_aprobada_recognized_as_proceed(self):
        # Lightweight unit check of the 27.c word forms without a PDF.
        from form4473_parser import Form4473, _parse_page2

        class DummyPage:
            pass

        form = Form4473()
        text = (
            "Sección C - Must\n"
            "23. Fecha de certificación\nMonth Day Year\n1 2 2026\n"
            "24. Categoría de arma(s)\nX Armas cortas Armas largas Otras armas de fuego\n"
            "(i.e. pistolas)\n"
            "27.a. Incluya la fecha\nMonth Day Year\n1 2 2026\n"
            "27.c. La respuesta inicialmente proporcionada por NICS fue: X Aprobada\n"
            "27.d. Antes de la transferencia\n"
        )
        _parse_page2(DummyPage(), text, form)
        self.assertEqual(form.box27c_response, "Proceed")
        self.assertTrue(form.category_handgun)


if __name__ == "__main__":
    unittest.main()
