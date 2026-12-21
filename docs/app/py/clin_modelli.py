"""
Modelli di documento della struttura: dove guardare in un certo tipo di documento (il verbale di pronto soccorso, la
lettera di dimissione di un reparto), insegnato da chi amministra Clin per la struttura segnando i campi su qualche
esempio. Da quel momento, in ogni documento con la stessa impaginazione, quei campi si coprono sempre, anche quando
le regole e il modello non li riconoscerebbero.

Nel modello non c'e' nessun valore degli esempi:
- il tipo di documento si riconosce dalle impronte (SHA-256 troncato) delle righe fisse, non dal loro testo;
- un campo e' l'etichetta che lo precede («Paziente:», «Nato il»), oppure l'impronta della riga fissa sopra di lui;
- per i nomi, la parola fissa che li segue sulla riga («Nato»), per non coprire oltre.
Gli esempi si leggono sul computer di chi insegna; al servizio Clin arriva solo il modello.
"""
from __future__ import annotations

import hashlib
import json
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

import clin_ospedale as osp

TIPI = osp.TIPI
_HEX = re.compile(r"[0-9a-f]{16}")
_stato: Dict[str, Any] = {"fissi": None, "chiave": None, "modelli": []}


def _norma(riga: str) -> str:
    return " ".join(osp._piatto(riga).split())


def impronta(riga: str) -> str:
    return hashlib.sha256(("clin-modello|" + _norma(riga)).encode()).hexdigest()[:16]


def _righe(testo: str) -> List[Tuple[int, int]]:
    """(inizio, fine) di ogni riga del testo."""
    out, i = [], 0
    for r in testo.split("\n"):
        out.append((i, i + len(r)))
        i += len(r) + 1
    return out


def _fissa(riga: str) -> bool:
    n = _norma(riga)
    return len(n) >= 4 and bool(re.search(r"[^\W\d_]{3}", n))


# --------------------------------------------------------------------------- imparare dagli esempi
def crea(nome: str, esempi: Sequence[dict]) -> Dict[str, Any]:
    """Modello da esempi dello stesso tipo: [{"testo": str, "segnati": [[inizio, fine, tipo], ...]}]."""
    nome = " ".join(str(nome).split())[:60]
    if not nome:
        raise ValueError("Dare un nome al tipo di documento.")
    esempi = [e for e in esempi if e.get("testo")]
    if not esempi or not any(e.get("segnati") for e in esempi):
        raise ValueError("Segnare almeno un dato in un esempio.")
    fisse: List[set] = []
    campi: Dict[tuple, Dict[str, Any]] = {}
    for e in esempi:
        testo, segnati = e["testo"], sorted((int(a), int(b), t) for a, b, t in e.get("segnati", []) if t in TIPI and 0 <= int(a) < int(b) <= len(e["testo"]))
        righe = _righe(testo)
        toccata = [any(a < f and b > i for a, b, _ in segnati) for i, f in righe]
        fisse.append({impronta(testo[i:f]) for (i, f), t in zip(righe, toccata) if not t and _fissa(testo[i:f])})
        for a, b, tipo in segnati:
            k = next(n for n, (i, f) in enumerate(righe) if i <= a <= f)
            campo = _campo(testo, righe, toccata, k, a, b, tipo)
            if campo:
                chiave = tuple(sorted((x, y) for x, y in campo.items() if x not in ("fine", "libera")))
                campi.setdefault(chiave, {**campo, "esempi": 0})["esempi"] += 1
    # lo stesso posto segnato con tipi diversi (Persona in un esempio, Medico nell'altro): vale il piu' frequente
    migliori: Dict[tuple, tuple] = {}
    for k, c in campi.items():
        posto = tuple(x for x in k if x[0] != "tipo")
        if posto not in migliori or c["esempi"] > campi[migliori[posto]]["esempi"]:
            migliori[posto] = k
    campi = {k: campi[k] for k in migliori.values()}
    # parole senza i due punti («Nato il») possono essere frase qualunque: con piu' esempi valgono se tornano almeno due volte
    campi = {k: c for k, c in campi.items() if not (c.get("libera") and len(esempi) > 1 and c["esempi"] < 2)}
    segni = set.intersection(*fisse) if len(fisse) > 1 else set(list(_ordine(esempi[0]["testo"], fisse[0]))[:15])
    if len(fisse) > 1 and len(segni) < 2:
        raise ValueError("Gli esempi non sembrano dello stesso tipo: hanno troppo poco in comune.")
    if not campi:
        raise ValueError("Per i dati segnati non si trova un'etichetta o una riga fissa vicina: segnarne altri.")
    return {"nome": nome, "segni": sorted(segni)[:60], "esempi": len(esempi),
            "campi": sorted(({k: v for k, v in c.items() if k not in ("esempi", "libera")} for c in campi.values()), key=lambda c: json.dumps(c))[:60]}


