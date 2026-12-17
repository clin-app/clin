"""
Clin - riconoscimento dei dati senza etichetta con CLINER, come servizio locale.

CLINER e' il modello di Clin per i dati personali nei documenti clinici (GLiNER2 addestrato su
corpora clinici pubblici, in formato ONNX): trova nomi, indirizzi, strutture, numeri di cartella,
codici, telefoni ed email anche quando nessuna etichetta li annuncia. Caricarlo richiede qualche
secondo: per questo gira come servizio che resta attivo (si chiude da solo dopo un periodo di
inattivita').

* Solo locale: il servizio ascolta su un socket Unix in ~/.clin (cartella 700),
  non su una porta di rete. Nessun altro utente del computer puo' collegarsi.
  Su Windows, dove Python non ha i socket Unix, usa una porta di 127.0.0.1 scelta a caso e
  risponde solo a chi presenta la chiave scritta in ~/.clin/ner.porta (cartella dell'utente).
* Ambiente separato: onnxruntime e tokenizers stanno in ~/.clin/ner, il modello in
  ~/.clin/modelli/cliner (circa 800 MB in tutto), cosi' il Python di sistema resta pulito.
* Il modello si scarica dalla release modello-cliner-v1 e si usa solo se l'impronta SHA-256
  coincide con quella scritta qui sotto.
* Installazioni precedenti alla 2.4 hanno GLiNER (urchade/gliner_multi_pii-v1, con PyTorch):
  il servizio lo usa solo finche' CLINER non e' installato.

    python3 clin.py ner installa     # crea ~/.clin/ner e scarica CLINER
    python3 clin_ner.py serve        # avviato in automatico da Clin quando serve
"""

from __future__ import annotations

import hmac
import json
import os
import re
import secrets
import socket
import socketserver
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import List, Optional, Tuple

MODEL = "urchade/gliner_multi_pii-v1"
LABELS = ["person", "address"]
THRESHOLD = 0.5
CHUNK, OVERLAP = 1500, 100
IDLE_SECONDS = 30 * 60

# CLINER: il modello addestrato da Clin sui documenti clinici (GLiNER2, esportato in ONNX con
# tools/export_gliner2_onnx.py). Se la sua cartella c'e', il servizio usa quello; altrimenti il modello di prima.
CLINER_LABELS = ["person", "address", "date_of_birth", "phone_number", "email", "national_id_number",
                 "medical_record_number", "document_number", "iban", "healthcare_facility"]
CLINER_WIDTH = 8
# cio' che l'app prende da CLINER (date di nascita e IBAN restano alle regole, che ne verificano la forma)
CLINER_KINDS = {"person": "PERSONA", "address": "INDIRIZZO", "healthcare_facility": "STRUTTURA",
                "medical_record_number": "CARTELLA", "national_id_number": "ID", "document_number": "DOCUMENTO",
                "phone_number": "TELEFONO", "email": "EMAIL"}
CLINER_SINGLE = 0.95
CLINER_URL = "https://github.com/clin-app/clin/releases/download/modello-cliner-v1/"
CLINER_FILES = {   # stessi file e impronte di .github/workflows/release.yml
    "model.onnx": "b27fef2f55b1d7483652619ba1070d786b51c8b98d369b0789321665985c21b5",
    "tokenizer.json": "f6df10ec83bea993035b2dd7c39345a3d4fcf23421c2adb6cb4ffc1e6d1bc4b5",
    "tokenizer_config.json": "ab84e8318d586902fe9eb64234524ddf938de745d12164ff07ec9a1f39402220",
    "gliner2_config.json": "ee8595a4d77ce0b7141f6fa0acd051e4d189c3bbf4f7e2e584128a72957a5f64",
}
PACKAGES = ["onnxruntime>=1.17", "tokenizers>=0.15", "numpy>=1.24"]
_WORD = re.compile(r"(?:https?://[^\s]+|www\.[^\s]+)|[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,}|@[a-z0-9_]+"
                   r"|\w+(?:[-_]\w+)*|\S", re.IGNORECASE)


def data_dir() -> Path:
    return Path(os.path.expanduser(os.environ.get("CLIN_DATI") or "~/.clin"))


