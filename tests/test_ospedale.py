"""Profilo dell'ospedale: elenco del personale, sedi, campi dei moduli, esempi, file cifrato. Solo dati inventati."""
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ["CLIN_LLM"] = "0"
os.environ["CLIN_FINESTRA"] = "0"

import clin_ospedale as O  # noqa: E402
import clin_settings  # noqa: E402
from clin_text import anonymize_text  # noqa: E402

PERSONE = [["Bellucci", "Renzo", "Dirigente medico"], ["Costa", "Anna", "Infermiera"], ["De Santis", "Maria Pia", "OSS"],
           ["Murphy", "Sean", "Medico"], ["D'Amico", "Luca", ""], ["Nuñez", "José", "Tecnico"], ["Rossi", "Marco", "Medico"]]


class TestOspedale(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.vecchia = clin_settings.DATA_DIR
        clin_settings.DATA_DIR = Path(self.tmp.name)
        self.riavvia, O._riavvia_modello = O._riavvia_modello, lambda: None
        O.usa(None)

    def tearDown(self):
        O.usa(None)
        O._riavvia_modello = self.riavvia
        clin_settings.DATA_DIR = self.vecchia
        self.tmp.cleanup()

    def trovati(self, testo):
        return [testo[a:b] for a, b, _ in O.trova(testo)]

    def test_ogni_forma_del_nome(self):
        O.usa({"persone": PERSONE})
        for testo, atteso in {
            "visto da bellucci renzo in turno": "bellucci renzo", "firma R. Bellucci": "R. Bellucci", "BELLUCCI R.": "BELLUCCI R",
            "consegne a Bellucci per la notte": "Bellucci", "Infermiera Costa al letto": "Costa", "COSTA ANNA ore 8": "COSTA ANNA",
            "parlato con Maria Pia De Santis": "Maria Pia De Santis", "De Santis M.P. presente": "De Santis M.P", "M. De Santis": "M. De Santis",
            "chiamato d’amico luca": "d’amico luca", "Jose Nunez in sala": "Jose Nunez", "dott. Murphy reperibile": "Murphy",
        }.items():
            self.assertEqual(self.trovati(testo), [atteso], testo)

    def test_la_clinica_resta_intatta(self):
        O.usa({"persone": PERSONE})
        for testo in ("Frattura della IX costa destra", "COSTA SUPERIORE INTEGRA", "Segno di Murphy positivo", "Murphy negativo",
                      "Rossi i margini della ferita", "globuli rossi nella norma", "e costa circa", "Costa. Anna riferisce"):
            self.assertEqual([x for x in self.trovati(testo) if x != "Anna"], [], testo)

    def test_nel_motore_e_con_la_categoria_giusta(self):
        O.usa({"persone": PERSONE, "sedi": ["Presidio Nord Valdora"], "campi": [["Rif. int.", "Numero di cartella o codice interno"]]})
        r = anonymize_text("Presidio  Nord Valdora\nRif. int.: AB/2291-K\nConsegne lette da Bellucci e da Costa Anna.\nEmoglobina 11,2 g/dl")
        self.assertNotRegex(r.text, "Valdora|2291|Bellucci|Anna")
        self.assertIn("Emoglobina 11,2 g/dl", r.text)
        self.assertIn("[MEDICO_1]", r.text)

    def test_campo_non_mangia_la_clinica(self):
        O.usa({"campi": [["Rif.", "Numero di cartella o codice interno"], ["Referente", "Persona"]]})
        self.assertEqual(self.trovati("Rif. dolore al torace\nReferente: nessuno presente"), [])
        self.assertEqual(self.trovati("Rif. 88213/B\nReferente: Olmo Vittani"), ["88213/B", "Olmo Vittani"])

    def test_migliaia_di_persone_senza_rallentare(self):
        import itertools
        sillabe = ["bar", "den", "fil", "gor", "lam", "mur", "nev", "pol", "sar", "tiv"]
        nomi = ["".join(x).capitalize() for x in itertools.product(sillabe, repeat=4)]
        O.usa({"persone": [[n, nomi[-i - 1], ""] for i, n in enumerate(nomi)]})
        O.trova("avvio dell'indice")
        t = time.perf_counter()
        for _ in range(100):
            O.trova("Paziente vigile, collaborante. Emoglobina 11,2. Consegne a Bardenfilgor. " * 5)
        self.assertLess(time.perf_counter() - t, 3)

    def test_elenco_dalle_colonne_o_dal_nominativo(self):
        e = O.leggi_elenco([["Elenco dipendenti 2026"], ["Matricola", "Cognome", "Nome", "Qualifica"], ["10", "ROSSI", "Marco", "Medico"], ["11", "", "", ""]])
        self.assertEqual((e["persone"], e["scartate"]), ([["ROSSI", "Marco", "Medico"]], 1))
        self.assertEqual(O.leggi_testo_elenco("Dott. ROSSI Marco\nDE LUCA Anna Maria")["persone"], [["ROSSI", "Marco", ""], ["DE LUCA", "Anna Maria", ""]])
        self.assertEqual(O.leggi_testo_elenco("Nome e cognome\nMarco Rossi\nAnna De Luca")["persone"], [["Rossi", "Marco", ""], ["De Luca", "Anna", ""]])
        incerto = O.leggi_testo_elenco("Olmo Vittani\nRea Sforni")
        self.assertFalse(incerto["certo"])

    def test_elenco_excel_e_senza_doppioni(self):
        from openpyxl import Workbook
        wb = Workbook(); wb.active.append(["COGNOME", "NOME"]); wb.active.append(["Vittani", "Olmo"])
        f = Path(self.tmp.name) / "personale.xlsx"; wb.save(f)
        self.assertEqual(O.aggiungi_persone(O.leggi_file_elenco(f)["persone"]), 1)
        self.assertEqual(O.aggiungi_persone([["VITTANI", "OLMO", ""], ["Sforni", "Rea", ""]]), 1)
        self.assertEqual(len(O.leggi()["persone"]), 2)
        if os.name != "nt":
            self.assertEqual((Path(self.tmp.name) / "ospedale.json").stat().st_mode & 0o077, 0)

    def test_campi_imparati_solo_se_sempre_personali(self):
        testo = "Codice utente: ZX-{}\nNote: {}\n"
        es = []
        for i in range(4):
            t = testo.format(1000 + i, "Olmo Vittani" if i == 0 else "apiretico")
            es.append({"testo": t, "dati": [[15, 22, "Numero di cartella o codice interno"]] + ([[t.index("Olmo"), t.index("Olmo") + 12, "Persona"]] if i == 0 else [])})
        self.assertEqual(O.impara_campi(es), [["Codice utente", "Numero di cartella o codice interno"]])

    def test_cartelle_del_tutto_pulite(self):
        testo = "Vede Rossi e Bianchi."
        cart = {"testo": testo, "dati": [[5, 10, "Persona"], [13, 20, "Persona"]]}
        for tratti, atteso in (([(5, 10, "Persona"), (13, 20, "Persona")], (2, 1)), ([(5, 10, "Persona")], (1, 0))):
            with mock.patch.object(O, "proposta", lambda _t: tratti):
                m = O.misura([cart])
            self.assertEqual((m["coperti"], m["pulite"]), atteso)

    def test_le_cartelle_di_misura_non_servono_a_imparare(self):
        tutti = [{"nome": str(i), "testo": str(i), "dati": [], "verificato": i < 10} for i in range(30)]
        impara, prova = O.dividi(tutti)
        self.assertEqual((len(impara), len(prova)), (5, 5))         # le altre 20, non controllate, non insegnano nulla
        self.assertFalse([e for e in prova if e in impara])

    def test_quando_un_adattamento_e_migliore(self):
        m = lambda coperti, inutili: {"dati": 180, "coperti": coperti, "inutili": inutili}  # noqa: E731
        for dopo, atteso in ((m(178, 3), True), (m(180, 18), True), (m(179, 17), True), (m(179, 18), False), (m(177, 0), False)):
            self.assertEqual(O.migliore(m(179, 17), dopo), atteso, dopo)

    def test_l_adattamento_si_tiene_solo_se_migliora(self):
        import clin_adatta
        from unittest import mock
        testo = "Codice Tessera: KW{}/AB\nPaziente apiretico, dimissione domani. Nulla da segnalare in reparto oggi."
        esempi = [{"nome": str(i), "testo": testo.format(1000 + i), "dati": [[16, 25, "Numero di cartella o codice interno"]], "verificato": True} for i in range(12)]
        f, viste = O.file_modello(), []
        f.parent.mkdir(parents=True)

        def addestra(esito):
            def finto(impara, uscita, avanza, annullato, partenza):
                viste.append(partenza and partenza.read_bytes())
                uscita.write_bytes(b"nuovo")
                if isinstance(esito, Exception):
                    raise esito
                return {"tenuto": esito}
            O.salva_esempi(esempi)
            with mock.patch.object(clin_adatta, "esegui", finto):
                return O.adatta()
        self.assertFalse(addestra(False)["tenuto"])
        self.assertEqual((O.modello_adattato(), O.esempi()), ("", []))
        self.assertTrue(addestra(True)["tenuto"])
        self.assertEqual(O.modello_adattato(), "attivo")
        f.write_bytes(b"prima")
        for esito in (InterruptedError(), False):                   # interrotto o peggiore: torna l'adattamento che c'era
            try:
                addestra(esito)
            except InterruptedError:
                self.assertEqual(len(O.esempi()), 12)
            self.assertEqual((f.read_bytes(), sorted(p.name for p in f.parent.iterdir())), (b"prima", [f.name]))
        self.assertEqual(viste, [None, None, b"prima", b"prima"])

    def test_un_file_cifrato_per_gli_altri_computer(self):
        O.scrivi(persone=PERSONE, cruscotto={"indirizzo": "https://esempio.it", "codice": "segreto"})
        O.file_modello().parent.mkdir(parents=True); O.file_modello().write_bytes(b"pesi")
        f = O.esporta(Path(self.tmp.name) / "ospedale.clin", "una password lunga")
        self.assertNotIn(b"Bellucci", f.read_bytes())
        O.svuota()
        self.assertFalse(O.attivo())
        with self.assertRaises(ValueError):
            O.installa(f, "un'altra password")
        O.installa(f, "una password lunga")
        self.assertEqual((O.leggi()["persone"], O.leggi()["cruscotto"], O.file_modello().read_bytes()), (PERSONE, None, b"pesi"))

    def test_al_cruscotto_solo_numeri(self):
        O.scrivi(persone=PERSONE, sedi=["Presidio Nord Valdora"])
        self.assertTrue(all(type(v) is int for v in O.stato().values()))
        for codice in ("http://esempio.it#x", "https://esempio.it/x?y#x", "file:///etc#x", "https://esempio.it"):
            with self.assertRaises(ValueError):
                O.collega(codice)

    def test_da_terminale(self):
        import contextlib
        import io
        import clin
        f = Path(self.tmp.name) / "elenco.csv"
        f.write_text("Cognome;Nome;Ruolo\nVittani;Olmo;Infermiere\nSforni;Rea;Medico\n", encoding="utf-8")

        def clin_(*args):
            with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()):
                return clin.main(["ospedale", *args]), out.getvalue()
        self.assertIn("2 persone aggiunte", clin_("personale", str(f))[1])
        clin_("campo", "Nosogr.int.")
        self.assertEqual(O.stato()["campi"], 1)
        self.assertEqual(clin_("campo", "Rif.", "--tipo", "Pippo")[0], 2)
        self.assertEqual(clin_("svuota")[0], 2)
        self.assertEqual(O.stato()["persone"], 2)
        clin_("svuota", "--conferma")
        self.assertEqual(O.stato()["persone"], 0)


if __name__ == "__main__":
    unittest.main()
