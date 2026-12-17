"""
Piattaforma Clin: account e abbonamenti, cruscotto d'uso, scrittura con Gemini in UE.

  python3 piattaforma/server.py                          avvia (dietro HTTPS, vedi deploy/README.md)
  python3 piattaforma/server.py admin EMAIL "NOME"       primo amministratore: stampa il collegamento per scegliere la password
  python3 piattaforma/server.py copia FILE               copia di sicurezza dell'archivio, anche a servizio acceso
  python3 piattaforma/server.py verifica                 controlla che la cache di Vertex AI sia spenta

Variabili: CLIN_ARCHIVIO (file dei dati, /dati_clin/piattaforma.db), CLIN_INDIRIZZO (https://clin.esempio.it),
PORT (8080), GOOGLE_CLOUD_PROJECT e CLIN_MODELLO (solo per la scrittura), CLIN_PROXY=1 se davanti c'e' un proxy fidato.

Ogni regola su chi vede che cosa sta in archivio.py; qui ci sono accesso, percorsi e limiti. Mai testi nei registri.
"""
from __future__ import annotations

import csv
import datetime as dt
import io
import json
import os
import re
import sqlite3
import sys
import threading
import time
import urllib.error
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
import archivio as ar  # noqa: E402
import gemini  # noqa: E402
from archivio import Errore  # noqa: E402

WEB = Path(__file__).resolve().parent / "web"
STATICI = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"), "/grafici.js": ("grafici.js", "text/javascript"),
           "/stile.css": ("stile.css", "text/css"), "/icona.svg": ("../../assets/logo.svg", "image/svg+xml"),
           "/AlbertSans.woff2": ("../../assets/AlbertSans.woff2", "font/woff2")}
CSP = "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; font-src 'self'; connect-src 'self'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
ARCHIVIO = lambda: Path(os.environ.get("CLIN_ARCHIVIO", "/dati_clin/piattaforma.db"))
INDIRIZZO = lambda: os.environ.get("CLIN_INDIRIZZO", "http://localhost:8080").rstrip("/")
MAX_BYTE = 1_000_000
_tentativi: dict = {}
_lucchetto = threading.Lock()
AVVIO = time.time()


@contextmanager
def archivio():
    db = ar.apri(ARCHIVIO())
    try:
        with db:
            yield db
    finally:
        db.close()


def frena(chiave: str, esito: bool | None = None) -> None:
    """Dopo 5 password sbagliate in 15 minuti ci si ferma, per account e per indirizzo (20)."""
    with _lucchetto:
        ora = time.time()
        for k in [k for k, v in _tentativi.items() if v[-1] < ora - 900]:
            del _tentativi[k]
        if esito is None:
            if len(_tentativi.get(chiave, [])) >= (20 if chiave.startswith("ip:") else 5):
                raise Errore("Troppi tentativi: riprovare fra 15 minuti.", 429)
        elif esito:
            _tentativi.pop(chiave, None)
        else:
            _tentativi.setdefault(chiave, []).append(ora)


def entra(corpo: dict, ip: str, tipo: str, ore: int) -> tuple:
    email, password = str(corpo.get("email", "")).strip().lower(), str(corpo.get("password", ""))[:200]
    frena("ip:" + ip); frena(email)
    with archivio() as db:
        r = db.execute("SELECT * FROM utenti WHERE email=?", (email,)).fetchone()
        if not ar.password_giusta(r and r["password"], password) or not r or r["stato"] != "attivo":
            frena("ip:" + ip, False); frena(email, False)
            if r: ar.scrivi_registro(db, None, "accesso rifiutato", email, r["struttura"])
            db.commit()
            raise Errore("Email o password errata.", 401)
        if r["totp"]:
            if not corpo.get("codice"):
                return None, {"serve_codice": True}
            passo = ar.passo_totp(r["totp"], str(corpo["codice"]), r["totp_usato"])
            if not passo:
                frena(email, False)
                raise Errore("Codice di verifica errato.", 401)
            db.execute("UPDATE utenti SET totp_usato=? WHERE id=?", (passo, r["id"]))
        elif r["ruolo"] != "utente" and not (os.environ.get("CLIN_DIMOSTRAZIONE") and INDIRIZZO().startswith("http://localhost:")):
            raise Errore("Account senza secondo fattore: chiedere un nuovo invito.", 403)
        u = ar.come_utente(r)
        if u["ruolo"] == "utente":
            ar.licenza(db, u)
        frena(email, True)
        if tipo == "web":
            ar.scrivi_registro(db, u, "accesso al cruscotto", "", u["struttura"])
        return ar.apri_sessione(db, u["id"], tipo, ore), profilo(db, u)


