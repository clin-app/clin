"""Piattaforma: accesso, ruoli, isolamento fra strutture, conteggi senza testi, scrittura con Gemini. Senza rete esterna."""
import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "piattaforma"))
import archivio as ar  # noqa: E402
import gemini  # noqa: E402
import server  # noqa: E402

PW = "parola-di-prova-lunga"
CIFRATA = ar.cifra(PW)
EVENTO = {"funzione": "scrittura", "canale": "barra", "formato": "pagina", "sistema": "gemini_ue", "lingua": "it", "esito": "ok", "versione": "2.6.0",
          "documenti": 1, "coperti": 10, "aggiunti": 1, "scoperti": 0, "allarmi": 0, "durata": 4000}


class Base(unittest.TestCase):
    def setUp(self):
        server._tentativi.clear()
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        for p in (mock.patch.dict(os.environ, {"CLIN_ARCHIVIO": tmp.name + "/p.db", "GOOGLE_CLOUD_PROJECT": "prova", "CLIN_INDIRIZZO": "https://clin.test"}),):
            p.start(); self.addCleanup(p.stop)
        os.environ.pop("CLIN_DIMOSTRAZIONE", None)
        ar.prepara(server.ARCHIVIO())
        self.db = ar.apri(server.ARCHIVIO()); self.addCleanup(self.db.close)
        with self.db as db:
            for n in ("A", "B"):
                db.execute("INSERT INTO strutture(nome,tipo,piano,stato,posti,canone,scadenza,limite_giorno,creata) VALUES(?,'ospedale','Ospedale','attiva',20,100000,'2099-01-01',3,0)", ("Ospedale " + n,))
            for s, n in ((1, "Grande"), (1, "Piccolo"), (1, "Medio"), (2, "Altrove")):
                db.execute("INSERT INTO reparti(struttura,nome) VALUES(?,?)", (s, n))
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), server.Piattaforma)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.addCleanup(self.srv.server_close); self.addCleanup(self.srv.shutdown)

    def account(self, email, ruolo="utente", struttura=1, reparto=None, permessi=()):
        """Account attivo e gettone di sessione."""
        with self.db as db:
            i = ar.crea_utente(db, email, email, ruolo, struttura, reparto, list(permessi))
            db.execute("UPDATE utenti SET password=?, stato='attivo' WHERE id=?", (CIFRATA, i))
            return i, ar.apri_sessione(db, i, "clin" if ruolo == "utente" else "web", 1)

    def chiama(self, percorso, corpo=None, gettone="", web=True, tipo="application/json"):
        h = {"Content-Type": tipo, **({"Cookie": f"__Host-clin={gettone}"} if web else {"Authorization": f"Bearer {gettone}"})}
        req = urllib.request.Request(f"http://127.0.0.1:{self.srv.server_port}{percorso}", data=None if corpo is None else json.dumps(corpo).encode(), headers=h)
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                testo = r.read().decode("utf-8-sig"); self.testate = r.headers
                return r.status, json.loads(testo) if "json" in r.headers["Content-Type"] else testo
        except urllib.error.HTTPError as exc:
            with exc: return exc.code, json.load(exc)

    def dati(self, g, misure="azioni", per="", **q):
        return self.chiama(f"/api/dati?misure={misure}&per={per}&da=2020-01-01&a=2099-01-01" + "".join(f"&{k}={v}" for k, v in q.items()), gettone=g)


