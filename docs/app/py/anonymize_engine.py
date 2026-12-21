"""
Clin - Motore di anonimizzazione PDF.

Il motore individua dati sensibili in documenti sanitari tramite pattern
multilingua organizzati su una scala di sensibilita' 1-10 e applica
redazioni irreversibili (il testo viene rimosso dal contenuto, non solo
coperto).

Punti chiave dell'implementazione:

* Le corrispondenze vengono cercate su una ricostruzione del testo di pagina
  costruita a partire dalle singole parole. Ogni carattere e' quindi mappato
  su un rettangolo reale, il che consente di redigere anche corrispondenze
  distribuite su piu' righe (cosa impossibile con `Page.search_for`).
* La whitelist non annulla piu' l'intera corrispondenza: le parole protette
  vengono sottratte dalla corrispondenza, il resto viene comunque oscurato.
* Il documento in uscita viene sanificato (metadati, annotazioni, allegati,
  JavaScript, segnalibri, link) e salvato compattato.
* Ogni file produce un `FileResult` con statistiche, avvisi ed errori: un file
  problematico non interrompe piu' l'elaborazione del lotto.
"""

from __future__ import annotations

import bisect
import os
import re
import time
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence, Set, Tuple

try:
    import pymupdf as fitz  # PyMuPDF >= 1.24.3; "fitz" e' il nome storico, deprecato
except ImportError:
    try:
        import fitz  # PyMuPDF
    except ImportError:  # app web (Pyodide): si usa solo l'analisi del testo
        fitz = None

import clin_ocr
from clin_formati import TEXT_ONLY_SUFFIXES

import clin_llm
import clin_modelli
import clin_ospedale

__all__ = [
    "Detection",
    "FileResult",
    "BatchResult",
    "CATEGORY_LEVELS",
    "LEVEL_DESCRIPTIONS",
    "MIN_LEVEL",
    "MAX_LEVEL",
    "parse_text_lines",
    "parse_lines_exact",
    "find_matches",
    "protected_spans",
    "subtract_protected",
    "TextMatch",
    "collect_names",
    "collect_document_names",
    "analyze_page",
    "analyze_pdf_page",
    "anonymize_single_pdf",
    "anonymize_document",
    "process_batch_files",
]

MIN_LEVEL = 1
MAX_LEVEL = 10

# --------------------------------------------------------------------------
# Pattern di riconoscimento
# --------------------------------------------------------------------------
# Nei pattern etichetta-valore il gruppo denominato `v` isola il valore
# sensibile: se l'utente sceglie di mantenere visibili le etichette viene
# oscurato soltanto quel gruppo.

# Da 1 a 4 parole con iniziale maiuscola (nomi propri), anche con particelle
# tipo "De", "Di", "D'". `_CAP_NAME_CS` forza la sensibilita' alle maiuscole
# anche dentro un pattern con (?i).
_UP = "A-ZÀ-ÖØ-ÞĀĂĄĆĈĊČĎĐĒĔĖĘĚĜĞĠĢĤĦĨĪĬĮİĴĶĹĻĽĿŁŃŅŇŊŌŎŐŒŔŖŘŚŜŞŠŢŤŦŨŪŬŮŰŲŴŶŸŹŻŽȘȚЀ-ЯѢѲѴҐΆΈ-ΏΑ-Ϋ"  # anche cirillico e greco
_LETTER = "A-Za-zÀ-ÖØ-öø-ɏȘșȚțḀ-ỿͰ-ϿЀ-ӿ"
# anche "Popov-Petrov" e le iniziali mutate irlandesi e gaeliche ("Ó hAodha", "Mac an t-Saoir")
_CAP_WORD = (r"(?:(?:h|n|t|bh|mb|gc|nd|ng|bp|dt)-?(?=[" + _UP + r"]))?[" + _UP + r"][" + _LETTER + r"'’]+"
             r"(?:-[" + _UP + r"][" + _LETTER + r"'’]+)?")
# particelle dei cognomi ("Lo Iacono", "De Luca", "Dela Cruz", "El Amrani", "van der Berg")
_PARTICLE = (r"(?:[Dd][aeiu]|[Dd]e[ilns]|[Dd]ell[ao']|[Dd]ela|[Ll][aeio]|[Vv][ao]n|[Dd]e[rn]|[Tt]e[rn]|[Zz]u|[Ee]l|[Aa]l|"
             r"[Bb]in|[Bb]en|[Dd]os|[Dd]as|[Dd]o|[Yy]|[Ee]|i|Ó|Ní|Nic|Uí|Mac|Mc|[Aa]n|[Ff]itz)")  # catalano "i", irlandese
_CAP_NAME = _CAP_WORD + r"(?:[ \t]+(?:" + _PARTICLE + r"[ \t]+){0,2}" + _CAP_WORD + r"){0,3}"
_CAP_NAME_CS = r"(?-i:" + _CAP_NAME + r")"
# nominativo nei gestionali ospedalieri: "ROSSI*MARIO", "ROSSI / MARIO"
_CAP_NAME_SEP = r"(?-i:" + _CAP_WORD + r"(?:(?:[ \t]*[*/][ \t]*|[ \t]+)(?:" + _PARTICLE + r"[ \t]+){0,2}" + _CAP_WORD + r"){0,3})"

# Nome di via: parole maiuscole, particelle minuscole ("dei", "della"), numeri
# romani o date ("XX Settembre", "4 Novembre"). Deve iniziare con maiuscola o cifra.
_STREET_TYPES = (r"(?:Via|Viale|V\.le|V\.|Piazza|Piazzale|P\.zza|P\.za|P\.le|Corso|C\.so|Largo|Vicolo|"
                 r"Vico|Strada(?:\s+(?:Statale|Provinciale|Comunale|Vicinale))?|S\.S\.|SS|S\.P\.|Str\.|"
                 r"Contrada|C\.da|Loc\.|Localit[àa]|Frazione|Fraz\.|Borgo|Lungomare|Lungotevere|Lungarno|"
                 r"Circonvallazione|Traversa|Salita|Discesa|Calle|Campo|Rione|Galleria|Vicoletto|Stradone)")
_STREET_WORD = r"(?:[A-ZÀ-ÖØ-Þ][A-Za-zÀ-ÖØ-öø-ÿ'’.]*|[IVXLC]{1,6}|\d{1,2})"
_STREET_PART = r"(?:d[ei]|de[il]|dell[ao']?|degli|delle|d'|da|la|le|lo|il|san|santa|sant')"
_STREET_NAME = (_STREET_WORD + r"(?:[ \t]+(?:" + _STREET_PART + r"[ \t]+|" + _STREET_PART + r"(?=[A-ZÀ-Ö]))?"
                + _STREET_WORD + r"){0,5}")
_STREET_LOW = (r"(?:via|viale|v\.le|piazza|piazzale|p\.zza|corso|c\.so|largo|vicolo|strada|contrada|c\.da|borgo|"
               r"lungomare|circonvallazione)")
_CIVICO = r"(?:,?[ \t]*(?:n\.?[ \t]*|n°[ \t]*)?\d{1,4}(?:[ \t]*/?[ \t]*[A-Za-z](?![A-Za-z]))?(?:/\d{1,3})?)"

_MONTHS_IT = r"(?:gennaio|febbraio|marzo|aprile|maggio|giugno|luglio|agosto|settembre|ottobre|novembre|dicembre|genn?\.?|febb?r?\.?|mar\.?|apr\.?|magg?\.?|giu\.?|lug\.?|ago\.?|sett?\.?|ott\.?|nov\.?|dic\.?)"
_MONTHS_EN = r"(?:january|february|march|april|may|june|july|august|september|october|november|december)"
_MONTHS_EU = (r"(?:january|february|march|april|may|june|july|august|september|october|november|december|"
              r"janvier|f[ée]vrier|mars|avril|mai|juin|juillet|ao[ûu]t|septembre|octobre|novembre|d[ée]cembre|"
              r"januar|j[äa]nner|februar|m[äa]rz|april|juni|juli|oktober|dezember|"
              r"enero|febrero|marzo|abril|mayo|junio|julio|agosto|sep?tiembre|octubre|noviembre|diciembre|"
              r"janeiro|fevereiro|mar[çc]o|maio|junho|julho|setembro|outubro|novembro|dezembro|"
              r"januari|februari|maart|mei|augustus|"
              r"stycznia|lutego|marca|kwietnia|maja|czerwca|lipca|sierpnia|wrze[śs]nia|pa[źz]dziernika|listopada|grudnia|"
              r"stycze[ńn]|luty|marzec|kwiecie[ńn]|czerwiec|lipiec|sierpie[ńn]|wrzesie[ńn]|pa[źz]dziernik|listopad|grudzie[ńn]|"
              r"ianuarie|februarie|martie|aprilie|iunie|iulie|septembrie|octombrie|noiembrie|decembrie)")

# 1. Identificativi ufficiali (CF italiano, passaporti, SSN, STP, ENI)
OFFICIAL_ID_PATTERNS = [
    # Codice Fiscale, incluse le varianti per omocodia (cifre sostituite da LMNPQRSTUV)
    r'(?i)\b[A-Z]{6}[0-9LMNPQRSTUV]{2}[ABCDEHLMPRST][0-9LMNPQRSTUV]{2}[A-Z][0-9LMNPQRSTUV]{3}[A-Z]\b',
    r'\b80380\d{15}\b',  # numero tessera sanitaria TEAM (20 cifre)
    r'(?i)\b(?:STP|ENI)[\s\-]?(?P<v>\d{3}[\s\-]?\d{3}[\s\-]?\d{7,10})\b',
    r'(?i)\b(?:Passaporto|Passport|STP|ENI|NIE|DNI|SSN)[:\s]+(?P<v>[A-Za-z0-9\-\/]{5,})\b',
    r'(?i)\b(?:Tessera\s*Sanitaria|Tessera\s*San\.?|Health\s*Card|TEAM)[:\s]*(?:n\.?|nr\.?|n°)?[:\s]*(?P<v>[0-9A-Za-z\-\/]{5,})',
    # identificativi nazionali con etichetta (EN, FR, DE, ES, PT, NL, PL, RO): il valore contiene cifre,
    # spazi singoli ammessi ("465 587 4050"), si ferma prima di due spazi o della parola successiva
    r'(?i)\b(?:NHS\s*(?:number|no\.?|n[°º])|CHI\s*number|Social\s*security\s*(?:number|no\.?)|National\s*insurance\s*(?:number|no\.?)|NINO|'
    r'(?:num[ée]ro\s*de\s*|n[°º]\s*(?:de\s*)?)?s[ée]curit[ée]\s*sociale|NIR|INSEE|'
    r'(?:Kranken)?versicherten(?:nummer|-?nr\.?)|KV-?Nr\.?|Versicherungsnummer|Sozialversicherungsnummer|SV-?Nr\.?|Steuer-?ID|'
    r'NUSS|NIF|NIE|TIS|CIP|(?:n[úu]mero\s*de\s*)?(?:la\s*)?seguridad\s*social|'
    r'n[ºo°]?\s*(?:de\s*)?utente|n[úu]mero\s*de\s*utente|NISS|cart[ãa]o\s*de\s*cidad[ãa]o|'
    r'BSN|burgerservicenummer|PESEL|NIP|CNP|cod\s*numeric\s*personal|SSN|AHV-?Nr\.?|AVS)(?:(?![^\W\d_])|(?=n(?:ummer|umber|[úu]mero|umer|[or]\b)))-?'      # «CIPRALEX 10» non e' un CIP
    r'\s*(?:n(?:o|r|°|º)?\.?|number|nummer|n[úu]mero|numer)?\s*[:#]?\s*'
    r'(?P<v>(?-i:(?=[A-Z0-9 \-]*\d)[A-Z0-9](?:[A-Z0-9\-]|[ ](?=[A-Z0-9]))*[A-Z0-9]))',
    r'(?<![\d.])(?:756\.\d{4}\.\d{4}\.\d{2}|756 \d{4} \d{4} \d{2}|756\d{10})(?!\d)',          # AVS/AHV svizzero: 756.1234.5678.97
    r'\bCHE[- ]?\d{3}[. ]?\d{3}[. ]?\d{3}\b',                    # IDI/UID svizzero: CHE-123.456.789
    r'\b[12][ ]?\d{2}[ ]?(?:0[1-9]|1[0-2]|[2-9]\d)[ ]?(?:\d{2}|2A|2B)[ ]?\d{3}[ ]?\d{3}[ ]?\d{2}\b',  # NIR francese
]

# 2. Etichette con nominativo del paziente (IT, EN, FR, ES, DE)
PATIENT_LABEL_PATTERNS = [
    r'(?i)\b(?:Paziente|Patient|Nominativo|Assistito|Cognome\s*(?:e|[*/])?\s*Nome|Nome\s*(?:e|[*/])?\s*Cognome|Patient\s*Name|Nom\s*et\s*prénom|Nombre\s*y\s*apellido|Name\s*of\s*patient|Nom\s*du\s*patient|Nom\s*de\s*la\s*patiente|Patient(?:e)?|Name\s*des\s*Patienten|Name\s*der\s*Patientin|Patientenname|Nombre\s*del\s*paciente|Paciente|Nome\s*do\s*(?:doente|utente|paciente)|Doente|Utente|Naam\s*pati[ëe]nt|Pati[ëe]ntnaam|Pati[ëe]nt|Imi[ęe]\s*i\s*nazwisko(?:\s*pacjent(?:a|ki))?|Pacjent(?:ka)?|Numele\s*(?:[șs]i\s*prenumele\s*)?pacientului|Pacient(?:a|ul)?)\s*[:]\s*(?P<v>[A-Za-zÀ-ÖØ-öø-ɏȘșȚțḀ-ỿ \t\'\-*/]{2,})',
    # senza due punti solo le etichette italiane: "Patient Education Material" non e' un nome
    r'(?i)\b(?:Paziente|Nominativo|Assistito|Cognome\s*(?:e|[*/])?\s*Nome|Nome\s*(?:e|[*/])?\s*Cognome|Patient\s*Name|Nom\s*et\s*prénom|Nombre\s*y\s*apellido)\s+(?P<v>' + _CAP_NAME_SEP + r')',
    r'(?i)\b(?:Cognome|Surname|Nom|Apellido|Nachname)\s*[:]\s*(?P<v>[A-Za-zÀ-ÖØ-öø-ɏȘșȚțḀ-ỿ \t\'\-]{2,})',
    r'(?i)\b(?:Cognome|Surname|Nom|Apellido|Nachname)\s+(?P<v>' + _CAP_NAME_CS + r')',
    r'(?i)\b(?:Nome|First\s*name|Prénom|Nombre|Vorname)\s*[:]\s*(?P<v>[A-Za-zÀ-ÖØ-öø-ɏȘșȚțḀ-ỿ \t\'\-]{2,})',
    r'(?i)\b(?:Nome|First\s*name|Prénom|Nombre|Vorname)\s+(?P<v>' + _CAP_NAME_CS + r')',
    # Titoli di cortesia: il valore comprende solo parole con iniziale maiuscola,
    # cosi' "Sig. Rossi ha riferito" oscura "Rossi" e non l'intera frase.
    r'\b(?i:Sig(?:\.ra|\.na|\.re|\.)?|Signor[ae]?)\s+(?P<v>' + _CAP_NAME + r')',
    r'\b(?i:Mr\.?|Mrs\.?|Ms\.?|Mme|Mlle|Sr\.?|Sra\.?|Herr|Frau)\s+(?P<v>' + _CAP_NAME + r')',
    r'(?i)\b(?:Il|La)\s+(?:piccol[oa]|bambin[oa]|neonat[oa]|minore)\s+(?P<v>' + _CAP_NAME_CS + r')',
]

# 2-bis. Persone citate senza etichetta, riconosciute dal contesto (parentela,
# ruolo): "riferisce la figlia Giulia", "accompagnato dal marito Paolo Neri".
_KIN = (r"(?:moglie|marito|coniuge|figli[oa]|fratello|sorella|madre|padre|mamma|pap[àa]|nonn[oa]|nipote|"
        r"zi[oa]|cugin[oa]|genero|nuora|suocer[oa]|cognat[oa]|compagn[oa]|convivente|fidanzat[oa]|"
        r"badante|caregiver|tutore|tutrice|amministratore\s+di\s+sostegno|curatore|vicin[oa](?:\s+di\s+casa)?|"
        r"amic[oa]|collega|interprete|mediatore\s+culturale|mediatrice\s+culturale)")
# Parentela in altre lingue: serve solo a riconoscere come familiare un nome gia' trovato (GLiNER).
# Non trova nomi da sola: in tedesco ogni sostantivo ha la maiuscola ("die Tochter Begleitung").
_KIN_EU = (r"(?:wife|husband|spouse|partner|daughter|son|mother|father|sister|brother|niece|nephew|carer|next\s+of\s+kin|"
           r"[ée]pouse|mari|conjoint|fille|fils|m[èe]re|p[èe]re|s[œo]eur|fr[èe]re|ni[èe]ce|neveu|personne\s+de\s+confiance|"
           r"Ehefrau|Ehemann|Frau|Mann|Tochter|Sohn|Mutter|Vater|Schwester|Bruder|Enkel(?:in)?|Betreuer(?:in)?|"
           r"esposa|marido|hij[oa]|madre|padre|herman[oa]|sobrin[oa]|nieto|nieta|cuidador[a]?|"
           r"mulher|filh[oa]|m[ãa]e|pai|irm[ãa]o?|"
           r"echtgeno(?:te|ot)|vrouw|man|dochter|zoon|moeder|vader|zus|broer|"
           r"[żz]ona|m[ąa][żz]|c[óo]rka|syn|matka|ojciec|siostra|brat|opiekun(?:ka)?|"
           r"so[țt]ia|so[țt]ul|fiica|fiul|mama|tat[ăa]l|sora|fratele)")
_KIN_BEFORE = re.compile(r'(?i)\b(?:' + _KIN + r'|' + _KIN_EU + r')(?:[ \t]+(?:sa|sua|su|seine|ihre|her|his|their))?[ \t]*,?[ \t]*$')
_MAIL_NAME = r"(?:" + _CAP_NAME_CS + r"|[A-ZÀ-Ö][\w'’\-]+(?:[ \t]+[A-ZÀ-Ö][\w'’\-]+)?,[ \t]*[A-ZÀ-Ö][\w'’\-]+)"
PERSON_CONTEXT_PATTERNS = [
    r'\b(?i:' + _KIN + r')[ \t]*,?[ \t]+(?:(?i:sig\.?(?:ra|na)?|signor[ae]?)[ \t]+)?(?P<v>' + _CAP_NAME_CS + r')',
    r'\b(?i:discuss[oa]|concordat[oa]|condivis[oa]|parlato|sentit[oa]|contattat[oa]|informat[oa]|'
    r'visitat[oa]|vist[oa])[ \t]+(?i:con|da|dal|dalla|col|il|la)[ \t]+'
    r'(?:(?i:dott\.ssa|dott\.?|dr\.?|prof\.?|sig\.?(?:ra)?)[ \t]+)?(?P<v>' + _CAP_NAME_CS + r'(?=[ \t]+[A-ZÀ-Ö]|[ \t]*[(,]))',
    # email: "Anna Bianchi <a.bianchi@...>", "Bianchi, Anna <...>", e le righe scritte da clin_formati
    r'(?P<v>' + _MAIL_NAME + r')(?=["\']?[ \t]*<[^\s<>@]+@)',
    r'(?m)^(?:Mittente|Destinatario|In copia):[ \t]*(?P<v>' + _MAIL_NAME + r')',
]

