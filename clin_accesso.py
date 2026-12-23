"""
Clin - accesso con l'account e licenza.

Chi usa Clin entra con il suo account e riceve una licenza firmata dal servizio. La firma si controlla
qui, sul computer: con una licenza valida Clin lavora anche senza rete (14 giorni), e una volta al giorno la rinnova da se'.
Verso il servizio partono email e password all'ingresso, poi il gettone e i conteggi d'uso (`conta`): mai testi o nomi di file.

Indirizzo del servizio e chiave pubblica stanno in accesso.json, accanto a questo file. Finche' sono vuoti l'accesso non e'
richiesto. Rimettere i nomi veri (ripristina, originale) funziona sempre, anche senza licenza: i dati sono di chi li ha.
"""
from __future__ import annotations

import base64
import datetime as dt
import hashlib
import json
import os
import re
import threading
import time
from pathlib import Path
from typing import Any, Dict, Optional

FILE = Path(__file__).resolve().parent / "accesso.json"
VERSIONE = "3.2.1"      # la stessa di extension/manifest.json
LINGUA = os.environ.get("LANG", "")[:2]      # l'app desktop ci scrive la sua


class Accesso(ValueError):
    """Manca una licenza valida. Il messaggio dice che cosa fare."""


def _casa() -> Path:
    import clin
    return Path(clin.MAP_DIR) / "accesso.json"


def servizio() -> Dict[str, str]:
    try:
        d = json.loads(FILE.read_text(encoding="utf-8"))
        return {"servizio": d["servizio"].rstrip("/"), "chiave": d["chiave"]}
    except (OSError, ValueError, KeyError, AttributeError):
        return {"servizio": "?", "chiave": ""}      # file tolto o rovinato: l'accesso resta richiesto


# --------------------------------------------------------------------------- firma ECDSA P-256 (solo verifica, nessun segreto)
_P = 0xFFFFFFFF00000001000000000000000000000000FFFFFFFFFFFFFFFFFFFFFFFF
_N = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551
_B = 0x5AC635D8AA3A93E7B3EBBD55769886BC651D06B0CC53B0F63BCE3C3E27D2604B
_G = (0x6B17D1F2E12C4247F8BCE6E563A440F277037D812DEB33A0F4A13945D898C296, 0x4FE342E2FE1A7F9B8EE7EB4A7C0F9E162BCE33576B315ECECBB6406837BF51F5)


def _somma(a, b):
    if a is None: return b
    if b is None: return a
    if a[0] == b[0]:
        if (a[1] + b[1]) % _P == 0: return None
        m = (3 * a[0] * a[0] - 3) * pow(2 * a[1], -1, _P) % _P
    else:
        m = (b[1] - a[1]) * pow(b[0] - a[0], -1, _P) % _P
    x = (m * m - a[0] - b[0]) % _P
    return x, (m * (a[0] - x) - a[1]) % _P


def _per(k: int, p):
    out = None
    while k:
        if k & 1: out = _somma(out, p)
        p, k = _somma(p, p), k >> 1
    return out


def firma_valida(chiave: bytes, dati: bytes, firma: bytes) -> bool:
    if len(chiave) != 65 or chiave[0] != 4 or len(firma) != 64:
        return False
    q = int.from_bytes(chiave[1:33], "big"), int.from_bytes(chiave[33:], "big")
    r, s = int.from_bytes(firma[:32], "big"), int.from_bytes(firma[32:], "big")
    if not (0 < r < _N and 0 < s < _N) or (q[1] ** 2 - q[0] ** 3 + 3 * q[0] - _B) % _P:
        return False
    w, e = pow(s, -1, _N), int.from_bytes(hashlib.sha256(dati).digest(), "big")
    v = _somma(_per(e * w % _N, _G), _per(r * w % _N, q))
    return v is not None and v[0] % _N == r


_da64 = lambda t: base64.urlsafe_b64decode(t + "=" * (-len(t) % 4))


def leggi(licenza: str) -> Optional[Dict[str, Any]]:
    """Contenuto della licenza se la firma e' buona (anche se scaduta), altrimenti None."""
    try:
        corpo, firma = licenza.strip().split(".")
        d = json.loads(_da64(corpo)) if firma_valida(_da64(servizio()["chiave"]), corpo.encode(), _da64(firma)) else None
        return d if isinstance(d, dict) and re.fullmatch(r"\d{4}-\d\d-\d\d", str(d.get("fino"))) else None
    except ValueError:
        return None


