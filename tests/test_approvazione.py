"""Niente arriva all'IA prima dell'ok di una persona (clin_approva.py), e gli indizi indiretti (clin_indizi.py)."""
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
os.environ["CLIN_LLM"] = "0"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import persona  # noqa: E402

import clin  # noqa: E402
import clin_approva as ca  # noqa: E402
import clin_guard  # noqa: E402
import clin_indizi  # noqa: E402
import clin_mcp  # noqa: E402
import clin_settings  # noqa: E402

REFERTO = "Paziente: BIANCHI LUCA, nato il 02/03/1961. Sindaco del paese, caduto alla sagra. Frattura di femore, dolente Zorbetti."


class TestApprovazione(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp()).resolve()
        dati = self.dir / "dati-di-prova"          # cartella dati inventata: quella dell'utente non si tocca
        self.cartella = self.dir / "reparto"
        (self.cartella / "Bianchi Luca").mkdir(parents=True)
        (self.cartella / "lettera.txt").write_text(REFERTO, encoding="utf-8")
        (self.cartella / "Bianchi Luca" / "note.txt").write_text(REFERTO, encoding="utf-8")
        for target, nome, val in ((clin, "MAP_DIR", dati), (clin, "MAP_FILE", dati / "tabella.json"), (clin_settings, "DATA_DIR", dati),
                                  (clin_settings, "PATH", dati / "impostazioni.json")):
            p = mock.patch.object(target, nome, val)
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.dict(os.environ, {"CLIN_CARTELLE": str(self.dir)})
        p.start()
        self.addCleanup(p.stop)
        import anonymize_engine
        self.addCleanup(setattr, anonymize_engine, "DATE_SHIFT", None)

    def copie(self):
        return sorted(f for f in (self.cartella / "Clin_anonimizzati").rglob("*") if f.is_file() and not f.name.startswith("."))

    def test_mcp_e_hook_stesso_testo_stessi_codici(self):
        """Lo strumento MCP e l'hook danno lo stesso testo con un solo ok, e in un secondo documento i codici proseguono."""
        uno, due = self.cartella / "uno.txt", self.cartella / "due.txt"
        uno.write_text("Paziente: ROSSI MARIO, ricoverato per urosepsi.", encoding="utf-8")
        due.write_text("Paziente: VERDI ANNA, ricoverata per polmonite.", encoding="utf-8")
        leggi = lambda f: clin_mcp.tool_anonimizza_documento({"percorso": str(f)}, 0)
        for f in (uno, due):
            with self.assertRaises(ca.Attesa):
                leggi(f)
        persona.approva_tutto()
        a, b = leggi(uno), leggi(due)
        with mock.patch.object(clin_guard, "READS_DIR", Path(clin.MAP_DIR) / "letture"):
            self.assertEqual(clin_guard.anonymized_copy(uno).read_text(encoding="utf-8"), a)
        codici = [set(re.findall(r"PAZ-\d+|\[PAZIENTE_\d+\]", t)) for t in (a, b)]
        self.assertTrue(all(codici))
        self.assertFalse(codici[0] & codici[1], codici)
        self.assertLessEqual(codici[0] | codici[1], set(clin.load_mapping()))

    def crea(self):
        return clin_mcp.tool_crea_copie_anonime({"percorso": str(self.cartella)})

    def test_le_copie_arrivano_solo_dopo_l_ok(self):
        self.assertIn("IN ATTESA: 2", self.crea())
        self.assertEqual(self.copie(), [])
        self.assertIn("IN ATTESA: 2", self.crea())          # ripetere non serve a saltare il controllo
        una, altra = ca.voci()
        ca.decidi(una["id"], ca.impronta(una["file"]), True)
        ca.decidi(altra["id"], ca.impronta(altra["file"]), False)
        out = self.crea()
        self.assertEqual(len(self.copie()), 1)
        self.assertIn("Trattenute: 1", out)
        self.assertNotIn("IN ATTESA", out)
        self.assertNotIn("BIANCHI", self.copie()[0].read_text().upper())
        # un documento cambiato torna in attesa, e la copia approvata prima sparisce
        for f in (self.cartella / "lettera.txt", self.cartella / "Bianchi Luca" / "note.txt"):
            f.write_text(REFERTO + " Aggiornato.", encoding="utf-8")
        self.assertIn("IN ATTESA: 2", self.crea())
        self.assertEqual(self.copie(), [])
        registro = (clin.MAP_DIR / "registro.jsonl").read_text()
        self.assertIn('"esito": "ok"', registro)
        self.assertIn('"esito": "trattenuto"', registro)
        self.assertNotIn("Bianchi", registro)

    def test_l_ok_vale_per_cio_che_si_e_visto(self):
        self.crea()
        v = ca.voci()[0]
        vista = ca.impronta(v["file"])
        v["file"].write_text("altro testo")
        with self.assertRaises(ValueError):
            ca.decidi(v["id"], vista, True)
        self.assertEqual(self.copie(), [])

    def test_coprire_una_parola_sfuggita(self):
        import docx
        d = docx.Document()
        d.add_paragraph(REFERTO)
        d.save(self.cartella / "Bianchi Luca" / "relazione.docx")
        self.crea()
        for v in ca.voci():
            self.assertIn("Zorbetti", ca.testo(v))
            ca.copri(v["id"], "zorbetti")
            self.assertNotIn("Zorbetti", ca.testo(ca.voce(v["id"])))
            with self.assertRaises(ValueError):
                ca.copri(v["id"], "inesistente")
        self.assertEqual(self.copie(), [])
        self.assertEqual(persona.approva_tutto(), 3)
        self.assertEqual(len(self.copie()), 3)

    def test_comandi_usati_dagli_agenti(self):
        env = dict(os.environ, CLIN_DATI=str(clin.MAP_DIR), CLIN_FINESTRA="0")
        giro = lambda *a: subprocess.run([sys.executable, str(ROOT / "clin.py"), *a], env=env, capture_output=True, text=True)  # noqa: E731
        for comando in ("testo", "pseudonimizza"):
            r = giro(comando, str(self.cartella / "lettera.txt"))
            self.assertEqual(r.returncode, 2, r.stderr)
            self.assertNotIn("femore", r.stdout + r.stderr)
            persona.approva_tutto()
            self.assertIn("femore", giro(comando, str(self.cartella / "lettera.txt")).stdout)
        r = giro("approva")          # un programma non puo' dare l'ok al posto della persona
        self.assertEqual(r.returncode, 2)

    def test_appunti(self):
        appunti = [REFERTO]
        with mock.patch.object(clin, "clipboard_get", lambda: appunti[-1]), mock.patch.object(clin, "clipboard_set", appunti.append):
            with self.assertRaises(ValueError):
                clin.clip_anonymize(lambda testo: None)
            self.assertEqual(appunti[1:], [clin.IN_ATTESA])
            appunti[:] = [REFERTO]
            clin.clip_anonymize(lambda testo: testo)
            self.assertIn("femore", appunti[-1])
            self.assertNotIn("BIANCHI", appunti[-1])

    def test_pagina_di_controllo(self):
        self.crea()
        t = threading.Thread(target=ca.servi, kwargs={"browser": False, "inattivita": 10}, daemon=True)
        t.start()
        while not (url := ca._leggi(ca.radice() / ca.FINESTRA, {}).get("url")):
            time.sleep(0.05)

        def chiama(via, corpo=None, base=url, **testate):
            req = urllib.request.Request(base + via, data=None if corpo is None else json.dumps(corpo).encode(),
                                         headers={"Content-Type": "application/json", **testate})
            try:
                with urllib.request.urlopen(req, timeout=10) as r:
                    return r.status, r.read()
            except urllib.error.HTTPError as e:
                return e.code, e.read()
        self.assertEqual(chiama("", base=url.rsplit("/", 2)[0] + "/indovina/")[0], 404)     # senza il segreto non c'e' nulla
        self.assertEqual(chiama("voci", Host="sito.example")[0], 404)
        pagina = chiama("")[1].decode()
        self.assertNotIn("{{nonce}}", pagina)
        self.assertEqual(chiama("font"), (200, (ROOT / "assets" / "AlbertSans.woff2").read_bytes()))
        v = json.loads(chiama("voci")[1])[0]
        d = json.loads(chiama("voce?id=" + urllib.parse.quote(v["id"]))[1])
        self.assertNotIn("BIANCHI", d["testo"])
        self.assertTrue(any("sagra" in i["testo"] for i in d["indizi"]))
        ok = {"id": d["id"], "impronta": d["impronta"], "ok": True}
        self.assertEqual(chiama("decidi", ok, **{"Content-Type": "text/plain"})[0], 415)
        self.assertEqual(self.copie(), [])
        self.assertEqual(chiama("decidi", ok)[0], 200)
        self.assertEqual(len(self.copie()), 1)
        t.join(25)
        self.assertFalse(t.is_alive())      # si chiude da sola


