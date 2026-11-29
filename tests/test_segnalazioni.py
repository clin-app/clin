"""Problemi segnalati da chi ha provato Clin su una lettera di dimissione vera (riprodotti con dati inventati)."""
import os
import platform
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import anonymize_engine as ae  # noqa: E402
import clin_ocr  # noqa: E402


def covered(text: str) -> str:
    with mock.patch("clin_llm.entities", return_value=[]):
        return " | ".join(m.text for m in ae.find_matches(text, 10))


class TestMicrorganismi(unittest.TestCase):
    def test_germi_restano_interi(self):
        t = ("Polmonite atipica da Chlamydophila pneumoniae (IgM positive). CHLAMYDOPHILA PNEUMONIAE. Chlamydia "
             "trachomatis negativa. Moraxella catarrhalis, Legionella pneumophila, Candida albicans, K. pneumoniae KPC.")
        self.assertEqual(covered(t), "")
        spans = ae._protected_spans(t, [])
        for germ in ("Chlamydophila pneumoniae", "CHLAMYDOPHILA PNEUMONIAE", "Moraxella catarrhalis", "Candida albicans"):
            start = t.index(germ)
            self.assertTrue(any(s <= start and start + len(germ) <= e for s, e in spans), germ)

    def test_nomi_di_persona_uguali_a_un_genere(self):
        self.assertIn("Candida Rossi", covered("Ricoverata la signora Candida Rossi per febbre."))
        self.assertIn("Gemella Bianchi", covered("Paziente: Gemella Bianchi"))


class TestGenitivoInglese(unittest.TestCase):
    def test_jonathans(self):
        text = "Jonathan's wife was informed. Jonathan was discharged."
        with mock.patch("clin_llm.entities", return_value=[("Jonathan", "PERSONA")]):
            found = [m.start for m in ae.find_matches(text, 10) if m.text == "Jonathan"]
        self.assertIn(0, found)          # anche quello con 's
        self.assertIn(text.index("Jonathan was"), found)


class TestFirma(unittest.TestCase):
    def test_nome_dopo_i_saluti(self):
        self.assertIn("Paolo Neri", covered("Distinti saluti\n\nPaolo Neri"))
        self.assertIn("Maria Bianchi", covered("Cordiali saluti,\nMaria Bianchi\nDirigente Medico"))
        self.assertIn("Andrea Bonetti", covered("In fede\nAndrea Bonetti"))

    def test_nome_storpiato_dalla_firma_a_mano(self):
        found = clin_ocr.ocr_name_variants("Il medico Andrea Bonettl ha firmato. Bonifico. Terapia.", ["Andrea Bonetti"])
        self.assertIn("Bonettl", found)
        self.assertNotIn("Bonifico", found)
        self.assertNotIn("Terapia", found)


@unittest.skipUnless(platform.system() == "Darwin", "Clin.app solo su macOS")
class TestClinApp(unittest.TestCase):
    def test_launcher_vede_i_pacchetti_e_non_parte_dalla_cartella_del_programma(self):
        import build_app
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(build_app, "render_icns", lambda *a, **k: None):
            app = build_app.build(Path(tmp))
            launcher = (app / "Contents" / "MacOS" / "Clin").read_text()
        self.assertIn('export PYTHONPATH="', launcher)
        self.assertIn('cd "$HOME"', launcher)
        self.assertNotIn(f'cd "{ROOT}"', launcher)


if __name__ == "__main__":
    unittest.main()
