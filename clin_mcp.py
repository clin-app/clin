"""
Clin - Server MCP (Model Context Protocol) locale, senza dipendenze.

Permette a Claude Desktop, Claude Code, Cursor e agli altri client MCP di
leggere documenti sanitari SOLO in forma anonimizzata: l'IA riceve il
percorso del file, Clin lo apre su questo computer e restituisce il testo
con i dati sensibili gia' sostituiti da segnaposto, e solo dopo che una persona
l'ha controllato e approvato (clin_approva.py). Il contenuto originale non lascia
mai il computer.

Avvio (lo fa il client MCP): python3 clin.py mcp
Cartelle consultabili: variabile CLIN_CARTELLE (separate da ':'),
in assenza la sola cartella home dell'utente.
"""

from __future__ import annotations

import json
import os
import sys
import traceback
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

from clin_text import DEFAULT_LEVEL, SUPPORTED_SUFFIXES, anonymize_file, check_path

SERVER_INFO = {"name": "clin", "version": "2.0.0"}
PROTOCOL_VERSION = "2025-06-18"

INSTRUCTIONS = (
    "Clin pseudonimizza documenti sanitari in locale. Quando l'utente chiede di "
    "lavorare su un referto, una cartella clinica, una lettera di dimissione o un "
    "foglio di dati di pazienti presente sul suo computer, usa lo strumento "
    "`anonimizza_documento` con il percorso del file invece di chiedergli di "
    "incollarne il contenuto. I segnaposto come [PAZIENTE_1] o [DATA_NASCITA_1] "
    "sostituiscono dati personali: usali cosi' come sono nella risposta e non "
    "tentare di ricostruirli. Ogni testo arriva solo dopo che una persona l'ha controllato e approvato nella finestra di Clin: se la risposta dice che manca l'approvazione, dillo all'utente, aspetta e ripeti la richiesta; non approvare al suo posto. Se l'utente incolla direttamente dati identificativi "
    "in chat, ricordagli che quei dati sono gia' stati inviati e suggerisci per la "
    "volta successiva lo strumento Clin o la modalita' appunti."
)

TOOLS = [
    {
        "name": "anonimizza_documento",
        "title": "Leggi un documento sanitario pseudonimizzato",
        "description": (
            "Apre un documento sul computer dell'utente (PDF, Word, email .msg/.eml, Excel, CSV, "
            "TXT, immagini JPG/PNG/TIFF lette con OCR) e ne restituisce il testo con i dati sensibili sostituiti da "
            "segnaposto ([PAZIENTE_1], [ID_1], [DATA_NASCITA_1], [MEDICO_1]...). "
            "Il contenuto originale non viene mai trasmesso. Prima una persona controlla il testo e lo approva: "
            "finche' non lo fa, lo strumento risponde che l'approvazione manca."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "percorso": {"type": "string",
                             "description": "Percorso assoluto del file (anche con ~)."},
            },
            "required": ["percorso"],
        },
        "annotations": {"readOnlyHint": True, "openWorldHint": False},
    },
    {
        "name": "crea_copie_anonime",
        "title": "Crea copie pseudonimizzate dei documenti",
        "description": (
            "Crea sul computer dell'utente copie pseudonimizzate (PDF con riquadri neri "
            "irreversibili, fogli di calcolo con pseudonimi) di un file o di tutti i "
            "documenti di una cartella, sottocartelle comprese. I documenti non modificati "
            "dall'ultima volta non vengono rielaborati. Ogni copia compare nella cartella di destinazione solo "
            "dopo che una persona l'ha controllata e approvata. Restituisce il numero di file, la cartella e i "
            "nomi (neutri) delle copie approvate, nessun contenuto."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "percorso": {"type": "string", "description": "File o cartella."},
            },
            "required": ["percorso"],
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "openWorldHint": False},
    },
]


def allowed_roots() -> List[Path]:
    raw = os.environ.get("CLIN_CARTELLE", "").strip()
    if raw:
        return [Path(p).expanduser() for p in raw.split(os.pathsep) if p.strip()]
    return [Path.home()]