# 3. Date di nascita e dati anagrafici
DOB_PATTERNS = [
    r'(?i)\b(?:Data\s*(?:di)?\s*Nascita|Data\s*Nasc\.?|D\.?N\.?|Nascita|Luogo\s*e\s*Data\s*di\s*Nascita|Date\s*of\s*Birth|DOB|D\.O\.B\.?|Birth\s*Date|Date\s*de\s*naissance|Fecha\s*de\s*nacimiento|Geburtsdatum|Geb\.-?Datum|Data\s*de\s*nascimento|Geboortedatum|Data\s*urodzenia|Data\s*na[șs]terii)[:\s]+(?P<v>[^\n\r,;\t|—()\[\]]{2,40}?)(?=\s*(?:[|—()\[\],;\n]|\.(?:\s|$)|\s\s|$))',
    r'(?i)\b(?:Nato\/a|Nato|Nata|Né\(e\)|Né|Née|Nacido\/a|Nacida|Nacido|Geboren|geb\.|Born|Nascid[oa]|Geboren\s*op|Urodzon[ya]|N[ăa]scut[ăa]?)(?!\s+a\s+(?:pre-?)?termine\b)(?:\s*il|\s*le|\s*el|\s*am|\s*on|\s*em|\s*a|\s*la|\s*dnia)?[:\s]+(?P<v>[^\n\r,;\t|—()\[\]]{2,40}?)(?=\s*(?:[|—()\[\],;\n]|\.(?:\s|$)|\s\s|$))',
    r'(?i)\b(?:Et[àa]|Age|Anni)[:\s]+(?P<v>\d{1,3}(?![.,]\d)\s*(?:anni|aa|mesi|y|yrs)?)\b',
    # eta' in prosa ("di 45 anni", "di 5 mesi"); le durate ("da 3 giorni") restano visibili
    r'(?i)\bdi\s+(?P<v>\d{1,3}\s+(?:anni|mesi))\b(?!\s+(?:di|da|fa|prima|dopo|dal|dalla|dall)\b|\s+(?:terapia|trattamento|follow|distanza|durata))',
    r'(?i)\b(?P<v>\d{1,3})[\s\-]?(?:enne|year[\s\-]old|anni\s+compiuti)\b',
]

# luogo di nascita dopo la data, anche separato da piu' spazi (moduli e PDF a colonne):
# "Nato il 03/05/2014    a  MONTEROTONDO", "nata il 3/5/2014 a Castel San Pietro Terme (BO)",
# "nato il 16/12/1996\n(atto n. 1608 P. I S. A)\na ........ San Giovanni Rotondo ( FG )"
_PLACE_WORD = r"[" + _UP + r"][" + _LETTER + r"'’\-]+"
_PLACE_LINK = r"(?:di|del|della|dei|delle|in|sul|sulla|al|DI|DEL|DELLA|DEI|DELLE|IN|SUL|SULLA|AL)"
DOB_PATTERNS.append(
    # carta d'identita': il luogo sta spesso sulla riga sotto, dopo "(atto n. ...)" e una fila di puntini
    r'(?i)\b(?:Nat[oa](?:\/a)?|Nascit[oa])[ \t.]+(?:il[ \t.]+)?\d{1,2}[./\-]\d{1,2}[./\-]\d{2,4}'
    r'(?:[ \t]*\n?[ \t]*\(?atto\b[^\n]{0,40})?(?:[ \t]*\n)?[ \t]*a[ \t.…]+'
    r'(?P<v>(?-i:' + _PLACE_WORD + r'(?:[ \t]+(?:' + _PLACE_LINK + r'[ \t]+)?' + _PLACE_WORD + r'){0,4}))'
)

# 4. Recapiti (telefono, email, indirizzo)
CONTACT_PATTERNS = [
    r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b',  # Email
    r'(?i)\b(?:Tel\.?|Telefono|Phone|Cell\.?|Cellulare|Mobile|Fax|Recapito|T[ée]l\.?|T[ée]l[ée]phone|Portable|Handy|'
    r'Telefon|Tel[ée]fono|M[óo]vil|Telem[óo]vel|Mobiel|Telefoon|Tel\.\s*kom\.?|Kom[óo]rka|Mobil|Telefonnummer)[:\s]+(?P<v>[0-9\+\s\-\(\)\/]{5,})',
    r'(?<![\d,./])0[1-9](?:[ .]\d{2}){4}(?![\d])',                       # Francia: 06 12 34 56 78
    r'(?<![\d,./])[6-9]\d{2}[ .]\d{3}[ .]\d{3}(?![\d])',                 # Spagna, Portogallo: 612 345 678
    r'(?<![\d,./])0[1-9]\d?-\d{6,8}(?![\d])',                             # Paesi Bassi: 06-12345678
    # "Via", "Piazza" non sono etichette: "per via orale" non e' un indirizzo
    r'(?i)\b(?:Residenza|Residente|Indirizzo|Domicilio|Domiciliat[oa]|Address|Adresse)\s*[:]\s*(?P<v>[^\n\r;\t]{2,})',
    r'(?i)\b(?:Residenza|Indirizzo|Domicilio|Address)[ \t]+(?=[A-ZÀ-Ö0-9])(?-i:(?P<v>[A-ZÀ-Ö0-9][^\n\r;\t]{2,}))',
    r'(?i)\b(?:Comune|Citt[àa]|City|Localit[àa])(?:\s+di\s+residenza)?\s*:\s*(?P<v>[^\n\r;\t,]{2,})',
    r'(?i)\b(?:CAP|Codice\s*Postale|Postal\s*Code|ZIP)[:\s]+(?P<v>\d{4,6})\b',
    r'(?i)\b(?:PEC|E-?mail|Posta\s*elettronica)[:\s]+(?P<v>\S+@\S+)',
    # indirizzo senza etichetta: "Via Roma 12", "P.zza Garibaldi, 3", "Via dei Mille 5"
    # con l'iniziale maiuscola ("Via Roma", "P.zza Garibaldi") il civico e' facoltativo
    r'\b' + _STREET_TYPES + r'[ \t]+' + _STREET_NAME + _CIVICO + r'?',
    # gli stessi scritti in qualunque modo, con il civico: «abita in via roma 12», «VIA DELLA CONCILIAZIONE 5».
    # «Corso» e «via» non sono sempre strade («in corso bisoprololo 2,5 mg»): decide _not_street, dal significato
    r'(?i)\b' + _STREET_LOW + r'[ \t]+(?:\d{1,2}[ \t]+)?[^\W\d_][^\W\d_\'’.]*(?:[ \t]+[^\W\d_][^\W\d_\'’.]*){0,4}'
    + _CIVICO + r'(?:/[a-z]\b)?',
    # dopo «residente in», «abita in», «domicilio» il civico puo' mancare
    r'(?i)\b(?:resident[ei]|residenza|abit[ao]|abitante|domiciliat[oa]|domicilio|indirizzo)\b[^\n.;:]{0,30}?\b(?P<v>' + _STREET_LOW
    + r'[ \t]+(?:' + _STREET_PART + r'[ \t]+)*(?!(?:con|e|al?|dal?)\b)[^\W\d_]{3,}(?:[ \t]+(?!(?:con|e|ed|al?|dal?|in|è|insieme|presso|tel|cell|cap|dove|ma)\b)[^\W\d_]{2,}){0,2})',
    # indirizzi in altre lingue: "12 Baker Street", "15 rue de la Paix", "Hauptstraße 5",
    # "Calle Mayor 10", "Rua Augusta 100", "Kerkstraat 12", "ul. Marszałkowska 10", "Strada Victoriei 25"
    r'\b\d{1,4}[a-zA-Z]?,?[ \t]+(?:[A-Z][a-z\'’]+[ \t]+){1,3}(?:Street|St\.|Road|Rd\.|Avenue|Ave\.|Lane|Drive|Close|Way|Place|Square|Court|Crescent|Terrace|Gardens)\b',
    r'\b\d{1,4}(?:[ \t]*(?:bis|ter))?,?[ \t]+(?i:rue|avenue|boulevard|bd|all[ée]e|chemin|impasse|place|quai|route|cours)[ \t]+(?:(?:de|du|des|la|le|l[\'’])[ \t]*)*[A-ZÀ-Ö][\w\'’\-]+(?:[ \t]+[A-ZÀ-Ö\w][\w\'’\-]*){0,3}',
    r'\b[A-ZÄÖÜ][a-zäöüß]+(?:stra(?:ß|ss)e|str\.|weg|gasse|allee|platz|ring|damm|ufer)[ \t]+\d{1,4}[a-z]?\b',
    r'\b(?:[A-ZÄÖÜ][a-zäöüß]+[ \-])(?:Stra(?:ß|ss)e|Weg|Gasse|Allee|Platz)[ \t]+\d{1,4}[a-z]?\b',
    r'\b(?:Calle|C/|Avenida|Avda\.?|Plaza|Paseo|Camino|Carrer|Rua|Avenida|Travessa|Largo|Praça|Estrada|'
    r'Strada|Str\.|Bulevardul|Bd\.|Calea|Șoseaua|Soseaua|Piața|ul\.|ulica|al\.|aleja|pl\.|plac|os\.)[ \t]+'
    r'(?:(?:de|del|da|do|dos|das|la|las|los)[ \t]+)*[A-ZÀ-ÖĄĆĘŁŃÓŚŹŻȘȚ][\w\'’\-]+(?:[ \t]+[A-ZÀ-ÖĄĆĘŁŃÓŚŹŻȘȚ\w][\w\'’\-]*){0,3},?[ \t]*(?:n[º°.]?[ \t]*)?\d{1,4}[A-Za-z]?\b',
    r'\b[A-Z][a-z]+(?:straat|laan|weg|plein|gracht|kade|singel|dijk)[ \t]+\d{1,4}[a-zA-Z]?\b',
    # codici postali con citta': "NW1 6XE", "1017 GB Amsterdam", "00-026 Warszawa", "1100-053 Lisboa", "010063 București"
    r'\b[A-Z]{1,2}\d[A-Z\d]?[ \t]\d[A-Z]{2}\b',
    r'\b\d{4}[ \t]?[A-Z]{2}[ \t]+[A-Z][a-z]+\b',
    r'(?<![\d\-])\b\d{2}-\d{3}[ \t]+[A-ZĄĆĘŁŃÓŚŹŻ][a-ząćęłńóśźż]+\b',
    r'(?<![\d\-])\b\d{4}-\d{3}[ \t]+[A-ZÀ-Ö][a-zà-ö]+\b',
    r'(?<![\d])\b\d{6}[ \t]+(?-i:[A-ZĂÂÎȘȚ][a-zăâîșț]+)\b',
    # CAP seguito dal comune: "00185 Roma", "20121 Milano (MI)"
    r'(?<![\d.,/])\b\d{5}[ \t]+(?-i:[A-ZÀ-Ö][a-zà-öø-ÿ\']+(?:[ \t]+(?:[A-ZÀ-Ö][a-zà-öø-ÿ\']+|di|del|sul|in|d\'))*)(?:[ \t]*\(?[A-Z]{2}\)?(?![A-Za-z]))?',
    # "residente a Roma", "domiciliata in Via ..." (la via e' coperta dal pattern sopra)
    r'(?i)\b(?:residente|domiciliat[oa]|abitante|vive|nat[oa])[ \t]+(?:a|ad|in)[ \t]+(?P<v>(?-i:[A-ZÀ-Ö][a-zà-öø-ÿ\']+(?:[ \t]+[A-ZÀ-Ö][a-zà-öø-ÿ\']+){0,2}))',
    # telefoni senza etichetta (cellulari, fissi, internazionali)
    r'(?<![\d,./])(?:(?:\+|00)39[ \t.\-]?)?3\d{2}(?:[ \t.\-/]?\d){6,7}(?!\d|[.,]\d)',
    # almeno 6 cifre: "dal 01/11" e' una data, non un numero fisso
    r'(?<![\d,./])(?:(?:\+|00)39[ \t.\-]?)?(?=(?:[ \t.\-/]?\d){6})0\d{1,3}[ \t.\-/]\d{2,4}(?:[ \t.\-]?\d{2,5}){0,2}(?!\d|[.,/]\d)',
    r'(?<![\d,./])(?:(?:\+|00)39[ \t.\-]?)?0\d{8,9}(?!\d|[.,]\d)',  # compatto: 9-10 cifre (P.IVA ne ha 11)
    r'(?<![\w+])\+(?!39)\d{1,3}[ \t.\-]?\(?\d{1,4}\)?(?:[ \t.\-]?\d{2,4}){2,4}\b',
]

# 4-bis. Dati bancari / finanziari
FINANCIAL_PATTERNS = [
    r'\b[A-Z]{2}\d{2}[ ]?[A-Z0-9]{4}(?:[ ]?[A-Z0-9]{4}){2,6}\b',  # IBAN
    r'(?i)\b(?:IBAN|C\/C|Conto\s*Corrente)[:\s]+(?P<v>[A-Z0-9\s]{10,34})',
    r'(?i)\b(?:P\.?\s?IVA|Partita\s*I\.?V\.?A\.?|VAT)[:\s]*(?:n\.?\s*)?(?P<v>(?:IT)?\d{11})\b',
    r'\b\d{11}\b',                                      # P.IVA isolata: solo con checksum valido
    r'\b(?:\d{4}[ \-.]?){3}\d{1,4}\b|\b\d{4}[ \-]?\d{6}[ \-]?\d{5}\b',  # carte: solo con Luhn
]

# 5. Numeri cartella clinica / identificativi ospedalieri
RECORD_PATTERNS = [
    r'(?i)\bCartella(?:\s*Clinica)?(?:\s*(?:N\.?|n\.?|N°|n°|nº))?[:\s]+(?P<v>[0-9A-Za-z\/\-]+)',
    r'(?i)\b(?:Nosologico|Accettazione|Episode|MRN|Medical\s*Record\s*N°?|Case\s*N°?|File\s*N°?)[:\s]+(?P<v>[0-9A-Za-z\/\-]+)',
    r'(?i)\b(?:ID\s*Paziente|Cod\.?\s*Paziente|Patient\s*ID|Code\s*patient)[:\s]+(?P<v>[0-9A-Za-z\/\-]+)',
    r'(?i)\b(?:Hospital\s*(?:number|no\.?)|Unit\s*number|Case\s*number|Encounter\s*(?:number|no\.?)|Admission\s*(?:number|no\.?)|'
    r'(?:n[°º]|num[ée]ro)\s*(?:de\s*)?(?:dossier|s[ée]jour|venue)|IPP|NIP|NDA|'
    r'Fallnummer|Fall-?Nr\.?|Patientennummer|Patienten-?Nr\.?|Aufnahmenummer|Aufnahme-?Nr\.?|Krankenblatt-?Nr\.?|'
    r'(?:n[úu]mero\s*de\s*)?historia(?:\s*cl[íi]nica)?|NHC|N[º°]\s*(?:de\s*)?historia|episodio|'
    r'(?:n[úu]mero\s*de\s*)?processo(?:\s*cl[íi]nico)?|Processo\s*n[ºo°]?|epis[óo]dio|'
    r'Pati[ëe]ntnummer|Pati[ëe]nt-?nr\.?|Opnamenummer|Dossiernummer|'
    r'Nr\.?\s*(?:ksi[ęe]gi\s*g[łl][óo]wnej|historii\s*choroby|hospitalizacji)|'
    r'Nr\.?\s*(?:foaie\s*de\s*observa[țt]ie|FO)|FOCG|Foaie\s*de\s*observa[țt]ie(?:\s*nr\.?)?)'
    r'\s*(?:n(?:o|r|°|º)?\.?|number|nummer|n[úu]mero)?\s*[:#]?\s*(?P<v>(?=[A-Za-z0-9\/\-]*\d)[A-Za-z0-9][A-Za-z0-9\/\-]*)',
    r'(?i)\bCodice\s*Fiscale[:\s]+(?P<v>[A-Za-z0-9]+)',
    r'(?i)\b(?:Referto|Report)\s*(?:N\.?|n\.?|N°|nº)[:\s]*(?P<v>[0-9A-Za-z\/\-]{3,})',
    # "Verbale di Pronto Soccorso n. 0912345", "Scheda di dimissione n. 12345"
    r'(?i)\b(?:verbale|pratica|richiesta|scheda|cartella|referto|certificato|lettera|documento|modulo|'
    r'consenso|impegnativa|ricetta|denuncia|segnalazione)\b[^\n\d:]{0,40}?\b(?:n\.|nr\.?|n°|nº|numero)\s*[:.]?\s*'
    r'(?P<v>\d[A-Za-z0-9\/\-.]{2,}[A-Za-z0-9])',
    # nosologico/nosografico, ricovero, accesso, richiesta, prenotazione, impegnativa...
    # il valore deve contenere almeno una cifra
    r'(?i)\b(?:(?:N(?:um(?:ero)?)?\.?|Nr\.?|N°|Cod(?:ice)?\.?|ID)\s*)?(?:nosologico|nosografico|nosol\.?|nos\.|ricovero|'
    r'episodio|accesso(?:\s*PS)?|verbale(?:\s*PS)?|pratica|richiesta|prenotazione|impegnativa|ricetta|NRE|SDO|'
    r'campione|provetta|prelievo|accettazione|cartella|fascicolo|registro|posizione|barcode|accession|'
    r'protocollo|prot\.|documento|doc\.|rif\.|riferimento|ns\.?\s*rif\.?|referto|esame|ordine|'
    r'prestazione\s*n|lettera|certificato)'
    r'\s*(?P<mk>(?:n(?:um(?:ero)?)?\.?|nr\.?|n°|nº|#|id|cod(?:ice)?\.?)\s*[:.]?|[:])?\s*'
    # senza "n." o ":" il valore deve iniziare con una cifra ("protocollo FOLFOX-4" resta)
    r'(?P<v>(?=[A-Za-z0-9\/\-.]*\d)(?![0-9]{1,2}[\/.][0-9]{1,2}[\/.][0-9]{2,4}\b)(?(mk)[A-Za-z0-9]|\d)[A-Za-z0-9\/\-.]{2,}[A-Za-z0-9])',
]

