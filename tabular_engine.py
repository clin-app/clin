"""
Clin - Motore di anonimizzazione per fogli di calcolo (CSV, TSV, XLSX).

Condivide con il motore PDF il riconoscimento dei dati sensibili
(`anonymize_engine.find_matches`) e vi aggiunge il controllo tipico dei dati
tabellari: una regola per colonna, la scelta delle righe da trattare e la
possibilita' di forzare singole celle.

Modalita' disponibili per colonna o cella:
  * `auto`   rileva e oscura solo le porzioni sensibili (comportamento PDF)
  * `all`    oscura l'intero contenuto della cella
  * `pseudo` sostituisce il valore con uno pseudonimo stabile (PZ-0001)
  * `keep`   lascia la cella intatta

Gli pseudonimi sono coerenti all'interno dello stesso file: lo stesso valore
riceve sempre lo stesso codice, cosi' le analisi statistiche restano possibili
senza esporre l'identita'.
"""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence, Set, Tuple

import clin_llm
from anonymize_engine import (
    CATEGORY_LEVELS, FileResult, excluded_categories, find_matches, protected_spans, subtract_protected,
)

__all__ = [
    "MODE_AUTO", "MODE_ALL", "MODE_PSEUDO", "MODE_KEEP", "MODE_LABELS",
    "CSV_SUFFIXES", "EXCEL_SUFFIXES", "TABLE_SUFFIXES",
    "Sheet", "TableDoc", "TableSettings", "CellPlan",
    "is_table_file", "load_table", "plan_sheet", "anonymize_table",
]

MODE_AUTO = "auto"
MODE_ALL = "all"
MODE_PSEUDO = "pseudo"
MODE_KEEP = "keep"

MODE_LABELS: Dict[str, str] = {
    MODE_AUTO: "Automatico",
    MODE_ALL: "Oscura tutto",
    MODE_PSEUDO: "Pseudonimo",
    MODE_KEEP: "Non toccare",
}

CSV_SUFFIXES = {".csv", ".tsv", ".txt"}
EXCEL_SUFFIXES = {".xlsx", ".xlsm"}
TABLE_SUFFIXES = CSV_SUFFIXES | EXCEL_SUFFIXES

DEFAULT_MASK = "███"          # ███
_ENCODINGS = ("utf-8-sig", "utf-8", "cp1252", "latin-1")


def is_table_file(path: Path) -> bool:
    p = Path(path)
    suffix = p.suffix.lower()
    if suffix in (EXCEL_SUFFIXES | {".csv", ".tsv"}):
        return True
    if suffix != ".txt" or not p.is_file():
        return False
    # un .txt e' una tabella solo se ha righe delimitate coerenti (es. esportazione TSV/CSV)
    # e non un referto in prosa (altrimenti la prima riga verrebbe lasciata in chiaro come intestazione)
    try:
        sample = p.read_bytes()[:8192].decode("utf-8", errors="ignore")
        lines = [ln for ln in sample.splitlines() if ln.strip()][:10]
        if len(lines) < 2:
            return False
        for sep in ("\t", ";"):
            counts = [ln.count(sep) for ln in lines]
            if counts[0] >= 1 and min(counts) == max(counts):
                first = [c.strip() for c in lines[0].split(sep)]
                if any(header_category(h) for h in first) or all(len(h) <= 40 and ":" not in h for h in first):
                    return True
    except OSError:
        return False
    return False


# --------------------------------------------------------------------------
# Strutture dati
# --------------------------------------------------------------------------
@dataclass
class Sheet:
    """Un foglio: intestazione opzionale piu' righe di valori testuali."""
    name: str
    rows: List[List[str]] = field(default_factory=list)
    truncated: bool = False       # vero se la lettura si e' fermata a max_rows
    total_rows: int = 0

    @property
    def column_count(self) -> int:
        return max((len(r) for r in self.rows), default=0)

    def header(self, has_header: bool = True) -> List[str]:
        if has_header and self.rows:
            return [str(v) for v in self.rows[0]]
        return [f"Colonna {i + 1}" for i in range(self.column_count)]


@dataclass
class TableDoc:
    path: Path
    kind: str                      # "csv" oppure "excel"
    sheets: List[Sheet] = field(default_factory=list)
    delimiter: str = ","
    encoding: str = "utf-8"

    def sheet(self, name: str) -> Optional[Sheet]:
        for s in self.sheets:
            if s.name == name:
                return s
        return self.sheets[0] if self.sheets else None


@dataclass
class TableSettings:
    """Configurazione dell'anonimizzazione tabellare."""
    level: int = 10
    explicit: List[str] = field(default_factory=list)
    whitelist: List[str] = field(default_factory=list)
    keep_labels: bool = False
    has_header: bool = True
    mask: str = DEFAULT_MASK
    default_mode: str = MODE_AUTO
    # per nome foglio
    column_modes: Dict[str, Dict[int, str]] = field(default_factory=dict)
    cell_modes: Dict[str, Dict[Tuple[int, int], str]] = field(default_factory=dict)
    row_selection: Dict[str, Optional[Set[int]]] = field(default_factory=dict)
    # registro pseudonimi condiviso tra file (None: uno nuovo per file)
    pseudonyms: Optional["_PseudonymBook"] = None
    # registro dei segnaposto (clin_text._Registry): se presente, i dati nelle note e nelle
    # colonne oscurate diventano [PERSONA_1], [CONTATTO_1]... ripristinabili, invece di ███
    registry: Optional[object] = None
    # giorni di cui spostare le date (clin_settings.date_shift); None: le date vengono oscurate
    date_shift: Optional[int] = None

    # ---- accessi comodi -------------------------------------------------
    def column_mode(self, sheet: str, col: int) -> str:
        return self.column_modes.get(sheet, {}).get(col, self.default_mode)

    def set_column_mode(self, sheet: str, col: int, mode: str) -> None:
        self.column_modes.setdefault(sheet, {})[col] = mode

    def cell_mode(self, sheet: str, row: int, col: int) -> Optional[str]:
        return self.cell_modes.get(sheet, {}).get((row, col))

    def set_cell_mode(self, sheet: str, row: int, col: int, mode: Optional[str]) -> None:
        table = self.cell_modes.setdefault(sheet, {})
        if mode is None:
            table.pop((row, col), None)
        else:
            table[(row, col)] = mode

    def rows_for(self, sheet: str) -> Optional[Set[int]]:
        return self.row_selection.get(sheet)

    def set_rows(self, sheet: str, rows: Optional[Set[int]]) -> None:
        self.row_selection[sheet] = rows

    def reset_sheet(self, sheet: str) -> None:
        self.column_modes.pop(sheet, None)
        self.cell_modes.pop(sheet, None)
        self.row_selection.pop(sheet, None)


