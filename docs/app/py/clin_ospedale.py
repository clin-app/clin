"""
Clin - profilo dell'ospedale: cio' che Clin sa di quella struttura, tutto sul computer.

Il profilo contiene:
  * il personale (cognome, nome, ruolo), anche migliaia di persone: riconosciuto in ogni documento e ordine;
  * le sedi («Ospedale San Carlo», «Presidio Nord»);
  * i campi dei moduli: etichette che solo quell'ospedale usa («Rif. int.: AB/2291-K»);
  * facoltativo, l'adattamento di CLINER alle sue cartelle (clin_adatta.py), un file di circa 60 MB.

Dove sta: ~/.clin/ospedale.json (permessi 600, cifrato se c'e' CLIN_CHIAVE) e ~/.clin/modelli/cliner-ospedale.npz.
Si porta sugli altri computer con un file solo, cifrato con una password (`esporta`, `installa`).
Al cruscotto della piattaforma, se collegato, arrivano soltanto numeri (`stato`), mai nomi ne' testi.

`trova` viene chiamata dal motore per ogni testo: l'elenco e' un indice, non una regola per persona, quindi il
tempo non dipende da quanti sono i dipendenti.
"""
from __future__ import annotations

import io
import json
import os
import re
import unicodedata
import zipfile
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

VUOTO: Dict[str, Any] = {"nome": "", "persone": [], "sedi": [], "campi": [], "misura": None, "cruscotto": None}

# tipo di dato mostrato all'utente -> (categoria del motore, etichetta di CLINER)
TIPI: Dict[str, Tuple[str, str]] = {
    "Persona": ("Persone", "person"),
    "Medico o operatore": ("Personale sanitario", "person"),
    "Numero di cartella o codice interno": ("Identificativi clinici", "medical_record_number"),
    "Codice fiscale o tessera": ("ID ufficiali", "national_id_number"),
    "Documento": ("Documenti", "document_number"),
    "Data di nascita": ("Data di nascita", "date_of_birth"),
    "Telefono": ("Contatti", "phone_number"),
    "Email": ("Contatti", "email"),
    "Indirizzo": ("Contatti", "address"),
    "Struttura": ("Struttura sanitaria", "healthcare_facility"),
}
_PERSONE = ("Persona", "Medico o operatore")

_PAROLA = re.compile(r"[^\W\d_]+")
_TITOLO = re.compile(r"(?i)^\s*(?:(?:dott|dr|prof|sig|ing|avv|inf|geom|rag)(?:\.?\s*(?:ssa|ra|na|re))?\.?\s+|(?:dottor|dottoressa|professor|professoressa|signor|signora)\s+)+")
# prima di un cognome da solo: se c'e', il cognome vale anche quando e' una parola comune («dott.ssa Costa»)
_PRIMA = re.compile(r"(?i)(?:\b(?:dott|dr|prof|sig|inf|op|coll)(?:\.?\s*(?:ssa|ra|na|ri))?\.?|\b(?:dottor|dottoressa|professor|professoressa|"
                    r"collega|medico|infermier[ae]|ostetric[ao]|fisioterapista|tecnico|operat\w+|oss|specializzand[ao]|caposala|"
                    r"coordinat\w+|primario|chirurgo|anestesista|refertat[oa]\s+da|firmat[oa]\s+da|firma)\s*:?)\s*$")
# cognomi che in una cartella sono anche parole: da soli, senza un titolo davanti, non si toccano
_COMUNI = frozenset("""
    abate acerbi acqua agnello alba allegri alto amato amore angelo aprile aquila arco argento arena ascella asta
    barba barbieri basile bassi basso battaglia bella belli bello bene bianca bianchi bianco bocca bosco braccio bruna bruni
    bruno buona buoni buono calvi calvo campagna campana campo canale cane cantiere capelli capo capone capra carbone
    cardo carne carta casa cassa castello catena cavalli cavallo cavo ceci cera chiara chiaro chiesa cima cinque colica
    colla colle colli collo colombo colonna conca conte conti corona corpi corrente corte corti corto costa coste croce
    cuoco curto cuore dado dente destro diurno dolce dolci donna donne duro esposito fabbri falco fasce fava fede felice
    ferita ferma fermo ferro festa fiore fiori forte forti fosco fossa franca franco freddi freddo fumo gallo gamba gatti
    gatto gelo gemelli gentile germani ghiaccio giordano giorno giovane giusti giusto gobbi gola grandi grasselli grassi
    grasso grave greco grigi grosso guerra guida infante lago lana lanza latte lazzaro leggeri lente leone lima lisi lungo
    luna lupo maggio magri magro mancini mancino manna mano marino maschi massa matta mela mele merlo mezzo milano miele
    misura monaco monte monti morandi morbidi mora moretti mori moro morte mosca mosso mulo muro naso natale neri nero neve
    noce nove oliva oliveri onda ora ordine orlando orto ossa osso pace padre pagani palazzo palla palma palmo pane parente
    parisi parkinson pasqua passo pasta pastore pelle peloso penna pepe pera pesce petrosi petto piana piano piede piccoli
    piccolo pieri pietra pino pinna piombo placca polpa polso ponte porta porto posta pozzi prato presti primo punto
    quaranta quarto quinto rame ramo rampa recente regina reale ricci ricco riposo riso riva rizzo rocca roma romano rosa
    rossa rossetti rossi rosso rotella rotondo ruggeri russo sacco sala salata sale salute salvi sana sani sano santi santo
    santoro sapone savio scala secco seconda secondo sella selva sera serena sereni sereno serra sesti sesto sette sicura
    silvestri simplex sordi sordo sorrentino spada spalla spina stabile stella stomaco storti sugo taglia taglio tarda
    tasca tedesco tenente terza terzi terzo testa testi tocco toro torre torri tosti tronco tutor unghia uva valente valle
    valli vecchi vecchio vena venturi verde verdi vero viale villa viola visco vita vitale vitali volpe volta zappa zoppi
""".split())
_RUOLO_MEDICO = re.compile(r"(?i)\bmedic|chirurg|primar|dirigente|specializzand|anestesist|radiolog|cardiolog|patolog|pediatra|"
                           r"physician|doctor|arzt|ärztin|médecin|oberarzt|assistenzarzt")

