"""
Clin - sezione «Ospedale» dell'app desktop: personale, cartelle di esempio, adattamento, altri computer.

Quattro schede in ordine; il pulsante lime sta sempre e solo sul prossimo passo da fare. La logica e' in
clin_ospedale.py e clin_adatta.py, gli stessi usati da `clin ospedale`.
"""
from __future__ import annotations

from pathlib import Path
from typing import Callable, List, Optional

from PySide6.QtCore import QPoint, Qt, QThread, Signal
from PySide6.QtGui import QColor, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QFileDialog, QFrame, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMenu, QMessageBox,
    QProgressBar, QPushButton, QScrollArea, QStackedWidget, QTextEdit, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

import clin_adatta
import clin_impara
import clin_ospedale as osp
from clin_lingua import t
from ui_kit import (
    ACCENT, ACCENT_LINE, BTN_PRIMARY, BTN_SECONDARY, DANGER, FAINT, HAIRLINE, INK, MUTED, R_MD, SUCCESS, SUCCESS_SOFT, SURFACE_SUNK,
    CardDialog, Panel, Segmented, ToggleRow, caption, hairline, icon, make_button,
)

FASI = {"carica": "Carico il modello…", "legge": "Leggo le cartelle di esempio…", "impara": "Imparo dalle cartelle…",
        "controlla": "Controllo che il resto funzioni come prima…", "misura": "Misuro quanti dati vengono coperti…"}
# persone e codici sono cio' che si corregge di piu': due colori, gli altri tipi ne condividono un terzo
TINTE = {"Persona": "#dfeab2", "Medico o operatore": "#cfe0f7"}


class Lavoro(QThread):
    """Esegue una funzione lunga fuori dalla finestra: `funzione(avanza, annullato)`."""

    avanzamento = Signal(str, float)
    finito = Signal(object)
    errore = Signal(str)

    def __init__(self, funzione: Callable, parent=None):
        super().__init__(parent)
        self.funzione = funzione

    def run(self):
        try:
            self.finito.emit(self.funzione(self.avanzamento.emit, self.isInterruptionRequested))
        except InterruptedError:
            self.errore.emit("")
        except Exception as exc:
            self.errore.emit(str(exc) or type(exc).__name__)


class PersoneDialog(CardDialog):
    """Nomi letti da un file, o incollati: si controlla l'ordine e si aggiungono."""

    def __init__(self, parent, letto: Optional[dict] = None):
        super().__init__(parent, "Elenco del personale", "I nomi restano su questo computer", 620, "list")
        self.persone: List[list] = []
        self.stack = QStackedWidget()
        self.card_layout.addWidget(self.stack)

        incolla = QWidget()
        col = QVBoxLayout(incolla)
        col.setContentsMargins(0, 0, 0, 0)
        col.addWidget(caption("Una persona per riga, cognome e nome. Si può incollare direttamente da Excel.", MUTED, 12.5))
        self.txt = QTextEdit()
        self.txt.setAcceptRichText(False)
        self.txt.setPlaceholderText("Vittani Olmo\nSforni Rea")
        self.txt.setMinimumHeight(260)
        col.addWidget(self.txt)
        self.stack.addWidget(incolla)

        vista = QWidget()
        col = QVBoxLayout(vista)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(10)
        self.lbl = QLabel("")
        self.lbl.setStyleSheet(f"color: {INK}; font-size: 14px; font-weight: 600;")
        col.addWidget(self.lbl)
        self.lbl_ordine = caption("", MUTED, 12.5)
        col.addWidget(self.lbl_ordine)
        self.tree = _elenco(["Cognome", "Nome", "Ruolo"])
        col.addWidget(self.tree, 1)
        self.stack.setMinimumHeight(390)
        self.btn_scambia = make_button("Scambia cognome e nome", None, "secondary")
        self.btn_scambia.clicked.connect(lambda: self.mostra(osp.scambia(self.persone), 0, True))
        col.addWidget(self.btn_scambia, 0, Qt.AlignLeft)
        self.stack.addWidget(vista)

        annulla = make_button("Annulla", None, "secondary")
        annulla.clicked.connect(self.reject)
        self.btn = make_button("Continua", "check", "primary")
        self.btn.setDefault(True)
        self.btn.clicked.connect(self.avanti)
        _piede(self, annulla, self.btn)
        if letto:
            self.mostra(letto["persone"], letto["scartate"], letto["certo"])

    def mostra(self, persone: List[list], scartate: int, certo: bool):
        self.persone = persone
        self.stack.setCurrentIndex(1)
        self.btn.setText("Aggiungi")
        self.lbl.setText(f"{len(persone)} persone trovate")
        self.lbl_ordine.setText("Controllare che cognome e nome siano nella colonna giusta: ci sono entrambi gli ordini possibili." if not certo
                                else f"{scartate} righe senza un nome sono state saltate." if scartate else "Le prime righe:")
        self.tree.clear()
        for p in persone[:50]:
            QTreeWidgetItem(self.tree, p)

    def avanti(self):
        if self.stack.currentIndex() == 0:
            letto = osp.leggi_testo_elenco(self.txt.toPlainText())
            if letto["persone"]:
                self.mostra(letto["persone"], letto["scartate"], letto["certo"])
            return
        self.accept()