def socket_path() -> Path:
    p = data_dir() / "ner.sock"
    if len(str(p)) <= 100:
        return p
    # i socket Unix hanno un limite di lunghezza (~104 caratteri su macOS): cartella
    # temporanea privata dell'utente, accettata solo se appartiene all'utente e con permessi 700
    import tempfile
    d = Path(tempfile.gettempdir()) / f"clin-{os.getuid()}"
    d.mkdir(mode=0o700, exist_ok=True)
    st = d.stat()
    if st.st_uid != os.getuid() or st.st_mode & 0o077:
        raise OSError(f"cartella {d} non sicura per il servizio del modello")
    return d / "ner.sock"


def use_tcp() -> bool:
    """Windows: niente socket Unix. CLIN_NER_TCP=1 prova la stessa strada su macOS e Linux."""
    return not hasattr(socketserver, "ThreadingUnixStreamServer") or os.environ.get("CLIN_NER_TCP") == "1"


def port_file() -> Path:
    return data_dir() / "ner.porta"


def cliner_dir() -> Optional[Path]:
    p = Path(os.path.expanduser(os.environ.get("CLIN_MODELLO_NER") or str(data_dir() / "modelli" / "cliner")))
    return p if (p / "model.onnx").exists() else None


def cliner_inputs(tokenizer, text: str):
    """Come gliner2.processor e extension/ner.js: parole minuscole, tokenizzate una alla volta."""
    import numpy as np
    if not text.endswith((".", "!", "?")):
        text += "."
    words = [(m.group().lower(), m.start(), m.end()) for m in _WORD.finditer(text)]
    ids: List[int] = []
    schema_pos, text_pos = [], []
    piece = lambda t: tokenizer.encode(t, add_special_tokens=False).ids
    for t in ["(", "[P]", "entities", "("] + [x for lab in CLINER_LABELS for x in ("[E]", lab)] + [")", ")", "[SEP_TEXT]"]:
        if t in ("[P]", "[E]"):
            schema_pos.append(len(ids))
        ids += piece(t)
    for w, _, _ in words:
        text_pos.append(len(ids))
        ids += piece(w)
    return words, {"input_ids": np.array([ids], dtype=np.int64), "attention_mask": np.ones((1, len(ids)), dtype=np.int64),
                   "text_positions": np.array(text_pos, dtype=np.int64), "schema_positions": np.array(schema_pos, dtype=np.int64)}


def cliner_decode(text: str, words, scores, count, threshold: float = THRESHOLD) -> List[Tuple[str, int, int]]:
    """(etichetta, inizio, fine): per ogni etichetta vince l'intervallo piu' sicuro tra quelli che si toccano."""
    import numpy as np
    out = []
    if int(np.argmax(count)) <= 0:          # il modello dice: nessun dato in questo testo
        return out
    for f, lab in enumerate(CLINER_LABELS):
        cand = sorted(((float(scores[f, s, w]), words[s][1], words[s + w][2])
                       for s, w in zip(*np.where(scores[f] >= threshold)) if s + w < len(words)
                       # una parola sola come persona solo se il modello e' sicuro: «riassumi in tre punti» no, «sentita maria» si'
                       and not (lab == "person" and w == 0 and scores[f, s, w] < CLINER_SINGLE)), reverse=True)
        kept: List[Tuple[int, int]] = []
        for _, a, b in cand:
            if a < len(text) and not any(a < y and x < b for x, y in kept):   # il punto aggiunto in fondo non e' nel testo
                kept.append((a, b))
        out += [(lab, a, b) for a, b in kept]
    return sorted(out, key=lambda e: e[1])


def hospital_layers(model_file: Path) -> dict:
    """Strati riaddestrati sulle cartelle dell'ospedale (clin_adatta.py); vuoto se non ci sono o se nascono da un altro CLINER."""
    import numpy as np
    path = data_dir() / "modelli" / "cliner-ospedale.npz"
    if not path.exists():
        return {}
    with np.load(path, allow_pickle=False) as z:
        if int(z["base"]) != model_file.stat().st_size:
            print("Adattamento dell'ospedale fatto su un altro CLINER: non usato. Rimedio: rifarlo.", flush=True)
            return {}
        return {k: z[k].astype(np.float32) for k in z.files if k != "base"}


def env_python() -> Path:
    return data_dir() / "ner" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def installed() -> bool:
    return env_python().exists()


