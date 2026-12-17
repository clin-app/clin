"""Account e licenze: elenco di email abilitate, registrazione, licenza firmata e controllo in ogni versione di Clin."""
import datetime as dt
import io
import json
import os
import re
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

import clin
import clin_accesso as ac
from tests.test_piattaforma import PW, Base, ar, server

import licenze  # noqa: E402 - cartella piattaforma, aggiunta al percorso da test_piattaforma
import posta  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


def licenze_dentro(licenza: str) -> dict:
    return json.loads(ac._da64(licenza.split(".")[0]))


class ConServizio(Base):
    """Piattaforma accesa e una copia di Clin che richiede l'account."""

    def setUp(self):
        super().setUp()
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        with self.db as db: chiave = licenze.pubblica(db)
        self.file = Path(tmp.name) / "accesso.json"
        self.file.write_text(json.dumps({"servizio": f"http://127.0.0.1:{self.srv.server_port}", "chiave": chiave}))
        ac._buona_fino = 0
        for p in (mock.patch.object(ac, "FILE", self.file), mock.patch.object(ac, "_casa", lambda: Path(tmp.name) / "conto.json")):
            p.start(); self.addCleanup(p.stop)

    def firma(self, **altro):
        dati = {"tipo": "persona", "nome": "Ada", "email": "ada@clin.test", "struttura": "A", "dal": ar.oggi(), "fino": "2099-01-01", **altro}
        with self.db as db: return licenze._firma(db, dati)


class TestLicenza(ConServizio):
    def test_entra_rinnova_e_revoca(self):
        i, _ = self.account("ada@clin.test")
        self.assertRaises(ac.Accesso, ac.richiedi)
        self.assertRaisesRegex(ac.Accesso, "errata", ac.entra, "ada@clin.test", "sbagliata-sbagliata")
        self.assertTrue(ac.entra(" Ada@clin.test ", PW))
        l = ac.licenza()
        self.assertEqual((l["struttura"], l["email"]), ("Ospedale A", "ada@clin.test"))
        self.assertEqual(l["fino"], (dt.date.fromisoformat(ar.oggi()) + dt.timedelta(days=14)).isoformat())
        ac.richiedi()
        # licenza di ieri: si rinnova; senza rete resta valida
        d = ac._dati(); d.update(licenza=self.firma(dal="2020-01-01"), provato=0); ac._salva(d)
        self.assertEqual(ac.licenza()["dal"], ar.oggi())
        d.update(provato=0); ac._salva(d)
        with mock.patch.object(ac, "_chiama", side_effect=ac.Accesso("niente rete")):
            self.assertEqual(ac.licenza()["dal"], "2020-01-01")
        # sospeso dalla struttura: al primo rinnovo la licenza sparisce
        with self.db as db: db.execute("UPDATE utenti SET stato='sospeso' WHERE id=?", (i,))
        d.update(provato=0); ac._salva(d)
        self.assertIsNone(ac.licenza())
        self.assertFalse(ac._casa().exists())

    def test_abbonamento_finito(self):
        self.account("ada@clin.test")
        with self.db as db: db.execute("UPDATE strutture SET scadenza=? WHERE id=1", (ar.oggi(),))
        self.assertTrue(ac.entra("ada@clin.test", PW))
        self.assertEqual(ac.licenza()["fino"], ar.oggi(), "mai oltre la fine dell'abbonamento")
        with self.db as db: db.execute("UPDATE strutture SET scadenza='2020-01-01' WHERE id=1")
        self.assertRaises(ac.Accesso, ac.entra, "ada@clin.test", PW)

    def test_licenze_false(self):
        buona = self.firma()
        self.assertEqual(ac.leggi(buona)["nome"], "Ada")
        corpo, firma = buona.split(".")
        altro = licenze.b64(json.dumps({"tipo": "server", "nome": "X", "struttura": "X", "dal": "2020-01-01", "fino": "2099-12-31"}).encode())
        for falsa in ("", ".", "a.b", corpo, f"{altro}.{firma}", f"{corpo}.{firma[:-4]}AAAA", f"{corpo}.", f"{corpo}.{'A' * 86}"):
            self.assertIsNone(ac.leggi(falsa), falsa[:20])
        self.assertIsNone(ac.leggi(self.firma(fino="per sempre")))
        with mock.patch.dict(os.environ, {"CLIN_LICENZA": self.firma(fino="2020-01-01")}): self.assertRaises(ac.Accesso, ac.richiedi)
        self.assertRaises(ac.Accesso, ac.usa_licenza, self.firma(fino="2020-01-01"))
        self.file.write_text(json.dumps({"servizio": "https://clin.test", "chiave": "BAAA"}))
        self.assertIsNone(ac.leggi(buona))

    def test_file_mancante_chiude(self):
        self.file.unlink()
        self.assertTrue(ac.serve(), "togliere il file non deve togliere l'accesso")
        self.assertRaises(ac.Accesso, ac.richiedi)

    def test_licenza_per_server(self):
        _, admin = self.account("capo@clin.test", "admin", None)
        _, gestore = self.account("gestore@clin.test", "gestore", 1, None, ["gestione", "utenti"])
        self.assertEqual(self.chiama("/api/licenza-server", {"struttura": 1}, gestore)[0], 403)
        st, r = self.chiama("/api/licenza-server", {"struttura": 1}, admin)
        self.assertEqual((st, r["fino"]), (200, "2099-01-01"))
        with mock.patch.dict(os.environ, {"CLIN_LICENZA": r["licenza"]}): ac.richiedi()
        ac._buona_fino = 0
        self.assertEqual(ac.usa_licenza(r["licenza"])["tipo"], "server")
        ac.richiedi()
        self.assertNotIn("licenza", json.dumps(self.chiama("/api/registro", gettone=admin)[1]).replace("licenza per server creata", ""))