class ProfiloDialog(CardDialog):
    """Vedere e correggere personale, sedi e campi dei moduli."""

    def __init__(self, parent):
        super().__init__(parent, "Che cosa sa Clin di questo ospedale", "Le modifiche valgono subito", 640, "target")
        self.seg = Segmented([("Personale", None), ("Sedi", None), ("Campi dei moduli", None)])
        self.seg.changed.connect(lambda _: self.riempi())
        self.card_layout.addWidget(self.seg, 0, Qt.AlignLeft)
        self.lbl = caption("", MUTED, 12.5)
        self.card_layout.addWidget(self.lbl)
        riga = QHBoxLayout()
        riga.setSpacing(8)
        self.campo = QLineEdit()
        self.campo.textChanged.connect(lambda _: self.seg.current() == 0 and self.riempi())
        self.campo.returnPressed.connect(self.aggiungi)
        self.tipo = QComboBox()
        for nome in osp.TIPI:
            self.tipo.addItem(nome, nome)
        self.btn_add = make_button("Aggiungi", None, "secondary")
        self.btn_add.setAutoDefault(False)
        self.btn_add.clicked.connect(self.aggiungi)
        riga.addWidget(self.campo, 1)
        riga.addWidget(self.tipo)
        riga.addWidget(self.btn_add)
        self.card_layout.addLayout(riga)
        self.tree = _elenco(["", "", ""])
        self.tree.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.tree.setMinimumHeight(300)
        self.card_layout.addWidget(self.tree)
        togli = make_button("Togli i selezionati", "trash", "secondary")
        togli.setAutoDefault(False)
        togli.clicked.connect(self.togli)
        chiudi = make_button("Chiudi", None, "primary")
        chiudi.setAutoDefault(False)
        chiudi.clicked.connect(self.accept)
        _piede(self, togli, chiudi)
        self.riempi()

    def riempi(self):
        i, p = self.seg.current(), osp.leggi()
        self.tipo.setVisible(i == 2)
        self.btn_add.setVisible(i > 0)
        self.campo.setPlaceholderText(("Cerca un cognome", "Ospedale San Carlo", "Rif. int.")[i])
        self.lbl.setText(("Riconosciuti in ogni ordine, con l’iniziale o col solo cognome.",
                          "Nomi di ospedali, presìdi e sedi, come compaiono nelle cartelle.",
                          "Etichette dei moduli seguite sempre da un dato personale: Clin copre ciò che viene dopo.")[i])
        self.tree.setHeaderLabels((["Cognome", "Nome", "Ruolo"], ["Sede", "", ""], ["Etichetta", "Dato che segue", ""])[i])
        self.tree.clear()
        if i == 0:
            cerca = osp._piatto(self.campo.text().strip())
            trovate = [x for x in p["persone"] if cerca in osp._piatto(f"{x[0]} {x[1]}")]
            for x in trovate[:300]:
                self._voce(x, x)
        else:
            for x in p["sedi"] if i == 1 else p["campi"]:
                self._voce([x] if i == 1 else [x[0], t(x[1])], x)

    def _voce(self, testi: list, dato):
        QTreeWidgetItem(self.tree, testi).setData(0, Qt.UserRole, dato)

    def aggiungi(self):
        try:
            if self.seg.current() == 1:
                osp.aggiungi_sede(self.campo.text())
            elif self.seg.current() == 2:
                osp.aggiungi_campo(self.campo.text(), self.tipo.currentData())
            else:
                return
        except ValueError as exc:
            self.lbl.setText(t(str(exc)))
            return
        self.campo.clear()
        self.riempi()

    def togli(self):
        via = [x.data(0, Qt.UserRole) for x in self.tree.selectedItems()]
        chiave = ("persone", "sedi", "campi")[self.seg.current()]
        if via:
            osp.scrivi(**{chiave: [x for x in osp.leggi()[chiave] if x not in via]})
            self.riempi()


class TestoCartella(QTextEdit):
    """Testo della cartella: clic su un'evidenziazione, o selezione di altre parole."""

    toccato = Signal(int, int, QPoint)

    def mouseReleaseEvent(self, event):
        super().mouseReleaseEvent(event)
        c = self.textCursor()
        self.toccato.emit(c.selectionStart(), c.selectionEnd(), event.globalPosition().toPoint())


