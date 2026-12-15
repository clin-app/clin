"""
Clin - valutazione tecnica dell'anonimato di una tabella e generalizzazione dei dati.

Segue le Linee guida 02/2026 del Comitato europeo per la protezione dei dati (EDPB) sull'anonimizzazione,
adottate il 7 luglio 2026, con l'approccio semplificato (par. 48): si ignora chi potrebbe davvero
re-identificare e con quali mezzi, quindi l'esito e' prudente. Un dato giudicato «personale» qui puo'
risultare anonimo con l'approccio contestuale (par. 96), che spetta al titolare e non a un programma.

Cosa si controlla sulla tabella gia' elaborata da Clin:

  mappatura (par. 50-51)             identificativi diretti rimasti, codici e pseudonimi, testo libero
  nessun record isolabile (par. 55)  combinazioni di valori uniche; record = tutte le righe della stessa persona
  nessun collegamento (par. 60)      attributi conoscibili dall'esterno (eta', sesso, date, luoghi) e loro precisione
  nessuna inferenza (par. 67)        gruppi in cui quasi tutti hanno lo stesso valore sanitario; appartenenza al dataset

`generalizza` abbassa la precisione (par. 85: «resolution») degli attributi conoscibili dall'esterno e nasconde
le combinazioni troppo rare: e' cio' che avvicina una tabella ai tre criteri. Non sostituisce la valutazione.

    python3 clin.py anonimato FILE [--k 5] [--generalizza USCITA]
"""
import re
from collections import Counter
from pathlib import Path
from statistics import median
from typing import Dict, List, Optional, Tuple

LINEE_GUIDA = "Linee guida EDPB 02/2026 sull'anonimizzazione (7 luglio 2026)"
K = 5                      # una combinazione condivisa da meno di K persone e' considerata rara
OMOGENEO = 0.9             # quota di un gruppo con lo stesso valore sanitario oltre la quale l'inferenza e' verosimile
SOPPRESSO = "*"

_norm = lambda h: re.sub(r"[\s_\-./:#°]+", " ", str(h or "").lower()).strip()
# attributi che altri possono conoscere o trovare altrove: servono a isolare e a collegare (par. 24, 62)
QUASI = {
    "eta": re.compile(r"\b(et[aà]|age|anni)\b"),
    "nascita": re.compile(r"nascita|birth|\bdob\b|\bnato\b|\bnata\b"),
    "cap": re.compile(r"\b(cap|zip|postcode|postal code|codice postale|plz)\b"),
    "sesso": re.compile(r"\b(sesso|sex|gender|genere)\b"),
    "luogo": re.compile(r"comune|citt[aà]|\bcity\b|provincia|regione|residenza|domicilio|luogo|paese|country|nazion|cittadinanza"),
    "altro": re.compile(r"profession|occupa|lavoro|stato civile|marital|etnia|ethnic|titolo di studio|education|"
                        r"reparto|ospedale|\bcentro\b|struttura|hospital|\bsite\b|\bward\b"),
    "data": re.compile(r"\bdat[ae]\b|\bdate\b|ricovero|dimissione|intervento|visita|decesso|admission|discharge|onset|esordio"),
}
SANITARIO = re.compile(r"diagn|malatti|disease|patolog|\bicd|terapi|farmac|\bdrug|esito|outcome|decess|death|\bhiv\b|"
                       r"tumor|cancer|neoplas|comorb|allerg|gravid|pregnan|psich|psych|dipenden|genet|mutaz|stadio|stage")
IDENTIFICATIVO = re.compile(r"\bnome\b|cognome|surname|\bname\b|nominativo|codice fiscale|\bcf\b|tessera|e ?mail|telefono|"
                            r"cellulare|phone|indirizzo|address|\bvia\b|iban|passaporto|\bssn\b")
_CODICE = re.compile(r"(?:(?:PAZ|ID|IDC|MED|OPE|PER|DOC|STR|FILE|CART)-\d{4,}|\[[A-Z_]+_\d+\])")
_DATA_ISO = re.compile(r"^(\d{4})-(\d{1,2})-(\d{1,2})(?=$|[ T])")
_DATA_GMA = re.compile(r"^(\d{1,2})([/.\-])(\d{1,2})\2(\d{2}|\d{4})$")
# categorie del motore di Clin che, ritrovate in una cella, sono identificativi diretti sfuggiti
_DIRETTE = {"ID ufficiali", "Nome paziente", "Ricorrenze nominativo", "Persone", "Medici", "Personale sanitario",
            "Contatti", "Dati bancari", "Documenti"}


