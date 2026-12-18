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

    def test_scritte_vicine(self):
        """Etichetta e nome in due elementi diversi restano due parole; sigle e pedici restano uniti."""
        pagina = self.browser.new_page(); self.addCleanup(pagina.close)
        pagina.set_content("<p><b>Operatore</b><span>Sartori Anna</span></p><p><b style='margin-right:9px'>OPERATORE</b><i>VERDI</i></p><p>N<b>STEMI</b>, H<sub>2</sub>O, SpO<sub>2</sub>, emo<b>globina</b></p>")
        testo = pagina.evaluate(self.leggi, ["leggi", None])["testo"]
        for atteso in ("Operatore Sartori Anna", "OPERATORE VERDI", "NSTEMI, H2O, SpO2, emoglobina"): self.assertIn(atteso, testo)

    def test_testo_ordinato(self):
        """Niente righe vuote dell'impaginazione; titoli staccati, «Etichetta: valore», elenchi col trattino, celle con la tabulazione."""
        pagina = self.browser.new_page(); self.addCleanup(pagina.close)
        pagina.set_content("""<div style="display:flex;gap:20px">
              <div style="display:flex;flex-direction:column"><b>SARTORI</b>
                 <span>LUCIA</span></div>
              <div style="display:flex;flex-direction:column"><span>Nata il</span>   <span>14/02/1951 (75 anni)</span></div></div>
            <h3>Parametri</h3>
            <table><tr><th>PA</th><th>FC</th></tr>
              <tr><td>135/80</td><td>88</td></tr></table>
            <h3>Anamnesi</h3><div style="display:grid;grid-template-columns:120px 1fr"><div>Allergie:</div><div>  Nessuna nota  </div>
              <div>Terapia:</div><div><ul><li>Ramipril 5 mg</li><li>Metformina 1000 mg</li></ul></div></div>""")
        r = pagina.evaluate(self.leggi, ["leggi", None])
        self.assertEqual(r["testo"], "SARTORI\nLUCIA\nNata il\n14/02/1951 (75 anni)\n\nParametri\nPA\tFC\n135/80\t88\n\nAnamnesi\nAllergie: Nessuna nota\nTerapia:\n- Ramipril 5 mg\n- Metformina 1000 mg")
        self.assertEqual(r["chi"]["paziente"], "SARTORI LUCIA")

    # (schermata, titolo della scheda, paziente, chi usa il programma): nomi inventati
    SCHERMATE = [
        # medico collegato in grande, in alto; paziente in un riquadro
        ("""<header><h1>VERDI ADA</h1><a href="#">Esci</a></header><div class="banner"><b>ROSSI MARIO</b> <span>M</span> <span>15 anni</span> <span>12/03/2011</span></div>
            <main>Visita. Rossi riferisce cefalea. <p><b>Operatore</b><span>Sartori Anna</span></p><p>Dott. Neri Paolo</p></main>""", "wGestionale", "ROSSI MARIO", "VERDI ADA"),
        # etichetta sopra il valore, menu dell'utente con la sola classe
        ("""<div class="user-menu"><button><span>Bianchi Giulia</span></button></div><div><div class="field-label">Paziente</div><div>De Luca Anna Maria</div></div>
            <div><div class="field-label">Medico curante</div><div>Galli Sergio</div></div><p>Pressione 120/80</p>""", "Cartella", "De Luca Anna Maria", "Bianchi Giulia"),
        # cognome e nome in campi separati
        ("""<nav>Benvenuta <b>Conti Sara</b></nav><form><label for=a>Cognome</label><input id=a value="Ferri"><label for=b>Nome</label><input id=b value="Luca"><label for=c>Data di nascita</label><input id=c value="01/02/1950"></form>
            <p>Referto firmato da Riva Elena</p>""", "Anagrafica", "Ferri Luca", "Conti Sara"),
        # il nome sta nel titolo della scheda; il medico ha piu' ricorrenze
        ("""<h2>Dott.ssa Moretti Chiara</h2><div>GRECO PIETRO - 71 anni</div><p>Consulenza di Moretti Chiara. Moretti Chiara conferma.</p>""", "GRECO PIETRO - Ricovero", "GRECO PIETRO", ""),
        # elenco di reparto: non si sceglie nessuno
        ("""<div class="account">Verdi Ada</div><table>""" + "".join(f"<tr><td>{n}</td><td>{e} anni</td><td>Attesa</td></tr>" for n, e in (("ROSSI MARIO", 44), ("GALLI CARLA", 4), ("NERI PAOLO", 71))) + "</table>", "Pronto soccorso", "", "Verdi Ada"),
        # cognome e nome su due righe, poi data ed eta'; il medico collegato in alto, senza alcuna etichetta
        ("""<div><div>Moretti Maria Chiara</div><div>PS Roma</div></div><div><div>CARBONE</div><div>MATTEO</div><div>14/02/2009</div><div>17 anni</div></div>
            <table><tr><td>Codice Accesso</td><td>2026000123</td></tr><tr><td>In carico med.</td><td>Sartori Elisa</td></tr><tr><td>In carico inf.</td><td>Fabbri Marco</td></tr></table><p>Carbone riferisce cefalea.</p>""",
            "Accesso", "CARBONE MATTEO", "Moretti Maria Chiara"),
        # solo medici: nessun paziente
        ("""<p>Medico di guardia: Riva Elena</p><p>Infermiere: Costa Ugo</p><p>Turno dal 01/02/2026</p>""", "Turni", "", ""),
        # tabella etichetta e valore
        ("""<table><tr><th>Assistito</th><td>D'Angelo Rita</td></tr><tr><th>Nato il</th><td>04/05/1941</td></tr><tr><th>Medico</th><td>Sala Bruno</td></tr></table>""", "Ricovero", "D'Angelo Rita", ""),
    ]

    def test_chi_e_il_paziente(self):
        import clin_text
        for i, (corpo, titolo, paziente, utente) in enumerate(self.SCHERMATE):
            pagina = self.browser.new_page(viewport={"width": 1000, "height": 800}); self.addCleanup(pagina.close)
            pagina.set_content(f"<title>{titolo}</title>{corpo}")
            r = pagina.evaluate(self.leggi, ["leggi", None])
            with self.subTest(schermata=i):
                self.assertEqual((r["chi"]["paziente"], r["chi"]["utente"]), (paziente, utente), r["chi"])
                if paziente:       # i ruoli in testa valgono per tutto il testo che parte
                    testa = f"Paziente: {paziente}\n" + (f"Operatore: {utente}\n" if utente else "")
                    coperto = clin_text.anonymize_text(testa + "\n" + r["testo"]).text
                    self.assertIn("[PAZIENTE_1]", coperto.split("\n\n", 1)[1], coperto)
                    self.assertNotIn(paziente.lower(), coperto.lower())
                    if utente: self.assertIn("Operatore: [OPERATORE_1]", coperto); self.assertNotIn(utente.lower(), coperto.lower())

    def test_scheda_non_in_vista(self):
        """Mentre si usano altre schede la lettura continua: il browser non manda piu' gli eventi di scorrimento."""
        pagina = self.browser.new_page(viewport={"width": 1000, "height": 800}); self.addCleanup(pagina.close)
        pagina.add_init_script("""Object.defineProperty(document, 'hidden', { get: () => true });
            addEventListener('scroll', (e) => { if (e.isTrusted) e.stopImmediatePropagation(); }, true);""")
        pagina.goto(f"http://localhost:{self.srv.server_port}/"); pagina.wait_for_selector("main h1")
        self.assertTrue(pagina.evaluate(self.leggi, ["premi", {"nome": "Esami", "i": 0}])); pagina.wait_for_load_state("networkidle")
        r = pagina.evaluate(self.leggi, ["leggi", None]); testo = re.sub(r"\s+", " ", r["testo"])
        self.assertEqual([d for d in w.DATI["esami"] if f"{d[0]} {d[1]}" not in testo], [])
        self.assertTrue(r["dietro"]); self.assertFalse(r["interrotta"])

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