# intestazioni delle esportazioni dell'ufficio personale, nelle lingue dell'interfaccia
_INTESTAZIONI = {
    "cognome": r"cognome|surname|last\s*name|family\s*name|nachname|familienname|nom(?:\s+de\s+famille)?|apellidos?",
    "nome": r"nome|first\s*name|given\s*names?|vorname|pr[ée]nom|nombre",
    "nominativo": r"nominativo|cognome\s*e\s*nome|nome\s*e\s*cognome|cognome\s+nome|nome\s+cognome|dipendente|personale|full\s*name|name|mitarbeiter(?:in)?|salari[ée]|employ[ée]e?",
    "ruolo": r"ruolo|qualifica|profilo(?:\s+professionale)?|mansione|figura(?:\s+professionale)?|role|job\s*title|position|funktion|fonction",
}


def _piatto(testo: str) -> str:
    """Minuscolo e senza accenti, stessa lunghezza del testo."""
    out = []
    for c in testo:
        d = unicodedata.normalize("NFD", c)[0].lower()
        out.append(d if len(d) == 1 else c)
    return "".join(out)


# --------------------------------------------------------------------------- archivio
def _cartella() -> Path:
    import clin_settings
    return clin_settings.DATA_DIR


def _file(nome: str = "ospedale.json") -> Path:
    return _cartella() / nome


def file_modello() -> Path:
    return _cartella() / "modelli" / "cliner-ospedale.npz"


_stato: Dict[str, Any] = {"chiave": None, "profilo": None, "indice": None, "fisso": None}


def usa(profilo: Optional[dict]) -> None:
    """Profilo tenuto in memoria al posto di quello su disco (prove, misura «senza profilo»); None lo toglie."""
    _stato.update(fisso={**VUOTO, **profilo} if profilo is not None else None, chiave=None)


def leggi() -> Dict[str, Any]:
    """Il profilo in uso. Riletto solo se il file cambia."""
    if _stato["fisso"] is not None:
        if _stato["chiave"] != "fisso":
            _stato.update(chiave="fisso", profilo=_stato["fisso"], indice=None)
        return _stato["profilo"]
    try:
        import clin_settings
        st = _file().stat()
        chiave = (st.st_mtime_ns, st.st_size)
    except (OSError, ImportError):       # nessun profilo, o motore nel browser
        if _stato["chiave"] != ():
            _stato.update(chiave=(), profilo=dict(VUOTO), indice=None)
        return _stato["profilo"]
    if chiave != _stato["chiave"]:
        # un profilo che c'e' ma non si legge (chiave mancante) non va ignorato in silenzio: proteggerebbe meno del previsto
        _stato.update(profilo={**VUOTO, **json.loads(clin_settings.read_private(_file()))}, indice=None, chiave=chiave)
    return _stato["profilo"]


def scrivi(**cambi: Any) -> Dict[str, Any]:
    import clin_settings
    nuovo = {**leggi(), **cambi}
    clin_settings.write_private(_file(), json.dumps(nuovo, ensure_ascii=False))
    _stato["chiave"] = None
    return leggi()


def attivo() -> bool:
    p = leggi()
    return bool(p["persone"] or p["sedi"] or p["campi"])


# --------------------------------------------------------------------------- personale: lettura dell'elenco
def _pulito(valore: Any) -> str:
    v = " ".join(str(valore or "").split())
    v = _TITOLO.sub("", v).strip(" ,;.-")
    return v if re.search(r"[^\W\d_]{2,}", v) and not re.search(r"\d", v) else ""