def profilo(db, u: dict) -> dict:
    s = db.execute("SELECT id, nome, piano, posti, scadenza, dettaglio, accordo FROM strutture WHERE id=?", (u["struttura"],)).fetchone()
    return {"id": u["id"], "nome": u["nome"], "email": u["email"], "ruolo": u["ruolo"], "permessi": u["permessi"], "persone": ar.vede_persone(db, u),
            "struttura": dict(s) if s else None}


def serve(u: dict, *permessi: str) -> None:
    if not set(permessi) <= set(u["permessi"]):
        raise Errore("Funzione non concessa a questo account.", 403)


def solo_admin(u: dict) -> None:
    if u["ruolo"] != "admin":
        raise Errore("Riservato all’amministratore.", 403)


# --------------------------------------------------------------------------- cruscotto: letture
def dati(db, u: dict, q: dict) -> dict:
    misure, per = [x for x in q.pop("misure", "").split(",") if x], [x for x in q.pop("per", "").split(",") if x]
    da, a, confronto = q.pop("da", ""), q.pop("a", ""), q.pop("confronto", "")
    r = ar.interroga(db, u, misure, per, da, a, q)
    if confronto:      # stesso numero di giorni, subito prima
        d0, d1 = dt.date.fromisoformat(da), dt.date.fromisoformat(a)
        n = (d1 - d0).days + 1
        r["prima"] = ar.interroga(db, u, misure, per, (d0 - dt.timedelta(days=n)).isoformat(), (d0 - dt.timedelta(days=1)).isoformat(), q)["righe"]
    return r


def strutture(db, u: dict, q: dict) -> dict:
    serve(u, "abbonamento")
    dove, v = ("WHERE s.id=?", [u["struttura"]]) if u["struttura"] else ("", [])
    da = (dt.date.fromisoformat(ar.oggi()) - dt.timedelta(days=29)).isoformat()
    return {"strutture": [dict(r) for r in db.execute(f"""SELECT s.*,
        (SELECT COUNT(*) FROM utenti WHERE struttura=s.id AND ruolo='utente' AND stato!='sospeso') AS usati,
        (SELECT COUNT(DISTINCT utente) FROM eventi WHERE struttura=s.id AND giorno>=?) AS attivi,
        (SELECT COUNT(*) FROM eventi WHERE struttura=s.id AND giorno>=?) AS azioni,
        (SELECT MAX(giorno) FROM eventi WHERE struttura=s.id) AS ultimo
        FROM strutture s {dove} ORDER BY s.nome""", [da, da, *v])]}


def profili(db, u: dict, q: dict) -> dict:
    """A che punto e' la personalizzazione di ogni struttura. Solo conteggi: l'elenco del personale resta sui computer dell'ospedale."""
    serve(u, "abbonamento")
    dove, v = ("WHERE s.id=?", [u["struttura"]]) if u["struttura"] else ("WHERE s.tipo!='singolo' OR p.struttura IS NOT NULL", [])
    return {"profili": [dict(r) for r in db.execute(f"""SELECT s.id, s.nome, c.creato AS collegata, p.{', p.'.join(ar.PROFILO)}, p.aggiornato
        FROM strutture s LEFT JOIN profili p ON p.struttura=s.id LEFT JOIN collegamenti c ON c.struttura=s.id {dove} ORDER BY s.nome""", v)]}


