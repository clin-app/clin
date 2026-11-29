"""Firme scritte a mano e timbri: tolti come i loghi, senza toccare testo, grafici e tracciati (dati inventati)."""
import math
import random
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import anonymize_engine as ae  # noqa: E402
import clin_firme  # noqa: E402
import clin_ocr  # noqa: E402

fitz = clin_firme.fitz


def scribble(page, x, y, w, color, seed=7):
    rnd = random.Random(seed)
    sh = page.new_shape()
    px, py = x, y
    for i in range(28):
        nx, ny = x + w * i / 27 + rnd.uniform(-4, 4), y + rnd.uniform(-14, 10)
        sh.draw_bezier((px, py), (px + 6, py - 12), (nx - 6, ny + 12), (nx, ny))
        px, py = nx, ny
    sh.finish(color=color, width=1.6, closePath=False)
    sh.commit()


def ecg(page, y=300):
    pts = [(60 + i * 2.2, y + (math.sin(i / 3) * 6 if i % 25 else -25)) for i in range(200)]
    for a, b in zip(pts, pts[1:]):
        page.draw_line(a, b, width=0.8)


def dark(pix, x0, y0, x1, y1):
    sx, sy = pix.width / 595, pix.height / 842
    n = k = 0
    for y in range(int(y0 * sy), int(y1 * sy), 2):
        for x in range(int(x0 * sx), int(x1 * sx), 2):
            n += 1
            k += sum(pix.pixel(x, y)) / 3 < 100
    return k / max(n, 1)


class TestFirmeVettoriali(unittest.TestCase):
    def test_firma_disegnata_e_annotazione_tolte_grafico_e_testo_restano(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = fitz.open()
            p = d.new_page(width=595, height=842)
            p.insert_text((60, 80), "Diagnosi: polmonite lobare destra.", fontsize=11)
            sh = p.new_shape()   # grafico a curve lontano da ogni indizio: resta
            for i in range(12):
                x = 60 + i * 30
                sh.draw_bezier((x, 300), (x + 10, 260), (x + 20, 340), (x + 30, 300))
            sh.finish(color=(0, 0, .6), width=1)
            sh.commit()
            p.insert_text((360, 600), "Il Medico", fontsize=11)
            scribble(p, 360, 640, 140, (0, 0, 0))
            p.insert_text((60, 720), "Firma del paziente", fontsize=11)
            p.add_ink_annot([[(60 + i * 5, 750 + math.sin(i) * 8) for i in range(25)]])
            d.save(Path(tmp) / "in.pdf")
            with mock.patch("clin_llm.entities", return_value=[]):
                r = ae.anonymize_document(Path(tmp) / "in.pdf", Path(tmp) / "out.pdf", sensitivity_level=10)
            self.assertEqual(r.per_category.get("Firme e timbri"), 2)
            page = fitz.open(Path(tmp) / "out.pdf")[0]
            curves = [x for x in page.get_drawings() if any(it[0] == "c" for it in x["items"])]
            self.assertEqual([round(x["rect"].y0, -1) for x in curves], [260])   # resta solo il grafico
            self.assertFalse([a for a in page.annots() or [] if a.type[0] == fitz.PDF_ANNOT_INK])
            self.assertIn("polmonite", page.get_text())


@unittest.skipUnless(clin_ocr.available(), "modello OCR assente")
class TestFirmeScansionate(unittest.TestCase):
    def test_firme_coperte_ecg_intatto(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = fitz.open()
            p = d.new_page(width=595, height=842)
            p.insert_text((60, 80), "Diagnosi: polmonite lobare destra. Terapia: amoxicillina.", fontsize=11)
            ecg(p)
            p.insert_text((60, 345), "Tracciato ECG: ritmo sinusale.", fontsize=11)
            p.insert_text((360, 560), "Il Medico", fontsize=11)
            scribble(p, 350, 600, 150, (.05, .05, .1))               # nera, vicino a «Il Medico»
            scribble(p, 60, 735, 140, (.1, .2, .75), seed=3)          # blu, lontana da ogni indizio
            p.get_pixmap(dpi=150).save(str(Path(tmp) / "scan.png"))
            with mock.patch("clin_llm.entities", return_value=[]):
                r = ae.anonymize_document(Path(tmp) / "scan.png", Path(tmp) / "out.pdf", sensitivity_level=10)
            self.assertGreaterEqual(r.per_category.get("Firme e timbri", 0), 2)
            pix = fitz.open(Path(tmp) / "out.pdf")[0].get_pixmap(dpi=72)
            self.assertGreater(dark(pix, 355, 592, 495, 605), 0.9)
            self.assertGreater(dark(pix, 65, 727, 195, 740), 0.9)
            self.assertLess(dark(pix, 60, 270, 500, 315), 0.3)


class TestTitoliNonSonoNomi(unittest.TestCase):
    def test_lettera_di_dimissione_in_testa(self):
        d = fitz.open()
        p = d.new_page()
        p.insert_text((60, 60), "LETTERA DI DIMISSIONE", fontsize=12)
        p.insert_text((60, 80), "MARIO ROSSI", fontsize=12)
        with mock.patch("clin_llm.entities", return_value=[]):
            found = [x.text for x in ae.analyze_page(p, sensitivity_level=10) if x.category == "Persone"]
        self.assertNotIn("LETTERA DI DIMISSIONE", found)


if __name__ == "__main__":
    unittest.main()