class TestAccesso(Base):
    def test_invito_e_solo_password(self):
        """Per tutti, amministratore compreso: invito, password, accesso. Nessun secondo passaggio."""
        with self.db as db:
            i = ar.crea_utente(db, "Capo@clin.test", "Capo", "admin", None); invito = ar.invita(db, i)
            db.execute("UPDATE utenti SET totp='JBSWY3DPEHPK3PXP' WHERE id=?", (i,))          # un vecchio secondo fattore non conta piu'
        _, r = self.chiama("/api/invito", {"invito": invito})
        self.assertEqual(r, {"nome": "Capo", "email": "capo@clin.test", "ruolo": "admin"})
        self.assertEqual(self.chiama("/api/invito/accetta", {"invito": invito, "password": "corta"})[0], 400)
        self.assertEqual(self.chiama("/api/invito/accetta", {"invito": invito, "password": PW})[0], 200)
        self.assertEqual(self.chiama("/api/invito", {"invito": invito})[0], 404)                          # usa e getta
        self.assertEqual(self.chiama("/api/entra", {"email": "capo@clin.test", "password": "sbagliata-sbagliata"})[0], 401)
        stato, io = self.chiama("/api/entra", {"email": "capo@clin.test", "password": PW})
        self.assertEqual((stato, io["ruolo"]), (200, "admin"))
        for x in ("HttpOnly", "Secure", "SameSite=Strict"): self.assertIn(x, self.testate["Set-Cookie"])
        self.assertNotIn(PW, "".join(self.db.iterdump()))
        self.assertEqual(self.chiama("/v1/accesso", {"email": "capo@clin.test", "password": PW})[0], 200)   # anche nelle app

    def test_troppi_tentativi(self):
        self.account("m@clin.test")
        esiti = [self.chiama("/v1/accesso", {"email": "m@clin.test", "password": "x"})[0] for _ in range(6)]
        self.assertEqual(esiti, [401] * 5 + [429])
        self.assertEqual(self.chiama("/v1/accesso", {"email": "m@clin.test", "password": PW})[0], 429)

    def test_sospensione_chiude_tutto(self):
        _, a = self.account("a@clin.test", "admin", None)
        i, m = self.account("m@clin.test")
        self.assertEqual(self.chiama("/v1/models", gettone=m, web=False)[0], 200)
        self.assertEqual(self.chiama("/api/utenti/azione", {"id": i, "azione": "sospendi"}, a)[0], 200)
        self.assertEqual(self.chiama("/v1/models", gettone=m, web=False)[0], 401)

    def test_ogni_percorso_chiede_l_accesso(self):
        _, m = self.account("m@clin.test")
        for g in ("", m):      # nemmeno il gettone di un medico apre il cruscotto
            for p in (*server.LETTURE, "/api/esporta"): self.assertEqual(self.chiama(p, gettone=g)[0], 401, p)
            for p in server.MODIFICHE: self.assertEqual(self.chiama(p, {}, g)[0], 401, p)
        _, a = self.account("a@clin.test", "admin", None)
        self.assertEqual(self.chiama("/api/reparti", {"nome": "X", "struttura": 1}, a, tipo="text/plain")[0], 400)   # modulo da un altro sito


class TestProfili(Base):
    BUONO = {"persone": 2214, "sedi": 3, "campi": 6, "esempi": 180, "verificati": 24, "prima": 742, "dopo": 978, "adattato": 1}

    def test_solo_numeri_e_solo_con_il_codice(self):
        _, a = self.account("a@clin.test", "admin", None)
        codice = self.chiama("/api/profili", {"struttura": 1}, a)[1]["codice"]
        indirizzo, segreto = codice.split("#")
        self.assertEqual(indirizzo, "https://clin.test")
        self.assertNotIn(segreto, "".join(self.db.iterdump()))
        manda = lambda corpo, g=segreto: self.chiama("/v1/profilo", corpo, g, web=False)[0]
        self.assertEqual(manda(self.BUONO), 200)
        for male in ({**self.BUONO, "nomi": ["Olmo Vittani"]}, {**self.BUONO, "persone": "Olmo Vittani"}, {**self.BUONO, "dopo": 1001}, {"persone": 1}, {**self.BUONO, "adattato": True}):
            self.assertEqual(manda(male), 400, male)
        self.assertEqual(manda(self.BUONO, "sbagliato"), 401)
        self.assertEqual({p["nome"]: p["persone"] for p in self.chiama("/api/profili", gettone=a)[1]["profili"]}, {"Ospedale A": 2214, "Ospedale B": None})
        self.chiama("/api/profili", {"struttura": 1}, a)              # il codice nuovo annulla il vecchio
        self.assertEqual(manda(self.BUONO), 401)

    def test_il_gestore_vede_e_collega_solo_la_sua(self):
        _, g = self.account("g@clin.test", "gestore", 2, permessi=["abbonamento", "gestione"])
        _, solo = self.account("s@clin.test", "gestore", 2, permessi=["abbonamento"])
        self.assertEqual([p["nome"] for p in self.chiama("/api/profili", gettone=g)[1]["profili"]], ["Ospedale B"])
        self.assertEqual(self.chiama("/api/profili", {"struttura": 1}, solo)[0], 403)
        segreto = self.chiama("/api/profili", {"struttura": 1}, g)[1]["codice"].split("#")[1]
        self.assertEqual(self.chiama("/v1/profilo", self.BUONO, segreto, web=False)[0], 200)
        self.assertEqual([r[0] for r in self.db.execute("SELECT struttura FROM profili")], [2])