def collega_profilo(db, u: dict, c: dict) -> dict:
    serve(u, "abbonamento", "gestione")
    s = db.execute("SELECT id, nome FROM strutture WHERE id=?", (u["struttura"] or (c.get("struttura") if type(c.get("struttura")) is int else -1),)).fetchone()
    if not s:
        raise Errore("Struttura non trovata.", 404)
    ar.scrivi_registro(db, u, "codice di collegamento creato", s["nome"], s["id"])
    return {"codice": f"{INDIRIZZO()}#{ar.nuovo_collegamento(db, s['id'])}"}


def reparti(db, u: dict, q: dict) -> dict:
    serve(u, "reparti")
    dove, v = ("WHERE r.struttura=?", [u["struttura"]]) if u["struttura"] else ("", [])
    nascosti = set() if ar.vede_persone(db, u) else ar.piccoli(db, u["struttura"])
    da = (dt.date.fromisoformat(ar.oggi()) - dt.timedelta(days=29)).isoformat()
    righe = [dict(r) for r in db.execute(f"""SELECT r.id, r.nome, r.struttura, s.nome AS di,
        (SELECT COUNT(*) FROM utenti WHERE reparto=r.id AND ruolo='utente' AND stato!='sospeso') AS account,
        (SELECT COUNT(*) FROM utenti WHERE reparto=r.id AND ruolo='utente' AND stato='attivo') AS entrati,
        (SELECT COUNT(DISTINCT utente) FROM eventi WHERE reparto=r.id AND giorno>=?) AS attivi
        FROM reparti r JOIN strutture s ON s.id=r.struttura {dove} ORDER BY s.nome, r.nome""", [da, *v])]
    for r in righe:
        r["piccolo"] = r["id"] in nascosti
        if r["piccolo"]: r["attivi"] = None
    return {"reparti": righe}


def utenti(db, u: dict, q: dict) -> dict:
    serve(u, "utenti")
    dove, v = ("WHERE u.struttura=? AND u.ruolo='utente'", [u["struttura"]]) if u["struttura"] else ("", [])
    righe = [dict(r) for r in db.execute(f"""SELECT u.id, u.nome, u.email, u.ruolo, u.stato, u.struttura, s.nome AS di, u.reparto, r.nome AS reparto_nome, u.permessi, u.creato, u.visto
        FROM utenti u LEFT JOIN strutture s ON s.id=u.struttura LEFT JOIN reparti r ON r.id=u.reparto {dove} ORDER BY u.nome""", v)]
    persone = ar.vede_persone(db, u)
    uso = {r[0]: (r[1], r[2]) for r in db.execute("SELECT utente, COUNT(*), COUNT(DISTINCT giorno) FROM eventi WHERE giorno>=? AND utente IS NOT NULL GROUP BY utente",
                                                   ((dt.date.fromisoformat(ar.oggi()) - dt.timedelta(days=29)).isoformat(),))} if persone else {}
    for r in righe:
        r["permessi"] = json.loads(r["permessi"])
        if persone: r["azioni"], r["giorni"] = uso.get(r["id"], (0, 0))
        elif r["visto"]: r["visto"] = None      # l'ultimo accesso di una persona e' gia' un controllo sulla persona
    return {"utenti": righe, "persone": persone}


def registro(db, u: dict, q: dict) -> dict:
    serve(u, "registro")
    dove, v = ("WHERE struttura=?", [u["struttura"]]) if u["struttura"] else ("", [])
    if u["struttura"] and not ar.vede_persone(db, u):
        dove += " AND azione NOT LIKE 'accesso%'"
    return {"registro": [dict(r) for r in db.execute(f"SELECT quando, chi_nome, azione, oggetto FROM registro {dove} ORDER BY id DESC LIMIT 500", v)]}