@dataclass
class CellPlan:
    """Cosa accadra' ad una cella."""
    new_value: str
    category: str
    mode: str

    @property
    def changed(self) -> bool:
        return True


# --------------------------------------------------------------------------
# Lettura
# --------------------------------------------------------------------------
def _read_text(path: Path) -> Tuple[str, str]:
    """Legge un file di testo provando le codifiche piu' comuni."""
    raw = path.read_bytes()
    for enc in _ENCODINGS:
        try:
            return raw.decode(enc), enc
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace"), "utf-8"


def _sniff_delimiter(sample: str, suffix: str) -> str:
    if suffix == ".tsv":
        return "\t"
    try:
        return csv.Sniffer().sniff(sample, delimiters=",;\t|").delimiter
    except csv.Error:
        counts = {d: sample.count(d) for d in (";", ",", "\t", "|")}
        best = max(counts, key=counts.get)
        return best if counts[best] else ","


def load_table(path: Path, max_rows: Optional[int] = None) -> TableDoc:
    """
    Carica un CSV/TSV o una cartella di lavoro Excel.

    `max_rows` limita le righe lette (utile per l'anteprima); l'anonimizzazione
    finale rilegge sempre il file per intero.
    """
    path = Path(path)
    suffix = path.suffix.lower()

    if suffix in EXCEL_SUFFIXES:
        return _load_excel(path, max_rows)
    if suffix in CSV_SUFFIXES:
        return _load_csv(path, max_rows)
    raise ValueError(f"Formato non supportato: {suffix}")


def _load_csv(path: Path, max_rows: Optional[int]) -> TableDoc:
    text, encoding = _read_text(path)
    delimiter = _sniff_delimiter(text[:8192], path.suffix.lower())
    rows: List[List[str]] = []
    total = 0
    reader = csv.reader(text.splitlines(), delimiter=delimiter)
    for row in reader:
        total += 1
        if max_rows is None or len(rows) < max_rows:
            rows.append([("" if v is None else str(v)) for v in row])
    sheet = Sheet(name=path.stem, rows=rows,
                  truncated=max_rows is not None and total > len(rows), total_rows=total)
    return TableDoc(path=path, kind="csv", sheets=[sheet],
                    delimiter=delimiter, encoding=encoding)


def _load_excel(path: Path, max_rows: Optional[int]) -> TableDoc:
    try:
        from openpyxl import load_workbook
    except ImportError as exc:  # pragma: no cover - dipende dall'ambiente
        raise RuntimeError(
            "Il supporto Excel richiede openpyxl: installalo con "
            "'python3 -m pip install openpyxl'."
        ) from exc

    wb = load_workbook(str(path), data_only=True, read_only=True)
    sheets: List[Sheet] = []
    try:
        for ws in wb.worksheets:
            rows: List[List[str]] = []
            total = 0
            for values in ws.iter_rows(values_only=True):
                total += 1
                if max_rows is None or len(rows) < max_rows:
                    rows.append([_cell_to_text(v) for v in values])
            sheets.append(Sheet(
                name=ws.title, rows=rows,
                truncated=max_rows is not None and total > len(rows), total_rows=total,
            ))
    finally:
        wb.close()
    return TableDoc(path=path, kind="excel", sheets=sheets)


def _cell_to_text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


# --------------------------------------------------------------------------
# Pianificazione (anteprima)
# --------------------------------------------------------------------------
def birth_key(value, back_days: int = 0) -> Optional[str]:
    """Data di nascita come AAAA-MM-GG (da una data di Excel, «13/08/1977», «1977-08-13», «nata il 13.8.1977»);
    `back_days`: giorni da togliere (data gia' spostata nel testo di una copia). None se non e' una data vera."""
    from datetime import date, timedelta
    d = None
    if hasattr(value, "year") and hasattr(value, "month"):
        d = date(value.year, value.month, value.day)
    else:
        v = str(value or "")
        m = re.search(r"(\d{4})-(\d{1,2})-(\d{1,2})", v)
        n = re.search(r"(?<!\d)(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4})(?!\d)", v)
        try:
            d = date(int(m[1]), int(m[2]), int(m[3])) if m else date(int(n[3]), int(n[2]), int(n[1])) if n else None
        except ValueError:
            return None
    if d is None:
        return None
    if back_days:
        d -= timedelta(days=back_days)
    return d.isoformat() if 1850 <= d.year <= 2099 else None


_OCR_BROKEN = re.compile(r"(?<!\S)[l1|][a-zà-ÿ]")


