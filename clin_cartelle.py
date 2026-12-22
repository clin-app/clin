"""
Clin - cartelle abilitate: dal Finder, tasto destro su una cartella, «Abilita Clin su questa cartella».

Una cartella abilitata e' protetta (il segno `.clin-protetto`, che la guardia degli agenti gia' conosce) e in piu' i
documenti che vi arrivano vengono preparati da soli. Le copie seguono la strada di sempre: nascono nella zona d'attesa e
passano in `Clin_anonimizzati/` solo con l'ok di una persona (clin_approva.py). Gli originali non si toccano mai.

Su macOS il lavoro lo fa launchd: ogni 30 secondi parte `clin cartelle aggiorna`, guarda che cosa e' cambiato ed esce.
Il servizio esiste solo finche' c'e' almeno una cartella abilitata. Altrove si lancia a mano lo stesso comando.
"""
from __future__ import annotations

import json
import os
import platform
import plistlib
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Dict, List

ETICHETTA = "io.github.clin-app.cartelle"
OGNI = 30       # secondi tra un controllo e l'altro
FERMO = 10      # un file scritto da meno di 10 secondi puo' essere ancora in copia
LOTTO = 20      # documenti per volta: le prime copie si possono controllare mentre le altre si preparano
BUNDLE = "io.github.clin-app.finder"
FORMATO = "formato che Clin non legge: salvarlo in PDF, Word, Excel o CSV"


# --------------------------------------------------------------------------- elenco
def _file() -> Path:
    import clin_settings
    return clin_settings.DATA_DIR / "cartelle.json"


def _leggi() -> Dict[str, dict]:
    import clin_settings
    try:
        return json.loads(clin_settings.read_private(_file()))
    except (OSError, ValueError, RuntimeError):
        return {}


def _scrivi(voci: Dict[str, dict]) -> None:
    import clin_settings
    clin_settings.write_private(_file(), json.dumps(voci, ensure_ascii=False))


def abilitate() -> List[Path]:
    return [Path(c) for c in _leggi()]


def togli(cartella: Path) -> None:
    """Fuori dall'elenco (anche da `clin disattiva`); senza piu' cartelle il servizio si spegne."""
    voci = _leggi()
    if voci.pop(str(cartella), None) is not None:
        _scrivi(voci)
        if not voci:
            _servizio(False)


def abilita(cartella: Path) -> str:
    import clin
    import clin_guard
    import clin_settings
    from clin_text import _is_forbidden_path
    c = Path(cartella).expanduser().resolve()
    if not c.is_dir():
        raise ValueError("Non è una cartella.")
    casa, dati = Path.home().resolve(), clin_settings.DATA_DIR.expanduser().resolve()
    if c == casa or c in casa.parents or c in dati.parents:
        raise ValueError("Questa cartella è troppo grande: scegliere quella dei documenti.")
    if _is_forbidden_path(c) or clin_guard.is_anonymized(c / "x"):
        raise ValueError("Questa è una cartella di Clin: scegliere quella dei documenti originali.")
    sopra = next((a for a in abilitate() if a in c.parents), None)
    if sopra:
        return f"«{c.name}» è già compresa in «{sopra.name}»."
    try:
        clin.activate(c)
    except OSError as exc:
        raise ValueError(f"Clin non può scrivere in «{c.name}»: la cartella non è abilitata.") from exc
    voci = _leggi()
    for dentro in [v for v in voci if c in Path(v).parents]:      # ora ci pensa la cartella piu' grande
        voci.pop(dentro)
        (Path(dentro) / clin_guard.MARKER).unlink(missing_ok=True)
    voci.setdefault(str(c), {})
    _scrivi(voci)
    if platform.system() != "Darwin":
        return f"«{c.name}» è abilitata. Qui i documenti nuovi non si preparano da soli: eseguire `clin cartelle aggiorna`."
    _servizio(True)
    return f"«{c.name}» è abilitata. Clin prepara i documenti e chiede l'ok prima di darli all'IA."