class TestCancelli(ConServizio):
    """Senza licenza nessuna strada pseudonimizza; rimettere i nomi veri funziona sempre."""

    def esegui(self, *a):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err), mock.patch("sys.argv", ["clin", *a]):
            try: cod = clin.main()
            except SystemExit as exc: cod = exc.code
        return cod, out.getvalue() + err.getvalue()

    def test_comandi(self):
        sub = set(re.findall(r'sub\.add_parser\("([a-z_]+)"', (ROOT / "clin.py").read_text()))
        self.assertLessEqual(clin.CON_ACCESSO, sub)
        for c in ("ripristina", "originale", "disinstalla", "dimentica", "accedi", "esci", "stato"):
            self.assertIn(c, sub); self.assertNotIn(c, clin.CON_ACCESSO)
        cod, testo = self.esegui("testo", str(ROOT / "README.md"))
        self.assertTrue(cod); self.assertIn("clin accedi", testo); self.assertNotIn("Clin e' ", testo)
        self.assertIn("terminale", self.esegui("accedi")[1])      # nessun terminale: un agente non entra al posto della persona

    def test_agenti_e_servizio(self):
        import clin_api, clin_guard, clin_mcp
        r = clin_mcp.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "anonimizza_documento", "arguments": {"percorso": str(ROOT / "README.md")}}})
        self.assertTrue(r["result"]["isError"]); self.assertIn("account", r["result"]["content"][0]["text"])
        self.assertRaises(ac.Accesso, clin_guard.testo_per_ia, ROOT / "README.md")
        self.assertIn('if path in ("/pseudonimizza", "/filtra_immagine"):\n                    clin_accesso.richiedi()', (ROOT / "clin_api.py").read_text())
        self.assertTrue(clin_api.ripristina("nessun segnaposto"))

    def test_spento_non_chiede_nulla(self):
        self.file.write_text('{"servizio": "", "chiave": ""}')
        self.assertFalse(ac.serve()); ac.richiedi()

    def test_browser(self):
        """Estensione e app web: stessa regola, e la pagina che legge i documenti resta senza connessioni."""
        bg = (ROOT / "extension/background.js").read_text()
        self.assertIn('new Set(["anonymize", "redact", "ner"])', bg)
        self.assertLess(bg.index("CON_ACCESSO.has(msg.op)"), bg.index('msg.op === "anonymize"'))
        self.assertIn("connect-src 'self';", (ROOT / "web/index.html").read_text())
        self.assertEqual((ROOT / "web/accedi.html").read_text().count("connect-src 'self'"), 1)
        for f in ("web/accedi.html", "extension/lato.html", "clin_gui.py"):      # la prima schermata: registrarsi o accedere
            testo = (ROOT / f).read_text(encoding="utf-8")
            self.assertLess(testo.index("Crea un account"), testo.index("Ho già un account"), f)
        self.assertIn('href="app/accedi.html">Accedi</a>', (ROOT / "docs/index.html").read_text(encoding="utf-8"))


