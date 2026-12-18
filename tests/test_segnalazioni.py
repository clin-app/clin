"""Problemi segnalati da chi ha provato Clin su una lettera di dimissione vera (riprodotti con dati inventati)."""
import os
import platform
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import anonymize_engine as ae  # noqa: E402
import clin_ocr  # noqa: E402


def covered(text: str) -> str:
    with mock.patch("clin_llm.entities", return_value=[]):
        return " | ".join(m.text for m in ae.find_matches(text, 10))


class TestMicrorganismi(unittest.TestCase):
    def test_germi_restano_interi(self):
        t = ("Polmonite atipica da Chlamydophila pneumoniae (IgM positive). CHLAMYDOPHILA PNEUMONIAE. Chlamydia "
             "trachomatis negativa. Moraxella catarrhalis, Legionella pneumophila, Candida albicans, K. pneumoniae KPC.")
        self.assertEqual(covered(t), "")
        spans = ae._protected_spans(t, [])
        for germ in ("Chlamydophila pneumoniae", "CHLAMYDOPHILA PNEUMONIAE", "Moraxella catarrhalis", "Candida albicans"):
            start = t.index(germ)
            self.assertTrue(any(s <= start and start + len(germ) <= e for s, e in spans), germ)

    def test_nomi_di_persona_uguali_a_un_genere(self):
        self.assertIn("Candida Rossi", covered("Ricoverata la signora Candida Rossi per febbre."))
        self.assertIn("Gemella Bianchi", covered("Paziente: Gemella Bianchi"))


class TestGenitivoInglese(unittest.TestCase):
    def test_jonathans(self):
        text = "Jonathan's wife was informed. Jonathan was discharged."
        with mock.patch("clin_llm.entities", return_value=[("Jonathan", "PERSONA")]):
            found = [m.start for m in ae.find_matches(text, 10) if m.text == "Jonathan"]
        self.assertIn(0, found)          # anche quello con 's
        self.assertIn(text.index("Jonathan was"), found)


class TestFirma(unittest.TestCase):
    def test_nome_dopo_i_saluti(self):
        self.assertIn("Paolo Neri", covered("Distinti saluti\n\nPaolo Neri"))
        self.assertIn("Maria Bianchi", covered("Cordiali saluti,\nMaria Bianchi\nDirigente Medico"))
        self.assertIn("Andrea Bonetti", covered("In fede\nAndrea Bonetti"))

    def test_nome_storpiato_dalla_firma_a_mano(self):
        found = clin_ocr.ocr_name_variants("Il medico Andrea Bonettl ha firmato. Bonifico. Terapia.", ["Andrea Bonetti"])
        self.assertIn("Bonettl", found)
        self.assertNotIn("Bonifico", found)
        self.assertNotIn("Terapia", found)


@unittest.skipUnless(platform.system() == "Darwin", "Clin.app solo su macOS")
class TestClinApp(unittest.TestCase):
    def test_launcher_vede_i_pacchetti_e_non_parte_dalla_cartella_del_programma(self):
        import build_app
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(build_app, "render_icns", lambda *a, **k: None):
            app = build_app.build(Path(tmp))
            launcher = (app / "Contents" / "MacOS" / "Clin").read_text()
        self.assertIn('export PYTHONPATH="', launcher)
        self.assertIn('cd "$HOME"', launcher)
        self.assertNotIn(f'cd "{ROOT}"', launcher)


