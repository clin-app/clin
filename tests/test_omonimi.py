"""Omonimi e nomi simili: chi e' la stessa persona e chi no (dati inventati).

Il codice del paziente (PAZ) collega i file di uno studio. Due persone diverse con lo stesso nome non devono
finire sotto lo stesso codice, e la stessa persona scritta in modi diversi non deve averne due. Decidono, in
quest'ordine: il codice fiscale, la data di nascita, il nome.
"""
import datetime
import os
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.environ["CLIN_LLM"] = "0"
os.environ["CLIN_FINESTRA"] = "0"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import persona  # noqa: E402

import tabular_engine  # noqa: E402

CF_A, CF_B, CF_C = "RSSMRA50C12H501U", "RSSMRA72L04F205X", "RSSLCU80A01L219K"


class TestTabellaCodici(unittest.TestCase):
    def setUp(self):
        self.b = tabular_engine._PseudonymBook()

    def test_stesso_cognome_nomi_diversi(self):
        self.assertNotEqual(self.b.person("Mario Rossi"), self.b.person("Luca Rossi"))

    def test_stesso_nome_cognomi_diversi(self):
        self.assertNotEqual(self.b.person("Mario Rossi"), self.b.person("Mario Bianchi"))

    def test_nome_scritto_in_modi_diversi_stessa_persona(self):
        a = self.b.person("Mario Rossi")
        self.assertEqual(self.b.person("ROSSI MARIO"), a)
        self.assertEqual(self.b.person("rossi  mario"), a)

    def test_omonimi_con_codici_fiscali_diversi(self):
        a, b = self.b.person("Mario Rossi", CF_A), self.b.person("ROSSI MARIO", CF_B)
        self.assertNotEqual(a, b)
        self.assertEqual(self.b.person("Rossi Mario", CF_B), b)
        self.assertEqual(self.b.person("Mario Rossi", CF_A.lower()), a)        # scritto in minuscolo

    def test_codice_fiscale_vale_anche_con_un_altro_nome(self):
        a = self.b.person("Mario Rossi", CF_A)
        self.assertEqual(self.b.person("Mario Giuseppe Rossi", CF_A), a)       # secondo nome, stessa persona

    def test_omonimi_senza_codice_fiscale_distinti_dalla_nascita(self):
        a = self.b.person("Mario Rossi", birth="12/03/1950")
        b = self.b.person("Mario Rossi", birth="04/07/1972")
        self.assertNotEqual(a, b)
        self.assertEqual(self.b.person("ROSSI MARIO", birth="1972-07-04"), b)
        self.assertEqual(self.b.person("Mario Rossi", birth=datetime.datetime(1950, 3, 12)), a)
        self.assertEqual(self.b.person("Mario Rossi", birth="nato il 12.3.1950"), a)

    def test_stessa_nascita_senza_codice_fiscale_stessa_persona(self):
        a = self.b.person("Mario Rossi", birth="12/03/1950")
        self.assertEqual(self.b.person("Mario Rossi", birth="12/03/1950"), a)

    def test_lettera_con_cf_e_nascita_poi_scansione_con_sola_nascita(self):
        a = self.b.person("Mario Rossi", CF_A, "12/03/1950")
        b = self.b.person("Mario Rossi", CF_B, "04/07/1972")
        self.assertEqual(self.b.person("Mario Rossi", birth="04/07/1972"), b)   # referto senza codice fiscale
        self.assertEqual(self.b.person("Mario Rossi", birth="12/03/1950"), a)
        self.assertNotIn(self.b.person("Mario Rossi", birth="30/01/1990"), (a, b))   # un terzo omonimo

    def test_solo_il_nome_prende_il_primo(self):
        a = self.b.person("Mario Rossi", CF_A, "12/03/1950")
        self.b.person("Mario Rossi", CF_B, "04/07/1972")
        self.assertEqual(self.b.person("Mario Rossi"), a)                      # limite dichiarato
        self.assertEqual(self.b.get("", 0, "PAZ", "Mario Rossi"), a)

    def test_codice_fiscale_prevale_su_una_nascita_sbagliata(self):
        a = self.b.person("Mario Rossi", CF_A, "12/03/1950")
        self.assertEqual(self.b.person("Mario Rossi", CF_A, "21/03/1950"), a)  # data trascritta male

    def test_nascita_aggiunta_a_chi_aveva_solo_il_codice_fiscale(self):
        a = self.b.person("Mario Rossi", CF_A)
        self.assertEqual(self.b.person("Mario Rossi", birth="12/03/1950"), a)
        self.assertNotEqual(self.b.person("Mario Rossi", birth="04/07/1972"), a)

    def test_omonimo_con_altro_cf_ma_stessa_nascita_resta_distinto(self):
        a = self.b.person("Mario Rossi", CF_A, "12/03/1950")
        self.assertNotEqual(self.b.person("Mario Rossi", CF_B, "12/03/1950"), a)   # gemelli? due persone

    def test_tre_omonimi(self):
        codes = {self.b.person("Anna Conti", f"CNTNNA{y}A41H501X", f"01/01/19{y}") for y in (40, 60, 80)}
        self.assertEqual(len(codes), 3)
        self.assertEqual(self.b.person("Anna Conti", birth="01/01/1960"), self.b.person("x", "CNTNNA60A41H501X"))

    def test_ocr_con_lettera_scambiata_e_nascita(self):
        a = self.b.person("Chiara Lo lacono", birth="13/08/1977")
        self.assertEqual(self.b.person("Chiara Lo Iacono", birth="13/08/1977"), a)
        self.assertNotEqual(self.b.person("Chiara Lo Iacono", birth="02/02/1990"), a)
        self.assertEqual(self.b.originals[a], "Chiara Lo Iacono")

    def test_persona_citata_non_prende_il_cf_del_paziente(self):
        a = self.b.person("Mario Rossi", CF_A, "12/03/1950")
        luca = self.b.person("Luca Rossi")
        # «il figlio Luca Rossi» nella lettera di Mario: la pagina ha il codice fiscale di Mario
        self.assertEqual(self.b.person("Luca Rossi", CF_A, "12/03/1950", new_ok=False), luca)
        self.assertNotIn(luca, self.b.idents.values())
        self.assertEqual(self.b.idents[CF_A], a)

    def test_salvata_e_riletta(self):
        a = self.b.person("Mario Rossi", CF_A, "12/03/1950")
        b = self.b.person("Mario Rossi", birth="04/07/1972")
        with tempfile.TemporaryDirectory() as tmp:
            import clin_settings
            with unittest.mock.patch.object(clin_settings, "PATH", Path(tmp) / "impostazioni.json"):
                self.b.save(Path(tmp) / "tabella.json")
                c = tabular_engine._PseudonymBook.load(Path(tmp) / "tabella.json")
        self.assertEqual(c.person("Mario Rossi", birth="04/07/1972"), b)
        self.assertEqual(c.person("Rossi Mario", CF_A), a)
        other = tabular_engine._PseudonymBook()
        other.merge(c)
        self.assertEqual(other.person("Mario Rossi", birth="12/03/1950"), a)