class TestElenco(Base):
    def setUp(self):
        super().setUp()
        _, self.gestore = self.account("gestore@clin.test", "gestore", 1, None, ["gestione", "utenti", "reparti"])

    def test_abilita(self):
        righe = [{"email": " Ada.Rossi@ospedale.test", "nome": "Ada Rossi", "reparto": "grande"}, {"email": "bea@ospedale.test", "nome": "", "reparto": "Nuovo"},
                 {"email": "ada.rossi@ospedale.test"}, {"email": "gestore@clin.test"}, {"email": "non una email"}]
        st, r = self.chiama("/api/utenti/elenco", {"righe": righe, "modo": "file", "struttura": 2}, self.gestore)
        self.assertEqual((st, r["creati"], r["gia"], r["errate"]), (200, 2, 1, ["non una email"]))
        with self.db as db:
            self.assertEqual({x[0]: (x[1], x[2]) for x in db.execute("SELECT u.email, u.struttura, r.nome FROM utenti u LEFT JOIN reparti r ON r.id=u.reparto WHERE u.email LIKE '%ospedale.test'")},
                             {"ada.rossi@ospedale.test": (1, "Grande"), "bea@ospedale.test": (1, "Nuovo")})      # il gestore abilita solo da se'
        invito = r["inviti"][0]["link"].split("=")[1]
        self.assertEqual(self.chiama("/api/invito/accetta", {"invito": invito, "password": PW})[0], 200)
        self.assertTrue(self.chiama("/v1/accesso", {"email": "ada.rossi@ospedale.test", "password": PW}, web=False)[1]["licenza"])

    def test_posti_tutto_o_niente(self):
        righe = [{"email": f"p{i}@ospedale.test"} for i in range(21)]
        st, r = self.chiama("/api/utenti/elenco", {"righe": righe, "modo": "file"}, self.gestore)
        self.assertEqual(st, 409); self.assertIn("posti liberi 20", r["error"]["message"])
        with self.db as db: self.assertEqual(db.execute("SELECT COUNT(*) FROM utenti WHERE email LIKE 'p%'").fetchone()[0], 0)
        self.assertEqual(self.chiama("/api/utenti/elenco", {"righe": [], "modo": "file"}, self.gestore)[0], 400)
        self.assertEqual(self.chiama("/api/utenti/elenco", {"righe": righe[:1], "modo": "posta"}, self.gestore)[0], 400, "email spente")
        _, medico = self.account("m@clin.test")
        self.assertIn(self.chiama("/api/utenti/elenco", {"righe": righe[:1], "modo": "file"}, medico)[0], (401, 403))

    def test_registrati(self):
        """La risposta non dice se l'email e' abilitata; la lettera parte solo se lo e'."""
        self.account("ada@clin.test"); self.account("ferma@clin.test")
        with self.db as db: db.execute("UPDATE utenti SET stato='sospeso' WHERE email='ferma@clin.test'")
        spedite = []
        with mock.patch.object(posta, "attiva", lambda: True), mock.patch.object(server, "spedisci", lambda m, *a, **k: spedite.extend(m)):
            for e in ("ada@clin.test", "ferma@clin.test", "ignota@clin.test", "gestore@clin.test"):
                self.assertEqual(self.chiama("/v1/registrati", {"email": e}, web=False), (200, {"posta": True}))
            self.assertEqual(len(spedite), 1)
            self.assertIn("ada@clin.test", str(spedite[0])); self.assertIn("#invito=", str(spedite[0]))
            for _ in range(6): st, _r = self.chiama("/v1/registrati", {"email": "ada@clin.test"}, web=False)
            self.assertEqual(st, 429)
        self.assertEqual(self.chiama("/v1/registrati", {"email": "x"}, web=False)[0], 400)

    def test_registrazione_libera(self):
        """Aperta: chiunque riceve il collegamento, ottiene una licenza e l'avviso dell'amministratore; passa a una struttura solo se lo decide lui."""
        with self.db as db: ar.apri_a_tutti(db); ar.apri_a_tutti(db); libera = ar.libera(db)["id"]
        _, admin = self.account("capo@clin.test", "admin", None)
        spedite = []
        with mock.patch.object(posta, "attiva", lambda: True), mock.patch.object(server, "spedisci", lambda m, *a, **k: spedite.extend(m)):
            for _ in range(2): self.assertEqual(self.chiama("/v1/registrati", {"email": "Nuova@medici.test"}, web=False), (200, {"posta": True}))
            self.assertEqual(self.chiama("/api/invito/accetta", {"invito": re.search(r"#invito=(\S+)", spedite[-1][2])[1], "password": PW})[0], 200)
            entra = lambda: self.chiama("/v1/accesso", {"email": "nuova@medici.test", "password": PW}, web=False)
            st, r = entra()
            self.assertEqual((st, r["struttura"]["nome"]), (200, "Clin gratuito"))
            self.assertNotIn("avviso", licenze_dentro(r["licenza"]))
            _, medico = self.account("m@clin.test")
            self.assertIn(self.chiama("/api/avviso", {"testo": "x"}, medico)[0], (401, 403)); self.assertEqual(self.chiama("/api/avviso", {"testo": "x"}, self.gestore)[0], 403)
            spedite.clear()
            attivi = 4      # gestore, capo, nuova, m
            self.assertEqual(self.chiama("/api/avviso", {"testo": "Da marzo serve una licenza.", "email": True}, admin), (200, {"email": attivi}))
            self.assertEqual(len(spedite), attivi); self.assertIn("Da marzo", spedite[0][2])
            self.assertEqual(licenze_dentro(entra()[1]["licenza"])["avviso"], "Da marzo serve una licenza.")
            elenco = lambda chi: self.chiama("/api/utenti/elenco", {"righe": [{"email": "nuova@medici.test"}], "modo": "file", "struttura": 1}, chi)[1]
            self.assertEqual((elenco(self.gestore)["spostati"], entra()[1]["struttura"]["nome"]), (0, "Clin gratuito"))
            self.assertEqual((elenco(admin)["spostati"], entra()[1]["struttura"]["nome"]), (1, "Ospedale A"))
            with mock.patch.object(ar, "LIBERA_AL_GIORNO", 0): self.assertEqual(self.chiama("/v1/registrati", {"email": "altra@medici.test"}, web=False)[0], 429)
            self.chiama("/v1/registrati", {"email": "mai@medici.test"}, web=False)
        with self.db as db:
            db.execute("UPDATE utenti SET creato=0 WHERE email='mai@medici.test'"); ar.pulisci(db)
            self.assertIsNone(db.execute("SELECT 1 FROM utenti WHERE email='mai@medici.test'").fetchone())
            db.execute("UPDATE strutture SET stato='sospesa' WHERE id=?", (libera,)); self.assertIsNone(ar.libera(db))

    def test_primo_amministratore(self):
        """Nasce dalle variabili; un riavvio non annulla l'invito, e un amministratore gia' entrato resta l'unico."""
        with mock.patch.dict(os.environ, {"CLIN_ADMIN": "Capo@clin.test", "CLIN_LIBERA": "1"}), redirect_stdout(io.StringIO()) as out:
            server.primo_avvio(); server.primo_avvio()
        self.assertEqual(out.getvalue().count("#invito="), 1)
        with self.db as db:
            self.assertEqual(db.execute("SELECT ruolo, struttura FROM utenti WHERE email='capo@clin.test'").fetchone()[:], ("admin", None))
            self.assertTrue(ar.libera(db)); db.execute("UPDATE utenti SET stato='attivo' WHERE email='capo@clin.test'"); db.execute("DELETE FROM inviti")
        with mock.patch.dict(os.environ, {"CLIN_ADMIN": "altro@clin.test"}), redirect_stdout(io.StringIO()) as out: server.primo_avvio()
        self.assertEqual(out.getvalue(), "")

    def test_cors_solo_su_v1(self):
        import urllib.request
        for percorso, atteso in (("/v1/licenza", "*"), ("/api/utenti", None)):
            req = urllib.request.Request(f"http://127.0.0.1:{self.srv.server_port}{percorso}", method="OPTIONS")
            with urllib.request.urlopen(req) as r: self.assertEqual(r.headers["Access-Control-Allow-Origin"], atteso)