class TestModelli(Base):
    """Tipi di documento insegnati: li salva solo chi amministra la struttura, arrivano a tutti con la licenza."""
    MODELLO = {"nome": "Verbale di PS", "segni": ["0123456789abcdef", "fedcba9876543210"], "esempi": 2,
               "campi": [{"tipo": "Persona", "etichetta": "Assistito", "fine": "Nato"}, {"tipo": "Medico o operatore", "dopo": "00112233445566ff", "righe": 1}]}

    def clin(self, email, ruolo="utente", struttura=1, permessi=()):
        i, _ = self.account(email, ruolo, struttura, permessi=permessi)
        with self.db as db:
            return ar.apri_sessione(db, i, "clin", 1)

    def test_solo_chi_amministra_insegna(self):
        medico, semplice = self.clin("m@clin.test"), self.clin("g@clin.test", "gestore", permessi=["utilizzo"])
        capo, admin = self.clin("c@clin.test", "gestore", permessi=["ottimizzazione"]), self.clin("a@clin.test", "admin", None)
        salva = lambda g, **k: self.chiama("/v1/modelli/salva", {"modello": self.MODELLO, **k}, g, web=False)
        self.assertEqual(salva(medico)[0], 403)
        self.assertEqual(salva(semplice)[0], 403)
        self.assertEqual(self.chiama("/v1/modelli", {}, medico, web=False)[1], {"insegna": False, "strutture": []})
        self.assertEqual(self.chiama("/v1/modelli", {}, capo, web=False)[1], {"insegna": True, "strutture": [{"id": 1, "nome": "Ospedale A"}]})
        self.assertEqual(salva(capo, struttura=2), (200, {"nome": "Verbale di PS", "struttura": "Ospedale A", "campi": 2}))      # sempre la sua
        self.assertEqual(salva(admin)[0], 404)                                     # l'amministratore sceglie la struttura
        self.assertEqual(salva(admin, struttura=2)[0], 200)
        guasto = {**self.MODELLO, "campi": [{"tipo": "Persona", "etichetta": "Assistito", "valore": "ROSSI MARIO"}]}
        self.assertEqual(self.chiama("/v1/modelli/salva", {"modello": guasto}, capo, web=False)[0], 400)
        self.assertNotIn("ROSSI", "".join(self.db.iterdump()))
        stato, r = self.chiama("/v1/licenza", {}, medico, web=False)
        self.assertEqual((stato, [m["nome"] for m in r["modelli"]]), (200, ["Verbale di PS"]))
        self.assertEqual(r["modelli"][0]["campi"], self.MODELLO["campi"])
        self.assertEqual(self.chiama("/v1/accesso", {"email": "m@clin.test", "password": PW}, web=False)[1]["modelli"][0]["nome"], "Verbale di PS")
        # cruscotto: chi insegna vede e toglie i modelli della sua struttura soltanto
        _, web = self.account("w@clin.test", "gestore", permessi=["ottimizzazione"])
        elenco = self.chiama("/api/modelli", gettone=web)[1]["modelli"]
        self.assertEqual([(m["di"], m["nome"], m["campi"]) for m in elenco], [("Ospedale A", "Verbale di PS", ["Medico o operatore", "Persona"])])
        altro = self.db.execute("SELECT id FROM modelli WHERE struttura=2").fetchone()[0]
        self.assertEqual(self.chiama("/api/modelli/togli", {"id": altro}, web)[0], 404)
        self.assertEqual(self.chiama("/api/modelli/togli", {"id": elenco[0]["id"]}, web)[0], 200)
        self.assertEqual(self.chiama("/v1/licenza", {}, medico, web=False)[1]["modelli"], [])
        _, senza = self.account("x@clin.test", "gestore", permessi=["utilizzo"])
        self.assertEqual(self.chiama("/api/modelli", gettone=senza)[0], 403)