def _dividi(nominativi: List[str], nome_prima: Optional[bool]) -> Tuple[List[Tuple[str, str]], bool]:
    """(cognome, nome) da nominativi interi. Se l'ordine non e' scritto: conta il maiuscolo («ROSSI Mario») e poi il
    fatto che i nomi si ripetono molto piu' dei cognomi. Il secondo valore dice se l'ordine e' certo."""
    certo = nome_prima is not None
    parti = [n.split() for n in nominativi]
    if nome_prima is None:
        misti = [p for p in parti if len(p) > 1 and p[0].isupper() != p[-1].isupper()]
        if len(misti) > len(parti) / 2:
            nome_prima, certo = sum(p[-1].isupper() for p in misti) > len(misti) / 2, True
        else:
            primi = {_piatto(p[0]) for p in parti if len(p) > 1}
            ultimi = {_piatto(p[-1]) for p in parti if len(p) > 1}
            nome_prima = len(primi) < len(ultimi)
            certo = len(parti) >= 30 and min(len(primi), len(ultimi)) < 0.8 * max(len(primi), len(ultimi))
    out = []
    for intero, p in zip(nominativi, parti):
        if "," in intero:                                   # «Rossi, Mario»
            c, n = (x.strip() for x in intero.split(",", 1))
        elif len(p) == 1:
            c, n = p[0], ""
        elif len({x.isupper() for x in p}) == 2 and any(x.isupper() and len(x) > 1 for x in p):
            c = " ".join(x for x in p if x.isupper())
            n = " ".join(x for x in p if not x.isupper())
        else:
            # cognomi con particella: «De Luca Anna», «Anna De Luca»
            k = 1
            if nome_prima:
                while k < len(p) - 1 and _piatto(p[-k - 1]) in _PARTICELLE:
                    k += 1
                c, n = " ".join(p[-k:]), " ".join(p[:-k])
            else:
                while k < len(p) - 1 and _piatto(p[k - 1]) in _PARTICELLE:
                    k += 1
                c, n = " ".join(p[:k]), " ".join(p[k:])
        out.append((c, n))
    return out, certo


_PARTICELLE = {"de", "di", "da", "del", "della", "dello", "degli", "dei", "dal", "dalla", "la", "lo", "li", "le", "van", "von", "der", "den",
               "el", "al", "ben", "bin", "d", "l", "dall", "dell", "mc", "mac", "o", "san", "santa", "sant"}


def leggi_elenco(righe: Sequence[Sequence[Any]]) -> Dict[str, Any]:
    """Righe di un foglio -> {"persone": [[cognome, nome, ruolo]], "scartate": n, "certo": bool}.

    Le colonne si riconoscono dall'intestazione (anche se sopra c'e' un titolo); senza intestazione, il primo
    campo con due o piu' parole e' il nominativo."""
    righe = [[("" if c is None else str(c)).strip() for c in r] for r in righe]
    righe = [r for r in righe if any(r)]
    colonne: Dict[str, int] = {}
    inizio, nome_prima = 0, None
    for i, r in enumerate(righe[:15]):
        trovate = {}
        for chiave, rx in _INTESTAZIONI.items():
            for j, cella in enumerate(r):
                if j not in trovate.values() and re.fullmatch(rx, cella.strip(" .:*").lower()):
                    trovate[chiave] = j
                    break
        # «nom» e' il cognome in francese, ma «Nome» da solo con «Cognome» accanto e' il nome: bastano le due colonne
        if "nominativo" in trovate or {"cognome", "nome"} <= set(trovate) or "cognome" in trovate:
            colonne, inizio = trovate, i + 1
            testa = r[trovate["nominativo"]].lower() if "nominativo" in trovate else ""
            if "cognome" in testa and "nome" in testa.replace("cognome", ""):
                nome_prima = testa.replace("cognome", "#").find("nome") < testa.find("cognome")
            break
    dati = righe[inizio:]
    ruolo = lambda r: r[colonne["ruolo"]] if colonne.get("ruolo", 99) < len(r) else ""
    if "cognome" in colonne:
        prendi = lambda r, k: _pulito(r[colonne[k]]) if colonne.get(k, 999) < len(r) else ""
        persone = [[prendi(r, "cognome"), prendi(r, "nome"), ruolo(r)] for r in dati]
        certo = True
    else:
        j = colonne.get("nominativo")
        if j is None:
            larghezza = max((len(r) for r in dati), default=0)
            punti = [sum(1 for r in dati if k < len(r) and len(_pulito(r[k]).split()) >= 2) for k in range(larghezza)]
            due = [sum(1 for r in dati if k < len(r) and len(_pulito(r[k]).split()) == 1) for k in range(larghezza)]
            j = punti.index(max(punti)) if punti and max(punti) >= len(dati) / 2 else None
            if j is None and len(due) >= 2 and min(due[:2]) >= len(dati) / 2:      # due colonne senza intestazione
                dati = [[f"{r[0]} {r[1]}" if len(r) > 1 else r[0]] for r in dati]
                j = 0
        nomi = [_pulito(r[j]) if j is not None and j < len(r) else "" for r in dati]
        coppie, certo = _dividi(nomi, nome_prima)
        persone = [[c, n, ruolo(r)] for (c, n), r in zip(coppie, dati)]
    buone = [p for p in persone if len(_piatto(p[0])) >= 2]
    return {"persone": buone, "scartate": len(persone) - len(buone), "certo": certo}