ATTESA_MCP = 45      # secondi: i client MCP interrompono uno strumento che tace per un minuto


def tool_anonimizza_documento(args: Dict[str, Any], secondi: float = ATTESA_MCP) -> str:
    """Il testo pseudonimizzato, dopo l'ok di una persona. Chiave uguale a clin_guard: un file si approva una volta sola."""
    import hashlib
    import clin
    import clin_approva
    import clin_guard
    path = check_path(Path(str(args.get("percorso", ""))), allowed_roots())
    st = path.stat()
    key = hashlib.sha256(f"ok|{path}|{st.st_size}|{st.st_mtime_ns}".encode()).hexdigest()[:24]
    ok = clin_approva.passa(Path(clin.MAP_DIR) / "letture", f"{key}.txt", str(path), lambda: clin_guard.testo_per_ia(path, allowed_roots()), secondi)
    return ok.read_text(encoding="utf-8")


SKIP_DIRS = {"Clin_anonimizzati", "node_modules", "__pycache__"}
INDEX_NAME = ".clin-indice.json"
# dataset statistici: convertiti in CSV (con le etichette dei valori) e anonimizzati come un foglio
STAT_EXT = {".sav", ".zsav", ".por", ".dta", ".sas7bdat", ".xpt"}


def _stat_to_csv(src: Path, dst: Path) -> None:
    """Dataset SPSS, Stata o SAS in CSV. Richiede pandas (e pyreadstat per SPSS): ImportError se mancano."""
    import pandas as pd
    ext = src.suffix.lower()
    if ext == ".dta":
        df = pd.read_stata(src)
    elif ext in (".sas7bdat", ".xpt"):
        df = pd.read_sas(src, encoding="latin-1")
    elif ext == ".por":
        import pyreadstat
        df, _ = pyreadstat.read_por(str(src), apply_value_formats=True)
    else:
        import pyreadstat  # noqa: F401  (pandas lo usa per i .sav)
        df = pd.read_spss(src)
    df.to_csv(dst, index=False)


def _documents(target: Path) -> Dict[Path, List[Path]]:
    """Documenti supportati della cartella e delle sottocartelle, raggruppati per cartella."""
    import clin_settings
    from clin_text import _is_forbidden_path
    groups: Dict[Path, List[Path]] = {}
    for dirpath, dirs, names in os.walk(target):
        d = Path(dirpath)
        dirs[:] = sorted(x for x in dirs if not x.startswith(".") and x not in SKIP_DIRS
                         and not (d / x).is_symlink() and not _is_forbidden_path(d / x))
        files = sorted(f for f in (d / n for n in names if not n.startswith((".", "~$")))
                       if f.is_file() and not f.is_symlink()
                       and f.suffix.lower() in SUPPORTED_SUFFIXES - {".md"} and not _is_forbidden_path(f)
                       and not clin_settings.is_excluded(f))
        if files:
            groups[d] = files
    return groups


def chiave(f: Path, base: Path) -> str:
    """Impronta del percorso nell'indice delle copie: mai il nome, che puo' contenere quello del paziente."""
    import hashlib
    return hashlib.sha256(str(f.relative_to(base)).encode()).hexdigest()[:20]


def firma(f: Path) -> list:
    st = f.stat()
    return [st.st_mtime_ns, st.st_size]


def impronta_impostazioni() -> str:
    """L'indice decade se cambiano le impostazioni. «nomi», «ok»: le copie fatte prima dei nomi neutri o
    dell'approvazione vengono rifatte."""
    import hashlib
    import clin_settings
    return hashlib.sha256(json.dumps({**clin_settings.load(), "nomi": "neutri", "ok": 1}, sort_keys=True,
                                     default=str).encode()).hexdigest()[:16]


def leggi_indice(out_dir: Path) -> tuple:
    """(copie fatte, documenti non riusciti), se l'indice vale ancora: chiave -> firma, e per le copie il loro nome."""
    try:
        saved = json.loads((out_dir / INDEX_NAME).read_text(encoding="utf-8"))
        return (saved["file"], saved.get("errori", {})) if saved["impostazioni"] == impronta_impostazioni() else ({}, {})
    except (OSError, ValueError, KeyError, TypeError):
        return {}, {}