def disabilita(cartella: Path) -> str:
    import clin_guard
    c = Path(cartella).expanduser().resolve()
    segno = c / clin_guard.MARKER
    if str(c) not in _leggi() and not segno.is_file():
        sopra = clin_guard.protected_root(c)
        if sopra:
            raise ValueError(f"«{c.name}» è compresa in «{sopra.name}»: disabilitare quella.")
        return f"«{c.name}» non era abilitata."
    togli(c)
    segno.unlink(missing_ok=True)
    return f"«{c.name}» non è più abilitata: ora l'IA può leggere gli originali. Le copie già fatte restano."


# --------------------------------------------------------------------------- a che punto e' ogni documento
def esamina(c: Path) -> Dict[str, list]:
    """Ogni documento di una cartella abilitata sta in una sola voce. Cio' che non e' «pronto» non e' coperto."""
    import clin_approva
    import clin_mcp
    from clin_guard import PROTECTED, needs_guard
    from clin_text import SUPPORTED_SUFFIXES, _is_forbidden_path
    r: Dict[str, list] = {"pronti": [], "attesa": [], "trattenuto": [], "da_fare": [], "non_pronti": [], "altri": []}
    out = c / "Clin_anonimizzati"
    copie, errori = clin_mcp.leggi_indice(out)
    dep = clin_approva.deposito(out)
    in_attesa = {v["id"].split("/", 1)[1]: v["stato"] for v in clin_approva.voci(dep)}
    # macOS puo' negare Scrivania o Documenti a un programma: os.walk tacerebbe e la cartella sembrerebbe vuota
    os.listdir(c)
    chiuse = lambda exc: r["non_pronti"].append((Path(exc.filename), "cartella che Clin non può aprire"))  # noqa: E731
    for dove, dirs, nomi in os.walk(c, onerror=chiuse):
        d = Path(dove)
        dirs[:] = sorted(x for x in dirs if not x.startswith(".") and x not in clin_mcp.SKIP_DIRS and not _is_forbidden_path(d / x))
        r["non_pronti"] += [(d / x, "collegamento a un'altra cartella") for x in dirs if (d / x).is_symlink()]
        for f in sorted(d / n for n in nomi if not n.startswith((".", "~$"))):
            try:
                if f.is_symlink():
                    if needs_guard(f):
                        r["non_pronti"].append((f, "collegamento a un altro file"))
                    continue
                k, ora = clin_mcp.chiave(f, c), clin_mcp.firma(f)
                if errori.get(k) == ora:
                    r["non_pronti"].append((f, "Clin non riesce a leggerlo"))
                elif k in copie and copie[k][:2] == ora and (out / copie[k][2]).is_file():
                    r["pronti"].append(f)
                elif k in copie and copie[k][:2] == ora and copie[k][2] in in_attesa:
                    r[in_attesa[copie[k][2]]].append(f)
                elif f.suffix.lower() not in PROTECTED:
                    r["altri"].append(f)
                elif not needs_guard(f):       # prodotto dall'agente, tecnico o escluso dall'utente
                    continue
                elif f.suffix.lower() in SUPPORTED_SUFFIXES | clin_mcp.STAT_EXT:
                    r["da_fare"].append(f)
                else:
                    r["non_pronti"].append((f, FORMATO))
            except FileNotFoundError:          # spostato proprio adesso
                continue
    return r


