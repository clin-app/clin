"""Modelli di documento della struttura: si impara dove guardare da esempi segnati a mano, e nel modello non resta nessun
valore degli esempi. Solo dati inventati."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ["CLIN_LLM"] = "0"
os.environ["CLIN_FINESTRA"] = "0"

import clin_modelli as M  # noqa: E402
import clin_settings  # noqa: E402
from clin_text import anonymize_text  # noqa: E402

TESTA = """OSPEDALE SANTA CHIARA DI PROVA
U.O.C. Medicina d'Urgenza e Pronto Soccorso
VERBALE DI PRONTO SOCCORSO
Assistito
{nome}   Nato il {nascita}
Codice triage: {triage}
Accesso n. {accesso}
Rif. int.: {rif}
Anamnesi
{anamnesi}
Medico di turno
{medico}
"""
A = dict(nome="QUARTARARO ELVIRA", nascita="03/04/1951", triage="giallo", accesso="2026/88412", rif="PZ-77120",
         anamnesi="Dolore toracico da due ore.", medico="Tancredi Ugo")
B = dict(nome="BRAMBILLA OTTAVIO", nascita="21/11/1949", triage="verde", accesso="2026/90001", rif="PZ-80233",
         anamnesi="Caduta accidentale, trauma al polso.", medico="Lorusso Ida")
C = dict(nome="ZANFAGNINI ROSALBA MARIA", nascita="09/09/1960", triage="rosso", accesso="2026/91234", rif="PZ-90111",
         anamnesi="Dispnea ingravescente.", medico="Pellegatti Nives")


def esempio(d, *campi):
    testo = TESTA.format(**d)
    tipi = {"nome": "Persona", "nascita": "Data di nascita", "accesso": "Numero di cartella o codice interno",
            "rif": "Numero di cartella o codice interno", "medico": "Medico o operatore"}
    segnati = [[testo.index(d[c]), testo.index(d[c]) + len(d[c]), tipi[c]] for c in campi]
    return {"testo": testo, "segnati": segnati}


class TestModelli(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.vecchia, clin_settings.DATA_DIR = clin_settings.DATA_DIR, Path(self.tmp.name)
        M.usa(None)

    def tearDown(self):
        M.usa(None)
        clin_settings.DATA_DIR = self.vecchia
        self.tmp.cleanup()

    def test_impara_e_copre_lo_stesso_tipo(self):
        tutti = ("nome", "nascita", "accesso", "rif", "medico")
        m = M.crea("Verbale di PS", [esempio(A, *tutti), esempio(B, *tutti)])
        scritto = json.dumps(m)
        for d in (A, B):      # nessun valore degli esempi nel modello
            for v in d.values():
                for parola in v.replace("/", " ").split():
                    if len(parola) > 3:
                        self.assertNotIn(parola.lower(), scritto.lower(), parola)
        self.assertNotIn("SANTA CHIARA", scritto.upper())      # le righe fisse ci sono solo come impronte
        self.assertEqual(M.valido(json.loads(scritto)), M.valido(m))
        M.usa([m])
        testo = TESTA.format(**C)
        coperti = {testo[a:b] for a, b, _ in M.trova(testo)}
        self.assertEqual(coperti, {"ZANFAGNINI ROSALBA MARIA", "09/09/1960", "2026/91234", "PZ-90111", "Pellegatti Nives"})
        out = anonymize_text(testo).text
        for v in ("ZANFAGNINI", "Pellegatti", "PZ-90111", "2026/91234"):
            self.assertNotIn(v, out)
        self.assertIn("Dispnea ingravescente", out)

    def test_altro_documento_non_toccato(self):
        m = M.crea("Verbale di PS", [esempio(A, "nome", "medico"), esempio(B, "nome", "medico")])
        M.usa([m])
        altro = "LETTERA DI DIMISSIONE\nReparto di Cardiologia\nMedico di turno\nRivalutazione clinica a 30 giorni.\n"
        self.assertEqual(M.trova(altro), [])

    def test_un_esempio_solo_basta(self):
        m = M.crea("Verbale di PS", [esempio(A, "nome", "rif")])
        M.usa([m])
        testo = TESTA.format(**C)
        self.assertEqual({testo[a:b] for a, b, _ in M.trova(testo)}, {"ZANFAGNINI ROSALBA MARIA", "PZ-90111"})

    def test_frase_qualunque_non_diventa_etichetta(self):
        a, b = esempio(A, "nome"), esempio(B, "nome")
        a["testo"] += "Riferisce il figlio Gualtiero presente.\n"      # un nome nel racconto, in un esempio solo
        k = a["testo"].index("Gualtiero"); a["segnati"].append([k, k + 9, "Persona"])
        m = M.crea("Verbale di PS", [a, b])
        self.assertNotIn("Riferisce il figlio", json.dumps(m))

    def test_stesso_posto_tipi_diversi(self):
        a, b, c = esempio(A, "medico"), esempio(B, "medico"), esempio(C, "medico")
        a["segnati"][0][2] = "Persona"                       # in un esempio segnato come persona qualunque
        campi = M.crea("Verbale di PS", [a, b, c])["campi"]
        self.assertEqual([x["tipo"] for x in campi], ["Medico o operatore"])

    def test_esempi_di_tipi_diversi(self):
        altro = {"testo": "Referto di laboratorio\nEmocromo nella norma\nFirmato: Gualtieri Eva\n", "segnati": [[52, 65, "Medico o operatore"]]}
        with self.assertRaises(ValueError):
            M.crea("Misto", [esempio(A, "nome"), altro])

    def test_valido_scarta_il_resto(self):
        m = M.crea("Verbale di PS", [esempio(A, "nome"), esempio(B, "nome")])
        self.assertNotIn("testo", M.valido({**m, "testo": "ROSSI"}))      # voci in piu': non passano
        for guasto in ({**m, "campi": [{"tipo": "Persona", "etichetta": "x" * 80}]},
                       {**m, "segni": ["non esadecimale"]}, {**m, "campi": [{"tipo": "Diagnosi", "etichetta": "Nome"}]}):
            with self.assertRaises(ValueError):
                M.valido(guasto)
        self.assertEqual(M.imposta(json.dumps([m, {"nome": "rotto"}])), 1)

    def test_sul_computer_resta_nel_file(self):
        m = M.crea("Verbale di PS", [esempio(A, "nome"), esempio(B, "nome")])
        M.salva([m])
        self.assertEqual((Path(self.tmp.name) / "modelli.json").stat().st_mode & 0o777, 0o600)
        testo = TESTA.format(**C)
        self.assertEqual([testo[a:b] for a, b, _ in M.trova(testo)], ["ZANFAGNINI ROSALBA MARIA"])


if __name__ == "__main__":
    unittest.main()