class TestRuoli(Base):
    def setUp(self):
        super().setUp()
        self.medici = {}
        with self.db as db: db.execute("UPDATE strutture SET posti=50")
        for rep, n, s in ((1, 6, 1), (2, 2, 1), (3, 5, 1), (4, 5, 2)):
            for k in range(n): self.medici[rep, k] = self.account(f"m{rep}{k}@clin.test", struttura=s, reparto=rep)[0]
        with self.db as db:
            for i in self.medici.values():
                ar.salva_uso(db, ar.come_utente(db.execute("SELECT * FROM utenti WHERE id=?", (i,)).fetchone()), [EVENTO])
        self.tutto = list(ar.PERMESSI)
        self.g = self.account("g@clin.test", "gestore", 1, permessi=self.tutto)[1]
        self.a = self.account("a@clin.test", "admin", None)[1]

    def test_solo_la_propria_struttura(self):
        self.assertEqual(self.dati(self.a)[1]["righe"][0]["valori"], [18])
        self.assertEqual(self.dati(self.g)[1]["righe"][0]["valori"], [13])
        self.assertEqual(self.dati(self.g, struttura=2)[1]["righe"][0]["valori"], [0])
        self.assertEqual([r["nomi"] for r in self.dati(self.g, per="struttura")[1]["righe"]], [["Ospedale A"]])
        self.assertEqual({x["id"] for x in self.chiama("/api/strutture", gettone=self.g)[1]["strutture"]}, {1})
        self.assertEqual({x["struttura"] for x in self.chiama("/api/reparti", gettone=self.g)[1]["reparti"]}, {1})
        self.assertEqual({x["struttura"] for x in self.chiama("/api/utenti", gettone=self.g)[1]["utenti"]}, {1})
        altro = self.medici[4, 0]
        for p, c in (("/api/utenti/azione", {"id": altro, "azione": "cancella"}), ("/api/utenti", {"id": altro, "nome": "X"}), ("/api/reparti", {"id": 4, "nome": "X"})):
            self.assertEqual(self.chiama(p, c, self.g)[0], 404, p)
        self.assertEqual(self.chiama("/api/utenti", {"email": "n@clin.test", "nome": "N", "ruolo": "admin", "struttura": 2, "permessi": self.tutto}, self.g)[0], 200)
        n = self.db.execute("SELECT ruolo, struttura, permessi FROM utenti WHERE email='n@clin.test'").fetchone()
        self.assertEqual(tuple(n), ("utente", 1, "[]"))

    def test_riservato_all_amministratore(self):
        for p, c in (("/api/strutture", {"id": 1}), ("/api/impostazioni", {})): self.assertEqual(self.chiama(p, c, self.g)[0], 403)
        self.assertEqual(self.chiama("/api/salute", gettone=self.g)[0], 403)

    def test_ogni_permesso(self):
        g = self.account("zero@clin.test", "gestore", 1)[1]
        for misura, (_, _, permesso) in ar.MISURE.items():
            self.assertEqual(self.dati(g, misura)[0], 403, misura)
            with self.db as db: db.execute("UPDATE utenti SET permessi=? WHERE email='zero@clin.test'", (json.dumps([permesso]),))
            self.assertEqual(self.dati(g, misura)[0], 200, misura)
            with self.db as db: db.execute("UPDATE utenti SET permessi='[]' WHERE email='zero@clin.test'")
        for p in ("/api/strutture", "/api/reparti", "/api/utenti", "/api/registro", "/api/coorti", "/api/esporta"): self.assertEqual(self.chiama(p, gettone=g)[0], 403, p)
        self.assertEqual(self.chiama("/api/avvisi", gettone=g)[1]["avvisi"], [])

    def test_una_misura_alla_volta(self):
        """L'amministratore concede una misura: le altre della stessa voce restano chiuse, anche per le strade di lato."""
        self.account("capo@clin.test", "admin", None); g = self.account("uno@clin.test", "gestore", 1, None, ["documenti", "reparti", "abbonamento", "inventata"])[1]
        self.assertEqual(set(self.chiama("/api/io", gettone=g)[1]["permessi"]), {"utilizzo", "documenti", "reparti", "abbonamento"})
        self.assertEqual(self.dati(g, "documenti")[0], 200)
        for m in set(ar.MISURE) - {"documenti"}: self.assertEqual(self.dati(g, m)[0], 403, m)
        self.assertEqual(self.dati(g, "documenti,azioni")[0], 403); self.assertEqual(self.dati(g, "documenti", per="esito")[0], 403); self.assertEqual(self.dati(g, "documenti", esito="errore")[0], 403)
        self.assertEqual(self.chiama("/api/coorti", gettone=g)[0], 403)
        s = self.chiama("/api/strutture", gettone=g)[1]["strutture"]
        self.assertEqual([(x["id"], x["attivi"], x["azioni"], x["ultimo"]) for x in s], [(1, None, None, None)])
        self.assertTrue(all(r["attivi"] is None for r in self.chiama("/api/reparti", gettone=g)[1]["reparti"]))
        self.assertIn(self.chiama("/api/utenti", {"id": 1, "nome": "x", "permessi": list(ar.MISURE)}, g)[0], (403, 404))

    def test_persone_e_reparti_piccoli(self):
        r = self.dati(self.g, per="reparto")[1]["righe"]
        self.assertEqual({x["nomi"][0]: x["valori"][0] for x in r}, {"Grande": 6, "Reparti piccoli": 7})      # due soli account: vi entra anche «Medio»
        self.assertEqual(self.dati(self.g, reparto=2)[0], 403); self.assertEqual(self.dati(self.g, reparto=1)[0], 200)
        self.assertEqual(self.dati(self.g, per="utente")[0], 403); self.assertEqual(self.dati(self.g, utente=1)[0], 403)
        u = self.chiama("/api/utenti", gettone=self.g)[1]["utenti"][0]
        self.assertTrue(u["visto"] is None and "azioni" not in u)
        s = {"id": 1, "nome": "Ospedale A", "tipo": "ospedale", "stato": "attiva", "posti": 50, "canone": 0, "limite_giorno": 3, "scadenza": "2099-01-01", "dettaglio": True}
        self.assertEqual(self.chiama("/api/strutture", s, self.a)[0], 400)                                   # serve l'accordo
        self.assertEqual(self.chiama("/api/strutture", {**s, "accordo": "Accordo RSU n. 1"}, self.a)[0], 200)
        self.assertEqual(len(self.dati(self.g, per="utente")[1]["righe"]), 13)

    def test_cancellazione_e_posti(self):
        i = self.medici[1, 0]
        self.assertEqual(self.chiama("/api/utenti/azione", {"id": i, "azione": "cancella"}, self.g)[0], 200)
        self.assertEqual(self.dati(self.g)[1]["righe"][0]["valori"], [13])
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM eventi WHERE utente=?", (i,)).fetchone()[0], 0)
        self.assertNotIn("m10@clin.test", "".join(self.db.iterdump()))
        with self.db as db: db.execute("UPDATE strutture SET posti=12 WHERE id=1")
        self.assertEqual(self.chiama("/api/utenti", {"email": "n@clin.test", "nome": "N"}, self.g)[0], 409)

    def test_csv_senza_formule(self):
        with self.db as db: db.execute("UPDATE strutture SET nome='=1+1' WHERE id=1")
        self.assertIn("'=1+1;13", self.chiama("/api/esporta?misure=azioni&per=struttura&da=2020-01-01&a=2099-01-01", gettone=self.g)[1])