class _PseudonymBook:
    """
    Assegna pseudonimi stabili, uno spazio di numerazione per prefisso (tipo di
    dato). Condiviso tra i file di un lotto e salvabile su disco: lo stesso
    paziente riceve lo stesso codice in ogni foglio, cosi' i file restano
    collegabili per la ricerca.
    """

    def __init__(self, maps: Optional[Dict[str, Dict[str, str]]] = None,
                 originals: Optional[Dict[str, str]] = None):
        self._maps: Dict[str, Dict[str, str]] = maps or {}
        self.originals: Dict[str, str] = originals or {}  # codice -> valore com'era scritto
        self.parts: Dict[str, Dict[str, str]] = {}  # PAZ con Cognome e Nome in colonne separate: le due parti
        self.idents: Dict[str, str] = {}  # codice fiscale (o altro ID) -> PAZ: distingue gli omonimi
        self.births: Dict[str, str] = {}  # PAZ -> data di nascita (AAAA-MM-GG): distingue gli omonimi senza CF

    def get(self, sheet: str, col: int, prefix: str, value: str) -> str:
        if re.fullmatch(r"(?:PAZ|ID|IDC|MED|OPE|PER|DOC|STR|FILE|CART)-\d{4,}", value.strip()):
            return value.strip()   # gia' un codice di Clin (copia ripassata): resta lo stesso, non uno nuovo
        table = self._maps.setdefault(prefix, {})
        key = self._key(prefix, value)
        found = self.find(prefix, value)
        if found:
            self.seen(found, value)
            return found
        table[key] = f"{prefix}-{len(table) + 1:04d}"
        self.originals.setdefault(table[key], " ".join(value.split()))
        return table[key]

    def seen(self, code: str, value: str) -> None:
        """«Lo lacono» (OCR) e poi «Lo Iacono»: si tiene la forma giusta, una parola non inizia con «l» minuscola."""
        if _OCR_BROKEN.search(self.originals.get(code, "")) and not _OCR_BROKEN.search(value):
            self.originals[code] = " ".join(value.split())

    def person(self, value: str, ident: Optional[str] = None, birth=None, new_ok: bool = True) -> str:
        """PAZ del paziente `value`. Con il codice fiscale (`ident`) o la data di nascita (`birth`) due omonimi
        restano distinti: il codice fiscale gia' visto da' sempre il suo PAZ (anche scritto con un altro nome);
        un PAZ con lo stesso nome ma un altro codice fiscale o un'altra data di nascita e' un'altra persona.
        Senza nessuno dei due, o se non c'e' modo di scegliere, si prende il primo PAZ di quel nome.
        `new_ok=False`: mai un PAZ nuovo (persona citata nel testo, che puo' essere un parente omonimo)."""
        ident = re.sub(r"\W", "", str(ident or "")).upper()
        ident = ident if len(ident) >= 6 else ""
        birth = birth_key(birth) or ""
        if ident and ident in self.idents and not new_ok and self.idents[ident] not in self._candidates(value):
            ident = ""   # il codice fiscale della pagina e' di un altro: questa e' una persona solo citata
        if ident and ident in self.idents:
            code = self.idents[ident]
        else:
            cands = self._candidates(value)
            with_cf = set(self.idents.values())
            fit = [c for c in cands if not (ident and c in with_cf)
                   and not (birth and self.births.get(c, birth) != birth)]
            same_birth = [c for c in fit if birth and self.births.get(c) == birth]
            code = (same_birth or fit or ([] if new_ok else cands) or [None])[0]
            if code:
                self.seen(code, value)
            elif cands:   # omonimo: stesso nome, altro codice fiscale o altra data di nascita
                table = self._maps.setdefault("PAZ", {})
                code = f"PAZ-{len(table) + 1:04d}"
                table[f"{self._key('PAZ', value)} #{ident or birth}"] = code
                self.originals.setdefault(code, " ".join(value.split()))
            else:
                code = self.get("", 0, "PAZ", value)
        if new_ok:   # una persona solo citata non si prende il codice fiscale o la nascita della pagina
            if ident:
                self.idents.setdefault(ident, code)
            if birth:
                self.births.setdefault(code, birth)
        return code

    def _candidates(self, value: str) -> List[str]:
        """PAZ gia' dati a questo nome, omonimi compresi (e lo stesso nome letto male dall'OCR)."""
        table = self._maps.get("PAZ", {})
        key = self._key("PAZ", value)
        norm = key.translate(self._OCR_SAME)
        out = []
        for k, code in table.items():
            base = k.split(" #")[0]
            if base == key or (len(key) >= 8 and len(base) == len(key) and base.translate(self._OCR_SAME) == norm):
                out.append(code)
        return list(dict.fromkeys(out))

    _OCR_SAME = str.maketrans("l1|0", "iiio")   # lettere che l'OCR scambia: «lacono» per «Iacono»

    @staticmethod
    def _key(prefix: str, value: str) -> str:
        key = " ".join(value.split()).casefold()
        if prefix == "PAZ":
            # "ROSSI MARIO", "Mario Rossi" e Cognome|Nome separati: stessa persona
            key = " ".join(sorted(key.split()))
        return key

    def find(self, prefix: str, value: str) -> Optional[str]:
        """Codice gia' dato a questo valore, o None. Per le persone vale anche lo stesso nome letto dall'OCR con
        una I scambiata per l (o 0 per O): altrimenti lettera e scansione dello stesso paziente non si collegano."""
        table = self._maps.get(prefix, {})
        key = self._key(prefix, value)
        if key in table:
            return table[key]
        if prefix in ("PAZ", "MED", "OPE", "PER") and len(key) >= 8:
            norm = key.translate(self._OCR_SAME)
            for k, code in table.items():
                if len(k) == len(key) and k.translate(self._OCR_SAME) == norm:
                    return code
        return None

    def count(self) -> int:
        return sum(len(t) for t in self._maps.values())

    def merge(self, other: "_PseudonymBook") -> None:
        """Aggiunge i codici di un'altra copia della tabella (scritta da un altro processo). Se lo stesso codice
        e' stato dato a due valori diversi vince quello gia' su disco, e il conflitto viene segnalato."""
        import sys
        for prefix, table in other._maps.items():
            mine = self._maps.setdefault(prefix, {})
            used = {code: key for key, code in mine.items()}
            for key, code in table.items():
                if key in mine:
                    continue
                if code in used and used[code] != key:
                    print(f"Clin: codice {code} assegnato in parallelo a due valori diversi; "
                          "si mantiene quello gia' salvato.", file=sys.stderr)
                    mine.pop(used[code], None)
                mine[key] = code
        for code, original in other.originals.items():
            mine = self.originals.get(code)
            if not (mine and _OCR_BROKEN.search(original) and not _OCR_BROKEN.search(mine)):
                self.originals[code] = original   # resta la forma giusta, non quella letta male dall'OCR
        for code, parts in other.parts.items():
            self.parts.setdefault(code, parts)
        for ident, code in other.idents.items():
            self.idents.setdefault(ident, code)
        for code, birth in other.births.items():
            self.births.setdefault(code, birth)

    @classmethod
    def load(cls, path: Path) -> "_PseudonymBook":
        import json
        try:
            import clin_settings
            data = json.loads(clin_settings.read_private(Path(path)))
        except ImportError:   # app web: nessuna tabella su disco
            return cls()
        except (OSError, ValueError):
            return cls()
        if "codici" in data:
            book = cls(data["codici"], data.get("originali", {}))
            book.parts = data.get("parti", {})
            book.idents = data.get("identita", {})
            book.births = data.get("nascite", {})
            return book
        return cls(data)  # formato precedente: solo i codici

    def save(self, path: Path) -> None:
        """Scrive la tabella (contiene i valori originali): permessi 600."""
        import json
        import clin_settings
        clin_settings.write_private(Path(path), json.dumps({"codici": self._maps, "originali": self.originals, "parti": self.parts,
                                                            "identita": self.idents, "nascite": self.births},
                                                           ensure_ascii=False))