def _lavora(c: Path) -> Dict[str, list]:
    import clin
    import clin_accesso
    import clin_approva
    from clin_mcp import tool_crea_copie_anonime
    from tabular_engine import is_table_file
    if not c.is_dir():
        raise ValueError("cartella spostata, rinominata o non collegata: abilitarla di nuovo")
    try:
        r = esamina(c)
    except PermissionError as exc:
        raise ValueError("il Mac non permette a Clin di leggerla: Impostazioni di Sistema, Privacy e sicurezza, File e cartelle") from exc
    clin.activate(c)       # se il segno e' stato cancellato a mano, la protezione torna
    # ctime e non mtime: il Finder conserva la data del documento, ma ogni scrittura aggiorna ctime
    fermi = [f for f in r["da_fare"] if time.time() - f.stat().st_ctime >= FERMO]
    fermi.sort(key=lambda f: not is_table_file(f))      # prima i fogli: un paziente del registro ha gia' il suo codice
    for i in range(0, len(fermi), LOTTO):
        if c not in abilitate():       # disabilitata mentre si lavorava
            break
        clin_accesso.richiedi()
        tool_crea_copie_anonime({"percorso": str(c)}, secondi=0, solo=set(fermi[i:i + LOTTO]))
        r = esamina(c)
        if r["attesa"]:
            clin_approva.apri()
    return r


def aggiorna() -> int:
    """Un giro su tutte le cartelle abilitate. Avvisa la persona solo quando c'e' qualcosa di nuovo che non va."""
    import clin
    prima_env = os.environ.get("CLIN_CARTELLE")
    for c in abilitate():
        errore, fuori = "", 0
        # l'ha scelta la persona, anche se sta su un altro disco: il limite alla cartella home vale per gli agenti
        os.environ["CLIN_CARTELLE"] = str(c)
        try:
            fuori = len(_lavora(c)["non_pronti"])
        except (ValueError, OSError) as exc:
            errore = str(exc) if isinstance(exc, ValueError) else type(exc).__name__
        except Exception as exc:      # una cartella che non va non ferma le altre
            errore = f"errore interno ({type(exc).__name__})"
        finally:
            os.environ.pop("CLIN_CARTELLE", None)
            if prima_env is not None:
                os.environ["CLIN_CARTELLE"] = prima_env
        voci = _leggi()
        if str(c) not in voci:
            continue
        prima = voci[str(c)]
        if prima != {"errore": errore, "non_pronti": fuori}:
            voci[str(c)] = {"errore": errore, "non_pronti": fuori}
            _scrivi(voci)
        if errore and errore != prima.get("errore"):
            clin.notify(f"«{c.name}»: documenti nuovi non pronti. {errore}")
        elif fuori > prima.get("non_pronti", 0):
            clin.notify(f"«{c.name}»: {fuori} non pronti, l'IA non li riceve da Clin. Tasto destro, «Cartelle abilitate in Clin».")
    return 0


def riepilogo(nomi: bool = False) -> str:
    """Le cartelle abilitate e a che punto sono. `nomi`: anche i nomi dei documenti non pronti, solo per la persona."""
    righe = []
    for c, voce in ((Path(k), v) for k, v in _leggi().items()):
        righe.append(f"{c.name}  ({c.parent})")
        try:
            r = esamina(c)
        except OSError:
            r = None
        if voce.get("errore") or r is None:
            righe.append(f"   Ferma: {voce.get('errore') or 'non si riesce ad aprirla'}")
        if r is None:
            continue
        conti = [f"{len(r[k])} {t}" for k, t in (("pronti", "pronti"), ("attesa", "aspettano l'ok"), ("da_fare", "in preparazione"),
                                                ("trattenuto", "trattenuti"), ("non_pronti", "NON PRONTI")) if r[k]]
        righe.append("   " + (" · ".join(conti) or "nessun documento"))
        if nomi:
            righe += [f"   Non pronto: {f.name} ({perche})" for f, perche in r["non_pronti"][:5]]
        if r["altri"]:
            tipi = ", ".join(sorted({f.suffix.lower() or "senza estensione" for f in r["altri"]})[:5])
            righe.append(f"   {len(r['altri'])} file di altro tipo ({tipi}): Clin non li copre, l'IA li legge così come sono")
    if not righe:
        return "Nessuna cartella abilitata."
    if platform.system() == "Darwin" and not _acceso():
        righe.append("La preparazione automatica è spenta: eseguire `clin cartelle installa`.")
    return "\n".join(righe)