# 5-bis. Documenti di identita' (carta d'identita', patente, passaporto, permesso)
DOCUMENT_PATTERNS = [
    r"(?i)\b(?:carta\s*d['’]?\s*identit[àa]|C\.\s?I\.|CIE|documento(?:\s*di\s*riconoscimento|\s*d['’]?identit[àa])?|"
    r"doc\.\s*identit[àa]|patente(?:\s*di\s*guida)?|passaporto|passport|permesso\s*di\s*soggiorno|"
    r"p\.d\.s\.|carta\s*di\s*soggiorno|titolo\s*di\s*soggiorno)"
    r"[^\n\d]{0,25}?(?:n(?:um(?:ero)?)?\.?|nr\.?|n°|nº)?\s*[:.]?\s*"
    r"(?P<v>(?=[A-Za-z0-9 \-]*\d)[A-Za-z0-9]{1,3}[ \-]?[A-Za-z0-9]{3,10}(?:[ \-]?[A-Za-z0-9]{1,4})?)\b",
    r'\b[A-Z]{2}\d{5}[A-Z]{2}\b',          # CIE: CA12345AB
    r'\b(?:[A-Z]{2}\d{7}|[A-Z]\d{8})\b(?=[^\n]{0,40}(?i:passaport|patente|document|rilasciat))',
    r'\b[A-Z]{1,2}\d{7}[A-Z]\b',           # patente: U1A2345678? (formati vari)
]

# 6. Provenienza / nazionalita' / reparto di origine
ORIGIN_PATTERNS = [
    r'(?i)\b(?:Provenienza|Proveniente\s*da|Reparto\s*di\s*provenienza|Prov\.?|Origin|Department\s*of\s*origin)[:\s]+(?P<v>[^\n\r,;\t]{2,})',
    r'(?i)\b(?:Nazionalit[àa]|Nationality|Nationalité|Cittadinanza|Citizenship)[:\s]+(?P<v>[^\n\r,;\t]{2,})',
]

# 7. Medici refertatori e firme
DOCTOR_PATTERNS = [
    # gestionali di pronto soccorso: "In carico med.  Rossi Anna", "Medico in carico: Rossi Anna"
    r'(?i)\b(?:(?:medico\s+)?in\s+carico|preso\s+in\s+carico\s+da)(?:\s+(?:al?\s+)?med(?:ic[oi])?\b)?\.?(?:[: \t]+|[: \t]*\n[ \t]*)(?:dott\.?(?:\s?ssa)?\s+)?(?P<v>(?-i:[A-ZÀ-ÖØ-Þ][^\W\d_]+[ \t]+[A-ZÀ-ÖØ-Þ])[^\n\r,;\t]*)',
    # chi firma in chiusura, senza titolo: "Distinti saluti\n\nPaolo Neri", "In fede\nMaria Bianchi"
    r'(?i:distinti\s+saluti|cordiali\s+saluti|saluti\s+cordiali|i\s+migliori\s+saluti|in\s+fede)[.,!]?[ \t]*\n'
    r'(?:[ \t]*\n){0,2}[ \t]*(?P<v>' + _CAP_NAME + r')[ \t]*(?=\n|$)',
    r'\b(?i:Dott\.ssa|Dott\.?|Dr\.ssa|Dr\.?|Prof\.ssa|Prof\.?|Dott\.re)\s+(?P<v>' + _CAP_NAME + r')',
    # "Dr. med.", "Prof. Dr.", "lek. med.", "dr n. med.", "Dra.", "Pr", "MUDr.", "dr." (NL)
    r'\b(?i:Dr\.?\s*med\.?(?:\s*dent\.?)?|Prof\.?\s*Dr\.?(?:\s*med\.?)?|PD\s*Dr\.?|lek\.\s*med\.|lek\.|dr\s*n\.\s*med\.|dr\s*hab\.|'
    r'Dra\.?|Pr\.?|MUDr\.?|drs\.?|dr\.)\s+(?P<v>' + _CAP_NAME + r')',
    r'(?i)\bFirmato\s*(?:digitalmente)?\s*da[:\s]+(?P<v>[^\n\r,;\t]{3,})',
    # "Documento firmato digitalmente ai sensi del D.Lgs. 82/2005 da: Mario Rossi"
    r'(?i)\bfirmat[oa]\s+(?:digitalmente|elettronicamente|con\s+firma\s+digitale)[^\n]{0,90}?\b(?:da|dal|dalla|dal\s+dott\.?|dalla\s+dott\.ssa)[:\s]+(?P<v>[^\n\r,;\t(]{3,})',
    # "Firmato digitalmente" e il nome sulla riga seguente
    r'(?i)\bfirmat[oa]\s+digitalmente\s*[:\-]?\s*\n\s*(?:(?:dott\.ssa|dott\.?|dr\.?|prof\.?)\s+)?(?P<v>' + _CAP_NAME_CS + r')',
    r'(?i)\b(?:Firma(?:\s*digitale)?|Firmatario|Sottoscritto\s*da|Certificato\s*(?:rilasciato\s*)?a|Titolare(?:\s*del\s*certificato)?)\s*(?:di|del|della)?\s*[:]\s*(?P<v>[^\n\r,;\t]{3,})',
    r'\b(?:CN|cn|GN|SN|givenName|surname|commonName)\s*=\s*(?P<v>[^,;/\n=]{2,60})',
    r'\b(?:SERIALNUMBER|serialNumber|2\.5\.4\.5)\s*=\s*(?P<v>[A-Z:\-]*[A-Z0-9]{6,})',
    r'(?i)\bSigned\s*by[:\s]+(?P<v>[^\n\r,;\t]{3,})',
    # "Medico: Rossi", "Medico curante Luca Bianchi"; mai "Medico di guardia" (il ruolo non e' un nome)
    r'(?i)\b(?:Medico|Physician|Doctor|Esaminatore|Refertatore|Dirigente\s*Medico|Médecin|Médico)'
    r'(?:\s+(?:curante|di\s+guardia|di\s+base|di\s+famiglia|referente|responsabile|refertante|in\s+turno|di\s+reparto))?'
    r'[:\s]+(?P<v>(?-i:[A-ZÀ-ÖØ-Þ])[^\n\r,;\t]{2,})',
]

# 8. Personale sanitario e destinatari
PERSONNEL_PATTERNS = [
    r'\b(?i:Inf\.)\s+(?P<v>' + _CAP_NAME + r')',
    r'(?i)\b(?:infermier[ea]\s+in\s+carico|in\s+carico\s+(?:all?[ \'’]?\s*)?inf(?:ermier[ea])?\b)\.?(?:[: \t]+|[: \t]*\n[ \t]*)(?P<v>(?-i:[A-ZÀ-ÖØ-Þ][^\W\d_]+[ \t]+[A-ZÀ-ÖØ-Þ])[^\n\r,;\t]*)',
    r'(?i)\b(?:Richiedente|Richiesto\s*da|Validato\s*da|Compilato\s*da|Eseguito\s*da|Operatore|Utente|Infermier[aeio]|Ostetrica|Fisioterapista|Logopedista|Tecnico(?:\s*di\s*radiologia)?|TSRM|OSS|Coordinat(?:ore|rice)|Caposala|Assistente\s*sociale|Psicolog[oa]|Dietista|Supervisore|Medico\s*Curante|Spett\.le|Spettabile|Alla\s*c\.a\.|C\.a\.|Operator|Requested\s*by|Validated\s*by)[:\s]+(?P<v>[^\n\r,;\t]{2,})',
]

# 9. Strutture sanitarie e branding istituzionale
HOSPITAL_KEYWORDS = [
    "Ospedale Pediatrico Bambino Gesù",
    "Bambino Gesù",
    "BAMBINO GESU",
    "OPBG",
    "IRCCS Ospedale Pediatrico Bambino Gesù",
    "Ospedale Pediatrico Bambino Gesu",
    "Bambino Gesu",
    "Azienda Ospedaliera",
    "Azienda Sanitaria",
    "Policlinico",
    "Ospedale",
    "Hospital",
    "Hopital",
    "Krankenhaus",
    "Medical Center",
    "Centre Hospitalier",
    "Charité",
    "Universitätsmedizin",
    "Universitätsklinikum",
]
HOSPITAL_PATTERNS = [
    r'(?i)\b(?:Ospedale|Hospital|Hopital|Krankenhaus|Policlinico|IRCCS|Azienda\s*Ospedaliera|Azienda\s*Sanitaria|ASL|AUSL|USL|Centre\s*Hospitalier|Medical\s*Center|Fondazione)\s+[A-Za-zÀ-ÖØ-öø-ÿ\']+(?:\s+[A-Za-zÀ-ÖØ-öø-ÿ\']+)*',
    # altre lingue: "Hôpital Lariboisière", "Charité – Universitätsmedizin Berlin", "Spitalul Clinic de Urgență",
    # "Szpital Kliniczny Dzieciątka Jezus", "Amsterdam UMC", "St Thomas' Hospital", "Hospital de Santa Maria"
    r'\b(?i:H[ôo]pital|CHU|CHRU|Clinique|Centre\s+hospitalier|Klinikum|Universit[äa]tsklinikum|Charit[ée]|Universit[äa]tsmedizin|'
    r'Klinik|Krankenhaus|Spital|Spitalul|Szpital|Ziekenhuis|Hospital\s+Universitario|Hospital|Centro\s+Hospitalar|'
    r'Cl[íi]nica|Infirmary|Medical\s+Centre)'
    r'(?:[ \t]*[–\-][ \t]*|[ \t]+)(?:(?:de|du|des|la|le|der|des|di|del|de\s+la|da|do|dos|das|im|am|zu|van|het|w|im\.)[ \t]+)*'
    r'[A-ZÀ-ÖĄĆĘŁŃÓŚŹŻȘȚ][\w\'’\-]*(?:[ \t]+(?:(?:de|del|di|da|do|der|des|du|la|le|im|am|zu|w|van|het)[ \t]+)?[A-ZÀ-ÖĄĆĘŁŃÓŚŹŻȘȚ\d][\w\'’\-]*){0,5}',
    r'\b(?:St\.?|Saint|San|Santa|Sankt)[ \t]+[A-Z][\w\'’]+(?:[ \t]+[A-Z][\w\'’]+)?[ \t]+(?i:Hospital|Infirmary|Klinik|Hospital)\b',
    r'\b[A-Z][\w\-]+[ \t]+(?:UMC|MC|Medical\s+Center|Ziekenhuis|Hospital|Infirmary)\b',
]

# 10. Date (tutte: di ricovero, esame, controllo)
DATE_PATTERNS = [
    r'(?<![\d/.,])\d{1,2}[\/\-\.]\d{1,2}[\/\-\.](?:19|20)?\d{2}(?![\d/]|\.\d)',  # 12/03/2024, 12.03.24
    r'(?i)\b\d{1,2}°?\s+' + _MONTHS_IT + r'\s+\d{2,4}\b',          # 12 marzo 1985
    r'(?i)\b' + _MONTHS_IT + r'\s+(?:19|20)\d{2}\b',                 # marzo 2024
    r'(?i)\b' + _MONTHS_EN + r'\s+\d{1,2},?\s+\d{4}\b',            # March 12, 1985
    # "3 September 2023", "14. März 2024", "12 de mayo de 2026", "13 marca 2023", "1er mars 2024"
    r'(?i)\b\d{1,2}(?:er|st|nd|rd|th|º|\.)?\s+(?:de\s+)?' + _MONTHS_EU + r'\.?\s+(?:de\s+)?(?:19|20)\d{2}\b',
    r'(?i)\b' + _MONTHS_EU + r'\s+(?:de\s+)?(?:19|20)\d{2}\b',          # "März 2024", "mayo de 2024"
    r'\b(?:19|20)\d{2}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2})?)?\b',  # data ISO
    # giorno e mese senza anno, con una parola che la introduce: "dal 01/11", "fino al 7/12";
    # non le frazioni di dose ("il 1/2 cp")
    r'(?i)\b(?:dal|dall\'|al|del|il|fino\s+al|entro\s+il|in\s+data|data)\s+(?P<v>(?:0?[1-9]|[12]\d|3[01])[/.\-](?:0?[1-9]|1[0-2]))'
    r'(?![\d/.\-]|,\d)(?!\s*(?:cp|cpr|compress\w*|fl|fiale?|dose|della|delle|di|del)\b)',
]

# Categoria -> livello minimo di sensibilita' che la attiva.
# Nessuna scala di sensibilita': ogni categoria e' sempre attiva. Il dizionario
# resta per compatibilita' con il codice che lo consulta.
CATEGORY_LEVELS: Dict[str, int] = {
    "Personalizzati": 1,
    "ID ufficiali": 1,
    "Nome paziente": 1,
    "Ricorrenze nominativo": 1,
    "Data di nascita": 1,
    "Contatti": 1,
    "Dati bancari": 1,
    "Identificativi clinici": 1,
    "Provenienza": 1,
    "Medici": 1,
    "Personale sanitario": 1,
    "Struttura sanitaria": 1,
    "Date": 1,
    "Documenti": 1,
    "Persone": 1,
}

# Categorie che l'utente puo' escludere dalle impostazioni (tutte attive per
# impostazione predefinita). "Personalizzati" (lista «Rimuovi sempre») resta sempre attiva.
CONTROL_CATEGORIES: Dict[str, str] = {
    "Nome paziente": "Nome e cognome del paziente, ovunque compaiano",
    "Persone": "Familiari, caregiver e altre persone citate",
    "Medici": "Medici (firme, refertanti, MMG)",
    "Personale sanitario": "Infermieri, tecnici, operatori",
    "ID ufficiali": "Codice fiscale, tessera sanitaria, STP/ENI, passaporto",
    "Identificativi clinici": "Nosologico, cartella, accettazione, ricetta, campione",
    "Documenti": "Numeri di documento e firme digitali",
    "Data di nascita": "Data e luogo di nascita, età oltre gli 89 anni",
    "Date": "Altre date (ricovero, esami, visite)",
    "Contatti": "Telefono, email, indirizzo, CAP e comune di residenza",
    "Dati bancari": "IBAN e carte",
    "Provenienza": "Nazionalità e luogo di provenienza",
    "Struttura sanitaria": "Nome di ospedali, ASL e reparti",
    "Immagini e loghi": "Immagini nei PDF: loghi, timbri, firme scansionate, codici a barre e QR, foto",
}

_excl_cache: Dict[str, object] = {"mtime": None, "value": frozenset()}


def excluded_categories() -> frozenset:
    """Categorie escluse nelle impostazioni (lette di nuovo solo se il file cambia)."""
    try:
        import clin_settings
        mtime = clin_settings.PATH.stat().st_mtime if clin_settings.PATH.exists() else 0
        if mtime != _excl_cache["mtime"]:
            raw = clin_settings.load().get("categorie_escluse") or []
            _excl_cache["value"] = frozenset(c for c in raw if c in CONTROL_CATEGORIES)
            _excl_cache["mtime"] = mtime
    except Exception:
        return frozenset()
    return _excl_cache["value"]  # type: ignore[return-value]


# --------------------------------------------------------------------------
# Regole costruite sui vocaboli di 40 lingue europee (clin_lingue.py)
# --------------------------------------------------------------------------
def _alt(words, cs=False):
    """Alternativa regex di parole (dalla piu' lunga), con confini di parola Unicode."""
    ws = sorted({w.strip() for w in words if w and w.strip()}, key=len, reverse=True)
    body = "|".join(re.escape(w).replace(r"\ ", r"\s+") for w in ws)
    return (r"(?-i:(?:" + body + r"))") if cs else (r"(?i:(?:" + body + r"))")


def _multilingual_rules() -> None:
    try:
        from clin_lingue import LINGUE
    except ImportError:  # pragma: no cover - modulo facoltativo
        return
    get = lambda key: [w for d in LINGUE.values() for w in d.get(key, [])]
    months = _alt(get("mesi"))
    name = r"(?-i:" + _CAP_NAME + r")"
    # nome dopo un'etichetta con i due punti: anche tutto maiuscolo, "COGNOME, Nome" o in minuscolo
    any_name = (r"(?P<v>[" + _LETTER + r"][" + _LETTER + r"'’\-]+(?:,?[ \t]+(?:" + _PARTICLE + r"[ \t]+){0,2}"
                r"[" + _LETTER + r"][" + _LETTER + r"'’\-]+){0,3})")
    DATE_PATTERNS.extend([
        r'(?<![\w])\d{1,2}\.?\s+(?:de\s+|d[\'’]\s*|of\s+)?' + months + r'\s+(?:de\s+)?(?:19|20)\d{2}(?:\s*(?:г\.|р\.|m\.|\.))?',
        r'(?<![\w])(?:19|20)\d{2}\.?\s+(?:m\.\s+|gada\s+)?(?:\d{1,2}\.\s+)?' + months + r'(?:\s+\d{1,2}\.?(?:\s*d\.)?)?',
        # basco: il mese si declina ("martxoak", "martxoaren"): si cerca la radice
        r'(?<![\w])(?:19|20)\d{2}(?:ko|\.)?\s+' + _alt([m[:-2] if m.endswith("ak") else m.rstrip("k")
                                                         for m in LINGUE.get("eu", {}).get("mesi", [])]) + r'\w{0,5}\s+\d{1,2}',
    ])
    DOCTOR_PATTERNS.append(r'(?<![\w.])(?<!\d\s)' + _alt(get("titoli_medico"), cs=True) + r'\s+(?P<v>' + name + r')')
    PATIENT_LABEL_PATTERNS.extend([
        r'(?<![\w])' + _alt(get("etichette_paziente")) + r'(?:\s*/\s*\w{1,4})?\s*:\s*(?:' + _alt(get("titoli_paziente"), cs=True) + r'\s+)?' + any_name,
        # mai dopo un numero: "1 g. Hb" e' un dosaggio, non "signor Hb"
        r'(?<![\w.])(?<!\d\s)' + _alt(get("titoli_paziente"), cs=True) + r'\s+(?P<v>' + name + r')',
    ])
    DOB_PATTERNS.append(r'(?<![\w])' + _alt(get("etichette_nascita")) + r'\s*[:]?\s*(?P<v>\d{1,4}[./\-]\d{1,2}[./\-]\d{2,4}|\d{1,2}\.?\s+\S+\s+\d{4})')
    # contatti: "Contatto (figlio/a): Nome", "Persona de contacto (cónyuge): Nombre", "(tutore legale): Nome"
    rel = _alt(get("parentela") + get("contatto"))
    PERSON_CONTEXT_PATTERNS.extend([
        r'(?<![\w])' + _alt(get("contatto")) + r'[^\n:()]{0,25}\([^)\n]{1,40}\)\s*:\s*' + any_name,
        r'\(\s*' + rel + r'\s*\)\s*:\s*' + any_name,
        r'(?<![\w])(?i:CC|Cc|c\.c\.)\s*:\s*(?P<v>' + name + r')',
    ])


_multilingual_rules()

