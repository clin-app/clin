"""
Licenze firmate: chi puo' usare Clin, di quale struttura, fino a quando. Clin le controlla sul computer senza chiedere
nulla al servizio, quindi funziona anche senza rete; si rinnovano da sole una volta al giorno (clin_accesso.py).

Forma: base64url(JSON) "." base64url(firma ECDSA P-256, r e s di 32 byte). Dentro non c'e' nulla di clinico.
"""
from __future__ import annotations

import base64
import datetime as dt
import json

import archivio as ar

GIORNI = 14      # quanto si lavora senza rete; e' anche il ritardo massimo con cui un account tolto smette di funzionare

b64 = lambda b: base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def _privata(db):
    from cryptography.hazmat.primitives import serialization as ser
    from cryptography.hazmat.primitives.asymmetric import ec
    pem = ar.impostazione(db, "chiave_licenze")
    if pem:
        return ser.load_pem_private_key(pem.encode(), None)
    k = ec.generate_private_key(ec.SECP256R1())
    db.execute("INSERT INTO impostazioni VALUES('chiave_licenze',?)",
               (k.private_bytes(ser.Encoding.PEM, ser.PrivateFormat.PKCS8, ser.NoEncryption()).decode(),))
    return k


def pubblica(db) -> str:
    from cryptography.hazmat.primitives import serialization as ser
    return b64(_privata(db).public_key().public_bytes(ser.Encoding.X962, ser.PublicFormat.UncompressedPoint))


def _firma(db, dati: dict) -> str:
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec, utils
    corpo = b64(json.dumps(dati, ensure_ascii=False, separators=(",", ":")).encode())
    r, s = utils.decode_dss_signature(_privata(db).sign(corpo.encode(), ec.ECDSA(hashes.SHA256())))
    return f"{corpo}.{b64(r.to_bytes(32, 'big') + s.to_bytes(32, 'big'))}"


def persona(db, u: dict) -> str:
    """Licenza di un account: 14 giorni, mai oltre la fine dell'abbonamento. Errore 402 se l'abbonamento non e' attivo."""
    fino, nome = (dt.date.fromisoformat(ar.oggi()) + dt.timedelta(days=GIORNI)).isoformat(), "Clin"
    if u["struttura"]:
        s = ar.licenza(db, u)
        fino, nome = min(fino, s["scadenza"]), s["nome"]
    return _firma(db, {"tipo": "persona", "nome": u["nome"], "email": u["email"], "struttura": nome, "dal": ar.oggi(), "fino": fino,
                       **({"avviso": a} if (a := ar.impostazione(db, "avviso")) else {})})      # la licenza si rinnova ogni giorno: arriva a tutti


def server(db, struttura: dict) -> str:
    """Licenza per un computer senza persone davanti (agenti, container, reti chiuse): vale fino alla fine dell'abbonamento."""
    return _firma(db, {"tipo": "server", "nome": "Server", "struttura": struttura["nome"], "dal": ar.oggi(), "fino": struttura["scadenza"]})
