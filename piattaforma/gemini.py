"""
Gemini su Vertex AI con elaborazione nell'Unione europea, per chi scrive con il servizio Clin.

Garanzie scritte nel codice, non nella configurazione:
  - solo l'endpoint multi-regione «eu»: quello globale non garantisce dove vengono elaborati i dati;
  - solo modelli che Google elenca con elaborazione nell'UE;
  - niente ricerca web o strumenti (conservano dati presso Google): passano solo ruolo e testo;
  - rifiuta il testo che contiene ancora codici fiscali, recapiti o IBAN.
"""
from __future__ import annotations

import json
import os
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import anonymize_engine as ae  # noqa: E402

VERTEX = "https://aiplatform.eu.rep.googleapis.com/v1/projects/{}/locations/eu/publishers/google/models/{}:generateContent"
CACHE = "https://us-central1-aiplatform.googleapis.com/v1/projects/{}/cacheConfig"   # impostazione, nessun contenuto
MODELLI_UE = {"gemini-3.8-flash", "gemini-3.5-flash", "gemini-3.5-flash-lite"}
VIETATI = {"ID ufficiali", "Contatti", "Dati bancari"}


class Rifiuto(Exception):
    def __init__(self, stato: int, messaggio: str):
        super().__init__(messaggio)
        self.stato = stato


def modello() -> str:
    m = os.environ.get("CLIN_MODELLO", "gemini-3.8-flash")
    if m not in MODELLI_UE:
        raise SystemExit(f"{m}: non e' fra i modelli con elaborazione nell'UE ({', '.join(sorted(MODELLI_UE))}).")
    return m


def richiesta(corpo: dict) -> dict:
    """Messaggi «chat completions» -> richiesta Gemini. Ogni campo diverso da ruolo e testo si ignora."""
    if corpo.get("approvato") is not True:
        raise Rifiuto(428, "manca l'ok di una persona: aggiornare l'estensione Clin")
    sistema, contenuti = [], []
    messaggi = corpo.get("messages")
    if not isinstance(messaggi, list) or not messaggi:
        raise Rifiuto(400, "messaggi mancanti")
    for m in messaggi:
        testo = m.get("content") if isinstance(m, dict) else None
        if not isinstance(testo, str) or m.get("role") not in ("system", "user", "assistant"):
            raise Rifiuto(400, "messaggio non valido")
        if {x.category for x in ae.find_matches(testo, 10)} & VIETATI:
            raise Rifiuto(422, "il testo contiene ancora un codice fiscale, un recapito o un IBAN")
        if m["role"] == "system":
            sistema.append({"text": testo})
        else:
            contenuti.append({"role": "user" if m["role"] == "user" else "model", "parts": [{"text": testo}]})
    if not contenuti:
        raise Rifiuto(400, "messaggi mancanti")
    out = {"contents": contenuti, "generationConfig": {"maxOutputTokens": 16384}}
    if sistema:
        out["systemInstruction"] = {"parts": sistema}
    return out


def risposta(r: dict) -> dict:
    c = (r.get("candidates") or [{}])[0]
    testo = "".join(p.get("text", "") for p in (c.get("content") or {}).get("parts", []) if not p.get("thought"))
    uso = r.get("usageMetadata") or {}
    return {"object": "chat.completion", "model": modello(),
            "choices": [{"index": 0, "finish_reason": {"STOP": "stop", "MAX_TOKENS": "length"}.get(c.get("finishReason"), "content_filter"),
                         "message": {"role": "assistant", "content": testo}}],
            "usage": {"prompt_tokens": uso.get("promptTokenCount", 0),
                      "completion_tokens": uso.get("candidatesTokenCount", 0) + uso.get("thoughtsTokenCount", 0)}}


def gettone() -> str:
    """Credenziale temporanea: GOOGLE_TOKEN per le prove, altrimenti l'account di servizio della macchina su Google Cloud."""
    if os.environ.get("GOOGLE_TOKEN"):
        return os.environ["GOOGLE_TOKEN"]
    req = urllib.request.Request("http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/token",
                                 headers={"Metadata-Flavor": "Google"})
    with urllib.request.urlopen(req, timeout=5) as r:
        return json.load(r)["access_token"]


def google(url: str, corpo: dict | None = None) -> dict:
    req = urllib.request.Request(url, data=None if corpo is None else json.dumps(corpo).encode(),
                                 headers={"Authorization": f"Bearer {gettone()}", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=240) as r:
        return json.load(r)


def genera(pronta: dict) -> dict:
    return risposta(google(VERTEX.format(os.environ["GOOGLE_CLOUD_PROJECT"], modello()), pronta))


def cache_spenta() -> bool:
    return google(CACHE.format(os.environ["GOOGLE_CLOUD_PROJECT"])).get("disableCache") is True
