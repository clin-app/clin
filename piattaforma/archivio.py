"""
Archivio della piattaforma Clin: strutture, reparti, account, permessi, conteggi d'uso, registro delle azioni.

Privacy per costruzione: un conteggio d'uso puo' contenere solo le voci elencate in VOCI e numeri interi. Testi, nomi
di file, indirizzi di pagine e conversazioni non hanno una colonna in cui finire.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import json
import re
import secrets
import sqlite3
import time
from pathlib import Path
from typing import Any, Dict, List, Optional
from zoneinfo import ZoneInfo

ROMA = ZoneInfo("Europe/Rome")
SCHEMA = """
CREATE TABLE IF NOT EXISTS strutture(
  id INTEGER PRIMARY KEY, nome TEXT NOT NULL, tipo TEXT NOT NULL, piano TEXT NOT NULL, stato TEXT NOT NULL,
  posti INTEGER NOT NULL, canone INTEGER NOT NULL, scadenza TEXT NOT NULL, limite_giorno INTEGER NOT NULL,
  dettaglio INTEGER NOT NULL DEFAULT 0, accordo TEXT NOT NULL DEFAULT '', creata INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS reparti(
  id INTEGER PRIMARY KEY, struttura INTEGER NOT NULL REFERENCES strutture(id), nome TEXT NOT NULL, UNIQUE(struttura, nome));
CREATE TABLE IF NOT EXISTS utenti(
  id INTEGER PRIMARY KEY, email TEXT NOT NULL UNIQUE, nome TEXT NOT NULL, ruolo TEXT NOT NULL,
  struttura INTEGER REFERENCES strutture(id), reparto INTEGER REFERENCES reparti(id), permessi TEXT NOT NULL DEFAULT '[]',
  password TEXT, totp TEXT, totp_usato INTEGER NOT NULL DEFAULT 0, stato TEXT NOT NULL, creato INTEGER NOT NULL, visto INTEGER);
CREATE TABLE IF NOT EXISTS inviti(impronta TEXT PRIMARY KEY, utente INTEGER NOT NULL REFERENCES utenti(id) ON DELETE CASCADE, totp TEXT, scade INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS sessioni(
  impronta TEXT PRIMARY KEY, utente INTEGER NOT NULL REFERENCES utenti(id) ON DELETE CASCADE, tipo TEXT NOT NULL, vista INTEGER NOT NULL, scade INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS eventi(
  id INTEGER PRIMARY KEY, quando INTEGER NOT NULL, giorno TEXT NOT NULL, ora INTEGER NOT NULL, struttura INTEGER NOT NULL,
  reparto INTEGER, utente INTEGER, funzione TEXT, canale TEXT, formato TEXT, sistema TEXT, lingua TEXT, versione TEXT, esito TEXT,
  documenti INTEGER, coperti INTEGER, aggiunti INTEGER, scoperti INTEGER, allarmi INTEGER, durata INTEGER);
CREATE INDEX IF NOT EXISTS eventi_s ON eventi(struttura, giorno);
CREATE INDEX IF NOT EXISTS eventi_g ON eventi(giorno);
CREATE TABLE IF NOT EXISTS chiamate(
  id INTEGER PRIMARY KEY, quando INTEGER NOT NULL, giorno TEXT NOT NULL, ora INTEGER NOT NULL, struttura INTEGER NOT NULL,
  reparto INTEGER, utente INTEGER, modello TEXT, esito TEXT, gettoni_in INTEGER, gettoni_out INTEGER, durata INTEGER, costo REAL);
CREATE INDEX IF NOT EXISTS chiamate_s ON chiamate(struttura, giorno);
CREATE TABLE IF NOT EXISTS registro(id INTEGER PRIMARY KEY, quando INTEGER NOT NULL, chi INTEGER, chi_nome TEXT NOT NULL, struttura INTEGER, azione TEXT NOT NULL, oggetto TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS collegamenti(struttura INTEGER PRIMARY KEY REFERENCES strutture(id), impronta TEXT NOT NULL UNIQUE, creato INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS profili(
  struttura INTEGER PRIMARY KEY REFERENCES strutture(id), persone INTEGER NOT NULL, sedi INTEGER NOT NULL, campi INTEGER NOT NULL, esempi INTEGER NOT NULL,
  verificati INTEGER NOT NULL, prima INTEGER NOT NULL, dopo INTEGER NOT NULL, adattato INTEGER NOT NULL, aggiornato INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS impostazioni(chiave TEXT PRIMARY KEY, valore TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS modelli(
  id INTEGER PRIMARY KEY, struttura INTEGER NOT NULL REFERENCES strutture(id) ON DELETE CASCADE, nome TEXT NOT NULL, dati TEXT NOT NULL,
  autore TEXT NOT NULL, aggiornato INTEGER NOT NULL, UNIQUE(struttura, nome));
"""

# Cosa un account gestore puo' vedere: lo decide l'amministratore, voce per voce e, dentro le voci con numeri, misura per misura (MISURE)
PERMESSI = {
    "utilizzo": "Quanto e quando si usa Clin", "reparti": "Confronto fra reparti", "sistemi": "IA usate, tempi, errori",
    "qualita": "Correzioni dei medici e avvisi", "utenti": "Elenco degli account", "gestione": "Invitare e sospendere account",
    "abbonamento": "Piano, posti e scadenza", "costi": "Costi dell’IA", "esporta": "Scaricare i dati", "registro": "Registro delle azioni",
    "ottimizzazione": "Insegnare a Clin i documenti della struttura",
}
RUOLI = ("admin", "gestore", "utente")
TIPI = ("ospedale", "ambulatorio", "singolo")
STATI = ("prova", "attiva", "sospesa")
EMAIL = r"[^@\s,;<>\"]{1,64}@[^@\s,;<>\"]+\.[^@\s,;<>\"]{2,}"
PICCOLO = 5      # reparto con meno account: i suoi numeri descriverebbero singole persone

VOCI = {
    "funzione": {"copertura", "scrittura", "modifica", "ricerca"},
    "canale": {"barra", "chat", "computer", "web", "agenti"},
    "formato": {"testo", "pagina", "PDF", "foto", "Word", "Excel", "tabella", "TIFF", "misto"},
    "sistema": {"gemini_ue", "claude", "chatgpt", "gemini", "copilot", "mistral", "locale", "ospedale", "nessuno"},
    "lingua": {"it", "en", "fr", "de"},
    "esito": {"ok", "errore", "annullato"},
}
NUMERI = {"documenti": 1000, "coperti": 100_000, "aggiunti": 10_000, "scoperti": 10_000, "allarmi": 1000, "durata": 3_600_000}

# misura -> (tabella, espressione SQL, permesso)
OK = "esito='ok'"      # un lavoro annullato o non riuscito si conta fra gli utilizzi, ma non ha protetto nulla
MISURE = {
    "azioni": ("eventi", "COUNT(*)", "utilizzo"), "documenti": ("eventi", f"SUM(documenti*({OK}))", "utilizzo"),
    "coperti": ("eventi", f"SUM(coperti*({OK}))", "utilizzo"), "attivi": ("eventi", "COUNT(DISTINCT utente)", "utilizzo"),
    "scritti": ("eventi", "SUM(funzione='scrittura' AND esito='ok')", "utilizzo"),
    "durata": ("eventi", "AVG(durata)/1000.0", "sistemi"), "errori": ("eventi", "100.0*AVG(esito='errore')", "sistemi"),
    "annullati": ("eventi", "100.0*AVG(esito='annullato')", "qualita"),
    "aggiunti": ("eventi", f"SUM(aggiunti*({OK}))", "qualita"), "scoperti": ("eventi", f"SUM(scoperti*({OK}))", "qualita"), "allarmi": ("eventi", f"SUM(allarmi*({OK}))", "qualita"),
    # dei dati coperti o rimessi in chiaro, quanti Clin aveva gia' deciso bene da sola («coperti» comprende gli aggiunti a mano)
    "precisione": ("eventi", f"100.0*SUM(MAX(coperti-aggiunti,0)*({OK}))/NULLIF(SUM((MAX(coperti,aggiunti)+scoperti)*({OK})),0)", "qualita"),
    "chiamate": ("chiamate", "COUNT(*)", "sistemi"), "gettoni_in": ("chiamate", "SUM(gettoni_in)", "sistemi"),
    "gettoni_out": ("chiamate", "SUM(gettoni_out)", "sistemi"), "attesa": ("chiamate", "AVG(durata)/1000.0", "sistemi"),
    "attesa95": ("chiamate", "p95(durata)/1000.0", "sistemi"), "chiamate_errore": ("chiamate", "100.0*AVG(esito='errore')", "sistemi"),
    "costo": ("chiamate", "SUM(costo)", "costi"),
}
DIMENSIONI = {
    "giorno": "giorno", "settimana": "date(giorno,'weekday 0','-6 days')", "mese": "substr(giorno,1,7)", "ora": "ora",
    "giorno_settimana": "(CAST(strftime('%w',giorno) AS INTEGER)+6)%7", "struttura": "struttura", "reparto": "COALESCE(reparto,0)", "utente": "utente",
    **{v: v for v in VOCI}, "versione": "versione", "modello": "modello",
}
SOLO_EVENTI, SOLO_CHIAMATE = set(VOCI) - {"esito"} | {"versione"}, {"modello"}


class Errore(Exception):
    def __init__(self, messaggio: str, stato: int = 400):
        super().__init__(messaggio)
        self.stato = stato


class _P95:
    def __init__(self): self.v = []
    def step(self, x):
        if x is not None: self.v.append(x)
    def finalize(self):
        return sorted(self.v)[max(0, -(-len(self.v) * 95 // 100) - 1)] if self.v else None


def apri(percorso: Path) -> sqlite3.Connection:
    # shortcut: un file SQLite su un disco in UE regge migliaia di account; con piu' server serve PostgreSQL
    db = sqlite3.connect(percorso, timeout=15)
    db.row_factory = sqlite3.Row
    db.create_aggregate("p95", 1, _P95)
    db.execute("PRAGMA foreign_keys=ON")
    return db


def prepara(percorso: Path) -> None:
    percorso.parent.mkdir(parents=True, exist_ok=True)
    percorso.touch(mode=0o600)
    db = apri(percorso)
    db.execute("PRAGMA journal_mode=WAL")
    db.executescript(SCHEMA)
    db.execute("UPDATE utenti SET totp=NULL WHERE totp IS NOT NULL")      # si entra con email e password soltanto, per tutti
    db.commit()
    db.close()


adesso = lambda: int(time.time())
oggi = lambda: dt.datetime.now(ROMA).date().isoformat()
impronta = lambda segreto: hashlib.sha256(segreto.encode()).hexdigest()


def scrivi_registro(db, chi: Optional[dict], azione: str, oggetto: str = "", struttura: Optional[int] = None) -> None:
    db.execute("INSERT INTO registro(quando,chi,chi_nome,struttura,azione,oggetto) VALUES(?,?,?,?,?,?)",
               (adesso(), chi and chi["id"], chi["email"] if chi else "sistema", struttura, azione, oggetto))


# --------------------------------------------------------------------------- password
def cifra(password: str) -> str:
    if len(password) < 12:
        raise Errore("La password deve avere almeno 12 caratteri.")
    sale = secrets.token_bytes(16)
    return sale.hex() + ":" + hashlib.scrypt(password.encode(), salt=sale, n=2**15, r=8, p=1, maxmem=2**26).hex()


_FINTA = "00" * 16 + ":" + "00" * 64


def password_giusta(salvata: Optional[str], password: str) -> bool:
    sale, atteso = (salvata or _FINTA).split(":")      # account inesistente: stesso tempo di risposta
    return hmac.compare_digest(hashlib.scrypt(password.encode(), salt=bytes.fromhex(sale), n=2**15, r=8, p=1, maxmem=2**26).hex(), atteso)


# --------------------------------------------------------------------------- account
def concessi(scelti: Any) -> List[str]:
    """Voci e singole misure concesse a un gestore. Una voce senza misure indicate le vale tutte; una misura porta con se' la
    sua voce. Con misure indicate, quelle che Clin aggiungera' in futuro restano chiuse finche' non si concedono."""
    s = {p for p in scelti or [] if isinstance(p, str) and (p in PERMESSI or p in MISURE)}
    for voce in {v[2] for v in MISURE.values()}:
        sue = {m for m, v in MISURE.items() if v[2] == voce}
        if s & sue: s.add(voce)
        elif voce in s: s |= sue
    return [p for p in (*PERMESSI, *MISURE) if p in s]


def come_utente(riga) -> dict:
    u = dict(riga)
    u["permessi"] = [*PERMESSI, *MISURE] if u["ruolo"] == "admin" else concessi(json.loads(u["permessi"]))
    return u


def invita(db, utente: int, ore: int = 72) -> str:
    """Collegamento usa e getta con cui la persona sceglie da se' la password. Annulla i precedenti."""
    segreto = secrets.token_urlsafe(32)
    db.execute("DELETE FROM inviti WHERE utente=?", (utente,))
    db.execute("INSERT INTO inviti VALUES(?,?,NULL,?)", (impronta(segreto), utente, adesso() + ore * 3600))
    return segreto


def apri_invito(db, segreto: str) -> dict:
    return leggi_invito(db, segreto)


def leggi_invito(db, segreto: str) -> dict:
    r = db.execute("SELECT u.* FROM inviti i JOIN utenti u ON u.id=i.utente WHERE i.impronta=? AND i.scade>?", (impronta(segreto), adesso())).fetchone()
    if not r or r["stato"] == "sospeso":
        raise Errore("Invito scaduto o già usato: chiederne uno nuovo.", 404)
    return dict(r)


def accetta_invito(db, segreto: str, password: str) -> dict:
    u = leggi_invito(db, segreto)
    db.execute("UPDATE utenti SET password=?, totp=NULL, stato='attivo' WHERE id=?", (cifra(password), u["id"]))
    db.execute("DELETE FROM inviti WHERE utente=?", (u["id"],))
    db.execute("DELETE FROM sessioni WHERE utente=?", (u["id"],))
    scrivi_registro(db, u, "password impostata", u["email"], u["struttura"])
    return u


def crea_utente(db, email: str, nome: str, ruolo: str, struttura: Optional[int], reparto: Optional[int] = None, permessi: Optional[list] = None) -> int:
    email = email.strip().lower()
    if not re.fullmatch(EMAIL, email) or not nome.strip() or ruolo not in RUOLI:
        raise Errore("Servono nome, email valida e ruolo.")
    if ruolo == "utente" and not struttura:
        raise Errore("Scegliere la struttura dell’account.")
    controlla_reparto(db, struttura, reparto)
    if struttura and ruolo == "utente":
        posti = db.execute("SELECT posti, (SELECT COUNT(*) FROM utenti WHERE struttura=s.id AND ruolo='utente' AND stato!='sospeso') AS usati FROM strutture s WHERE id=?", (struttura,)).fetchone()
        if not posti or posti["usati"] >= posti["posti"]:
            raise Errore("Posti dell’abbonamento esauriti.", 409)
    try:
        return db.execute("INSERT INTO utenti(email,nome,ruolo,struttura,reparto,permessi,stato,creato) VALUES(?,?,?,?,?,?,'invitato',?)",
                          (email, nome.strip()[:120], ruolo, struttura, reparto, json.dumps(concessi(permessi)), adesso())).lastrowid
    except sqlite3.IntegrityError:
        raise Errore("Esiste già un account con questa email.", 409)


def abilita(db, struttura: int, righe: Any, crea_reparti: bool, admin: bool = False) -> dict:
    """Elenco di persone (email, nome, reparto) da abilitare in una volta. Tutto o niente sui posti; chi c'e' gia' resta com'e'."""
    if not isinstance(righe, list) or not 0 < len(righe) <= 5000 or not all(isinstance(r, dict) for r in righe):
        raise Errore("Elenco non valido: da 1 a 5000 persone.")
    s = db.execute("SELECT posti, (SELECT COUNT(*) FROM utenti WHERE struttura=s.id AND ruolo='utente' AND stato!='sospeso') AS usati FROM strutture s WHERE id=?", (struttura,)).fetchone()
    if not s:
        raise Errore("Scegliere la struttura.", 404)
    nuove, sposta, errate, gia = {}, {}, [], 0
    libero = admin and int(impostazione(db, "libera", "0"))      # chi usava Clin gratuito passa alla struttura, ma solo se lo decide l'amministratore
    for r in righe:
        email = str(r.get("email", "")).strip().lower()
        if not re.fullmatch(EMAIL, email):
            errate.append(email[:80])
        elif x := db.execute("SELECT id, struttura FROM utenti WHERE email=?", (email,)).fetchone():
            if libero and x["struttura"] == libero and struttura != libero:
                sposta[x["id"]] = r
            else:
                gia += 1
        else:
            nuove.setdefault(email, r)
    liberi = s["posti"] - s["usati"]
    if len(nuove) + len(sposta) > liberi:
        raise Errore(f"Le persone nuove sono {len(nuove) + len(sposta)}, i posti liberi {max(0, liberi)}. Nessuna è stata aggiunta.", 409)
    reparti = {r["nome"].casefold(): r["id"] for r in db.execute("SELECT id, nome FROM reparti WHERE struttura=?", (struttura,))}
    creati = []
    for chi, r in [*nuove.items(), *sposta.items()]:
        rep, nome = " ".join(str(r.get("reparto") or "").split())[:120], " ".join(str(r.get("nome") or "").split()) or str(chi).split("@")[0]
        if rep and rep.casefold() not in reparti and crea_reparti:
            reparti[rep.casefold()] = db.execute("INSERT INTO reparti(struttura,nome) VALUES(?,?)", (struttura, rep)).lastrowid
        if chi in sposta:
            db.execute("UPDATE utenti SET struttura=?, reparto=? WHERE id=?", (struttura, reparti.get(rep.casefold()), chi))
        else:
            creati.append({"id": crea_utente(db, chi, nome, "utente", struttura, reparti.get(rep.casefold())), "email": chi, "nome": nome})
    return {"creati": creati, "gia": gia, "spostati": len(sposta), "errate": errate}


def controlla_reparto(db, struttura: Optional[int], reparto: Optional[int]) -> None:
    if reparto and not db.execute("SELECT 1 FROM reparti WHERE id=? AND struttura IS ?", (reparto, struttura)).fetchone():
        raise Errore("Reparto di un’altra struttura.")


def apri_sessione(db, utente: int, tipo: str, ore: int) -> str:
    segreto = secrets.token_urlsafe(32)
    db.execute("DELETE FROM sessioni WHERE scade<?", (adesso(),))
    db.execute("INSERT INTO sessioni VALUES(?,?,?,?,?)", (impronta(segreto), utente, tipo, adesso(), adesso() + ore * 3600))
    db.execute("UPDATE utenti SET visto=? WHERE id=?", (adesso(), utente))
    return segreto


def sessione(db, segreto: str, tipo: str, inattiva: int) -> Optional[dict]:
    """Account della sessione, se valida: non scaduta, non ferma da troppo, account attivo."""
    k = impronta(segreto)
    r = db.execute("SELECT u.*, s.vista FROM sessioni s JOIN utenti u ON u.id=s.utente WHERE s.impronta=? AND s.tipo=? AND s.scade>? AND s.vista>? AND u.stato='attivo'",
                   (k, tipo, adesso(), adesso() - inattiva)).fetchone()
    if not r:
        return None
    if adesso() - r["vista"] > 60:
        db.execute("UPDATE sessioni SET vista=? WHERE impronta=?", (adesso(), k))
        db.execute("UPDATE utenti SET visto=? WHERE id=?", (adesso(), r["id"]))
    return come_utente(r)


def licenza(db, utente: dict) -> dict:
    s = db.execute("SELECT * FROM strutture WHERE id=?", (utente["struttura"],)).fetchone()
    if not s or s["stato"] == "sospesa" or s["scadenza"] < oggi():
        raise Errore("Abbonamento non attivo: rivolgersi al gestore della struttura.", 402)
    return dict(s)


# --------------------------------------------------------------------------- modelli di documento
# Dove guardare in un tipo di documento della struttura, insegnato su esempi letti sul computer di chi insegna: qui arrivano
# solo etichette e impronte delle righe fisse (clin_modelli.valido), mai i documenti.
def insegna(u: dict) -> bool:
    return u["ruolo"] == "admin" or (u["ruolo"] == "gestore" and bool(u["struttura"]) and "ottimizzazione" in u["permessi"])


def modelli(db, struttura: Optional[int]) -> List[dict]:
    """I modelli che le copie di Clin della struttura ricevono con la licenza."""
    return [json.loads(r[0]) for r in db.execute("SELECT dati FROM modelli WHERE struttura=? ORDER BY nome", (struttura,))] if struttura else []


def salva_modello(db, u: dict, struttura: Any, modello: Any) -> dict:
    import clin_modelli
    if not insegna(u):
        raise Errore("Solo chi amministra Clin per la struttura insegna i documenti.", 403)
    if u["ruolo"] != "admin":
        struttura = u["struttura"]
    s = db.execute("SELECT id, nome FROM strutture WHERE id=?", (struttura if type(struttura) is int else -1,)).fetchone()
    if not s:
        raise Errore("Scegliere la struttura.", 404)
    try:
        m = clin_modelli.valido(modello)
    except ValueError as exc:
        raise Errore(str(exc))
    if db.execute("SELECT COUNT(*) FROM modelli WHERE struttura=? AND nome!=?", (s["id"], m["nome"])).fetchone()[0] >= 50:
        raise Errore("Già 50 tipi di documento per questa struttura: toglierne qualcuno dal cruscotto.")
    db.execute("INSERT INTO modelli(struttura,nome,dati,autore,aggiornato) VALUES(?,?,?,?,?) ON CONFLICT(struttura,nome) DO UPDATE SET dati=excluded.dati, autore=excluded.autore, aggiornato=excluded.aggiornato",
               (s["id"], m["nome"], json.dumps(m, ensure_ascii=False), u["email"], adesso()))
    scrivi_registro(db, u, "modello di documento salvato", m["nome"], s["id"])
    return {"nome": m["nome"], "struttura": s["nome"], "campi": len(m["campi"])}


# --------------------------------------------------------------------------- conteggi d'uso
def _momento(quando: int) -> tuple:
    t = dt.datetime.fromtimestamp(quando, ROMA)
    return quando, t.date().isoformat(), t.hour


def salva_uso(db, utente: dict, eventi: Any) -> int:
    """Conteggi mandati da Clin. Una voce non prevista fa rifiutare tutto: cosi' un testo non puo' entrare per sbaglio."""
    if not isinstance(eventi, list) or not 0 < len(eventi) <= 200:
        raise Errore("Elenco di conteggi non valido.")
    struttura = utente["struttura"] or (libera(db) or {}).get("id")
    if not struttura:      # amministratore o collaboratore senza una struttura: il suo uso non appartiene a nessun cliente
        return 0
    campi = ["funzione", "canale", "formato", "sistema", "lingua", "versione", "esito", *NUMERI]
    righe = []
    for e in eventi:
        if not isinstance(e, dict) or set(e) - set(campi) - {"quando"}:
            raise Errore("Conteggio con voci non previste.")
        for k, ammessi in VOCI.items():
            if not isinstance(e.get(k), str) or e[k] not in ammessi:
                raise Errore(f"Valore non previsto: {k}.")
        if not re.fullmatch(r"\d{1,3}(\.\d{1,3}){1,3}", str(e.get("versione", ""))):
            raise Errore("Valore non previsto: versione.")
        for k, massimo in NUMERI.items():
            if type(e.get(k, 0)) is not int or not 0 <= e.get(k, 0) <= massimo:
                raise Errore(f"Valore non previsto: {k}.")
        quando = e.get("quando", adesso())
        if type(quando) is not int or not adesso() - 30 * 86400 <= quando <= adesso() + 300:
            raise Errore("Valore non previsto: quando.")
        righe.append((*_momento(quando), struttura, utente["reparto"], utente["id"], *(e.get(k, 0) if k in NUMERI else e[k] for k in campi)))
    db.executemany(f"INSERT INTO eventi(quando,giorno,ora,struttura,reparto,utente,{','.join(campi)}) VALUES({','.join('?' * (6 + len(campi)))})", righe)
    return len(righe)


# personalizzazione di Clin su una struttura: solo quanti, mai quali. «prima» e «dopo» sono dati coperti ogni mille
PROFILO = {"persone": 1_000_000, "sedi": 10_000, "campi": 10_000, "esempi": 10_000, "verificati": 10_000, "prima": 1000, "dopo": 1000, "adattato": 1}


def nuovo_collegamento(db, struttura: int) -> str:
    """Codice con cui il computer dell'ospedale manda i numeri del suo profilo. Uno per struttura: il nuovo annulla il vecchio."""
    segreto = secrets.token_urlsafe(24)
    db.execute("INSERT INTO collegamenti VALUES(?,?,?) ON CONFLICT(struttura) DO UPDATE SET impronta=excluded.impronta, creato=excluded.creato", (struttura, impronta(segreto), adesso()))
    return segreto


def salva_profilo(db, segreto: str, corpo: dict) -> None:
    r = db.execute("SELECT c.struttura FROM collegamenti c JOIN strutture s ON s.id=c.struttura WHERE c.impronta=? AND s.stato!='sospesa'", (impronta(segreto),)).fetchone()
    if not r:
        raise Errore("Codice di collegamento non valido.", 401)
    if set(corpo) != set(PROFILO) or any(type(v) is not int or not 0 <= v <= PROFILO[k] for k, v in corpo.items()):
        raise Errore("Profilo con voci non previste.")
    db.execute(f"INSERT OR REPLACE INTO profili(struttura,{','.join(PROFILO)},aggiornato) VALUES({','.join('?' * (len(PROFILO) + 2))})",
               (r["struttura"], *(corpo[k] for k in PROFILO), adesso()))


def salva_chiamata(db, utente: dict, modello: str, esito: str, entrati: int, usciti: int, durata: int) -> None:
    p = json.loads(impostazione(db, "prezzi", "{}")).get(modello, [0, 0])      # euro per milione di gettoni
    db.execute("INSERT INTO chiamate(quando,giorno,ora,struttura,reparto,utente,modello,esito,gettoni_in,gettoni_out,durata,costo) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
               (*_momento(adesso()), utente["struttura"], utente["reparto"], utente["id"], modello, esito, entrati, usciti, durata, (entrati * p[0] + usciti * p[1]) / 1e6))


def chiamate_oggi(db, struttura: int) -> int:
    return db.execute("SELECT COUNT(*) FROM chiamate WHERE struttura=? AND giorno=?", (struttura, oggi())).fetchone()[0]


def impostazione(db, chiave: str, predefinita: str = "") -> str:
    r = db.execute("SELECT valore FROM impostazioni WHERE chiave=?", (chiave,)).fetchone()
    return r[0] if r else predefinita


def pulisci(db) -> None:
    """Dopo i giorni previsti i conteggi restano, ma non sono piu' collegati alla persona; il registro dura due anni."""
    limite = (dt.date.fromisoformat(oggi()) - dt.timedelta(days=int(impostazione(db, "giorni_persona", "395")))).isoformat()
    for tabella in ("eventi", "chiamate"):
        db.execute(f"UPDATE {tabella} SET utente=NULL WHERE giorno<? AND utente IS NOT NULL", (limite,))
    db.execute("DELETE FROM registro WHERE quando<?", (adesso() - 730 * 86400,))
    db.execute("DELETE FROM inviti WHERE scade<?", (adesso(),))
    # registrazioni libere mai completate: magari l'email l'ha scritta qualcun altro
    db.execute("DELETE FROM utenti WHERE stato='invitato' AND struttura=? AND creato<?", (int(impostazione(db, "libera", "0")), adesso() - 14 * 86400))


# --------------------------------------------------------------------------- registrazione aperta a tutti
LIBERA_AL_GIORNO = 250      # account nuovi al giorno: sotto il limite dei servizi di posta gratuiti


def libera(db) -> Optional[dict]:
    """La struttura «Clin gratuito», dove finisce chi si registra da se'. None se e' spenta, sospesa o scaduta."""
    r = db.execute("SELECT * FROM strutture WHERE id=? AND stato!='sospesa' AND scadenza>=?", (int(impostazione(db, "libera", "0")), oggi())).fetchone()
    return dict(r) if r else None


def apri_a_tutti(db) -> None:
    """Crea la struttura una volta sola. Poi la governa l'amministratore: sospenderla o farla scadere chiude l'uso gratuito."""
    if impostazione(db, "libera"):
        return
    i = db.execute("INSERT INTO strutture(nome,tipo,piano,stato,posti,canone,scadenza,limite_giorno,creata) VALUES('Clin gratuito','singolo','Gratuito','attiva',100000,0,'2099-12-31',0,?)", (adesso(),)).lastrowid
    db.execute("INSERT INTO impostazioni VALUES('libera',?)", (str(i),))


def registra_libero(db, email: str) -> Optional[int]:
    s = libera(db)
    if not s:
        return None
    if db.execute("SELECT COUNT(*) FROM utenti WHERE struttura=? AND creato>?", (s["id"], adesso() - 86400)).fetchone()[0] >= LIBERA_AL_GIORNO:
        raise Errore("Troppe registrazioni oggi: riprovare domani.", 429)
    return crea_utente(db, email, email.split("@")[0], "utente", s["id"])


# --------------------------------------------------------------------------- domande sui dati
def piccoli(db, struttura: Optional[int] = None) -> set:
    """Reparti (0 = senza reparto) da mostrare solo insieme. Il gruppo deve avere almeno PICCOLO account: se no un reparto
    piccolo da solo resterebbe riconoscibile, anche per differenza dal totale, e allora vi entra anche il successivo."""
    gruppi: Dict[int, list] = {}
    for s, r, n in db.execute("""SELECT r.struttura, r.id, (SELECT COUNT(*) FROM utenti WHERE reparto=r.id AND ruolo='utente') FROM reparti r
                                 UNION ALL SELECT struttura, 0, COUNT(*) FROM utenti WHERE reparto IS NULL AND ruolo='utente' GROUP BY struttura"""):
        if not struttura or s == struttura:
            gruppi.setdefault(s, []).append((n, r))
    out = set()
    for g in gruppi.values():
        insieme = 0
        for n, r in sorted(g):
            if n >= PICCOLO and (not insieme or insieme >= PICCOLO):
                break
            out.add(r); insieme += n
    return out


def vede_persone(db, chi: dict) -> bool:
    """Uso della singola persona: l'amministratore si'; il gestore solo se la struttura ha confermato l'accordo (art. 4 L. 300/1970)."""
    if chi["ruolo"] == "admin":
        return True
    if not chi["struttura"] or "utenti" not in chi["permessi"]:
        return False
    s = db.execute("SELECT dettaglio, accordo FROM strutture WHERE id=?", (chi["struttura"],)).fetchone()
    return bool(s and s["dettaglio"] and s["accordo"])


def interroga(db, chi: dict, misure: List[str], per: List[str], da: str, a: str, filtri: Dict[str, str]) -> Dict[str, Any]:
    """Cuore del cruscotto: misure × dimensioni nel periodo. Ogni limite di ruolo, struttura e permesso si applica qui."""
    if not misure or len(per) > 2 or any(m not in MISURE for m in misure) or any(d not in DIMENSIONI for d in per):
        raise Errore("Domanda non valida.")
    tabelle = {MISURE[m][0] for m in misure}
    if len(tabelle) != 1:
        raise Errore("Misure di archivi diversi: chiederle separatamente.")
    tabella = tabelle.pop()
    fuori = SOLO_EVENTI if tabella == "chiamate" else SOLO_CHIAMATE
    try:
        if dt.date.fromisoformat(a) < dt.date.fromisoformat(da): raise ValueError
    except ValueError:
        raise Errore("Periodo non valido.")
    servono = {MISURE[m][2] for m in misure} | set(misure)
    usate = set(per) | set(filtri)
    if "esito" in usate: servono |= {"chiamate_errore"} if tabella == "chiamate" else {"errori", "annullati"}      # direbbe le stesse cose
    if usate & fuori:
        raise Errore("Questa suddivisione non vale per la misura scelta.")
    if "reparto" in usate: servono.add("reparti")
    if "utente" in usate: servono.add("utenti")
    if not servono <= set(chi["permessi"]):
        raise Errore("Dati non concessi a questo account.", 403)
    if "utente" in usate and not vede_persone(db, chi):
        raise Errore("Il dettaglio per persona non è attivo per questa struttura.", 403)
    dove, valori = ["giorno BETWEEN ? AND ?"], [da, a]
    if chi["struttura"]:
        dove.append("struttura=?"); valori.append(chi["struttura"])
    nascosti = set() if vede_persone(db, chi) else piccoli(db, chi["struttura"])
    for k, v in filtri.items():
        if k not in DIMENSIONI:
            raise Errore("Filtro non valido.")
        if k == "reparto" and (not v.isdigit() or int(v) in nascosti):
            raise Errore("Reparto con pochi account: i numeri descriverebbero singole persone.", 403)
        dove.append(f"{DIMENSIONI[k]}=?"); valori.append(int(v) if v.isdigit() else v)
    espressioni = []
    for d in per:
        e = DIMENSIONI[d]
        if d == "reparto" and nascosti:
            e = f"CASE WHEN {e} IN ({','.join(map(str, sorted(nascosti)))}) THEN -1 ELSE {e} END"
        espressioni.append(e)
    scelte = [f"{e} AS d{i}" for i, e in enumerate(espressioni)] + [f"{MISURE[m][1]} AS m{i}" for i, m in enumerate(misure)]
    sql = f"SELECT {', '.join(scelte)} FROM {tabella} WHERE {' AND '.join(dove)}"
    if per:
        n = ",".join(f"d{i}" for i in range(len(per)))
        sql += f" GROUP BY {n} ORDER BY {n} LIMIT 5000"
    nomi = [_nomi(db, d) for d in per]
    return {"per": per, "misure": misure, "righe": [
        {"chiavi": [r[f"d{i}"] for i in range(len(per))], "nomi": [nomi[i].get(r[f"d{i}"], r[f"d{i}"]) for i in range(len(per))],
         "valori": [r[f"m{i}"] for i in range(len(misure))]} for r in db.execute(sql, valori)]}


def _nomi(db, dimensione: str) -> dict:
    if dimensione in ("struttura", "utente"):
        return {r[0]: r[1] for r in db.execute(f"SELECT id, nome FROM {'strutture' if dimensione == 'struttura' else 'utenti'}")}
    if dimensione == "reparto":
        return {**{r[0]: r[1] for r in db.execute("SELECT id, nome FROM reparti")}, -1: "Reparti piccoli", 0: "Senza reparto"}
    return {}


def coorti(db, chi: dict) -> List[dict]:
    """Account attivati in ogni mese e quota che usa ancora Clin nei mesi dopo."""
    dove, v = ("AND u.struttura=?", [chi["struttura"]]) if chi["struttura"] else ("", [])
    r = db.execute(f"""WITH p AS (SELECT e.utente, MIN(substr(e.giorno,1,7)) AS inizio FROM eventi e JOIN utenti u ON u.id=e.utente WHERE 1=1 {dove} GROUP BY e.utente)
        SELECT p.inizio, substr(e.giorno,1,7) AS mese, COUNT(DISTINCT e.utente) AS n FROM eventi e JOIN p ON p.utente=e.utente GROUP BY 1,2 ORDER BY 1,2""", v)
    out: Dict[str, dict] = {}
    for inizio, mese, n in r:
        d = (int(mese[:4]) - int(inizio[:4])) * 12 + int(mese[5:]) - int(inizio[5:])
        out.setdefault(inizio, {"mese": inizio, "valori": {}})["valori"][d] = n
    return list(out.values())[-12:]


def avvisi(db, chi: dict) -> List[dict]:
    """Cose che chiedono attenzione, dalla piu' urgente. I fatti sono [etichetta, valore, nota, quota 0-1 o None]."""
    out, p = [], set(chi["permessi"])
    s1, v = (" AND s.id=?", [chi["struttura"]]) if chi["struttura"] else ("", [])
    g = dt.date.fromisoformat(oggi())
    data = lambda iso: f"{iso[8:]}/{iso[5:7]}/{iso[:4]}" if iso else "mai"

    def aggiungi(grave, tipo, titolo, testo, breve, fatti, cosa, **dove):
        out.append({"grave": grave, "tipo": tipo, "titolo": titolo, "testo": testo, "breve": breve, "fatti": fatti, "cosa": cosa, **dove})

    if "abbonamento" in p:
        for s in db.execute(f"""SELECT s.*, (SELECT COUNT(*) FROM utenti WHERE struttura=s.id AND ruolo='utente' AND stato!='sospeso') AS usati
                                FROM strutture s WHERE s.stato!='sospesa'{s1}""", v):
            giorni = (dt.date.fromisoformat(s["scadenza"]) - g).days
            posti = ["Posti", f"{s['usati']} su {s['posti']}", "occupati", min(1, s["usati"] / s["posti"])]
            if giorni <= 30:
                fra = "scaduto" if giorni < 0 else "scade oggi" if not giorni else "scade domani" if giorni == 1 else f"fra {giorni} giorni"
                aggiungi(giorni <= 7, "abbonamento", s["nome"], "Abbonamento scaduto" if giorni < 0 else "Abbonamento in scadenza", fra,
                         [["Scadenza", data(s["scadenza"]), fra, None], posti, ["Canone", f"{s['canone'] / 100:g} €".replace(".", ","), "al mese", None]],
                         "Con l’abbonamento scaduto gli account della struttura non entrano e Clin non lavora documenti nuovi. Rimettere i nomi nei documenti già lavorati funziona sempre.", struttura=s["id"])
            if s["usati"] >= s["posti"] > 1:
                aggiungi(False, "abbonamento", s["nome"], "Tutti i posti sono occupati", f"{s['usati']} su {s['posti']}", [posti, ["Piano", s["piano"], s["tipo"], None], ["Scadenza", data(s["scadenza"]), "", None]],
                         "Per invitare altri medici servono nuovi posti, oppure va sospeso un account che non si usa più.", struttura=s["id"])
    if "chiamate_errore" in p:
        e = db.execute(f"SELECT COUNT(*), SUM(esito='errore') FROM chiamate s WHERE quando>?{s1.replace('s.id', 's.struttura')}", [adesso() - 86400, *v]).fetchone()
        if e[0] >= 20 and e[1] / e[0] > 0.05:
            q = f"{100 * e[1] / e[0]:.0f}%"
            aggiungi(True, "servizio", "Gemini in UE", "Troppe richieste non riuscite nelle ultime 24 ore", q, [["Richieste", str(e[0]), "ultime 24 ore", None], ["Non riuscite", str(e[1]), q, e[1] / e[0]], ["Soglia", "5%", "oltre parte l’avviso", None]],
                     "I medici vedono un errore e possono riprovare: i loro dati non vanno persi. Se dura, va controllato lo stato di Vertex AI.")
    if {"reparti", "azioni"} <= p:
        for r in db.execute(f"""SELECT r.id, r.nome, s.nome AS di, s.id AS sid, (SELECT COUNT(*) FROM utenti u WHERE u.reparto=r.id AND u.stato='attivo') AS attivi,
              (SELECT MAX(giorno) FROM eventi e WHERE e.reparto=r.id) AS ultimo FROM reparti r JOIN strutture s ON s.id=r.struttura WHERE s.stato!='sospesa'{s1}""", v):
            if r["attivi"] >= PICCOLO and (r["ultimo"] or "") < (g - dt.timedelta(days=30)).isoformat():
                aggiungi(False, "reparto", r["nome"], f"Nessun utilizzo da 30 giorni. {r['di']}", f"{r['attivi']} account", [["Account attivi", str(r["attivi"]), "nel reparto", None], ["Ultimo uso", data(r["ultimo"]), "", None], ["Struttura", r["di"], "", None]],
                         "Chi ha l’account forse non sa come si usa, o usa altro. Una telefonata al reparto vale più di un’altra email.", struttura=r["sid"], reparto=r["id"])
    return sorted(out, key=lambda x: not x["grave"])