class TestConteggi(Base):
    def test_nessun_testo_puo_entrare(self):
        _, m = self.account("m@clin.test", reparto=1)
        uso = lambda **x: self.chiama("/v1/uso", {"eventi": [{**EVENTO, **x}]}, m, web=False)[0]
        self.assertEqual(uso(), 200)
        for male in ({"testo": "Mario Rossi"}, {"formato": "referto_rossi.pdf"}, {"versione": "Mario"}, {"coperti": "Mario"}, {"coperti": -1}, {"durata": True}, {"lingua": ["it"]}, {"quando": 1}):
            self.assertEqual(uso(**male), 400, male)
        self.assertNotIn("ossi", "".join(self.db.iterdump()))

    def test_dopo_il_limite_si_stacca_la_persona(self):
        i, _ = self.account("m@clin.test")
        with self.db as db:
            ar.salva_uso(db, ar.come_utente(db.execute("SELECT * FROM utenti WHERE id=?", (i,)).fetchone()), [EVENTO, EVENTO])
            db.execute("UPDATE eventi SET giorno='2020-01-01' WHERE id=1"); ar.pulisci(db)
        self.assertEqual([r[0] for r in self.db.execute("SELECT utente FROM eventi ORDER BY id")], [None, i])


class TestScrittura(Base):
    def setUp(self):
        super().setUp()
        self.viste = []
        def finto(url, corpo=None):
            self.viste.append((url, corpo))
            return {"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": "Si dimette [PAZIENTE_1]."}]}}], "usageMetadata": {"promptTokenCount": 1000, "candidatesTokenCount": 500}}
        for p in (mock.patch.object(gemini, "google", finto), mock.patch("builtins.print")):
            self.stampe = p.start(); self.addCleanup(p.stop)
        with self.db as db: db.execute("INSERT INTO impostazioni VALUES('prezzi','{\"gemini-3.8-flash\": [1, 2]}')")
        _, self.m = self.account("m@clin.test")

    def scrivi(self, testo, **altro):
        return self.chiama("/v1/chat/completions", {"messages": [{"role": "system", "content": "regole"}, {"role": "user", "content": testo}], "approvato": True, **altro}, self.m, web=False)

    def test_bozza_solo_in_ue(self):
        stato, r = self.scrivi("Dimettere [PAZIENTE_1], PA 130/80.", tools=[{"googleSearch": {}}], model="altro")
        self.assertEqual((stato, r["choices"][0]["message"]["content"]), (200, "Si dimette [PAZIENTE_1]."))
        url, corpo = self.viste[0]
        self.assertTrue(url.startswith("https://aiplatform.eu.rep.googleapis.com/") and "/locations/eu/" in url, url)
        self.assertEqual(set(corpo), {"contents", "generationConfig", "systemInstruction"})   # niente strumenti ne' cache
        c = self.db.execute("SELECT * FROM chiamate").fetchone()
        self.assertEqual((c["gettoni_in"], c["gettoni_out"], c["esito"], round(c["costo"], 6)), (1000, 500, "ok", 0.002))

    def test_rifiuta_dati_in_chiaro(self):
        for dato in ("CF RSSMRA58C12L219X", "tel 333 1234567", "IBAN IT60X0542811101000000123456"):
            self.assertEqual(self.scrivi(f"Paziente: {dato}")[0], 422, dato)
        self.assertEqual(self.viste, [])

    def test_senza_ok_di_una_persona_non_parte_nulla(self):
        for valore in (False, None, "true", 1):
            self.assertEqual(self.scrivi("Febbre.", approvato=valore)[0], 428, valore)
        self.assertEqual(self.viste, [])

    def test_limite_e_abbonamento(self):
        self.assertEqual([self.scrivi("Febbre.")[0] for _ in range(4)], [200, 200, 200, 429])
        with self.db as db: db.execute("UPDATE strutture SET scadenza='2020-01-01'")
        self.assertEqual(self.scrivi("Febbre.")[0], 402)

    def test_nessuna_traccia_del_contenuto(self):
        self.scrivi("Diagnosi riservatissima.")
        with mock.patch.object(gemini, "google", side_effect=RuntimeError("riservatissima")): self.assertEqual(self.scrivi("Diagnosi riservatissima.")[0], 500)
        tutto = "".join(self.db.iterdump()) + str(self.stampe.call_args_list)
        self.assertIn("RuntimeError", tutto); self.assertNotIn("riservatissima", tutto); self.assertNotIn("PAZIENTE_1", tutto)

    def test_modello_fuori_ue(self):
        with mock.patch.dict(os.environ, {"CLIN_MODELLO": "gemini-3.1-pro-preview"}), self.assertRaises(SystemExit):
            gemini.modello()


if __name__ == "__main__":
    unittest.main()
