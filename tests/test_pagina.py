"""La lettura delle pagine (extension/pagina.js) su una cartella web inventata e difficile: scorrimento infinito, elenchi
virtuali, parti chiuse, shadow DOM, riquadri. Deve leggere tutto, in ordine, senza premere comandi pericolosi."""
import json
import re
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
import cartella_web as w  # noqa: E402

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None


@unittest.skipUnless(sync_playwright, "serve Playwright")
class TestPagina(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = w.avvia()
        cls.p = sync_playwright().start()
        try:
            cls.browser = cls.p.chromium.launch()
        except Exception as err:
            cls.p.stop(); cls.srv.shutdown()
            raise unittest.SkipTest(f"Chromium non disponibile: {err}")
        cls.leggi = "([op, arg]) => { %s; return leggiPagina(op, arg) }" % (ROOT / "extension/pagina.js").read_text(encoding="utf-8").replace("export async function", "async function")

    @classmethod
    def tearDownClass(cls):
        cls.browser.close(); cls.p.stop(); cls.srv.shutdown(); cls.srv.server_close()

    def sezione(self, voce):
        pagina = self.browser.new_page(viewport={"width": 1000, "height": 800})
        self.addCleanup(pagina.close)
        pagina.goto(f"http://localhost:{self.srv.server_port}/")
        pagina.wait_for_selector("main h1")
        self.assertTrue(pagina.evaluate(self.leggi, ["premi", {"nome": voce, "i": 0}]))
        pagina.wait_for_load_state("networkidle")
        letti = [f.evaluate(self.leggi, ["leggi", None]) for f in pagina.frames if "127.0.0.1" not in f.url]
        return letti[0], re.sub(r"\s+", " ", "\n".join(r["testo"] for r in letti))

    def completa(self, voce, dati):
        primo, testo = self.sezione(voce)
        posti = [testo.find(f"{c} {t}") for c, t in dati]
        self.assertEqual([dati[i] for i, p in enumerate(posti) if p < 0], [], voce)
        self.assertEqual(posti, sorted(posti), f"{voce}: ordine")
        self.assertFalse(primo["interrotta"])
        self.assertEqual(w.Cartella.trappole, [], "ha premuto un comando pericoloso")
        return primo

    def test_scorrimento_infinito(self):
        self.completa("Esami", w.DATI["esami"])

    def test_elenco_virtuale(self):
        self.completa("Diario clinico", w.DATI["diario"])

    def test_pagine_successive(self):
        self.assertTrue(self.completa("Terapia", w.DATI["terapia"][:10])["dopo"])

    def test_parti_chiuse(self):
        primo, testo = self.sezione("Radiologia")
        # 10 e' nel riquadro di un altro sito, 11 in uno shadow DOM chiuso: si leggono solo dentro l'estensione
        self.assertEqual([c for c, t in w.DATI["radiologia"][:10] if f"{c} {t}" not in testo], [])
        self.assertEqual(len(primo["riquadri"]), 1)
        self.assertEqual(w.Cartella.trappole, [])
        self.assertFalse({"Esci", "Elimina cartella", "Paziente successivo"} & {v["nome"] for v in primo["voci"]})

    def test_righe_quasi_tutte_uguali(self):
        """Diario e temperature ripetono le stesse righe: nessuna persa, ripetuta o fuori posto (tools/cartella_demo.py)."""
        sys.path.insert(0, str(ROOT / "tools"))
        import cartella_demo
        prima, spa = dict(w.DATI), w.SPA
        srv = cartella_demo.avvia()
        try:
            with mock.patch.object(self, "srv", srv):
                for voce, chiave in (("Diario clinico", "diario"), ("Parametri", "parametri")):
                    letto = self.sezione(voce)[0]["testo"].split("\n")
                    righe = " ".join(letto[letto.index(voce) + 1:]).split()
                    self.assertEqual(righe, " ".join(f"{c} {t}" for c, t in cartella_demo.DATI[chiave]).split(), voce)
        finally:
            w.DATI.clear(); w.DATI.update(prima); w.SPA = spa
            srv.shutdown(); srv.server_close()


@unittest.skipUnless(shutil.which("node"), "serve Node")
class TestRigheRipetute(unittest.TestCase):
    """CLINER legge una riga per forma (extension/ner.js), ma mai a scapito di codici, telefoni e nomi."""

    def diverse(self, righe):
        src = (ROOT / "extension/ner.js").read_text(encoding="utf-8")
        pezzo = src[src.index("const forma ="):src.index("// [(valore,")].replace("export function", "function")
        r = subprocess.run(["node", "-e", pezzo + "console.log(JSON.stringify(diverse([JSON.parse(process.argv[1]).join('\\n')]).ridotti[0].split('\\n')))", json.dumps(righe)],
                           capture_output=True, text=True, check=True)
        return json.loads(r.stdout)

    def test_valori_uguali_una_volta(self):
        righe = [f"{3 + i % 20:02}/05/2026\tEmoglobina {11 + i % 3}.{i % 10} g/dL, PA 120/{70 + i % 20}" for i in range(200)]
        self.assertLess(len(self.diverse(righe)), 5)

    def test_codici_telefoni_e_nomi_restano(self):
        dati = ["ES-0001 visto", "ES-0002 visto", "Tel 333 1234567", "Tel 347 7654321", "Tel 02 55 03 12 34", "Tel 02 55 03 12 35", "letto 1234", "letto 1235",
                "Colloquio con Ugo Neri", "Colloquio con Ugo Meri"]
        lette = self.diverse([f"0{1 + i % 9}/05/2026 apiretico, FC {60 + i % 30}" for i in range(200)] + dati)
        self.assertEqual([d for d in dati if d not in lette], [])

    def test_testo_normale_invariato(self):
        righe = ["Ricoverato il 3 maggio.", "", "Dimesso il 9 maggio.", "Controllo tra 7 giorni."]
        self.assertEqual(self.diverse(righe), righe)


if __name__ == "__main__":
    unittest.main()