# Identificativi in forma di codice: lettere, separatori e almeno 5 cifre di seguito
# ("KH-23-869672-G", "SDO/2023/176329", "N.2023/298603-A", "NOS24/531196", "MRN-2023-90385A").
# I codici ICD ("C18.9", "G20") e i dosaggi non hanno 5 cifre consecutive.
# posto letto: con reparto e data identifica il paziente; nei fogli e' gia' un identificativo clinico (IDC)
RECORD_PATTERNS.append(
    r'(?i)\b(?:posto\s+letto|letto|p\.\s?l\.)\s*(?:n\.?|nr\.?|n[°º])?\s*(?P<v>\d{1,3}[A-Za-z]?)\b'
    r'(?!\s*(?:giorni|gg|ore|h|ml|mg|kg|%|volte))'
)
RECORD_PATTERNS.append(
    r'(?<![\w./\-])[A-Z]{1,5}(?:[.\-/]|(?=\d))(?:\d{2,4}[.\-/])?\d{5,8}[A-Z]?(?:[.\-/][A-Z0-9]{1,2})?(?![\w/])'
)
# "COGNOME, Nome": cognome tutto maiuscolo, virgola, nome con l'iniziale maiuscola
_ACRONYMS = r"(?!(?:ECG|EKG|TAC|TC|RM|RMN|MRI|CT|NYHA|BMI|BPCO|COPD|HIV|HCV|HBV|PCR|VES|INR|ICD|DRG|ASA|PA|FC|SAT|EGA|ECO|RX|ICU|PS|UO|UOC|SOR|OR|ER|AIDS|COVID)\b)"
_SURNAME_COMMA = (
    r'(?<![\w])(?P<v>' + _ACRONYMS + r'[' + _UP + r']{3,}(?:[ \-\'’][' + _UP + r']{2,}){0,2},[ \t]+[' + _UP + r'][' + _LETTER + r'\'’\-]+(?:[ \t]+[' + _UP + r'][' + _LETTER + r'\'’\-]+)?)'
)
PATIENT_LABEL_PATTERNS.append(_SURNAME_COMMA)


_PATTERN_GROUPS: List[Tuple[str, List[str], int]] = [
    ("ID ufficiali", OFFICIAL_ID_PATTERNS, 2),
    ("Nome paziente", PATIENT_LABEL_PATTERNS, 2),
    ("Persone", PERSON_CONTEXT_PATTERNS, 2),
    ("Data di nascita", DOB_PATTERNS, 2),
    ("Contatti", CONTACT_PATTERNS, 2),
    ("Dati bancari", FINANCIAL_PATTERNS, 8),
    ("Identificativi clinici", RECORD_PATTERNS, 2),
    ("Provenienza", ORIGIN_PATTERNS, 2),
    ("Medici", DOCTOR_PATTERNS, 3),
    ("Personale sanitario", PERSONNEL_PATTERNS, 2),
    ("Struttura sanitaria", HOSPITAL_PATTERNS, 3),
    ("Date", DATE_PATTERNS, 4),
    ("Documenti", DOCUMENT_PATTERNS, 5),
]

LEVEL_DESCRIPTIONS: Dict[int, str] = {
    1: "Solo liste personalizzate e ID ufficiali (Codice Fiscale, passaporto, tessera sanitaria).",
    2: "Aggiunge nome e cognome del paziente (tutte le lingue) e ogni loro ricorrenza nel documento.",
    3: "Aggiunge date di nascita, eta' e dati anagrafici.",
    4: "Aggiunge telefoni, email, indirizzi di residenza e coordinate bancarie.",
    5: "Aggiunge numeri di cartella clinica, nosologici e ID di accettazione.",
    6: "Aggiunge provenienza, nazionalita' e reparti di origine.",
    7: "Aggiunge medici refertatori, esaminatori e dirigenti medici.",
    8: "Aggiunge operatori, infermieri e personale sanitario.",
    9: "Aggiunge nomi di ospedali, IRCCS, ASL e strutture sanitarie.",
    10: "Scansione massima: intestazioni, pie' di pagina, date e recapiti isolati.",
}

# Colore evidenziazione usato dall'anteprima per ogni categoria (RGB 0-255).
CATEGORY_COLORS: Dict[str, Tuple[int, int, int]] = {
    "Personalizzati": (220, 38, 38),
    "ID ufficiali": (217, 70, 239),
    "Nome paziente": (239, 68, 68),
    "Ricorrenze nominativo": (225, 29, 72),
    "Data di nascita": (249, 115, 22),
    "Contatti": (14, 165, 233),
    "Dati bancari": (6, 182, 212),
    "Identificativi clinici": (168, 85, 247),
    "Provenienza": (234, 179, 8),
    "Medici": (34, 197, 94),
    "Personale sanitario": (16, 185, 129),
    "Struttura sanitaria": (100, 116, 139),
    "Date": (120, 113, 108),
    "Documenti": (192, 38, 211),
    "Persone": (244, 63, 94),
    "Immagini e loghi": (148, 163, 184),
}

# Compilazione anticipata: evita di ricompilare i pattern per ogni pagina.
_COMPILED_GROUPS: List[Tuple[str, List[re.Pattern], int]] = [
    (name, [re.compile(p) for p in pats], min_len)
    for name, pats, min_len in _PATTERN_GROUPS
]

_STRIP_CHARS = " .,;:()[]{}\"'«»<>!/?* "

# Riga composta solo da 2-4 nomi propri (usata dalla scansione profonda).
_PROPER_NAME_LINE = re.compile(
    r'^(?:[A-ZÀ-ÖØ-ß\'][A-Za-zÀ-ÖØ-öø-ÿ\']+\s*){2,4}$'
)


# --------------------------------------------------------------------------
# Strutture dati
# --------------------------------------------------------------------------
@dataclass
class Detection:
    """Una singola corrispondenza individuata su una pagina."""
    text: str
    category: str
    page_index: int
    rects: List["fitz.Rect"] = field(default_factory=list)

    @property
    def color(self) -> Tuple[int, int, int]:
        return CATEGORY_COLORS.get(self.category, (239, 68, 68))


@dataclass
class FileResult:
    """Esito dell'elaborazione di un singolo PDF."""
    input_path: Path
    output_path: Optional[Path] = None
    redactions: int = 0
    pages: int = 0
    pages_without_text: List[int] = field(default_factory=list)
    per_category: Dict[str, int] = field(default_factory=dict)
    warnings: List[str] = field(default_factory=list)
    error: Optional[str] = None
    skipped: bool = False
    # nominativi individuati nel documento: restano in memoria, servono a
    # ripulire il nome del file di output
    detected_names: List[str] = field(default_factory=list, repr=False)
    distinti: Set[str] = field(default_factory=set, repr=False)   # dati diversi coperti: se ne conta solo il numero
    durata: int = 0      # millisecondi

    @property
    def ok(self) -> bool:
        return self.error is None and not self.skipped


@dataclass
class BatchResult:
    """Esito complessivo di un lotto."""
    results: List[FileResult] = field(default_factory=list)
    cancelled: bool = False

    @property
    def processed(self) -> int:
        return sum(1 for r in self.results if r.ok)

    @property
    def failed(self) -> List[FileResult]:
        return [r for r in self.results if r.error]

    @property
    def total_redactions(self) -> int:
        return sum(r.redactions for r in self.results)

    @property
    def warnings(self) -> List[Tuple[Path, str]]:
        out: List[Tuple[Path, str]] = []
        for r in self.results:
            for w in r.warnings:
                out.append((r.input_path, w))
        return out


# --------------------------------------------------------------------------
# Utility di parsing degli elenchi utente
# --------------------------------------------------------------------------
def parse_text_lines(raw_text: str) -> List[str]:
    """
    Espande l'input utente in bersagli di ricerca distinti.

    Ogni riga viene mantenuta intera e, se composta da piu' parole, viene
    scomposta anche nelle singole parole e nelle coppie contigue: cosi'
    "MARIO ROSSI" oscura anche "MARIO" e "ROSSI" presi singolarmente.
    Usato per la lista "Rimuovi sempre".
    """
    targets = set()
    for line in raw_text.splitlines():
        line_str = line.strip()
        if not line_str:
            continue
        targets.add(line_str)
        words = line_str.split()
        if len(words) > 1:
            for w in words:
                w_clean = w.strip()
                if len(w_clean) >= 3 and not w_clean.isdigit():
                    targets.add(w_clean)
            for i in range(len(words) - 1):
                targets.add(f"{words[i]} {words[i+1]}")
    # I bersagli piu' lunghi vanno provati per primi.
    return sorted(targets, key=len, reverse=True)


def parse_lines_exact(raw_text: str) -> List[str]:
    """
    Restituisce le righe non vuote senza scomporle.

    Usato per la whitelist: scomporre "Ospedale Pediatrico" in singole parole
    proteggerebbe anche occorrenze non volute di "Ospedale".
    """
    seen = []
    for line in raw_text.splitlines():
        s = line.strip()
        if s and s not in seen:
            seen.append(s)
    return sorted(seen, key=len, reverse=True)


# --------------------------------------------------------------------------
# Indicizzazione del testo di pagina
# --------------------------------------------------------------------------
@dataclass
class _WordSpan:
    start: int
    end: int
    rect: "fitz.Rect"
    line_key: Tuple[int, int]


class _PageIndex:
    """
    Ricostruisce il testo della pagina a partire dalle singole parole e
    mantiene la corrispondenza carattere -> rettangolo.
    """

    def __init__(self, page: "fitz.Page", words: Optional[list] = None):
        self.spans: List[_WordSpan] = []
        parts: List[str] = []
        pos = 0
        if words is None:  # parole gia' lette dall'OCR, altrimenti il testo nativo
            try:
                words = page.get_text("words", sort=True)
            except Exception:
                words = page.get_text("words")

        lines: Dict[Tuple[int, int], List[tuple]] = {}
        order: List[Tuple[int, int]] = []
        for w in words:
            key = (w[5], w[6])
            if key not in lines:
                lines[key] = []
                order.append(key)
            lines[key].append(w)

        for i, key in enumerate(order):
            if i > 0:
                parts.append("\n")
                pos += 1
            for j, w in enumerate(lines[key]):
                if j > 0:
                    parts.append(" ")
                    pos += 1
                text = w[4]
                self.spans.append(
                    _WordSpan(pos, pos + len(text), fitz.Rect(w[0], w[1], w[2], w[3]), key)
                )
                parts.append(text)
                pos += len(text)

        self.text: str = "".join(parts)

    def __bool__(self) -> bool:
        return bool(self.text.strip())

    def words_in(self, start: int, end: int) -> List[_WordSpan]:
        """Parole che si sovrappongono all'intervallo di caratteri indicato."""
        return [s for s in self.spans if s.start < end and s.end > start]

    def rects_for(self, start: int, end: int, protected: Sequence[Tuple[int, int]] = ()) -> List["fitz.Rect"]:
        """
        Rettangoli che coprono l'intervallo, raggruppati per riga.
        Le parole che ricadono in un intervallo protetto vengono escluse.
        """
        selected = []
        for s in self.words_in(start, end):
            if any(s.start < pe and s.end > ps for ps, pe in protected):
                continue
            selected.append(s)
        if not selected:
            return []

        rects: List[fitz.Rect] = []
        current: Optional[fitz.Rect] = None
        current_key: Optional[Tuple[int, int]] = None
        prev_end: Optional[int] = None
        for s in selected:
            contiguous = (
                current is not None
                and s.line_key == current_key
                and prev_end is not None
                and s.start - prev_end <= 1
            )
            if contiguous:
                current |= s.rect  # type: ignore[operator]
            else:
                if current is not None:
                    rects.append(current)
                current = fitz.Rect(s.rect)
                current_key = s.line_key
            prev_end = s.end
        if current is not None:
            rects.append(current)
        return rects

    def line_bounds(self) -> List[Tuple[int, int, "fitz.Rect", str]]:
        """Elenco di (start, end, rect, testo) per ogni riga della pagina."""
        out: List[Tuple[int, int, fitz.Rect, str]] = []
        current_key = None
        buf: List[_WordSpan] = []
        for s in self.spans:
            if current_key is None or s.line_key == current_key:
                buf.append(s)
                current_key = s.line_key
                continue
            out.append(self._pack_line(buf))
            buf = [s]
            current_key = s.line_key
        if buf:
            out.append(self._pack_line(buf))
        return out

    def _pack_line(self, buf: List[_WordSpan]) -> Tuple[int, int, "fitz.Rect", str]:
        rect = fitz.Rect(buf[0].rect)
        for s in buf[1:]:
            rect |= s.rect
        return buf[0].start, buf[-1].end, rect, self.text[buf[0].start:buf[-1].end]


_CLIN_CODE_RX = re.compile(r"\b(?:PAZ|ID|IDC|MED|OPE|PER|DOC|STR)-\d{4,}\b|\[[A-Z_]+_\d+\]")


# Microrganismi (genere e specie): non sono mai nomi di persona, anche se un modello li scambia per tali
# («Chlamydophila pneumoniae», «Moraxella catarrhalis»). Generi clinici noti e suffissi tipici dei generi;
# "-ella" solo nell'elenco, perche' e' anche la desinenza di nomi propri (Antonella, Graziella).
_GENERA = (
    "Abiotrophia Achromobacter Acinetobacter Actinomyces Aeromonas Alcaligenes Anaplasma Ascaris Aspergillus "
    "Babesia Bacillus Bacteroides Bartonella Bifidobacterium Blastomyces Bordetella Borrelia Brucella Burkholderia "
    "Campylobacter Candida Capnocytophaga Chlamydia Chlamydophila Chryseobacterium Citrobacter Clostridioides "
    "Clostridium Coccidioides Corynebacterium Coxiella Cryptococcus Cryptosporidium Cutibacterium Echinococcus "
    "Ehrlichia Eikenella Elizabethkingia Entamoeba Enterobacter Enterobius Enterococcus Epidermophyton Escherichia "
    "Francisella Fusarium Fusobacterium Gardnerella Gemella Giardia Granulicatella Haemophilus Helicobacter "
    "Histoplasma Kingella Klebsiella Lactobacillus Legionella Leishmania Leptospira Listeria Malassezia Microsporum "
    "Moraxella Morganella Mucor Mycobacterium Mycoplasma Neisseria Nocardia Pasteurella Pediococcus Plasmodium "
    "Pneumocystis Prevotella Propionibacterium Proteus Providencia Pseudomonas Ralstonia Rhizopus Rickettsia Rothia "
    "Salmonella Scedosporium Schistosoma Serratia Shigella Sphingomonas Sporothrix Staphylococcus "
    "Stenotrophomonas Streptococcus Strongyloides Taenia Toxocara Toxoplasma Treponema Trichomonas Trichophyton "
    "Tropheryma Trypanosoma Ureaplasma Veillonella Vibrio Yersinia"
).split()
_MICROBE_RX = re.compile(
    # generi che sono anche nomi di persona («Candida Rossi»): solo con la specie («Candida albicans»)
    r"\b(?:Candida|Gemella|Rothia|CANDIDA)\s+(?:spp?\.|[a-z]{4,}|[A-Z]{4,})\b"
    r"|\b(?:(?i:" + "|".join(g for g in _GENERA if g not in ("Candida", "Gemella", "Rothia"))
    + r")|[A-Z][a-z]+(?:coccus|cocci|bacter|bacterium|bacillus|monas|plasma|"
    r"myces|virus|phila|philus|sporum))\b(?:\s+(?:spp?\.|[a-z]{3,}|[A-Z]{4,}\b))?"
    r"|\b[A-Z]\.\s?[a-z]{4,}\b(?=\s*(?:[,;.)]|$|\s(?:resistente|sensibile|positiv|negativ|isolat|ESBL|KPC|MRSA)))"   # "K. pneumoniae"
)


def _protected_spans(text: str, whitelist: Sequence[str]) -> List[Tuple[int, int]]:
    """Intervalli di caratteri da non oscurare mai (whitelist)."""
    # codici e segnaposto di Clin: un documento gia' pseudonimizzato ripassato resta identico
    spans: List[Tuple[int, int]] = [m.span() for m in _CLIN_CODE_RX.finditer(text)]
    spans += [m.span() for m in _MICROBE_RX.finditer(text)]
    for term in whitelist:
        term = term.strip()
        if not term:
            continue
        pattern = re.escape(term)
        if term[0].isalnum():
            pattern = r'\b' + pattern
        if term[-1].isalnum():
            pattern = pattern + r'\b'
        try:
            rx = re.compile(pattern, re.IGNORECASE)
        except re.error:
            continue
        for m in rx.finditer(text):
            spans.append((m.start(), m.end()))
    return spans


def _value_bounds(text: str, start: int, end: int, max_len: int = 90) -> Tuple[int, int]:
    """
    Normalizza l'intervallo del valore di una coppia etichetta-valore.

    Se l'etichetta chiude la riga ed il valore prosegue su quella successiva
    (impaginazione tipica dei referti a colonne) l'intervallo viene spostato
    sulla riga sotto; in ogni caso il valore si ferma a fine riga e non supera
    `max_len` caratteri, per evitare che un pattern goloso inghiotta l'intero
    paragrafo.
    """
    seg = text[start:end]
    lead = len(seg) - len(seg.lstrip())
    if "\n" in seg[:lead]:
        start = start + seg.index("\n") + 1
        while start < end and text[start] in " \t":
            start += 1
    nl = text.find("\n", start, end)
    if nl != -1:
        end = nl
    if end - start > max_len:
        end = start + max_len
    return start, max(start, end)


def _iban_ok(raw: str) -> bool:
    """Controllo mod-97 (ISO 13616) dell'IBAN."""
    iban = re.sub(r'\s', '', raw).upper()
    if not (15 <= len(iban) <= 34) or not iban[:2].isalpha() or not iban[2:4].isdigit():
        return False
    moved = iban[4:] + iban[:4]
    try:
        return int("".join(str(int(c, 36)) for c in moved)) % 97 == 1
    except ValueError:
        return False


_CF_ODD = dict(zip("0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ",
                   [1, 0, 5, 7, 9, 13, 15, 17, 19, 21] +
                   [1, 0, 5, 7, 9, 13, 15, 17, 19, 21, 2, 4, 18, 20, 11, 3, 6, 8, 12, 14, 16,
                    10, 22, 25, 24, 23]))


def cf_ok(cf: str) -> bool:
    """Carattere di controllo del codice fiscale (valido anche per l'omocodia)."""
    cf = cf.upper()
    if len(cf) != 16 or not cf.isalnum():
        return False
    total = 0
    for i, ch in enumerate(cf[:15]):
        if i % 2 == 0:
            total += _CF_ODD[ch]
        else:
            total += int(ch) if ch.isdigit() else ord(ch) - 65
    return chr(65 + total % 26) == cf[15]


def piva_ok(piva: str) -> bool:
    """Controllo della partita IVA italiana (11 cifre)."""
    if len(piva) != 11 or not piva.isdigit() or piva == "0" * 11:
        return False
    total = 0
    for i, ch in enumerate(piva[:10]):
        d = int(ch)
        if i % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return (10 - total % 10) % 10 == int(piva[10])


def _luhn_ok(digits: str) -> bool:
    total, alt = 0, False
    for ch in reversed(digits):
        if not ch.isdigit():
            return False
        d = int(ch)
        if alt:
            d *= 2
            if d > 9:
                d -= 9
        total += d
        alt = not alt
    return total % 10 == 0


# --------------------------------------------------------------------------
# Analisi del testo (indipendente dal formato)
# --------------------------------------------------------------------------
@dataclass
class TextMatch:
    """Corrispondenza individuata su una porzione di testo."""
    start: int
    end: int
    category: str
    text: str = ""


# tipi proposti dal modello locale (clin_llm.entities) -> categoria di Clin
_MODEL_CATEGORIES = {"PERSONA": "Persone", "STRUTTURA": "Struttura sanitaria", "CARTELLA": "Identificativi clinici",
                     "ID": "ID ufficiali", "DOCUMENTO": "Documenti"}