def _anno_mese(value: str) -> Optional[Tuple[int, int]]:
    v = value.strip()
    m = _DATA_ISO.match(v)
    if m:
        return int(m[1]), int(m[2])
    m = re.fullmatch(r"(\d{4})-(\d{1,2})", v)          # gia' generalizzata al mese
    if m:
        return int(m[1]), int(m[2])
    m = _DATA_GMA.match(v)
    if not m:
        return None
    a, b, year = int(m[1]), int(m[3]), int(m[4])
    if len(m[4]) == 2:
        year += 2000 if year <= 30 else 1900
    return year, (a if b > 12 >= a else b)      # «5/23/2021»: mese prima del giorno


def ruolo(header: str, values: List[str]) -> Tuple[str, str]:
    """(ruolo, tipo) di una colonna: identificativo, codice, coperto, quasi, sanitario, testo, altro."""
    vals = [v for v in values if v and v.strip()]
    h = _norm(header)
    if not vals:
        return "vuota", ""
    share = lambda test: sum(1 for v in vals if test(v)) / len(vals)
    if share(lambda v: _CODICE.fullmatch(v.strip()) is not None) >= 0.8:
        return "codice", ""
    if share(lambda v: set(v.strip()) <= {"█", SOPPRESSO, " "}) >= 0.8:
        return "coperto", ""
    dates = share(lambda v: _anno_mese(v) is not None) >= 0.8
    if IDENTIFICATIVO.search(h):                  # «Indirizzo di residenza»: prima identificativo che luogo
        return "identificativo", ""
    for kind, rx in QUASI.items():
        if rx.search(h) and (kind != "data" or dates):
            return "quasi", kind
    if dates:
        return "quasi", "data"                    # una data e' sempre conoscibile dall'esterno, comunque si chiami
    if SANITARIO.search(h):
        return "sanitario", ""
    if median(len(v) for v in vals) >= 40 and share(lambda v: " " in v.strip()) >= 0.5:
        return "testo", ""
    return "altro", ""


def _generalizzato(kind: str, value: str) -> str:
    """Lo stesso valore, meno preciso (par. 85: una data intera ha piu' risoluzione del solo anno)."""
    v = value.strip()
    if not v or v == SOPPRESSO:
        return value
    if kind == "eta":
        m = re.fullmatch(r"(\d{1,3})(?:[.,]\d+)?", v)
        if m:
            age = int(m[1])
            return "90+" if age >= 90 else f"{age // 5 * 5}-{age // 5 * 5 + 4}"
        return value
    if kind in ("nascita", "data"):
        ym = _anno_mese(v)
        if ym:
            return str(ym[0]) if kind == "nascita" else f"{ym[0]}-{ym[1]:02d}"
        return value
    if kind == "cap":
        m = re.fullmatch(r"(\d{2})\d{2,4}", v)
        return m[1] + "***" if m else value
    return value


def _colonne(rows: List[List[str]]) -> List[dict]:
    header = [str(h) for h in rows[0]] if rows else []
    cols = []
    for c, h in enumerate(header):
        role, kind = ruolo(h, [str(r[c]) for r in rows[1:] if c < len(r) and r[c] is not None])
        cols.append({"i": c, "nome": h or f"Colonna {c + 1}", "ruolo": role, "tipo": kind})
    return cols


def _persone(rows: List[List[str]], cols: List[dict]) -> Dict[str, List[int]]:
    """Righe di ogni persona: un record e' tutto cio' che riguarda la stessa persona (Glossario, «Record»)."""
    key = next((c["i"] for c in cols if c["ruolo"] == "codice"
                and any(str(r[c["i"]]).startswith("PAZ-") for r in rows[1:6] if c["i"] < len(r))), None)
    groups: Dict[str, List[int]] = {}
    for r in range(1, len(rows)):
        row = rows[r]
        if not any(str(v or "").strip() for v in row):
            continue
        pid = str(row[key]).strip() if key is not None and key < len(row) and str(row[key]).strip() else f"riga {r}"
        groups.setdefault(pid, []).append(r)
    return groups