class TestCopieConOmonimi(unittest.TestCase):
    """Registro, lettere Word e PDF di uno stesso studio: ogni documento finisce sotto il paziente giusto."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.home = tempfile.mkdtemp()
        import clin_settings
        unittest.mock.patch("clin.MAP_DIR", Path(self.home)).start()
        unittest.mock.patch("clin.MAP_FILE", Path(self.home) / "segnaposto.json").start()
        unittest.mock.patch.object(clin_settings, "PATH", Path(self.home) / "impostazioni.json").start()
        unittest.mock.patch.object(clin_settings, "DATA_DIR", Path(self.home)).start()
        unittest.mock.patch.dict(os.environ, {"CLIN_CARTELLE": str(self.dir)}).start()

    def tearDown(self):
        unittest.mock.patch.stopall()
        import anonymize_engine
        anonymize_engine.DATE_SHIFT = None

    def test_documenti_collegati_al_paziente_giusto(self):
        import fitz
        from docx import Document
        import clin_mcp
        (self.dir / "registro.csv").write_text(
            "Cognome,Nome,Data di nascita,Codice fiscale,Reparto\n"
            f"Rossi,Mario,12/03/1950,{CF_A},Cardiologia\n"
            f"Rossi,Mario,04/07/1972,{CF_B},Chirurgia\n"
            f"Rossi,Luca,01/01/1980,{CF_C},Medicina\n"
            "Bianchi,Mario,15/09/1965,BNCMRA65P15H501Z,Medicina\n", encoding="utf-8")
        # Word: nome e codice fiscale del secondo Mario Rossi
        doc = Document()
        doc.add_paragraph(f"Paziente: Mario Rossi, nato il 04/07/1972. Codice fiscale: {CF_B}.")
        doc.add_paragraph("Intervento di colecistectomia.")
        doc.save(self.dir / "lettera_chirurgia.docx")
        # PDF senza codice fiscale: decide la data di nascita (il primo Mario Rossi)
        pdf = fitz.open()
        page = pdf.new_page()
        page.insert_text((60, 80), "Paziente: Mario Rossi, nato il 12/03/1950", fontsize=11)
        page.insert_text((60, 100), "Ecocardiogramma: FE 55%.", fontsize=11)
        pdf.save(self.dir / "eco_cardiologia.pdf")
        # PDF dell'omonimo per cognome (Luca Rossi) e di quello per nome (Mario Bianchi)
        for name, birth, fn in (("Luca Rossi", "01/01/1980", "visita_1.pdf"),
                                ("Mario Bianchi", "15/09/1965", "visita_2.pdf")):
            pdf = fitz.open()
            pdf.new_page().insert_text((60, 80), f"Paziente: {name}, nato il {birth}", fontsize=11)
            pdf.save(self.dir / fn)

        persona.crea({"percorso": str(self.dir)})
        copie = self.dir / "Clin_anonimizzati"
        rows = clin_mcp.copy_of(self.dir, self.dir / "registro.csv").read_text().splitlines()[1:]
        codes = [r.split(",")[0] for r in rows]
        self.assertEqual(len(set(codes)), 4, rows)                       # quattro persone, quattro codici
        mario_50, mario_72, luca, bianchi = codes
        self.assertEqual(rows[0].split(",")[1], mario_50)                # Cognome e Nome: lo stesso codice

        def text(name):
            f = clin_mcp.copy_of(self.dir, self.dir / name) or copie / name
            if f.suffix == ".docx":
                return " ".join(p.text for p in Document(str(f)).paragraphs)
            return fitz.open(f)[0].get_text()

        self.assertIn(mario_72, text("lettera_chirurgia.docx"))
        self.assertIn(mario_50, text("eco_cardiologia.pdf"))
        self.assertNotIn(mario_72, text("eco_cardiologia.pdf"))
        self.assertIn(luca, text("visita_1.pdf"))
        self.assertIn(bianchi, text("visita_2.pdf"))
        for f in (p for p in copie.iterdir() if not p.name.startswith(".")):
            self.assertNotIn("Rossi", text(f.name) if f.suffix != ".csv" else f.read_text())


if __name__ == "__main__":
    unittest.main()