# --- Strada o linguaggio clinico? ---------------------------------------------------------------------------------
# Le maiuscole non dicono nulla: nei referti sono casuali. Contano le parole, cio' che c'e' prima e cio' che segue.
_STREET_RULES = {p for p in CONTACT_PATTERNS if _STREET_LOW in p or p.startswith(r'\b' + _STREET_TYPES)}
# parole che sono strade ma anche parole comuni: «in corso», «campo visivo», «strada», «salita», «galleria»
_AMBIGUOUS_STREET = re.compile(r"(?i)^(?:corso|largo|campo|strada|salita|discesa|traversa|galleria|borgo|frazione|v\.)(?!\w)")
_VIA_CLINICA = re.compile(r"""(?ix)^(?:via|v\.)\s+(?:per\s+)?(?:orale|os|e\.?v\.?|i\.?m\.?|s\.?c\.?|endovenosa|intravenosa|venosa|arteriosa|intramuscolare|
    sottocutanea|intradermica|rettale|vaginale|sublinguale|buccale|nasale|oftalmica|auricolare|inalatoria|topica|transdermica|cutanea|percutanea|
    parenterale|enterale|intratecale|epidurale|peridurale|intraossea|intraperitoneale|intravescicale|aere[ae]|bilia?r[ei]|urinari[ae]|digestiv[ae]|
    transfemorale|femorale|radiale|transradiale|laparoscopica|laparotomica|endoscopica|transvaginale|transuretrale|ematica|linfatica|
    telefonica|telefono|e-?mail|mail|pec|fax|web|posta\s+elettronica|internet|
    preventiva|cautelativa|precauzionale|definitiva|provvisoria|prioritaria|eccezionale|empirica|transitoria|libera)\b""")
_DOSE_DOPO = re.compile(r"""(?ix)^\s*(?:[.,]\d+)?\s*(?:mg|mcg|µg|ug|g|gr|kg|ml|cl|dl|l|ui|u\.i\.|u|unit\w*|meq|mmol|mmhg|bpm|cpr?|cps|compress\w*|capsul\w*|
    fial[ae]|fl|gtt|gocc\w*|puff|bust\w*|cerott\w*|supposta|volt[ae]|die|x|%|h|ore|giorn\w*|gg|settiman\w*|mes[ei]|ann[io]|cicl\w*|episod\w*|/\s*(?:\d|die|h|kg))(?![^\W\d_])
    |^[.,]\d""")
_LUOGO_PRIMA = re.compile(r"(?i)(?:resident\w*|residenza|abit\w+|domicili\w*|indirizzo|recapito|ubicat\w*|sede|sito|sita)\b[^\n.;]{0,30}$")
_LUOGO_DOPO = re.compile(r"^[ \t]*[,\-–(]?[ \t]*\d{5}\b")


def _not_street(text: str, m: "re.Match") -> bool:
    """Vero se «corso …», «via …» e' linguaggio clinico («in corso bisoprololo 2,5 mg», «per via orale 2») e non un indirizzo."""
    import clin_llm
    trovato, prima, dopo = m.group(0), text[max(0, m.start() - 60):m.start()], text[m.end():m.end() + 24]
    if _LUOGO_PRIMA.search(prima) or _LUOGO_DOPO.match(dopo):
        return False
    if _VIA_CLINICA.match(trovato) or (re.search(r"(?i)\bper\s+$", prima) and re.match(r"(?i)via\s+(?:d[ei]|de[il]|dell[aeo']|degli)\b", trovato)):
        return True                                                    # «per via orale», «per via della febbre 39»
    if _DOSE_DOPO.match(dopo) and trovato[-1:].isdigit():
        return True
    return bool(_AMBIGUOUS_STREET.match(trovato)) and any(
        clin_llm.clinical_term(w) for w in re.findall(r"[^\W\d_]{3,}", trovato)[1:])


# Copiando da una pagina web l'etichetta resta attaccata al nome («OperatoreRossi Anna»): si cerca come se ci fosse lo spazio.
_ATTACCATE = re.compile(
    r"(?<![^\W\d_])(?:"
    r"(?i:(?:operat(?:or[ei]|rice)|medic[oi]|infermier[aei]|pazient[ei]|assistit[oa]|utente|cognome|nome|nominativo|dottor(?:e|essa)|"
    r"refertatore|esaminatore|firmatario|firmato\s+da|validato\s+da|compilato\s+da|eseguito\s+da|inserito\s+da|richiedente|richiesto\s+da|autore|"
    r"referente|coordinat(?:ore|rice)|ostetric[ao]|tecnico|chirurgo|anestesista|caposala|madre|padre|figli[oa]|moglie|marito|"
    r"residenza|indirizzo|telefono|cellulare|nat[oa]\s+(?:a|il)|operator|patient(?:in)?|name|surname|doctor|physician|nurse|"
    r"nom|prénom|médecin|infirmi(?:er|ère)|arzt|ärztin|nachname|vorname))(?<=[a-zà-ÿ])(?=[A-ZÀ-ÖØ-Þ]|\d)"
    r"|(?:OPERATORE|OPERATRICE|MEDICO|INFERMIER[AE]|PAZIENTE|COGNOME|NOME)(?=[A-ZÀ-ÖØ-Þ][a-zà-ÿ])"
    r"|(?:OPERATORE|OPERATRICE|INFERMIER[AE]|PAZIENTE|COGNOME)(?=[A-ZÀ-ÖØ-Þ]{3})"
    r")")


# Nomi di battesimo frequenti, senza quelli che sono anche parole comuni (Rosa, Massimo, Vittoria, Grazia...): servono dove il
# modello non c'e' (app web senza estensione). Non bastano da soli: contano in una riga fatta solo di 2-4 parole maiuscole.
_NOMI_PROPRI = frozenset("""
abramo achille adele adelaide adelina adriana adriano agata agnese agostino alberta alberto aldo alessandra alessandro alessia alessio alfio alfonso alfredo alice alina amalia ambra amedeo amelia
amina ana anastasia andrea andreina angela angelica angelina angiolina anita anna annalisa annamaria annarita antonella antonia antonietta antonina antonino antonio armando arianna arnaldo aron arturo assunta attilio augusto aurelia aurelio
barbara bartolomeo beatrice beniamino benedetta bernardo bruno camilla carla carlo carlotta carmela carmelo carmen carmine carolina caterina catia cecilia cesare chiara cinzia clara claudia claudio corrado cosimo cristian cristiana cristiano cristina
damiano daniela daniele danilo daria dario davide debora deborah denis denise diana diego domenica domenico donatella donato edoardo elena eleonora eliana elio elisa elisabetta eloisa elsa emanuela emanuele emilia emiliano emilio emma enrica enrico enza enzo ermanno ernesto ester ettore eugenia eugenio eva
fabiana fabio fabiola fabrizia fabrizio fatima fausto federica federico ferdinando fernando filippo filomena fiorella fiorenza flavia flavio francesca francesco franco fulvio gabriele gabriella gaetano gaia gennaro gerardo giacomo giada gianfranco gianluca gianluigi gianmarco gianna gianni gianpaolo gilberto gina ginevra gino gioacchino gioele giorgia giorgio giovanna giovanni giuditta giulia giuliana giuliano giulio giuseppa giuseppe giuseppina greta guglielmo guido
ignazio ilaria ilario ilenia immacolata ines iolanda irene irina isabella ivan ivana ivano jacopo jessica katia lara laura leonardo leonora lidia liliana lina linda lino lisa livia livio loredana lorena lorenza lorenzo luana luca lucia luciana luciano lucio lucrezia ludovica ludovico luigi luigia luigina luisa
maddalena manuela manuel mara marcella marcello marco margherita maria marianna mariangela mariella mario marisa marta martina martino matilde matteo mattia maura maurizio mauro melissa micaela michela michele milena mirella miriam mirko moira monica nadia natale natalia nicola nicole nicolo nicoletta nicolò nina nino noemi nunzia
olga olivia omar oreste orazio oscar ottavio pamela paola paolo pasquale patrizia patrizio piera piero pierluigi pietro raffaele raffaella ramona rebecca renata renato riccardo rita roberta roberto rocco romina rosalba rosalia rosanna rosaria rosario rosetta rossana rossella ruggero
sabina sabrina salvatore samanta samuel samuele sandra sandro sara saverio sebastiano sergio silvana silvano silvia silvio simona simone sofia sonia stefania stefano susanna tania teresa tiziana tiziano tobia tommaso umberto ugo valentina valentino valeria valerio vanessa veronica vincenza vincenzo virginia vito viviana walter wanda yuri
ahmed fatou hassan ibrahim karim khadija mehdi mohamed mohammed mustafa omar rachid said samir youssef elena ioana mihai olena oksana svetlana
alain alexandre amélie antoine aurélie bernard catherine cédric céline christophe claire didier dominique élodie émilie éric françois françoise frédéric guillaume hélène isabelle jacques jean jérôme julie julien laurent marie mathieu michel monique nathalie nicolas olivier patrick philippe pierre sandrine sébastien sophie stéphane stéphanie sylvie thierry thomas valérie véronique virginie
andreas anja anke birgit christoph claudia dieter erika franziska fritz gerhard günter hans heike heinz helga helmut holger ingrid jens johannes jürgen katharina klaus kerstin manfred markus monika petra renate sabine stefan susanne thorsten ulrich ursula uwe werner wolfgang
amanda andrew anthony ashley brian charles christopher daniel david deborah donna edward elizabeth emily george jacob james jennifer john joseph joshua kenneth kevin margaret mary matthew melissa michael nancy patricia paul richard robert ronald ryan sandra sarah sharon steven susan timothy william
""".split())
_NON_PERSONA = frozenset("""via viale piazza piazzale corso largo vicolo strada contrada san santa sant santo santi villa casa palazzo istituto fondazione
    associazione scuola università sindrome morbo malattia segno test scala indice classificazione ospedali riuniti azienda presidio asl ats asst regione comune ps
    operatore operatrice utente paziente assistito assistita autore firmatario destinatario benvenuto benvenuta ciao esci home profilo nuovo nuova cerca apri chiudi salva stampa
    cute urina secrezione lesione diuresi emorragia sostanza espettorato feci voce anamnesi diagnosi""".split())
_MAIUSCOLA = r"(?:[A-ZÀ-ÖØ-Þ][a-zà-öø-ÿ]+(?:['’-][A-ZÀ-ÖØ-Þ]?[a-zà-öø-ÿ]+)?|[A-ZÀ-ÖØ-Þ]['’][A-ZÀ-ÖØ-Þ][A-Za-zÀ-ÖØ-öø-ÿ]+|[A-ZÀ-ÖØ-Þ]{2,}(?:['’-][A-ZÀ-ÖØ-Þ]+)*)"
_NATO = r"(?:\d{1,2}[/.\-]\d{1,2}[/.\-](?:19|20)\d\d)"
_ANNI = r"(?:\(?\d{1,3}[ \t]*(?:ann[oi]|mes[ei]|giorn[oi]|aa|years?|months?|ans|mois|jahre?|monate?)\b\)?)"
# Intestazione della cartella copiata dal gestionale: cognome e nome su una o due righe, poi data di nascita ed eta' (in qualunque ordine)
_INTESTAZIONE = re.compile(
    rf"(?m)^[ \t]*(?P<a>{_MAIUSCOLA}(?:[ \t]+{_MAIUSCOLA}){{0,3}})[ \t]*(?:\n[ \t]*(?P<b>{_MAIUSCOLA}(?:[ \t]+{_MAIUSCOLA}){{0,2}})[ \t]*)?"
    rf"(?:[\n\t ,(\-–]+(?:[MF]|[Mm]aschio|[Ff]emmina)\b)?[\n\t ,(\-–]+(?:(?:[Nn]at[oa]|NAT[OA])(?:[ \t]+(?:il|IL))?|[Dd]ata[ \t]+di[ \t]+nascita|DATA DI NASCITA)?[:\t ]*\n?[ \t]*(?:{_NATO}[)\n\t ,(\-–]+(?:[MF][\n\t ,(]+)?{_ANNI}|{_ANNI}[)\n\t ,(\-–]+(?:[MF][\n\t ,(]+)?(?:nat[oa] il )?{_NATO})")
_CASELLA = re.compile(rf"(?m)(?:^|(?<=\t))[ ]*(?P<v>{_MAIUSCOLA}(?:[ ]+{_MAIUSCOLA}){{1,3}})[ ]*(?=\t|$)")


def _nomi_dalla_schermata(text: str) -> List[Tuple[List[Tuple[int, int]], str, str]]:
    """Nomi riconoscibili solo da dove stanno: ([(inizio, fine)], categoria, nome intero)."""
    def comune(valore: str) -> bool:
        return any(p in _NAME_STOPWORDS or p in _ROLE_WORDS or p in _NON_PERSONA for p in re.split(r"[\s'’-]+", valore.lower()))
    out = []
    for m in _INTESTAZIONE.finditer(text):
        a, b = m.group("a"), m.group("b")
        if b and not comune(b) and " " in b.strip() and (comune(a) or " " in a.strip() or not all(p in _NOMI_PROPRI for p in b.lower().split())):
            parti = ["b"]                                  # «Configurazione / ROSSI MARIO»: la prima riga e' altro; «ROSSI / ANNA MARIA» e' un nome solo
        elif comune(a) or (b and comune(b)):
            continue
        else:
            parti = ["a", "b"] if b else ["a"]
        nome = " ".join(" ".join(m.group(p).split()) for p in parti)
        parole = nome.lower().split()
        if len(parole) > 1 and (any(p in _NOMI_PROPRI for p in parole) or not any(clin_llm.clinical_term(p) for p in parole)):   # «Emocromo Completo»
            out.append(([m.span(p) for p in parti], "Nome paziente", nome))
    for m in _CASELLA.finditer(text):
        v = m.group("v")
        if any(p in _NOMI_PROPRI for p in v.lower().split()) and not comune(v):
            out.append(([m.span("v")], "Persone", " ".join(v.split())))
    return out


def _stacca(text: str) -> Tuple[str, List[int]]:
    """Testo con lo spazio dopo le etichette attaccate e i punti (nel testo originale) in cui e' stato messo."""
    tagli = [m.end() for m in _ATTACCATE.finditer(text)]
    if not tagli:
        return text, []
    return " ".join(text[a:b] for a, b in zip([0] + tagli, tagli + [len(text)])), tagli


def find_matches(
    text: str,
    sensitivity_level: int = 5,
    explicit_targets: Optional[Sequence[str]] = None,
    keep_labels: bool = False,
    derived_targets: Optional[Sequence[str]] = None,
) -> List[TextMatch]:
    """
    Individua i dati sensibili in una stringa qualsiasi.

    E' il cuore condiviso del motore: la analisi dei PDF vi aggiunge la
    mappatura su rettangoli di pagina, quella dei fogli di calcolo la applica
    cella per cella. La whitelist non viene applicata qui: spetta al chiamante,
    che conosce la geometria dei propri dati.
    """
    if not text:
        return []
    staccato, tagli = _stacca(text)
    if tagli:
        messi = [t + i for i, t in enumerate(tagli)]      # dove stanno gli spazi aggiunti
        return [replace(m, start=m.start - bisect.bisect_left(messi, m.start), end=m.end - bisect.bisect_left(messi, m.end))
                for m in find_matches(staccato, sensitivity_level, explicit_targets, keep_labels, derived_targets)]
    level = max(MIN_LEVEL, min(int(sensitivity_level), MAX_LEVEL))
    matches: List[TextMatch] = []
    seen: set = set()

    def add(start: int, end: int, category: str, min_len: int = 2):
        # per eccesso: uno span che taglia una parola si allarga alla parola intera
        while start > 0 and text[start - 1].isalnum() and text[start].isalnum():
            start -= 1
        while end < len(text) and text[end].isalnum() and text[end - 1].isalnum():
            end += 1
        cleaned = text[start:end].strip()
        if len(cleaned.strip(_STRIP_CHARS)) < min_len:
            return
        key = (category, start, end)
        if key in seen:
            return
        seen.add(key)
        matches.append(TextMatch(start, end, category, " ".join(cleaned.split())))

    # --- Bersagli espliciti dell'utente (sempre attivi) -------------------
    for target in (explicit_targets or []):
        target = target.strip()
        if len(target) < 2:
            continue
        pattern = re.escape(target)
        if target[0].isalnum():
            pattern = r'\b' + pattern
        if target[-1].isalnum():
            pattern = pattern + r'\b'
        try:
            rx = re.compile(pattern, re.IGNORECASE)
        except re.error:
            continue
        for m in rx.finditer(text):
            add(m.start(), m.end(), "Personalizzati", min_len=1)

    # --- Nominativi gia' individuati altrove nel documento ---------------
    if derived_targets and level >= CATEGORY_LEVELS["Ricorrenze nominativo"]:
        for rx in _target_regexes(derived_targets, case_sensitive_short=True):
            for m in rx.finditer(text):
                add(m.start(), m.end(), "Ricorrenze nominativo", min_len=2)

    # --- Pattern per categoria -------------------------------------------
    for tratti, category, _ in _nomi_dalla_schermata(text):
        if level >= CATEGORY_LEVELS.get(category, MAX_LEVEL):
            for start, end in tratti:
                add(start, end, category)

    for category, patterns, min_len in _COMPILED_GROUPS:
        if level < CATEGORY_LEVELS.get(category, MAX_LEVEL):
            continue
        for rx in patterns:
            for m in rx.finditer(text):
                has_value = "v" in (rx.groupindex or {}) and m.group("v") is not None
                if rx.pattern in _STREET_RULES and _not_street(text, m):
                    continue
                if has_value and category in ("Nome paziente", "Persone", "Medici", "Personale sanitario") \
                        and _false_name(rx, m, text):
                    continue
                if has_value:
                    v_start, v_end = _value_bounds(text, *m.span("v"))
                    if _GIA_CODICE.match(text, v_start):             # «nato il [DATA_NASCITA_1]»: e' gia' coperto
                        continue
                    if v_end <= v_start:
                        continue
                    # Senza `keep_labels` viene oscurata anche l'etichetta: lo
                    # span parte dall'inizio della corrispondenza e puo' quindi
                    # attraversare l'a capo, coprendo entrambe le righe.
                    start, end = (v_start if keep_labels else m.start()), v_end
                else:
                    start, end = m.span()
                    nl = text.find("\n", start, end)
                    if nl != -1:
                        end = nl
                if category in ("Nome paziente", "Persone", "Medici", "Personale sanitario") and has_value:
                    end = _trim_name_end(text, v_start, end)
                    end = _fine_frase(text, v_start, end)
                    if end <= v_start:
                        continue
                elif has_value:
                    # "Nato il 10/12/1985  CF: RSS..." -> il valore si ferma
                    # all'etichetta successiva, che viene trattata a parte
                    nxt = (_NEXT_LABEL.search(text, v_start + 1, end)
                           or _SENTENCE_END.search(text, v_start + 1, end))
                    if nxt:
                        end = len(text[:nxt.start()].rstrip(" \t,;-"))
                        if end <= v_start:
                            continue
                raw = m.group(0)
                if has_value and category in ("Data di nascita", "Identificativi clinici", "ID ufficiali"):
                    # date e codici contengono cifre: "Codice fiscale  Data di nascita" in
                    # un'intestazione di tabella non e' un valore (il luogo di nascita si')
                    label = text[m.start():v_start].lower()
                    if not any(ch.isdigit() for ch in text[v_start:end]) and not (
                            category == "Data di nascita" and re.search(r"luogo|nat[oa]|comune|born", label)):
                        continue
                if category == "ID ufficiali" and not has_value and len(raw) == 16 and raw.isalnum():
                    # CF canonico: oscurato comunque; forma omocodica: solo se il
                    # carattere di controllo torna (evita falsi positivi)
                    if not raw[6:8].isdigit() or not raw[9:11].isdigit() or not raw[12:15].isdigit():
                        if not cf_ok(raw):
                            continue
                if category == "Dati bancari" and not has_value:
                    compact = re.sub(r"[\s\-.]", "", raw)
                    if compact.isdigit():
                        ok = piva_ok(compact) if len(compact) == 11 else (
                            13 <= len(compact) <= 19 and _luhn_ok(compact))
                    else:
                        ok = _iban_ok(raw)
                    if not ok:
                        continue  # sequenza plausibile ma con controllo non valido
                if category == "Nome paziente" and _KIN_BEFORE.search(text, max(0, m.start() - 40), m.start()):
                    add(start, end, "Persone", min_len)  # "la moglie, sig.ra Bianchi": familiare
                    continue
                add(start, end, category, min_len)

    # --- Profilo dell'ospedale: personale, sedi, campi dei suoi moduli -----
    for start, end, category in clin_ospedale.trova(text):
        add(start, end, category, 2)
    for start, end, category in clin_modelli.trova(text):      # tipi di documento insegnati dalla struttura
        add(start, end, category, 2)

    # --- Modello linguistico locale: nomi e indirizzi senza etichetta -----
    for value, kind in clin_llm.entities(text):
        category = _MODEL_CATEGORIES.get(kind, "Contatti")
        for rx in _target_regexes([value], case_sensitive_short=True):
            for m in rx.finditer(text):
                if category == "Persone" and clin_llm.is_eponym_at(text, m.start()):
                    continue  # "manovra di Giordano": termine clinico, non persona
                add(m.start(), m.end(), category, 2)

    # --- Parole chiave letterali delle strutture sanitarie ---------------
    if level >= CATEGORY_LEVELS["Struttura sanitaria"]:
        for kw in HOSPITAL_KEYWORDS:
            for m in re.finditer(r"(?<!\w)" + re.escape(kw) + r"(?!\w)", text, re.IGNORECASE):
                add(m.start(), m.end(), "Struttura sanitaria", 3)

    excl = excluded_categories()
    if excl:
        if "Nome paziente" in excl:
            excl = excl | {"Ricorrenze nominativo"}
        # anche i frammenti di un dato lasciato in chiaro ("02/11" dentro una data) restano
        kept = [(m.start, m.end) for m in matches if m.category in excl]
        matches = [m for m in matches if m.category not in excl
                   and not any(s <= m.start and m.end <= e and (s, e) != (m.start, m.end) for s, e in kept)]
    return matches