def _firma(rows, idx: List[int], cols: List[int]) -> tuple:
    cell = lambda r, c: str(rows[r][c]).strip() if c < len(rows[r]) and rows[r][c] is not None else ""
    return tuple(sorted({tuple(cell(r, c) for c in cols) for r in idx}))


def _residui(rows, cols) -> int:
    """Celle in cui il motore di Clin trova ancora un identificativo diretto (al massimo 3000 celle lette)."""
    try:
        from anonymize_engine import find_matches
    except Exception:
        return 0
    n = seen = 0
    for c in cols:
        if c["ruolo"] in ("codice", "coperto", "vuota") or (c["ruolo"] == "quasi" and c["tipo"] != "altro"):
            continue
        for r in rows[1:]:
            v = str(r[c["i"]]) if c["i"] < len(r) and r[c["i"]] is not None else ""
            if len(v.strip()) < 3:
                continue
            seen += 1
            if seen > 3000:
                return n
            clear = _CODICE.sub(" ", v)
            if any(m.category in _DIRETTE for m in find_matches(clear, 10)):
                n += 1
    return n


def valuta(rows: List[List[str]], k: int = K, foglio: str = "") -> dict:
    """I tre criteri delle linee guida su una tabella (prima riga: intestazioni), approccio semplificato."""
    cols = _colonne(rows)
    people = _persone(rows, cols)
    n = len(people)
    by = lambda role: [c for c in cols if c["ruolo"] == role]
    quasi, sens, testo, codici = by("quasi"), by("sanitario"), by("testo"), by("codice")
    ident = by("identificativo")
    residui = _residui(rows, cols)
    attrs = [c["i"] for c in cols if c["ruolo"] not in ("codice", "coperto", "vuota")]
    qi = [c["i"] for c in quasi]

    full = Counter(_firma(rows, idx, attrs) for idx in people.values())
    unici = sum(1 for idx in people.values() if full[_firma(rows, idx, attrs)] == 1) if attrs else 0
    classes: Dict[tuple, List[str]] = {}
    for pid, idx in people.items():
        sig = _firma(rows, idx, qi)
        if qi and any(v not in ("", SOPPRESSO) for t in sig for v in t):     # combinazione nascosta: non individua
            classes.setdefault(sig, []).append(pid)
    unici_quasi = sum(1 for g in classes.values() if len(g) == 1)
    sotto_k = sum(len(g) for g in classes.values() if len(g) < k)
    k_min = min((len(g) for g in classes.values()), default=0)

    # precisione degli attributi conoscibili dall'esterno: piu' e' alta, piu' il collegamento e' facile (par. 85-86)
    precisi = []
    for c in quasi:
        vals = [str(r[c["i"]]).strip() for r in rows[1:] if c["i"] < len(r) and str(r[c["i"]] or "").strip()]
        if c["tipo"] in ("nascita", "data") and any(re.search(r"\d{1,2}[/.\-]\d{1,2}[/.\-]\d{2,4}|\d{4}-\d{2}-\d{2}", v) for v in vals):
            precisi.append(f"{c['nome']} (giorno esatto)")
        elif c["tipo"] == "cap" and any(re.fullmatch(r"\d{5}", v) for v in vals):
            precisi.append(f"{c['nome']} (codice postale intero)")
        elif c["tipo"] == "eta" and any(re.fullmatch(r"\d{1,3}", v) for v in vals):
            precisi.append(f"{c['nome']} (anni esatti)")

    # inferenza: nel gruppo quasi tutti hanno lo stesso valore sanitario (Esempio 12, par. 80)
    omogenei, esposti, costanti = 0, 0, []
    for c in sens:
        value = lambda pid: _firma(rows, people[pid], [c["i"]])
        if n >= 2 and len({value(p) for p in people}) == 1:
            costanti.append(c["nome"])
            continue
        for g in classes.values():
            if len(g) < 2:
                continue
            top = Counter(value(p) for p in g).most_common(1)[0][1]
            if top / len(g) >= OMOGENEO:
                omogenei += 1
                esposti += len(g)

    isolamento = unici == 0 and not testo
    collegamento = not (quasi or codici or ident or residui or testo)
    inferenza = omogenei == 0 and not (quasi and costanti)
    semplici = bool(ident or residui)
    return {
        "foglio": foglio, "persone": n, "righe": sum(len(v) for v in people.values()), "k": k,
        "colonne": [{"nome": c["nome"], "ruolo": c["ruolo"], "tipo": c["tipo"]} for c in cols],
        "identificativi": [c["nome"] for c in ident], "residui": residui,
        "codici": [c["nome"] for c in codici], "testo": [c["nome"] for c in testo],
        "quasi": [c["nome"] for c in quasi], "sanitari": [c["nome"] for c in sens], "precisi": precisi,
        "unici": unici, "unici_quasi": unici_quasi, "sotto_k": sotto_k, "k_min": k_min,
        "gruppi_omogenei": omogenei, "esposti": esposti, "costanti": costanti,
        "isolamento": isolamento, "collegamento": collegamento, "inferenza": inferenza,
        "anonimo": isolamento and collegamento and inferenza and not semplici,
        # record unici, ma nessun attributo confrontabile con altre informazioni: anonimo se e' davvero cosi' (par. 99)
        "da_confermare": not isolamento and collegamento and inferenza and not semplici and not testo,
    }


