"""
Clin - riconoscimento contestuale con un modello linguistico locale (Ollama).

Le regole del motore trovano i dati con forma riconoscibile (codici, telefoni,
date, etichette). Un nome senza etichetta («riferisce la figlia Giulia»,
«discusso con Oleksandr Kovalenko») richiede invece di capire il testo: qui lo
fa un modello eseguito sul computer tramite Ollama.

* Solo locale: l'indirizzo del server deve essere localhost, altrimenti il
  modulo si disattiva. Il testo non lascia mai la macchina.
* Facoltativo: senza Ollama (o con CLIN_LLM=0) Clin usa le sole regole.
* Verificato: ogni proposta del modello deve comparire nel testo e passare i
  controlli di plausibilita' (eponimi medici, termini clinici, cifre).
* Cache per testo: anteprima, propagazione e redazione non ripetono la chiamata.

Variabili d'ambiente: CLIN_LLM=0 (disattiva), CLIN_LLM_MODEL (modello),
CLIN_OLLAMA_URL (default http://127.0.0.1:11434).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import urllib.parse
import urllib.request
from contextlib import contextmanager
from typing import Dict, List, Optional, Tuple

# Misurati sul benchmark sintetico (tests/benchmark): gemma4:e4b trova tutti i
# nomi e indirizzi senza falsi positivi a ~4,5 s per documento su M1 Pro.
PREFERRED_MODELS = ["gemma4:e4b", "qwen3:4b", "gemma4:12b", "qwen2.5:7b", "qwen3.5:4b",
                    "qwen2.5:14b", "llama3.1:latest"]
MIN_CHARS = 30          # testi piu' brevi (celle, nomi file): solo regole
CHUNK_CHARS = 6000
_LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}

PROMPT = """Dal documento sanitario qui sotto estrai SOLO:
- PERSONA: nomi e/o cognomi di persone reali (paziente, familiari, medici, operatori, firmatari), di qualsiasi lingua o origine;
- INDIRIZZO: indirizzi di abitazione (via, numero civico, CAP, citta').
Non estrarre eponimi medici (es. "Giordano" in "manovra di Giordano", "Parkinson", "Lasègue"), farmaci, esami, reparti, ospedali, titoli (Dott., Sig.).
Copia ogni valore esattamente come scritto. Se non c'e' nulla restituisci una lista vuota.

DOCUMENTO:
"""
SCHEMA = {
    "type": "object",
    "properties": {"entita": {"type": "array", "items": {
        "type": "object",
        "properties": {"testo": {"type": "string"},
                       "tipo": {"type": "string", "enum": ["PERSONA", "INDIRIZZO"]}},
        "required": ["testo", "tipo"]}}},
    "required": ["entita"],
}

# Parole che precedono un eponimo: "manovra di Giordano", "morbo di Parkinson".
_EPONYM_BEFORE = re.compile(
    r"(?i)\b(?:manovra|segno|segni|prova|prove|morbo|malattia|sindrome|scala|score|classificazione|"
    r"criteri|criterio|test|riflesso|punto|triade|legge|metodo|tecnica|intervento|operazione|"
    r"incisione|frattura|ernia|cisti|tumore|linfoma|sarcoma|nodo|fascio|ansa|dotto|canale|"
    r"tetralogia|anomalia|morbus|disease|sign|syndrome|"
    # altre lingue: "maladie de Parkinson", "ziekte van Parkinson", "enfermedad de", "choroba", "boala"
    r"maladie|syndrome|signe|man[œo]euvre|test|score|"
    r"Krankheit|Syndrom|Zeichen|Morbus|Handgriff|"
    r"enfermedad|s[íi]ndrome|signo|maniobra|escala|"
    r"doen[çc]a|sinal|manobra|"
    r"ziekte|syndroom|teken|"
    r"choroba|zesp[óo][łl]|objaw|"
    r"boala|sindromul|semnul|manevra|scala)\s+(?:di|de|del|della|of|du|des|van|der|von|da|do|dos)?\s*$")
# Eponimi e termini che compaiono spesso da soli con la maiuscola.
_CLINICAL_WORDS = {w.casefold() for w in """
    Lasègue Lasegue Romberg Babinski Mingazzini Giordano Murphy Blumberg Rovsing Parkinson Alzheimer
    Cushing Addison Graves Basedow Hashimoto Wilson Huntington Raynaud Marfan Turner Down Guillain Barré
    Kawasaki Wegener Sjögren Behçet Kaposi Burkitt Ewing Wilms Meniere Ménière Bell Horner Tourette
    Crohn Glasgow Valsalva Fontaine Apgar Child Pugh Killip NYHA Wells Gleason Breslow Clark Hodgkin
    Down Turner Marfan Cushing Addison Graves Hashimoto Basedow Raynaud Sjögren Kawasaki Wilson
    Barrett Mallory Weiss Zenker Meckel Hirschsprung Wernicke Korsakoff Guillain Barré Ebstein Fallot
    Tachipirina Augmentin Coumadin Eutirox Lasix Cardioaspirina Brufen Moment Plavix Xarelto Eliquis
    """.split()}
_TITLE = re.compile(r"(?i)^(?:dott\.ssa|dott\.?|dr\.ssa|dr\.?|prof\.ssa|prof\.?|sig\.ra|sig\.na|sig\.?|"
                    r"signor[ae]?|inf\.|avv\.|ing\.)\s+")

_cache: Dict[str, List[Tuple[str, str]]] = {}
_lock = threading.Lock()
_local = threading.local()
_state: Dict[str, object] = {"model": None, "checked": False, "error": ""}


def _base_url() -> Optional[str]:
    url = os.environ.get("CLIN_OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
    host = urllib.parse.urlparse(url).hostname or ""
    return url if host in _LOCAL_HOSTS else None  # mai un server remoto


def _post(path: str, body: dict, timeout: float) -> dict:
    req = urllib.request.Request(_base_url() + path, data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def model() -> Optional[str]:
    """Modello locale in uso, o None se il riconoscimento contestuale e' spento."""
    if os.environ.get("CLIN_LLM", "1") == "0" or _base_url() is None:
        return None
    try:
        import clin_settings
        if not clin_settings.load()["modello_locale"]:
            return None
    except Exception:
        pass
    with _lock:
        if _state["checked"]:
            return _state["model"]  # type: ignore[return-value]
        _state["checked"] = True
        try:
            with urllib.request.urlopen(_base_url() + "/api/tags", timeout=2) as r:
                installed = [m["name"] for m in json.load(r).get("models", [])]
        except Exception as exc:
            _state["error"] = f"Ollama non raggiungibile ({exc.__class__.__name__})"
            return None
        wanted = os.environ.get("CLIN_LLM_MODEL")
        order = ([wanted] if wanted else []) + PREFERRED_MODELS
        _state["model"] = next((m for m in order if m in installed), None)
        if not _state["model"]:
            _state["error"] = "nessun modello adatto installato in Ollama (es. ollama pull gemma4:e4b)"
        return _state["model"]  # type: ignore[return-value]


# Entita' gia' calcolate altrove (GLiNER eseguito nel browser dall'estensione):
# [(valore, tipo)] per il documento in lavorazione; None se non usate.
_external: Optional[List[Tuple[str, str]]] = None


def set_external(items: Optional[List[Tuple[str, str]]]) -> None:
    """L'estensione passa i nomi trovati da GLiNER (onnxruntime-web) prima di anonimizzare."""
    global _external
    _external = [(str(v), str(t)) for v, t in items] if items is not None else None
    _cache.clear()


def engine() -> str:
    """Motore per i nomi senza etichetta: "gliner", "ollama" o "" (solo regole)."""
    if _external is not None:
        return "esterno"
    if os.environ.get("CLIN_LLM", "1") == "0":
        return ""
    try:
        import clin_settings
        s = clin_settings.load()
        if not s["modello_locale"]:
            return ""
        wanted = str(s.get("motore", "auto"))
    except Exception:
        wanted = "auto"
    import clin_ner
    if wanted in ("auto", "gliner") and clin_ner.installed():
        return "gliner"
    if wanted in ("auto", "ollama") and model():
        return "ollama"
    return ""


def status() -> str:
    e = engine()
    if e == "gliner":
        import clin_ner
        return "CLINER (servizio locale)" if clin_ner.cliner_dir() else \
            "GLiNER (servizio locale; per CLINER: clin.py ner installa)"
    m = model() if e == "ollama" else None
    return f"modello locale {m}" if m else f"solo regole: {_state['error'] or 'disattivato'}"


@contextmanager
def cache_only():
    """Nel blocco si usano solo risultati gia' calcolati (anteprima, verifiche)."""
    prev = getattr(_local, "cache_only", False)
    _local.cache_only = True
    try:
        yield
    finally:
        _local.cache_only = prev


def _chunks(text: str) -> List[str]:
    out, buf = [], ""
    for line in text.splitlines(keepends=True):
        if len(buf) + len(line) > CHUNK_CHARS and buf:
            out.append(buf)
            buf = ""
        buf += line
    return out + ([buf] if buf.strip() else [])


def is_eponym_at(text: str, start: int) -> bool:
    return bool(_EPONYM_BEFORE.search(text[max(0, start - 40):start]))


_PARTICLES = {"de", "di", "da", "del", "della", "van", "von", "el", "al", "bin", "ben", "dos", "das", "le", "la",
              "lo", "der", "den", "ter", "ten", "zu", "du", "des", "do", "y", "e", "het", "i", "ó", "ní", "nic",
              "uí", "mac", "mc", "an", "und", "zur", "zum", "vom"}


# Parole comuni e del linguaggio clinico che non sono mai nomi di persona, nemmeno con la maiuscola
# o in un referto scritto tutto in maiuscolo ("CONDIZIONI GENERALI BUONE, VIGILE", "Urgente
# Differibile"): li' il modello non ha piu' le maiuscole per distinguere un nome da una frase.
# Solo parole senza omonimi tra nomi e cognomi (niente "Vitali", "Ronchi", "Segni", "Nella", "Dal").
_NOT_NAMES = frozenset("""
    non che come dove quando mentre anche ancora già più meno molto poco tutto tutti tutta tutte ogni
    altro altra altri altre questo questa questi queste quello quella due tre quattro cinque prima dopo
    durante senza sotto sopra presso circa oggi ieri domani con per tra nel nei nelle sul sulla
    paziente pazienti condizioni generali generale buone buona discrete discreta scadute vigile
    orientato orientata collaborante cosciente apiretico apiretica eupnoico eupnoica torace emitorace
    addome addominale cute mucose rosee idratato idratata milza fegato cuore polmone polmoni polmonare
    cardiaco cardiaca ritmo ritmici validi murmure vescicolare rantoli sibili ipofonesi dolente
    palpazione arco margine destra sinistra sinistro bilaterale bilateralmente superiore inferiore
    superiori inferiori anteriore posteriore visita visite controllo controlli esame esami urgente
    urgenza programmata programmato breve curante visti visto vista padre madre fratello sorella figlio
    figlia nonno nonna familiare anamnesi negativa negativo positiva positivo normale normali assenza
    assente assenti presenza presente presenti lieve lievi moderato moderata acuto acuta cronico
    cronica febbre dolore tosse dispnea nausea vomito diarrea terapia farmaco farmaci dose dosi
    compressa compresse mattina giorno giorni settimana settimane mese mesi diagnosi dimissione
    ricovero accesso triage codice colore neurologico neurologica obiettivo esito referto conclusioni
    richiesta motivo inviato inviata accompagnato accompagnata giunge riferisce nega sintomi parametri
    pressione arteriosa frequenza saturazione temperatura peso altezza linfonodi edemi polsi periferici
    arti occhi orecchie faringe tonsille
    lettera referto relazione certificato verbale consulenza scheda cartella prescrizione modulo
    """.split())
_NOT_NAME_SUFFIX = re.compile(r"(?i)^[^\W\d_]{3,}(?:zion[ei]|ment[oi]|ità|[ai]bil[ei]|patia|scopia|grafia|tomia|logia|algia)$")


def not_a_name(token: str) -> bool:
    """Vero per una parola comune o clinica che non puo' far parte del nome di una persona."""
    t = token.strip(" .,;:()[]\"'«»").casefold()
    return t in _NOT_NAMES or bool(_NOT_NAME_SUFFIX.match(t))


# Desinenze dei principi attivi (denominazioni comuni internazionali): bisoprololo, ramipril, apixaban, ceftriaxone…
_DRUG = re.compile(r"(?i)^(?:cef[^\W\d_]{4,}|[^\W\d_]{2,}(?:ololo|april|opril|april[ei]|sartan|statina|prazolo|conazolo|nidazolo|cillina|micina|floxacina|ciclina|xaban|"
                   r"gliflozin|gliptin|glutide|formina|dipina|parina|azepam|azolam|triptan|triptyl\w*|triptilina|semide|tiazide|lattone|olone|tinib|"
                   r"[^\W\d_]{2}mab|ciclovir|navir|buvir|profene|fenac|dronato|trexato|platino|taxel|rubicina|caina|tropina|darone|setron|terolo|tropio|cortisone|tiroxina|zepina|piridolo|apina|metacina|xetina|tralina))$")


def clinical_term(word: str) -> bool:
    """Vero per farmaci, malattie e parole del linguaggio clinico. E' un indizio: un'etichetta («Sig.», «residente in») vale di piu'."""
    import anonymize_engine
    w = word.casefold()
    return not_a_name(w) or w in _CLINICAL_WORDS or bool(_DRUG.match(w)) or w in anonymize_engine._FILE_WORDS \
        or bool(anonymize_engine._CLINICAL_WORD.match(w))


def plausible_person(value: str) -> Optional[str]:
    """Ripulisce un nome proposto; None se non sembra il nome di una persona."""
    value = _TITLE.sub("", " ".join(value.split())).strip(" .,;:()[]\"'«»")
    tokens = value.split()
    if not tokens or len(value) < 2 or len(tokens) > 6 or re.search(r"\d", value):
        return None
    # una virgola sta solo in "ROSSI, MARIO" o "DE LUCA, ANNA MARIA": mai in una frase
    # il punto dopo un'iniziale («K. Stargardt») non chiude una frase
    if value.count(",") > 1 or ("," in value and len(tokens) > 4) \
            or re.search(r"[;:.!?]\s", re.sub(r"(?<![^\W\d_])[^\W\d_]\.\s", "", value)):
        return None
    if any(not_a_name(t) for t in tokens):
        return None
    # scritture senza maiuscole (arabo, persiano, ebraico...): l'iniziale non puo' essere maiuscola
    if not all(t[0].isupper() or (t[0].isalpha() and t[0].lower() == t[0].upper()) or t.lower() in _PARTICLES or re.match(r"(?:h|n|t|bh|mb|gc|nd|ng|bp|dt)-?[^\W\d_]", t)
               and t.lstrip("hntbmgcdp-")[:1].isupper()
               for t in tokens):
        return None
    if all(t.casefold() in _CLINICAL_WORDS or t.casefold() in _PARTICLES for t in tokens):
        return None  # "van Cushing" in "syndroom van Cushing"
    return value


def entities(text: str) -> List[Tuple[str, str]]:
    """Coppie (valore, tipo) gia' verificate: PERSONA, INDIRIZZO e, con CLINER, STRUTTURA, CARTELLA, ID, DOCUMENTO, TELEFONO, EMAIL."""
    key = hashlib.sha256(text.encode("utf-8", "replace")).hexdigest()
    if key in _cache:
        return _cache[key]
    eng = engine()
    if len(text.strip()) < MIN_CHARS and eng != "esterno":   # nomi gia' trovati nel browser: valgono anche nelle celle brevi
        return []
    if getattr(_local, "cache_only", False) and eng != "esterno":  # i nomi gia' calcolati restano disponibili
        return []
    if not eng:
        return []
    if eng == "esterno":  # solo i valori che compaiono in questo testo, con le stesse verifiche
        result = _verified([it for it in _external if it[0] and it[0] in text], text)
        _cache[key] = result
        return result
    if eng == "gliner":
        import clin_ner
        items = clin_ner.entities(text)
        norm = case_normalized(text)
        # seconda lettura per i nomi in minuscolo o maiuscolo; CLINER legge gia' tutto in minuscolo, non serve
        if items is not None and norm != text and not clin_ner.cliner_dir():
            items = items + original_case(clin_ner.entities(norm) or [], text)
        if items is not None:
            result = _verified(items, text)
            _cache[key] = result
            return result
        if not model():          # servizio non disponibile: si ripiega su Ollama, se c'e'
            return []
    m = model()
    found: List[Tuple[str, str]] = []
    for chunk in _chunks(text):
        body = {"model": m, "prompt": PROMPT + chunk, "stream": False, "format": SCHEMA,
                "think": False, "keep_alive": "10m",
                "options": {"temperature": 0, "num_ctx": 8192}}
        try:
            data = _post("/api/generate", body, timeout=180)
            items = json.loads(data.get("response") or "{}").get("entita", [])
        except Exception as exc:
            _state["error"] = f"errore del modello locale ({exc.__class__.__name__})"
            return []  # niente cache: si riprova alla prossima occasione
        found += _verified([(str(it.get("testo", "")), it.get("tipo")) for it in items], text)
    result = list(dict.fromkeys(found))
    _cache[key] = result
    return result


def prime(texts) -> None:
    """
    Celle di testo di una tabella: passano dal modello a gruppi (una chiamata per cella sarebbe lenta) e
    ogni cella riceve i nomi trovati che contiene, anche se e' piu' corta di MIN_CHARS.
    """
    if engine() in ("", "esterno") or getattr(_local, "cache_only", False):
        return
    key = lambda t: hashlib.sha256(t.encode("utf-8", "replace")).hexdigest()  # noqa: E731
    todo = [t for t in dict.fromkeys(texts) if key(t) not in _cache]
    group: List[str] = []
    for i, t in enumerate(todo):
        group.append(t)
        if sum(map(len, group)) >= CHUNK_CHARS or i == len(todo) - 1:
            block = "\n".join(group)
            found = entities(block + " " * max(0, MIN_CHARS - len(block)))
            for cell in group:
                _cache[key(cell)] = [it for it in found if it[0] in cell]
            group = []


_WORD = re.compile(r"[^\W\d_]+(?:['’\-][^\W\d_]+)*")


def case_normalized(text: str) -> str:
    """Parole tutte minuscole o tutte maiuscole con l'iniziale maiuscola ("paola de santis",
    "ГЛЕБ ЗАЙЦЕВ"): GLiNER le riconosce come nomi solo cosi'. Stessa lunghezza del testo."""
    def fix(m):
        w = m.group(0)
        c = w.capitalize() if len(w) > 1 and (w.islower() or w.isupper()) else w
        return c if len(c) == len(w) else w
    return _WORD.sub(fix, text)


def original_case(items, text: str) -> List[Tuple[str, str]]:
    """Riporta i valori trovati nel testo normalizzato a tutte le forme con cui compaiono nel testo."""
    norm = case_normalized(text)
    out = []
    for value, kind in items:
        if not value:
            continue
        start = 0
        while True:
            i = norm.find(value, start)
            if i < 0:
                break
            out.append((text[i:i + len(value)], kind))
            start = i + max(1, len(value))
    return out


def _role_words(value: str) -> bool:
    """"la nuora", "the patient": parentela, ruoli e articoli non sono nomi scritti in minuscolo."""
    import anonymize_engine as ae
    rx = re.compile(r"(?i)(?:" + ae._KIN + "|" + ae._KIN_EU + r"|il|lo|la|le|gli|the|der|die|das|el|los|las|"
                    r"un|una|uno|a|an|paziente|patient|pacient\w*|paciente|medico|doctor|dott\w*)")
    toks = [t for t in value.split() if t.casefold() not in _PARTICLES or t.casefold() == "la"]
    return any(rx.fullmatch(t) for t in toks) or (len(toks) >= 1 and toks[0].casefold() in {"la", "le", "il", "lo"})


_PRODUCT_CODE = re.compile(r"(?i)(?<![^\W\d_])(?:PZN|LOT|lotto|lote|charge\w*|chargen\w*|serien\w*|serial\w*|s/n|matricola|batch|"
                           r"REF|AIC|ATC|ICD\S*|OPS|DRG|LOINC|\w*schlüssel|artikel\w*|modell\w*|model\w*|n[°º.]?\s*de\s*s[ée]rie)"
                           r"[\s.:\-–#°ºnNrRoO]*$")
_GENERIC_PLACE = {w for w in """ospedale ospedaliera ospedaliero azienda clinica casa cura pronto soccorso reparto ambulatorio
    day hospital medicina interna generale chirurgia cardiologia neurologia oncologia pediatria ortopedia urologia
    terapia intensiva unita' unità operativa complessa struttura centro servizio dipartimento istituto presidio
    krankenhaus klinik klinikum station abteilung notaufnahme hôpital hopital service centre hospitalier urgences
    centro salud urgencias servicio hospitalario university universitario universitaria emergency department ward""".split()}


# verbi con cui comincia una richiesta: a inizio frase il modello li scambia per un nome («Riassumi il ricovero»)
_RICHIESTA = frozenset("""riassumi riassuma sintetizza sintetizzi scrivi scriva prepara prepari redigi rediga compila compili elenca elenchi
    controlla controlli verifica verifichi traduci traduca spiega spieghi descrivi descriva analizza analizzi valuta valuti confronta confronti
    correggi corregga rivedi riveda aggiorna aggiorni crea crei genera generi calcola calcoli indica indichi trova trovi riporta riporti
    estrai estragga ordina ordini riscrivi riscriva completa completi summarize summarise write draft prepare list translate explain""".split())


def _verified(items, text: str) -> List[Tuple[str, str]]:
    """Le proposte del modello passano gli stessi controlli, qualunque sia il motore."""
    out = []
    # un nome o un indirizzo non scavalca un a capo: GLiNER nel browser a volte allunga l'intervallo alla riga
    # dopo («Piazza Cavour 108, 20121 Milano⏎063-9768074⏎N» si mangia la N di «N° ricovero»); riga per riga
    # il risultato e' lo stesso del computer
    items = [(piece, kind) for value, kind in items for piece in str(value).split("\n")]
    for value, kind in items:
        value = value.strip()
        if kind == "PERSONA":
            if value.casefold() in _RICHIESTA:
                continue
            if (value.islower() or value.isupper()) and plausible_person(case_normalized(value)) \
                    and not _role_words(value):
                pass  # "paola de santis", "ГЛЕБ ЗАЙЦЕВ": controllato nella forma con le maiuscole
            else:
                value = plausible_person(value) or ""
        elif kind == "INDIRIZZO":
            value = re.sub(r"^(?:in|a|ad|presso|al|allo|alla|ai|nel|nella|da|di)\s+", "", value.strip(" .,;:"))
            value = value if re.search(r"\d", value) and len(value) >= 5 else ""   # «in Via Roma 3»: «in» resta
        elif kind == "STRUTTURA":     # «Ospedale San Camillo di Trento» si', «ospedale» o «Pronto Soccorso» no
            value = value.strip(" .,;:")
            toks = value.split()
            if len(toks) < 2 or len(value) < 6 or re.search(r"\d{3}", value) \
                    or not any(t[0].isupper() and t.casefold() not in _GENERIC_PLACE for t in toks):
                value = ""
        elif kind in ("CARTELLA", "ID", "DOCUMENTO"):   # un codice: cifre dentro, niente frasi ne' valori di laboratorio
            value = value.strip(" .,;:")
            value = re.sub(r"^(?:[^\W\d_]{4,}\s+)+", "", value)      # «Documento 10» e' un titolo: conta solo il codice
            if any(_PRODUCT_CODE.search(text, max(0, m.start() - 30), m.start()) for m in re.finditer(re.escape(value), text)):
                value = ""      # lotto, numero di serie, codice del farmaco: identifica un prodotto, non una persona
            if sum(c.isalnum() for c in value) < 5 or not re.search(r"\d", value) or len(value.split()) > 3 \
                    or re.fullmatch(r"\d{1,2}[./-]\d{1,2}[./-]\d{2,4}|[\d.,]+\s*[^\W\d_]{1,5}(?:/[^\W\d_]+)?", value):
                value = ""
        elif kind == "TELEFONO":
            value = value.strip(" .,;:")
            if sum(c.isdigit() for c in value) < 6 or not re.fullmatch(r"[\d\s+\-./()]+", value):
                value = ""
        elif kind == "EMAIL":
            value = value.strip(" .,;:") if re.fullmatch(r"\S+@\S+\.\S+", value.strip(" .,;:")) else ""
        else:
            value = ""
        if value and value in text:
            out.append((value, kind))
    return list(dict.fromkeys(out))