def leggi_file_elenco(percorso: Path) -> Dict[str, Any]:
    """Excel, CSV o testo (una persona per riga). Di un Excel si prende il foglio che da' piu' persone."""
    percorso = Path(percorso)
    if percorso.suffix.lower() == ".txt":
        from clin_text import _read_text
        return leggi_testo_elenco(_read_text(percorso))
    from tabular_engine import load_table
    fogli = [leggi_elenco(s.rows) for s in load_table(percorso).sheets]
    return max(fogli, key=lambda f: len(f["persone"])) if fogli else {"persone": [], "scartate": 0, "certo": True}


def leggi_testo_elenco(testo: str) -> Dict[str, Any]:
    """Elenco incollato: una persona per riga, con o senza colonne separate da tabulazione o punto e virgola."""
    return leggi_elenco([re.split(r"\t|;", r) for r in testo.splitlines()])


def scambia(persone: List[list]) -> List[list]:
    """Cognome e nome invertiti: li rimette a posto (pulsante dell'anteprima)."""
    return [[n or c, c if n else "", r] for c, n, r in persone]


def aggiungi_persone(persone: Iterable[Sequence[str]], sostituisci: bool = False) -> int:
    """Aggiunge al profilo senza doppioni; restituisce quante persone nuove. Chi non c'e' piu' nell'elenco resta:
    nelle cartelle di ieri il suo nome compare ancora."""
    vecchie = [] if sostituisci else leggi()["persone"]
    tutte = {(_piatto(c), _piatto(n)): [c, n, r] for c, n, r in vecchie}
    prima = len(tutte)
    for c, n, r in persone:
        chiave = (_piatto(c), _piatto(n))
        if chiave not in tutte or r:
            tutte[chiave] = [c, n, r]
    scrivi(persone=sorted(tutte.values(), key=lambda p: (_piatto(p[0]), _piatto(p[1]))))
    return len(tutte) - prima


def aggiungi_sede(nome: str) -> None:
    nome = " ".join(nome.split())
    if len(nome) < 4:
        raise ValueError("Scrivere il nome per intero, per esempio «Ospedale San Carlo».")
    scrivi(sedi=sorted({*leggi()["sedi"], nome}))


def aggiungi_campo(etichetta: str, tipo: str) -> None:
    etichetta = " ".join(etichetta.split()).strip(" :.")
    if len(etichetta) < 2 or tipo not in TIPI:
        raise ValueError(f"Servono l'etichetta del modulo e un tipo fra: {', '.join(TIPI)}.")
    scrivi(campi=[c for c in leggi()["campi"] if _piatto(c[0]) != _piatto(etichetta)] + [[etichetta, tipo]])


# --------------------------------------------------------------------------- riconoscimento
def _parole(testo: str) -> Tuple[str, ...]:
    return tuple(_PAROLA.findall(_piatto(testo)))


def _indice() -> Dict[str, Any]:
    """Forme intere (tuple di parole -> categoria, con un'iniziale al posto del nome) e cognomi da soli."""
    if _stato["indice"] is not None:
        return _stato["indice"]
    forme: Dict[Tuple[str, ...], str] = {}
    iniziali: Dict[Tuple[str, ...], str] = {}
    cognomi: Dict[Tuple[str, ...], str] = {}
    for cognome, nome, ruolo in _stato["profilo"]["persone"]:
        cat = "Medici" if _RUOLO_MEDICO.search(ruolo or "") else "Personale sanitario"
        c, n = _parole(cognome), _parole(nome)
        if not c:
            continue
        if n:
            for f in {c + n, n + c, c + n[:1], n[:1] + c}:
                forme.setdefault(f, cat)
            for i in {(n[0][0],), tuple(x[0] for x in n[:2])}:
                iniziali.setdefault(i + c, cat)
                iniziali.setdefault(c + i, cat)
        elif len(c) > 1:
            forme.setdefault(c, cat)
        if len("".join(c)) >= 3:
            cognomi.setdefault(c, cat)
    sedi = [re.compile(r"(?<!\w)" + r"\s+".join(map(re.escape, _piatto(s).split())) + r"(?!\w)") for s in _stato["profilo"]["sedi"]]
    campi = [(re.compile(r"(?<!\w)" + r"\s*".join(map(re.escape, re.findall(r"\w+|[^\w\s]", _piatto(e)))) + r"\s*[:.\-–=#]{0,3}[ \t]*"), t)
             for e, t in _stato["profilo"]["campi"]]
    _stato["indice"] = {"forme": forme, "iniziali": iniziali, "cognomi": cognomi,
                         "lunga": max(map(len, [*forme, *iniziali, *cognomi]), default=0), "sedi": sedi, "campi": campi}
    return _stato["indice"]


# il valore di un campo si prende solo se ha la forma di quel dato: un'etichetta ambigua non deve mangiare la clinica
_VALORE = {
    "persona": re.compile(r"(?:[^\W\d_][\w.'’\-]*,?[ \t]{1,2}){0,4}[^\W\d_][\w'’\-]+"),
    "Telefono": re.compile(r"[+(]?\d[\d \-./()]{4,18}\d"),
    "Email": re.compile(r"\S+@\S+\.\w+"),
    "Data di nascita": re.compile(r"\d{1,4}[./\- ]\d{1,2}[./\- ]\d{2,4}|\d{1,2}\s+[^\W\d_]{3,10}\s+\d{4}"),
    "Indirizzo": re.compile(r"[^\W\d_][^\n\t]{3,70}?\d[\w/]*(?:[ \t,\-]+\d{5})?(?:[ \t]+[^\W\d_][\w'’]+){0,3}"),
    "Struttura": re.compile(r"[^\W\d_][^\n\t;]{3,60}"),
    "codice": re.compile(r"(?=[^\s;,]*\d)[\w][\w./\\\-]{2,24}"),
}