def tool_crea_copie_anonime(args: Dict[str, Any], uscita: Optional[Path] = None, parole: Optional[Dict[str, List[str]]] = None,
                            secondi: float = ATTESA_MCP, solo: Optional[Set[Path]] = None) -> str:
    """Copie pseudonimizzate di un file o di una cartella: nascono nella zona d'attesa e arrivano in
    Clin_anonimizzati solo con l'ok di una persona. `parole`: dati sfuggiti, da coprire rifacendo quel documento.
    `solo`: i documenti da lavorare in questo giro (clin_cartelle), gli altri restano come sono."""
    import hashlib
    import clin_approva
    from anonymize_engine import BatchResult, process_batch_files
    from clin_text import _is_forbidden_path
    from tabular_engine import TableSettings

    roots = allowed_roots()
    target = Path(str(args.get("percorso", ""))).expanduser().resolve()
    if _is_forbidden_path(target):
        raise ValueError("Accesso negato: il percorso appartiene ai dati riservati o ai risultati di Clin.")
    if target.is_dir():
        if not any(target.is_relative_to(r.expanduser().resolve()) for r in roots):
            raise ValueError("La cartella e' fuori da quelle autorizzate per Clin.")
        base, groups = target, _documents(target)
    else:
        base, groups = target.parent, {target.parent: [check_path(target, roots)]}
    out_dir = base / "Clin_anonimizzati"
    if uscita is not None:   # solo da riga di comando (server): l'agente via MCP non sceglie dove scrivere
        out_dir = Path(uscita).expanduser().resolve()
        if not any(out_dir.is_relative_to(r.expanduser().resolve()) for r in roots):
            raise ValueError("La cartella delle copie e' fuori da quelle autorizzate per Clin.")
    if solo is not None:
        groups = {d: [f for f in files if f in solo] for d, files in groups.items()}
    total = sum(len(f) for f in groups.values())
    from tabular_engine import _PseudonymBook
    level = DEFAULT_LEVEL
    # stesso paziente, stesso pseudonimo in tutti i file e in tutte le sessioni
    import clin_settings
    book_path = clin_settings.book_path()
    book = _PseudonymBook.load(book_path)
    import clin_text
    clin_text.use_book(book)   # testi e fogli: un solo codice per paziente
    # note e recapiti nei fogli: segnaposto ripristinabili, nella stessa tabella dei testi
    import clin
    from clin_text import _Registry
    registry = _Registry.from_mapping(clin.load_mapping())

    # Indice delle copie gia' fatte: un documento non modificato non viene rielaborato
    settings_fp = impronta_impostazioni()
    index_path = out_dir / INDEX_NAME
    stage = clin_approva.deposito(out_dir)

    def togli(rel: str) -> None:
        for d in (out_dir, stage):
            (d / rel).unlink(missing_ok=True)

    def fatta(rel: str) -> bool:   # gia' approvata, oppure in attesa di una persona
        return (out_dir / rel).is_file() or (stage / rel).is_file()
    try:
        saved = json.loads(index_path.read_text(encoding="utf-8"))
        index = saved["file"] if saved.get("impostazioni") == settings_fp else {}
        if not index:   # impostazioni cambiate: via le copie vecchie, che possono avere altri nomi
            for e in saved.get("file", {}).values():
                old_copy = out_dir / e[2]
                if old_copy.resolve().is_relative_to(out_dir.resolve()) and old_copy.is_file():
                    old_copy.unlink()
                    (stage / e[2]).unlink(missing_ok=True)
            for d in sorted((d for d in out_dir.rglob("*") if d.is_dir()), key=lambda d: -len(d.parts)):
                if not any(d.iterdir()):
                    d.rmdir()
    except (OSError, ValueError, KeyError, AttributeError, TypeError, IndexError):
        index = {}
    errori = leggi_indice(out_dir)[1]
    key, sig = (lambda f: chiave(f, base)), firma

    # file in formati protetti che Clin non anonimizza direttamente: i dataset statistici vengono
    # convertiti, gli altri restano chiusi e l'agente lo riferisce all'utente
    closed_files: List[Path] = []
    if target.is_dir():
        from clin_guard import PROTECTED
        for dirpath, dirs, names in os.walk(target):
            dirs[:] = [d for d in dirs if not d.startswith(".") and d not in SKIP_DIRS]
            for n in sorted(names):
                f = Path(dirpath) / n
                if (f.suffix.lower() in PROTECTED | STAT_EXT and f.suffix.lower() not in SUPPORTED_SUFFIXES
                        and not n.startswith((".", "~$")) and not f.is_symlink()
                        and not _is_forbidden_path(f) and not clin_settings.is_excluded(f)):
                    closed_files.append(f)
    stat_files = [f for f in closed_files if f.suffix.lower() in STAT_EXT and (solo is None or f in solo)]
    total += len(stat_files)
    if not total and not closed_files:
        return ("Nessun documento supportato (PDF, Word, PowerPoint, email, TXT, JPG, PNG, TIFF, CSV, TSV, Excel, SPSS, Stata, SAS) "
                "nel percorso indicato.")
    shift = clin_settings.date_shift()
    import anonymize_engine
    anonymize_engine.DATE_SHIFT = shift   # anche in PDF, Word, PowerPoint e testi le date restano date
    batch, reused = BatchResult(), 0
    nuove: Dict[str, str] = {}

    # Nomi neutri per tutte le copie: «Rossi Mario/cartella_clinica.pdf» diventa «CART-0001/FILE-0001».
    # Nessun riconoscimento: ogni file e ogni cartella ha il suo codice, stabile tra le sessioni, e la
    # tabella locale sa da quale originale viene (nei risultati FILE-0001 torna il nome vero).
    def name_for(f: Path) -> str:
        return book.get("", 0, "FILE", str(f.relative_to(base)))

    def out_folder(folder: Path) -> Path:
        rel = folder.relative_to(base).parts
        return stage.joinpath(*[book.get("", 0, "CART", str(Path(*rel[:i + 1]))) for i in range(len(rel))])
    for folder, files in groups.items():
        todo = []
        for f in files:
            e = index.get(key(f))
            if e and e[:2] == sig(f) and fatta(e[2]) and not (parole or {}).get(str(f)):
                reused += 1
            else:
                if e:  # documento modificato: la copia vecchia va tolta, altrimenti resterebbe accanto alla nuova
                    togli(e[2])
                todo.append(f)
        if not todo:
            continue
        done = BatchResult()
        firme = {f: sig(f) for f in todo}    # prima di leggere: se il documento cambia nel frattempo, la copia e' da rifare
        # i fogli prima dei documenti: un paziente del registro citato in una lettera senza etichetta ha gia' il
        # suo PAZ; nei PDF ogni dato coperto porta il codice (etichette come «Paziente:» lasciate visibili)
        from tabular_engine import is_table_file
        todo.sort(key=lambda f: not is_table_file(f))
        anonymize_engine.LABEL_REGISTRY = registry
        extra = [p for f in todo for p in (parole or {}).get(str(f), [])]
        try:
            process_batch_files(todo, out_folder(folder), sensitivity_level=level, batch_result=done,
                                keep_labels=True, name_for=name_for, explicit_targets=extra or None,
                                table_settings=TableSettings(level=level, pseudonyms=book, keep_labels=True, explicit=extra,
                                                             registry=registry, date_shift=shift))
        finally:
            anonymize_engine.LABEL_REGISTRY = None
        for r in done.results:
            if r.ok and r.output_path:
                rel = Path(r.output_path).relative_to(stage).as_posix()
                index[key(r.input_path)] = firme[r.input_path] + [rel]
                errori.pop(key(r.input_path), None)
                nuove[rel] = str(r.input_path)
            elif r.error:
                errori[key(r.input_path)] = firme[r.input_path]
        batch.results.extend(done.results)
    missing_lib = False
    for f in stat_files:
        e = index.get(key(f))
        if e and e[:2] == sig(f) and fatta(e[2]):
            reused += 1
            closed_files.remove(f)
            continue
        if e:
            togli(e[2])
        import tempfile
        errori[key(f)] = prima = sig(f)      # finche' non riesce
        with tempfile.TemporaryDirectory(prefix="clin-") as tmp:  # 0700: il CSV in chiaro vive solo qui
            csv_path = Path(tmp) / (f.stem + ".csv")
            try:
                _stat_to_csv(f, csv_path)
            except ImportError:
                missing_lib = True
                total -= 1
                continue
            except Exception as exc:
                from anonymize_engine import FileResult
                batch.results.append(FileResult(input_path=f, error=f"{type(exc).__name__}: {exc}"))
                continue
            done = BatchResult()
            process_batch_files([csv_path], out_folder(f.parent), sensitivity_level=level,
                                name_for=lambda _c, f=f: name_for(f),
                                batch_result=done,
                                table_settings=TableSettings(level=level, pseudonyms=book, keep_labels=True,
                                                             registry=registry, date_shift=shift))
        for r in done.results:
            if r.ok and r.output_path:
                rel = Path(r.output_path).relative_to(stage).as_posix()
                index[key(f)] = prima + [rel]
                errori.pop(key(f), None)
                nuove[rel] = str(f)
                closed_files.remove(f)
        batch.results.extend(done.results)
    book.save(book_path)
    clin.save_mapping(registry.mapping)
    out_dir.mkdir(parents=True, exist_ok=True)
    index_path.write_text(json.dumps({"impostazioni": settings_fp, "file": index, "errori": errori}), encoding="utf-8")

    clin_approva.segna(stage, nuove, percorso=str(base), uso={p.relative_to(stage).as_posix(): u for p, u in clin_approva.uso_di(batch.results).items()})
    clin_approva.conta_errori(batch.results)
    if any(v["stato"] == "attesa" for v in clin_approva.voci(stage)) and secondi and clin_approva.apri():
        clin_approva.attendi(stage, secondi)
    stati = [v["stato"] for v in clin_approva.voci(stage)]
    in_attesa, trattenute = stati.count("attesa"), stati.count("trattenuto")

    lines = [f"Copie pseudonimizzate: {batch.processed + reused} su {total}"
             + (f" ({reused} gia' aggiornate, non rielaborate)." if reused else "."),
             f"Cartella delle copie approvate: {out_dir}"]
    if in_attesa:
        lines.append(f"IN ATTESA: {in_attesa} copie non ancora approvate da una persona; nella cartella non ci sono. " + clin_approva.CHIEDI)
    if trattenute:
        lines.append(f"Trattenute: {trattenute} copie che una persona ha deciso di non mandare all'IA. Non chiederle di nuovo.")
    if batch.failed:
        lines.append(f"Non elaborati: {len(batch.failed)} (formato o protezione).")
    if batch.warnings:
        lines.append(f"Avvisi da verificare manualmente: {len(batch.warnings)}.")
    if shift == clin_settings.CALENDAR_SHIFT:
        lines.append("Date (fogli, PDF, Word, PowerPoint, testi): spostate di 400 anni esatti (2023 diventa 2423). Giorno, mese, giorno della "
                     "settimana, stagione, intervalli ed eta' sono quelli veri: ogni analisi e' possibile, anche per "
                     "anno e per stagione. Scrivere date e anni cosi' come risultano (2423): Clin li riporta a quelli "
                     "veri. Con pandas < 3 convertire con .astype('datetime64[s]').")
    elif shift:
        lines.append("Date (fogli, PDF, Word, PowerPoint, testi): spostate tutte dello stesso numero segreto di giorni nel futuro (anni 2100-2260). "
                     "Intervalli, durate ed eta' sono esatti e si possono calcolare. Anno, mese, stagione e giorno della "
                     "settimana NON sono quelli veri: non fare analisi per anno di calendario o per stagione e non "
                     "riportarli come fatti. Se servono, l'utente puo' attivarle dal proprio terminale con "
                     "`clin.py impostazioni date_calendario si` e ripetere /clin. Le date intere scritte nei risultati, "
                     "in cifre o a parole (14/05/2243, 14 maggio 2243), tornano quelle vere.")
    # elenco delle copie (nomi gia' anonimi): l'agente sa subito su che cosa lavorare
    if closed_files:
        closed: Dict[str, int] = {}
        for f in closed_files:
            closed[f.suffix.lower()] = closed.get(f.suffix.lower(), 0) + 1
        lines.append("Formati non pseudonimizzabili, lasciati chiusi: "
                     + ", ".join(f"{n} {e}" for e, n in sorted(closed.items()))
                     + ". Chiedere all'utente di esportarli in PDF, Word, Excel o CSV.")
    if missing_lib:
        lines.append("Per leggere SPSS, Stata e SAS servono pandas e pyreadstat nell'ambiente di Clin: l'utente puo' "
                     f'installarli con  "{sys.executable}" -m pip install pandas pyreadstat  e ripetere /clin.')
    copies = sorted(str(c.relative_to(out_dir)) for c in out_dir.rglob("*") if c.is_file() and c.name != INDEX_NAME)
    if copies:
        lines.append("File approvati su cui lavorare:")
        lines.extend(f"  {c}" for c in copies[:60])
        if len(copies) > 60:
            lines.append(f"  … e altri {len(copies) - 60}")
    return "\n".join(lines)