def finestra() -> None:
    """Lo stesso riepilogo in una finestra del Mac, con i nomi: la vede solo la persona, non passa da nessun output."""
    import clin_approva
    attesa = any(v["stato"] == "attesa" for v in clin_approva.voci())
    script = ('on run argv\nactivate\nset r to display dialog (item 1 of argv) with title "Clin" buttons '
              + ('{"Chiudi", "Controlla ora"} default button 2' if attesa else '{"Chiudi"} default button 1')
              + "\nreturn button returned of r\nend run")
    fatto = subprocess.run(["osascript", "-e", script, "--", riepilogo(nomi=True)], capture_output=True, text=True)
    if "Controlla ora" in fatto.stdout:
        clin_approva.apri()


# --------------------------------------------------------------------------- macOS: servizio e menu del Finder
def _programma() -> List[str]:
    """Come richiamare Clin da fuori. Il plugin cambia cartella a ogni aggiornamento: li' vale il suo lanciatore stabile."""
    import clin
    import clin_settings
    dati = clin_settings.DATA_DIR.resolve()
    if Path(sys.prefix).resolve() == dati / "plugin-venv" and (dati / "bin" / "clin").is_file():
        return [str(dati / "bin" / "clin")]
    return [clin.python_path(), str(clin.HERE / "clin.py")]


def _plist() -> Path:
    return Path.home() / "Library" / "LaunchAgents" / f"{ETICHETTA}.plist"


def _launchctl(*a: str) -> bool:
    return subprocess.run(["launchctl", *a], capture_output=True).returncode == 0


def _acceso() -> bool:
    return _launchctl("print", f"gui/{os.getuid()}/{ETICHETTA}")


def _servizio(acceso: bool) -> None:
    if platform.system() != "Darwin":
        return
    lavoro, dominio = _plist(), f"gui/{os.getuid()}"
    if not acceso:
        _launchctl("bootout", f"{dominio}/{ETICHETTA}")
        lavoro.unlink(missing_ok=True)
        return
    voce = {"Label": ETICHETTA, "ProgramArguments": [*_programma(), "cartelle", "aggiorna"], "StartInterval": OGNI, "RunAtLoad": True}
    if os.environ.get("CLIN_DATI"):
        voce["EnvironmentVariables"] = {"CLIN_DATI": os.environ["CLIN_DATI"]}
    dati = plistlib.dumps(voce)
    if _acceso():
        if lavoro.is_file() and lavoro.read_bytes() == dati:
            _launchctl("kickstart", f"{dominio}/{ETICHETTA}")      # gia' acceso: solo un giro subito
            return
        _launchctl("bootout", f"{dominio}/{ETICHETTA}")
    lavoro.parent.mkdir(parents=True, exist_ok=True)
    lavoro.write_bytes(dati)
    for _ in range(10):        # dopo un bootout launchd impiega un momento a liberare il nome
        if _launchctl("bootstrap", dominio, str(lavoro)):
            return
        time.sleep(0.5)
    raise ValueError("La cartella è protetta, ma la preparazione automatica non parte: riprovare con `clin cartelle installa`.")


def _app() -> Path:
    return Path.home() / "Applications" / "Clin nel Finder.app"


def _sistema(*comando: str) -> subprocess.CompletedProcess:
    return subprocess.run(comando, capture_output=True, text=True)