def trova(testo: str) -> List[Tuple[int, int, str]]:
    """(inizio, fine, categoria) di personale, sedi e campi del profilo nel testo."""
    profilo = leggi()
    if not (profilo["persone"] or profilo["sedi"] or profilo["campi"]) or not testo:
        return []
    import clin_llm
    ix = _indice()
    piatto = _piatto(testo)
    out: List[Tuple[int, int, str]] = []
    parole = [(m.group(), m.start(), m.end()) for m in _PAROLA.finditer(piatto)] if ix["lunga"] else []
    i = 0
    while i < len(parole):
        passo = 1
        for k in range(min(ix["lunga"], len(parole) - i), 0, -1):
            gruppo = tuple(p[0] for p in parole[i:i + k])
            cat = ix["forme"].get(gruppo) if k > 1 else None
            a, b = parole[i][1], parole[i + k - 1][2]
            if cat and not _vicine(testo, parole[i:i + k]):
                cat = None
            if cat and testo[a:b].islower() and all(g in _COMUNI or clin_llm.not_a_name(g) for g in gruppo):
                cat = None                                       # «costa destra» scritto tutto minuscolo
            if not cat:     # con un'iniziale servono le maiuscole: «M. Rossi», non «e costa»
                cat = ix["iniziali"].get(gruppo)
                if cat and not (_vicine(testo, parole[i:i + k]) and all(testo[p[1]].isupper() for p in parole[i:i + k] if p[0] not in _PARTICELLE or len(p[0]) == 1)):
                    cat = None
            if not cat:
                cat = ix["cognomi"].get(gruppo)
                if cat and not (_vicine(testo, parole[i:i + k]) and _cognome_da_solo(testo, gruppo, a, b, clin_llm)):
                    cat = None
            if cat:
                out.append((a, b, cat))
                passo = k
                break
        i += passo
    for rx in ix["sedi"]:
        out += [(m.start(), m.end(), "Struttura sanitaria") for m in rx.finditer(piatto)]
    for rx, tipo in ix["campi"]:
        valore = _VALORE["persona" if tipo in _PERSONE else tipo if tipo in _VALORE else "codice"]
        for m in rx.finditer(piatto):
            v = valore.match(testo, m.end())
            if v and tipo in _PERSONE:
                v = v if clin_llm.plausible_person(clin_llm.case_normalized(v.group())) else None
            if v:
                out.append((v.start(), v.end(), TIPI[tipo][0]))
    return out


def _vicine(testo: str, gruppo) -> bool:
    """Fra le parole di un nominativo solo spazi, virgola, trattino, apostrofo; il punto solo dopo un'iniziale."""
    for (p, _, b), (_, a, _) in zip(gruppo, gruppo[1:]):
        fra = testo[b:a]
        if len(fra) > 4 or not re.fullmatch(r"[\s,.'’\-]+", fra) or ("." in fra and len(p) > 1) or fra.count("\n") > 1:
            return False
    return True


def _cognome_da_solo(testo: str, gruppo: Tuple[str, ...], a: int, b: int, clin_llm) -> bool:
    """Un cognome senza nome: con un titolo davanti sempre; altrimenti con la maiuscola e se non e' una parola
    comune, un termine clinico o un eponimo («segno di Murphy»)."""
    if clin_llm.is_eponym_at(testo, a) or not any(testo[x].isupper() for x in range(a, b)):
        return False
    if _PRIMA.search(testo[max(0, a - 30):a]):
        return True
    unite = "".join(gruppo)
    if len(unite) < 4 or (len(gruppo) == 1 and (unite in _COMUNI or unite in clin_llm._CLINICAL_WORDS or clin_llm.not_a_name(unite))):
        return False
    # «Via Bellucci», «Ospedale Bellucci»: ci pensano le regole degli indirizzi e delle strutture
    return not re.search(r"(?i)\b(?:via|viale|piazza|corso|largo|metodo|tecnica|protocollo|legge|punteggio|indice|formula)\s+(?:di\s+)?$", testo[max(0, a - 20):a])


# --------------------------------------------------------------------------- cartelle di esempio
MAX_ESEMPI, MIN_VERIFICATI = 30, 10
_ESTENSIONI = {".pdf", ".docx", ".pptx", ".txt", ".md", ".rtf", ".doc", ".eml", ".msg", ".jpg", ".jpeg", ".png", ".tif", ".tiff"}


def testo_di(percorso: Path) -> str:
    import anonymize_engine as ae
    import clin_ocr
    import clin_text
    ext = Path(percorso).suffix.lower()
    if ext == ".pdf" or ext in clin_ocr.IMAGE_SUFFIXES:
        pagine = []
        with clin_ocr.open_as_pdf(Path(percorso)) as doc:
            for pagina in doc:
                t = pagina.get_text("text", sort=True)
                if not t.strip() and clin_ocr.available():
                    t = ae._PageIndex(pagina, clin_ocr.ocr_words(pagina)).text
                pagine.append(t)
        return "\n".join(pagine)
    return clin_text._docx_text(percorso) if ext == ".docx" else clin_text._pptx_text(percorso) if ext == ".pptx" else clin_text._read_text(percorso)