# prefisso per tipo di dato: "Paziente", "Cognome e nome", "Nominativo" -> PAZ
_CATEGORY_PREFIX = {"Nome paziente": "PAZ", "ID ufficiali": "ID", "Identificativi clinici": "IDC",
                    "Medici": "MED", "Personale sanitario": "OPE", "Persone": "PER",
                    "Documenti": "DOC", "Struttura sanitaria": "STR"}


_SURNAME_HEAD = re.compile(r"(?i)\s*(?:cognome|surname|last\s*name|family\s*name|nachname|apellidos?|nom)\s*")
_GIVEN_HEAD = re.compile(r"(?i)\s*(?:nome|first\s*name|given\s*name|vorname|pr[ée]nom|nombre)\s*")


def name_part(header: str) -> Optional[str]:
    """«cognome» o «nome» se l'intestazione e' quella di una sola parte del nominativo."""
    h = str(header or "")
    return "cognome" if _SURNAME_HEAD.fullmatch(h) else "nome" if _GIVEN_HEAD.fullmatch(h) else None


def _prefix_from_header(header: str, col: int) -> str:
    letters = re.sub(r"[^A-Za-z]", "", header).upper()
    if len(letters) >= 2:
        return letters[:3]
    return f"C{col + 1}"


DATE_SHIFTED = "Date traslate"
_DATE_ISO = re.compile(r"^(\d{4})-(\d{1,2})-(\d{1,2})(?=$|[ T])")
_DATE_DMY = re.compile(r"^(\d{1,2})([/.\-])(\d{1,2})\2(\d{2}|\d{4})$")


def shift_date(value: str, days: int) -> Optional[str]:
    """La data spostata di `days` giorni, nello stesso formato; None se la cella non e' una data."""
    from datetime import date, timedelta
    v = value.strip()
    try:
        m = _DATE_ISO.match(v)
        if m:
            d = date(int(m[1]), int(m[2]), int(m[3]))
            if not 1850 <= d.year <= 2099:
                return None
            return (d + timedelta(days=days)).isoformat() + v[m.end():]  # l'eventuale orario resta
        m = _DATE_DMY.match(v)
        if not m:
            try:  # altre forme: 2023/05/14, 14 maggio 2023, May 14, 2023 (non nell'app web, che non trasla)
                from clin_results import shift_whole_date
            except ImportError:
                return None
            return shift_whole_date(v, days)
        a, b, year = int(m[1]), int(m[3]), int(m[4])
        if len(m[4]) == 2:
            year += 2000 if year <= 30 else 1900
        us = b > 12 >= a  # "5/23/2021": mese prima del giorno
        d = date(year, a, b) if us else date(year, b, a)
        if not 1850 <= d.year <= 2099:
            return None
        d += timedelta(days=days)
        first, second = (d.month, d.day) if us else (d.day, d.month)
        return f"{first:02d}{m[2]}{second:02d}{m[2]}{d.year}"
    except ValueError:
        return None


def _mask_for(text: str, mask: str) -> str:
    """Maschera proporzionale alla lunghezza, entro limiti ragionevoli."""
    if not mask:
        return ""
    if len(mask) == 1:
        return mask * max(3, min(len(text), 12))
    return mask


# Intestazioni di colonna che identificano il paziente: in modalita' automatica
# la colonna intera viene trattata senza attendere un'etichetta nel valore.
# (regex sull'intestazione normalizzata, modalita', categoria che ne fissa il livello)
_HEADER_RULES: List[Tuple[re.Pattern, str, str]] = [
    (re.compile(r"(?:cognome|nome|nominativo|paziente|assistito|patient|surname|first name|last name|full name|name)(?: (?:e|and|del|of|paziente|patient|completo))*( nome| cognome| name)?"),
     MODE_PSEUDO, "Nome paziente"),
    (re.compile(r"(?:codice fiscale|cod fiscale|c ?f|cf paziente|tessera sanitaria|n tessera|ssn|passaporto|passport|stp|eni|team)"),
     MODE_PSEUDO, "ID ufficiali"),
    (re.compile(r"(?:data (?:di )?nascita|data nasc|nascita|dob|date of birth|birth ?date|luogo (?:e data )?(?:di )?nascita|luogo nascita|comune (?:di )?nascita)"),
     MODE_ALL, "Data di nascita"),
    (re.compile(r"(?:tel(?:efono)?|cell(?:ulare)?|phone|mobile|e ?mail|pec|indirizzo|residenza|domicilio|address|cap|iban)(?: \w+)?"
                # "via" da sola e' anche la via di somministrazione (ev, os): indirizzo solo se lo dice
                r"|via (?:e )?(?:civico|n|numero|residenza|domicilio|indirizzo)"
                r"|(?:comune|citt[aà]|city|localit[aà]|provincia|prov|regione di residenza|frazione|luogo)"
                r"(?: (?:di |del |della )?(?:residenza|domicilio|abitazione|provenienza))?"),
     MODE_ALL, "Contatti"),
    (re.compile(r"(?:id paziente|cod(?:ice)? paziente|patient id|mrn|nosologico|n nosologico|cartella(?: clinica)?|n cartella|accettazione|n accettazione"
                r"|(?:n |numero |cod(?:ice)? |id )?(?:ricetta|nre|impegnativa|prenotazione|campione|provetta|accession(?: number)?|episodio|ricovero|sdo|pratica|referto|esame|letto|stanza|barcode|protocollo)(?: n)?)"),
     MODE_PSEUDO, "Identificativi clinici"),
    # altre persone: medici, personale, familiari (pseudonimo per ruolo, collegabile tra fogli)
    (re.compile(r"(?:(?:nome |cognome )*(?:medico|dott(?:ore|oressa)?|refertante|firmatario|firma(?: medico)?|mmg|pls|medico curante|curante|chirurgo|operatore 1|primo operatore|anestesista|radiologo|cardiologo|specialista|physician|doctor)(?: \w+){0,3})"),
     MODE_PSEUDO, "Medici"),
    (re.compile(r"(?:(?:nome |cognome )*(?:infermier[ea]|operatore|tecnico|ostetrica|compilatore|compilato da|inserito da|autore|nurse|operator)(?: \w+){0,3})"),
     MODE_PSEUDO, "Personale sanitario"),
    (re.compile(r"(?:(?:nome |cognome )*(?:familiare|caregiver|tutore|amministratore di sostegno|referente|contatto(?: di)?(?: emergenza)?|parente|coniuge|madre|padre|figli[oa]|next of kin|emergency contact)(?: \w+){0,3})"),
     MODE_PSEUDO, "Persone"),
    (re.compile(r"(?:carta (?:d )?identit[aà]|n documento|numero documento|documento|patente|permesso di soggiorno)"),
     MODE_PSEUDO, "Documenti"),
    (re.compile(r"(?:ospedale|struttura|presidio|asl|ausl|asst|azienda sanitaria|centro|centro arruolante|hospital)"),
     MODE_PSEUDO, "Struttura sanitaria"),
]


