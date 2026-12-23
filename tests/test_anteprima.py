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


@unittest.skipIf(fitz is None, "PySide6 o PyMuPDF non installati")
class TestFinestra(unittest.TestCase):
    """La finestra intera, con preferenze e dati in una cartella temporanea (mai quelli dell'utente)."""

    def window(self, **prefs):
        from unittest import mock
        from PySide6.QtCore import QSettings
        self.app = QApplication.instance() or QApplication([])
        import clin
        import clin_gui
        tmp = tempfile.mkdtemp()
        store = QSettings(str(Path(tmp) / "prova.ini"), QSettings.IniFormat)
        for k, v in {"paths/input": tmp, "lists/whitelist": "Pediatria", **prefs}.items():
            store.setValue(k, v)
        for p in (mock.patch.dict(os.environ, {"CLIN_LLM": "0", "CLIN_DATI": tmp}),
                  mock.patch.object(clin, "MAP_DIR", Path(tmp) / "dati"), mock.patch.object(clin, "MAP_FILE", Path(tmp) / "dati" / "tabella.json"),
                  mock.patch.object(clin_gui, "QSettings", lambda *a: store)):
            p.start()
            self.addCleanup(p.stop)
        w = clin_gui.ClinMainWindow()
        self.addCleanup(w.deleteLater)
        return w

    def test_annulla_e_ripeti(self):
        w = self.window()
        lists = lambda: (w.txt_custom.lines(), w.txt_whitelist.lines())  # noqa: E731
        w.add_to_blacklist("Bianchi")
        w.add_to_whitelist("Cardiologia")
        w.add_to_whitelist("Cardiologia")     # gia' presente: niente da annullare
        w._travel(w._past, w._future)
        self.assertEqual(lists(), (["Bianchi"], ["Pediatria"]))
        w._travel(w._past, w._future)
        self.assertEqual(lists(), ([], ["Pediatria"]))
        w._travel(w._past, w._future)         # finite: nessun effetto
        w._travel(w._future, w._past)
        self.assertEqual(lists(), (["Bianchi"], ["Pediatria"]))
        w.add_to_blacklist("Verdi")           # una scelta nuova cancella il «ripeti»
        self.assertEqual(w._future, [])

    def test_cambio_lingua_subito(self):
        """La lingua vale senza riaprire: finestra nuova, stessi documenti, stesse esclusioni e stesse regole del foglio."""
        from unittest import mock
        import clin_gui
        w = self.window(**{"ui/lang": "it"})
        self.addCleanup(clin_gui.clin_lingua.load, "it")
        tmp = Path(tempfile.mkdtemp())
        for n in ("a.txt", "b.txt"):
            (tmp / n).write_text("Paziente: Mario Rossi")
        w.add_files([tmp / "a.txt", tmp / "b.txt"])
        w.input_tree.topLevelItem(0).child(1).setCheckState(0, clin_gui.Qt.Unchecked)
        w.table_settings.set_column_mode("Foglio1", 2, "oscura")
        w.show()

        def salva(dlg):
            dlg.cmb_lang.setCurrentIndex(dlg.cmb_lang.findData("de"))
            return clin_gui.QDialog.Accepted
        with mock.patch.object(clin_gui.SettingsDialog, "exec", salva):
            w.worker = object()               # al lavoro: non si interrompe nulla, si avvisa
            with mock.patch.object(clin_gui.QMessageBox, "information") as avviso:
                w.open_settings()
            avviso.assert_called_once()
            self.assertFalse(w.isHidden())
            w.worker = None
            w.settings_store.setValue("ui/lang", "it")
            w.open_settings()
        nuova = self.app.finestra
        self.addCleanup(nuova.deleteLater)
        self.assertTrue(w.isHidden())
        self.assertEqual(nuova.lbl_title.text(), "Dokumente")
        self.assertEqual(nuova.settings_store.value("ui/lang"), "de")
        self.assertEqual([p.name for p in nuova.checked_files()], ["a.txt"])
        self.assertEqual(len(nuova.input_files), 2)
        self.assertEqual(nuova.table_settings.column_mode("Foglio1", 2), "oscura")
        nuova.close()

    def test_percorso_guidato(self):
        """Un solo passo alla volta: scegliere, controllare e avviare, aprire i risultati."""
        w = self.window()
        tmp = Path(tempfile.mkdtemp())
        doc = fitz.open()
        doc.new_page().insert_text((60, 90), "Paziente: Mario Rossi")
        doc.save(tmp / "prova.pdf")
        self.assertTrue(w.btn_start.isHidden())               # senza documenti non c'e' nulla da avviare
        self.assertEqual(w.files_stack.currentIndex(), 0)
        w.add_files([tmp / "prova.pdf"])
        self.assertEqual(w.files_stack.currentIndex(), 1)
        self.assertEqual(w.lbl_doc.text(), "prova.pdf")       # il primo documento si apre da solo
        self.assertFalse(w.btn_start.isHidden())
        w.open_page(2)
        self.assertTrue(w.btn_start.isHidden())
        w.open_page(0)
        w.show_last_report = lambda *a: None
        w.start_anonymization()
        self.assertTrue(w.btn_start.isHidden())
        worker = w.worker
        for _ in range(600):
            if w.worker is None:
                break
            worker.wait(50)
            self.app.processEvents()
        self.assertEqual(w.pages.currentIndex(), 1)           # finito: si arriva alle copie
        self.assertEqual(list(w.output_folder.iterdir()), [])  # ma nella cartella non c'e' nulla finche' una persona non dice ok
        self.assertEqual(w.output_tree.topLevelItem(0).childCount(), 1)
        self.assertFalse(w.btn_ok.isHidden())
        w.decide(True)
        self.assertEqual(len(list(w.output_folder.iterdir())), 1)
        self.assertTrue(w.btn_ok.isHidden())
        w.clear_input_files()
        self.assertFalse(w.preview_widget.has_document())
        self.assertEqual(w.files_stack.currentIndex(), 0)

    def test_icona_del_dock_con_margine(self):
        self.app = QApplication.instance() or QApplication([])
        import ui_kit
        img = ui_kit.app_icon("icona-app.svg").pixmap(512, 512).toImage()
        pieni = [x for x in range(img.width()) if img.pixelColor(x, img.height() // 2).alpha() > 200]
        self.assertAlmostEqual(len(pieni) / img.width(), 824 / 1024, delta=0.02)   # griglia delle icone macOS

    def test_finestra_in_tedesco(self):
        import clin_lingua
        from PySide6.QtWidgets import QPushButton
        app = QApplication.instance() or QApplication([])  # noqa: F841
        clin_lingua.install("de")
        self.addCleanup(clin_lingua.load, "it")
        w = self.window()
        texts = {b.text() for b in w.findChildren(QPushButton)}
        self.assertIn("Pseudonymisierung starten", texts)
        self.assertIn("Bearbeiten", [a.text() for a in w.menuBar().actions()])
        self.assertEqual(w.txt_whitelist.lines(), ["Pediatria"])    # cio' che scrive l'utente non si traduce
        if os.environ.get("CLIN_FOTO"):      # controllo a occhio: CLIN_FOTO=/percorso/finestra.png
            w.resize(1400, 860)
            w.grab().save(os.environ["CLIN_FOTO"])


if __name__ == "__main__":
    unittest.main()