# --------------------------------------------------------------------------
# Propagazione dei nominativi
# --------------------------------------------------------------------------
# Parole che compaiono spesso dopo un'etichetta di nome ma non sono nomi:
# interrompono il valore ("ROSSI MARIO Data di nascita ...").
_NAME_STOPWORDS = {
    w.lower() for w in """
    data nascita nato nata nati sesso eta età anni anno mesi codice fiscale cf
    paziente pz nome cognome nominativo assistito via viale piazza residenza
    residente domicilio indirizzo tel telefono cell cellulare email mail reparto
    referto esame diagnosi ricovero dimissione dimesso dimessa letto stanza
    ospedale clinica policlinico medico dott dottore dottoressa prof sig sigra
    maschio femmina male female sex dob birth date age patient name surname
    first last id cartella nosologico accettazione tessera sanitaria provenienza
    nazionalita nazionalità cittadinanza comune citta città provincia prov cap
    dei degli delle il lo gli un una per con su
    and the of y e o ed ha ho è sono
    richiesta richiedente prestazione esito note anamnesi terapia oggetto
    numero n nr pag pagina firma firmato timbro uo u.o reparto ambulatorio
    """.split()
}

_NAME_SOURCES = [re.compile(p) for p in PATIENT_LABEL_PATTERNS]
# fonti in cui il contesto basta a dire che il valore e' un nome di persona
_STRONG_NAME_SOURCES = [re.compile(p) for p in PERSON_CONTEXT_PATTERNS + DOCTOR_PATTERNS + PERSONNEL_PATTERNS]
# ruoli che seguono spesso il nome nelle firme ("Ivan Petrov - Dirigente Medico")
_ROLE_WORDS = {"dirigente", "direttore", "direttrice", "responsabile", "primario", "specialista",
               "specializzando", "specializzanda", "uoc", "uos", "uosd", "u.o.c", "coordinatore",
               "coordinatrice", "infermiere", "infermiera", "tecnico", "medico", "chirurgo", "in", "presso",
               # reparti e servizi: "Dirigente Medico UOC Geriatria", "Richiedente: Reparto di ..."
               "reparto", "servizio", "dipartimento", "distretto", "unita", "unità", "ambulatorio", "pronto",
               "soccorso", "laboratorio", "struttura", "divisione", "sezione", "centro", "day", "hospital",
               "cardiologia", "geriatria", "medicina", "chirurgia", "pediatria", "neurologia", "ortopedia",
               "oncologia", "ematologia", "nefrologia", "pneumologia", "urologia", "ginecologia", "ostetricia",
               "radiologia", "anestesia", "rianimazione", "psichiatria", "dermatologia", "oculistica",
               "otorinolaringoiatria", "gastroenterologia", "endocrinologia", "reumatologia", "neonatologia",
               "infettivologia", "diabetologia", "fisiatria", "riabilitazione", "endoscopia", "dialisi"}
_TITLE_TOKENS = {"dott", "ssa", "dr", "prof", "sig", "ra", "na", "signor", "signora", "inf", "dottor", "dottoressa"}
_NAME_TOKEN = re.compile(r"[" + _LETTER + r"'’]+")
_NAME_PARTICLES = {"lo", "la", "li", "le", "de", "di", "da", "du", "des", "del", "dei", "degli", "delle",
                   "dello", "dell", "dela", "van", "von", "der", "den", "ter", "ten", "zu", "el", "al",
                   "bin", "ben", "dos", "das", "do", "mac", "mc", "ó", "ní", "nic", "uí", "an", "fitz"}
_WEAK_NAME_LABEL = re.compile(
    r"(?i)^(?:cognome|surname|nom|apellido|nachname|nome|first\s+name|pr[ée]nom|nombre|vorname)$"
)
_APOS_PARTICLE = re.compile(r"^(?:(?i:d|l|dell)['’]|(?:h|n|t|bh|mb|gc|nd|ng|bp|dt)-?)(.+)$")


def _is_cap_stem(tok: str) -> bool:
    """Vero per 'Mario', 'd'Amico', 'dell'Oste', 'hAodha'."""
    if tok[:1].isupper():
        return True
    m = _APOS_PARTICLE.match(tok)
    return bool(m and m.group(1)[:1].isupper())


_GIA_CODICE = re.compile(r"(?i)(?:il|in data|on|am|le|el|em|op)?\s*\[[A-Z_]+_\d+\]")
_FRASE_CLINICA = re.compile(r"""(?ix)^(?:gi[àa]\s+|not[oa]\s+)?(?:affett[oaie]|portator[ei]|portatric[ei]|sottopost[oaie]|trattat[oaie]|seguit[oaie]|ricoverat[oaie]|trasferit[oaie]|
    operat[oaie]|dimess[oaie]|inviat[oaie]|giunt[oaie]|allergic[oahei]+|intollerante|not[oaie]|sofferente|candidat[oaie]|arruolat[oaie]|deceduto|deceduta|
    valutat[oaie]|vist[oaie]|monitorat[oaie]|intubat[oaie]|diabetic[oa]|ipertes[oa]|cardiopatic[oa]|fumatore|fumatrice)(?:\s+(?:da|d[ai]l\w*|d[ie]|a|al\w*|per|con|in|nel\w*|presso|e|non|ex)\b|$)""")


def _fine_frase(text: str, start: int, end: int) -> int:
    """«infermiera Giulia Conti. Glicemia 180»: il nome finisce col punto, non «Dott. Rossi» o «G. Rossi»."""
    for sm in _SENTENCE_END.finditer(text, start + 1, end):
        word = re.search(r"[^\W\d_]+$", text[start:sm.start()])
        if word and len(word.group(0)) >= 3 and word.group(0).lower() not in _TITLE_TOKENS:
            return sm.start()
    return end


def _false_name(rx: "re.Pattern", m: "re.Match", text: str) -> bool:
    """Vero se il valore trovato da un pattern di nome e' testo comune e non un nominativo."""
    value = m.group("v")
    tokens = _NAME_TOKEN.findall(value)
    if not tokens:
        return False
    if rx.pattern != _SURNAME_COMMA:
        # dopo un'etichetta: si scarta solo se non resta nessuna parola che possa essere un nome
        # ("MEDICO CURANTE, VISTI I SINTOMI": "CURANTE" non e' il nome del medico)
        # «PAZIENTE AFFETTO DA ARTERITE», «PAZIENTE PORTATRICE DI STENT»: e' una frase, non un nominativo
        if tokens[0].lower() in {"deve", "devono", "può", "possono", "va", "vanno", "è", "sono", "viene", "ha", "hanno"}:
            return True         # «…la firma: deve poterla usare»: dopo l'etichetta comincia una frase
        return bool(_FRASE_CLINICA.match(" ".join(tokens))) or all(clin_llm.not_a_name(t) for t in tokens)
    # "COGNOME, Nome" non ha etichetta: basta una parola comune a escluderlo
    if any(clin_llm.not_a_name(t) for t in tokens):
        return True
    if any(c.islower() for c in value):
        return False
    # Tutto maiuscolo ("ROSSI, MARIO"): in un referto scritto in maiuscolo anche "ALVO REGOLARE,
    # DIURESI" ha questa forma. Vale solo se occupa un campo: a inizio riga, dopo i due punti o
    # una spaziatura da colonna, e fino a fine riga, a una spaziatura da colonna o a una parentesi.
    line_start = text.rfind("\n", 0, m.start("v")) + 1
    line_end = text.find("\n", m.end("v"))
    before = text[line_start:m.start("v")]
    after = text[m.end("v"):line_end if line_end != -1 else len(text)]
    opens = not before.strip() or bool(re.search(r"(?::[ \t]*|[ \t]{2,}|\t)$", before))
    closes = not after.strip() or bool(re.match(r"[ \t]{2,}|\t|[ \t]*\(", after))
    return not (opens and closes)


def collect_names(text: str) -> List[str]:
    """
    Estrae da un testo i nominativi del paziente che compaiono dopo
    un'etichetta esplicita ("Paziente: ROSSI MARIO", "Cognome: Rossi",
    "Sig.ra Bianchi"). Restituisce il nominativo completo e le singole parole,
    cosi' che ogni ricorrenza successiva nel documento venga oscurata anche
    senza etichetta.
    """
    text = _stacca(text)[0]
    found: List[str] = []
    for _, _, nome in _nomi_dalla_schermata(text):
        found.append(nome)
        found.extend(t for t in nome.split() if len(t) >= 3 and t.lower().strip("'’") not in _NAME_PARTICLES)
    for value, kind in clin_llm.entities(text):
        if kind == "PERSONA":
            found.append(value)
            # le particelle ("van", "der", "de") non sono parti del nome da cercare da sole
            found.extend(t for t in value.split()
                         if len(t) >= 3 and t.casefold() not in clin_llm._PARTICLES
                         and t.lower().strip("'’") not in _NAME_PARTICLES)
    sources = [(rx, False) for rx in _NAME_SOURCES] + [(rx, True) for rx in _STRONG_NAME_SOURCES]
    for rx, strong in sources:
        for m in rx.finditer(text):
            if "v" not in rx.groupindex or m.group("v") is None or _false_name(rx, m, text):
                continue
            label = text[m.start():m.start("v")]
            v_start, v_end = _value_bounds(text, *m.span("v"), max_len=60)
            value = text[v_start:_fine_frase(text, v_start, v_end)]
            # Etichette "deboli" (Nome, Cognome) in prosa: si accettano solo se
            # seguite da due punti o se il valore e' gia' formato da maiuscole.
            raw_tokens = _NAME_TOKEN.findall(value)
            tokens: List[str] = []
            for idx, tok in enumerate(raw_tokens):
                low = tok.lower().strip("'’")
                if not tokens and low in _TITLE_TOKENS:
                    continue  # "Dott. Paolo Neri": il titolo non fa parte del nome
                if low in _NAME_PARTICLES:
                    j = idx + 1
                    while j < len(raw_tokens) and raw_tokens[j].lower().strip("'’") in _NAME_PARTICLES:
                        j += 1
                    nxt = raw_tokens[j] if j < len(raw_tokens) else ""
                    nxt_low = nxt.lower().strip("'’")
                    if nxt and _is_cap_stem(nxt) and nxt_low not in _NAME_STOPWORDS and nxt_low not in _ROLE_WORDS:
                        tokens.append(tok)  # "Lo Iacono", "van der Berg", "de Luca"
                        continue
                if low in _NAME_STOPWORDS or low in _ROLE_WORDS:
                    break
                if not _is_cap_stem(tok):
                    break
                tokens.append(tok)
                if len(tokens) == 6:
                    break
            if not tokens:
                continue
            if (not strong and ":" not in label and _WEAK_NAME_LABEL.fullmatch(label.strip())
                    and not all(t.isupper() or t.lower().strip("'’") in _NAME_PARTICLES for t in tokens)):
                continue
            full = " ".join(tokens)
            if len(full) >= 3:
                found.append(full)
            # cognome composto con particella ("Marco de Luca" -> "de Luca", "Jan van der Berg" -> "van der Berg")
            for idx, t in enumerate(tokens):
                if t.lower().strip("'’") in _NAME_PARTICLES and idx + 1 < len(tokens):
                    comp = " ".join(tokens[idx:])
                    if len(comp) >= 3:
                        found.append(comp)
                    break
            for t in tokens:
                if len(t) >= 3 and t.lower().strip("'’") not in _NAME_PARTICLES:
                    found.append(t)
    # deduplica preservando l'ordine, piu' lunghi prima
    uniq = list(dict.fromkeys(found))
    return sorted(uniq, key=len, reverse=True)


def collect_document_names(
    doc: "fitz.Document",
    sensitivity_level: int = 5,
    whitelist_words: Optional[Sequence[str]] = None,
    ocr_pages: Optional[Dict[int, list]] = None,
) -> List[str]:
    """Raccoglie i nominativi del paziente da tutte le pagine del documento."""
    if int(sensitivity_level) < CATEGORY_LEVELS["Ricorrenze nominativo"]:
        return []
    protected = {w.strip().lower() for w in (whitelist_words or []) if w.strip()}
    names: List[str] = []
    for page in doc:
        try:
            words = (ocr_pages or {}).get(page.number)
            names.extend(collect_names(_PageIndex(page, words).text))
        except Exception:
            continue
    uniq = [n for n in dict.fromkeys(names) if n.lower() not in protected]
    return sorted(uniq, key=len, reverse=True)


_NEXT_LABEL = re.compile(
    r"(?i)\s(?:C\.?\s?F\.?|Cod(?:ice)?\.?\s*Fiscale|Sesso|Tel(?:efono)?\.?|Cell(?:ulare)?\.?|"
    r"E-?mail|Residen\w*|Indirizzo|Domicilio|Et[àa]|Cartella|Nosologico|Reparto|"
    r"Data\s+(?:di\s+)?(?:ricovero|dimissione|esame|nascita)|Tessera|Paziente)\b\s*[:.]?"
)


# fine frase: "01/02/1990. Verdi riferisce..." -> il valore si ferma alla data
_SENTENCE_END = re.compile(r"(?<=[^\s.])\.(?=\s+[A-ZÀ-ÖØ-Þ])")


def _trim_name_end(text: str, start: int, end: int) -> int:
    """Chiude il valore di un nominativo prima della prima parola-etichetta."""
    named = False
    tokens = list(_NAME_TOKEN.finditer(text, start, end))
    for idx, m in enumerate(tokens):
        tok = m.group(0)
        low = tok.lower().strip("'’")
        if tok[0].islower() and "," in text[tokens[idx - 1].end():m.start()] \
                and sum(t.group(0)[0].isupper() for t in tokens[:idx]) >= 2:
            return tokens[idx - 1].end()     # "Paziente: BIANCHI LUCA, tosse secca": nome e cognome ci sono gia'
        if not named and low in _TITLE_TOKENS:
            continue  # "Dr. Ivan Petrov": il titolo precede il nome
        if low in _NAME_PARTICLES:
            j = idx + 1
            while j < len(tokens) and tokens[j].group(0).lower().strip("'’") in _NAME_PARTICLES:
                j += 1
            nxt = tokens[j].group(0).lower().strip("'’") if j < len(tokens) else ""
            if nxt and nxt not in _NAME_STOPWORDS and nxt not in _ROLE_WORDS:
                continue
        if low in _NAME_STOPWORDS or low in _ROLE_WORDS:
            return len(text[:m.start()].rstrip(" \t,;-–")) if named else start
        named = True
    return end


def _target_regexes(targets: Sequence[str], case_sensitive_short: bool = False) -> List[re.Pattern]:
    """
    Compila i bersagli in espressioni a confine di parola. Con
    `case_sensitive_short` le parole brevi (<= 4 lettere, es. "Re", "Lia")
    devono comparire con l'iniziale maiuscola, per evitare falsi positivi.
    """
    out: List[re.Pattern] = []
    for target in targets:
        target = target.strip()
        if len(target) < 2:
            continue
        pattern = re.escape(target)
        if target[0].isalnum():
            pattern = r'\b' + pattern
        if target[-1].isalnum():
            pattern = pattern + r'\b'
        flags = re.IGNORECASE
        if case_sensitive_short and (len(target) <= 4 or " " not in target):
            # "Neri" (cognome) si', "capelli neri" no
            forms = dict.fromkeys([target, target[:1].upper() + target[1:].lower(), target.upper()])
            # dopo il nome: niente lettere ne' apostrofi, salvo il genitivo inglese ("Jonathan's")
            pattern = (r"(?<![\w'’])(?:" + "|".join(re.escape(f) for f in forms)
                       + r")(?!\w|['’](?![sS]\b))")
            flags = 0
        try:
            out.append(re.compile(pattern, flags))
        except re.error:
            continue
    return out


def protected_spans(text: str, whitelist: Sequence[str]) -> List[Tuple[int, int]]:
    """Intervalli di caratteri protetti dalla whitelist."""
    return _protected_spans(text, whitelist)