def _tipo(categoria: str, valore: str) -> Optional[str]:
    """Tipo mostrato all'utente per un tratto coperto da Clin; None per cio' che il modello non impara (date, eta')."""
    if categoria == "Contatti":
        return "Email" if "@" in valore else "Indirizzo" if re.search(r"[^\W\d_]{3,}", valore) else "Telefono"
    if categoria in ("Nome paziente", "Persone", "Ricorrenze nominativo"):
        return "Persona"
    if categoria in ("Medici", "Personale sanitario"):
        return "Medico o operatore"
    return next((t for t, (c, _) in TIPI.items() if c == categoria), None)


def proposta(testo: str) -> List[list]:
    """Cio' che Clin coprirebbe adesso: [[inizio, fine, tipo]]."""
    from anonymize_engine import collect_names
    from clin_text import _TITLE_PREFIX, find_spans
    out = []
    for s, e, cat in find_spans(testo, names=collect_names(testo)):
        m = _TITLE_PREFIX.match(testo[s:e])
        s += m.end() if m and s + m.end() < e else 0
        tipo = _tipo(cat, testo[s:e])
        if tipo:
            out.append([s, e, tipo])
    return out


def raccogli_esempi(cartella: Path, avanza=lambda fatto, tutti: None) -> Dict[str, int]:
    """Legge MAX_ESEMPI cartelle cliniche prese qua e la' nella cartella scelta, e propone i dati da coprire."""
    import random
    cartella = Path(cartella).expanduser()
    file = sorted(p for p in cartella.rglob("*") if p.is_file() and p.suffix.lower() in _ESTENSIONI and not p.name.startswith((".", "~$")))
    random.Random(7).shuffle(file)
    esempi, visti, saltati = [], set(), 0
    for p in file:
        if len(esempi) == MAX_ESEMPI:
            break
        avanza(len(esempi), MAX_ESEMPI)
        try:
            t = testo_di(p).strip()
        except Exception:
            t = ""
        if len(t) < 80 or t in visti:
            saltati += 1
            continue
        visti.add(t)
        esempi.append({"nome": p.name, "testo": t[:20000], "dati": [], "verificato": False})
    for i, e in enumerate(esempi):
        avanza(i, len(esempi))
        e["dati"] = proposta(e["testo"])
    salva_esempi(esempi)
    return {"letti": len(esempi), "saltati": saltati, "trovati": len(file)}


def salva_esempi(esempi: List[dict]) -> None:
    import clin_settings
    clin_settings.write_private(_file("ospedale_esempi.json"), json.dumps(esempi, ensure_ascii=False))


def esempi() -> List[dict]:
    import clin_settings
    try:
        return json.loads(clin_settings.read_private(_file("ospedale_esempi.json")))
    except FileNotFoundError:
        return []


def cancella_esempi() -> None:
    _file("ospedale_esempi.json").unlink(missing_ok=True)


def dividi(tutti: List[dict]) -> Tuple[List[dict], List[dict]]:
    """(per imparare, per misurare): una cartella controllata su due non viene mai usata per imparare. Quelle non
    controllate non servono a nessuno dei due: insegnerebbero al modello i suoi stessi errori."""
    verificati = [e for e in tutti if e["verificato"]]
    return verificati[::2], verificati[1::2]


def etichetta_prima(testo: str, inizio: int) -> str:
    """L'etichetta di modulo che introduce il valore in `inizio` («Rif. int.: …»), o ""."""
    m = re.search(r"(?:^|\s{2,}|\t|[;|])\s*([^\W\d_][^:;|\t\n]{1,38}?)\s*[:#=]\s*$", testo[testo.rfind("\n", 0, inizio) + 1:inizio])
    return m.group(1) if m else ""


def impara_campi(esempi_verificati: List[dict]) -> List[list]:
    """Etichette dei moduli che precedono sempre un dato personale: viste almeno due volte, e mai davanti ad altro."""
    visti: Dict[str, Dict[str, int]] = {}
    nomi: Dict[str, str] = {}
    for e in esempi_verificati:
        for s, _, tipo in e["dati"]:
            nome = etichetta_prima(e["testo"], s)
            if nome:
                k = _piatto(nome)
                nomi.setdefault(k, nome)
                visti.setdefault(k, {}).setdefault(tipo, 0)
                visti[k][tipo] += 1
    out = []
    for k, tipi in visti.items():
        tipo, n = max(tipi.items(), key=lambda x: x[1])
        rx = re.compile(r"(?<!\w)" + re.escape(k) + r"\s*[:#=]\s*\S")
        volte = sum(len(rx.findall(_piatto(e["testo"]))) for e in esempi_verificati)
        if n >= 2 and n >= 0.9 * volte:
            out.append([nomi[k], tipo])
    return out