_CLIN_CELL = re.compile(r"(?:PAZ|ID|IDC|MED|OPE|PER|DOC|STR)-\d{4,}|\[[A-Z_]+_\d+\]")


def _already_shifted(value: str) -> bool:
    try:
        from clin_results import already_shifted
    except ImportError:   # app web: le date non si spostano
        return False
    return already_shifted(value)


_AGE_HEADER = re.compile(r"(?:eta|età|age|anni|eta anni|età anni|eta all[' ]?\w+|età all[' ]?\w+)")


def _norm_header(header: str) -> str:
    return re.sub(r"[\s_\-\.\/:#°()%]+", " ", (header or "").lower()).strip()


# Schema delle colonne (clin-colonne.json nella cartella dell'export, o in una cartella sopra): per gli export
# ripetuti (terapie, microbiologia, laboratorio) il ruolo di ogni colonna e' dichiarato una volta, invece di
# essere dedotto dall'intestazione. Esempio:
#   {"terapie*.csv": {"cognome": "paziente", "nome": "paziente", "letto": "id_clinico", "via": "clinico",
#                     "note": "testo", "*": "elimina"}}
# "*" vale per le colonne non elencate: con "elimina" escono solo le colonne dichiarate (minimizzazione).
SCHEMA_FILE = "clin-colonne.json"
MODE_DROP = "drop"
SCHEMA_ROLES: Dict[str, Optional[Tuple[str, str]]] = {
    "paziente": (MODE_PSEUDO, "Nome paziente"),
    "id": (MODE_PSEUDO, "ID ufficiali"),
    "id_clinico": (MODE_PSEUDO, "Identificativi clinici"),
    "medico": (MODE_PSEUDO, "Medici"),
    "operatore": (MODE_PSEUDO, "Personale sanitario"),
    "persona": (MODE_PSEUDO, "Persone"),
    "data_nascita": (MODE_ALL, "Data di nascita"),
    "contatto": (MODE_ALL, "Contatti"),
    "clinico": (MODE_KEEP, "Dato clinico"),
    "testo": (MODE_AUTO, "Testo libero"),     # analizzato cella per cella; le date vengono spostate
    "data": (MODE_AUTO, "Data"),
    "elimina": (MODE_DROP, "Colonna eliminata"),
}
_SCHEMA: Optional[Dict[str, str]] = None   # schema del file in elaborazione: intestazione normalizzata -> ruolo


def load_schema(table_path: Path) -> Optional[Dict[str, str]]:
    """Ruoli delle colonne per questo file, dal primo clin-colonne.json trovato salendo di cartella.
    Un ruolo sconosciuto e' un errore: meglio fermarsi che lasciar passare una colonna per un refuso."""
    import fnmatch
    import json
    for folder in [Path(table_path).parent, *list(Path(table_path).parents)[1:5]]:
        f = folder / SCHEMA_FILE
        if not f.is_file():
            continue
        data = json.loads(f.read_text(encoding="utf-8"))
        for pattern, cols in data.items():
            if fnmatch.fnmatch(Path(table_path).name.lower(), pattern.lower()):
                out = {}
                for header, role in cols.items():
                    if role not in SCHEMA_ROLES:
                        raise ValueError(f"{SCHEMA_FILE}: ruolo «{role}» non valido per «{header}» "
                                         f"(ammessi: {', '.join(SCHEMA_ROLES)}).")
                    out["*" if header == "*" else _norm_header(header)] = role
                return out
        return None
    return None


def header_category(header: str, level: int = 10) -> Optional[Tuple[str, str]]:
    """(modalita', categoria) suggerite dall'intestazione di colonna, o None."""
    norm = re.sub(r"[\s_\-\.\/:#°]+", " ", (header or "").lower()).strip()
    if _SCHEMA is not None:   # schema dichiarato: decide lui, anche per le colonne non elencate ("*")
        role = _SCHEMA.get(_norm_header(header)) or _SCHEMA.get("*")
        if role:
            return SCHEMA_ROLES[role]
    if not norm:
        return None
    excl = excluded_categories()
    for rx, mode, category in _HEADER_RULES:
        if level >= CATEGORY_LEVELS.get(category, 99) and rx.fullmatch(norm):
            return None if category in excl else (mode, category)
    return None