def subtract_protected(
    start: int, end: int, protected: Sequence[Tuple[int, int]]
) -> List[Tuple[int, int]]:
    """
    Rimuove dall'intervallo le porzioni protette, restituendo i segmenti
    residui da oscurare.
    """
    segments = [(start, end)]
    for p_start, p_end in protected:
        updated: List[Tuple[int, int]] = []
        for s, e in segments:
            if p_end <= s or p_start >= e:
                updated.append((s, e))
                continue
            if p_start > s:
                updated.append((s, p_start))
            if p_end < e:
                updated.append((p_end, e))
        segments = updated
        if not segments:
            break
    return [(s, e) for s, e in segments if e > s]


# --------------------------------------------------------------------------
# Analisi di una pagina PDF
# --------------------------------------------------------------------------
def analyze_page(
    page: "fitz.Page",
    sensitivity_level: int = 5,
    explicit_targets: Optional[Sequence[str]] = None,
    whitelist_words: Optional[Sequence[str]] = None,
    keep_labels: bool = False,
    derived_targets: Optional[Sequence[str]] = None,
    words: Optional[list] = None,
) -> List[Detection]:
    """
    Individua (senza modificare nulla) tutti gli elementi sensibili di una
    pagina. Usata sia dal motore di redazione sia dall'anteprima grafica.
    `words` sostituisce il testo nativo (parole lette dall'OCR).
    """
    level = max(MIN_LEVEL, min(int(sensitivity_level), MAX_LEVEL))
    index = _PageIndex(page, words)
    detections: List[Detection] = []
    if not index.text:
        return detections

    protected = _protected_spans(index.text, whitelist_words or [])
    seen: set = set()
    page_no = page.number if page.number is not None else 0

    def add(start: int, end: int, category: str, min_len: int = 2):
        cleaned = index.text[start:end].strip()
        if len(cleaned.strip(_STRIP_CHARS)) < min_len:
            return
        key = (category, start, end)
        if key in seen:
            return
        rects = index.rects_for(start, end, protected)
        if not rects:
            return
        seen.add(key)
        detections.append(
            Detection(text=" ".join(cleaned.split()), category=category,
                      page_index=page_no, rects=rects)
        )

    for match in find_matches(index.text, level, explicit_targets, keep_labels,
                              derived_targets=derived_targets):
        add(match.start, match.end, match.category, 1)

    # --- Righe di sole parole maiuscole in intestazioni e pie' di pagina --
    rect = page.rect
    header_limit = max(240.0, rect.height * 0.22)
    footer_limit = rect.height * 0.88
    for start, end, line_rect, line_text in index.line_bounds():
        in_margin = line_rect.y1 <= header_limit or line_rect.y0 >= footer_limit
        if not in_margin:
            continue
        stripped = line_text.strip()
        if len(stripped) < 4:
            continue
        # titoli come «LETTERA DI DIMISSIONE» hanno la forma di un nome, ma non lo sono
        if (_PROPER_NAME_LINE.match(stripped) and stripped not in HOSPITAL_KEYWORDS
                and not any(clin_llm.not_a_name(t) for t in stripped.split())):
            add(start, end, "Persone", 4)

    return detections


def analyze_pdf_page(
    doc: "fitz.Document",
    page_index: int,
    **kwargs,
) -> List[Detection]:
    """Comodita': analizza una pagina di un documento gia' aperto."""
    if not doc or page_index < 0 or page_index >= len(doc):
        return []
    return analyze_page(doc.load_page(page_index), **kwargs)


# --------------------------------------------------------------------------
# Sanificazione del documento
# --------------------------------------------------------------------------
_SAFE_METADATA_KEYS = (
    "title", "author", "subject", "keywords", "creator", "producer",
    "creationDate", "modDate", "trapped", "format", "encryption",
)


def _sanitize_document(doc: "fitz.Document", warnings: List[str]) -> None:
    """
    Rimuove le informazioni identificative che non fanno parte del contenuto
    visibile: metadati, metadati XMP, segnalibri, allegati, JavaScript,
    annotazioni residue e link esterni.
    """
    # `scrub` copre in un colpo: JavaScript, campi modulo (valori azzerati),
    # testo invisibile (es. strati OCR non redatti), miniature, allegati,
    # metadati XMP. I passaggi successivi restano come rete di sicurezza.
    try:
        doc.scrub(redact_images=0)
    except Exception as exc:  # pragma: no cover - dipende dal PDF
        warnings.append(f"Pulizia profonda non completata: {exc}")

    try:
        doc.set_metadata({k: "" for k in _SAFE_METADATA_KEYS if k not in ("format", "encryption")})
    except Exception as exc:  # pragma: no cover - dipende dal PDF
        warnings.append(f"Metadati non ripuliti: {exc}")

    try:
        doc.del_xml_metadata()
    except Exception:
        pass

    try:
        doc.set_toc([])
    except Exception:
        pass

    try:
        for i in range(doc.embfile_count() - 1, -1, -1):
            doc.embfile_del(i)
    except Exception:
        pass

    for page in doc:
        try:
            for widget in list(page.widgets() or []):
                page.delete_widget(widget)
        except Exception:
            pass
        try:
            for annot in list(page.annots() or []):
                page.delete_annot(annot)
        except Exception:
            pass
        try:
            for link in list(page.get_links() or []):
                page.delete_link(link)
        except Exception:
            pass


def _redact_offpage_text(page: "fitz.Page") -> bool:
    """
    Il testo posizionato fuori dall'area visibile non compare a video ne'
    nell'estrazione standard, ma resta nel file e si recupera con un
    qualunque estrattore. Viene eliminato con quattro fasce di redazione
    attorno alla pagina.
    """
    r = page.rect
    try:
        outside = [w for w in page.get_text("words", clip=fitz.INFINITE_RECT())
                   if not fitz.Rect(w[:4]).intersects(r)]
    except Exception:
        return False
    if not outside:
        return False
    big = 1e5
    for band in (fitz.Rect(-big, -big, big, r.y0), fitz.Rect(-big, r.y1, big, big),
                 fitz.Rect(-big, r.y0, r.x0, r.y1), fitz.Rect(r.x1, r.y0, big, r.y1)):
        page.add_redact_annot(band, fill=None)
    return True


# Giorni di cui spostare le date nei documenti (impostato dai punti d'ingresso per gli agenti).
# None: le date vengono oscurate o sostituite da un segnaposto, come nell'applicazione e nell'estensione.
DATE_SHIFT: Optional[int] = None
DATE_CATEGORIES = ("Date", "Data di nascita")
# Registro dei segnaposto (clin_text._Registry) per le copie degli agenti: ogni dato coperto nel PDF porta il suo
# codice (PAZ-0001, ID-0001, MED-0001...), visibile e come testo, cosi' l'agente collega il documento agli altri
# file e i risultati si riconducono ai dati veri. None: riquadri pieni, come nell'app.
LABEL_REGISTRY = None
_LABEL_PRIORITY = {"Nome paziente": 0, "ID ufficiali": 1, "Medici": 2, "Identificativi clinici": 3,
                   "Personale sanitario": 4, "Contatti": 5, "Persone": 8, "Ricorrenze nominativo": 9}


def _pdf_label(det: "Detection") -> Optional[str]:
    """Codice da scrivere al posto di un dato non di data (solo copie per gli agenti), o None."""
    reg = LABEL_REGISTRY
    if reg is None or not DATE_SHIFT or det.category in DATE_CATEGORIES:
        return None
    from clin_text import _PLACEHOLDER
    value = " ".join(det.text.split())
    if not value:
        return None
    return reg.link(reg.get(_PLACEHOLDER.get(det.category, "DATO"), value, link=det.category != "Persone"))


def _pdf_date(det: "Detection"):
    """Testo con cui sostituire nel PDF una data riconosciuta: la stessa data spostata, con la sua
    etichetta; "" se il testo e' gia' spostato (non va toccato); None se va oscurata come il resto."""
    if not DATE_SHIFT or det.category not in DATE_CATEGORIES:
        return None
    from clin_results import already_shifted, shift_span
    hit = shift_span(det.text, DATE_SHIFT)
    if not hit:
        from clin_results import is_age
        return "" if already_shifted(det.text) or is_age(det.text) else None   # l'eta' resta leggibile
    return det.text[:hit[0]] + hit[2]   # cio' che segue la data (luogo di nascita) non viene riscritto


def _ident_hint(detections: list) -> None:
    """Un solo codice fiscale (o una sola data di nascita) nella pagina: e' del paziente della pagina, e
    distingue due omonimi."""
    if LABEL_REGISTRY is not None:
        ids = {re.sub(r"\W", "", d.text.split(":")[-1]).upper() for d in detections if d.category == "ID ufficiali"}
        LABEL_REGISTRY.ident_hint = next(iter(ids)) if len(ids) == 1 else None
        from tabular_engine import birth_key
        births = {birth_key(d.text) for d in detections if d.category == "Data di nascita"} - {None}
        LABEL_REGISTRY.birth_hint = next(iter(births)) if len(births) == 1 else None


def _date_plan(detections: list) -> list:
    """(rilevazione, testo) per ogni rilevazione: testo della data spostata, "" se gia' spostata,
    None se va oscurata, False se non va toccata perche' sta dentro una data gia' riscritta
    ("novembre 2023" dentro "4 novembre 2023", oppure "02/11" scambiato per un recapito)."""
    plan, taken, written = [], [], []
    for det in sorted(detections, key=lambda d: (-len(d.text), _LABEL_PRIORITY.get(d.category, 6))):
        moved = _pdf_date(det)
        if moved is None:
            moved = _pdf_label(det)
        if moved:
            ok = [fitz.Rect(r) for r in det.rects if not (r.is_empty or r.is_infinite)]
            if ok and any((ok[0] & t).get_area() > 0.3 * ok[0].get_area() for t in taken):
                moved = False
            else:
                taken.extend(ok)
                written.append(det.text)
        plan.append((det, moved))
    for i, (det, moved) in enumerate(plan):
        if moved is None and taken and any(det.text in w for w in written):
            ok = [fitz.Rect(r) for r in det.rects if not (r.is_empty or r.is_infinite)]
            if ok and all(any((r & t).get_area() > 0.5 * r.get_area() for t in taken) for r in ok):
                plan[i] = (det, False)
    return plan


def _write_date(page: "fitz.Page", rects: list, text: str, raster: bool, pending: list) -> None:
    """Prepara la data spostata al posto dell'originale: fondo bianco, e in `pending` il testo da
    scrivere dopo le redazioni, alla stessa altezza e con lo stesso corpo dell'originale.
    `raster`: la pagina e' gia' un'immagine coperta (scansione), si disegna sopra."""
    line = fitz.Rect(rects[0])
    rest = []
    for r in rects[1:]:
        if abs(r.y0 - line.y0) < line.height * 0.6:
            line |= r
        else:
            rest.append(r)
    size, base = line.height * 0.8, line.y1 - line.height * 0.2
    if raster:
        for r in [line] + rest:
            page.draw_rect(r + (-5, -3, 3, 3), color=None, fill=(1, 1, 1))
    else:
        spans = [sp for bl in page.get_text("dict", clip=line).get("blocks", []) for ln in bl.get("lines", [])
                 for sp in ln.get("spans", []) if sp.get("text", "").strip()]
        if spans:   # corpo e linea di base del testo che si sostituisce
            size, base = min(sp["size"] for sp in spans), spans[0]["origin"][1]
        for r in [line] + rest:
            page.add_redact_annot(r, fill=(1, 1, 1))
    width = fitz.get_text_length(text, fontsize=size)
    room = line.width * (1.2 if raster else 1.0) + 2   # i riquadri dell'OCR sono piu' stretti del testo
    if width > room:   # "14/5/23" diventa "14/05/2423": si stringe per non coprire cio' che segue
        size = max(5.0, size * room / width)
    pending.append((fitz.Point(line.x0, base), text, size))


def _flush_dates(page: "fitz.Page", pending: list) -> None:
    for point, text, size in pending:
        page.insert_text(point, text, fontsize=size, color=(0, 0, 0))
    pending.clear()


def _apply_redactions(page: "fitz.Page", remove_images: bool) -> None:
    """Applica le redazioni gestendo le differenze fra versioni di PyMuPDF."""
    image_mode = getattr(fitz, "PDF_REDACT_IMAGE_REMOVE", None) if remove_images else None
    try:
        if image_mode is not None:
            page.apply_redactions(images=image_mode)
        else:
            page.apply_redactions()
    except TypeError:
        page.apply_redactions()


def _apply_image_redactions(page: "fitz.Page") -> None:
    """Applica le sole redazioni delle immagini: testo e grafica vettoriale restano."""
    kw = {"images": getattr(fitz, "PDF_REDACT_IMAGE_REMOVE", 1)}
    if hasattr(fitz, "PDF_REDACT_TEXT_NONE"):
        kw["text"] = fitz.PDF_REDACT_TEXT_NONE
    kw["graphics"] = getattr(fitz, "PDF_REDACT_LINE_ART_NONE", 0)
    try:
        page.apply_redactions(**kw)
    except TypeError:  # PyMuPDF vecchio: le immagini restano a _apply_redactions
        pass


# --------------------------------------------------------------------------
# Anonimizzazione di un documento
# --------------------------------------------------------------------------
def anonymize_document(
    input_path: Path,
    output_path: Path,
    sensitivity_level: int = 5,
    remove_images: bool = True,
    explicit_targets: Optional[Sequence[str]] = None,
    whitelist_words: Optional[Sequence[str]] = None,
    fill_color: Tuple[float, float, float] = (0, 0, 0),
    keep_labels: bool = False,
    sanitize_metadata: bool = True,
    verify_output: bool = True,
    password: str = "",
    should_cancel: Optional[Callable[[], bool]] = None,
    propagate_names: bool = True,
    ocr: bool = True,
) -> FileResult:
    """
    Anonimizza un PDF (o un'immagine JPG/PNG, salvata come PDF) restituendo
    un `FileResult` con statistiche ed avvisi. Le pagine senza testo vengono
    lette con l'OCR, se il modello e' installato, e redatte sui pixel.
    Non solleva eccezioni: gli errori vengono riportati in `result.error`.
    """
    input_path = Path(input_path)
    output_path = Path(output_path)
    result = FileResult(input_path=input_path, output_path=output_path)

    if input_path.resolve() == output_path.resolve():
        result.error = "Il file di output coincide con l'input."
        return result

    doc = None
    try:
        doc = clin_ocr.open_as_pdf(input_path)

        if doc.is_encrypted:
            if not doc.authenticate(password):
                result.error = "PDF protetto da password: impossibile elaborarlo."
                return result

        result.pages = len(doc)
        if result.pages == 0:
            result.error = "Il documento non contiene pagine."
            return result

        ocr_pages: Dict[int, list] = {}
        use_ocr = ocr and clin_ocr.available()
        for page in doc:
            if not page.get_text().strip():
                if not use_ocr:
                    result.pages_without_text.append(page.number + 1)
                    continue
                page.remove_rotation()  # coordinate OCR e immagine finale allineate
                ocr_pages[page.number] = clin_ocr.ocr_words(page)

        derived = (
            collect_document_names(doc, sensitivity_level, whitelist_words, ocr_pages)
            if propagate_names else []
        )
        page_names: set = set()
        if LABEL_REGISTRY is not None:   # «Bianchi» da solo e' la stessa persona di «Giulia Bianchi»
            LABEL_REGISTRY.add_names(derived)

        for page in doc:
            if should_cancel and should_cancel():
                result.error = "Operazione annullata."
                return result

            if page.number in ocr_pages:
                # scansione: la pagina diventa un'immagine gia' coperta
                ocr_text = " ".join(w[4] for w in ocr_pages[page.number])
                detections = analyze_page(
                    page, sensitivity_level=sensitivity_level,
                    explicit_targets=list(explicit_targets or []) + clin_ocr.ocr_suspects(ocr_text)
                    + clin_ocr.ocr_name_variants(ocr_text, derived),
                    whitelist_words=whitelist_words,
                    keep_labels=keep_labels, derived_targets=derived,
                    words=ocr_pages[page.number],
                )
                _ident_hint(detections)
                dates = _date_plan(detections)
                rects = [r for d, moved in dates if moved != "" and moved is not False for r in d.rects
                         if not (r.is_empty or r.is_infinite)]
                if remove_images and "Immagini e loghi" not in excluded_categories():
                    # firme a mano e timbri a colori: pixel, come i loghi, coperti con il resto
                    import clin_firme
                    signs = clin_firme.raster_signatures(page, ocr_pages[page.number], derived)
                    rects += signs
                    if signs:
                        result.per_category["Firme e timbri"] = result.per_category.get("Firme e timbri", 0) + len(signs)
                for det in detections:
                    result.per_category[det.category] = result.per_category.get(det.category, 0) + 1
                    result.distinti.add(" ".join(det.text.casefold().split()))
                    if det.category in _NAME_CATEGORIES:   # anche per ripulire il nome del file
                        page_names.add(det.text.split(":")[-1])
                result.redactions += len(rects)
                clin_ocr.replace_with_redacted_image(page, rects, fill_color)
                if LABEL_REGISTRY is not None:
                    # copie per gli agenti: le parole lette restano cercabili come testo invisibile (non quelle
                    # coperte, che hanno gia' il loro codice); senza, una scansione non si puo' analizzare
                    for w in ocr_pages[page.number]:
                        r = fitz.Rect(w[:4])
                        if r.is_empty or any(r.intersects(c) for c in rects):
                            continue
                        h = r.height
                        page.insert_text((r.x0, r.y1 - h * 0.2), w[4], fontsize=max(4.0, h * 0.8), render_mode=3)
                pending: list = []
                for det, moved in dates:   # le date tornano leggibili, spostate, sopra il riquadro
                    ok = [r for r in det.rects if not (r.is_empty or r.is_infinite)]
                    if moved and ok:
                        _write_date(page, ok, moved, True, pending)
                _flush_dates(page, pending)
                continue

            if remove_images and "Immagini e loghi" not in excluded_categories():
                # loghi, timbri, firme scansionate, codici a barre e QR, foto: le immagini
                # vengono tolte prima del testo, senza cancellare il testo che le sovrappone
                # (una carta intestata a tutta pagina non deve portarsi via il referto)
                n_img = 0
                for info in page.get_image_info():
                    try:
                        page.add_redact_annot(fitz.Rect(info["bbox"]), fill=(1, 1, 1))
                        n_img += 1
                    except Exception:
                        pass
                if n_img:
                    _apply_image_redactions(page)
                    result.redactions += n_img
                    result.per_category["Immagini e loghi"] = (
                        result.per_category.get("Immagini e loghi", 0) + n_img
                    )
                # firme disegnate (tablet, editor PDF): annotazioni a inchiostro e tratti a mano libera
                import clin_firme
                n_sign = clin_firme.remove_vector_signatures(page)
                if n_sign:
                    result.redactions += n_sign
                    result.per_category["Firme e timbri"] = result.per_category.get("Firme e timbri", 0) + n_sign

            detections = analyze_page(
                page,
                sensitivity_level=sensitivity_level,
                explicit_targets=explicit_targets,
                whitelist_words=whitelist_words,
                keep_labels=keep_labels,
                derived_targets=derived,
            )

            pending = []
            _ident_hint(detections)
            for det, moved in _date_plan(detections):
                ok = [r for r in det.rects if not (r.is_empty or r.is_infinite)]
                if moved == "" or moved is False:
                    continue   # data gia' spostata, o dentro una data piu' lunga gia' riscritta
                if moved and ok:
                    _write_date(page, ok, moved, False, pending)
                    result.redactions += 1
                else:
                    for rect in ok:
                        page.add_redact_annot(rect, fill=fill_color)
                        result.redactions += 1
                result.per_category[det.category] = result.per_category.get(det.category, 0) + 1
                result.distinti.add(" ".join(det.text.casefold().split()))
                if det.category in _NAME_CATEGORIES:   # anche per ripulire il nome del file
                    page_names.add(det.text.split(":")[-1])

            if _redact_offpage_text(page):
                result.warnings.append(
                    f"Pagina {page.number + 1}: rimosso testo nascosto fuori dall'area visibile."
                )

            _apply_redactions(page, remove_images)
            _flush_dates(page, pending)

        if sanitize_metadata:
            _sanitize_document(doc, result.warnings)

        output_path.parent.mkdir(parents=True, exist_ok=True)
        doc.save(str(output_path), garbage=4, deflate=True, clean=True)
        doc.close()
        doc = None

        if result.redactions == 0 and not result.pages_without_text:
            result.warnings.append(
                "Nessun dato rilevato: verificare il documento."
            )

        if ocr_pages:
            result.warnings.append(
                "Pagine lette con OCR e redatte sull'immagine: "
                f"{', '.join(str(p + 1) for p in sorted(ocr_pages))}. "
                "L'OCR puo' sbagliare: controllare visivamente."
            )

        if result.pages_without_text:
            pages_str = ", ".join(str(p) for p in result.pages_without_text[:8])
            more = "..." if len(result.pages_without_text) > 8 else ""
            result.warnings.append(
                f"Pagine senza testo selezionabile (probabile scansione), "
                f"non analizzabili automaticamente: {pages_str}{more}"
                + ("" if clin_ocr.available() or not ocr else
                   " (per leggerle installare l'OCR: python3 scripts/fetch_ocr_model.py)")
            )

        result.detected_names = list(dict.fromkeys(list(derived) + sorted(page_names)))
        if LABEL_REGISTRY is not None:
            LABEL_REGISTRY.ident_hint = LABEL_REGISTRY.birth_hint = None   # valgono solo per questo PDF
        residual = _residual_check(output_path, sensitivity_level, explicit_targets,
                                   whitelist_words, derived)
        if residual:
            result.warnings.append(
                "Verifica finale: possibili dati sensibili ancora presenti "
                f"({'; '.join(residual[:5])}). Controllare manualmente il documento."
            )

        check_terms = list(explicit_targets or []) + [d for d in derived if len(d) >= 4]
        if verify_output and check_terms:
            leftovers = _verify_output(output_path, check_terms)
            if leftovers:
                result.warnings.append(
                    "Verifica finale: alcuni termini risultano ancora presenti nel testo "
                    f"({', '.join(leftovers[:5])}). Controllare manualmente il documento."
                )

    except Exception as exc:
        result.error = f"{type(exc).__name__}: {exc}"
    finally:
        if doc is not None:
            try:
                doc.close()
            except Exception:
                pass

    return result