def misura(prova: List[dict]) -> Dict[str, Any]:
    """Su cartelle controllate da una persona: quanti dati Clin copre (per almeno il 90% dei caratteri) quante
    parole copre senza motivo e quante cartelle restano del tutto pulite (nemmeno un dato sfuggito)."""
    dati = coperti = inutili = pulite = 0
    for e in prova:
        tratti = proposta(e["testo"])
        dentro, prima = set(), dati - coperti
        for s, f, _ in tratti:
            dentro.update(range(s, f))
        for s, f, _ in e["dati"]:
            lettere = [i for i in range(s, f) if e["testo"][i].isalnum()]
            dati += 1
            coperti += sum(i in dentro for i in lettere) >= 0.9 * len(lettere)
        pulite += dati - coperti == prima
        inutili += sum(1 for s, f, _ in tratti if not any(a < f and s < b for a, b, _ in e["dati"]))
    return {"cartelle": len(prova), "dati": dati, "coperti": coperti, "inutili": inutili, "pulite": pulite}


# --------------------------------------------------------------------------- adattamento di CLINER
def _riavvia_modello() -> None:
    import clin_llm
    import clin_ner
    clin_llm._cache.clear()
    clin_ner._ask({"stop": True}, 5)
    for _ in range(40):
        if not clin_ner._ask({"ping": True}, 1):
            return
        import time
        time.sleep(0.25)


def modello_adattato() -> str:
    """"attivo", "spento" (c'e', ma si usa l'originale) oppure "" (mai fatto)."""
    f = file_modello()
    return "attivo" if f.exists() else "spento" if f.with_suffix(".spento").exists() else ""


def usa_modello(adattato: bool) -> None:
    f = file_modello()
    da, a = (f.with_suffix(".spento"), f) if adattato else (f, f.with_suffix(".spento"))
    if da.exists():
        os.replace(da, a)
        _riavvia_modello()


def migliore(prima: dict, dopo: dict) -> bool:
    """Gli errori in tutto (dati sfuggiti e parole coperte per sbaglio) non aumentano, e i dati sfuggiti in piu' sono al massimo
    l'1%: su poche cartelle un dato in meno e' un caso, non un peggioramento."""
    persi = prima["coperti"] - dopo["coperti"]
    return persi <= prima["dati"] // 100 and persi + dopo["inutili"] - prima["inutili"] <= 0


def adatta(avanza=lambda fase, quota: None, annullato=lambda: False) -> Dict[str, Any]:
    """Impara dalle cartelle di esempio e misura prima e dopo su cartelle che non ha usato per imparare.
    Tiene il nuovo modello solo se e' `migliore`; alla fine cancella le cartelle di esempio."""
    import clin_adatta
    tutti = esempi()
    impara, prova = dividi(tutti)
    if sum(e["verificato"] for e in tutti) < MIN_VERIFICATI:
        raise ValueError(f"Controllare almeno {MIN_VERIFICATI} cartelle: servono per sapere se il risultato è migliore.")
    prima_profilo, prima_stato = dict(leggi()), modello_adattato()
    usa_modello(False)
    avanza("misura", 0.0)
    try:
        usa({})                             # Clin com'e' appena installato: ne' elenco ne' campi ne' adattamento
        _riavvia_modello()
        iniziale = misura(prova)
    finally:
        usa(None)
        usa_modello(prima_stato == "attivo")
        _riavvia_modello()
    nuovi = [c for c in impara_campi(impara) if _piatto(c[0]) not in {_piatto(x[0]) for x in prima_profilo["campi"]}]
    scrivi(campi=prima_profilo["campi"] + nuovi)
    f, vecchio, tenuto = file_modello(), file_modello().with_suffix(".prima"), False
    senza = misura(prova)
    if prima_stato:                         # si continua dall'adattamento di prima, che resta da parte finche' il nuovo non vince
        os.replace(f if prima_stato == "attivo" else f.with_suffix(".spento"), vecchio)
    try:
        rapporto = clin_adatta.esegui(impara, f, avanza, annullato, vecchio if prima_stato else None)
        if rapporto["tenuto"]:
            _riavvia_modello()
            avanza("misura", 1.0)
            dopo = misura(prova)
            tenuto = migliore(senza, dopo)
    except BaseException:
        scrivi(campi=prima_profilo["campi"])
        raise
    finally:
        if not tenuto:
            f.unlink(missing_ok=True)
            if prima_stato:
                os.replace(vecchio, f if prima_stato == "attivo" else f.with_suffix(".spento"))
        vecchio.unlink(missing_ok=True)
        _riavvia_modello()
    import datetime
    esito = {"quando": datetime.date.today().isoformat(), "iniziale": iniziale, "profilo": senza, "dopo": dopo if tenuto else senza, "tenuto": tenuto,
             "esempi": len(tutti), "verificati": sum(e["verificato"] for e in tutti), "campi": len(nuovi), "generale": rapporto}
    scrivi(misura=esito)
    cancella_esempi()
    return esito


# --------------------------------------------------------------------------- un file per gli altri computer
_TESTA = b"CLIN-PROFILO-1\n"


