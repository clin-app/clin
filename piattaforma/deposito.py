"""
MongoDB come archivio durevole della piattaforma (CLIN_MONGO), per i servizi senza un disco proprio.

Le domande restano in SQLite (archivio.py): all'avvio si carica tutto da MongoDB in un file temporaneo, e ogni modifica
va su MongoDB, in un'unica transazione, prima di essere confermata qui. Se MongoDB non risponde la modifica non avviene.
shortcut: un solo servizio alla volta e tutti i dati in memoria locale; oltre qualche milione di conteggi serve una base dati interrogata direttamente.
"""
from __future__ import annotations

import os
import secrets
import tempfile
from pathlib import Path

# nell'ordine in cui si caricano: prima le tabelle citate dalle altre
TABELLE = ("strutture", "reparti", "utenti", "inviti", "sessioni", "eventi", "chiamate", "registro", "collegamenti", "profili", "impostazioni")


class Superato(RuntimeError):
    """Un altro servizio ha preso il posto di questo: non deve piu' scrivere."""


class Deposito:
    def __init__(self, indirizzo: str):
        from pymongo import MongoClient
        self.cliente = MongoClient(indirizzo, appname="clin", serverSelectionTimeoutMS=15000)
        self.base = self.cliente.get_default_database("clin")
        self.epoca = secrets.token_hex(8)

    def carica(self, db) -> None:
        # prima si prende il posto, poi si legge: cio' che scriveva il servizio precedente e' gia' dentro, o viene rifiutato
        self.base.guardia.update_one({"_id": 1}, {"$set": {"epoca": self.epoca}}, upsert=True)
        with db:
            for t in TABELLE:
                for d in self.base[t].find():
                    campi = [k for k in d if k != "_id"]
                    db.execute(f"INSERT INTO {t}(rowid,{','.join(campi)}) VALUES({','.join('?' * (len(campi) + 1))})", (d["_id"], *(d[k] for k in campi)))
            db.execute("CREATE TABLE cambiati(tabella TEXT NOT NULL, riga INTEGER NOT NULL)")
            for t in TABELLE:
                for evento, quale in (("INSERT", "NEW"), ("UPDATE", "NEW"), ("DELETE", "OLD")):
                    db.execute(f"CREATE TRIGGER cambia_{t}_{evento} AFTER {evento} ON {t} BEGIN INSERT INTO cambiati VALUES('{t}',{quale}.rowid); END")

    def salva(self, db) -> None:
        """Porta su MongoDB le righe cambiate dalla transazione aperta. Chi chiama conferma SQLite subito dopo."""
        righe = db.execute("SELECT DISTINCT tabella, riga FROM cambiati").fetchall()
        if not righe:
            return
        from pymongo import DeleteOne, ReplaceOne
        mosse: dict = {}
        for t, i in righe:
            r = db.execute(f"SELECT rowid AS _id, * FROM {t} WHERE rowid=?", (i,)).fetchone()
            mosse.setdefault(t, []).append(ReplaceOne({"_id": i}, dict(r), upsert=True) if r else DeleteOne({"_id": i}))

        def tutte(s):
            if not self.base.guardia.update_one({"_id": 1, "epoca": self.epoca}, {"$inc": {"n": 1}}, session=s).matched_count:
                raise Superato("archivio preso da un altro servizio")
            for t, m in mosse.items():
                self.base[t].bulk_write(m, ordered=False, session=s)
        with self.cliente.start_session() as s:
            s.with_transaction(tutte)
        db.execute("DELETE FROM cambiati")


def apri(indirizzo: str) -> Deposito:
    """Collega MongoDB e prepara il file locale, nuovo a ogni avvio."""
    import archivio as ar
    percorso = Path(tempfile.mkdtemp(prefix="clin-")) / "piattaforma.db"
    os.environ["CLIN_ARCHIVIO"] = str(percorso)
    ar.prepara(percorso)
    d, db = Deposito(indirizzo), ar.apri(percorso)
    try:
        d.carica(db)
    finally:
        db.close()
    return d