# --------------------------------------------------------------------------- cio' che resta sul computer
def _dati() -> Dict[str, Any]:
    import clin_settings
    try:
        return json.loads(clin_settings.read_private(_casa()))
    except (OSError, ValueError):
        return {}


def _salva(d: Dict[str, Any]) -> None:
    import clin_settings
    clin_settings.write_private(_casa(), json.dumps(d, ensure_ascii=False))


def _chiama(percorso: str, corpo: dict, gettone: str = "") -> dict:
    import urllib.error
    import urllib.request
    s = servizio()["servizio"]
    if not re.match(r"https://|http://(?:localhost|127\.0\.0\.1)(?::\d+)?$", s):
        raise Accesso("Installazione di Clin incompleta: reinstallarlo.")
    req = urllib.request.Request(s + percorso, data=json.dumps(corpo).encode(), method="POST", headers={
        "Content-Type": "application/json", "User-Agent": "clin", **({"Authorization": f"Bearer {gettone}"} if gettone else {})})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as exc:
        try: testo = json.loads(exc.read())["error"]["message"]
        except (ValueError, KeyError, TypeError): testo = "Il servizio Clin ha risposto con un errore."
        e = Accesso(testo); e.stato = exc.code      # type: ignore[attr-defined]
        raise e from None
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        raise Accesso("Servizio Clin non raggiungibile: controllare la connessione e riprovare.") from None


def serve() -> bool:
    """L'accesso e' richiesto? No finche' accesso.json e' vuoto (servizio non ancora acceso)."""
    return any(servizio().values())


def entra(email: str, password: str) -> bool:
    """Entra con l'account."""
    r = _chiama("/v1/accesso", {"email": email.strip(), "password": password})
    if not leggi(r["licenza"]):
        raise Accesso("Il servizio ha mandato una licenza che questa copia di Clin non riconosce: aggiornare Clin.")
    _salva({"gettone": r["gettone"], "licenza": r["licenza"], "provato": time.time()})
    _modelli(r.get("modelli") or [])
    return True


def _modelli(modelli: Optional[list]) -> None:
    """Tipi di documento insegnati dalla struttura, arrivati con la licenza; None li toglie (uscita)."""
    import clin_modelli
    try:
        if modelli is None:
            clin_modelli._file().unlink(missing_ok=True)
        else:
            clin_modelli.salva(modelli)
    except (OSError, ValueError):      # un modello guasto non ferma Clin: le regole e il modello restano
        pass


def registrati(email: str) -> bool:
    """Chiede l'email con il collegamento per scegliere la password. False se il servizio non manda email."""
    return bool(_chiama("/v1/registrati", {"email": email.strip()}).get("posta"))


def usa_licenza(licenza: str) -> Dict[str, Any]:
    """Licenza per server, consegnata dall'amministratore come testo."""
    d = leggi(licenza)
    if not d or d["fino"] < dt.date.today().isoformat():
        raise Accesso("Licenza non valida o scaduta: copiarla per intero.")
    _salva({"licenza": licenza.strip()})
    return d


def esci() -> None:
    global _buona_fino
    _buona_fino, d = 0.0, _dati()
    _casa().unlink(missing_ok=True)
    _modelli(None)
    if d.get("gettone"):
        try: _chiama("/v1/esci", {}, d["gettone"])
        except Accesso: pass


def licenza() -> Optional[Dict[str, Any]]:
    """La licenza in uso, rinnovata se ha piu' di un giorno; None se non c'e', e' scaduta o e' stata tolta."""
    d = {"licenza": os.environ["CLIN_LICENZA"]} if os.environ.get("CLIN_LICENZA") else _dati()
    oggi, l = dt.date.today().isoformat(), leggi(d.get("licenza", ""))
    valida = bool(l and l["fino"] >= oggi)
    # si rinnova una volta al giorno; senza rete si riprova dopo un'ora, per non rallentare ogni comando
    if d.get("gettone") and not (valida and l["dal"] >= oggi) and (not valida or time.time() - d.get("provato", 0) > 3600):
        try:
            r = _chiama("/v1/licenza", {}, d["gettone"])
            d["licenza"], l = r["licenza"], leggi(r["licenza"])
            _modelli(r.get("modelli") or [])
        except Accesso as exc:
            if getattr(exc, "stato", 0) in (401, 402, 403):      # account tolto o abbonamento finito: vale da subito
                _casa().unlink(missing_ok=True)
                _modelli(None)
                return None
        d["provato"] = time.time()
        _salva(d)
    return l if l and l["fino"] >= oggi else None


