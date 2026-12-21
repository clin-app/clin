"""ordina() della barra laterale: spazi doppi e intestazioni ripetute su ogni pagina tolti, righe ripetute nel testo tenute."""
import pathlib, shutil, subprocess, unittest

IA = (pathlib.Path(__file__).resolve().parent.parent / "extension" / "ia.js").as_uri()
PROVA = f"""
import {{ csv, ordina }} from "{IA}";
import assert from "node:assert";
const testa = "CARTELLA   AMBULATORIALE\\nPAZIENTE:  [PAZIENTE_1]";
const o = ordina(`### Documento 1 (richiesta del medico)\\nScrivi  la  sintesi\\n### Documento 2 (PDF)\\n(pagina 1)\\nFebbre\\nFebbre\\n${{testa}}\\nPag. 1/2\\n(pagina 2)\\nFebbre\\nTerapia   in   corso\\n${{testa}}\\nPag. 2/2`);
assert.equal(o.match(/CARTELLA AMBULATORIALE/g).length, 1);
assert.equal(o.match(/Febbre/g).length, 3);
assert.ok(o.includes("Terapia in corso") && o.includes("Pag. 2/2") && o.includes("Scrivi la sintesi"));
// tabella dell'IA -> CSV per Excel: intestazione, riga di trattini tolta, virgolette raddoppiate
assert.equal(csv("| Data | Hb |\\n|---|---|\\n| [DATA_1] | 9,8 \\"basso\\" |"), "\\ufeff\\"Data\\";\\"Hb\\"\\r\\n\\"[DATA_1]\\";\\"9,8 \\"\\"basso\\"\\"\\"");
assert.equal(csv("Gentile collega,\\nil paziente | sta bene"), null);
"""


@unittest.skipUnless(shutil.which("node"), "serve node")
class TestOrdina(unittest.TestCase):
    def test_ordina(self):
        r = subprocess.run(["node", "--input-type=module", "-e", PROVA], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)


if __name__ == "__main__":
    unittest.main()
