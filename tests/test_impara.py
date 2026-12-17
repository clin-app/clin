"""Clin impara dalle correzioni fatte a mano (clin_impara.py): solo se acceso, e da solo puo' soltanto coprire di piu'."""
import os
import stat
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
os.environ["CLIN_LLM"] = "0"
sys.path.insert(0, str(ROOT))

import clin  # noqa: E402
import clin_approva  # noqa: E402
import clin_impara as ci  # noqa: E402
import clin_ospedale as osp  # noqa: E402
import clin_settings  # noqa: E402

REFERTO = "Reparto di ortopedia, lettera di dimissione\nRif. int.: {codice}\nFrattura di femore trattata con chiodo. Contattare Zorbetti per il controllo.\nDiagnosi: frattura composta, decorso regolare."


class TestImpara(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp()).resolve()
        dati = self.dir / "dati-di-prova"
        dati.mkdir()
        for target, nome, val in ((clin, "MAP_DIR", dati), (clin, "MAP_FILE", dati / "tabella.json"), (clin_settings, "DATA_DIR", dati),
                                  (clin_settings, "PATH", dati / "impostazioni.json"), (osp, "_riavvia_modello", lambda: None)):
            p = mock.patch.object(target, nome, val)
            p.start()
            self.addCleanup(p.stop)
        osp.usa(None)

    def doc(self, i, codice="QX/22{i}-K"):
        f = self.dir / f"lettera{i}.txt"
        f.write_text(REFERTO.format(codice=codice.format(i=i)), encoding="utf-8")
        return f

    def correggi(self, i, parola):
        f = self.doc(i)
        ci.registra(f.read_text(encoding="utf-8"), parola.format(i=i), str(f))

    def test_spento_non_impara_nulla(self):
        for i in range(5):
            self.correggi(i, "QX/22{i}-K")
        self.assertEqual((osp.leggi()["campi"], ci.corretti()), ([], []))
        self.assertFalse(osp._file(ci.NOTE).exists())

    def test_campo_imparato_in_due_documenti_diversi(self):
        ci.accendi(True)
        self.correggi(0, "QX/22{i}-K")
        self.correggi(0, "QX/22{i}-K")                      # lo stesso documento non conta due volte
        self.assertEqual(osp.leggi()["campi"], [])
        self.correggi(1, "QX/22{i}-K")
        self.assertEqual(osp.leggi()["campi"], [["Rif. int", "Numero di cartella o codice interno"]])
        nuovo = REFERTO.format(codice="ZZ/998-P")
        self.assertIn("ZZ/998-P", [nuovo[a:b] for a, b, _ in osp.trova(nuovo)])
        osp.scrivi(campi=[])                                # tolto da una persona: non torna
        self.correggi(2, "QX/22{i}-K")
        self.correggi(3, "QX/22{i}-K")
        self.assertEqual(osp.leggi()["campi"], [])

    def test_nome_ricorrente_solo_proposto(self):
        ci.accendi(True)
        for i in range(2):
            self.correggi(i, "Zorbetti")
        self.assertNotIn("orbetti", osp._file(ci.NOTE).read_text(encoding="utf-8"))      # finora solo impronte
        self.correggi(2, "Zorbetti")
        self.assertEqual(ci.stato()["proposte"], ["Zorbetti"])
        self.assertEqual(osp.leggi()["persone"], [])
        ci.rispondi("Zorbetti", "personale")
        self.assertEqual((ci.stato()["proposte"], len(osp.leggi()["persone"])), ([], 1))
        self.assertTrue(osp.trova("Sentito il dott. Zorbetti"))

    def test_una_data_non_diventa_un_campo(self):
        ci.accendi(True)
        for i in range(3):
            ci.registra(f"Controllo: 1{i}/02/2024\n", f"1{i}/02/2024", f"doc{i}")
        self.assertEqual(osp.leggi()["campi"], [])

    def test_documenti_corretti_diventano_esempi_da_controllare(self):
        ci.accendi(True)
        for i in range(osp.MIN_VERIFICATI):
            self.correggi(i, "Zorbetti")
        self.assertEqual(stat.S_IMODE(osp._file(ci.CORRETTI).stat().st_mode), 0o600)
        self.assertTrue(ci.pronto())
        self.assertEqual(ci.prepara(), osp.MIN_VERIFICATI)
        es = osp.esempi()
        self.assertTrue(all("Zorbetti" in [e["testo"][a:b] for a, b, _ in e["dati"]] for e in es))
        self.assertFalse(any(e["verificato"] for e in es))      # l'ok lo da' una persona
        self.assertEqual(ci.corretti(), [])

    def test_scadenza_spegnimento_e_cancellazione(self):
        ci.accendi(True)
        self.correggi(0, "Zorbetti")
        with mock.patch.object(ci.time, "time", lambda adesso=time.time() + 91 * 86400: adesso):
            self.assertEqual(ci.corretti(), [])
        self.assertNotIn("Zorbetti", osp._file(ci.CORRETTI).read_text(encoding="utf-8"))
        ci.accendi(False)
        self.assertFalse(osp._file(ci.CORRETTI).exists())
        osp.svuota()
        self.assertFalse(osp._file(ci.NOTE).exists())

    def test_dalla_finestra_di_controllo(self):
        ci.accendi(True)
        for i in range(2):
            f = self.doc(i)
            dep = clin_approva.deposito(self.dir / f"uscita{i}")
            (dep / "copia.txt").write_text(f.read_text(encoding="utf-8"), encoding="utf-8")
            clin_approva.segna(dep, {"copia.txt": str(f)})
            clin_approva.copri(f"{dep.name}/copia.txt", f"QX/22{i}-K")
            self.assertNotIn(f"QX/22{i}-K", (dep / "copia.txt").read_text(encoding="utf-8"))
        self.assertEqual(osp.leggi()["campi"][0][0], "Rif. int")

    def test_da_terminale(self):
        with mock.patch("sys.stdout"):
            self.assertEqual(clin.main(["ospedale", "impara", "si"]), 0)
        self.assertTrue(ci.stato()["attivo"])


if __name__ == "__main__":
    unittest.main()