def salute(db, u: dict, q: dict) -> dict:
    solo_admin(u)
    ieri = ar.adesso() - 86400
    c = db.execute("SELECT COUNT(*), SUM(esito='errore'), p95(durata) FROM chiamate WHERE quando>?", (ieri,)).fetchone()
    return {"acceso_da": int(time.time() - AVVIO), "archivio_byte": ARCHIVIO().stat().st_size, "modello": gemini.modello(),
            "scrittura": bool(os.environ.get("GOOGLE_CLOUD_PROJECT")), "chiamate": c[0], "errori": c[1] or 0, "attesa95": c[2],
            "sessioni": db.execute("SELECT COUNT(*) FROM sessioni WHERE scade>?", (ar.adesso(),)).fetchone()[0],
            "ultimo_conteggio": db.execute("SELECT MAX(quando) FROM eventi").fetchone()[0],
            "versioni": [dict(r) for r in db.execute("SELECT versione, COUNT(DISTINCT utente) AS account FROM eventi WHERE giorno>=date('now','-30 days') GROUP BY versione ORDER BY versione DESC LIMIT 12")],
            "prezzi": json.loads(ar.impostazione(db, "prezzi", "{}")), "giorni_persona": int(ar.impostazione(db, "giorni_persona", "395"))}


def esporta(db, u: dict, q: dict) -> str:
    serve(u, "esporta")
    r = dati(db, u, {k: v for k, v in q.items() if k != "confronto"})
    ar.scrivi_registro(db, u, "dati scaricati", f"{','.join(r['misure'])} per {','.join(r['per']) or 'totale'}", u["struttura"])
    out = io.StringIO()
    w = csv.writer(out, delimiter=";")
    w.writerow(r["per"] + r["misure"])
    sicuro = lambda x: "'" + x if isinstance(x, str) and x[:1] in "=+-@\t\r" else x      # niente formule in Excel
    for x in r["righe"]:
        w.writerow([sicuro(n) for n in x["nomi"]] + [round(n, 4) if isinstance(n, float) else n for n in x["valori"]])
    return "﻿" + out.getvalue()


# --------------------------------------------------------------------------- cruscotto: modifiche
def _intero(c: dict, k: str, minimo: int, massimo: int) -> int:
    v = c.get(k)
    if type(v) is not int or not minimo <= v <= massimo:
        raise Errore(f"Valore non valido: {k}.")
    return v


def salva_struttura(db, u: dict, c: dict) -> dict:
    solo_admin(u)
    nome = str(c.get("nome", "")).strip()[:160]
    try: scadenza = dt.date.fromisoformat(str(c.get("scadenza"))).isoformat()
    except ValueError: raise Errore("Scadenza non valida.")
    if not nome or c.get("tipo") not in ar.TIPI or c.get("stato") not in ar.STATI:
        raise Errore("Servono nome, tipo e stato.")
    accordo = str(c.get("accordo", "")).strip()[:300]
    if c.get("dettaglio") and len(accordo) < 5:
        raise Errore("Per mostrare l’uso delle singole persone al gestore serve il riferimento all’accordo sindacale o all’autorizzazione (art. 4 L. 300/1970).")
    v = (nome, c["tipo"], str(c.get("piano", "")).strip()[:60] or "Base", c["stato"], _intero(c, "posti", 1, 100_000), _intero(c, "canone", 0, 100_000_000),
         scadenza, _intero(c, "limite_giorno", 0, 1_000_000), int(bool(c.get("dettaglio"))), accordo)
    if c.get("id"):
        db.execute("UPDATE strutture SET nome=?,tipo=?,piano=?,stato=?,posti=?,canone=?,scadenza=?,limite_giorno=?,dettaglio=?,accordo=? WHERE id=?", (*v, c["id"]))
        i = c["id"]
    else:
        i = db.execute("INSERT INTO strutture(nome,tipo,piano,stato,posti,canone,scadenza,limite_giorno,dettaglio,accordo,creata) VALUES(?,?,?,?,?,?,?,?,?,?,?)", (*v, ar.adesso())).lastrowid
    ar.scrivi_registro(db, u, "struttura salvata", f"{nome}: {c['stato']}, {v[4]} posti, scade {scadenza}, dettaglio persone {'sì' if v[8] else 'no'}", i)
    return {"id": i}


