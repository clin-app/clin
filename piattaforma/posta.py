"""
Email di invito, con il server di posta scelto da chi gestisce il servizio (CLIN_SMTP, CLIN_MITTENTE). Facoltativa: senza,
chi gestisce la struttura scarica i collegamenti e li manda dalla propria posta.
"""
from __future__ import annotations

import os
import smtplib
import ssl
from email.message import EmailMessage
from typing import List, Tuple
from urllib.parse import unquote, urlsplit

attiva = lambda: bool(os.environ.get("CLIN_SMTP") and os.environ.get("CLIN_MITTENTE"))

TESTO = """Buongiorno{nome},

{perche}

{link}

Il collegamento vale {durata} e si usa una volta sola. Serve a scegliere la propria password, che nessun altro conosce.
Poi si fa l'accesso a Clin con questa email e la password scelta, nel browser o nell'app.

Se non è stata una sua richiesta può ignorare questo messaggio.
Informativa sulla privacy: https://clin-app.github.io/clin/privacy.html

Clin
"""


def invito(email: str, nome: str, struttura: str, link: str, ore: int) -> Tuple[str, str, str]:
    durata = f"{ore // 24} giorni" if ore >= 48 else f"{ore} ore"
    return email, "Il suo accesso a Clin", TESTO.format(nome=f" {nome}" if nome and "@" not in nome else "", link=link, durata=durata,
                                                       perche=f"{struttura} le ha dato accesso a Clin, che copre i dati dei pazienti prima che arrivino a un’intelligenza artificiale. Per cominciare:")


def libero(email: str, link: str, ore: int) -> Tuple[str, str, str]:
    """Chi si e' registrato da se', senza una struttura."""
    return email, "Il suo account Clin", TESTO.format(nome="", link=link, durata=f"{ore} ore",
                                                     perche="ha chiesto un account Clin, che copre i dati dei pazienti prima che arrivino a un’intelligenza artificiale. Per scegliere la password:")


def avviso(email: str, testo: str) -> Tuple[str, str, str]:
    return email, "Un avviso da Clin", f"Buongiorno,\n\n{testo}\n\nRiceve questo messaggio perché ha un account Clin.\n\nClin\n"


def manda(messaggi: List[Tuple[str, str, str]]) -> int:
    """Spedisce in un solo collegamento cifrato. Torna quanti messaggi il server ha accettato."""
    u, fatti = urlsplit(os.environ["CLIN_SMTP"]), 0      # smtps://utente:password@server:465 oppure smtp://…:587 (STARTTLS)
    sicuro = ssl.create_default_context()
    with (smtplib.SMTP_SSL(u.hostname, u.port or 465, timeout=30, context=sicuro) if u.scheme == "smtps" else smtplib.SMTP(u.hostname, u.port or 587, timeout=30)) as s:
        if u.scheme != "smtps":
            s.starttls(context=sicuro)
        if u.username:
            s.login(unquote(u.username), unquote(u.password or ""))
        for a, oggetto, testo in messaggi:
            m = EmailMessage()
            m["From"], m["To"], m["Subject"] = os.environ["CLIN_MITTENTE"], a, oggetto
            m.set_content(testo)
            try:
                s.send_message(m); fatti += 1
            except (smtplib.SMTPRecipientsRefused, smtplib.SMTPDataError):
                s.rset()
    return fatti
