"""La documentazione segue il codice: se cambia il funzionamento e il sito, la guida tecnica o le guide di
integrazione restano indietro, questi test falliscono (anche su GitHub, a ogni push).

Solo libreria standard e lettura dei file come testo: girano ovunque, senza dipendenze."""
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
read = lambda rel: (ROOT / rel).read_text(encoding="utf-8")  # noqa: E731

HOME = "docs/index.html"
GUIDA = "docs/guida.html"
SERVER = "deploy/README.md"


def ids(html: str) -> set:
    return set(re.findall(r'\bid="([^"]+)"', html))


class TestDocumentazione(unittest.TestCase):
    def test_versione_della_guida(self):
        v = json.loads(read("extension/manifest.json"))["version"].split(".")
        self.assertIn(f"Versione {v[0]}.{v[1]}", read(GUIDA), "aggiornare la versione in docs/guida.html")

    def test_ogni_comando_e_nella_guida(self):
        src, guida = read("clin.py"), read(GUIDA)
        commands = set(re.findall(r'sub\.add_parser\("([a-z_]+)"', src))
        commands |= set(re.findall(r'\(\("(attiva)", cmd_attiva|\("(disattiva)", cmd_disattiva', src)[0]) - {""}
        missing = sorted(c for c in commands if f"<code>{c}" not in guida)
        self.assertFalse(missing, f"comandi da descrivere nella guida tecnica (Installazione e comandi): {missing}")

    def test_ogni_percorso_dell_api_e_documentato(self):
        routes = set(re.findall(r'path (?:==|\.startswith\()\s*"(/[a-z_]+)"', read("clin_api.py").replace('path.startswith("', 'path == "')))
        self.assertTrue({"/attesa", "/approva"} <= routes)
        self.assertTrue(routes)
        for doc in (GUIDA, SERVER):
            missing = sorted(r for r in routes if r not in read(doc))
            self.assertFalse(missing, f"percorsi dell'API da descrivere in {doc}: {missing}")

    def test_ruoli_dello_schema_delle_colonne(self):
        block = re.search(r"SCHEMA_ROLES[^=]*= \{(.*?)\n\}", read("tabular_engine.py"), re.S).group(1)
        roles = set(re.findall(r'^\s+"([a-z_]+)":', block, re.M))
        self.assertTrue(roles)
        for doc in (GUIDA, SERVER):
            missing = sorted(r for r in roles if f"<code>{r}</code>" not in read(doc) and f"`{r}`" not in read(doc))
            self.assertFalse(missing, f"ruoli dello schema da descrivere in {doc}: {missing}")

    def test_collegamenti_interni(self):
        home, guida = read(HOME), read(GUIDA)
        for page, html in ((HOME, home), (GUIDA, guida)):
            broken = sorted({a for a in re.findall(r'href="#([^"$]+)"', html)} - ids(html))
            self.assertFalse(broken, f"ancore inesistenti in {page}: {broken}")
        broken = sorted({a for a in re.findall(r'href="guida\.html#([^"]+)"', home)} - ids(guida))
        self.assertFalse(broken, f"capitoli della guida inesistenti richiamati dalla homepage: {broken}")

    def test_ogni_sezione_rimanda_alla_guida(self):
        home = read(HOME)
        for sec in re.findall(r'<section class="[^"]*" id="(\w+)">', home):
            if sec in ("tecnica", "sostieni"):
                continue
            body = home.split(f'id="{sec}">', 1)[1].split("</section>", 1)[0]
            self.assertIn('class="btn-deep" href="guida.html#', body, f"sezione {sec} senza «Approfondisci»")

    def test_formati_supportati(self):
        """Ogni formato che le copie accettano e' citato nella guida tecnica."""
        names = {".pdf": "PDF", ".docx": "Word", ".pptx": "PowerPoint", ".xlsx": "Excel", ".csv": "CSV",
                 ".jpg": "JPG", ".png": "PNG", ".tiff": "TIFF", ".msg": ".msg", ".eml": ".eml", ".doc": ".doc", ".rtf": ".rtf", ".sav": "SPSS", ".dta": "Stata", ".sas7bdat": "SAS"}
        guida = read(GUIDA)
        src = read("clin_mcp.py") + read("clin_text.py") + read("anonymize_engine.py") + read("clin_formati.py") + read("clin_ocr.py")
        missing = sorted(n for ext, n in names.items() if ext in src and n not in guida)
        self.assertFalse(missing, f"formati da descrivere nella guida tecnica: {missing}")

    def test_pacchetti_con_tutti_i_moduli(self):
        """Docker e plugin portano ogni modulo di Clin che i loro file importano."""
        for pack in ("deploy/Dockerfile", "piattaforma/Dockerfile", "tools/plugin_branch.py"):
            files = set(re.findall(r"\b((?:clin|anonymize|tabular)\w*\.py)\b", read(pack)))
            need = {f"{m}.py" for f in files if (ROOT / f).exists()
                    for m in re.findall(r"^(?:from|import) ((?:clin|anonymize|tabular)\w*)", read(f), re.M)}
            self.assertFalse(sorted(need - files), f"moduli da aggiungere in {pack}")

    def test_piattaforma(self):
        """Permessi, variabili, comandi e percorsi della piattaforma sono descritti; l'informativa dice che cosa parte."""
        guida, deploy, server = read(GUIDA), read(SERVER), read("piattaforma/server.py")
        capitolo = guida.split('<section id="piattaforma">')[1].split("</section>")[0]
        for rotta in set(re.findall(r'"(/v1/[a-z/]+)"', server)):
            self.assertIn(rotta, capitolo)
        variabili = set(re.findall(r'environ(?:\.get\(|\[)"(\w+)"', server + read("piattaforma/gemini.py"))) - {"CLIN_DIMOSTRAZIONE", "GOOGLE_TOKEN"}
        self.assertGreater(len(variabili), 4)
        for v in variabili:
            self.assertIn(f"`{v}`", deploy)
        for comando in ("admin", "copia", "verifica"):
            self.assertIn(f"piattaforma/server.py {comando}", deploy)
        self.assertEqual(len(re.findall(r'^    "\w+": "', re.sub(r', "', ',\n    "', read("piattaforma/archivio.py").split("PERMESSI = {")[1].split("}")[0]), re.M)), 10, "permesso nuovo: aggiornare guida e cruscotto")
        for doc in ("docs/privacy.html", "docs/index.html", GUIDA, "extension/lato.html"):
            self.assertRegex(read(doc), r"(?i)mai (testi|che cosa)|testi, nomi dei file e conversazioni non|un testo, un nome di file", doc)
        self.assertIn("barra laterale", guida.lower())

    def test_profilo_dell_ospedale(self):
        """Ogni azione di `clin ospedale` e' nella guida; i numeri mandati al cruscotto sono quelli che la piattaforma accetta."""
        capitolo = read(GUIDA).split('<section id="ospedale">')[1].split("</section>")[0]
        azioni = re.search(r'"azione", nargs="\?", default="stato", choices=\[(.*?)\]', read("clin.py"), re.S).group(1)
        for azione in re.findall(r'"(\w+)"', azioni):
            self.assertRegex(capitolo, rf"\b{azione}\b", "azione da descrivere nella guida")
        manda = re.findall(r'"(\w+)":', read("clin_ospedale.py").split("def stato()")[1].split("\ndef ")[0])
        accetta = re.findall(r'"(\w+)":', re.search(r"^PROFILO = \{(.*?)\}", read("piattaforma/archivio.py"), re.M).group(1))
        self.assertEqual(manda, accetta)
        self.assertEqual(len(accetta), 8)
        for doc in (GUIDA, SERVER, "docs/privacy.html"):
            self.assertIn("otto numeri", read(doc), doc)

    def test_ok_di_una_persona(self):
        """L'approvazione e' spiegata a tutti, e nessuna pagina promette piu' un passaggio senza domande."""
        for doc in (HOME, GUIDA, SERVER, "README.md", "integrations/claude-code/PLUGIN.md", "integrations/claude-code/clin/SKILL.md"):
            self.assertRegex(read(doc), r"Ok, può andare all['’]IA|ok di una persona", doc)
            self.assertNotIn("senza domande", read(doc), doc)
        guida = read(GUIDA).lower()
        for tipo in re.findall(r'^    "([^"]+)": \[', read("clin_indizi.py"), re.M):
            self.assertIn(tipo.lower(), guida, "indizio da citare nella guida")

    def test_modelli_per_il_dpo(self):
        """Ogni modello generato da tools/modelli.py esiste ed e' raggiungibile da homepage e guida."""
        nomi = re.findall(r'"([\w-]+)"', re.search(r"^MODELLI = \{(.*?)\}", read("tools/modelli.py"), re.M).group(1))
        self.assertEqual(len(nomi), 3)
        self.assertIn("\n!docs/modelli/*.docx", read(".gitignore"), "senza eccezione i modelli non vengono pubblicati")
        for nome in nomi:
            self.assertTrue((ROOT / f"docs/modelli/clin-{nome}.docx").is_file(), nome)
            for doc in (HOME, GUIDA):
                self.assertIn(f'href="modelli/clin-{nome}.docx"', read(doc), doc)

    def test_lingue_dell_interfaccia(self):
        langs = re.search(r"LANGS = \{(.*?)\}", read("clin_lingua.py")).group(1)
        self.assertEqual(re.findall(r'"(\w\w)"', langs), re.findall(r'"(\w\w)"', re.search(r"LINGUE = \[(.*?)\]", read("web/lingua.js")).group(1)))
        for doc in (HOME, GUIDA, "README.md"):
            for name in ("inglese", "francese", "tedesco"):
                self.assertIn(name, read(doc), doc)

    def test_hl7_segmenti_nella_guida(self):
        rules = set(re.findall(r'\("([A-Z0-9]{3})", \d+\): "', read("clin_sanitario.py")))
        guida = read(GUIDA)
        core = {"PID", "NK1", "PV1", "ORC", "OBR", "OBX", "RXE", "RXA", "SPM", "NTE"} & rules
        missing = sorted(s for s in core if s not in guida)
        self.assertFalse(missing, f"segmenti HL7 da citare nella guida tecnica: {missing}")


if __name__ == "__main__":
    unittest.main()