class ControlloDialog(CardDialog):
    """Una cartella alla volta: cio' che Clin coprirebbe e' evidenziato, una persona corregge e conferma."""

    def __init__(self, parent):
        super().__init__(parent, "Controllare le cartelle", "Cliccare un’evidenziazione per toglierla, selezionare del testo per aggiungerlo", 860, "eye")
        self.resize(900, 720)
        self.esempi = osp.esempi()
        self.quanti = len(self.esempi)
        riga = QHBoxLayout()
        self.lbl = QLabel("")
        self.lbl.setStyleSheet(f"color: {INK}; font-size: 13px; font-weight: 600;")
        self.lbl_aiuto = caption("", MUTED, 12.5)
        self.lbl_aiuto.setAlignment(Qt.AlignRight)
        riga.addWidget(self.lbl)
        riga.addWidget(self.lbl_aiuto, 1)
        self.card_layout.addLayout(riga)
        self.barra = QProgressBar()
        self.barra.setMaximum(self.quanti)
        self.card_layout.addWidget(self.barra)
        self.testo = TestoCartella()
        self.testo.setReadOnly(True)
        self.testo.setTextInteractionFlags(Qt.TextSelectableByMouse | Qt.TextSelectableByKeyboard)
        self.testo.setStyleSheet(f"QTextEdit {{ border: 1px solid {HAIRLINE}; border-radius: {R_MD}px; padding: 16px 18px; font-size: 13.5px; color: {INK}; }}")
        self.testo.toccato.connect(self.tocca)
        self.card_layout.addWidget(self.testo, 1)

        dopo = make_button("Continua più tardi", None, "ghost")
        dopo.clicked.connect(self.reject)
        self.btn_segna = make_button("Segna la selezione", None, "secondary", "Per chi usa la tastiera: selezionare con Maiuscole e frecce")
        self.btn_segna.clicked.connect(self.segna)
        self.btn_prima = make_button("Precedente", "chevron-left", "secondary")
        self.btn_prima.clicked.connect(lambda: self.vai(self.qui - 1))
        self.btn = make_button("È tutto giusto", "check", "primary")
        self.btn.clicked.connect(self.conferma)
        _piede(self, dopo, self.btn_segna, self.btn_prima, self.btn)
        self.vai(next((i for i in range(self.quanti) if not self.esempi[i]["verificato"]), 0))

    def vai(self, i: int):
        self.qui = i
        self.testo.setPlainText(self.esempi[i]["testo"])
        self.btn_prima.setEnabled(i > 0)
        self.evidenzia()

    def evidenzia(self):
        fatte = sum(e["verificato"] for e in self.esempi[:self.quanti])
        self.barra.setValue(fatte)
        self.lbl.setText(f"Cartella {self.qui + 1} di {self.quanti}")
        mancano = osp.MIN_VERIFICATI - fatte
        self.lbl_aiuto.setText(f"Ancora {mancano} per poter cominciare" if mancano > 0 else "Bastano già: ogni cartella in più rende Clin più preciso")
        out = []
        for s, f, tipo in self.esempi[self.qui]["dati"]:
            sel = QTextEdit.ExtraSelection()
            sel.cursor = QTextCursor(self.testo.document())
            sel.cursor.setPosition(s)
            sel.cursor.setPosition(f, QTextCursor.KeepAnchor)
            sel.format = QTextCharFormat()
            sel.format.setBackground(QColor(TINTE.get(tipo, "#fbe3c6")))
            sel.format.setForeground(QColor(INK))
            out.append(sel)
        self.testo.setExtraSelections(out)

    def segna(self):
        c = self.testo.textCursor()
        self.tocca(c.selectionStart(), c.selectionEnd(), self.btn_segna.mapToGlobal(QPoint(0, 0)))

    def tocca(self, a: int, b: int, dove: QPoint):
        e = self.esempi[self.qui]
        sotto = next((d for d in e["dati"] if d[0] <= a <= d[1] and b <= d[1]), None)
        if a == b and not sotto:
            return
        testo = e["testo"]
        if a != b:                                  # la selezione si allarga alle parole intere
            while a < b and not testo[a].isalnum(): a += 1
            while b > a and not testo[b - 1].isalnum(): b -= 1
            while a > 0 and testo[a - 1].isalnum() and testo[a].isalnum(): a -= 1
            while b < len(testo) and testo[b].isalnum() and testo[b - 1].isalnum(): b += 1
            if a == b:
                return
        menu = QMenu(self)
        valore = testo[sotto[0]:sotto[1]] if sotto else testo[a:b]
        menu.addAction(f"«{valore[:48]}»" + (f" · {t(sotto[2])}" if sotto else "")).setEnabled(False)
        menu.addSeparator()
        via = menu.addAction("Non è un dato personale") if sotto else None
        if sotto:
            menu.addSeparator()
        tipi = {menu.addAction(nome): nome for nome in osp.TIPI}
        scelto = menu.exec(dove)
        if scelto is None:
            return
        self.correggi(valore, tipi.get(scelto) if scelto is not via else None, (a, b) if not sotto or a != b else tuple(sotto[:2]))

    def correggi(self, valore: str, tipo: Optional[str], qui: tuple):
        """Vale per tutte le volte che lo stesso valore compare nella cartella."""
        import re
        e = self.esempi[self.qui]
        valore = e["testo"][qui[0]:qui[1]] if tipo else valore
        posti = {m.span() for m in re.finditer(r"(?<!\w)" + re.escape(valore) + r"(?!\w)", e["testo"])} | {qui}
        e["dati"] = [d for d in e["dati"] if not any(d[0] < b and a < d[1] for a, b in posti)]
        if tipo:
            e["dati"] += [[a, b, tipo] for a, b in posti]
        e["dati"].sort()
        self.evidenzia()

    def conferma(self):
        self.esempi[self.qui]["verificato"] = True
        osp.salva_esempi(self.esempi)
        resto = [i for i in range(self.quanti) if not self.esempi[i]["verificato"]]
        if not resto:
            self.accept()
            return
        self.vai(next((i for i in resto if i > self.qui), resto[0]))