def _menu(presente: bool) -> None:
    """L'estensione del Finder (finder/clin_finder.m): la voce sta nel menu del tasto destro, non nelle Azioni rapide.
    Montata e firmata qui, non scaricata dal browser: macOS non la blocca. L'interruttore lo accende la persona."""
    import clin
    import clin_accesso
    import clin_settings
    app = _app()
    estensione = app / "Contents" / "PlugIns" / "Clin.appex"
    registro = "/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister"
    if app.exists():
        _sistema("/usr/bin/pluginkit", "-r", str(estensione))
        _sistema(registro, "-u", str(app))
        shutil.rmtree(app)
    if not presente:
        return
    elenco = str(_file().expanduser().resolve())
    comune = {"CFBundleDevelopmentRegion": "it", "CFBundleInfoDictionaryVersion": "6.0", "CFBundleExecutable": "Clin",
              "CFBundleShortVersionString": clin_accesso.VERSIONE, "CFBundleVersion": clin_accesso.VERSIONE, "LSMinimumSystemVersion": "11.0", "LSUIElement": True}
    ambiente = {"CLIN_DATI": str(clin_settings.DATA_DIR)} if os.environ.get("CLIN_DATI") else {}
    for pacchetto, voci in (
            (app, {"CFBundleName": "Clin nel Finder", "CFBundleIdentifier": BUNDLE, "CFBundlePackageType": "APPL",
                   "CFBundleIconFile": "clin", "CFBundleURLTypes": [{"CFBundleURLName": BUNDLE, "CFBundleURLSchemes": ["clin-finder"]}],
                   "ClinProgramma": _programma(), "ClinAmbiente": ambiente}),
            (estensione, {"CFBundleName": "Clin", "CFBundleDisplayName": "Clin", "CFBundleIdentifier": f"{BUNDLE}.menu", "CFBundlePackageType": "XPC!",
                          "NSExtension": {"NSExtensionPointIdentifier": "com.apple.FinderSync", "NSExtensionPrincipalClass": "ClinMenu"},
                          "ClinElenco": elenco})):
        (pacchetto / "Contents" / "MacOS").mkdir(parents=True)
        (pacchetto / "Contents" / "Info.plist").write_bytes(plistlib.dumps({**comune, **voci}))
        eseguibile = pacchetto / "Contents" / "MacOS" / "Clin"
        shutil.copyfile(clin.HERE / "assets" / "clin-finder", eseguibile)
        eseguibile.chmod(0o755)
        (pacchetto / "Contents" / "Resources").mkdir()
        shutil.copyfile(clin.HERE / "assets" / "clin.icns", pacchetto / "Contents" / "Resources" / "clin.icns")
    with tempfile.NamedTemporaryFile(suffix=".plist") as permessi:       # l'estensione puo' leggere solo l'elenco delle cartelle
        permessi.write(plistlib.dumps({"com.apple.security.app-sandbox": True,
                                       "com.apple.security.temporary-exception.files.absolute-path.read-only": [elenco]}))
        permessi.flush()
        firme = [_sistema("/usr/bin/codesign", "--force", "--sign", "-", "--entitlements", permessi.name, str(estensione)),
                 _sistema("/usr/bin/codesign", "--force", "--sign", "-", str(app))]
    if any(f.returncode for f in firme):
        shutil.rmtree(app)
        raise ValueError("La voce del Finder non si installa su questo Mac. Resta il comando: clin cartelle abilita CARTELLA.")
    _sistema(registro, "-f", str(app))
    _sistema("/usr/bin/pluginkit", "-a", str(estensione))
    _sistema("/usr/bin/open", str(app), "--args", "installa")          # se l'interruttore e' spento, l'app chiede di accenderlo


def installa() -> str:
    if platform.system() != "Darwin":
        return "La voce nel menu esiste solo nel Finder del Mac. Qui: clin cartelle abilita CARTELLA."
    _menu(True)
    if abilitate():
        _servizio(True)
    return "Finder: tasto destro su una cartella, «Abilita Clin su questa cartella». Se manca, accendere l'interruttore di Clin nella finestra che si apre."


def rimuovi() -> str:
    if platform.system() == "Darwin":
        _menu(False)
        _servizio(False)
    return "Voci del Finder e preparazione automatica tolte. Le cartelle restano protette."