def generalizza(rows: List[List[str]], k: int = K) -> Tuple[Dict[Tuple[int, int], str], dict]:
    """
    Celle da riscrivere {(riga, colonna): valore}: eta' in fasce di 5 anni (90+), data di nascita -> anno,
    altre date -> anno e mese, codice postale -> prime due cifre; poi le combinazioni condivise da meno di k
    persone vengono nascoste (soppressione locale: restano i valori clinici della riga).
    """
    cols = _colonne(rows)
    quasi = [c for c in cols if c["ruolo"] == "quasi"]
    new = [list(map(lambda v: "" if v is None else str(v), r)) for r in rows]
    plans: Dict[Tuple[int, int], str] = {}
    for c in quasi:
        for r in range(1, len(new)):
            if c["i"] < len(new[r]):
                g = _generalizzato(c["tipo"], new[r][c["i"]])
                if g != new[r][c["i"]]:
                    new[r][c["i"]] = plans[(r, c["i"])] = g
    people = _persone(new, cols)
    qi = [c["i"] for c in quasi]
    classes: Dict[tuple, List[str]] = {}
    for pid, idx in people.items():
        classes.setdefault(_firma(new, idx, qi), []).append(pid)
    hidden = 0
    for g in classes.values():
        if qi and len(g) < k:
            hidden += len(g)
            for pid in g:
                for r in people[pid]:
                    for c in qi:
                        if c < len(new[r]) and new[r][c].strip():
                            new[r][c] = plans[(r, c)] = SOPPRESSO
    return plans, {"generalizzate": [c["nome"] for c in quasi if c["tipo"] in ("eta", "nascita", "data", "cap")],
                   "persone_nascoste": hidden, "persone": len(people), "k": k}


def _tabelle(path: Path):
    from tabular_engine import load_table
    doc = load_table(Path(path))
    return doc, [(s.name, [["" if v is None else str(v) for v in row] for row in s.rows]) for s in doc.sheets]


def valuta_file(path, k: int = K) -> List[dict]:
    return [valuta(rows, k, name) for name, rows in _tabelle(path)[1] if len(rows) > 1]


def generalizza_file(src, dst, k: int = K) -> List[dict]:
    """Scrive in `dst` la tabella `src` generalizzata, nello stesso formato (CSV o Excel)."""
    from tabular_engine import CellPlan, TableSettings, _write_csv, _write_excel
    src, dst = Path(src), Path(dst)
    doc, sheets = _tabelle(src)
    plans, stats = {}, []
    for name, rows in sheets:
        cells, st = generalizza(rows, k)
        plans[name] = {rc: CellPlan(new_value=v, category="Generalizzato", mode="all") for rc, v in cells.items()}
        stats.append({"foglio": name, **st})
    if doc.kind == "csv":
        _write_csv(doc, plans, dst)
    else:
        _write_excel(src, plans, dst, TableSettings())
    return stats