class PasswordDialog(CardDialog):
    """Password del file con il profilo, o codice del cruscotto."""

    def __init__(self, parent, titolo: str, testo: str, azione: str, campi: int = 1, segreto: bool = True, controlla: Callable = lambda v: None):
        super().__init__(parent, titolo, "", 480, "shield")
        self.card_layout.addWidget(caption(testo, MUTED, 12.5))
        self.campi = []
        for i in range(campi):
            c = QLineEdit()
            c.setPlaceholderText(("Password, almeno 12 caratteri", "Ripetere la password")[i] if segreto else "https://")
            if segreto:
                c.setEchoMode(QLineEdit.Password)
            self.campi.append(c)
            self.card_layout.addWidget(c)
        self.male = caption("", DANGER, 12.5)
        self.male.setVisible(False)
        self.card_layout.addWidget(self.male)
        self.controlla = controlla
        annulla = make_button("Annulla", None, "secondary")
        annulla.clicked.connect(self.reject)
        ok = make_button(azione, "check", "primary")
        ok.setDefault(True)
        ok.clicked.connect(self.prova)
        _piede(self, annulla, ok)

    def prova(self):
        valori = [c.text() for c in self.campi]
        try:
            if len(set(valori)) > 1:
                raise ValueError("Le due password sono diverse.")
            self.controlla(valori[0])
        except (ValueError, OSError) as exc:
            self.male.setText(str(exc))
            self.male.setVisible(True)
            self.adjustSize()
            return
        self.accept()


def _elenco(colonne: List[str]) -> QTreeWidget:
    tree = QTreeWidget()
    tree.setHeaderLabels(colonne)
    tree.setRootIsDecorated(False)
    tree.header().setStretchLastSection(False)
    for i in range(len(colonne)):
        tree.header().setSectionResizeMode(i, QHeaderView.Stretch)
    return tree


def _piede(finestra: CardDialog, sinistra: QPushButton, *destra: QPushButton) -> None:
    finestra.card_layout.addWidget(hairline())
    riga = QHBoxLayout()
    riga.setSpacing(8)
    riga.addWidget(sinistra)
    riga.addStretch()
    for b in destra:
        riga.addWidget(b)
    finestra.card_layout.addLayout(riga)


class Passo(Panel):
    """Scheda numerata: titolo, spiegazione, stato e pulsanti."""

    def __init__(self, numero: int, titolo: str, testo: str):
        super().__init__(18, 10)
        self.numero = numero
        riga = QHBoxLayout()
        riga.setSpacing(14)
        self.segno = QLabel("")
        self.segno.setFixedSize(34, 34)
        self.segno.setAlignment(Qt.AlignCenter)
        testi = QVBoxLayout()
        testi.setSpacing(2)
        nome = QLabel(titolo)
        nome.setStyleSheet(f"color: {INK}; font-size: 14.5px; font-weight: 600; letter-spacing: -0.2px;")
        self.lbl_testo = caption(testo, MUTED, 12.5)
        self.lbl_stato = QLabel("")
        self.lbl_stato.setWordWrap(True)
        self.lbl_stato.setStyleSheet(f"color: {INK}; font-size: 13px; font-weight: 500;")
        for w in (nome, self.lbl_testo, self.lbl_stato):
            testi.addWidget(w)
        self.pulsanti = QHBoxLayout()
        self.pulsanti.setSpacing(8)
        riga.addWidget(self.segno, 0, Qt.AlignTop)
        riga.addLayout(testi, 1)
        riga.addLayout(self.pulsanti)
        self.body.addLayout(riga)

    def pulsante(self, testo: str, disegno: Optional[str], fai: Callable, tipo: str = "secondary") -> QPushButton:
        b = make_button(testo, disegno, tipo)
        b.clicked.connect(lambda _=False: fai())
        self.pulsanti.addWidget(b, 0, Qt.AlignVCenter)
        return b

    def mostra(self, fatto: bool, adesso: bool, stato: str, principale: QPushButton):
        fondo, colore = (SUCCESS_SOFT, SUCCESS) if fatto else (ACCENT, INK) if adesso else (SURFACE_SUNK, MUTED)
        self.segno.setStyleSheet(f"background-color: {fondo}; color: {colore}; border-radius: 17px; font-size: 14px; font-weight: 600;")
        if fatto:
            self.segno.setPixmap(icon("check", SUCCESS, 17, 2.2).pixmap(17, 17))
        else:
            self.segno.setText(str(self.numero))
        self.lbl_stato.setText(stato)
        self.lbl_stato.setVisible(bool(stato))
        principale.setStyleSheet(BTN_PRIMARY if adesso else BTN_SECONDARY)