def salva_reparto(db, u: dict, c: dict) -> dict:
    serve(u, "reparti", "gestione")
    s = u["struttura"] or c.get("struttura")
    nome = str(c.get("nome", "")).strip()[:120]
    if not nome or not db.execute("SELECT 1 FROM strutture WHERE id=?", (s,)).fetchone():
        raise Errore("Servono nome e struttura.")
    try:
        if c.get("id"):
            if not db.execute("UPDATE reparti SET nome=? WHERE id=? AND struttura=?", (nome, c["id"], s)).rowcount: raise Errore("Reparto non trovato.", 404)
        else:
            db.execute("INSERT INTO reparti(struttura,nome) VALUES(?,?)", (s, nome))
    except sqlite3.IntegrityError:
        raise Errore("Esiste già un reparto con questo nome.", 409)
    ar.scrivi_registro(db, u, "reparto salvato", nome, s)
    return {}


def _bersaglio(db, u: dict, i) -> dict:
    r = db.execute("SELECT * FROM utenti WHERE id=?", (i if type(i) is int else -1,)).fetchone()
    if not r or (u["ruolo"] != "admin" and (r["ruolo"] != "utente" or (u["struttura"] and r["struttura"] != u["struttura"]))):
        raise Errore("Account non trovato.", 404)
    return dict(r)


def salva_utente(db, u: dict, c: dict) -> dict:
    """Nuovo account (con invito) o modifica. Il gestore crea solo medici della propria struttura."""
    serve(u, "utenti", "gestione")
    if u["ruolo"] != "admin":
        c = {**c, "ruolo": "utente", "struttura": u["struttura"] or c.get("struttura"), "permessi": []}
    s, r = c.get("struttura") or None, c.get("reparto") or None
    if c.get("id"):
        x = _bersaglio(db, u, c["id"])
        ar.controlla_reparto(db, x["struttura"], r)
        permessi = [p for p in c.get("permessi") or [] if p in ar.PERMESSI] if x["ruolo"] == "gestore" else []
        db.execute("UPDATE utenti SET nome=?, reparto=?, permessi=? WHERE id=?", (str(c.get("nome") or x["nome"]).strip()[:120], r, json.dumps(permessi), x["id"]))
        ar.scrivi_registro(db, u, "account modificato", x["email"] + (f" (permessi: {', '.join(permessi)})" if x["ruolo"] == "gestore" else ""), x["struttura"])
        return {}
    i = ar.crea_utente(db, str(c.get("email", "")), str(c.get("nome", "")), str(c.get("ruolo", "")), s, r, c.get("permessi"))
    ar.scrivi_registro(db, u, "account creato", f"{c['email']} ({c['ruolo']})", s)
    return {"invito": f"{INDIRIZZO()}/#invito={ar.invita(db, i)}"}


def azione_utente(db, u: dict, c: dict) -> dict:
    serve(u, "utenti", "gestione")
    x, azione = _bersaglio(db, u, c.get("id")), c.get("azione")
    if x["id"] == u["id"]:
        raise Errore("Non si può fare sul proprio account.")
    if azione == "invito":
        if x["stato"] == "sospeso": raise Errore("Account sospeso: riattivarlo prima.")
        ar.scrivi_registro(db, u, "nuovo invito", x["email"], x["struttura"])
        return {"invito": f"{INDIRIZZO()}/#invito={ar.invita(db, x['id'])}"}
    if azione == "sospendi":
        db.execute("UPDATE utenti SET stato='sospeso' WHERE id=?", (x["id"],))
        db.execute("DELETE FROM sessioni WHERE utente=?", (x["id"],)); db.execute("DELETE FROM inviti WHERE utente=?", (x["id"],))
    elif azione == "riattiva":
        if x["ruolo"] == "utente":
            p = db.execute("SELECT posti, (SELECT COUNT(*) FROM utenti WHERE struttura=s.id AND ruolo='utente' AND stato!='sospeso') FROM strutture s WHERE id=?", (x["struttura"],)).fetchone()
            if p[1] >= p[0]: raise Errore("Posti dell’abbonamento esauriti.", 409)
        db.execute("UPDATE utenti SET stato=? WHERE id=?", ("attivo" if x["password"] else "invitato", x["id"]))
    elif azione == "cancella":      # diritto alla cancellazione: restano i conteggi, senza piu' la persona
        for t in ("eventi", "chiamate"): db.execute(f"UPDATE {t} SET utente=NULL WHERE utente=?", (x["id"],))
        db.execute("UPDATE registro SET chi=NULL, chi_nome='account cancellato' WHERE chi=?", (x["id"],))
        db.execute("UPDATE registro SET oggetto='account cancellato' WHERE oggetto LIKE ?", (f"%{x['email']}%",))
        db.execute("DELETE FROM utenti WHERE id=?", (x["id"],))
        ar.scrivi_registro(db, u, "account cancellato", f"n. {x['id']}", x["struttura"])
        return {}
    else:
        raise Errore("Azione non valida.")
    ar.scrivi_registro(db, u, {"sospendi": "account sospeso", "riattiva": "account riattivato"}[azione], x["email"], x["struttura"])
    return {}


