"""Controlli sulla bozza e collegamento all'IA (extension/ia.js), provati con Node."""
import json
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


@unittest.skipUnless(shutil.which("node"), "serve Node")
class TestControlli(unittest.TestCase):
    def js(self, espressione):
        codice = f"import * as ia from {json.dumps((ROOT / 'extension/ia.js').as_uri())}; console.log(JSON.stringify({espressione}))"
        r = subprocess.run(["node", "--input-type=module", "-e", codice], capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def test_bozza(self):
        materiale = ("### Documento 1 (richiesta del medico)\nLettera per [PAZIENTE_1]\n\n### Documento 2 (pagina)\nHb 13,5, bisoprololo 2,5 mg\n\n"
                     "### Documento 3 (esempio di stile)\nGentile [PAZIENTE_2], warfarin 5 mg")
        bozza = "1. [PAZIENTE_1], Hb 13.5\n2. bisoprololo 25 mg, warfarin 5 mg per [PAZIENTE_2] e [MEDICO_9]"
        self.assertEqual(self.js(f"ia.controlla({json.dumps(bozza)}, {json.dumps(materiale)})"),
                         {"esempio": ["[PAZIENTE_2]"], "inventati": ["[MEDICO_9]"], "numeri": ["25", "5"]})

    def test_dividi(self):
        """La lettera e i punti da controllare si separano; formato mancato o troncato non perde la bozza."""
        prova = lambda t: self.js(f"ia.dividi({json.dumps(t)})")
        lettera = "[STRUTTURA_1]\n\nTERAPIA:\n- apixaban 5 mg [DA COMPLETARE: dose]"
        piena = f"```\n=== DOCUMENTO ===\n{lettera}\n\n=== DA CONTROLLARE ===\n- Dose di [PAZIENTE_1]\n• Allergia\n=== FINE ===\n```"
        self.assertEqual(prova(piena), {"testo": lettera, "note": ["Dose di [PAZIENTE_1]", "Allergia"], "intera": True})
        self.assertEqual(prova(piena.split("- Dose")[0]), {"testo": lettera, "note": [], "intera": False})
        self.assertEqual(prova("**Lettera**\nbuona"), {"testo": "Lettera\nbuona", "note": [], "intera": True})

    def test_esempio_di_stile_solo_se_c_e(self):
        senza, con = self.js("[false, true].map(ia.istruzioni)")
        for parola in ("esempio di stile", "Senza esempio", "nell'esempio", "ALTRO paziente", "undefined"): self.assertNotIn(parola, senza)
        for frase in ("«esempio di stile»: un documento di un ALTRO paziente", "Dell'esempio copi la cornice"): self.assertIn(frase, con)
        self.assertIn("Per una lettera di dimissione: allergie", senza); self.assertIn("=== FINE ===", senza)
        for testo in (senza, con): self.assertIn("nessuna sigla che i dati", testo); self.assertIn("Ogni valore resta con la sua data", testo)

    def test_elenco_di_pazienti(self):
        """Un elenco di pronto soccorso si riconosce; una cartella con medici, parenti ed esempio di stile no."""
        conta = lambda t: self.js(f"ia.quantiPazienti({json.dumps(t)})")
        riga = "[PERSONA_{0}]\n{0} anni Attesa Febbre [DATA_1] 19:36 1:50 [PERSONA_99] [ID_CLINICO_{0}]\n5\n18{0}\n"
        self.assertEqual(conta("### Documento 2 (pagina)\n" + "".join(riga.format(i) for i in range(1, 6))), 5)
        self.assertEqual(conta("### Documento 1 (pagina)\n[PAZIENTE_1], 70 anni. Figlia [PERSONA_2]. Padre, infarto a 61 anni. Dott. [PERSONA_3] 3 giorni dopo\n\n"
                               "### Documento 2 (esempio di stile)\n[PERSONA_4] 50 anni\n[PERSONA_5] 51 anni\n[PERSONA_6] 52 anni"), 2)
        # cartella pediatrica: il bambino compare spesso, genitori e fratello con eta' o data di nascita una volta sola
        cartella = ("[PERSONA_1], 6 anni, nato il [DATA_NASCITA_1]. Madre [PERSONA_2], 38 anni. Padre [PERSONA_3] nato il [DATA_NASCITA_2]. "
                    "Fratello [PERSONA_4], 9 anni.\n" + "Diario: [PERSONA_1] sta bene.\n" * 5)
        self.assertEqual(conta("### Documento 1 (pagina)\n" + cartella), 1)

    def test_indirizzi(self):
        prova = "((u) => { try { return ia.indirizzo(u); } catch (_) { return null; } })"
        for url, atteso in {"https://ia.ospedale.it/v1/": "https://ia.ospedale.it/v1", "http://localhost:11434/v1": "http://localhost:11434/v1",
                            "http://ia.ospedale.it/v1": None, "https://a:b@x.it": None, "javascript:alert(1)": None}.items():
            self.assertEqual(self.js(f"{prova}({json.dumps(url)})"), atteso, url)


if __name__ == "__main__":
    unittest.main()