# --------------------------------------------------------------------------
# Servizio
# --------------------------------------------------------------------------
def serve() -> None:
    os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
    cliner = cliner_dir()
    if cliner:
        try:
            import onnxruntime
            from tokenizers import Tokenizer
            options = onnxruntime.SessionOptions()
            layers = {k: onnxruntime.OrtValue.ortvalue_from_numpy(v) for k, v in hospital_layers(cliner / "model.onnx").items()}
            for k, v in layers.items():         # prendono il posto di quelli con lo stesso nome nel file
                options.add_initializer(k, v)
            session = onnxruntime.InferenceSession(str(cliner / "model.onnx"), options, providers=["CPUExecutionProvider"])
            tokenizer = Tokenizer.from_file(str(cliner / "tokenizer.json"))
        except Exception as exc:    # pacchetto mancante o file rovinato: meglio il modello di prima che nessuno
            print(f"CLINER non caricato ({exc.__class__.__name__}: {exc}): uso {MODEL}. Rimedio: clin.py ner installa", flush=True)
            cliner = None
    if not cliner:
        from gliner import GLiNER
        model = GLiNER.from_pretrained(MODEL)
    last = [time.time()]
    lock = threading.Lock()

    def _chunks(text: str) -> List[str]:
        out, start = [], 0
        while start < len(text):
            end = min(len(text), start + CHUNK + OVERLAP)
            if end < len(text):
                cut = text.rfind(" ", start, end)
                if cut > start + CHUNK // 2:
                    end = cut
            out.append(text[start:end])
            if end >= len(text):
                break
            start = max(end - OVERLAP, start + 1)
        return out

    def predict(text: str) -> List[dict]:
        out = []
        for chunk in _chunks(text):
            if cliner:
                words, x = cliner_inputs(tokenizer, chunk)
                if words:
                    out += [{"testo": chunk[a:b], "tipo": CLINER_KINDS[lab]}
                            for lab, a, b in cliner_decode(chunk, words, *session.run(None, x)) if lab in CLINER_KINDS]
                continue
            for e in model.predict_entities(chunk, LABELS, threshold=THRESHOLD):
                out.append({"testo": e["text"], "tipo": "PERSONA" if e["label"] == "person" else "INDIRIZZO"})
        return out

    class Handler(socketserver.StreamRequestHandler):
        def handle(self):
            try:
                req = json.loads(self.rfile.readline() or b"{}")
                if key and not hmac.compare_digest(str(req.get("chiave", "")).encode(), key.encode()):
                    return                       # un altro programma sulla stessa porta: nessuna risposta
                with lock:
                    last[0] = time.time()
                    if req.get("stop"):          # dopo un'installazione: si riparte con il modello nuovo
                        threading.Thread(target=server.shutdown, daemon=True).start()
                        res = {"ok": True}
                    elif req.get("ping"):
                        res = {"ok": True, "modello": "cliner" if cliner else "gliner", "ospedale": bool(cliner and layers)}
                    else:
                        res = {"entita": predict(str(req.get("testo", "")))}
            except Exception as exc:  # una richiesta malformata non ferma il servizio
                res = {"errore": exc.__class__.__name__}
            self.wfile.write((json.dumps(res, ensure_ascii=False) + "\n").encode())

    key = secrets.token_hex(32) if use_tcp() else ""
    path = port_file() if key else socket_path()
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(path.parent, 0o700)
    path.unlink(missing_ok=True)
    old = os.umask(0o177)                          # leggibile solo dall'utente
    if key:
        server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), Handler)
        path.write_text(json.dumps({"porta": server.server_address[1], "chiave": key}), encoding="utf-8")
    else:
        server = socketserver.ThreadingUnixStreamServer(str(path), Handler)
    os.umask(old)

    def watchdog():
        while time.time() - last[0] < IDLE_SECONDS:
            time.sleep(30)
        server.shutdown()
    threading.Thread(target=watchdog, daemon=True).start()
    try:
        server.serve_forever()
    finally:
        server.server_close()
        path.unlink(missing_ok=True)