def copy_of(base: Path, original: Path) -> Optional[Path]:
    """Copia anonima (FILE-0001…) di un documento originale della cartella `base`, dall'indice delle copie."""
    import hashlib
    out_dir = Path(base) / "Clin_anonimizzati"
    try:
        index = json.loads((out_dir / INDEX_NAME).read_text(encoding="utf-8"))["file"]
    except (OSError, ValueError, KeyError):
        return None
    e = index.get(hashlib.sha256(str(Path(original).relative_to(base)).encode()).hexdigest()[:20])
    return out_dir / e[2] if e else None


HANDLERS = {
    "anonimizza_documento": tool_anonimizza_documento,
    "crea_copie_anonime": tool_crea_copie_anonime,
}


def handle(msg: Dict[str, Any]) -> Dict[str, Any] | None:
    method, mid = msg.get("method"), msg.get("id")
    if mid is None:  # notifica: nessuna risposta
        return None
    if method == "initialize":
        client_ver = (msg.get("params") or {}).get("protocolVersion") or PROTOCOL_VERSION
        result = {"protocolVersion": client_ver, "capabilities": {"tools": {}},
                  "serverInfo": SERVER_INFO, "instructions": INSTRUCTIONS}
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": TOOLS}
    elif method == "tools/call":
        params = msg.get("params") or {}
        fn = HANDLERS.get(params.get("name"))
        if fn is None:
            return {"jsonrpc": "2.0", "id": mid,
                    "error": {"code": -32602, "message": f"Strumento sconosciuto: {params.get('name')}"}}
        try:
            import clin_accesso
            clin_accesso.richiedi()
            text, is_error = fn(params.get("arguments") or {}), False
        except ValueError as exc:
            text, is_error = str(exc), True
        except Exception as exc:  # nessun traceback verso l'IA: puo' contenere testo del file
            print(traceback.format_exc(), file=sys.stderr)
            text, is_error = f"Errore interno di Clin ({type(exc).__name__}).", True
        result = {"content": [{"type": "text", "text": text}], "isError": is_error}
    else:
        return {"jsonrpc": "2.0", "id": mid,
                "error": {"code": -32601, "message": f"Metodo non supportato: {method}"}}
    return {"jsonrpc": "2.0", "id": mid, "result": result}


def serve() -> None:
    """Ciclo JSON-RPC su stdin/stdout (un messaggio per riga)."""
    from anonymize_engine import fitz
    # stdout e' riservato al protocollo: i messaggi di MuPDF vanno silenziati
    fitz.TOOLS.mupdf_display_errors(False)
    fitz.TOOLS.mupdf_display_warnings(False)
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue
        replies = [handle(m) for m in msg] if isinstance(msg, list) else [handle(msg)]
        for reply in replies:
            if reply is not None:
                sys.stdout.write(json.dumps(reply, ensure_ascii=False) + "\n")
                sys.stdout.flush()


if __name__ == "__main__":
    serve()
