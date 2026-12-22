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

    def test_stessa_versione_ovunque(self):
        """I conteggi dicono da quale versione vengono: computer e app web la portano scritta."""
        v = json.loads(read("extension/manifest.json"))["version"]
        self.assertIn(f'VERSIONE = "{v}"', read("clin_accesso.py")); self.assertIn(f'VERSIONE = "{v}"', read("web/accesso.js"))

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

    def test_consegne(self):
        """Shifter (consegne al cambio turno): i file elencati dal service worker esistono, i modelli usati sono nella guida, la pagina non nomina i modelli."""
        base = ROOT / "docs" / "consegne"
        elenco = json.loads(re.search(r"const FILE = (\[.*?\]);", read("docs/consegne/sw.js"), re.S).group(1))
        self.assertFalse([f for f in elenco if f != "./" and not (base / f).exists()], "file elencati in sw.js ma assenti")
        capitolo = read(GUIDA).split('<section id="consegne">')[1].split("</section>")[0]
        for modello in set(re.findall(r'"onnx-community/([\w.-]+)"', read("docs/consegne/logica.js"))):
            nome = modello.replace("-ONNX", "").replace("-Text", "").replace("-", " ").lower()
            self.assertIn(nome, capitolo.replace("-", " ").lower(), f"modello da descrivere nella guida (Consegne): {modello}")
        self.assertNotRegex(re.sub(r"<!--.*?-->|<meta[^>]*>", "", read("docs/consegne/index.html"), flags=re.S).lower(), r"modell|whisper|\bllm\b", "niente termini tecnici nell'interfaccia")
        self.assertIn('href="consegne/"', read(HOME))
        # l'audio resta con le note e si elimina solo per scelta: la pagina lo offre, la guida lo dice
        pagina = read("docs/consegne/index.html")
        for testo in ("Registrazione audio", "Elimina le note, conserva l’audio"):
            self.assertIn(testo, pagina)
        self.assertIn("«Registrazione audio»", capitolo); self.assertIn("solo audio", capitolo)
        # guscio per iPhone: descritto nella guida e nel README, e fatto con l'app web così com'è (nessuna copia)
        self.assertIn("ios/shifter/", capitolo)
        self.assertIn("ios/shifter/README.md", read("README.md"))
        self.assertIn("path: ../../docs/consegne", read("ios/shifter/project.yml"))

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
        variabili = set(re.findall(r'environ(?:\.get\(|\[)"(\w+)"', server + read("piattaforma/gemini.py") + read("piattaforma/posta.py"))) - {"CLIN_DIMOSTRAZIONE", "GOOGLE_TOKEN"}
        self.assertGreater(len(variabili), 4)
        for v in variabili:
            self.assertIn(f"`{v}`", deploy)
        for comando in ("admin", "copia", "verifica", "chiave"):
            self.assertIn(f"piattaforma/server.py {comando}", deploy)
        self.assertEqual(len(re.findall(r'^    "\w+": "', re.sub(r', "', ',\n    "', read("piattaforma/archivio.py").split("PERMESSI = {")[1].split("}")[0]), re.M)), 11, "permesso nuovo: aggiornare guida e cruscotto")
        for doc in ("docs/privacy.html", "docs/index.html", GUIDA, "extension/lato.html"):
            self.assertRegex(read(doc), r"(?i)mai (testi|che cosa)|testi, nomi dei file e conversazioni non|un testo, un nome di file", doc)
        self.assertIn("barra laterale", guida.lower())
        # ogni modo di aggiungere materiale nella barra e lo scarico per Excel sono spiegati nella guida
        lato = read("extension/lato.html")
        for voce in re.findall(r'class="voce"[^>]*>.*?<b>([^<]+)</b>', lato) + re.findall(r'id="indirizzo"[^>]*placeholder="([^"]+)"', lato) + ["Scarica per Excel", "Tabella per Excel"]:
            self.assertIn(f"«{voce}»", guida, voce)
        # ogni misura che si concede ha un nome nella pagina, e ogni luogo da cui si conta e' nella guida
        archivio, pagina = read("piattaforma/archivio.py"), read("piattaforma/web/app.js")
        misure = set(re.findall(r'"(\w+)": \("(?:eventi|chiamate)"', archivio))
        concesse = set(re.findall(r'"(\w+)"', pagina.split("const DI_QUALE = ")[1].split(";")[0]))
        self.assertGreater(len(misure), 15); self.assertEqual(misure, concesse)
        for dove in ("Chat", "Barra laterale", "App nel browser", "App desktop e agenti", "Appunti"): self.assertIn(dove, capitolo)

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

    def test_guida_per_gli_ospedali(self):
        """La pagina per chi compra segue il codice: versione, numeri, carte, collegamenti."""
        osp, guida = read("docs/ospedali.html"), read(GUIDA)
        v = json.loads(read("extension/manifest.json"))["version"].split(".")
        self.assertIn(f"Versione {v[0]}.{v[1]}", osp)
        numero = lambda nome, file: re.search(rf"\b{nome}\b[^=\n]*= ?(?:[\w.]+, )?(\d+)", read(file)).group(1)  # noqa: E731
        self.assertIn(f"{numero('GIORNI', 'piattaforma/licenze.py')} giorni", osp)
        campi, parole, giorni = re.search(r"CAMPI, PAROLE, MASSIMO, GIORNI = (\d+), (\d+), [\w.]+, (\d+)", read("clin_impara.py")).groups()
        self.assertEqual((campi, parole), ("2", "3"), "aggiornare «Clin impara» in ospedali.html e guida.html")
        for doc in (osp, guida, read("docs/privacy.html")):
            self.assertIn(f"{giorni} giorni", doc)
        self.assertEqual(sorted(set(re.findall(r'href="(modelli/[^"]+)"', osp))), sorted(f"modelli/{f.name}" for f in (ROOT / "docs/modelli").glob("*.docx")))
        self.assertFalse(set(re.findall(r'href="#([^"]+)"', osp)) - ids(osp))
        self.assertFalse(set(re.findall(r'href="guida\.html#([^"]+)"', osp)) - ids(guida))
        for doc in (HOME, GUIDA, "README.md"):
            self.assertIn("ospedali.html", read(doc), doc)
        self.assertNotRegex(osp, r"€|\beuro\b", "niente prezzi sul sito")

    def test_nome_e_comando(self):
        """Il prodotto si chiama «Clin»; con la barra davanti, /clin, solo il comando della Skill. Niente «//» decorativi."""
        for f in [*(ROOT / "docs").glob("*.html"), *(ROOT / "docs").glob("*.js"), *(ROOT / "web").glob("*.html"), *(ROOT / "extension").glob("*.html")]:
            self.assertNotIn("/Clin<", f.read_text(encoding="utf-8"), f.name)
        for f in [*(ROOT / "docs").glob("*.css"), *(ROOT / "web").glob("*.css"), *(ROOT / "extension").glob("*.css"), ROOT / "piattaforma/web/stile.css"]:
            self.assertNotRegex(f.read_text(encoding="utf-8"), r"content: *['\"]//", f.name)

    def test_account(self):
        """Chi legge sa che serve un account e come entrare, e nessuna pagina promette piu' l'uso senza."""
        for doc in (GUIDA, "integrations/claude-code/PLUGIN.md", "integrations/claude-code/clin/SKILL.md"):
            self.assertIn("accedi", read(doc), doc)
        for doc in (HOME, GUIDA, SERVER, "README.md", "docs/privacy.html"):
            self.assertNotRegex(read(doc), r"(?i)senza account <span[^>]*>Clin</span> funziona|non manda email|è gratuito|installa gratis", doc)

    def test_ok_di_una_persona(self):
        """L'approvazione e' spiegata a tutti, e nessuna pagina promette piu' un passaggio senza domande."""
        for doc in (HOME, GUIDA, SERVER, "README.md", "integrations/claude-code/PLUGIN.md", "integrations/claude-code/clin/SKILL.md"):
            self.assertRegex(read(doc), r"Ok, può andare all['’]IA|ok di una persona", doc)
            self.assertNotIn("senza domande", read(doc), doc)
        guida = read(GUIDA).lower()
        for tipo in re.findall(r'^    "([^"]+)": \[', read("clin_indizi.py"), re.M):
            self.assertIn(tipo.lower(), guida, "indizio da citare nella guida")

    def test_cartelle_abilitate(self):
        """Le voci del Finder sono scritte uguali ovunque; ogni azione e' nella guida, che dice anche che cosa non e' garantito."""
        guida = read(GUIDA)
        voci = re.findall(r'voce:@"([^"]+)" azione:', read("finder/clin_finder.m"))
        self.assertEqual(len(voci), 3)
        for voce in voci:
            self.assertIn(f"«{voce}»", guida)
        riga = next(r for r in guida.splitlines() if "<code>cartelle [AZIONE]" in r)
        azioni = re.search(r'choices=\["elenco", (.*?)\]\)\n    p\.add_argument\("cartella", nargs="\*"', read("clin.py")).group(1)
        for azione in re.findall(r'"(\w+)"', azioni):
            self.assertIn(f"<code>{azione}", riga)
        self.assertIn("può leggere gli originali", guida)
        for doc in (HOME, "README.md", "integrations/claude-code/PLUGIN.md", "docs/install.sh"):
            self.assertIn("«Abilita Clin su questa cartella»", read(doc), doc)

    def test_modelli_per_il_dpo(self):
        """Ogni modello generato da tools/modelli.py esiste ed e' raggiungibile da homepage e guida."""
        nomi = re.findall(r'"([\w-]+)"', re.search(r"^MODELLI = \{(.*?)\}", read("tools/modelli.py"), re.M).group(1))
        self.assertEqual(len(nomi), 3)
        self.assertIn("\n!docs/modelli/*.docx", read(".gitignore"), "senza eccezione i modelli non vengono pubblicati")
        for nome in nomi:
            self.assertTrue((ROOT / f"docs/modelli/clin-{nome}.docx").is_file(), nome)
            for doc in (HOME, GUIDA):
                self.assertIn(f'href="modelli/clin-{nome}.docx"', read(doc), doc)

    def test_chat_nascosta(self):
        """La chat del browser lavora in una finestra ridotta a icona: guida, homepage, ospedali e README lo dicono."""
        self.assertIn('state: "minimized"', read("extension/ia.js"))
        for doc in (GUIDA, "README.md"):
            self.assertIn("ridotta a", read(doc), doc)
        for doc in (HOME, GUIDA, "docs/ospedali.html", "README.md"):
            self.assertRegex(read(doc), r"pseudonimizzata,? nella cronologia", doc)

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
