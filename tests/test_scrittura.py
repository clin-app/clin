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

    def test_indirizzi(self):
        prova = "((u) => { try { return ia.indirizzo(u); } catch (_) { return null; } })"
        for url, atteso in {"https://ia.ospedale.it/v1/": "https://ia.ospedale.it/v1", "http://localhost:11434/v1": "http://localhost:11434/v1",
                            "http://ia.ospedale.it/v1": None, "https://a:b@x.it": None, "javascript:alert(1)": None}.items():
            self.assertEqual(self.js(f"{prova}({json.dumps(url)})"), atteso, url)


if __name__ == "__main__":
    unittest.main()