# Categorie ad alta affidabilita': se ricompaiono nell'output e' quasi certo
# che un dato sia sfuggito (le altre generano falsi allarmi sulle etichette).
_RESIDUAL_CATEGORIES = {"ID ufficiali", "Dati bancari", "Ricorrenze nominativo", "Personalizzati"}


def _residual_check(
    output_path: Path,
    level: int,
    explicit_targets: Optional[Sequence[str]],
    whitelist_words: Optional[Sequence[str]],
    derived: Sequence[str],
) -> List[str]:
    """
    Rianalizza il PDF prodotto, compreso il testo fuori dall'area visibile
    della pagina, e segnala i dati sensibili ancora leggibili. I valori non
    vengono riportati per esteso: solo pagina e categoria.
    """
    found: List[str] = []
    try:
        # i nomi trovati dal modello sono gia' in `derived`: nessuna nuova chiamata
        with clin_llm.cache_only(), fitz.open(str(output_path)) as doc:
            for page in doc:
                words = page.get_text("words", clip=fitz.INFINITE_RECT())
                if not words and clin_ocr.available():
                    words = clin_ocr.ocr_words(page)  # pagina redatta sui pixel
                text = "\n".join(" ".join(w[4] for w in line) for line in _group_lines(words))
                protected = _protected_spans(text, whitelist_words or [])
                for m in find_matches(text, level, explicit_targets, True,
                                      derived_targets=derived):
                    if m.category not in _RESIDUAL_CATEGORIES:
                        continue
                    if DATE_SHIFT and m.category in DATE_CATEGORIES:
                        from clin_results import already_shifted
                        if already_shifted(text[m.start:m.end]):
                            continue   # la data spostata che Clin stesso ha scritto
                    if subtract_protected(m.start, m.end, protected):
                        found.append(f"pag. {page.number + 1}: {m.category}")
    except Exception:
        return []
    return list(dict.fromkeys(found))


def _group_lines(words: list) -> List[list]:
    lines: Dict[Tuple[int, int], list] = {}
    for w in words:
        lines.setdefault((w[5], w[6]), []).append(w)
    return list(lines.values())


# Parole che nei nomi di file e cartelle non sono nominativi: tipi di documento, reparti, esami, lavoro di
# ricerca. Una sequenza di due o piu' parole fuori da questo elenco (e dalle parole cliniche di clin_llm) e'
# trattata come un nome: «Mario_Rossi_cartella_clinica», «ESPOSITO ANNA», «paziente bianchi giulia».
_FILE_WORDS = frozenset("""
    cartella cartelle clinica clinico cliniche clinici documento documenti doc file scansione scansioni scan
    copia copie originale bozza definitivo definitiva nuovo nuova vecchio vecchia finale versione rev
    lettera lettere dimissione dimissioni referto referti relazione relazioni nota note verbale certificato
    consulenza consulenze consenso informato modulo scheda schede prescrizione ricetta impegnativa diario
    esame esami esito esiti laboratorio analisi emocromo emocoltura emocolture coltura colture urinocoltura
    tampone biopsia istologico istologia citologico radiologia radiologico rx tac tc rm rmn eco ecografia
    ecocardio ecocardiogramma ecg holter spirometria endoscopia colonscopia gastroscopia angiografia
    coronarografia intervento operatorio operazione anestesia ambulatorio ambulatoriale visita visite controllo
    follow up fu baseline ricovero ricoveri ingresso uscita accesso pronto soccorso ps triage day hospital
    reparto medicina chirurgia generale interna cardiologia neurologia ortopedia pediatria ginecologia
    ostetricia urologia oncologia ematologia nefrologia pneumologia geriatria psichiatria dermatologia
    oculistica otorino rianimazione terapia intensiva utic uti semintensiva infettivi malattie
    studio studi coorte registro registri dati dataset database db export estrazione elenco lista tabella
    tabelle foglio fogli riepilogo sintesi report reports risultati risultato statistica statistiche
    arruolati arruolamento screening criteri protocollo trial pazienti paziente casi caso controlli gruppo
    braccio randomizzazione eventi esposizione outcome mortalità mortalita sopravvivenza
    gennaio febbraio marzo aprile maggio giugno luglio agosto settembre ottobre novembre dicembre
    anno anni mese mesi settimana giorno trimestre semestre
    the of and patient patients letter discharge report notes note data record records summary
    visit exam results final draft copy new old scan
    """.split())
_CLINICAL_WORD = re.compile(r"^[^\W\d_]{4,}(?:ite|osi|oma|omi|emia|ectomia|plastica|scopio|grafo|gramma|terapia)$")
_PATH_PARTICLES = {"de", "di", "da", "del", "della", "lo", "la", "le", "li", "van", "von", "el", "al", "dos", "mc"}


def path_names(text: str, content: str = "") -> List[str]:
    """Nominativi nel nome di un file o di una cartella. `content`: testo del documento gia' anonimizzato;
    una parola che vi compare come parola comune («polmonite») non e' un nome."""
    import clin_llm
    seen_in = set(re.findall(r"[^\W\d_]+", content.casefold())) if content else set()
    toks = list(re.finditer(r"[^\W\d_]+(?:['’][^\W\d_]+)?", text))

    def name_like(m):
        w = m.group(0)
        f = w.casefold()
        acronym = w.isupper() and len(w) <= 4 and sum(c in "AEIOU" for c in w) / len(w) < 0.4   # ECG, SDO, BPCO
        return not (len(w) < 2 or f in _FILE_WORDS or clin_llm.not_a_name(w) or w in _GENERA or acronym
                    or f.capitalize() in _GENERA or _CLINICAL_WORD.match(f) or f in seen_in)
    out, run = [], []
    for m in toks + [None]:
        if m is not None and (name_like(m) or (run and m.group(0).casefold() in _PATH_PARTICLES)):
            run.append(m)
            continue
        while run and run[-1].group(0).casefold() in _PATH_PARTICLES:
            run.pop()
        if sum(1 for r in run if r.group(0).casefold() not in _PATH_PARTICLES) >= 2:
            out.append(text[run[0].start():run[-1].end()])
        run = []
    return out


_NAME_CATEGORIES = ("Nome paziente", "Persone", "Medici", "Personale sanitario", "Ricorrenze nominativo")


def safe_output_stem(stem: str, level: int, names: Sequence[str] = (),
                     explicit_targets: Optional[Sequence[str]] = None) -> str:
    """
    Ripulisce il nome di un file o di una cartella: "ROSSI_MARIO_referto_12-03-2024" diventa
    "ANON_referto_ANON". Il nome del file viaggia con il documento (email, chat, caricamenti) e
    spesso contiene il nominativo, anche quando il documento non lo riporta.
    """
    spaced = stem.replace("_", " ")  # 1:1, cosi' gli indici restano validi
    # date e ID nel nome file si riconoscono anche senza etichetta
    spans = [(m.start, m.end) for m in find_matches(
        spaced, max(level, 10), explicit_targets, True, derived_targets=names)
        if m.category in ("ID ufficiali", "Personalizzati", "Ricorrenze nominativo",
                          "Date", "Dati bancari", "Persone", "Documenti")]
    # i nomi trovati nel documento compaiono spesso in minuscolo: "dimissione_ferrari"
    for tok in {t for n in names for t in re.findall(r"[^\W\d_]{3,}", n)}:
        spans += [(m.start(), m.end()) for m in
                  re.finditer(r"(?<![^\W\d_])" + re.escape(tok) + r"(?![^\W\d_])", spaced, re.IGNORECASE)]
    # letto con l'OCR il nome puo' avere una lettera sbagliata («lacono» per «Iacono»): basta somigliare
    from difflib import SequenceMatcher
    known = {t.casefold() for n in names for t in re.findall(r"[^\W\d_]{5,}", n)}
    for m in re.finditer(r"[^\W\d_]{5,}", spaced):
        w = m.group(0).casefold()
        if any(abs(len(k) - len(w)) <= 1 and SequenceMatcher(None, w, k).ratio() >= 0.8 for k in known):
            spans.append((m.start(), m.end()))
    # nominativi scritti solo nel nome del file: «Mario_Rossi_cartella_clinica», «ESPOSITO ANNA»
    people = [(m.start(), m.end()) for n in path_names(stem)
              for m in re.finditer(re.escape(n), stem)]
    spans += people
    if not spans:
        return stem
    merged: List[Tuple[int, int]] = []
    for s, e in sorted(spans):
        if merged and s <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], e))
        else:
            merged.append((s, e))
    chars = list(stem)
    for s, e in reversed(merged):
        chars[s:e] = list("ANON")
    return re.sub(r"(ANON[ _\-.]*){2,}", "ANON_", "".join(chars)).strip("_ -.") or "documento"


def _verify_output(output_path: Path, targets: Sequence[str]) -> List[str]:
    """Riapre l'output e verifica che i bersagli espliciti non siano piu' presenti."""
    leftovers: List[str] = []
    try:
        with fitz.open(str(output_path)) as doc:
            text = "\n".join(page.get_text() for page in doc)
        for t, rx in zip([t for t in targets if len(t.strip()) >= 2], _target_regexes(targets)):
            if len(t.strip()) >= 3 and rx.search(text):
                leftovers.append(t.strip())
    except Exception:
        return []
    return leftovers


def anonymize_single_pdf(
    input_path: str,
    output_path: str,
    sensitivity_level: int = 5,
    remove_images: bool = True,
    explicit_targets: Optional[List[str]] = None,
    whitelist_words: Optional[List[str]] = None,
    fill_color=(0, 0, 0),
    **kwargs,
) -> int:
    """
    Compatibilita' storica: anonimizza un file e restituisce il numero di
    redazioni applicate. Solleva `RuntimeError` in caso di errore.

    Tutte le categorie di dati sono sempre attive.
    """
    res = anonymize_document(
        Path(input_path),
        Path(output_path),
        sensitivity_level=sensitivity_level,
        remove_images=remove_images,
        explicit_targets=explicit_targets,
        whitelist_words=whitelist_words,
        fill_color=fill_color,
        **kwargs,
    )
    if res.error:
        raise RuntimeError(res.error)
    return res.redactions


# --------------------------------------------------------------------------
# Elaborazione in lotto
# --------------------------------------------------------------------------
def _unique_path(path: Path) -> Path:
    if not path.exists():
        return path
    stem, suffix, parent = path.stem, path.suffix, path.parent
    for i in range(1, 1000):
        candidate = parent / f"{stem} ({i}){suffix}"
        if not candidate.exists():
            return candidate
    return path


def process_batch_files(
    file_list: List[Path],
    output_dir: Path,
    sensitivity_level: int = 5,
    remove_images: bool = True,
    explicit_targets: Optional[List[str]] = None,
    whitelist_words: Optional[List[str]] = None,
    fill_color: Tuple[float, float, float] = (0, 0, 0),
    progress_callback: Optional[Callable[[int, int, str], None]] = None,
    keep_labels: bool = False,
    sanitize_metadata: bool = True,
    verify_output: bool = True,
    overwrite: bool = True,
    suffix: str = "_ANONIMIZZATO",
    should_cancel: Optional[Callable[[], bool]] = None,
    result_callback: Optional[Callable[[FileResult], None]] = None,
    batch_result: Optional[BatchResult] = None,
    table_settings=None,
    propagate_names: bool = True,
    anonymize_filenames: bool = True,
    name_for: Optional[Callable[[Path], str]] = None,
) -> Tuple[int, int]:
    """
    Elabora un elenco di documenti. Restituisce `(file_elaborati, redazioni)`.

    Riconosce i PDF e, se `table_settings` e' fornito, anche i fogli di calcolo
    (CSV, TSV, XLSX), instradandoli al motore tabellare.

    Un errore su un singolo file non interrompe il lotto: viene registrato nel
    relativo `FileResult` e segnalato tramite `result_callback`. Passando
    `batch_result` si ottiene l'elenco completo degli esiti.
    """
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    targets = [p for p in file_list if not p.stem.endswith(suffix)]
    total = len(targets)
    collected = batch_result if batch_result is not None else BatchResult()

    for idx, src_path in enumerate(targets, start=1):
        if should_cancel and should_cancel():
            collected.cancelled = True
            break

        inizio = time.monotonic()
        ext = src_path.suffix.lower()
        out_ext = (".pdf" if ext in clin_ocr.IMAGE_SUFFIXES
                   else ".txt" if ext in TEXT_ONLY_SUFFIXES else src_path.suffix)
        out_path = output_dir / f"{src_path.stem}{suffix}{out_ext}"
        if not overwrite:
            out_path = _unique_path(out_path)
        file_targets = explicit_targets
        if anonymize_filenames:
            # il nome del file non compare mai tra le copie, nemmeno durante l'elaborazione
            out_path = output_dir / f".clin-{os.getpid()}-{idx}{out_ext}"
            # «Mario_Rossi_cartella_clinica.pdf»: Mario Rossi va tolto anche dal documento, se c'e'
            own = path_names(src_path.stem) + path_names(src_path.parent.name)
            words = [re.split(r"[\s_\-.]+", n) for n in own]
            extra = {" ".join(w) for w in words} | {" ".join(reversed(w)) for w in words} | {
                t for w in words for t in w if len(t) >= 4 and t.casefold() not in _PATH_PARTICLES}
            if extra:
                file_targets = list(explicit_targets or []) + sorted(extra)

        if out_path.resolve() == src_path.resolve():
            res = FileResult(input_path=src_path,
                             error="Il file di output coincide con l'input.")
        elif ext == ".pdf" or ext in clin_ocr.IMAGE_SUFFIXES:
            res = anonymize_document(
                src_path,
                out_path,
                sensitivity_level=sensitivity_level,
                remove_images=remove_images,
                explicit_targets=file_targets,
                whitelist_words=whitelist_words,
                fill_color=fill_color,
                keep_labels=keep_labels,
                sanitize_metadata=sanitize_metadata,
                verify_output=verify_output,
                should_cancel=should_cancel,
                propagate_names=propagate_names,
            )
        else:
            # Import ritardato: il motore tabellare importa a sua volta da qui.
            from tabular_engine import anonymize_table, is_table_file

            if is_table_file(src_path):
                if table_settings is None:
                    res = FileResult(input_path=src_path,
                                     error="Impostazioni tabellari mancanti.")
                else:
                    res = anonymize_table(src_path, out_path, table_settings,
                                          should_cancel=should_cancel)
            elif ext in {".txt", ".md", ".docx", ".pptx"} | TEXT_ONLY_SUFFIXES:
                from clin_text import anonymize_prose_document
                reg = getattr(table_settings, "registry", None) if table_settings else None
                res = anonymize_prose_document(
                    src_path, out_path, sensitivity_level=sensitivity_level,
                    explicit_targets=file_targets, whitelist_words=whitelist_words,
                    registry=reg,
                )
            else:
                res = FileResult(input_path=src_path,
                                 error=f"Formato non supportato: {ext}")

        if anonymize_filenames and res.ok and res.output_path and res.output_path.exists():
            # copie per gli agenti: ogni file riceve un nome neutro (FILE-0001), senza decidere se il nome vero
            # sia sensibile; altrove si toglie dal nome cio' che vi si riconosce
            clean = name_for(src_path) if name_for else safe_output_stem(
                src_path.stem, sensitivity_level, res.detected_names, explicit_targets)
            target = output_dir / f"{clean}{suffix}{out_ext}"
            if clean != src_path.stem or not overwrite:
                target = _unique_path(target)
            if res.output_path != target:
                try:
                    res.output_path.rename(target)
                    res.output_path = target
                except OSError as exc:
                    res.warnings.append(f"Nome del file non ripulito: {exc}")
        elif anonymize_filenames and out_path.name.startswith(".clin-"):
            out_path.unlink(missing_ok=True)   # elaborazione fallita: niente file a meta'
        res.detected_names = []
        res.durata = int((time.monotonic() - inizio) * 1000)

        collected.results.append(res)
        if result_callback:
            result_callback(res)
        if progress_callback:
            progress_callback(idx, total, src_path.name)

    return collected.processed, collected.total_redactions