def salva_impostazioni(db, u: dict, c: dict) -> dict:
    solo_admin(u)
    prezzi = {}
    for m in gemini.MODELLI_UE:
        p = (c.get("prezzi") or {}).get(m, [0, 0])
        if not (isinstance(p, list) and len(p) == 2 and all(isinstance(x, (int, float)) and 0 <= x < 10_000 for x in p)):
            raise Errore("Prezzi non validi.")
        prezzi[m] = p
    for k, v in (("prezzi", json.dumps(prezzi)), ("giorni_persona", str(_intero(c, "giorni_persona", 30, 1095)))):
        db.execute("INSERT INTO impostazioni VALUES(?,?) ON CONFLICT(chiave) DO UPDATE SET valore=excluded.valore", (k, v))
    ar.scrivi_registro(db, u, "impostazioni salvate")
    return {}


LETTURE = {"/api/dati": dati, "/api/strutture": strutture, "/api/profili": profili, "/api/reparti": reparti, "/api/utenti": utenti, "/api/registro": registro, "/api/salute": salute,
           "/api/avvisi": lambda db, u, q: {"avvisi": ar.avvisi(db, u)},
           "/api/coorti": lambda db, u, q: (serve(u, "utilizzo"), {"coorti": ar.coorti(db, u)})[1],
           "/api/io": lambda db, u, q: profilo(db, u)}
MODIFICHE = {"/api/strutture": salva_struttura, "/api/profili": collega_profilo, "/api/reparti": salva_reparto, "/api/utenti": salva_utente, "/api/utenti/azione": azione_utente, "/api/impostazioni": salva_impostazioni}


