"""
Clin - l'ok di una persona prima che qualcosa arrivi all'IA.

Ogni copia pseudonimizzata destinata a un'IA nasce nella zona d'attesa (<dati di Clin>/attesa), che nessun agente
puo' leggere, e si sposta nella cartella dell'agente solo quando una persona l'ha vista e ha detto «Ok, può andare
all'IA». Non c'e' un controllo da superare a ogni lettura: senza ok, il file nel posto dell'agente non c'e'.

  attesa/<deposito>/<copia>         la copia, con lo stesso percorso relativo che avra' a destinazione
  attesa/<deposito>/.meta.json      destinazione e nome del documento originale (tabella privata)
  attesa/<deposito>/.trattenuti.json   copie per cui una persona ha detto no

La persona decide in una pagina servita solo su questo computer (`clin approva`) o, sui server, nel terminale
(`clin approva --terminale`). L'ok vale per il contenuto mostrato: se la copia cambia, si chiede di nuovo.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

HERE = Path(__file__).resolve().parent
META, TRATTENUTI, FINESTRA = ".meta.json", ".trattenuti.json", ".finestra.json"
TESTO = {".txt", ".md", ".csv", ".tsv", ".json", ".hl7"}
IMMAGINE = {".pdf", ".png", ".jpg", ".jpeg"}
MAX_ANTEPRIMA = 400_000
_LOCK = threading.Lock()


class Attesa(ValueError):
    """Nessuna persona ha ancora detto ok (o ha detto no): niente esce."""


def radice() -> Path:
    import clin
    d = Path(clin.MAP_DIR) / "attesa"
    d.mkdir(mode=0o700, parents=True, exist_ok=True)
    return d


def _leggi(path: Path, vuoto):
    import clin_settings
    try:
        return json.loads(clin_settings.read_private(path))
    except (OSError, ValueError):
        return vuoto


def _scrivi(path: Path, valore) -> None:
    import clin_settings
    clin_settings.write_private(path, json.dumps(valore, ensure_ascii=False))


# --------------------------------------------------------------------------- zona d'attesa
def deposito(destinazione: Path) -> Path:
    """Cartella d'attesa per le copie che, con l'ok, andranno in `destinazione`."""
    dest = str(Path(destinazione).expanduser().resolve())
    d = radice() / hashlib.sha256(dest.encode()).hexdigest()[:12]
    d.mkdir(mode=0o700, exist_ok=True)
    if not (d / META).is_file():
        _scrivi(d / META, {"destinazione": dest, "originali": {}})
    return d


def segna(dep: Path, originali: Dict[str, str], percorso: str = "", sovrascrivi: bool = True, uso: Optional[Dict[str, dict]] = None) -> None:
    """Da quale documento viene ogni copia: serve alla persona per riconoscerla e per rifarla. Un'eventuale
    risposta data a una versione precedente non vale piu'. `uso`: numeri per il cruscotto (clin_accesso.conta), per copia."""
    meta = _leggi(dep / META, {})
    meta.setdefault("originali", {}).update(originali)
    if percorso:
        meta["percorso"] = percorso
    meta["sovrascrivi"] = sovrascrivi
    for rel in originali:      # una copia rifatta tiene il conto delle parole gia' coperte a mano
        prima = meta.setdefault("uso", {}).get(rel, {})
        meta["uso"][rel] = {**({"aggiunti": prima["aggiunti"]} if "aggiunti" in prima else {}), **(uso or {}).get(rel, {})}
    _scrivi(dep / META, meta)
    no = _leggi(dep / TRATTENUTI, [])
    if set(no) & set(originali):
        _scrivi(dep / TRATTENUTI, [r for r in no if r not in originali])


def voci(dep: Optional[Path] = None) -> List[Dict[str, Any]]:
    """Copie in attesa di risposta o trattenute."""
    out = []
    for d in ([dep] if dep else sorted(p for p in radice().iterdir() if p.is_dir())):
        meta, no = _leggi(d / META, {}), set(_leggi(d / TRATTENUTI, []))
        for f in sorted(d.rglob("*")):
            rel = f.relative_to(d).as_posix()
            if f.is_file() and not f.name.startswith("."):
                orig = meta.get("originali", {}).get(rel, "")
                out.append({"id": f"{d.name}/{rel}", "file": f, "nome": Path(orig).name or f.name, "originale": orig,
                            "deposito": meta["destinazione"], "destinazione": Path(meta["destinazione"]) / rel, "percorso": meta.get("percorso", ""), "sovrascrivi": meta.get("sovrascrivi", True),
                            "stato": "trattenuto" if rel in no else "attesa"})
    return out