def _ordine(testo: str, impronte: set) -> List[str]:
    """Impronte nell'ordine delle righe: con un esempio solo valgono le prime, l'intestazione."""
    out = []
    for i, f in _righe(testo):
        h = impronta(testo[i:f])
        if h in impronte and h not in out:
            out.append(h)
    return out


def _campo(testo: str, righe, toccata, k: int, a: int, b: int, tipo: str) -> Optional[Dict[str, Any]]:
    i, f = righe[k]
    campo: Dict[str, Any] = {"tipo": tipo}
    dopo = re.match(r"[ \t]*([^\W\d_]{2,20})", testo[b:f])
    if dopo and tipo in osp._PERSONE:
        campo["fine"] = dopo.group(1)
    etichetta = osp.etichetta_prima(testo, a)
    if etichetta:
        return {**campo, "etichetta": etichetta}
    etichetta = _etichetta_libera(testo[i:a])
    if etichetta:
        return {**campo, "etichetta": etichetta, "libera": True}
    if testo[i:a].strip():
        return None
    for n in range(k - 1, max(-1, k - 4), -1):      # valore a capo: l'etichetta sulla riga sopra, o una riga fissa
        sopra = testo[righe[n][0]:righe[n][1]]
        if not sopra.strip():
            continue
        e = re.fullmatch(r"\s*([^\W\d_][^:;|\t\n]{1,38}?)\s*[:#=]?\s*", sopra)
        if e and k - n == 1 and not toccata[n] and len(sopra.strip()) <= 40 and sopra.rstrip().endswith(":"):
            return {**campo, "etichetta": e.group(1)}
        if not toccata[n] and _fissa(sopra):
            return {**campo, "dopo": impronta(sopra), "righe": sum(1 for m in range(n + 1, k + 1) if testo[righe[m][0]:righe[m][1]].strip())}
    return None


def _etichetta_libera(prima: str) -> str:
    """«Nato il 12/03/1950», «Letto 12»: parole fisse subito prima del valore, senza i due punti."""
    m = re.search(r"(?:^|\s{2,}|\t|[;|])\s*([^\W\d_][^\W\d_ '’.]*(?: [^\W\d_][^\W\d_'’.]*){0,3}\.?)[ \t]+$", prima)
    return m.group(1) if m and len(m.group(1)) <= 40 else ""


# --------------------------------------------------------------------------- valido (servizio) e in uso
def valido(m: Any) -> Dict[str, Any]:
    """Il modello cosi' come puo' entrare nel servizio o nel motore: solo le voci previste, nella forma prevista."""
    if not isinstance(m, dict) or not isinstance(m.get("nome"), str) or not 0 < len(m["nome"].strip()) <= 60:
        raise ValueError("Modello senza nome.")
    segni = m.get("segni")
    if not isinstance(segni, list) or not 1 <= len(segni) <= 60 or not all(isinstance(s, str) and _HEX.fullmatch(s) for s in segni):
        raise ValueError("Modello senza righe fisse riconoscibili.")
    campi = []
    for c in m.get("campi") or []:
        if not isinstance(c, dict) or c.get("tipo") not in TIPI or set(c) - {"tipo", "etichetta", "dopo", "righe", "fine"}:
            raise ValueError("Campo del modello non previsto.")
        if "etichetta" in c:
            ok = isinstance(c["etichetta"], str) and 0 < len(c["etichetta"]) <= 40 and "dopo" not in c
        else:
            ok = isinstance(c.get("dopo"), str) and bool(_HEX.fullmatch(c["dopo"])) and type(c.get("righe")) is int and 1 <= c["righe"] <= 3
        if "fine" in c:
            ok = ok and isinstance(c["fine"], str) and bool(re.fullmatch(r"[^\W\d_]{2,20}", c["fine"]))
        if not ok:
            raise ValueError("Campo del modello non previsto.")
        campi.append({k: c[k] for k in ("tipo", "etichetta", "dopo", "righe", "fine") if k in c})
    if not 1 <= len(campi) <= 60:
        raise ValueError("Modello senza campi.")
    esempi = m.get("esempi", 1)
    return {"nome": " ".join(m["nome"].split()), "segni": segni, "campi": campi, "esempi": esempi if type(esempi) is int and 0 < esempi < 1000 else 1}