class Piattaforma(BaseHTTPRequestHandler):
    server_version, sys_version, protocol_version, timeout = "Clin", "", "HTTP/1.1", 60

    def log_message(self, *args) -> None:
        pass

    def _ip(self) -> str:
        if os.environ.get("CLIN_PROXY"):
            return self.headers.get("X-Forwarded-For", "").split(",")[-1].strip() or self.client_address[0]
        return self.client_address[0]

    def _manda(self, stato: int, corpo, tipo: str = "application/json", **altre: str) -> None:
        dati_ = corpo if isinstance(corpo, bytes) else (corpo if isinstance(corpo, str) else json.dumps(corpo, ensure_ascii=False)).encode()
        self.send_response(stato)
        for k, v in {"Content-Type": tipo + ("" if tipo.startswith(("font", "image")) else "; charset=utf-8"), "Content-Length": str(len(dati_)), "Cache-Control": "no-store",
                     "Content-Security-Policy": CSP, "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer",
                     "Strict-Transport-Security": "max-age=31536000", **{k.replace("_", "-"): v for k, v in altre.items()}}.items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(dati_)

    def _biscotto(self, valore: str, secondi: int) -> str:
        return f"__Host-clin={valore}; Path=/; Max-Age={secondi}; HttpOnly; Secure; SameSite=Strict"

    def _corpo(self) -> dict:
        n = self.headers.get("Content-Length", "")
        if not n.isdigit() or int(n) > MAX_BYTE:
            self.close_connection = True
            raise Errore("Richiesta troppo grande.", 413)
        grezzo = self.rfile.read(int(n))
        # un modulo su un altro sito non puo' mandare JSON: con SameSite=Strict chiude la strada alle richieste falsificate
        if self.headers.get_content_type() != "application/json":
            raise Errore("Richiesta non valida.")
        try: c = json.loads(grezzo)
        except ValueError: raise Errore("Richiesta non valida.")
        if not isinstance(c, dict): raise Errore("Richiesta non valida.")
        return c

    def _gestore(self, db) -> dict:
        m = re.search(r"(?:^|;\s*)__Host-clin=([\w-]+)", self.headers.get("Cookie", ""))
        u = ar.sessione(db, m.group(1), "web", 3600) if m else None      # un'ora senza toccare nulla: si rientra
        if not u or u["ruolo"] == "utente":
            raise Errore("Accesso necessario.", 401)
        return u

    def _clin(self, db) -> dict:
        u = ar.sessione(db, self.headers.get("Authorization", "").removeprefix("Bearer ").strip(), "clin", 30 * 86400)
        if not u:
            raise Errore("Accesso necessario.", 401)
        return u

    def _prova(self, fn) -> None:
        try:
            fn()
        except (Errore, gemini.Rifiuto) as exc:
            self._manda(exc.stato, {"error": {"message": str(exc)}})
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as exc:      # mai il contenuto nel messaggio
            print(json.dumps({"ora": ar.adesso(), "errore": type(exc).__name__, "percorso": urlsplit(self.path).path[:60]}), flush=True)
            self._manda(500, {"error": {"message": "Errore interno."}})

    def do_GET(self) -> None: self._prova(self._get)
    def do_POST(self) -> None: self._prova(self._post)

    def _get(self) -> None:
        u = urlsplit(self.path); q = dict(parse_qsl(u.query))
        if u.path in STATICI:
            nome, tipo = STATICI[u.path]
            return self._manda(200, (WEB / nome).read_bytes(), tipo)
        if u.path == "/v1/models":
            with archivio() as db:
                ar.licenza(db, self._clin(db))
            if not os.environ.get("GOOGLE_CLOUD_PROJECT"):
                raise Errore("La scrittura con Gemini non è attiva su questo servizio.", 503)
            return self._manda(200, {"object": "list", "data": [{"id": gemini.modello(), "object": "model", "regione": "eu"}]})
        csv_ = u.path == "/api/esporta"
        if not csv_ and u.path not in LETTURE:
            raise Errore("Pagina non trovata.", 404)
        with archivio() as db:
            esito = (esporta if csv_ else LETTURE[u.path])(db, self._gestore(db), q)
        if csv_:
            return self._manda(200, esito, "text/csv", Content_Disposition='attachment; filename="clin-utilizzo.csv"')
        self._manda(200, esito)

    def _post(self) -> None:
        c, p = self._corpo(), urlsplit(self.path).path
        if p == "/api/entra":
            segreto, io_ = entra(c, self._ip(), "web", 12)
            if segreto and io_["ruolo"] == "utente":
                raise Errore("Questo account serve per usare Clin: il cruscotto è per chi gestisce.", 403)
            return self._manda(200, io_, **({"Set_Cookie": self._biscotto(segreto, 12 * 3600)} if segreto else {}))
        if p == "/v1/accesso":
            segreto, io_ = entra(c, self._ip(), "clin", 90 * 24)
            return self._manda(200, {"gettone": segreto, **io_} if segreto else io_)
        if p in ("/api/invito", "/api/invito/accetta"):
            frena("ip:" + self._ip())
            with archivio() as db:
                try:
                    if p == "/api/invito":
                        r = ar.leggi_invito(db, str(c.get("invito", "")))
                        esito = {"nome": r["nome"], "email": r["email"], "ruolo": r["ruolo"], "totp": r["nuovo_totp"] if r["ruolo"] != "utente" else None}
                    else:
                        esito = {"ruolo": ar.accetta_invito(db, str(c.get("invito", "")), str(c.get("password", ""))[:200], str(c.get("codice", "")))["ruolo"]}
                except Errore:
                    frena("ip:" + self._ip(), False)
                    raise
            return self._manda(200, esito)
        if p == "/v1/chat/completions":
            return self._scrivi(c)
        altre, esito = {}, {}
        with archivio() as db:
            if p == "/v1/uso":
                esito = {"salvati": ar.salva_uso(db, self._clin(db), c.get("eventi"))}
            elif p == "/v1/profilo":
                ar.salva_profilo(db, self.headers.get("Authorization", "").removeprefix("Bearer ").strip(), c)
            elif p == "/v1/esci":
                db.execute("DELETE FROM sessioni WHERE impronta=?", (ar.impronta(self.headers.get("Authorization", "").removeprefix("Bearer ").strip()),))
            elif p == "/api/esci":
                db.execute("DELETE FROM sessioni WHERE utente=? AND tipo='web'", (self._gestore(db)["id"],))
                altre = {"Set_Cookie": self._biscotto("", 0)}
            elif p in MODIFICHE:
                esito = MODIFICHE[p](db, self._gestore(db), c)
            else:
                raise Errore("Pagina non trovata.", 404)
        self._manda(200, esito, **altre)

    def _scrivi(self, c: dict) -> None:
        if not os.environ.get("GOOGLE_CLOUD_PROJECT"):
            raise Errore("La scrittura con Gemini non è attiva su questo servizio.", 503)
        with archivio() as db:
            u = self._clin(db)
            s = ar.licenza(db, u)
            if ar.chiamate_oggi(db, s["id"]) >= s["limite_giorno"]:
                raise Errore("Limite giornaliero della struttura raggiunto.", 429)
        pronta = gemini.richiesta(c)
        inizio, esito, uso = time.monotonic(), "errore", {}
        try:
            r = gemini.genera(pronta)
            esito, uso = "ok", r["usage"]
        except urllib.error.HTTPError as exc:      # il messaggio di Google potrebbe citare il testo: passa solo lo stato
            raise Errore(f"Vertex AI: errore {exc.code}", 429 if exc.code == 429 else 502)
        except (urllib.error.URLError, TimeoutError):
            raise Errore("Vertex AI non risponde.", 502)
        finally:
            with archivio() as db:
                ar.salva_chiamata(db, u, gemini.modello(), esito, uso.get("prompt_tokens", 0), uso.get("completion_tokens", 0), int((time.monotonic() - inizio) * 1000))
        self._manda(200, r)


