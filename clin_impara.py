"""
Clin - imparare dalle correzioni, solo su questo computer e solo se acceso nella sezione «Ospedale».

Quando una persona copre a mano un dato sfuggito, Clin ne ricava tre cose:
  * l'etichetta del modulo che lo precede («Rif. int.: …»): vista con lo stesso tipo di dato in CAMPI documenti,
    diventa da sola un campo del profilo, e da allora cio' che la segue e' coperto;
  * la parola stessa: coperta in PAROLE documenti diversi e' probabilmente qualcuno del personale o una sede, e
    viene proposta. Decide una persona;
  * il documento, messo da parte (al massimo MASSIMO, per GIORNI giorni): quando ce ne sono abbastanza si
    controllano e CLINER si adatta di nuovo, con la misura di sempre (clin_ospedale.adatta).

Da sola la regola puo' solo coprire di piu'. A lasciare scoperto qualcosa non impara mai.
Etichette e parole non ancora confermate sono tenute come impronte con chiave, non in chiaro.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

import clin_ospedale as osp

CAMPI, PAROLE, MASSIMO, GIORNI = 2, 3, osp.MAX_ESEMPI, 90
NOTE, CORRETTI = "impara.json", "corretti.json"


def _leggi(nome: str, vuoto):
    import clin_settings
    try:
        return json.loads(clin_settings.read_private(osp._file(nome)))
    except FileNotFoundError:
        return vuoto


def _scrivi(nome: str, valore) -> None:
    import clin_settings
    clin_settings.write_private(osp._file(nome), json.dumps(valore, ensure_ascii=False))


def stato() -> Dict[str, Any]:
    return _leggi(NOTE, {"attivo": False, "chiave": secrets.token_hex(16), "segni": {}, "fatti": [], "proposte": [], "imparati": 0})


def accendi(si: bool) -> None:
    """Spento, cancella anche i documenti messi da parte: cio' che e' gia' nel profilo resta."""
    _scrivi(NOTE, {**stato(), "attivo": bool(si)})
    if not si:
        osp._file(CORRETTI).unlink(missing_ok=True)


def corretti() -> List[dict]:
    tutti = _leggi(CORRETTI, [])
    validi = [c for c in tutti if c["quando"] > time.time() - GIORNI * 86400]
    if len(validi) < len(tutti):            # scaduti: via dal disco, non solo dalla vista
        _scrivi(CORRETTI, validi)
    return validi


def _tipo(valore: str) -> Optional[str]:
    """Il tipo di campo, quando si capisce dalla forma. Una data no: puo' essere quella di un esame."""
    import clin_llm
    if "@" in valore:
        return "Email"
    if re.fullmatch(r"\d{1,4}[./\- ]\d{1,2}[./\- ]\d{2,4}", valore):
        return None
    if re.fullmatch(r"(?:\+|00)?\d[\d \-./()]{7,18}", valore) and valore[0] in "+03":
        return "Telefono"
    if osp._VALORE["codice"].fullmatch(valore):
        return "Numero di cartella o codice interno"
    return "Persona" if not re.search(r"\d", valore) and clin_llm.plausible_person(clin_llm.case_normalized(valore)) else None


def _dove(testo: str, parola: str) -> List[tuple]:
    rx = r"(?<!\w)" + r"\s+".join(re.escape(p) for p in parola.split()) + r"(?!\w)"
    return [m.span() for m in re.finditer(rx, testo, re.I)]


def registra(testo: str, parola: str, documento: str) -> None:
    """Una persona ha coperto `parola`, sfuggita nel `testo` di `documento` (il percorso, se e' un file)."""
    s = stato()
    parola = " ".join(parola.split())
    if not s["attivo"] or len(parola) < 2:
        return
    impronta = lambda x: hmac.new(bytes.fromhex(s["chiave"]), x.encode(), hashlib.sha256).hexdigest()[:24]  # noqa: E731
    doc = impronta(documento)

    def visto(segno: str, soglia: int) -> bool:
        """Vero una volta sola: quando il segno arriva al numero di documenti diversi richiesto."""
        if segno in s["fatti"]:
            return False
        s["segni"][segno] = sorted({*s["segni"].get(segno, []), doc})
        if len(s["segni"][segno]) < soglia:
            return False
        del s["segni"][segno]
        s["fatti"].append(segno)            # chi poi toglie il campo o ignora la proposta non se li ritrova
        return True

    tipo = _tipo(parola)
    for etichetta in {e for a, _ in _dove(testo, parola) if (e := osp.etichetta_prima(testo, a))} if tipo else ():
        if osp._piatto(etichetta) not in {osp._piatto(c[0]) for c in osp.leggi()["campi"]} and visto(impronta(f"campo {osp._piatto(etichetta)} {tipo}"), CAMPI):
            osp.aggiungi_campo(etichetta, tipo)
            s["imparati"] += 1
    if not re.search(r"\d|@", parola) and len(parola) >= 4 and not osp.trova(parola) and visto(impronta(f"parola {osp._piatto(parola)}"), PAROLE):
        s["proposte"].append(parola)
    _scrivi(NOTE, s)
    try:
        intero = osp.testo_di(Path(documento)) if Path(documento).is_file() else ""
    except Exception:                       # illeggibile o spostato: il resto e' gia' imparato
        return
    if len(intero) >= 80 and _dove(intero, parola):
        tutti = corretti()
        c = next((c for c in tutti if c["id"] == doc), None)
        if not c:
            c = {"id": doc, "nome": Path(documento).name, "parole": []}
            tutti.append(c)
        c.update(testo=intero[:20000], quando=time.time(), parole=sorted({*c["parole"], parola}))
        _scrivi(CORRETTI, tutti[-MASSIMO:])


def rispondi(parola: str, come: Optional[str]) -> None:
    """La risposta a una proposta: "personale", "sede", oppure None per ignorarla (non viene riproposta)."""
    if come == "personale":
        osp.aggiungi_persone(osp.leggi_testo_elenco(parola)["persone"] or [[parola, "", ""]])
    elif come == "sede":
        osp.aggiungi_sede(parola)
    s = stato()
    _scrivi(NOTE, {**s, "proposte": [p for p in s["proposte"] if p != parola]})


def pronto() -> bool:
    return len(corretti()) >= osp.MIN_VERIFICATI


def prepara(avanza=lambda fase, quota: None, annullato=lambda: False) -> int:
    """I documenti corretti diventano cartelle di esempio, con i dati gia' segnati: resta da controllarle e avviare."""
    tutti, nuovi = corretti(), []
    for i, c in enumerate(tutti):
        if annullato():
            raise InterruptedError
        avanza("legge", i / len(tutti))
        a_mano = [[a, b, _tipo(p) or "Persona"] for p in c["parole"] for a, b in _dove(c["testo"], p)]
        dati = [d for d in osp.proposta(c["testo"]) if not any(d[0] < b and a < d[1] for a, b, _ in a_mano)]
        nuovi.append({"nome": c["nome"], "testo": c["testo"], "dati": sorted(dati + a_mano), "verificato": False})
    osp.salva_esempi((osp.esempi() + nuovi)[-osp.MAX_ESEMPI:])
    osp._file(CORRETTI).unlink(missing_ok=True)
    return len(nuovi)