def voce(ident: str) -> Dict[str, Any]:
    for v in voci():
        if v["id"] == ident:
            return v
    raise KeyError(ident)


def impronta(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def testo(v: Dict[str, Any]) -> str:
    import clin_api
    return clin_api._text_of(v["file"])


def indizi(v: Dict[str, Any]) -> List[Dict[str, Any]]:
    import clin_indizi
    return clin_indizi.trova(testo(v))


def uso_di(risultati, canale: str = "agenti") -> Dict[str, dict]:
    """Numeri per il cruscotto da un'elaborazione (anonymize_engine.FileResult), per file prodotto."""
    return {Path(r.output_path): {"canale": canale, "durata": r.durata, **({"coperti": len(r.distinti)} if r.distinti else {})} for r in risultati if r.ok and r.output_path}


def conta_errori(risultati, canale: str = "agenti") -> None:
    import clin_accesso
    for r in risultati:
        if r.error and r.error != "Operazione annullata.":
            clin_accesso.conta(clin_accesso.formato_di(r.input_path.name), "errore", canale, durata=r.durata)


# in una copia di testo: segnaposto, codici dei pazienti e date spostate di 400 anni
COPERTO = re.compile(r"\[[A-Z_]+_\d+\]|\b(?:PAZ|IDC?|MED|OPE|PER)-\w{4,}\b|\b\d{1,2}[/.-]\d{1,2}[/.-]2[2-9]\d\d\b|\b2[2-9]\d\d-\d\d-\d\d\b")


def _conta(v: Dict[str, Any], ok: bool) -> None:
    import clin_accesso
    dep, rel = v["id"].split("/", 1)
    meta = _leggi(radice() / dep / META, {})
    uso = meta.get("uso", {}).get(rel, {})
    if ok:      # una versione nuova dello stesso documento ricomincia da capo
        meta.get("uso", {}).pop(rel, None)
        _scrivi(radice() / dep / META, meta)
    uso.setdefault("coperti", len(set(COPERTO.findall(testo(v)))))
    clin_accesso.conta(clin_accesso.formato_di(v["originale"]), "ok" if ok else "annullato", **uso)


def decidi(ident: str, vista: str, ok: bool) -> Path:
    """La risposta della persona sulla copia con impronta `vista` (quella che ha avuto davanti)."""
    import clin_api
    with _LOCK:
        v = voce(ident)
        if not hmac.compare_digest(impronta(v["file"]), str(vista)):
            raise ValueError("La copia è cambiata dopo essere stata mostrata: va riletta.")
        dep = radice() / ident.split("/", 1)[0]
        rel = v["file"].relative_to(dep).as_posix()
        no = [r for r in _leggi(dep / TRATTENUTI, []) if r != rel]
        clin_api._audit("approvazione", v["file"].read_bytes(), esito="ok" if ok else "trattenuto")
        _conta(v, ok)
        if not ok:
            _scrivi(dep / TRATTENUTI, no + [rel])
            return v["file"]
        dest = v["destinazione"]
        if not v["sovrascrivi"] and dest.exists():
            from anonymize_engine import _unique_path
            dest = _unique_path(dest)
        dest.parent.mkdir(parents=True, exist_ok=True)
        # shutil.move perche' la destinazione puo' stare su un altro disco; il nome definitivo compare solo a copia finita
        tmp = dest.with_name(f".clin-{secrets.token_hex(4)}{dest.suffix}")
        shutil.move(str(v["file"]), tmp)
        os.replace(tmp, dest)
        _scrivi(dep / TRATTENUTI, no)
        return dest


def _impara(testo_copia: str, parola: str, v: Dict[str, Any]) -> None:
    try:
        import clin_impara
        clin_impara.registra(testo_copia, parola, v["originale"] or v["id"])
    except Exception as exc:        # coprire conta piu' di imparare (il plugin non ha nemmeno il modulo)
        if not isinstance(exc, ImportError):
            print(f"Clin: correzione non imparata ({type(exc).__name__}).", file=sys.stderr)


def _aggiunto(ident: str) -> None:
    dep, rel = ident.split("/", 1)
    meta = _leggi(radice() / dep / META, {})
    uso = meta.setdefault("uso", {}).setdefault(rel, {})
    uso["aggiunti"] = uso.get("aggiunti", 0) + 1
    _scrivi(radice() / dep / META, meta)


def copri(ident: str, parola: str) -> None:
    """Una parola sfuggita: la copia viene rifatta con quella parola coperta, e resta in attesa."""
    parola = " ".join(str(parola).split())
    if len(parola) < 2:
        raise ValueError("Scrivere almeno due lettere.")
    import clin
    v = voce(ident)
    if v["file"].suffix.lower() in TESTO:
        from clin_text import _Registry
        reg = _Registry.from_mapping(clin.load_mapping())
        vecchio = v["file"].read_text(encoding="utf-8")
        rx = r"(?<!\w)" + r"\s+".join(re.escape(p) for p in parola.split()) + r"(?!\w)"
        nuovo, n = re.subn(rx, lambda _m: reg.get("DATO", parola), vecchio, flags=re.I)
        if not n:
            raise ValueError("Parola non trovata nel testo.")
        clin.save_mapping(reg.mapping)
        v["file"].write_text(nuovo, encoding="utf-8")
        _impara(vecchio, parola, v)
        _aggiunto(ident)
        return
    orig = Path(v["originale"])
    if not v["percorso"] or not orig.is_file():
        raise ValueError("Questa copia va rifatta nell’app di Clin, aggiungendo la parola tra quelle da coprire.")
    from clin_mcp import tool_crea_copie_anonime
    base, t = Path(v["percorso"]), testo(v)
    if t.strip() and parola.casefold() not in " ".join(t.split()).casefold():
        raise ValueError("Parola non trovata nel documento.")
    tool_crea_copie_anonime({"percorso": str(orig if orig.parent == base else base)}, uscita=Path(v["deposito"]), parole={str(orig): [parola]}, secondi=0)
    _impara(t, parola, v)
    _aggiunto(ident)


def attendi(dep: Path, secondi: float, rel: Optional[str] = None) -> None:
    """Aspetta la risposta della persona: su una copia, o su tutte quelle del deposito."""
    fine = time.monotonic() + secondi
    while time.monotonic() < fine:
        if not any(v["stato"] == "attesa" for v in voci(dep) if rel is None or v["id"] == f"{dep.name}/{rel}"):
            return
        time.sleep(0.5)


CHIEDI = ("L'utente deve controllarla nella finestra di Clin e premere «Ok, può andare all'IA» (oppure eseguire `clin approva` "
          "nel proprio terminale). Non approvare al suo posto e non cercare altre strade: dirglielo e ripetere dopo la sua risposta.")


def cronometra(crea: Callable[[], Any], originale: str) -> tuple:
    """Il lavoro e quanti millisecondi e' durato; se non riesce, il cruscotto conta un errore."""
    import clin_accesso
    inizio = time.monotonic()
    ms = lambda: int((time.monotonic() - inizio) * 1000)
    try:
        return crea(), ms()
    except clin_accesso.Accesso:
        raise
    except Exception:
        clin_accesso.conta(clin_accesso.formato_di(originale), "errore", durata=ms())
        raise


def passa(destinazione: Path, rel: str, originale: str, crea: Callable[[], Any], secondi: float) -> Path:
    """Un solo contenuto: lo mette in attesa, chiede alla persona e restituisce il file approvato. Senza ok: Attesa."""
    dest = Path(destinazione) / rel
    if dest.is_file():
        return dest
    dep = deposito(destinazione)
    if not (dep / rel).is_file():
        dati, ms = cronometra(crea, originale)
        (dep / rel).write_bytes(dati.encode("utf-8") if isinstance(dati, str) else dati)
        segna(dep, {rel: originale}, uso={rel: {"durata": ms}})
    stato = next(v["stato"] for v in voci(dep) if v["id"] == f"{dep.name}/{rel}")
    if stato == "attesa" and apri():
        attendi(dep, secondi, rel)
    if dest.is_file():
        return dest
    no = rel in _leggi(dep / TRATTENUTI, [])
    raise Attesa("Clin: una persona ha controllato la copia e ha deciso di non mandarla all'IA. Non insistere." if no else
                 "Clin: copia pronta ma non ancora approvata da una persona. " + CHIEDI)


def dimentica() -> None:
    shutil.rmtree(radice(), ignore_errors=True)


# --------------------------------------------------------------------------- pagina di controllo, solo su questo computer
def schermo() -> bool:
    """C'e' un browser da aprire? Sui server e nei container no: li' si usa il terminale."""
    if os.environ.get("CLIN_FINESTRA") == "0":
        return False
    return sys.platform in ("darwin", "win32") or bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))


