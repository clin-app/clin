"""Valutazione dell'anonimato: gli esempi delle Linee guida EDPB 02/2026 devono dare l'esito che le linee guida indicano."""
import random
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import clin_anonimato as A  # noqa: E402

H = ["Sex", "Date of birth", "Postcode", "Disease"]


class TestCriteri(unittest.TestCase):
    def test_esempio_10_record_unici(self):
        v = A.valuta([H, ["Female", "28-09-1955", "43221", "celiac disease"], ["Female", "06-01-1955", "43210", "Crohn's disease"],
                      ["Male", "08-07-1959", "89127", "Vitiligo"], ["Male", "10-06-1959", "89127", "multiple sclerosis"],
                      ["Male", "27-09-1959", "89127", "Diabetes mellitus type 1"]])
        self.assertFalse(v["isolamento"])
        self.assertEqual((v["unici"], v["unici_quasi"]), (5, 5))       # Esempio 23: individuazione molto verosimile
        self.assertEqual(len(v["precisi"]), 2)
        self.assertFalse(v["anonimo"])

    def test_esempio_12_non_unici_ma_collegabili(self):
        v = A.valuta([H] + [["Male", "**-**-1946", "54***", "sclerosis"]] * 2 + [["Female", "**-**-1951", "32***", "lung cancer"]] * 3)
        self.assertTrue(v["isolamento"])                               # nessun record unico
        self.assertFalse(v["collegamento"])                            # sesso, anno e zona esistono in altre fonti
        self.assertFalse(v["inferenza"])                               # nel gruppo tutti hanno la stessa malattia
        self.assertEqual((v["gruppi_omogenei"], v["esposti"]), (2, 5))
        self.assertFalse(v["anonimo"])

    def test_esempio_24_unici_senza_attributi_esterni(self):
        rnd = random.Random(1)
        rows = [[f"Question {i}" for i in range(1, 31)]] + [[rnd.choice("ABCD") for _ in range(30)] for _ in range(200)]
        v = A.valuta(rows)
        self.assertFalse(v["isolamento"])
        self.assertTrue(v["collegamento"] and v["inferenza"])
        self.assertTrue(v["da_confermare"])                            # par. 99: anonimo nonostante il primo criterio, se confermato
        self.assertFalse(v["anonimo"])

    def test_tabella_che_passa(self):
        rows = [["Risposta", "Gradimento"]] + [["si", "alto"], ["no", "basso"]] * 20
        v = A.valuta(rows)
        self.assertTrue(v["isolamento"] and v["collegamento"] and v["inferenza"] and v["anonimo"])
        self.assertTrue(any("puo' essere considerata anonima" in line for line in A.rapporto(v)))

    def test_codici_e_piu_righe_per_persona(self):
        rows = [["Codice", "Eta", "Esame"], ["PAZ-0001", "70", "Hb"], ["PAZ-0001", "70", "PCR"], ["PAZ-0002", "70", "Hb"], ["PAZ-0002", "70", "PCR"]]
        v = A.valuta(rows)
        self.assertEqual((v["persone"], v["righe"], v["unici"]), (2, 4, 0))   # record = tutte le righe della persona
        self.assertEqual(v["codici"], ["Codice"])
        self.assertFalse(v["collegamento"])

    def test_identificativo_rimasto(self):
        v = A.valuta([["Email", "Esito"], ["noemi.carbone@esempio.it", "ok"], ["enea.marchetti@esempio.it", "ok"]])
        self.assertEqual(v["identificativi"], ["Email"])
        self.assertFalse(v["anonimo"])


class TestGeneralizzazione(unittest.TestCase):
    def rows(self):
        base = [["Codice", "Eta", "Sesso", "CAP", "Data ricovero", "Diagnosi", "Hb"]]
        base += [[f"PAZ-{i:04d}", str(60 + i % 7), "MF"[i % 2], "401%02d" % (i % 3), "%02d/02/2025" % (1 + i % 20),
                  ["BPCO", "scompenso", "polmonite"][i % 3], str(11 + i % 4)] for i in range(40)]
        return base + [["PAZ-0099", "97", "F", "37121", "03/03/2025", "BPCO", "12"]]

    def test_meno_precisione_e_combinazioni_rare(self):
        rows = self.rows()
        plans, st = A.generalizza(rows, 5)
        new = [list(r) for r in rows]
        for (r, c), value in plans.items():
            new[r][c] = value
        self.assertEqual(new[1][1:5], ["60-64", "M", "40***", "2025-02"])
        self.assertEqual(new[-1][1:5], ["*", "*", "*", "*"])            # la persona di 97 anni era sola nella sua combinazione
        self.assertEqual(new[-1][5:], ["BPCO", "12"])                   # i valori clinici restano
        self.assertEqual(st["persone_nascoste"], 1)
        before, after = A.valuta(rows), A.valuta(new)
        self.assertEqual((before["unici_quasi"], after["unici_quasi"]), (41, 0))
        self.assertGreaterEqual(after["k_min"], 5)
        self.assertEqual(after["precisi"], [])

    def test_file_csv(self):
        import csv
        d = Path(tempfile.mkdtemp())
        with open(d / "in.csv", "w", newline="", encoding="utf-8") as fh:
            csv.writer(fh).writerows(self.rows())
        A.generalizza_file(d / "in.csv", d / "out.csv", 5)
        out = (d / "out.csv").read_text(encoding="utf-8-sig")
        self.assertIn("60-64", out)
        self.assertNotIn("37121", out)
        self.assertEqual(A.valuta_file(d / "out.csv")[0]["unici_quasi"], 0)


if __name__ == "__main__":
    unittest.main()