class TestIndizi(unittest.TestCase):
    DA_VEDERE = ["sindaco del paese", "ex calciatore", "parroco", "titolare del bar", "lavora presso Rossini", "caduto alla sagra", "vittima di aggressione",
                 "detenuto", "unico caso in Italia", "residente nella frazione di Collalto", "donna di 97 anni", "sorella gemella", "madre di otto figli",
                 "tatuaggio con la scritta Roma", "the mayor", "94-year-old", "le maire", "âgée de 96 ans", "Bürgermeisterin", "in der Zeitung"]
    CLINICO = ["Nervo trigemino dolente", "Policlinico Gemelli", "muscoli gemelli", "Bishop score 7", "primo intervento", "PA 95/60, FC 98",
               "dolore da 90 giorni", "somministrato", "direttore della UOC", "lavora come impiegato", "padre iperteso, madre diabetica", "caduta accidentale in casa",
               "prima visita cardiologica", "paziente unico referente", "età 67 anni", "valvola aortica", "isola pancreatica", "ansa di Henle"]

    def test_indizi(self):
        for frase in self.DA_VEDERE:
            self.assertTrue(clin_indizi.trova(frase), frase)
        for frase in self.CLINICO:
            self.assertEqual(clin_indizi.trova(frase), [], frase)

    def test_posizioni(self):
        for i in clin_indizi.trova(REFERTO):
            self.assertEqual(REFERTO[i["inizio"]:i["fine"]], i["testo"])


if __name__ == "__main__":
    unittest.main()
