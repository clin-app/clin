"""
Lingua dell'applicazione desktop: italiano, inglese, francese, tedesco.

I testi restano scritti in italiano nel codice; `install` fa passare dal dizionario (lingue.json, lo stesso
dell'app web e dell'estensione) quelli che arrivano ai controlli di Qt. Un testo assente dal dizionario,
come il nome di un file o una riga di un documento, resta com'e'.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Dict, List, Tuple

LANGS = {"it": "Italiano", "en": "English", "fr": "Français", "de": "Deutsch"}
_TEXTS: Dict[str, str] = {}
_PATTERNS: List[Tuple[re.Pattern, str]] = []


def load(lang: str) -> None:
    """Prepara le traduzioni; con l'italiano (o una lingua sconosciuta) `t` restituisce il testo com'e'."""
    _TEXTS.clear()
    _PATTERNS.clear()
    if lang not in LANGS or lang == "it":
        return
    data = json.loads((Path(__file__).resolve().parent / "lingue.json").read_text(encoding="utf-8"))
    i = list(LANGS).index(lang) - 1
    _TEXTS.update({k: v[i] for k, v in data.items()})
    _PATTERNS.extend((re.compile("(.+?)".join(map(re.escape, k.split("{}"))), re.S), v)
                     for k, v in sorted(_TEXTS.items(), key=lambda kv: -len(kv[0])) if "{}" in k)


def t(text: str) -> str:
    if not _TEXTS or not text:
        return text
    key = " ".join(text.split())
    if key in _TEXTS:
        return _TEXTS[key]
    for rx, out in _PATTERNS:
        m = rx.fullmatch(key)
        if m:
            parts = out.split("{}")
            return parts[0] + "".join(t(g) + p for g, p in zip(m.groups(), parts[1:]))
    return text


def system_lang() -> str:
    from PySide6.QtCore import QLocale
    code = QLocale().name()[:2].lower()      # QLocale.system().name() su macOS puo' rispondere «C»
    return code if code in LANGS else "en"


_wrapped = False


def install(lang: str) -> None:
    """Da chiamare prima di creare le finestre."""
    global _wrapped
    load(lang)
    if _wrapped or not _TEXTS:
        return
    _wrapped = True
    from PySide6.QtGui import QAction
    from PySide6.QtWidgets import (
        QCheckBox, QComboBox, QFileDialog, QLabel, QLineEdit, QMenu, QMenuBar, QMessageBox, QPushButton, QStatusBar, QTextEdit,
        QTreeWidget, QWidget,
    )

    def wrap(cls, *names):
        for name in names:
            old = getattr(cls, name)

            def new(*args, _old=old, **kw):
                return _old(*[t(a) if isinstance(a, str) else
                              [t(x) if isinstance(x, str) else x for x in a] if isinstance(a, list) else a
                              for a in args], **kw)
            setattr(cls, name, new)
    wrap(QLabel, "__init__", "setText")
    wrap(QPushButton, "__init__", "setText")
    wrap(QAction, "__init__", "setText")
    wrap(QWidget, "setToolTip", "setWindowTitle")
    wrap(QLineEdit, "setPlaceholderText")
    wrap(QTextEdit, "setPlaceholderText")
    wrap(QTreeWidget, "setHeaderLabels")
    wrap(QCheckBox, "__init__")
    wrap(QMenu, "addAction", "addMenu")
    wrap(QMenuBar, "addMenu")
    wrap(QComboBox, "addItem")
    wrap(QStatusBar, "showMessage")
    for cls, names in ((QMessageBox, ("information", "warning", "question", "critical")),
                       (QFileDialog, ("getExistingDirectory", "getOpenFileNames", "getSaveFileName"))):
        for name in names:
            old = getattr(cls, name)
            setattr(cls, name, staticmethod(lambda *a, _old=old, **kw: _old(
                *[t(x) if isinstance(x, str) else x for x in a], **kw)))