class TestAttiva(unittest.TestCase):
    def test_scrive_solo_una_chiave_valida(self):
        import io
        import tempfile
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
        import attiva
        with tempfile.TemporaryDirectory() as d, mock.patch.object(attiva, "FILE", Path(d) / "accesso.json"), mock.patch("builtins.print"):
            with mock.patch("urllib.request.urlopen", return_value=io.BytesIO(json.dumps({"chiave": "A" * 87}).encode())):
                self.assertEqual(attiva.main(["https://clin.esempio.it/"]), 0)
            buono = attiva.FILE.read_text()
            self.assertEqual(json.loads(buono), {"servizio": "https://clin.esempio.it", "chiave": "A" * 87})
            with mock.patch("urllib.request.urlopen", return_value=io.BytesIO(b'{"chiave": ""}')):
                self.assertRaises(SystemExit, attiva.main, ["https://clin.esempio.it"])
            self.assertEqual(attiva.main(["http://clin.esempio.it"]), 2)      # senza cifratura non si attiva
            self.assertEqual(attiva.FILE.read_text(), buono)


@unittest.skipUnless(os.environ.get("CLIN_MONGO_PROVA"), "serve un MongoDB di prova (replica set) in CLIN_MONGO_PROVA")
class TestMongo(unittest.TestCase):
    def test_salva_ricarica_e_recinto(self):
        import deposito
        from pymongo import MongoClient
        indirizzo = os.environ["CLIN_MONGO_PROVA"]
        MongoClient(indirizzo).drop_database(MongoClient(indirizzo).get_default_database().name)
        self.addCleanup(setattr, server, "_deposito", None)
        with mock.patch.dict(os.environ, {"CLIN_MONGO": indirizzo}):
            server.prepara()
            with server.archivio() as db:
                db.execute("INSERT INTO strutture(nome,tipo,piano,stato,posti,canone,scadenza,limite_giorno,creata) VALUES('A','ospedale','O','attiva',200,1,'2099-01-01',3,0)")
                ar.abilita(db, 1, [{"email": f"p{i}@a.test", "reparto": f"R{i % 5}"} for i in range(100)], True)
            with server.archivio() as db: db.execute("DELETE FROM utenti WHERE id=7")
            prima, vecchio = ar.apri(os.environ["CLIN_ARCHIVIO"]), server._deposito
            server.prepara()
            dopo = ar.apri(os.environ["CLIN_ARCHIVIO"])
            for t in deposito.TABELLE:
                self.assertEqual(*[[tuple(r) for r in d.execute(f"SELECT rowid, * FROM {t} ORDER BY rowid")] for d in (prima, dopo)])
            prima.execute("DELETE FROM utenti WHERE id=9")
            self.assertRaises(deposito.Superato, vecchio.salva, prima)
            prima.close(); dopo.close()


if __name__ == "__main__":
    unittest.main()
