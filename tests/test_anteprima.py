"""Anteprima dell'app desktop: i riquadri colorati cadono sulle parole, a ogni ingrandimento e su pagine ruotate."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    import fitz
    from PySide6.QtWidgets import QApplication
except ImportError:          # l'app grafica e' facoltativa
    fitz = None


@unittest.skipIf(fitz is None, "PySide6 o PyMuPDF non installati")
class TestRiquadri(unittest.TestCase):
    def setUp(self):   # solo per questo test: gli altri usano la cartella dei dati vera dell'ambiente di prova
        from unittest import mock
        patch = mock.patch.dict(os.environ, {"CLIN_LLM": "0", "CLIN_DATI": tempfile.mkdtemp()})
        patch.start()
        self.addCleanup(patch.stop)

    def test_parola_sotto_il_riquadro(self):
        app = QApplication.instance() or QApplication([])  # noqa: F841
        import clin_gui
        path = Path(tempfile.mkdtemp()) / "prova.pdf"
        doc = fitz.open()
        for rot in (0, 90, 270):
            p = doc.new_page(width=595, height=842)
            p.insert_text((60, 400), "Paziente: Mario Rossi, nato il 12/03/1958", fontsize=11)
            p.set_rotation(rot)
        doc.save(path)
        w = clin_gui.PDFPreviewWidget()
        w.load_pdf(path)
        for i in range(3):
            for zoom in (1.0, 1.37, 2.15):    # risoluzioni non intere: prima i riquadri scivolavano
                w.current_page_idx = i
                w.set_zoom(zoom)
                page = w.current_doc[i]
                word = next(x for x in page.get_text("words") if x[4] == "Rossi,")
                # il centro della parola, portato sull'immagine mostrata, deve tornare dentro la stessa parola
                c = fitz.Point((word[0] + word[2]) / 2, (word[1] + word[3]) / 2) * w.to_screen()
                pix = w._base_pixmap
                self.assertTrue(0 <= c.x <= pix.width() and 0 <= c.y <= pix.height(), (i, zoom, c))
                back = c * ~w.to_screen()
                self.assertAlmostEqual(back.x, (word[0] + word[2]) / 2, delta=0.5)
                self.assertAlmostEqual(back.y, (word[1] + word[3]) / 2, delta=0.5)
                # e nell'immagine li' c'e' inchiostro (la parola disegnata), non carta bianca
                img = pix.toImage()
                dark = any(img.pixelColor(int(c.x) + dx, int(c.y) + dy).lightness() < 128
                           for dx in range(-6, 7) for dy in range(-3, 4))
                self.assertTrue(dark, (i, zoom))


if __name__ == "__main__":
    unittest.main()
