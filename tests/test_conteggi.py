"""Cio' che la gente fa con Clin e cio' che il cruscotto dice: gli stessi numeri, da ogni versione e per ogni misura."""
import os
import random
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import clin
import clin_accesso as ac
from tests.test_accesso import ConServizio
from tests.test_piattaforma import PW, Base, ar

REFERTO = "Paziente: BIANCHI LUCA, nato il 02/03/1961, telefono 333 1234567. Frattura di femore, dolente Zorbetti."
MEDIA = lambda v: sum(v) / len(v) if v else None


def attesa(misura, righe):
    """La definizione scritta nella guida, rifatta in Python senza SQL."""
    bene = [r for r in righe if r["esito"] == "ok"]
    somma = lambda k, v=bene: sum(r[k] for r in v)
    quota = lambda esito: 100 * MEDIA([r["esito"] == esito for r in righe])
    if misura == "precisione":
        tutti = sum(max(r["coperti"], r["aggiunti"]) + r["scoperti"] for r in bene)
        return 100 * sum(max(r["coperti"] - r["aggiunti"], 0) for r in bene) / tutti if tutti else None
    if misura == "attesa95":
        v = sorted(r["durata"] for r in righe); return v[max(0, -(-95 * len(v) // 100) - 1)] / 1000
    return {"azioni": lambda: len(righe), "chiamate": lambda: len(righe), "attivi": lambda: len({r["utente"] for r in righe}),
            "scritti": lambda: sum(r["funzione"] == "scrittura" for r in bene), "durata": lambda: MEDIA([r["durata"] for r in righe]) / 1000,
            "attesa": lambda: MEDIA([r["durata"] for r in righe]) / 1000, "errori": lambda: quota("errore"), "annullati": lambda: quota("annullato"),
            "chiamate_errore": lambda: quota("errore"), "gettoni_in": lambda: somma("gettoni_in", righe), "gettoni_out": lambda: somma("gettoni_out", righe),
            "costo": lambda: somma("costo", righe)}.get(misura, lambda: somma(misura))()


class TestMisure(Base):
    def test_ogni_misura_per_ogni_divisione(self):
        """Mille utilizzi a caso: ogni misura, divisa in ogni modo, coincide con il conto rifatto a mano."""
        r = random.Random(7)
        capo = self.account("capo@clin.test", "admin", None)[1]
        chi = [(i, s, rep) for n, (s, rep) in enumerate([(1, 1), (1, 1), (1, 3), (2, 4)]) for i in [self.account(f"m{n}@clin.test", "utente", s, rep)[0]]]
        eventi, chiamate = [], []
        with self.db as db:
            for tabella, dove, n in (("eventi", eventi, 1000), ("chiamate", chiamate, 400)):
                for _ in range(n):
                    u, s, rep = r.choice(chi)
                    quando, giorno, ora = ar._momento(ar.adesso() - r.randrange(80 * 86400))
                    v = {"quando": quando, "giorno": giorno, "ora": ora, "struttura": s, "reparto": rep, "utente": u, "durata": r.randrange(90_000)}
                    if tabella == "eventi":
                        v.update({k: r.choice(sorted(x)) for k, x in ar.VOCI.items()}, versione="2.8.0", **{k: r.randrange(30) for k in ar.NUMERI if k != "durata"})
                    else:
                        v.update(modello=r.choice(["a", "b"]), esito=r.choice(["ok", "ok", "errore"]), gettoni_in=r.randrange(5000), gettoni_out=r.randrange(900), costo=r.random())
                    db.execute(f"INSERT INTO {tabella}({','.join(v)}) VALUES({','.join('?' * len(v))})", list(v.values())); dove.append(v)
        provate = 0
        for m, (tabella, _, _) in ar.MISURE.items():
            righe = eventi if tabella == "eventi" else chiamate
            for d in ["", *(righe[0].keys() & ar.DIMENSIONI.keys())]:
                stato, x = self.dati(capo, m, d)
                self.assertEqual(stato, 200, (m, d, x))
                gruppi = {}
                for v in righe: gruppi.setdefault(v[d] if d else None, []).append(v)
                self.assertEqual({q["chiavi"][0] if d else None for q in x["righe"]}, set(gruppi), (m, d))
                for q in x["righe"]:
                    vero, dice = attesa(m, gruppi[q["chiavi"][0] if d else None]), q["valori"][0]
                    self.assertTrue(vero is dice is None or abs(vero - dice) < 1e-6, (m, d, vero, dice)); provate += 1
        self.assertGreater(provate, 500)

    def test_chi_non_ha_struttura(self):
        """L'amministratore che usa Clin non finisce nei numeri di un cliente e non rompe l'invio."""
        i, _ = self.account("capo@clin.test", "admin", None)
        with self.db as db: g = ar.apri_sessione(db, i, "clin", 1)
        e = {"funzione": "copertura", "canale": "web", "formato": "testo", "sistema": "nessuno", "lingua": "it", "esito": "ok", "versione": "2.8.0", "documenti": 1}
        self.assertEqual(self.chiama("/v1/uso", {"eventi": [e]}, g, web=False)[0], 200)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM eventi").fetchone()[0], 0)
        with self.db as db: ar.apri_a_tutti(db)
        self.chiama("/v1/uso", {"eventi": [e]}, g, web=False)
        self.assertEqual(self.db.execute("SELECT s.nome FROM eventi e JOIN strutture s ON s.id=e.struttura").fetchone()[0], "Clin gratuito")


class TestVersioni(ConServizio):
    """Computer, agenti, appunti e servizio: un utilizzo vero lascia il numero giusto, e nessun testo."""

    def setUp(self):
        super().setUp()
        import tempfile, anonymize_engine, clin_settings
        self.dir = Path(tempfile.mkdtemp()).resolve(); dati = self.dir / "dati-di-prova"
        for o, n, v in ((clin, "MAP_DIR", dati), (clin, "MAP_FILE", dati / "tabella.json"), (clin_settings, "DATA_DIR", dati), (clin_settings, "PATH", dati / "impostazioni.json")):
            p = mock.patch.object(o, n, v); p.start(); self.addCleanup(p.stop)
        p = mock.patch.dict(os.environ, {"CLIN_CARTELLE": str(self.dir), "CLIN_LLM": "0"}); p.start(); self.addCleanup(p.stop)
        self.addCleanup(setattr, anonymize_engine, "DATE_SHIFT", None)
        self.capo = self.account("capo@clin.test", "admin", None)[1]
        self.account("ada@clin.test", "utente", 1, 1); self.assertTrue(ac.entra("ada@clin.test", PW))
        self.doc = self.dir / "reparto" / "lettera.txt"; self.doc.parent.mkdir(); self.doc.write_text(REFERTO, encoding="utf-8")

    def eventi(self, quanti):
        for _ in range(100):
            e = [dict(r) for r in self.db.execute("SELECT * FROM eventi ORDER BY id")]
            if len(e) >= quanti and not ac._leggi_uso(): break
            time.sleep(0.05)
        self.assertEqual(len(e), quanti, e)
        self.assertNotRegex("".join(self.db.iterdump()), r"(?i)bianchi|zorbetti|lettera\.txt")
        self.assertEqual([x["valori"][0] for x in self.dati(self.capo, "azioni")[1]["righe"]], [quanti])
        return e

    def leggi(self):
        import clin_approva, clin_mcp
        try: return clin_mcp.tool_anonimizza_documento({"percorso": str(self.doc)}, 0)
        except clin_approva.Attesa: return None

    def test_agente(self):
        import clin_approva as ca
        self.assertIsNone(self.leggi())
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM eventi").fetchone()[0], 0, "prima dell'ok non c'è ancora un utilizzo")
        v = ca.voci()[0]; ca.copri(v["id"], "Zorbetti")
        v = ca.voci()[0]; ca.decidi(v["id"], ca.impronta(v["file"]), True)
        e, = self.eventi(1)
        self.assertEqual((e["canale"], e["formato"], e["esito"], e["documenti"], e["aggiunti"], e["coperti"], e["struttura"], e["reparto"]), ("agenti", "testo", "ok", 1, 1, 4, 1, 1))      # nome, data, telefono e la parola aggiunta
        self.leggi(); self.eventi(1)      # rileggere la stessa copia non è un nuovo utilizzo

    def test_agente_cartella_e_rifiuto(self):
        import clin_approva as ca, clin_mcp
        (self.doc.parent / "rotto.pdf").write_bytes(b"non e' un pdf")
        clin_mcp.tool_crea_copie_anonime({"percorso": str(self.doc.parent)}, secondi=0)
        v, = ca.voci(); ca.decidi(v["id"], ca.impronta(v["file"]), False)
        e = self.eventi(2)
        self.assertEqual(sorted((x["formato"], x["esito"]) for x in e), [("PDF", "errore"), ("testo", "annullato")])
        self.assertEqual(self.dati(self.capo, "documenti,coperti,errori,annullati")[1]["righe"][0]["valori"], [0, 0, 50, 50])
        v, = ca.voci(); ca.decidi(v["id"], ca.impronta(v["file"]), True)
        self.assertEqual(self.eventi(3)[-1]["esito"], "ok"); self.assertEqual(self.dati(self.capo, "documenti")[1]["righe"][0]["valori"], [1])

    def test_appunti(self):
        appunti = [REFERTO]
        with mock.patch.object(clin, "clipboard_get", lambda: appunti[-1]), mock.patch.object(clin, "clipboard_set", appunti.append):
            self.assertRaises(ValueError, clin.clip_anonymize, lambda t: None)
            appunti[:] = [REFERTO]; clin.clip_anonymize(lambda t: t)
        e = self.eventi(2)
        self.assertEqual([(x["canale"], x["esito"]) for x in e], [("computer", "annullato"), ("computer", "ok")]); self.assertGreaterEqual(e[1]["coperti"], 3)

    def test_app_desktop(self):
        from PySide6.QtWidgets import QApplication
        import anonymize_engine, clin_approva as ca, clin_gui
        app = QApplication.instance() or QApplication([]); app.processEvents()
        fuori = self.dir / "fuori"; fuori.mkdir()
        dep = ca.deposito(fuori); esito = anonymize_engine.BatchResult()
        anonymize_engine.process_batch_files([self.doc], dep, batch_result=esito)
        finta = mock.Mock(output_folder=fuori, overwrite=True, _a_mano=2)
        clin_gui.ClinMainWindow.on_batch_ready(finta, esito); self.assertEqual(finta._a_mano, 0)
        v, = ca.voci(); ca.decidi(v["id"], ca.impronta(v["file"]), True)
        e, = self.eventi(1)
        self.assertEqual((e["canale"], e["esito"], e["documenti"], e["aggiunti"]), ("computer", "ok", 1, 2)); self.assertGreaterEqual(e["coperti"], 3)

    def test_finestra_d_accesso_dell_app(self):
        from PySide6.QtWidgets import QApplication, QDialog
        import clin_gui
        app = QApplication.instance() or QApplication([]); app.processEvents()
        ac.esci()
        def prova(self_):      # cio' che fa la persona, al posto di exec()
            self_.avanti.click(); assert self_.passo == 1 and self_.password.isHidden()      # di partenza: crea un account
            with mock.patch.object(ac, "registrati", return_value=True) as r: self_.email.setText("ada@clin.test"); self_.avanti.click()
            r.assert_called_once_with("ada@clin.test"); assert self_.ho.isChecked() and not self_.password.isHidden() and self_.messaggio.text()
            self_.indietro.click(); assert self_.passo == 0; self_.avanti.click()
            self_.password.setText("sbagliata-sbagliata"); self_.avanti.click()
            assert self_.messaggio.text() and not ac._dati()
            self_.password.setText(PW); self_.avanti.click()
            return self_.result()
        with mock.patch.object(clin_gui.AccountDialog, "exec", lambda d: QDialog.Rejected): self.assertFalse(clin_gui.accesso())
        with mock.patch.object(clin_gui.AccountDialog, "exec", prova): self.assertTrue(clin_gui.accesso())
        with mock.patch.object(clin_gui.AccountDialog, "exec", side_effect=AssertionError): self.assertTrue(clin_gui.accesso(), "con la licenza non si chiede più")

    def test_sospeso_si_ferma_al_primo_contatto(self):
        ac.richiedi()
        with self.db as db: db.execute("UPDATE utenti SET stato='sospeso' WHERE email='ada@clin.test'")
        ac.conta("PDF")
        for _ in range(100):
            if not ac._dati(): break
            time.sleep(0.05)
        self.assertRaises(ac.Accesso, ac.richiedi); self.assertEqual(self.db.execute("SELECT COUNT(*) FROM eventi").fetchone()[0], 0)

    def test_senza_rete_poi_arrivano(self):
        with mock.patch.object(ac, "_chiama", side_effect=ac.Accesso("niente rete")):
            ac.conta("PDF", canale="computer", coperti=4)
            for t in threading.enumerate():
                if t is not threading.current_thread() and "_spedisci" in t.name: t.join(5)
        self.assertEqual(len(ac._leggi_uso()), 1)
        ac.conta("Word", canale="computer"); self.assertEqual([x["formato"] for x in self.eventi(2)], ["PDF", "Word"])

    def test_senza_account_niente_conteggi(self):
        ac.esci(); ac.conta("PDF"); self.assertEqual(ac._leggi_uso(), [])


if __name__ == "__main__":
    unittest.main()