_buona_fino = 0.0      # un servizio acceso non ricontrolla la firma a ogni richiesta


def richiedi() -> None:
    """Da chiamare prima di ogni lavoro di Clin. Non fa nulla se c'e' una licenza valida."""
    global _buona_fino
    if time.time() < _buona_fino or not serve():
        return
    if licenza():
        _buona_fino = time.time() + 600
    else:
        raise Accesso("Per usare Clin bisogna fare l'accesso con il proprio account: aprire l'app Clin, oppure scrivere `clin accedi` in un terminale. "
                      "Chi non ha un account lo crea lì, gratis. Nessun documento è stato letto.")


# --------------------------------------------------------------------------- conteggi d'uso
_CODA, _INVIO = threading.Lock(), threading.Lock()


def _uso() -> Path:
    return _casa().with_name("uso.json")


def _leggi_uso() -> list:
    import clin_settings
    try:
        return json.loads(clin_settings.read_private(_uso()))
    except (OSError, ValueError):
        return []


def conta(formato: str, esito: str = "ok", canale: str = "agenti", documenti: int = 1, coperti: int = 0, aggiunti: int = 0, durata: int = 0) -> None:
    """Un utilizzo di Clin su questo computer, per il cruscotto: solo voci di un elenco chiuso e numeri. Senza account non
    parte nulla; senza rete resta in coda (200 al massimo). Un conteggio che non riesce non ferma mai il lavoro.
    shortcut: la coda e' protetta dentro un processo, non fra processi; un conteggio perso e' tollerato."""
    import clin_settings
    try:
        if not serve() or not _dati().get("gettone"):
            return
        limite = lambda n, m: max(0, min(int(n), m))
        e = {"funzione": "copertura", "canale": canale, "formato": formato, "sistema": "nessuno", "lingua": LINGUA if LINGUA in ("it", "en", "fr", "de") else "it",
             "versione": VERSIONE, "esito": esito, "documenti": limite(documenti, 1000), "coperti": limite(coperti, 100_000), "aggiunti": limite(aggiunti, 10_000),
             "durata": limite(durata, 3_600_000), "quando": int(time.time())}
        with _CODA:
            clin_settings.write_private(_uso(), json.dumps((_leggi_uso() + [e])[-200:]))
        threading.Thread(target=_spedisci).start()      # non daemon: un comando che finisce aspetta l'invio
    except Exception:
        pass


def _spedisci() -> None:
    import clin_settings
    global _buona_fino
    with _INVIO:
        coda = _leggi_uso()
        if not coda:
            return
        try:
            _chiama("/v1/uso", {"eventi": coda}, _dati().get("gettone", ""))
        except Accesso as exc:
            if getattr(exc, "stato", 0) == 401:      # account sospeso o uscito altrove: vale da subito, come al rinnovo
                _casa().unlink(missing_ok=True)
                _buona_fino = 0.0
            if getattr(exc, "stato", 0) != 400:      # rifiutati dal servizio: non si ripetono. Altrimenti si riprova al prossimo utilizzo
                return
        with _CODA:
            clin_settings.write_private(_uso(), json.dumps([x for x in _leggi_uso() if x not in coda]))


def formato_di(nome: str) -> str:
    """La voce del cruscotto per un documento, dalla sola estensione."""
    est = Path(nome).suffix.lower()
    return next((f for f, s in (("PDF", ".pdf"), ("Word", ".docx .doc .pptx .rtf"), ("Excel", ".xlsx .xls .xlsm .ods"), ("TIFF", ".tif .tiff"), ("foto", ".jpg .jpeg .png .heic .webp"),
                                ("tabella", ".csv .tsv .sav .zsav .por .dta .sas7bdat .xpt")) if est in s.split()), "testo")