# --------------------------------------------------------------------------
# Client (usato da clin_llm)
# --------------------------------------------------------------------------
def _ask(payload: dict, timeout: float) -> Optional[dict]:
    try:
        if use_tcp():
            where = json.loads(port_file().read_text(encoding="utf-8"))
            payload = {**payload, "chiave": where["chiave"]}
            address = ("127.0.0.1", int(where["porta"]))
        else:
            address = str(socket_path())
    except (OSError, ValueError, KeyError, TypeError):
        return None
    s = socket.socket(socket.AF_INET if use_tcp() else socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(timeout)
    try:
        s.connect(address)
        s.sendall((json.dumps(payload, ensure_ascii=False) + "\n").encode())
        buf = b""
        while not buf.endswith(b"\n"):
            part = s.recv(65536)
            if not part:
                break
            buf += part
        return json.loads(buf or b"{}")
    except (OSError, ValueError):
        return None
    finally:
        s.close()


_failed = [False]


def ensure_running(wait: float = 60) -> bool:
    """Avvia il servizio se non risponde; True quando e' pronto."""
    if not installed() or _failed[0]:
        return False
    if _ask({"ping": True}, 2):
        return True
    ddir = data_dir()
    ddir.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(ddir, 0o700)
    fd = os.open(ddir / "ner.log", os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    with os.fdopen(fd, "ab") as log:
        subprocess.Popen([str(env_python()), str(Path(__file__).resolve()), "serve"],
                         stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True,
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                         env={**os.environ, "HF_HUB_DISABLE_TELEMETRY": "1"})
    deadline = time.time() + wait
    while time.time() < deadline:
        time.sleep(0.5)
        if _ask({"ping": True}, 2):
            return True
    _failed[0] = True            # niente nuove attese in questo processo: si ripiega su Ollama
    return False


def entities(text: str) -> Optional[List[Tuple[str, str]]]:
    """(valore, tipo) trovati dal modello locale, oppure None se il servizio non e' disponibile."""
    if not ensure_running():
        return None
    res = _ask({"testo": text}, 120)
    if not res or "entita" not in res:
        return None
    return [(e["testo"], e["tipo"]) for e in res["entita"]]


# --------------------------------------------------------------------------
# Installazione dell'ambiente separato
# --------------------------------------------------------------------------
def running_model() -> Optional[str]:
    """"cliner" o "gliner" se il servizio e' attivo, altrimenti None."""
    res = _ask({"ping": True}, 2)
    return res.get("modello", "gliner") if res else None


def download_cliner(notify=print) -> Path:
    """Scarica i file di CLINER, ne verifica l'impronta e solo allora li mette al loro posto."""
    import hashlib
    import shutil
    import tempfile
    import urllib.request
    dest = data_dir() / "modelli" / "cliner"
    dest.mkdir(mode=0o700, parents=True, exist_ok=True)
    for name, sha in CLINER_FILES.items():
        target = dest / name
        if target.exists() and hashlib.sha256(target.read_bytes()).hexdigest() == sha:
            continue
        notify(f"  scaricamento di {name}…")
        h = hashlib.sha256()
        with tempfile.NamedTemporaryFile(dir=dest, delete=False) as tmp:
            try:
                req = urllib.request.Request(CLINER_URL + name, headers={"User-Agent": "clin"})
                with urllib.request.urlopen(req, timeout=60) as resp:
                    for block in iter(lambda: resp.read(1 << 20), b""):
                        h.update(block)
                        tmp.write(block)
            except BaseException:
                os.unlink(tmp.name)
                raise
        if h.hexdigest() != sha:
            os.unlink(tmp.name)
            raise RuntimeError(f"impronta SHA-256 di {name} non valida: file scartato")
        shutil.move(tmp.name, target)
    return dest


def install(python: str = sys.executable, notify=print) -> str:
    env = data_dir() / "ner"
    data_dir().mkdir(mode=0o700, parents=True, exist_ok=True)
    if not env_python().exists():
        subprocess.run([python, "-m", "venv", str(env)], check=True)
    notify("  pacchetti Python (onnxruntime, tokenizers)…")
    subprocess.run([str(env_python()), "-m", "pip", "install", "-q", "--disable-pip-version-check", *PACKAGES],
                   check=True)
    download_cliner(notify)
    if running_model() not in (None, "cliner"):       # servizio ancora attivo con il modello di prima
        _ask({"stop": True}, 5)
        time.sleep(1)
    _failed[0] = False
    if not ensure_running(wait=180):
        raise RuntimeError(f"Il servizio del modello non si e' avviato: vedere {data_dir() / 'ner.log'}")
    test = entities("Riferisce la figlia Giulia Ferri, residente in Via Roma 12, seguita all'Ospedale San Carlo.")
    return f"CLINER pronto ({running_model()}). Prova su una frase inventata: {test}"


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "serve":
        serve()
    elif len(sys.argv) > 1 and sys.argv[1] == "installa":
        print(install())
    else:
        print(__doc__)