def usa(modelli: Optional[List[dict]]) -> None:
    """Modelli tenuti in memoria (app web, estensione, prove); None torna al file sul computer."""
    _stato.update(fissi=None if modelli is None else [valido(m) for m in modelli], chiave=None)


def _buoni(modelli: Any) -> List[dict]:
    """I modelli validi; gli altri si scartano (uno guasto non ferma gli altri)."""
    out = []
    for m in modelli if isinstance(modelli, list) else []:
        try:
            out.append(valido(m))
        except ValueError:
            pass
    return out


def imposta(testo_json: str) -> int:
    """Dal browser: i modelli arrivati con la licenza, come JSON."""
    buoni = _buoni(json.loads(testo_json or "[]"))
    usa(buoni)
    return len(buoni)


def _file():
    import clin_settings
    return clin_settings.DATA_DIR / "modelli.json"


def salva(modelli: List[dict]) -> None:
    """Sul computer: i modelli della struttura, arrivati con la licenza."""
    import clin_settings
    clin_settings.write_private(_file(), json.dumps(_buoni(modelli), ensure_ascii=False))
    _stato["chiave"] = None


def modelli() -> List[dict]:
    if _stato["fissi"] is not None:
        return _stato["fissi"]
    try:
        import clin_settings
        st = _file().stat()
        chiave = (st.st_mtime_ns, st.st_size)
    except (OSError, ImportError):
        return []
    if chiave != _stato["chiave"]:
        _stato.update(modelli=[valido(m) for m in json.loads(clin_settings.read_private(_file()))], chiave=chiave)
    return _stato["modelli"]


# --------------------------------------------------------------------------- applicare
def riconosce(testo: str, modello: dict) -> bool:
    """Lo stesso tipo di documento: ci sono quasi tutte le sue righe fisse."""
    segni = set(modello["segni"])
    trovate = len(segni & {impronta(testo[i:f]) for i, f in _righe(testo) if testo[i:f].strip()})
    return trovate >= min(2, len(segni)) and trovate >= 0.6 * len(segni)


def trova(testo: str, tutti: Optional[List[dict]] = None) -> List[Tuple[int, int, str]]:
    """(inizio, fine, categoria) dei campi dei modelli che riconoscono questo testo."""
    tutti = (modelli() if tutti is None else tutti) if testo else []
    if not tutti:
        return []
    out: List[Tuple[int, int, str]] = []
    righe = _righe(testo)
    piatto = osp._piatto(testo)
    for m in tutti:
        if not riconosce(testo, m):
            continue
        for c in m["campi"]:
            for pos in _posizioni(testo, piatto, righe, c):
                v = _valore(testo, pos, c)
                if v:
                    out.append((*v, TIPI[c["tipo"]][0]))
    return out


def _posizioni(testo: str, piatto: str, righe, c: dict):
    if "etichetta" in c:
        rx = re.compile(r"(?<!\w)" + r"\s*".join(map(re.escape, re.findall(r"\w+|[^\w\s]", osp._piatto(c["etichetta"])))) + r"\s*[:.\-–=#]{0,3}[ \t]*")
        for m in rx.finditer(piatto):
            pos = m.end()
            if not testo[pos:testo.find("\n", pos) if "\n" in testo[pos:] else len(testo)].strip():      # valore a capo
                pos = len(testo) - len(testo[pos:].lstrip())
            yield pos
        return
    for n, (i, f) in enumerate(righe):
        if impronta(testo[i:f]) == c["dopo"] and testo[i:f].strip():
            k = 0
            for i2, f2 in righe[n + 1:]:
                if testo[i2:f2].strip():
                    k += 1
                    if k == c["righe"]:
                        yield i2 + len(testo[i2:f2]) - len(testo[i2:f2].lstrip())
                        break


def _valore(testo: str, pos: int, c: dict) -> Optional[Tuple[int, int]]:
    tipo = c["tipo"]
    v = osp._VALORE["persona" if tipo in osp._PERSONE else tipo if tipo in osp._VALORE else "codice"].match(testo, pos)
    if not v:
        return None
    fine = v.end()
    if c.get("fine"):
        s = re.search(r"(?i)(?<!\w)" + re.escape(c["fine"]) + r"(?!\w)", testo[v.start():fine])
        if s:
            fine = v.start() + s.start()
    valore = testo[v.start():fine].rstrip(" \t,;")
    return (v.start(), v.start() + len(valore)) if len(valore.strip()) >= 2 else None
