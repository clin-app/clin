"""
Cruscotto con dati inventati, per provarlo: python3 piattaforma/demo.py [porta]
Account: admin@clin.test, gestore@clin.test e ricerca@clin.test, password in DEMO qui sotto (valgono solo per questo archivio temporaneo).
"""
import datetime as dt
import json
import os
import random
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import archivio as ar  # noqa: E402

DEMO = "dimostrazione-clin"
OSPEDALI = [("Ospedale San Giorgio (demo)", "ospedale", "Ospedale", 120, 240000, 300, ["Cardiologia", "Medicina interna", "Chirurgia generale", "Pediatria", "Ortopedia", "Neurologia", "Radiologia", "Genetica medica"]),
            ("Istituto Santa Chiara (demo)", "ospedale", "Ospedale", 60, 130000, 24, ["Oncologia", "Ematologia", "Radioterapia", "Cure palliative"]),
            ("Poliambulatorio Le Querce (demo)", "ambulatorio", "Studio", 15, 29000, 160, ["Medicina generale", "Dermatologia"]),
            ("Dott.ssa E. Fontana (demo)", "singolo", "Medico", 1, 2900, 5, [])]


def riempi(percorso: Path, giorni: int = 200) -> None:
    ar.prepara(percorso)
    caso, g0, db = random.Random(7), dt.date.fromisoformat(ar.oggi()), ar.apri(percorso)
    with db:
        db.execute("INSERT INTO impostazioni VALUES('prezzi',?)", (json.dumps({"gemini-3.8-flash": [0.4, 2.8]}),))      # inventati
        tutti = []
        for nome, tipo, piano, posti, canone, resto, reparti in OSPEDALI:
            s = db.execute("INSERT INTO strutture(nome,tipo,piano,stato,posti,canone,scadenza,limite_giorno,creata) VALUES(?,?,?,'attiva',?,?,?,500,?)",
                           (nome, tipo, piano, posti, canone, (g0 + dt.timedelta(days=resto)).isoformat(), ar.adesso() - giorni * 86400)).lastrowid
            ids = [db.execute("INSERT INTO reparti(struttura,nome) VALUES(?,?)", (s, r)).lastrowid for r in reparti] or [None]
            for n in range(int(posti * 0.8) or 1):
                i = 0 if len(ids) == 1 else min(int(caso.expovariate(0.45)), len(ids) - 1)
                stato = caso.choices(["attivo", "invitato", "sospeso"], [88, 9, 3])[0] if posti > 1 else "attivo"
                u = ar.crea_utente(db, f"medico{s}.{n}@clin.test", f"Medico {s}-{n:03d}", "utente", s, ids[i])
                db.execute("UPDATE utenti SET stato=?, visto=? WHERE id=?", (stato, ar.adesso() - caso.randrange(20 * 86400) if stato == "attivo" else None, u))
                if stato == "attivo": tutti.append((u, s, ids[i], caso.randrange(int(giorni * 0.9)), caso.lognormvariate(-0.6, 0.8), caso.random()))
        ev, ch = [], []
        for d in range(giorni):
            g = g0 - dt.timedelta(days=giorni - 1 - d)
            for u, s, r, inizio, peso, gusto in tutti:
                if d < inizio or caso.random() > 0.5 * (0.3 if g.weekday() > 4 else 1): continue
                for _ in range(min(12, int(caso.expovariate(1 / (peso * 2.2))))):
                    ora = min(23, max(6, int(caso.gauss(11.5 if caso.random() < .65 else 16, 1.8))))
                    q = int(dt.datetime(g.year, g.month, g.day, ora, caso.randrange(60), tzinfo=ar.ROMA).timestamp())
                    if q > ar.adesso(): continue
                    barra = caso.random() < min(0.7, d / giorni)
                    fun = caso.choices(["scrittura", "modifica"], [75, 25])[0] if barra else "copertura"
                    sis = caso.choices(["gemini_ue", "claude", "ospedale"], [78, 14, 8])[0] if barra else caso.choices(["chatgpt", "claude", "gemini", "copilot", "mistral"], [40, 34, 12, 9, 5])[0] if gusto < .8 else "copilot"
                    cop, es = int(caso.expovariate(1 / 14)) + 2, caso.choices(["ok", "annullato", "errore"], [95, 3.5, 1.5])[0]
                    ev.append((q, g.isoformat(), ora, s, r, u, fun, "barra" if barra else "chat",
                               "pagina" if barra else caso.choices(["testo", "PDF", "foto", "Word", "Excel"], [45, 30, 8, 12, 5])[0], sis, caso.choices(["it", "en", "de"], [92, 5, 3])[0],
                               "2.6.0" if d > giorni * .6 else "2.5.1", es, caso.choices([1, 2, 3], [75, 18, 7])[0], cop, caso.choices([0, 1, 2], [90, 8, 2])[0], caso.choices([0, 1, 2], [86, 11, 3])[0], int(barra and caso.random() < .12), caso.randrange(2500, 16000)))
                    if sis == "gemini_ue":
                        a, b = caso.randrange(1500, 9000), caso.randrange(400, 1600)
                        ch.append((q, g.isoformat(), ora, s, r, u, "gemini-3.8-flash", "ok" if caso.random() > .012 else "errore", a, b, int(caso.lognormvariate(8.7, .4)), (a * .4 + b * 2.8) / 1e6))
        db.executemany(f"INSERT INTO eventi(quando,giorno,ora,struttura,reparto,utente,funzione,canale,formato,sistema,lingua,versione,esito,documenti,coperti,aggiunti,scoperti,allarmi,durata) VALUES({','.join('?' * 19)})", ev)
        db.executemany(f"INSERT INTO chiamate(quando,giorno,ora,struttura,reparto,utente,modello,esito,gettoni_in,gettoni_out,durata,costo) VALUES({','.join('?' * 12)})", ch)
        # qualcosa da vedere negli avvisi: un reparto fermo e una struttura senza posti liberi
        fermo = db.execute("SELECT id FROM reparti WHERE nome='Pediatria'").fetchone()[0]
        for t in ("eventi", "chiamate"): db.execute(f"DELETE FROM {t} WHERE reparto=? AND giorno>?", (fermo, (g0 - dt.timedelta(days=41)).isoformat()))
        db.execute("UPDATE strutture SET posti=(SELECT COUNT(*) FROM utenti WHERE struttura=strutture.id AND stato!='sospeso') WHERE tipo='ambulatorio'")
        # personalizzazione: una struttura pronta, una a meta', una da cominciare
        for s, v in ((1, (2214, 3, 6, 30, 24, 881, 978, 1)), (2, (861, 2, 0, 30, 7, 0, 0, 0))):
            ar.salva_profilo(db, ar.nuovo_collegamento(db, s), dict(zip(ar.PROFILO, v)))
        for email, nome, ruolo, s, permessi in (("admin@clin.test", "Amministrazione Clin", "admin", None, []),
                ("gestore@clin.test", "Gestore San Giorgio", "gestore", 1, ["utilizzo", "reparti", "sistemi", "qualita", "utenti", "gestione", "abbonamento", "esporta"]),
                ("ricerca@clin.test", "Analista Clin", "gestore", None, ["utilizzo", "sistemi"])):
            i = ar.crea_utente(db, email, nome, ruolo, s, None, permessi)
            db.execute("UPDATE utenti SET password=?, stato='attivo' WHERE id=?", (ar.cifra(DEMO), i))
        ar.scrivi_registro(db, None, "archivio dimostrativo creato")
    db.close()


if __name__ == "__main__":
    import server
    porta = int(sys.argv[1]) if len(sys.argv) > 1 else 8793
    os.environ.update(CLIN_ARCHIVIO=str(Path(tempfile.mkdtemp(prefix="clin-demo-")) / "demo.db"), CLIN_DIMOSTRAZIONE="1", CLIN_INDIRIZZO=f"http://localhost:{porta}")
    riempi(server.ARCHIVIO())
    print(f"Cruscotto con dati inventati: http://localhost:{porta}", flush=True)
    server.avvia(porta, "127.0.0.1")