def _viva() -> Optional[Dict[str, Any]]:
    info = _leggi(radice() / FINESTRA, {})
    try:
        with urllib.request.urlopen(info["url"] + "vivo", timeout=1) as r:
            return {**info, **json.load(r)}
    except (OSError, ValueError, KeyError):
        return None


def apri() -> bool:
    """Porta la pagina di controllo davanti alla persona. Falso se qui non c'e' uno schermo."""
    if not schermo():
        return False
    viva = _viva()
    if viva and viva["aperta"]:      # la scheda c'e' gia' e si aggiorna da sola: non se ne apre un'altra a ogni lettura
        if sys.platform == "darwin":
            subprocess.run(["osascript", "-e", 'display notification "Una copia aspetta il suo ok" with title "Clin"'], capture_output=True)
    elif viva:
        import webbrowser
        webbrowser.open(viva["url"])
    else:
        extra = {"creationflags": 0x00000208} if sys.platform == "win32" else {"start_new_session": True}   # staccato dall'agente
        subprocess.Popen([sys.executable, str(HERE / "clin.py"), "approva"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, **extra)
    return True


def _dettaglio(ident: str) -> Dict[str, Any]:
    v = voce(ident)
    t, ext, pagine = testo(v), v["file"].suffix.lower(), 0
    if ext in IMMAGINE:
        import fitz
        with fitz.open(v["file"]) as doc:
            pagine = len(doc)
    import clin_indizi
    return {"id": ident, "nome": v["nome"], "copia": v["file"].name, "stato": v["stato"], "impronta": impronta(v["file"]), "pagine": pagine,
            "testo": "" if pagine else t[:MAX_ANTEPRIMA], "tagliato": not pagine and len(t) > MAX_ANTEPRIMA, "indizi": clin_indizi.trova(t), "leggibile": bool(t.strip()),
            "percorso": str(v["file"]), "rifabile": ext in TESTO or bool(v["percorso"])}


def _pagina(ident: str, n: int) -> bytes:
    import fitz
    with fitz.open(voce(ident)["file"]) as doc:
        p = doc[n]
        z = min(2.0, 1400 / max(1, p.rect.width))
        return p.get_pixmap(matrix=fitz.Matrix(z, z)).tobytes("png")


def servi(browser: bool = True, inattivita: float = 240) -> None:
    """La pagina di controllo. Indirizzo casuale, solo 127.0.0.1; si chiude da sola quando nessuno la guarda."""
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    viva = _viva()
    if viva:
        if browser:
            import webbrowser
            webbrowser.open(viva["url"])
        return
    segreto = secrets.token_urlsafe(24)
    visto = {"t": time.monotonic(), "pagina": 0.0}

    class Pagina(BaseHTTPRequestHandler):
        server_version, sys_version = "Clin", ""

        def log_message(self, *a) -> None:
            pass

        def _manda(self, corpo, tipo: str = "application/json; charset=utf-8", codice: int = 200, csp: str = "default-src 'none'") -> None:
            dati = corpo if isinstance(corpo, bytes) else json.dumps(corpo, ensure_ascii=False).encode("utf-8")
            self.send_response(codice)
            for k, val in (("Content-Type", tipo), ("Content-Length", str(len(dati))), ("Cache-Control", "no-store"), ("Referrer-Policy", "no-referrer"),
                           ("X-Content-Type-Options", "nosniff"), ("X-Frame-Options", "DENY"), ("Content-Security-Policy", csp)):
                self.send_header(k, val)
            self.end_headers()
            self.wfile.write(dati)

        def _via(self) -> Optional[str]:
            parti = urllib.parse.urlsplit(self.path).path.split("/", 2)
            casa = self.headers.get("Host") == f"127.0.0.1:{self.server.server_port}"      # niente rinvii da altri nomi di dominio
            if len(parti) == 3 and casa and hmac.compare_digest(parti[1].encode(), segreto.encode()):
                return parti[2]
            self._manda({"errore": "non trovato"}, codice=404)
            return None

        def _prova(self, fn) -> None:
            try:
                self._manda(fn())
            except KeyError:
                self._manda({"errore": "Questa copia non è più in attesa."}, codice=404)
            except ValueError as exc:
                self._manda({"errore": str(exc)}, codice=400)
            except Exception as exc:
                self._manda({"errore": f"Errore di Clin ({type(exc).__name__})."}, codice=500)

        def do_GET(self) -> None:
            via = self._via()
            if via is None:
                return
            q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(self.path).query))
            if via == "vivo":
                return self._manda({"aperta": time.monotonic() - visto["pagina"] < 70})     # le schede nascoste chiedono una volta al minuto
            visto["t"] = visto["pagina"] = time.monotonic()
            if via == "":
                nonce = secrets.token_urlsafe(12)
                html = (HERE / "assets" / "approva.html").read_text(encoding="utf-8").replace("{{nonce}}", nonce)
                return self._manda(html.encode("utf-8"), "text/html; charset=utf-8",
                                   csp=f"default-src 'none'; script-src 'nonce-{nonce}'; style-src 'nonce-{nonce}'; img-src 'self'; font-src 'self'; connect-src 'self'; base-uri 'none'")
            if via == "font" and (HERE / "assets" / "AlbertSans.woff2").is_file():
                return self._manda((HERE / "assets" / "AlbertSans.woff2").read_bytes(), "font/woff2")
            if via == "voci":
                return self._prova(lambda: [{k: v[k] for k in ("id", "nome", "stato")} for v in voci()])
            if via == "voce":
                return self._prova(lambda: _dettaglio(q.get("id", "")))
            if via == "pagina":
                try:
                    return self._manda(_pagina(q.get("id", ""), int(q.get("n", 0))), "image/png")
                except Exception:
                    pass
            self._manda({"errore": "non trovato"}, codice=404)

        def do_POST(self) -> None:
            via = self._via()
            if via is None:
                return
            visto["t"] = time.monotonic()
            # un'altra pagina web non puo' mandare JSON qui: il browser chiederebbe prima un permesso che nessuno da'
            if self.headers.get("Content-Type", "").split(";")[0] != "application/json":
                return self._manda({"errore": "formato"}, codice=415)
            try:
                c = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 100_000)) or b"{}")
            except ValueError:
                return self._manda({"errore": "formato"}, codice=400)
            if via == "decidi":
                return self._prova(lambda: {"ok": bool(decidi(c["id"], c["impronta"], c["ok"] is True))})
            if via == "copri":
                return self._prova(lambda: copri(c["id"], c["parola"]) or _dettaglio(c["id"]))
            self._manda({"errore": "non trovato"}, codice=404)

    srv = ThreadingHTTPServer(("127.0.0.1", 0), Pagina)
    url = f"http://127.0.0.1:{srv.server_port}/{segreto}/"
    _scrivi(radice() / FINESTRA, {"url": url})

    def guardiano() -> None:
        while time.monotonic() - visto["t"] < inattivita:
            time.sleep(2)
        srv.shutdown()
    threading.Thread(target=guardiano, daemon=True).start()
    if browser:
        import webbrowser
        webbrowser.open(url)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
        if _leggi(radice() / FINESTRA, {}).get("url") == url:
            (radice() / FINESTRA).unlink(missing_ok=True)


def terminale() -> int:
    """Le stesse decisioni senza browser (server, container, ssh). Serve una persona davanti alla tastiera."""
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        raise ValueError("L'ok lo dà una persona: eseguire `clin approva` in un terminale interattivo.")
    attese = [v for v in voci() if v["stato"] == "attesa"]
    print(f"{len(attese)} copie da controllare." if attese else "Niente da controllare.")
    for v in attese:
        while True:
            t = testo(v)
            print(f"\n{'=' * 78}\n{v['nome']}  ->  {v['destinazione']}\n{'=' * 78}\n{t or '(nessun testo: aprire il file ' + str(v['file']) + ')'}\n{'-' * 78}")
            for i in indizi(v):
                print(f"  Da guardare · {i['tipo']}: {i['testo']}")
            r = input("ok = può andare all'IA · no = trattieni · Invio = più tardi · altro testo = parola da coprire\n> ").strip()
            if not r:
                break
            if r.casefold() in ("ok", "no"):
                decidi(v["id"], impronta(v["file"]), r.casefold() == "ok")
                break
            try:
                copri(v["id"], r)
            except ValueError as exc:
                print(exc)
    return 0