class EtichetteAttaccate(unittest.TestCase):
    """Da una pagina web l'etichetta arriva attaccata al nome: «OperatoreSartori Anna» lasciava scoperto il cognome."""

    def test_nome_coperto_e_testo_intatto(self):
        import clin_text
        for testo, cognome in {"Data/Ora17/12/2026 20:43 OperatoreSartori Anna\nRisposta definitiva": "Sartori", "OperatoreVERDI ADA": "VERDI",
                               "MedicoBianchi Giulia": "Bianchi", "OPERATOREGALLI CARLA": "GALLI", "InfermiereFerri Luca\tQTc 400 msec": "Ferri",
                               "NomeMario CognomeRossi": "Rossi", "PazienteRossi Mario, 15 anni. Operatore: Neri Paolo": "Rossi"}.items():
            coperto, mappa = (lambda r: (r.text, r.mapping))(clin_text.anonymize_text(testo))
            self.assertNotIn(cognome, coperto, coperto)
            self.assertEqual(clin_text.restore_text(coperto, mappa), testo)

    def test_intestazione_del_gestionale_senza_modello(self):
        """Cognome e nome su due righe, «In carico med.», nome di chi e' collegato: coperti anche con le sole regole."""
        import clin_text
        from unittest import mock
        testo = ("Linee Guida\nConfigurazione\nMoretti Maria Chiara\nPS Roma\nCARBONE\nMATTEO\n14/02/2009\n17 anni\n\nAnagrafica\nCodice Accesso\t2026000123\n"
                 "In carico med.\tSartori Elisa\nIn carico inf.\tFabbri Marco\nCodice Colore\tVerde\nEsame Obiettivo\nCarbone riferisce cefalea.")
        with mock.patch("clin_llm.entities", lambda *a, **k: []):
            coperto = clin_text.anonymize_text(testo).text
        self.assertIn("[PAZIENTE_1] riferisce cefalea", coperto)
        self.assertRegex(coperto, r"In carico med\.\t\[MEDICO_1\]\nIn carico inf\.\t\[OPERATORE_1\]")
        for nome in ("Moretti", "Chiara", "CARBONE", "MATTEO", "Sartori", "Fabbri", "14/02/2009"): self.assertNotIn(nome, coperto)
        for resta in ("Linee Guida", "Configurazione", "17 anni", "Codice Colore\tVerde", "Esame Obiettivo"): self.assertIn(resta, coperto)

        # etichetta e valore su due righe; il verbo della richiesta non e' un nome, nemmeno per il modello
        coperto = clin_text.anonymize_text("SARTORI\nLUCIA\nNata il\n14/02/1951 (75 anni)\nIn carico med.\nFERRI PAOLO").text
        self.assertEqual(coperto, "[PAZIENTE_1]\n[PAZIENTE_1]\nNata il\n[DATA_NASCITA_1] (75 anni)\nIn carico med.\n[MEDICO_1]")
        with mock.patch("clin_llm.engine", lambda: "esterno"), mock.patch("clin_llm._external", [("Riassumi", "PERSONA"), ("SARTORI LUCIA", "PERSONA")]):
            import clin_llm; clin_llm._cache.clear()
            coperto = clin_text.anonymize_text("Paziente: SARTORI LUCIA\n\nRiassumi il ricovero").text
            clin_llm._cache.clear()
        self.assertEqual(coperto, "Paziente: [PAZIENTE_1]\n\nRiassumi il ricovero")

        # paziente in un documento di prima, medico in questo: vale il ruolo di adesso, e il vecchio codice si ripristina ancora
        prima = clin_text.anonymize_text("Paziente: Verdi Carla, nata il 04/05/1941.").mapping
        dopo = clin_text.anonymize_text("Paziente: Rossi Mario\nRefertato da Dott. Verdi Carla. Verdi Carla conferma.", previous=prima)
        self.assertIn("Paziente: [PAZIENTE_2]", dopo.text); self.assertEqual(dopo.text.count("[MEDICO_1]"), 2, dopo.text)
        self.assertEqual(clin_text.restore_text("[PAZIENTE_1] e [MEDICO_1]", {**prima, **dopo.mapping}), "Verdi Carla e Verdi Carla")
        # il nome del personale finisce col punto, e vale ovunque ricompaia
        coperto = clin_text.anonymize_text("Operatore: Sartori Anna. Troponina 1240 ng/L.\nMedico: Neri Paolo. Emocromo nella norma.\nSartori Anna conferma: Troponina e Emocromo.").text
        self.assertEqual(coperto.count("Troponina") + coperto.count("Emocromo"), 4, coperto); self.assertNotIn("Sartori", coperto)
        # cognome su una riga e due nomi sull'altra; voce di menu sopra un nome intero
        import anonymize_engine as ae
        for righe, nome in (("ROSSI\nANNA MARIA\n01/02/1950\n76 anni", "ROSSI ANNA MARIA"), ("Esci\nROSSI MARIO M 15 anni 12/03/2011", "ROSSI MARIO"),
                            ("Ferri Luca (01/02/1950, 76 anni)", "Ferri Luca"), ("De Luca Anna\n76 anni\nF\n01/02/1950", "De Luca Anna")):
            self.assertEqual([n for _, c, n in ae._nomi_dalla_schermata(righe) if c == "Nome paziente"], [nome])
        for clinico in ("Sostanza Bianca", "Emorragia Franca", "Secrezione Chiara", "ADA Elevata", "IDA Severa", "Santa Maria", "Esame Obiettivo\n17/12/2026\n17 anni",
                        "Via Giuseppe Verdi", "Linee Guida", "Morbo Di Basedow", "Pronto Soccorso\n12/12/2026 17 anni", "Emocromo Completo\n01/02/2026\n12 mesi"):
            self.assertEqual(ae._nomi_dalla_schermata(clinico), [], clinico)

    def test_parole_cliniche(self):
        import anonymize_engine as ae
        for testo in ("NSTEMI, SpO2 98%, HbA1c 48 mmol/mol, MitraClip, GeneXpert negativo", "nomenclatura e pazientemente", "Operatore esperto, medico legale"):
            self.assertEqual(ae._stacca(testo), (testo, []))


if __name__ == "__main__":
    unittest.main()