def rapporto(v: dict) -> List[str]:
    """La valutazione in parole, senza alcun valore della tabella: va conservata con i dati (par. 41)."""
    esito = lambda ok: "SODDISFATTO" if ok else "VIOLATO"
    out = [f"Valutazione dell'anonimato{' - foglio «' + v['foglio'] + '»' if v['foglio'] else ''} "
           f"({LINEE_GUIDA}, approccio semplificato)",
           f"  Persone: {v['persone']}; righe: {v['righe']}."]
    mappa = []
    if v["identificativi"] or v["residui"]:
        mappa.append(f"identificativi diretti ancora presenti (colonne: {', '.join(v['identificativi']) or 'nessuna'}; "
                     f"celle con un dato riconosciuto: {v['residui']})")
    if v["codici"]:
        mappa.append(f"codici o pseudonimi ({', '.join(v['codici'])}): chi ha la chiave o un altro file con gli stessi "
                     "codici puo' collegare i record")
    if v["testo"]:
        mappa.append(f"testo libero ({', '.join(v['testo'])}): non valutabile cella per cella, va considerato identificante")
    out.append("  Mappatura (par. 50-51): " + ("; ".join(mappa) if mappa else "nessun identificativo diretto, codice o testo libero") + ".")
    out.append(f"  1. Nessun record isolabile (par. 55): {esito(v['isolamento'])}. Record unici per l'insieme dei valori: "
               f"{v['unici']} su {v['persone']}."
               + (f" Unici gia' per i soli attributi conoscibili dall'esterno ({', '.join(v['quasi'])}): {v['unici_quasi']}; "
                  f"in combinazioni condivise da meno di {v['k']} persone: {v['sotto_k']} (gruppo piu' piccolo: {v['k_min']})."
                  + (" Per questi l'individuazione e' verosimile (par. 98)." if v["unici_quasi"] or v["sotto_k"] else
                     " Con i soli attributi esterni nessuno e' isolabile: i record unici lo sono per i valori clinici (par. 99).")
                  if v["quasi"] else
                  " Nessun attributo conoscibile dall'esterno riconosciuto: l'individuazione richiede altre informazioni (par. 99)."))
    out.append(f"  2. Nessun collegamento (par. 60): {esito(v['collegamento'])}."
               + (f" Attributi che compaiono anche in altre fonti: {', '.join(v['quasi'])}." if v["quasi"] else "")
               + (f" Ad alta precisione: {', '.join(v['precisi'])}." if v["precisi"] else "")
               + (" Presenti codici che legano i record ad altri file." if v["codici"] else ""))
    out.append(f"  3. Nessuna inferenza (par. 67): {esito(v['inferenza'])}."
               + (f" Gruppi in cui almeno il {int(OMOGENEO * 100)}% delle persone ha lo stesso valore sanitario: "
                  f"{v['gruppi_omogenei']} ({v['esposti']} persone): sapendo che una persona e' nel gruppo se ne deduce il dato."
                  if v["gruppi_omogenei"] else "")
               + (f" Valore uguale per tutti in: {', '.join(v['costanti'])}: sapere che una persona e' nel dataset rivela gia' quel dato."
                  if v["costanti"] else ""))
    if v["da_confermare"]:
        out.append("  Esito: ci sono record unici, ma Clin non riconosce attributi confrontabili con altre informazioni. Se "
                   "nessuna colonna descrive qualcosa che altri possono sapere della persona, la tabella puo' essere "
                   "considerata anonima nonostante il primo criterio (par. 99, Esempio 24): il titolare deve confermarlo "
                   "colonna per colonna.")
    elif v["anonimo"]:
        out.append("  Esito: i tre criteri sono soddisfatti; con l'approccio semplificato la tabella puo' essere considerata "
                   "anonima (par. 95). Rivalutare periodicamente (par. 35).")
    else:
        out.append("  Esito: con l'approccio semplificato la tabella NON puo' essere considerata anonima: va trattata come dato "
                   "personale (pseudonimizzato). Il titolare puo' proseguire con l'approccio contestuale (par. 96): chi "
                   "ricevera' i dati, quali altre informazioni ha, con quali mezzi. Per chi conserva gli originali o la "
                   "chiave resta comunque dato personale (par. 37).")
    return out