def _person_column(values: Sequence[str]) -> bool:
    """
    Colonna di nominativi riconosciuta dal contenuto (intestazione non nota, es. «Referente
    studio»): la maggior parte delle celle e' per intero il nome di una persona secondo il
    modello locale. Senza modello locale non si decide nulla (troppi falsi positivi).
    """
    sample = [" ".join(v.split()) for v in values if v and v.strip()][:40]
    sample = [v for v in sample if 3 <= len(v) <= 60 and not re.search(r"\d", v)]
    if len(sample) < 3 or not clin_llm.engine():
        return False
    found = {" ".join(t.split()).casefold() for t, kind in clin_llm.entities(".\n".join(sample) + ".")
             if kind == "PERSONA"}
    hits = sum(1 for v in sample if v.casefold() in found)
    return hits >= max(3, int(len(sample) * 0.6))


def header_rule(header: str, level: int) -> Optional[str]:
    """Modalita' suggerita per una colonna in base all'intestazione, o None."""
    found = header_category(header, level)
    return found[0] if found else None


def _placeholder(settings: TableSettings, category: str, original: str,
                 codes: Optional[Dict[str, str]] = None) -> str:
    """Segnaposto stabile per un dato di una cella; il paziente della riga mantiene il suo PAZ."""
    from clin_text import _PLACEHOLDER, _norm
    text = " ".join(original.split())
    title = re.match(r"(?i)^(dott\.ssa|dott\.?|dr\.ssa|dr\.?|prof\.ssa|prof\.?|sig\.ra|sig\.?)\s+", text)
    prefix = title.group(0) if title else ""
    name = text[len(prefix):]
    if codes and category in ("Ricorrenze nominativo", "Nome paziente", "Personalizzati"):
        key = _norm(name)
        code = codes.get(key) or (codes.get(key.split()[-1]) if len(key.split()) == 1 else None)
        if code:
            return prefix + code
    return prefix + settings.registry.link(
        settings.registry.get(_PLACEHOLDER.get(category, "DATO"), name, link=category != "Persone"))


def _apply_auto(
    value: str, settings: TableSettings, derived: Optional[Sequence[str]] = None,
    codes: Optional[Dict[str, str]] = None,
) -> Tuple[Optional[str], Optional[str]]:
    """
    Applica il rilevamento automatico ad una cella.
    Restituisce (nuovo_valore, categoria) oppure (None, None) se nulla cambia.
    """
    # i nomi nelle frasi li ha gia' cercati il modello locale, a gruppi di celle (clin_llm.prime in plan_sheet)
    with clin_llm.cache_only():
        matches = find_matches(value, settings.level, settings.explicit, settings.keep_labels,
                               derived_targets=derived)
    if not matches:
        return None, None
    protected = protected_spans(value, settings.whitelist)

    spans: List[Tuple[int, int]] = []
    categories: List[str] = []
    for m in matches:
        for s, e in subtract_protected(m.start, m.end, protected):
            spans.append((s, e))
            categories.append(m.category)
    if not spans:
        return None, None

    rank = {"Persone": 1, "Ricorrenze nominativo": 2, "Personalizzati": 2}
    order = sorted(range(len(spans)),
                   key=lambda i: (spans[i][0], -(spans[i][1] - spans[i][0]), rank.get(categories[i], 0)))
    merged: List[Tuple[int, int]] = []
    used_categories: List[str] = []
    for i in order:
        s, e = spans[i]
        if merged and s <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], e))
        else:
            merged.append((s, e))
            used_categories.append(categories[i])

    out: List[str] = []
    cursor = 0
    for (s, e), cat in zip(merged, used_categories):
        while s < e and value[s] in " \t\n,;:.()":  # niente spazi o punteggiatura nel segnaposto
            s += 1
        while e > s and value[e - 1] in " \t\n,;:()":
            e -= 1
        out.append(value[cursor:s])
        out.append(_placeholder(settings, cat, value[s:e], codes) if settings.registry is not None
                   else _mask_for(value[s:e], settings.mask))
        cursor = e
    out.append(value[cursor:])
    new_value = "".join(out)
    if new_value == value:
        return None, None
    return new_value, used_categories[0]


_SENTENCE = re.compile(r"[^\W\d_]{2,}\W+[^\W\d_]{2,}")   # almeno due parole: puo' contenere un nome