class HospitalPage(QWidget):
    changed = Signal()

    def __init__(self, log: Callable[[str, str], None]):
        super().__init__()
        self.log = log
        self.lavoro: Optional[Lavoro] = None
        self._rete: Optional[Lavoro] = None
        fuori = QVBoxLayout(self)
        fuori.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        dentro = QWidget()
        dentro.setObjectName("transparent")
        col = QVBoxLayout(dentro)
        col.setContentsMargins(0, 0, 6, 0)
        col.setSpacing(12)
        scroll.setWidget(dentro)
        fuori.addWidget(scroll)

        col.addWidget(caption("Nomi, cartelle e modello adattato restano su questo computer: non vengono mai mandati a Clin o ad altri.", MUTED, 12.5))

        self.p1 = Passo(1, "Elenco del personale", "L’esportazione dell’ufficio personale, in Excel o CSV: cognome, nome e, se c’è, ruolo.")
        self.b_vedi = self.p1.pulsante("Vedi e correggi", None, self.vedi)
        self.b_incolla = self.p1.pulsante("Incolla", None, lambda: self.persone(None))
        self.b_elenco = self.p1.pulsante("Carica elenco", "file-plus", self.carica)

        self.p2 = Passo(2, "Cartelle di esempio", "Una cartella con documenti tipici di questo ospedale. Clin ne sceglie 30, una persona ne controlla almeno 10: più sono, meglio impara.")
        self.b_altre = self.p2.pulsante("Cambia", None, self.scegli)
        self.b_cartelle = self.p2.pulsante("Scegli la cartella", "folder", self.cartelle)

        self.p3 = Passo(3, "Adattamento", "Clin impara da quelle cartelle e misura il miglioramento su cartelle che non ha usato per imparare. Dura qualche minuto, di più sui computer lenti: si può continuare a lavorare.")
        self.b_adatta = self.p3.pulsante("Avvia", "play", self.adatta)
        self.misure = QWidget()
        self.misure.setObjectName("transparent")
        righe = QVBoxLayout(self.misure)
        righe.setContentsMargins(48, 4, 0, 0)
        righe.setSpacing(8)
        self.barre = []
        for nome, colore in (("Clin appena installato", FAINT), ("Adesso, su questo ospedale", ACCENT_LINE)):
            r = QHBoxLayout()
            lbl = QLabel(nome)
            lbl.setFixedWidth(190)
            lbl.setStyleSheet(f"color: {MUTED}; font-size: 12.5px;")
            barra = QProgressBar()
            barra.setMaximum(1000)
            barra.setStyleSheet(f"QProgressBar {{ min-height: 8px; max-height: 8px; border-radius: 4px; background-color: {SURFACE_SUNK}; }}"
                                f"QProgressBar::chunk {{ background-color: {colore}; border-radius: 4px; }}")
            valore = QLabel("")
            valore.setFixedWidth(52)
            valore.setAlignment(Qt.AlignRight)
            valore.setStyleSheet(f"color: {INK}; font-size: 13px; font-weight: 600;")
            for w in (lbl, barra, valore):
                r.addWidget(w, int(w is barra))
            righe.addLayout(r)
            self.barre.append((barra, valore))
        self.lbl_misura = caption("", MUTED, 12)
        righe.addWidget(self.lbl_misura)
        self.sw = ToggleRow("Usa CLINER adattato", True, "Spento, Clin torna al modello di partenza.")
        self.sw.toggled.connect(self.alterna)
        righe.addWidget(self.sw)
        self.p3.body.addWidget(self.misure)

        self.p4 = Passo(4, "Altri computer", "Un solo file, protetto da password, porta tutto questo su ogni computer dell’ospedale.")
        self.b_cruscotto = self.p4.pulsante("Collega al cruscotto", None, self.cruscotto)
        self.b_installa = self.p4.pulsante("Installa un profilo", None, self.installa)
        self.b_salva = self.p4.pulsante("Salva il profilo", "download", self.salva)

        self.p5 = Passo(5, "Migliora con l’uso", "Quando una persona copre a mano un dato sfuggito, Clin impara la voce del modulo che lo precede e propone i nomi che tornano spesso. "
                        "Da solo può coprire di più, mai di meno.")
        self.b_impara = self.p5.pulsante("Controlla e adatta", None, self.prepara)
        self.sw_impara = ToggleRow("Impara dalle correzioni", False, "I documenti corretti restano su questo computer al massimo 90 giorni. Spegnendo si cancellano.")
        self.sw_impara.toggled.connect(self.impara)
        self.proposte = QVBoxLayout()
        self.proposte.setContentsMargins(48, 0, 0, 0)
        self.proposte.setSpacing(6)
        dentro_p5 = QHBoxLayout()
        dentro_p5.setContentsMargins(48, 0, 0, 0)
        dentro_p5.addWidget(self.sw_impara)
        self.p5.body.addLayout(dentro_p5)
        self.p5.body.addLayout(self.proposte)

        # avanzamento di lettura, scaricamento e adattamento: sotto la scheda a cui appartiene
        self.avanza = QWidget()
        self.avanza.setObjectName("transparent")
        r = QHBoxLayout(self.avanza)
        r.setContentsMargins(48, 0, 0, 0)
        r.setSpacing(12)
        self.lbl_fase = QLabel("")
        self.lbl_fase.setMinimumWidth(250)
        self.lbl_fase.setStyleSheet(f"color: {MUTED}; font-size: 12.5px;")
        self.barra = QProgressBar()
        self.barra.setMaximum(1000)
        ferma = make_button("Interrompi", "stop", "secondary")
        ferma.clicked.connect(lambda: self.lavoro and self.lavoro.requestInterruption())
        self.b_ferma = ferma
        r.addWidget(self.lbl_fase)
        r.addWidget(self.barra, 1)
        r.addWidget(ferma)
        self.avanza.setVisible(False)

        for p in (self.p1, self.p2, self.p3, self.p4, self.p5):
            col.addWidget(p)
        self.b_svuota = make_button("Cancella tutto da questo computer", "trash", "ghost")
        self.b_svuota.clicked.connect(self.svuota)
        col.addWidget(self.b_svuota, 0, Qt.AlignLeft)
        col.addStretch()
        self.aggiorna()

    # ---------------- stato ----------------
    def aggiorna(self):
        try:
            p, es, modello = osp.leggi(), osp.esempi(), osp.modello_adattato()
        except Exception as exc:                    # per esempio archivio cifrato e chiave mancante
            self.p1.mostra(False, False, f"Profilo non leggibile: {exc}", self.b_elenco)
            return
        m, verificati = p["misura"], sum(e["verificato"] for e in es)
        manca, occupato = clin_adatta.pronto(), self.lavoro is not None
        fatti = [bool(p["persone"]), bool(modello and not es) or verificati >= osp.MIN_VERIFICATI, bool(m) and not es]
        qui = fatti.index(False) if False in fatti else 3

        voci = [uno if len(p[k]) == 1 else f"{len(p[k])} {molti}" if p[k] else "" for k, uno, molti in
                (("persone", "1 persona", "persone"), ("sedi", "1 sede", "sedi"), ("campi", "1 campo dei moduli", "campi dei moduli"))]
        self.p1.mostra(fatti[0], qui == 0, " · ".join(t(v) for v in voci if v), self.b_elenco)
        self.b_elenco.setText("Carica elenco" if not p["persone"] else "Aggiungi elenco")

        self.b_altre.setVisible(bool(es))
        self.b_cartelle.setText("Controlla" if es else "Scegli la cartella")
        self.p2.mostra(fatti[1], qui == 1 or (bool(es) and not fatti[1]), f"{verificati} cartelle controllate su {len(es)}" if es
                       else "Imparate e poi cancellate da qui. Con cartelle nuove si può ripetere." if fatti[1] else "", self.b_cartelle)

        pacchetto = bool(manca) and fatti[1] and bool(es)
        self.b_adatta.setText("Scarica il pacchetto" if pacchetto and "CLINER" not in manca else "Avvia")
        self.b_adatta.setEnabled(bool(es) and fatti[1] and not occupato and "CLINER" not in manca)
        self.p3.mostra(fatti[2], qui == 2, manca if pacchetto else ("" if not m else "" if m["tenuto"] else "Il modello adattato non era migliore: resta quello di partenza, con elenco e campi."), self.b_adatta)
        self.misure.setVisible(bool(m))
        if m:
            for (barra, valore), x in zip(self.barre, (m["iniziale"], m["dopo"])):
                q = x["coperti"] / max(1, x["dati"])
                barra.setValue(round(1000 * q))
                valore.setText(f"{100 * q:.1f}%".replace(".", ","))
            righe = [t(f"Dati coperti su {m['dopo']['cartelle']} cartelle mai usate per imparare")]
            if "pulite" in m["iniziale"] and "pulite" in m["dopo"]:     # le misure fatte prima della 2.8 non lo contavano
                righe.append(t(f"Cartelle senza nemmeno un dato sfuggito: {m['iniziale']['pulite']} prima, {m['dopo']['pulite']} dopo"))
            self.lbl_misura.setText("\n".join(righe))
            self.sw.setVisible(bool(modello))
            self.sw.set_checked(modello == "attivo", emit=False)

        self.p4.mostra(False, qui == 3, "Collegato al cruscotto: riceve solo numeri, mai nomi né testi." if p["cruscotto"] else "", self.b_salva)
        self.b_salva.setEnabled(osp.attivo() or bool(modello))
        self.b_cruscotto.setText("Scollega dal cruscotto" if p["cruscotto"] else "Collega al cruscotto")
        self.b_vedi.setVisible(osp.attivo())
        self.b_svuota.setVisible(osp.attivo() or bool(es) or bool(modello))
        for b in (self.b_elenco, self.b_incolla, self.b_vedi, self.b_altre, self.b_cartelle, self.b_installa, self.b_svuota):
            b.setEnabled(not occupato)
        self.mostra_correzioni(occupato)

    def mostra_correzioni(self, occupato: bool):
        s, n = clin_impara.stato(), len(clin_impara.corretti())
        self.sw_impara.set_checked(s["attivo"], emit=False)
        righe = []
        if s["imparati"]:
            righe.append(t("1 campo imparato da solo") if s["imparati"] == 1 else t(f"{s['imparati']} campi imparati da soli"))
        if s["attivo"]:
            righe.append(t(f"{n} documenti corretti da parte, ne servono {osp.MIN_VERIFICATI} per adattare di nuovo CLINER"))
        self.p5.mostra(s["attivo"], False, " · ".join(righe), self.b_impara)
        self.b_impara.setVisible(clin_impara.pronto())
        self.b_impara.setEnabled(not occupato)
        while self.proposte.count():
            w = self.proposte.takeAt(0).widget()
            w.hide()
            w.deleteLater()
        for parola in s["proposte"]:
            w = QWidget()
            w.setObjectName("transparent")
            r = QHBoxLayout(w)
            r.setContentsMargins(0, 0, 0, 0)
            r.setSpacing(8)
            nome = QLabel(parola)
            nome.setStyleSheet(f"color: {INK}; font-size: 13px; font-weight: 600;")
            r.addWidget(nome)
            r.addWidget(caption(f"coperto a mano in {clin_impara.PAROLE} documenti: chi è?", MUTED, 12.5), 1)
            for testo, come in (("Personale", "personale"), ("Sede", "sede"), ("Ignora", None)):
                b = make_button(testo, None, "ghost" if come is None else "secondary")
                b.clicked.connect(lambda _=False, p=parola, c=come: self.rispondi(p, c))
                r.addWidget(b)
            self.proposte.addWidget(w)

    def showEvent(self, e):      # le correzioni si fanno nelle altre sezioni
        super().showEvent(e)
        if self.lavoro is None:
            self.aggiorna()

    def impara(self, si: bool):
        clin_impara.accendi(si)
        self.cambiato()

    def rispondi(self, parola: str, come: Optional[str]):
        try:
            clin_impara.rispondi(parola, come)
        except ValueError as exc:
            self.male(str(exc))
        self.cambiato()

    def prepara(self):
        def dopo(n):
            self.cambiato(f"{n} documenti corretti pronti da controllare.")
            self.cartelle()
        self.avvia(self.p5, clin_impara.prepara, dopo)

    def cambiato(self, messaggio: str = ""):
        if messaggio:
            self.log(messaggio, "ok")
        self.aggiorna()
        self.changed.emit()
        if osp.leggi()["cruscotto"] and self._rete is None:      # in disparte: la rete non ferma la finestra
            self._rete = Lavoro(lambda a, n: osp.aggiorna_cruscotto(), self)
            self._rete.finished.connect(lambda: setattr(self, "_rete", None))
            self._rete.start()

    def male(self, testo: str):
        QMessageBox.warning(self, "Clin", testo)

    def avvia(self, passo: Passo, funzione: Callable, dopo: Callable, interrompibile: bool = True):
        passo.body.addWidget(self.avanza)
        self.lbl_fase.setText("Un momento…")
        self.barra.setMaximum(0)
        self.b_ferma.setVisible(interrompibile)
        self.avanza.setVisible(True)
        self.lavoro = Lavoro(funzione, self)
        self.lavoro.avanzamento.connect(self._avanzato)
        self.lavoro.finito.connect(lambda r: self._finito(lambda: dopo(r)))
        self.lavoro.errore.connect(lambda e: self._finito(lambda: e and self.male(e)))
        self.lavoro.start()
        self.aggiorna()

    def _avanzato(self, fase: str, quota: float):
        self.lbl_fase.setText(FASI.get(fase, fase))
        self.barra.setMaximum(1000 if quota else 0)
        self.barra.setValue(round(1000 * quota))

    def _finito(self, poi: Callable):
        self.lavoro.wait()
        self.lavoro = None
        self.avanza.setVisible(False)
        self.aggiorna()
        poi()

    def ferma(self):
        """Alla chiusura della finestra: niente processi lasciati a meta'."""
        for w in (self.lavoro, self._rete):
            if w:
                w.requestInterruption()
                w.wait(15000)

    # ---------------- azioni ----------------
    def carica(self):
        f, _ = QFileDialog.getOpenFileName(self, "Elenco del personale", "", "Excel, CSV, testo (*.xlsx *.xlsm *.csv *.tsv *.txt)")
        if not f:
            return
        try:
            letto = osp.leggi_file_elenco(Path(f))
        except Exception as exc:
            self.male(f"File non leggibile: {exc}")
            return
        if letto["persone"]:
            self.persone(letto)
        else:
            self.male("Nessun nome trovato: serve una colonna «Cognome» e una «Nome», oppure una «Cognome e nome».")

    def persone(self, letto: Optional[dict]):
        d = PersoneDialog(self, letto)
        if d.exec():
            nuove = osp.aggiungi_persone(d.persone)
            self.cambiato(f"Personale: {nuove} persone aggiunte.")

    def vedi(self):
        ProfiloDialog(self).exec()
        self.cambiato()

    def cartelle(self):
        if not osp.esempi():
            self.scegli()
        elif ControlloDialog(self).exec() or True:
            self.cambiato()

    def scegli(self):
        d = QFileDialog.getExistingDirectory(self, "Cartella con i documenti di esempio")
        if not d:
            return

        def leggi(avanza, annullato):
            def passo(fatto, tutti):
                if annullato():
                    raise InterruptedError
                avanza("legge", fatto / max(1, tutti))
            return osp.raccogli_esempi(Path(d), passo)

        def dopo(r):
            if not r["letti"]:
                self.male("In questa cartella non ci sono documenti leggibili (PDF, Word, testo, foto).")
                return
            self.cambiato(f"{r['letti']} cartelle di esempio lette.")
            self.cartelle()
        self.avvia(self.p2, leggi, dopo)

    def adatta(self):
        if clin_adatta.pronto():
            self.avvia(self.p3, lambda avanza, annullato: clin_adatta.prepara(lambda riga: avanza(riga, 0)), lambda _: self.cambiato("Pacchetto per l’adattamento pronto."), False)
            return

        def dopo(esito):
            self.cambiato("Adattamento finito.")
        self.avvia(self.p3, osp.adatta, dopo)

    def alterna(self, si: bool):
        osp.usa_modello(si)
        self.cambiato()

    def salva(self):
        f, _ = QFileDialog.getSaveFileName(self, "Salva il profilo", "ospedale.clin", "Clin (*.clin)")
        if f and PasswordDialog(self, "Password del profilo", "Il file contiene i nomi del personale: senza questa password non si apre. Comunicarla a parte, mai insieme al file.",
                                "Salva", 2, controlla=lambda v: osp.esporta(Path(f), v)).exec():
            self.log("Profilo salvato.", "ok")

    def installa(self):
        f, _ = QFileDialog.getOpenFileName(self, "Installa un profilo", "", "Clin (*.clin)")
        if f and PasswordDialog(self, "Installa un profilo", "Prende il posto di ciò che Clin sa adesso di questo ospedale.", "Installa", controlla=lambda v: osp.installa(Path(f), v)).exec():
            self.cambiato("Profilo installato.")

    def cruscotto(self):
        if osp.leggi()["cruscotto"]:
            osp.scollega()
            self.aggiorna()
        elif PasswordDialog(self, "Collega al cruscotto", "Incollare il codice creato nel cruscotto, alla voce «Personalizzazione». Arrivano solo conteggi: quante persone, quante cartelle, quanti dati coperti.",
                            "Collega", segreto=False, controlla=osp.collega).exec():
            self.cambiato("Computer collegato al cruscotto.")

    def svuota(self):
        if QMessageBox.question(self, "Clin", "Cancellare da questo computer elenco del personale, sedi, campi, cartelle di esempio e modello adattato? Non si può annullare.") == QMessageBox.Yes:
            osp.svuota()
            self.cambiato("Profilo dell’ospedale cancellato.")