def _cifrario(password: str, sale: bytes):
    import base64
    import hashlib
    try:
        from cryptography.fernet import Fernet
    except ImportError:
        raise ValueError("Serve il pacchetto «cryptography»: python3 -m pip install cryptography") from None
    if len(password) < 12:
        raise ValueError("La password del profilo deve avere almeno 12 caratteri.")
    return Fernet(base64.urlsafe_b64encode(hashlib.scrypt(password.encode(), salt=sale, n=2**15, r=8, p=1, maxmem=2**26, dklen=32)))


def esporta(percorso: Path, password: str) -> Path:
    """Profilo e adattamento in un file solo, cifrato: contiene i nomi del personale."""
    sale = os.urandom(16)
    chiave = _cifrario(password, sale)
    memoria = io.BytesIO()
    with zipfile.ZipFile(memoria, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("ospedale.json", json.dumps({**leggi(), "cruscotto": None}, ensure_ascii=False))
        if file_modello().exists():
            z.write(file_modello(), "modello.npz")
    percorso = Path(percorso).expanduser()
    fd = os.open(percorso, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as fh:
        fh.write(_TESTA + sale + chiave.encrypt(memoria.getvalue()))
    return percorso


def installa(percorso: Path, password: str) -> Dict[str, Any]:
    """Mette su questo computer il profilo preparato altrove, al posto di quello che c'era."""
    dati = Path(percorso).expanduser().read_bytes()
    if not dati.startswith(_TESTA):
        raise ValueError("Non è un profilo di Clin.")
    n = len(_TESTA)
    chiave = _cifrario(password, dati[n:n + 16])
    from cryptography.fernet import InvalidToken
    try:
        chiaro = chiave.decrypt(dati[n + 16:])
    except InvalidToken:
        raise ValueError("Password sbagliata, o file rovinato.") from None
    with zipfile.ZipFile(io.BytesIO(chiaro)) as z:
        profilo = json.loads(z.read("ospedale.json"))
        modello = z.read("modello.npz") if "modello.npz" in z.namelist() else None
    scrivi(**{k: profilo[k] for k in VUOTO if k in profilo and k != "cruscotto"})
    f = file_modello()
    f.with_suffix(".spento").unlink(missing_ok=True)
    if modello:
        f.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        fd = os.open(f, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "wb") as fh:
            fh.write(modello)
    else:
        f.unlink(missing_ok=True)
    _riavvia_modello()
    return stato()


def svuota() -> None:
    """Toglie da questo computer personale, sedi, campi, esempi, correzioni e adattamento."""
    for f in (_file(), _file("ospedale_esempi.json"), _file("impara.json"), _file("corretti.json"), file_modello(), file_modello().with_suffix(".spento"), file_modello().with_suffix(".prima")):
        f.unlink(missing_ok=True)
    _stato["chiave"] = None
    _riavvia_modello()


# --------------------------------------------------------------------------- cruscotto della piattaforma
def stato() -> Dict[str, int]:
    """I soli numeri che il cruscotto puo' ricevere."""
    p, e, m = leggi(), esempi(), leggi()["misura"]
    quota = lambda x: round(1000 * x["coperti"] / x["dati"]) if x and x["dati"] else 0
    return {"persone": len(p["persone"]), "sedi": len(p["sedi"]), "campi": len(p["campi"]),
            "esempi": len(e) or (m or {}).get("esempi", 0), "verificati": sum(x["verificato"] for x in e) or (m or {}).get("verificati", 0),
            "prima": quota(m and m["iniziale"]), "dopo": quota(m and m["dopo"]), "adattato": int(modello_adattato() == "attivo")}


def collega(codice: str) -> None:
    """Collega questo computer al cruscotto con il codice mostrato li' («https://cruscotto#segreto»), e manda i numeri."""
    indirizzo, _, codice = codice.strip().partition("#")
    if not codice or not re.fullmatch(r"https://[\w.\-]+(?::\d+)?|http://(?:localhost|127\.0\.0\.1)(?::\d+)?", indirizzo):
        raise ValueError("Codice non valido: copiarlo per intero dal cruscotto, comincia con https://")
    _manda(indirizzo, codice)
    scrivi(cruscotto={"indirizzo": indirizzo, "codice": codice})


def scollega() -> None:
    scrivi(cruscotto=None)


def aggiorna_cruscotto() -> bool:
    """Manda i numeri se il computer e' collegato. Se il cruscotto non risponde non succede nulla: si riprova alla prossima."""
    c = leggi()["cruscotto"]
    if not c:
        return False
    try:
        _manda(c["indirizzo"], c["codice"])
        return True
    except ValueError:
        return False


def _manda(indirizzo: str, codice: str) -> None:
    import urllib.error
    import urllib.request
    req = urllib.request.Request(indirizzo + "/v1/profilo", data=json.dumps(stato()).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "Authorization": f"Bearer {codice}", "User-Agent": "clin"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            r.read()
    except urllib.error.HTTPError as exc:
        raise ValueError("Codice non valido o revocato: crearne uno nuovo nel cruscotto." if exc.code == 401 else f"Il cruscotto ha risposto {exc.code}.") from None
    except (urllib.error.URLError, TimeoutError, OSError):
        raise ValueError("Il cruscotto non risponde: controllare indirizzo e rete.") from None