def plan_sheet(
    sheet: Sheet,
    settings: TableSettings,
    pseudonyms: Optional[_PseudonymBook] = None,
    max_rows: Optional[int] = None,
) -> Dict[Tuple[int, int], CellPlan]:
    """
    Calcola, senza modificare nulla, cosa accadra' ad ogni cella del foglio.
    Usato dall'anteprima e dall'esecuzione vera e propria.
    """
    plans: Dict[Tuple[int, int], CellPlan] = {}
    book = pseudonyms if pseudonyms is not None else _PseudonymBook()
    header = sheet.header(settings.has_header)
    allowed_rows = settings.rows_for(sheet.name)
    first_data_row = 1 if settings.has_header else 0

    # Regole dedotte dall'intestazione, solo per colonne senza regola esplicita.
    explicit_cols = settings.column_modes.get(sheet.name, {})
    header_modes: Dict[int, str] = {}
    header_prefix: Dict[int, str] = {}
    header_cats: Dict[int, str] = {}
    if settings.has_header and settings.default_mode == MODE_AUTO:
        for c, h in enumerate(header):
            if c not in explicit_cols:
                found = header_category(h, settings.level)
                if found:
                    header_modes[c] = found[0]
                    header_cats[c] = found[1]
                    if found[1] in _CATEGORY_PREFIX:
                        header_prefix[c] = _CATEGORY_PREFIX[found[1]]

    # I nominativi delle colonne di persone vengono cercati anche nelle
    # celle di testo libero (note, diagnosi, anamnesi).
    derived: List[str] = []
    person_cats = {"Nome paziente", "Medici", "Personale sanitario", "Persone"}
    name_cols = [c for c, h in enumerate(header)
                 if (header_category(h, settings.level) or (None, None))[1] in person_cats]
    if settings.level >= CATEGORY_LEVELS["Ricorrenze nominativo"]:
        for row in sheet.rows[first_data_row:]:
            for c in name_cols:
                if c < len(row) and row[c] is not None:
                    full = " ".join(str(row[c]).split())
                    if len(full) >= 3:
                        derived.append(full)
                    derived.extend(t for t in re.findall(r"[A-Za-zÀ-ÖØ-öø-ÿ'’]{3,}", full)
                                   if t.casefold() not in clin_llm._PARTICLES)
        derived = sorted(set(derived), key=len, reverse=True)

    # colonne di nominativi senza intestazione nota: decise dal contenuto
    try:
        import clin_settings
        by_content = clin_settings.load().get("colonne_dal_contenuto", True)
    except ImportError:  # app web: nessun modello locale, nessuna impostazione
        by_content = False
    if (settings.has_header and settings.default_mode == MODE_AUTO and by_content
            and "Persone" not in excluded_categories()):
        for c in range(sheet.column_count):
            if c in explicit_cols or c in header_modes:
                continue
            col = [str(row[c]) for row in sheet.rows[first_data_row:first_data_row + 60]
                   if c < len(row) and row[c] is not None]
            if _person_column(col):
                header_modes[c], header_prefix[c] = MODE_PSEUDO, "PER"
                for v in col:
                    derived.append(" ".join(v.split()))
        derived = sorted(set(derived), key=len, reverse=True)
    sheet.detected = list(derived)  # per ripulire anche il nome del file

    person_cols = [c for c, p in header_prefix.items() if p == "PAZ"]
    id_cols = [c for c, p in header_prefix.items() if p == "ID"]
    birth_cols = [c for c, cat in header_cats.items() if cat == "Data di nascita" and c < len(header)
                  and not re.search(r"(?i)luogo|comune|citt|place", str(header[c]))]
    row_code: Dict[int, str] = {}   # PAZ della riga: codice fiscale e data di nascita distinguono gli omonimi
    if person_cols and (id_cols or birth_cols):
        for idx, row in enumerate(sheet.rows[first_data_row:], start=first_data_row):
            full = " ".join(str(row[k]) for k in person_cols if k < len(row) and row[k] is not None)
            ident = row[id_cols[0]] if id_cols and id_cols[0] < len(row) else None
            birth = row[birth_cols[0]] if birth_cols and birth_cols[0] < len(row) else None
            if full.strip():
                row_code[idx] = book.person(full, ident, birth)
    # nome del paziente -> suo PAZ: nelle note «Rossi chiede…» diventa «PAZ-0001 chiede…»
    codes: Dict[str, str] = {}
    row_patient: Dict[int, Tuple[str, str]] = {}
    if settings.registry is not None and person_cols:
        from clin_text import _norm
        for idx, row in enumerate(sheet.rows[first_data_row:], start=first_data_row):
            full = " ".join(str(row[k]) for k in person_cols if k < len(row) and row[k] is not None)
            if not full.strip():
                continue
            code = row_code.get(idx) or book.get(sheet.name, person_cols[0], "PAZ", full)
            nfull = _norm(full)
            row_patient[idx] = (nfull, code)
            if len(nfull.split()) >= 2:
                codes[nfull] = code
                codes[_norm(" ".join(reversed(full.split())))] = code
    shift = settings.date_shift if "Date" not in excluded_categories() else None
    cap_age = "Data di nascita" not in excluded_categories()
    age_cols = ({c for c, h in enumerate(header)
                 if c not in explicit_cols and _AGE_HEADER.fullmatch(_norm_header(h))}
                if cap_age else set())

    free: List[tuple] = []   # celle di testo libero: prima tutte al modello locale, poi le sostituzioni
    for r, row in enumerate(sheet.rows):
        if max_rows is not None and r >= max_rows:
            break
        if r < first_data_row:
            continue  # l'intestazione non viene mai alterata
        if allowed_rows is not None and r not in allowed_rows:
            continue
        row_codes = codes
        if r in row_patient:
            nfull, rcode = row_patient[r]
            row_codes = dict(codes)
            row_codes[nfull] = rcode
            for tok in nfull.split():
                if len(tok) >= 3 and tok not in clin_llm._PARTICLES:
                    row_codes[tok] = rcode
        for c, raw in enumerate(row):
            value = "" if raw is None else str(raw)
            if not value.strip():
                continue
            if _CLIN_CELL.fullmatch(value.strip()):
                continue   # gia' un codice o un segnaposto di Clin (copia ripassata): resta com'e'
            mode = (settings.cell_mode(sheet.name, r, c) or header_modes.get(c)
                    or settings.column_mode(sheet.name, c))
            if mode == MODE_KEEP:
                continue
            if mode == MODE_DROP:   # schema: colonna non necessaria, il contenuto non esce
                plans[(r, c)] = CellPlan("", "Colonna eliminata", mode)
                continue
            if mode == MODE_ALL:
                if shift and header_cats.get(c) == "Data di nascita" and _already_shifted(value):
                    continue   # data di nascita gia' spostata
                moved = shift_date(value, shift) if shift and header_cats.get(c) == "Data di nascita" else None
                if moved:
                    plans[(r, c)] = CellPlan(moved, DATE_SHIFTED, mode)
                elif settings.registry is not None:
                    plans[(r, c)] = CellPlan(_placeholder(settings, header_cats.get(c, "Contatti"), value),
                                             "Colonna oscurata", mode)
                else:
                    plans[(r, c)] = CellPlan(_mask_for(value, settings.mask), "Colonna oscurata", mode)
                continue
            if mode == MODE_PSEUDO:
                prefix = header_prefix.get(c) or _prefix_from_header(header[c] if c < len(header) else "", c)
                if prefix == "PAZ" and len(person_cols) > 1 and c in person_cols:
                    # Cognome e Nome in colonne separate: un solo codice per la persona
                    value = " ".join(str(row[k]) for k in person_cols if k < len(row) and row[k] is not None)
                    kind = name_part(header[c] if c < len(header) else "")
                    if kind:   # per riportare «Rossi» nella colonna Cognome di un risultato, non «Rossi Mario»
                        book.parts.setdefault(row_code.get(r) or book.get(sheet.name, c, prefix, value), {})[kind] = \
                            " ".join(str(row[c]).split())
                code = row_code.get(r) if prefix == "PAZ" and c in person_cols else None
                plans[(r, c)] = CellPlan(code or book.get(sheet.name, c, prefix, value), "Pseudonimo", mode)
                continue
            if c in age_cols:
                try:
                    if float(value.replace(",", ".")) >= 90:
                        plans[(r, c)] = CellPlan("90+", "Data di nascita", mode)  # eta' molto alta: identifica
                except ValueError:
                    pass
                continue
            moved = shift_date(value, shift) if shift else None
            if moved:  # cella che e' per intero una data: spostata, non oscurata
                plans[(r, c)] = CellPlan(moved, DATE_SHIFTED, mode)
                continue
            free.append((r, c, value, row_codes, mode))

    clin_llm.prime(v for _, _, v, _, _ in free if _SENTENCE.search(v))
    # un nome trovato in una cella vale in tutto il foglio: lo stesso nome, in un'altra frase, puo' sfuggire al modello
    with clin_llm.cache_only():
        found = {t for _, _, v, _, _ in free for t, kind in clin_llm.entities(v) if kind == "PERSONA"}
    if found - set(derived) and settings.level >= CATEGORY_LEVELS["Ricorrenze nominativo"]:
        derived = sorted(set(derived) | found, key=len, reverse=True)
        sheet.detected = list(derived)
    for r, c, value, row_codes, mode in free:
        new_value, category = _apply_auto(value, settings, derived, row_codes)
        if new_value is not None:
            plans[(r, c)] = CellPlan(new_value, category or "Personalizzati", mode)

    return plans


