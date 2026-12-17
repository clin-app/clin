"""CLINER: dai punteggi del modello ai dati (clin_ner.cliner_decode), senza caricare il modello."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import clin_ner  # noqa: E402

try:
    import numpy as np
except ImportError:  # il servizio ha il suo ambiente; qui il test si salta
    np = None


@unittest.skipIf(np is None, "numpy non installato")
class TestDecodifica(unittest.TestCase):
    def decode(self, text, marks, count=1):
        """marks: (etichetta, parola iniziale, larghezza - 1, punteggio)."""
        text_dot = text + "."
        words = [(m.group().lower(), m.start(), m.end()) for m in clin_ner._WORD.finditer(text_dot)]
        scores = np.zeros((len(clin_ner.CLINER_LABELS), len(words), clin_ner.CLINER_WIDTH), dtype=np.float32)
        for lab, s, w, v in marks:
            scores[clin_ner.CLINER_LABELS.index(lab), s, w] = v
        c = np.zeros(20, dtype=np.float32)
        c[count] = 1
        return [(lab, text[a:b]) for lab, a, b in clin_ner.cliner_decode(text, words, scores, c)]

    def test_intervalli_e_sovrapposizioni(self):
        got = self.decode("Sentita Noemi Carbone in Via Roma 3", [("person", 1, 1, .9), ("person", 2, 0, .99), ("address", 4, 2, .8)])
        self.assertEqual(got, [("person", "Carbone"), ("address", "Via Roma 3")])   # vince l'intervallo piu' sicuro

    def test_parola_sola_poco_sicura(self):
        self.assertEqual(self.decode("riassumi in tre punti", [("person", 0, 0, .73)]), [])
        self.assertEqual(self.decode("sentita maria ieri", [("person", 1, 0, .99)]), [("person", "maria")])

    def test_conteggio_zero_e_punto_aggiunto(self):
        self.assertEqual(self.decode("Noemi Carbone", [("person", 0, 1, .9)], count=0), [])
        self.assertEqual(self.decode("Noemi Carbone", [("person", 0, 1, .9), ("address", 2, 0, .9)]), [("person", "Noemi Carbone")])


class TestCanale(unittest.TestCase):
    """Come su Windows, dove non ci sono i socket Unix: il servizio risponde su 127.0.0.1 solo a chi ha la chiave."""

    def test_canale_locale_con_chiave(self):
        import json
        import os
        import socket
        import tempfile
        import threading
        import time
        import types
        from unittest import mock

        class Model:
            from_pretrained = classmethod(lambda cls, name: cls())

            def predict_entities(self, text, labels, threshold):
                return [{"text": "Anna Bianchi", "label": "person"}]
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.dict(os.environ, {"CLIN_DATI": tmp, "CLIN_MODELLO_NER": tmp, "CLIN_NER_TCP": "1"}), \
                mock.patch.dict(sys.modules, {"gliner": types.SimpleNamespace(GLiNER=Model)}):
            self.assertIsNone(clin_ner._ask({"ping": True}, 2))          # servizio spento
            t = threading.Thread(target=clin_ner.serve, daemon=True)
            t.start()
            for _ in range(100):
                if clin_ner._ask({"ping": True}, 2):
                    break
                time.sleep(.05)
            self.assertEqual(clin_ner._ask({"testo": "x"}, 5), {"entita": [{"testo": "Anna Bianchi", "tipo": "PERSONA"}]})
            where = json.loads(clin_ner.port_file().read_text())
            if os.name != "nt":
                self.assertEqual(clin_ner.port_file().stat().st_mode & 0o077, 0)
            with socket.create_connection(("127.0.0.1", where["porta"]), 5) as s:   # senza chiave: silenzio
                s.sendall(b'{"testo": "x"}\n')
                self.assertEqual(s.recv(100), b"")
            clin_ner._ask({"stop": True}, 5)
            t.join(5)
            self.assertFalse(t.is_alive())
            self.assertFalse(clin_ner.port_file().exists())


class TestImpronte(unittest.TestCase):
    """Gli stessi file di CLINER, con le stesse impronte, per computer, estensione e flusso di release."""

    def test_impronte_allineate(self):
        root = Path(__file__).resolve().parent.parent
        release = (root / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
        ner = (root / "extension" / "ner.js").read_text(encoding="utf-8")
        for name, sha in clin_ner.CLINER_FILES.items():
            self.assertIn(f"{sha}  {name}", release, name)
        self.assertIn(clin_ner.CLINER_FILES["model.onnx"], ner)
        self.assertIn(clin_ner.CLINER_URL.rstrip("/"), ner)


class TestVerifica(unittest.TestCase):
    """Proposte del modello accettate o scartate da clin_llm._verified (nomi e codici inventati)."""

    def ok(self, value, kind, text=None):
        import clin_llm
        return bool(clin_llm._verified([(value, kind)], text or f"Testo con {value} dentro."))

    def test_nomi(self):
        self.assertTrue(self.ok("K. Stargardt", "PERSONA"))            # iniziale puntata
        self.assertTrue(self.ok("سامر دروبي", "PERSONA"))               # scrittura senza maiuscole
        self.assertFalse(self.ok("riferisce dolore. Poi", "PERSONA"))

    def test_altri_tipi_di_cliner(self):
        self.assertTrue(self.ok("Ospedale San Camillo di Trento", "STRUTTURA"))
        self.assertFalse(self.ok("Pronto Soccorso", "STRUTTURA"))
        self.assertTrue(self.ok("2024/118734", "CARTELLA"))
        self.assertFalse(self.ok("180 mg/dl", "CARTELLA"))
        self.assertFalse(self.ok("12/03/2024", "ID"))
        self.assertFalse(self.ok("9746354959101", "CARTELLA", "Bezeichnung: 8ZXUPU, Chargennummer: 9746354959101) technisch"))
        self.assertFalse(self.ok("0206815", "CARTELLA", "20 IR s.c. (Serien-Nr. 0206815) Mirtazapin"))
        self.assertFalse(self.ok("20248888", "CARTELLA", "1x wöchentlich (PZN 20248888)"))
        self.assertFalse(self.ok("4471902", "CARTELLA", "Protesi d'anca, lotto n. 4471902, impiantata"))
        self.assertTrue(self.ok("4471902", "CARTELLA", "Cartella clinica n. 4471902 del ricovero"))
        self.assertTrue(self.ok("347 5521890", "TELEFONO"))
        self.assertFalse(self.ok("13,5", "TELEFONO"))
        self.assertTrue(self.ok("noemi.carbone@esempio.it", "EMAIL"))


class TestRicerca(unittest.TestCase):
    """Scheda Ricerca dell'app web: scelte per colonna, uscita anonima, righe riconoscibili (dati inventati)."""

    def setUp(self):
        import csv, os, tempfile
        os.environ.setdefault("CLIN_DATI", tempfile.mkdtemp())
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "web"))
        import clin_web
        self.web, self.dir = clin_web, Path(tempfile.mkdtemp())
        rows = [["Cognome", "Nome", "Eta", "Sesso", "CAP", "Data ricovero", "Note", "Emoglobina"],
                ["Tedeschi", "Bruno", "76", "M", "40121", "03/02/2025", "Telefonata alla figlia Noemi Carbone", "12,1"],
                ["Marchetti", "Enea", "65", "M", "40121", "10/02/2025", "Nessuna", "13,0"],
                ["Tedeschi", "Bruno", "76", "M", "40121", "20/03/2025", "Controllo", "12,8"]]
        with open(self.dir / "in.csv", "w", newline="", encoding="utf-8") as fh:
            csv.writer(fh).writerows(rows)

    def run_table(self, **opts):
        import json
        r = json.loads(self.web.redact_table(str(self.dir / "in.csv"), str(self.dir / "out.csv"), "{}", "{}", json.dumps(opts)))
        return r, (self.dir / "out.csv").read_text(encoding="utf-8-sig")

    def test_colonne_e_date(self):
        import json
        cols = json.loads(self.web.table_columns(str(self.dir / "in.csv")))[0]["colonne"]
        self.assertEqual([c["auto"] for c in cols[:2]], ["pseudo", "pseudo"])
        r, out = self.run_table(giorni=40, colonne={"in": {"4": "keep", "7": "all"}})
        self.assertNotIn("Tedeschi", out)
        self.assertEqual(out.count("PAZ-0001"), 4)            # stesso paziente, stesso codice in tutte le righe
        self.assertIn("40121", out)                           # colonna mantenuta per scelta
        self.assertNotIn("12,1", out)                         # colonna tolta per scelta
        self.assertIn("15/03/2025", out)                      # 03/02 + 40 giorni: gli intervalli restano esatti
        self.assertIn("[PERSONA_1]", out)
        self.assertIn("PAZ-0001", r["mapping"])

    def test_anonimo_senza_segnaposto(self):
        r, out = self.run_table(giorni=40, anonimo=True)
        self.assertNotIn("Carbone", out)
        self.assertNotIn("[PERSONA", out)                     # coperto e basta: niente da ripristinare

    def test_verso_l_anonimato(self):
        import json
        # il CAP, che Clin toglierebbe, qui e' «Mantieni»: viene tenuto ma reso meno preciso
        r, out = self.run_table(giorni=40, anonimo=True, generalizza=True, k=1, colonne={"in": {"4": "keep"}})
        self.assertEqual(r["generalizzazione"][0]["generalizzate"], ["Eta", "CAP", "Data ricovero"])
        self.assertIn("75-79", out)                           # eta' in fasce
        self.assertIn("40***", out)                           # codice postale: prime due cifre
        self.assertNotIn("/2025", out)                        # date al mese, non al giorno
        r, out = self.run_table(giorni=40, anonimo=True, generalizza=True, k=2, colonne={"in": {"4": "keep"}})
        self.assertEqual(r["generalizzazione"][0]["persone_nascoste"], 2)   # due persone, ciascuna sola nella sua combinazione
        self.assertNotIn("75-79", out)                        # attributi nascosti, valori clinici rimasti
        self.assertIn("12,1", out)
        v = json.loads(self.web.anonimato(str(self.dir / "out.csv")))[0]
        self.assertFalse(v["anonimo"])                        # restano codici e attributi collegabili: va detto
        self.assertTrue(any("NON puo' essere considerata anonima" in line for line in v["rapporto"]))


if __name__ == "__main__":
    unittest.main()
