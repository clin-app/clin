"""Interfaccia in quattro lingue: dizionario completo e nessun testo dimenticato."""
import ast
import json
import re
import unittest
from html.parser import HTMLParser
from pathlib import Path

import clin_lingua

ROOT = Path(__file__).resolve().parent.parent
TEXTS = json.loads((ROOT / "lingue.json").read_text(encoding="utf-8"))
SAME = {"Clin", "Claude", "ChatGPT", "Gemini", "Copilot", "Mistral",
        "7 · Clinical Data Pseudonymizer for AI", "Pediatria Ematologia Mioglobina"}   # nomi propri: uguali in ogni lingua


class _Visible(HTMLParser):
    """Testi e attributi leggibili, saltando cio' che non va tradotto."""

    VOID = {"meta", "link", "input", "img", "br", "hr"}

    def __init__(self):
        super().__init__()
        self.stack, self.found = [], []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        skip = tag in ("script", "style", "title", "head") or attrs.get("translate") == "no"
        if not skip and not any(self.stack):
            self.found += [v for k, v in attrs.items() if k in ("title", "placeholder", "aria-label") and v]
        if tag not in self.VOID:
            self.stack.append(skip)

    def handle_endtag(self, tag):
        if tag not in self.VOID and self.stack:
            self.stack.pop()

    def handle_data(self, data):
        if not any(self.stack):
            self.found.append(data)


def missing(texts):
    out = []
    for s in texts:
        key = " ".join(s.split())
        if re.search(r"[a-zà-ù]{3}", key) and not re.fullmatch(r"\w+_\w+", key) and key not in TEXTS and key not in SAME and clin_lingua.t(key) == key:
            out.append(key)
    return out


def read_js(name):
    return re.sub(r"^\s*//.*$", "", (ROOT / "extension" / name).read_text(encoding="utf-8"), flags=re.M)


class TestLingueInterfaccia(unittest.TestCase):
    def setUp(self):
        clin_lingua.load("en")
        self.addCleanup(clin_lingua.load, "it")

    def test_dizionario(self):
        for it, tr in TEXTS.items():
            self.assertEqual(len(tr), 3, it)
            for x in tr:
                self.assertTrue(x.strip(), it)
                self.assertEqual(x.count("{}"), it.count("{}"), f"{it} -> {x}")

    def test_traduzione(self):
        self.assertEqual(clin_lingua.t("Avvia su 3 documenti"), "Run on 3 documents")
        self.assertEqual(clin_lingua.t("referto_rossi.pdf"), "referto_rossi.pdf")
        clin_lingua.load("it")
        self.assertEqual(clin_lingua.t("Salva"), "Salva")

    def test_pagine(self):
        for name in ("web/index.html", "web/accedi.html", "extension/lato.html"):
            p = _Visible()
            html = (ROOT / name).read_text(encoding="utf-8")
            p.feed(html[html.find("<body"):] if "<body" in html else html)
            self.assertEqual(missing(p.found), [], name)

    def test_pannello_estensione(self):
        src = (ROOT / "extension/content.js").read_text(encoding="utf-8")
        p = _Visible()
        for block in re.findall(r"innerHTML = `(.*?)`;", src, re.S):
            p.feed(re.sub(r"<style>.*?</style>", "", re.sub(r"\$\{[^}]*\}", "", block), flags=re.S))
        self.assertGreater(len(p.found), 20)
        self.assertEqual(missing(p.found), [])

    def test_barra_laterale(self):
        """Frasi scritte nel codice della barra e del collegamento all'IA (il prompt e i tipi di documento restano in italiano)."""
        src = read_js("lato.js") + re.sub(r"const FORMATO = .*", "", read_js("ia.js").split("`;", 1)[1])
        found = [a or re.sub(r"\$\{[^}]*\}", "7", b) for a, b in re.findall(r'"([^"\n]*)"|`([^`\n]*)`', src)]
        kinds = {"richiesta del medico", "esempio di stile", "bozza corretta dal medico", "Word", "AbortError", "Content-Type", "Bearer 7", "dubbio manca", "Enter", "Escape", "PDF nella pagina"}
        self.assertEqual(missing(s for s in found if re.match(r"7? ?[A-ZÈa-z’]+[.…]?( |$|…)", s) and re.search(r"[a-zà-ù]{3} |^[A-ZÈ][a-zà-ù]{3}", s)
                                 and s not in kinds), [])

    def test_accesso(self):
        """Le frasi della pagina d'accesso e i motivi per cui il servizio dice no."""
        web = (ROOT / "web/accedi.js").read_text(encoding="utf-8") + (ROOT / "web/accesso.js").read_text(encoding="utf-8")
        found = [a or re.sub(r"\$\{[^}]*\}", "7", b) for a, b in re.findall(r'"([A-ZÈ][^"\n]{4,})"|`([A-ZÈ][^`\n]{4,})`', web)]
        servizio = (ROOT / "piattaforma/server.py").read_text(encoding="utf-8") + (ROOT / "piattaforma/archivio.py").read_text(encoding="utf-8")
        for funzione in ("accesso", "registrati", "licenza", "frena", "_tentativi"):
            corpo = re.search(rf"^def {funzione}\(.*?(?=^\S)", servizio, re.M | re.S)
            found += re.findall(r'Errore\("([^"]+)"', corpo.group()) if corpo else []
        self.assertGreater(len(found), 15)
        self.assertEqual(missing(s for s in found if s not in {"Bearer 7", "Content-Type", "Authorization"}), [])

    def test_app_desktop(self):
        """Ogni testo fisso passato ai controlli della finestra e' nel dizionario."""
        names = {"QLabel", "QPushButton", "QAction", "QCheckBox", "setText", "setToolTip", "setWindowTitle",
                 "setPlaceholderText", "addItem", "addMenu", "addAction", "make_button", "caption", "add_header",
                 "_field", "log", "information", "warning", "question", "critical", "showMessage", "ToggleRow", "NavItem",
                 "StatCard", "section_label", "__init__", "Passo", "pulsante", "male", "PasswordDialog", "cambiato"}
        import clin_gui
        found = [x for p in clin_gui.ClinMainWindow.PAGES for x in (p[0], p[2])]
        for f in ("clin_gui.py", "table_preview.py", "gui_ospedale.py"):
            for node in ast.walk(ast.parse((ROOT / f).read_text(encoding="utf-8"))):
                if isinstance(node, ast.Call):
                    fn = node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", "")
                    if fn in names:
                        for a in node.args:
                            if isinstance(a, ast.Constant) and isinstance(a.value, str):
                                found.append(a.value)
                            elif isinstance(a, ast.JoinedStr):
                                found.append("".join(v.value if isinstance(v, ast.Constant) else "7" for v in a.values))
        icons = re.compile(r"[a-z_-]+$|.*[{};]|.*\.(?:csv|txt)")     # nomi di icone e di ruoli, stili, file
        self.assertEqual(missing(s for s in found if not icons.match(s)), [])


if __name__ == "__main__":
    unittest.main()