# --------------------------------------------------------------------------
# Scrittura
# --------------------------------------------------------------------------
def anonymize_table(
    input_path: Path,
    output_path: Path,
    settings: TableSettings,
    should_cancel: Optional[Callable[[], bool]] = None,
) -> FileResult:
    """
    Anonimizza un CSV/TSV o un file Excel secondo le regole indicate.
    Non solleva eccezioni: gli errori finiscono in `result.error`.
    """
    input_path, output_path = Path(input_path), Path(output_path)
    result = FileResult(input_path=input_path, output_path=output_path)

    if input_path.resolve() == output_path.resolve():
        result.error = "Il file di output coincide con l'input."
        return result

    global _SCHEMA
    try:
        _SCHEMA = load_schema(input_path)
        doc = load_table(input_path)  # lettura completa
        result.pages = len(doc.sheets)
        book = settings.pseudonyms if settings.pseudonyms is not None else _PseudonymBook()
        all_plans: Dict[str, Dict[Tuple[int, int], CellPlan]] = {}

        for sheet in doc.sheets:
            if should_cancel and should_cancel():
                result.error = "Operazione annullata."
                return result
            plans = plan_sheet(sheet, settings, book)
            all_plans[sheet.name] = plans
            result.detected_names.extend(getattr(sheet, "detected", [])[:200])
            for plan in plans.values():
                result.redactions += 1
                result.distinti.add(f"{plan.category}|{plan.new_value}")
                result.per_category[plan.category] = (
                    result.per_category.get(plan.category, 0) + 1
                )

        output_path.parent.mkdir(parents=True, exist_ok=True)
        if doc.kind == "csv":
            _write_csv(doc, all_plans, output_path)
        else:
            _write_excel(input_path, all_plans, output_path, settings)

        if result.redactions == 0:
            result.warnings.append(
                "Nessuna cella modificata: per cambiarlo, imposta una regola sulle colonne."
            )
    except Exception as exc:
        result.error = f"{type(exc).__name__}: {exc}"
    finally:
        _SCHEMA = None

    return result


def _write_csv(
    doc: TableDoc,
    all_plans: Dict[str, Dict[Tuple[int, int], CellPlan]],
    output_path: Path,
) -> None:
    sheet = doc.sheets[0]
    plans = all_plans.get(sheet.name, {})
    with open(output_path, "w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.writer(fh, delimiter=doc.delimiter)
        for r, row in enumerate(sheet.rows):
            writer.writerow([
                plans[(r, c)].new_value if (r, c) in plans else value
                for c, value in enumerate(row)
            ])


def _write_excel(
    input_path: Path,
    all_plans: Dict[str, Dict[Tuple[int, int], CellPlan]],
    output_path: Path,
    settings: TableSettings,
) -> None:
    from openpyxl import load_workbook

    # Si riapre senza `data_only` per non perdere formule e formattazione.
    wb = load_workbook(str(input_path), data_only=False,
                       keep_vba=input_path.suffix.lower() == ".xlsm")
    try:
        for ws in wb.worksheets:
            plans = all_plans.get(ws.title, {})
            for (r, c), plan in plans.items():
                cell = ws.cell(row=r + 1, column=c + 1)
                if (plan.category == DATE_SHIFTED and settings.date_shift
                        and hasattr(cell.value, "year") and not isinstance(cell.value, str)):
                    from datetime import timedelta
                    cell.value = cell.value + timedelta(days=settings.date_shift)  # resta una data vera di Excel
                else:
                    cell.value = plan.new_value
            # Note di cella e intestazioni di stampa sfuggono all'analisi e
            # contengono spesso nominativi: vengono eliminate.
            for row in ws.iter_rows():
                for cell in row:
                    if cell.comment is not None:
                        cell.comment = None
            for hf in (ws.oddHeader, ws.oddFooter, ws.evenHeader, ws.evenFooter,
                       ws.firstHeader, ws.firstFooter):
                for part in (hf.left, hf.center, hf.right):
                    part.text = None
        # Le proprieta' del documento contengono spesso autore e azienda.
        try:
            props = wb.properties
            # Va usata la stringa vuota: assegnando None openpyxl reinserisce
            # i propri valori predefiniti (per esempio creator="openpyxl").
            for attr in ("creator", "lastModifiedBy", "title", "subject",
                         "description", "keywords", "category", "identifier"):
                if hasattr(props, attr):
                    setattr(props, attr, "")
        except Exception:
            pass
        wb.save(str(output_path))
    finally:
        wb.close()