def _ogni_giorno() -> None:
    while True:
        try:
            with archivio() as db: ar.pulisci(db)
        except Exception as exc:
            print(json.dumps({"ora": ar.adesso(), "errore": f"pulizia: {type(exc).__name__}"}), flush=True)
        time.sleep(86400)


def avvia(porta: int, indirizzo: str = "0.0.0.0") -> None:
    gemini.modello()
    ar.prepara(ARCHIVIO())
    threading.Thread(target=_ogni_giorno, daemon=True).start()
    ThreadingHTTPServer((indirizzo, porta), Piattaforma).serve_forever()


def main(a: list) -> int:
    if a[:1] == ["admin"] and len(a) == 3:
        ar.prepara(ARCHIVIO())
        with archivio() as db:
            r = db.execute("SELECT id FROM utenti WHERE email=? AND ruolo='admin'", (a[1].strip().lower(),)).fetchone()
            i = r["id"] if r else ar.crea_utente(db, a[1], a[2], "admin", None)
            ar.scrivi_registro(db, None, "invito amministratore", a[1])
            print(f"Aprire entro 72 ore, una volta sola:\n{INDIRIZZO()}/#invito={ar.invita(db, i)}")
        return 0
    if a[:1] == ["copia"] and len(a) == 2:
        Path(a[1]).touch(mode=0o600)
        with archivio() as db, sqlite3.connect(a[1]) as out: db.backup(out)
        print(f"Copia scritta in {a[1]}")
        return 0
    if a == ["verifica"]:
        spenta = gemini.cache_spenta()
        print("Cache di Vertex AI spenta." if spenta else "ATTENZIONE: la cache di Vertex AI è accesa: spegnerla (deploy/README.md).")
        return 0 if spenta else 1
    if a:
        print(__doc__); return 2
    avvia(int(os.environ.get("PORT", "8080")))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
