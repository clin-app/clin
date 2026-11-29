"""
Fabbrica di dati di addestramento per il modello dei dati personali sanitari (GLiNER2).

Genera documenti clinici inventati con la posizione esatta di ogni dato personale, in molte lingue e nelle
forme in cui Clin li legge davvero: lettere e referti, tabelle esportate, messaggi, trascrizioni, testo
estratto da PDF (a capo spezzati, colonne, intestazioni ripetute), testo letto dall'OCR (lettere scambiate,
accenti persi, trattini, segni di firme e timbri), tutto maiuscolo o tutto minuscolo.

Ogni esempio contiene anche cio' che NON va coperto, perche' il modello impari la differenza dal contesto:
eponimi (segno di Murphy, morbo di Crohn), microrganismi, farmaci, scale, reparti, cognomi che sono parole
(«ferro sierico», «costa toracica»).

Nessun dato reale: nomi, indirizzi e codici sono generati (Faker e codici con carattere di controllo valido).
Il benchmark di tests/benchmark NON e' usato qui: resta una prova esterna.

    addestramento/lavoro/venv/bin/python addestramento/fabbrica.py --esempi 200000 --seme 1 --uscita lavoro/train.jsonl
"""
from __future__ import annotations

import argparse
import json
import random
import re
import string
import sys
import unicodedata
from pathlib import Path
from typing import List, Optional, Tuple

from faker import Faker

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests" / "benchmark"))
from generate import cf_check, luhn_digit  # noqa: E402  (solo i caratteri di controllo dei codici)

# --------------------------------------------------------------------------- etichette
LABELS = {
    "person": "Nome di una persona: paziente, familiare, medico, infermiere, operatore, anche solo cognome o "
              "nome, iniziali con cognome, scritto in qualunque forma",
    "address": "Indirizzo di residenza o domicilio: via, numero, CAP, citta'",
    "date_of_birth": "Data di nascita di una persona",
    "phone_number": "Numero di telefono, cellulare o fax",
    "email": "Indirizzo email",
    "national_id_number": "Codice fiscale, tessera sanitaria, numero di previdenza sociale o altro identificativo nazionale",
    "medical_record_number": "Numero di cartella clinica, nosologico, episodio, accettazione, protocollo, ricetta",
    "document_number": "Numero di carta d'identita', passaporto o patente",
    "iban": "Coordinate bancarie IBAN",
    "healthcare_facility": "Nome proprio di un ospedale, clinica, ASL o struttura sanitaria (non il reparto)",
}

# --------------------------------------------------------------------------- persone
# lingua del documento -> localizzazioni dei nomi (in un ospedale italiano ci sono pazienti di tutto il mondo)
NAME_LOCALES = {
    "it": ["it_IT"] * 10 + ["ro_RO", "pl_PL", "uk_UA", "en_GB", "fr_FR", "de_DE", "es_ES", "pt_BR", "ar_EG",
                            "zh_CN", "hi_IN", "tr_TR", "nl_NL", "hr_HR", "sk_SK", "fil_PH", "en_NG", "ka_GE", "sq_AL"],
    "en": ["en_GB", "en_US", "en_IE", "en_IN", "en_NG", "it_IT", "pl_PL", "es_ES"],
    "fr": ["fr_FR", "fr_CH", "fr_CA", "ar_EG", "it_IT", "pt_PT"],
    "de": ["de_DE", "de_AT", "de_CH", "tr_TR", "pl_PL", "it_IT", "hr_HR"],
    "es": ["es_ES", "es_MX", "es_AR", "es_CO", "it_IT", "ro_RO"],
    "pt": ["pt_PT", "pt_BR", "it_IT", "es_ES"],
    "nl": ["nl_NL", "nl_BE", "tr_TR", "ar_EG", "it_IT"],
}
_FAKERS = {}
# nomi in alfabeti non latini: nei documenti italiani compaiono traslitterati
PINYIN = ["Wang Wei", "Li Na", "Zhang Wei", "Liu Yang", "Chen Jie", "Yang Fang", "Huang Min", "Zhao Lei", "Wu Xia",
          "Zhou Jun", "Xu Ming", "Sun Li", "Hu Bin", "Zhu Hong", "Gao Yan", "Lin Tao", "He Ping", "Guo Qiang"]
ARABIC = ["Mohamed El Amrani", "Fatima Zahra Benali", "Ahmed Hassan", "Youssef Ait Lahcen", "Khadija Ouali",
          "Omar Haddad", "Amina Belkacem", "Karim Mansour", "Rachid Bouzid", "Salma Cherkaoui", "Hassan Abdi"]
CYRILLIC = ["Olena Kovalenko", "Oleksandr Shevchenko", "Iryna Bondarenko", "Dmytro Melnyk", "Natalia Ivanova",
            "Sergei Petrov", "Tetiana Kravchenko", "Andrii Tkachenko", "Ludmila Smirnova"]
GEORGIAN = ["Giorgi Beridze", "Nino Kapanadze", "Levan Gelashvili", "Tamar Lomidze"]


def faker(loc: str) -> Faker:
    if loc not in _FAKERS:
        try:
            _FAKERS[loc] = Faker(loc)
        except AttributeError:
            _FAKERS[loc] = Faker("it_IT")
    return _FAKERS[loc]


def ascii_ok(s: str) -> bool:
    return all(unicodedata.category(c)[0] in "LZPM" and (ord(c) < 0x250 or c in "ȘșȚț") for c in s if c.isalpha())


class Person:
    def __init__(self, rng: random.Random, lang: str, sex: Optional[str] = None):
        self.sex = sex or rng.choice("MF")
        loc = rng.choice(NAME_LOCALES[lang])
        f = faker(loc)
        first = last = ""
        if loc in ("zh_CN",):
            first, last = rng.choice(PINYIN).split()[::-1]
        elif loc in ("ar_EG",):
            parts = rng.choice(ARABIC).split()
            first, last = " ".join(parts[:-1]), parts[-1]
        elif loc in ("uk_UA",) and rng.random() < 0.7:
            first, last = rng.choice(CYRILLIC).split()
        elif loc in ("ka_GE",):
            first, last = rng.choice(GEORGIAN).split()
        else:
            for _ in range(6):
                first = f.first_name_female() if self.sex == "F" else f.first_name_male()
                last = f.last_name()
                if ascii_ok(first + last):
                    break
            else:
                first, last = rng.choice(["Mario", "Luca", "Anna"]), rng.choice(["Rossi", "Conti", "Greco"])
        if rng.random() < 0.08 and lang == "it":   # doppio nome, cognome con particella
            first += " " + faker("it_IT").first_name_female() if self.sex == "F" else ""
        if rng.random() < 0.06:
            last = rng.choice(["De ", "Di ", "Lo ", "La ", "Del ", "Della ", "D'", "Van ", "Mac", "O'"]) + last
        self.first, self.last = first.strip(), last.strip()
        self.birth = (rng.randint(1920, 2024), rng.randint(1, 12), rng.randint(1, 28))

    def name(self, rng: random.Random, form: Optional[str] = None) -> str:
        f, l = self.first, self.last
        form = form or rng.choices(["fl", "LF", "lf", "LF,", "Lf,", "il", "li", "l", "L", "f", "low"],
                                   [30, 18, 12, 5, 4, 5, 3, 10, 3, 4, 3])[0]
        return {"fl": f"{f} {l}", "LF": f"{l.upper()} {f.upper()}", "lf": f"{l} {f}", "LF,": f"{l.upper()}, {f}",
                "Lf,": f"{l}, {f}", "il": f"{f[0]}. {l}", "li": f"{l} {f[0]}.", "l": l, "L": l.upper(), "f": f,
                "low": f"{f} {l}".lower()}[form]


# --------------------------------------------------------------------------- codici validi
_BELFIORE = ["H501", "F205", "F839", "L219", "A944", "D612", "G273", "L736", "C351", "F158", "Z100", "Z404", "Z129"]


def make_cf(p: Person, rng: random.Random) -> str:
    def part(word: str, is_name: bool) -> str:
        w = "".join(c for c in unicodedata.normalize("NFD", word.upper()) if c.isalpha() and c.isascii())
        cons = [c for c in w if c not in "AEIOU"]
        vow = [c for c in w if c in "AEIOU"]
        if is_name and len(cons) >= 4:
            cons = [cons[0], cons[2], cons[3]]
        return ("".join(cons + vow) + "XXX")[:3]
    y, m, d = p.birth
    s = part(p.last, False) + part(p.first, True) + f"{y % 100:02d}" + "ABCDEHLMPRST"[m - 1] \
        + f"{d + (40 if p.sex == 'F' else 0):02d}" + rng.choice(_BELFIORE)
    return s + cf_check(s)


def make_team(rng) -> str:
    body = "80380" + "".join(rng.choice(string.digits) for _ in range(14))
    return body + luhn_digit(body)


def make_iban(rng) -> str:
    cc = rng.choice(["IT", "IT", "IT", "DE", "FR", "ES", "NL", "PT"])
    bban = "".join(rng.choice(string.ascii_uppercase if i == 0 and cc == "IT" else string.digits) for i in range(23))
    num = "".join(str(int(c, 36)) for c in bban + cc + "00")
    raw = f"{cc}{98 - int(num) % 97:02d}{bban}"
    return " ".join(raw[i:i + 4] for i in range(0, len(raw), 4)) if rng.random() < 0.5 else raw


def make_phone(rng, lang="it") -> str:
    if lang != "it" and rng.random() < 0.7:
        return faker({"en": "en_GB", "fr": "fr_FR", "de": "de_DE", "es": "es_ES", "pt": "pt_PT", "nl": "nl_NL"}[lang]).phone_number()
    a, b, c = f"3{rng.randint(20, 99)}", f"{rng.randint(100, 999)}", f"{rng.randint(1000, 9999)}"
    p = rng.choice([f"{a} {b} {c}", f"{a}.{b}.{c}", f"{a}{b}{c}", f"{a}-{b}{c}", f"{a} {b}{c}",
                    f"0{rng.randint(2, 99)} {rng.randint(100000, 9999999)}", f"0{rng.randint(2, 99)}/{rng.randint(100000, 999999)}"])
    return rng.choice(["+39 ", "0039 ", "", "", ""]) + p


def make_email(p: Person, rng) -> str:
    def clean(s):
        return re.sub(r"[^a-z]", "", unicodedata.normalize("NFD", s.lower()).encode("ascii", "ignore").decode())
    dom = rng.choice(["gmail.com", "libero.it", "yahoo.it", "hotmail.com", "outlook.it", "virgilio.it", "pec.it",
                      "ospedale.it", "asl.it", "icloud.com", "web.de", "orange.fr"])
    user = rng.choice([f"{clean(p.first)}.{clean(p.last)}", f"{clean(p.first)[0]}{clean(p.last)}",
                       f"{clean(p.last)}{rng.randint(1, 99)}", f"{clean(p.first)}_{clean(p.last)}{rng.randint(50, 99)}"])
    return f"{user}@{dom}"


def make_mrn(rng) -> str:
    return rng.choice([f"{rng.randint(2015, 2026)}/{rng.randint(1000, 999999):06d}", f"{rng.randint(10**7, 10**10)}",
                       f"{rng.choice(string.ascii_uppercase)}{rng.randint(100000, 9999999)}",
                       f"{rng.randint(2015, 2026)}{rng.randint(100000, 999999)}",
                       f"N.{rng.randint(10000, 99999)}/{rng.randint(15, 26)}"])


def make_doc(rng) -> str:
    return rng.choice([f"C{rng.choice(string.ascii_uppercase)}{rng.randint(10000, 99999)}{rng.choice(string.ascii_uppercase)}{rng.choice(string.ascii_uppercase)}",
                       f"{rng.choice(string.ascii_uppercase)}{rng.choice(string.ascii_uppercase)}{rng.randint(1000000, 9999999)}",
                       f"U1{rng.randint(1000000, 9999999)}{rng.choice(string.ascii_uppercase)}",
                       f"AY {rng.randint(1000000, 9999999)}"])


MONTHS = {"it": ["gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio", "agosto", "settembre", "ottobre",
                 "novembre", "dicembre"],
          "en": ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
                 "November", "December"],
          "fr": ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
                 "novembre", "décembre"],
          "de": ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober",
                 "November", "Dezember"],
          "es": ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
                 "noviembre", "diciembre"],
          "pt": ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro",
                 "novembro", "dezembro"],
          "nl": ["januari", "februari", "maart", "april", "mei", "juni", "juli", "augustus", "september", "oktober",
                 "november", "december"]}


def fmt_date(ymd, rng, lang="it") -> str:
    y, m, d = ymd
    return rng.choice([f"{d:02d}/{m:02d}/{y}", f"{d}/{m}/{y}", f"{d:02d}.{m:02d}.{y}", f"{d:02d}-{m:02d}-{y}",
                       f"{y}-{m:02d}-{d:02d}", f"{d} {MONTHS[lang][m - 1]} {y}", f"{d:02d}/{m:02d}/{y % 100:02d}"])


def make_address(rng, lang="it") -> str:
    if lang == "it" or rng.random() < 0.2:
        f = faker("it_IT")
        street = rng.choice([f.street_name(), f.street_name(), f"Via {faker('it_IT').last_name()}",
                             f"Piazza {faker('it_IT').last_name()}", f"Viale {faker('it_IT').first_name()} {faker('it_IT').last_name()}"])
        num = rng.choice([str(rng.randint(1, 250)), f"{rng.randint(1, 120)}/{rng.choice('ABC')}", f"{rng.randint(1, 90)} int. {rng.randint(1, 20)}"])
        city = f.city()
        return rng.choice([f"{street} {num}, {f.postcode()} {city}", f"{street}, {num} - {city}",
                           f"{street} n. {num} {city} ({f.state_abbr()})", f"{street} {num}", f"{street} {num}, {city}"])
    loc = {"en": "en_GB", "fr": "fr_FR", "de": "de_DE", "es": "es_ES", "pt": "pt_PT", "nl": "nl_NL"}.get(lang, "en_GB")
    return faker(loc).address().replace("\n", ", ")


def make_facility(rng, lang="it") -> str:
    city = faker("it_IT").city() if lang == "it" else faker({"en": "en_GB", "fr": "fr_FR", "de": "de_DE", "es": "es_ES",
                                                              "pt": "pt_PT", "nl": "nl_NL"}[lang]).city()
    saint = rng.choice(["San Raffaele", "Sant'Orsola", "San Matteo", "Santa Maria Nuova", "San Gerardo", "Niguarda",
                        "Careggi", "Le Molinette", "Gemelli", "San Martino", "Cardarelli", "Sant'Eugenio", "Villa Sofia",
                        "San Giovanni Bosco", "Santa Chiara", "Mauriziano", "San Paolo", "Fatebenefratelli"])
    return rng.choice({
        "it": [f"Ospedale {saint}", f"Policlinico {saint}", f"Azienda Ospedaliera {saint}", f"ASST {city}",
               f"Presidio Ospedaliero di {city}", f"Casa di Cura Villa {faker('it_IT').first_name_female()}",
               f"ASL {city} {rng.randint(1, 5)}", f"IRCCS {saint}", f"Ospedale Civile di {city}", f"AUSL di {city}"],
        "en": [f"{city} General Hospital", f"St {faker('en_GB').first_name()}'s Hospital", f"Royal {city} Infirmary"],
        "fr": [f"CHU de {city}", f"Hôpital {saint}", f"Clinique {faker('fr_FR').last_name()}"],
        "de": [f"Klinikum {city}", f"Universitätsklinikum {city}", f"St.-{faker('de_DE').first_name()}-Hospital"],
        "es": [f"Hospital Universitario de {city}", f"Hospital {saint}", f"Clínica {faker('es_ES').last_name()}"],
        "pt": [f"Hospital de {city}", f"Centro Hospitalar de {city}"],
        "nl": [f"Ziekenhuis {city}", f"UMC {city}", f"{faker('nl_NL').last_name()} Ziekenhuis"],
    }[lang])


# --------------------------------------------------------------------------- cio' che NON va coperto
EPONYMS = ["segno di Murphy", "segno di Blumberg", "manovra di Lasègue", "segno di Giordano", "riflesso di Babinski",
           "test di Romberg", "manovra di Mingazzini", "morbo di Parkinson", "malattia di Crohn", "linfoma di Hodgkin",
           "malattia di Alzheimer", "sindrome di Down", "sindrome di Cushing", "morbo di Basedow", "test di Coombs",
           "intradermoreazione di Mantoux", "colorazione di Ziehl-Neelsen", "scala di Glasgow", "classificazione di Killip",
           "criteri di Duke", "punteggio di Wells", "manovra di Valsalva", "segno di Rovsing", "segno di Homans",
           "tiroidite di Hashimoto", "sindrome di Guillain-Barré", "malattia di Kawasaki", "ernia di Spigelio",
           "diverticolo di Meckel", "esofago di Barrett", "frattura di Colles", "sindrome di Sjögren", "test di Schirmer",
           "manovra di Heimlich", "anello di Waldeyer", "legamento di Treitz", "triade di Charcot", "sindrome di Marfan",
           "morbo di Paget", "malattia di Wilson", "corea di Huntington", "sarcoma di Ewing", "tumore di Wilms",
           "Murphy's sign", "Parkinson's disease", "Crohn's disease", "Glasgow Coma Scale", "maladie de Crohn",
           "Morbus Parkinson", "enfermedad de Alzheimer", "Gram positivo", "piastrine (conta di Bürker)"]
MICROBES = ["Klebsiella pneumoniae", "Escherichia coli", "Staphylococcus aureus", "Pseudomonas aeruginosa",
            "Chlamydophila pneumoniae", "Enterococcus faecium", "Candida albicans", "Acinetobacter baumannii",
            "Clostridioides difficile", "Streptococcus pneumoniae", "Mycobacterium tuberculosis", "Legionella pneumophila",
            "Proteus mirabilis", "Serratia marcescens", "Moraxella catarrhalis", "Haemophilus influenzae",
            "Listeria monocytogenes", "Neisseria meningitidis", "Helicobacter pylori", "Stenotrophomonas maltophilia",
            "Enterobacter cloacae", "Aspergillus fumigatus", "Cryptococcus neoformans", "Bordetella pertussis"]
DRUGS = ["Augmentin", "Eliquis", "Coumadin", "Lasix", "Pradaxa", "Xarelto", "Tachipirina", "Brufen", "Lantus",
         "Humalog", "Cardioaspirin", "Congescor", "Triatec", "Norvasc", "Pantorc", "Clexane", "Seleparina", "Zitromax",
         "Rocefin", "Tavanic", "Bactrim", "Medrol", "Bentelan", "Ventolin", "Spiriva", "Keppra", "Depakin", "Eutirox",
         "amoxicillina/clavulanato", "piperacillina/tazobactam", "meropenem", "vancomicina", "enoxaparina", "furosemide",
         "bisoprololo", "ramipril", "atorvastatina", "metformina", "insulina glargine", "apixaban", "levotiroxina",
         "pantoprazolo", "ceftriaxone", "ciprofloxacina", "prednisone", "salbutamolo", "morfina", "paracetamolo"]
SCALES = ["NYHA III", "CHA2DS2-VASc 4", "HAS-BLED 2", "GCS 15", "NRS 6/10", "MMSE 24/30", "Barthel 45", "Braden 14",
          "Child-Pugh B", "MELD 18", "SOFA 6", "qSOFA 2", "ASA III", "Karnofsky 70", "ECOG 1", "APGAR 9/10", "TNM pT2N0M0",
          "Gleason 3+4", "BI-RADS 4", "Killip II", "EuroSCORE II 3,2%", "CURB-65 2", "Wells 4", "Norton 12"]
WORD_SURNAMES = ["ferro sierico 40 ug/dL", "costa toracica", "neri i reperti", "sangue rosso vivo", "colore bianco",
                 "pelle rosa", "speranza di vita", "la gloria del PS", "flusso Doppler", "il sole e il vento",
                 "valore di Ferro", "Costa: nulla da segnalare", "Bianco: assenza di lesioni", "stato di Grazia",
                 "Leone (segno zodiacale) non rilevante", "Fiore di Bach", "Rosa dei venti", "Pietra miliare"]
DEPTS = ["U.O.C. Medicina Interna", "U.O. Cardiologia", "Reparto di Chirurgia Generale", "Pronto Soccorso",
         "Terapia Intensiva", "UTIC", "Sala Operatoria 3", "Day Hospital Oncologico", "Ambulatorio di Pneumologia",
         "Servizio di Radiologia", "Laboratorio Analisi", "Medicina d'Urgenza", "Stroke Unit", "Ortopedia e Traumatologia",
         "Ostetricia e Ginecologia", "Neonatologia", "Geriatria", "Nefrologia e Dialisi", "Ematologia"]
DIAG = ["polmonite lobare destra", "scompenso cardiaco acuto", "BPCO riacutizzata", "NSTEMI", "fibrillazione atriale",
        "sepsi urinaria", "ictus ischemico", "frattura di femore", "colecistite acuta", "pancreatite acuta",
        "insufficienza renale acuta", "embolia polmonare", "diabete mellito tipo 2 scompensato", "anemia sideropenica",
        "cirrosi epatica", "neoplasia polmonare", "pielonefrite", "TIA", "crisi epilettica", "appendicite acuta"]
LAB = ["Hb 11,2 g/dL", "GB 12.400/mm3", "PLT 245.000/mm3", "PCR 8,4 mg/dL", "creatinina 1,3 mg/dL", "Na 138 mEq/L",
       "K 4,1 mEq/L", "INR 2,5", "troponina 0,12 ng/mL", "BNP 850 pg/mL", "glicemia 145 mg/dL", "HbA1c 7,8%",
       "procalcitonina 2,1 ng/mL", "D-dimero 1200 ng/mL", "lattati 2,4 mmol/L", "SpO2 94% in aria ambiente",
       "PA 135/80 mmHg", "FC 92 bpm", "TC 38,2 °C", "pH 7,32 pCO2 52 mmHg"]
KIN = {"it": ["la moglie", "il marito", "la figlia", "il figlio", "la sorella", "il fratello", "la madre", "il padre",
              "la nipote", "la badante", "il compagno", "la caregiver"],
       "en": ["his wife", "her husband", "the daughter", "the son", "the caregiver"],
       "fr": ["sa femme", "son mari", "sa fille", "son fils"], "de": ["die Ehefrau", "der Ehemann", "die Tochter", "der Sohn"],
       "es": ["su esposa", "su marido", "su hija", "su hijo"], "pt": ["a esposa", "o marido", "a filha"],
       "nl": ["zijn vrouw", "haar man", "de dochter"]}
TITLES = {"it": ["Dott.", "Dott.ssa", "Dr.", "Prof.", "Inf.", "Sig.", "Sig.ra", "dott.", "Dott. ssa"],
          "en": ["Dr", "Dr.", "Prof.", "Mr", "Mrs", "Ms", "Nurse"], "fr": ["Dr", "Pr", "M.", "Mme"],
          "de": ["Dr.", "Prof. Dr.", "Herr", "Frau"], "es": ["Dr.", "Dra.", "Sr.", "Sra."], "pt": ["Dr.", "Dra.", "Sr."],
          "nl": ["Dr.", "dhr.", "mevr."]}


# --------------------------------------------------------------------------- documento con posizioni esatte
class Doc:
    def __init__(self):
        self.parts: List[Tuple[str, Optional[str]]] = []

    def t(self, s: str) -> "Doc":
        self.parts.append((s, None))
        return self

    def v(self, s: str, label: str) -> "Doc":
        self.parts.append((s, label))
        return self

    def n(self, s: str) -> "Doc":   # contenuto clinico da NON coprire (segnato solo per le statistiche)
        self.parts.append((s, "_neg"))
        return self


# --------------------------------------------------------------------------- modelli di documento (italiano)
def _people(rng, lang):
    pat = Person(rng, lang)
    doc = Person(rng, lang)
    doc2 = Person(rng, lang)
    kin = Person(rng, lang)
    if rng.random() < 0.3:
        kin.last = pat.last   # il familiare ha spesso lo stesso cognome
    return pat, doc, doc2, kin


def _clinical(d: Doc, rng, n=3):
    pool = [lambda: d.t("Esame obiettivo: ").n(rng.choice(EPONYMS)).t(" negativo. "),
            lambda: d.t("Esami: ").n(", ".join(rng.sample(LAB, 3))).t(". "),
            lambda: d.t("Isolato in emocoltura: ").n(rng.choice(MICROBES)).t(". "),
            lambda: d.t("Terapia: ").n(rng.choice(DRUGS)).t(f" {rng.choice(['1 cp', '500 mg', '1 g x 3/die', '40 mg sc', '5 mg'])}. "),
            lambda: d.t("Score: ").n(rng.choice(SCALES)).t(". "),
            lambda: d.t("Note: ").n(rng.choice(WORD_SURNAMES)).t(". "),
            lambda: d.t("Diagnosi: ").n(rng.choice(DIAG)).t(". "),
            lambda: d.t("In anamnesi ").n(rng.choice(EPONYMS)).t(" e ").n(rng.choice(DIAG)).t(". "),
            lambda: d.t("Trasferito presso ").n(rng.choice(DEPTS)).t(". ")]
    for f in rng.sample(pool, min(n, len(pool))):
        f()
        if rng.random() < 0.5:
            d.t("\n")


def t_lettera(rng, lang="it"):
    pat, med, med2, kin = _people(rng, lang)
    d = Doc()
    d.v(make_facility(rng), "healthcare_facility").t("\n").n(rng.choice(DEPTS)).t("\n\n")
    d.t(rng.choice(["LETTERA DI DIMISSIONE", "Lettera di dimissione", "RELAZIONE CLINICA DI DIMISSIONE"])).t("\n\n")
    lab = rng.choice(["Paziente: ", "Sig. ", "Nominativo: ", "Cognome e nome: ", "Assistito: ", "Il paziente ", "Gentile collega, dimettiamo "])
    d.t(lab).v(pat.name(rng), "person").t(rng.choice([", nato il ", " nata il ", " - n. ", ", nato a " + faker("it_IT").city() + " il "]))
    d.v(fmt_date(pat.birth, rng), "date_of_birth").t("\n")
    if rng.random() < 0.7:
        d.t(rng.choice(["C.F. ", "Codice fiscale: ", "CF: ", "cod. fisc. "])).v(make_cf(pat, rng), "national_id_number").t("\n")
    if rng.random() < 0.4:
        d.t("Tessera sanitaria: ").v(make_team(rng), "national_id_number").t("\n")
    if rng.random() < 0.5:
        d.t(rng.choice(["Residente in ", "Residenza: ", "Domicilio: ", "Indirizzo: "])).v(make_address(rng), "address").t("\n")
    if rng.random() < 0.5:
        d.t(rng.choice(["Tel. ", "Cell. ", "Recapito: ", "tel: "])).v(make_phone(rng), "phone_number").t("\n")
    if rng.random() < 0.5:
        d.t(rng.choice(["N. nosologico: ", "Cartella n. ", "Episodio ", "N° ricovero: ", "SDO n. "])).v(make_mrn(rng), "medical_record_number").t("\n")
    d.t("\n").t(rng.choice(["Ricoverato dal ", "Degenza dal ", "Ricovero dal "])).t(fmt_date((2026, rng.randint(1, 9), rng.randint(1, 28)), rng))
    d.t(" per ").n(rng.choice(DIAG)).t(". ")
    if rng.random() < 0.7:
        d.t(rng.choice(["Riferisce ", "Accompagnato da ", "Presente al colloquio ", "Caregiver di riferimento: "]))
        d.t(rng.choice(KIN["it"]) + " ").v(kin.name(rng, rng.choice(["fl", "f", "fl", "lf"])), "person")
        if rng.random() < 0.5:
            d.t(" (tel. ").v(make_phone(rng), "phone_number").t(")")
        d.t(". ")
    if rng.random() < 0.5:
        d.t(rng.choice(["Il sig. ", "La sig.ra ", "Il paziente ", ""])).v(pat.name(rng, rng.choice(["l", "L", "li"])), "person").t(" ha tollerato la terapia. ")
    d.t("\n")
    _clinical(d, rng, rng.randint(2, 5))
    d.t("\n").t(rng.choice(["Si consiglia controllo presso ", "Visita di controllo con "]))
    d.t(rng.choice(TITLES["it"][:4]) + " ").v(med2.name(rng, rng.choice(["fl", "l", "il"])), "person").t(".\n\n")
    d.t(rng.choice(["Distinti saluti\n", "Cordiali saluti,\n", "Il Medico\n", "In fede\n", ""]))
    if rng.random() < 0.3:
        d.t(signature_noise(rng) + "\n")
    d.t(rng.choice(TITLES["it"][:4]) + " ").v(med.name(rng, rng.choice(["fl", "lf", "LF", "il"])), "person").t("\n")
    if rng.random() < 0.3:
        d.t("Documento firmato digitalmente da ").v(med.name(rng, "LF"), "person").t("\n")
    return d


def t_referto(rng, lang="it"):
    pat, med, _, _ = _people(rng, lang)
    d = Doc()
    if rng.random() < 0.8:
        d.v(make_facility(rng), "healthcare_facility").t(" - ")
    d.n(rng.choice(["Servizio di Radiologia", "Laboratorio di Microbiologia", "U.O. Cardiologia", "Anatomia Patologica"])).t("\n")
    d.t(rng.choice(["Cognome: ", "COGNOME "])).v(pat.last if rng.random() < 0.5 else pat.last.upper(), "person")
    d.t(rng.choice(["  Nome: ", " NOME "])).v(pat.first if rng.random() < 0.5 else pat.first.upper(), "person").t("\n")
    d.t(rng.choice(["Data di nascita: ", "Nato il ", "DN: "])).v(fmt_date(pat.birth, rng), "date_of_birth")
    d.t(rng.choice(["   Sesso: ", "  "])).t(pat.sex).t("\n")
    d.t(rng.choice(["ID paziente: ", "Accettazione n. ", "Prot. "])).v(make_mrn(rng), "medical_record_number").t("\n")
    d.t(rng.choice(["Richiedente: ", "Medico inviante: "])).t(rng.choice(TITLES["it"][:3]) + " ").v(Person(rng, lang).name(rng, rng.choice(["fl", "l", "lf"])), "person").t("\n\n")
    d.t(rng.choice(["ESAME: ", "Esame eseguito: "])).n(rng.choice(["RX torace 2P", "TC addome con mdc", "Ecografia addome completo",
                                                                    "Ecocardiogramma", "RM encefalo", "Emocoltura", "Urinocoltura", "Biopsia epatica"])).t("\n")
    d.t("REFERTO: ")
    _clinical(d, rng, rng.randint(2, 4))
    d.t("\n").t(rng.choice(["Il medico refertante: ", "Refertato da ", "Firma: "])).t(rng.choice(TITLES["it"][:4]) + " ")
    d.v(med.name(rng, rng.choice(["fl", "LF", "il", "lf"])), "person").t("\n")
    if rng.random() < 0.3:
        d.t(signature_noise(rng))
    return d


def t_tabella(rng, lang="it"):
    """Tabella come la estrae Clin da Excel e CSV: righe con separatori."""
    d = Doc()
    sep = rng.choice([" | ", "; ", ",", "\t"])
    cols = rng.choice([["Cognome", "Nome", "Data nascita", "CF", "Reparto", "Diagnosi"],
                       ["Paziente", "Nato il", "Telefono", "Esito", "Germe"],
                       ["ID", "Nominativo", "DN", "Indirizzo", "Farmaco"],
                       ["N. cartella", "Cognome Nome", "Medico", "Score"]])
    d.t(sep.join(cols) + "\n")
    for _ in range(rng.randint(3, 9)):
        p = Person(rng, lang)
        cells = []
        for c in cols:
            cells.append({
                "Cognome": (p.last, "person"), "Nome": (p.first, "person"), "Data nascita": (fmt_date(p.birth, rng), "date_of_birth"),
                "CF": (make_cf(p, rng), "national_id_number"), "Reparto": (rng.choice(DEPTS), "_neg"),
                "Diagnosi": (rng.choice(DIAG), "_neg"), "Paziente": (p.name(rng, rng.choice(["LF", "fl", "lf"])), "person"),
                "Nato il": (fmt_date(p.birth, rng), "date_of_birth"), "Telefono": (make_phone(rng), "phone_number"),
                "Esito": (rng.choice(["vivo", "deceduto", "dimesso", "trasferito"]), None), "Germe": (rng.choice(MICROBES), "_neg"),
                "ID": (str(rng.randint(1, 999)), None), "Nominativo": (p.name(rng, rng.choice(["LF", "lf"])), "person"),
                "DN": (fmt_date(p.birth, rng), "date_of_birth"), "Indirizzo": (make_address(rng), "address"),
                "Farmaco": (rng.choice(DRUGS), "_neg"), "N. cartella": (make_mrn(rng), "medical_record_number"),
                "Cognome Nome": (p.name(rng, "LF"), "person"),
                "Medico": (Person(rng, lang).name(rng, rng.choice(["l", "il", "fl"])), "person"), "Score": (rng.choice(SCALES), "_neg"),
            }[c])
        for i, (val, lab) in enumerate(cells):
            if i:
                d.t(sep)
            (d.v(val, lab) if lab and lab != "_neg" else d.n(val) if lab == "_neg" else d.t(val))
        d.t("\n")
    return d


def t_messaggio(rng, lang="it"):
    """Email o chat tra colleghi, trascrizione di una nota vocale: niente etichette, solo contesto."""
    pat, med, _, kin = _people(rng, lang)
    d = Doc()
    d.t(rng.choice(["Ciao ", "Caro ", "Gentile ", "Buongiorno "])).v(med.name(rng, rng.choice(["f", "fl", "l"])), "person")
    d.t(rng.choice([", ti giro il caso di ", ", ieri e' arrivata in PS ", ", ho visto stamattina ", ", ti segnalo "]))
    d.v(pat.name(rng, rng.choice(["fl", "fl", "low", "lf"])), "person").t(f", {rng.randint(18, 99)} anni, ")
    d.t(rng.choice(["con ", "per ", "ricoverato per "])).n(rng.choice(DIAG)).t(". ")
    d.t(rng.choice(["La ", "Ha chiamato "])).t(rng.choice(KIN["it"]).split()[-1] + " ").v(kin.name(rng, "f"), "person")
    d.t(rng.choice([", si puo' richiamare al ", " al numero ", " "])).v(make_phone(rng), "phone_number").t(". ")
    if rng.random() < 0.4:
        d.t("Mi scrivi a ").v(make_email(med, rng), "email").t("? ")
    _clinical(d, rng, rng.randint(1, 3))
    d.t(rng.choice(["Grazie, ", "A presto, ", "Un saluto, "])).v(Person(rng, lang).name(rng, rng.choice(["f", "fl"])), "person")
    return d


def t_amministrativo(rng, lang="it"):
    """Consenso, certificato, modulo: tanti identificativi in fila."""
    pat, med, _, kin = _people(rng, lang)
    d = Doc()
    d.v(make_facility(rng), "healthcare_facility").t("\n").t(rng.choice(["CONSENSO INFORMATO", "CERTIFICATO MEDICO", "MODULO DI ACCETTAZIONE", "IMPEGNATIVA"])).t("\n")
    d.t("Il/la sottoscritto/a ").v(pat.name(rng, rng.choice(["fl", "LF"])), "person").t(", nato/a a ").t(faker("it_IT").city()).t(" il ")
    d.v(fmt_date(pat.birth, rng), "date_of_birth").t(", C.F. ").v(make_cf(pat, rng), "national_id_number")
    d.t(", residente in ").v(make_address(rng), "address").t(", documento ").t(rng.choice(["C.I. n. ", "passaporto n. ", "patente n. "]))
    d.v(make_doc(rng), "document_number").t(", tel. ").v(make_phone(rng), "phone_number").t(", email ").v(make_email(pat, rng), "email").t("\n")
    if rng.random() < 0.4:
        d.t("IBAN per il rimborso: ").v(make_iban(rng), "iban").t("\n")
    if rng.random() < 0.5:
        d.t("In qualita' di tutore/familiare: ").v(kin.name(rng, "fl"), "person").t("\n")
    d.t("dichiara di essere stato informato sull'intervento di ").n(rng.choice(["colecistectomia", "coronarografia", "artroprotesi d'anca", "endoscopia"])).t(".\n")
    d.t("Medico che acquisisce il consenso: ").t(rng.choice(TITLES["it"][:3]) + " ").v(med.name(rng), "person").t("\n")
    d.t("Firma del paziente ").t(signature_noise(rng) if rng.random() < 0.5 else "________________").t("\n")
    return d


def t_diario(rng, lang="it"):
    """Diario clinico e infermieristico: voci brevi, cognomi soli, sigle."""
    pat, _, _, kin = _people(rng, lang)
    d = Doc()
    for _ in range(rng.randint(3, 7)):
        d.t(f"{rng.randint(1, 28):02d}/{rng.randint(1, 12):02d} h {rng.randint(0, 23):02d}:{rng.choice(['00', '15', '30', '45'])} ")
        op = Person(rng, lang)
        r = rng.random()
        if r < 0.3:
            d.t("Pz ").v(pat.name(rng, rng.choice(["l", "L"])), "person").t(" ").n(rng.choice(["vigile, collaborante", "apiretico", "dolore NRS 4", "rifiuta la terapia"])).t(". ")
        elif r < 0.55:
            d.t("Contattata ").t(rng.choice(KIN["it"]).split()[-1] + " ").v(kin.name(rng, rng.choice(["f", "fl"])), "person").t(" al ").v(make_phone(rng), "phone_number").t(". ")
        else:
            d.n(rng.choice(LAB)).t(". ")
            if rng.random() < 0.4:
                d.t("Somministrato ").n(rng.choice(DRUGS)).t(". ")
        d.t(rng.choice(["Inf. ", "Firma: ", "(", "- "])).v(op.name(rng, rng.choice(["il", "l", "fl", "li"])), "person").t(rng.choice([")\n", "\n", ".\n"]))
    return d


T_OTHER = {
    "en": ("Discharge summary", "Patient: ", "date of birth", "Address: ", "Phone: ", "Hospital no. ", "Diagnosis: ", "Signed: ", "Seen with "),
    "fr": ("Compte rendu d'hospitalisation", "Patient : ", "né le", "Adresse : ", "Tél. : ", "N° de dossier : ", "Diagnostic : ", "Signé : ", "Accompagné de "),
    "de": ("Entlassungsbrief", "Patient: ", "geb. am", "Anschrift: ", "Tel.: ", "Fallnummer: ", "Diagnose: ", "Gez. ", "In Begleitung von "),
    "es": ("Informe de alta", "Paciente: ", "nacido el", "Dirección: ", "Tel.: ", "N.º de historia: ", "Diagnóstico: ", "Firmado: ", "Acompañado por "),
    "pt": ("Nota de alta", "Doente: ", "nascido em", "Morada: ", "Tel.: ", "Processo n.º ", "Diagnóstico: ", "Assinado: ", "Acompanhado por "),
    "nl": ("Ontslagbrief", "Patiënt: ", "geboren op", "Adres: ", "Tel.: ", "Dossiernummer: ", "Diagnose: ", "Getekend: ", "Begeleid door "),
}


def t_estero(rng, lang):
    title, plab, born, addr, tel, mrn, diag, signed, with_ = T_OTHER[lang]
    pat, med, _, kin = _people(rng, lang)
    d = Doc()
    d.v(make_facility(rng, lang), "healthcare_facility").t("\n" + title + "\n")
    d.t(plab).v(pat.name(rng, rng.choice(["fl", "LF", "lf"])), "person").t(f", {born} ").v(fmt_date(pat.birth, rng, lang), "date_of_birth").t("\n")
    if rng.random() < 0.6:
        d.t(addr).v(make_address(rng, lang), "address").t("\n")
    if rng.random() < 0.6:
        d.t(tel).v(make_phone(rng, lang), "phone_number").t("\n")
    d.t(mrn).v(make_mrn(rng), "medical_record_number").t("\n")
    d.t(diag).n(rng.choice(DIAG if lang == "it" else ["pneumonia", "heart failure", "COPD", "Crohn's disease", "sepsis",
                                                      "maladie de Crohn", "Morbus Parkinson", "neumonía", "pneumonie"])).t(". ")
    d.n(rng.choice(EPONYMS)).t(". ").n(rng.choice(MICROBES)).t(". ").n(rng.choice(DRUGS)).t(".\n")
    d.t(with_).v(kin.name(rng, rng.choice(["fl", "f"])), "person").t(".\n")
    d.t(signed).t(rng.choice(TITLES[lang]) + " ").v(med.name(rng, rng.choice(["fl", "il", "LF"])), "person").t("\n")
    return d


TEMPLATES = [(t_lettera, 26), (t_referto, 18), (t_tabella, 12), (t_messaggio, 12), (t_amministrativo, 8), (t_diario, 10)]


# --------------------------------------------------------------------------- come Clin legge davvero i documenti
OCR_SWAP = {"I": "l", "l": "I", "O": "0", "0": "O", "rn": "m", "m": "rn", "S": "5", "B": "8", "e": "c", "a": "o",
            "è": "e", "à": "a", "ò": "o", "ì": "i", "ù": "u", "é": "e", "1": "l", "ț": "-", "ș": "s", "ł": "l"}


def signature_noise(rng) -> str:
    """Cio' che l'OCR legge su una firma a mano o un timbro: frammenti senza senso."""
    junk = ["~", "lJ", "/\\", "ʃ", "Hlwq", "rnn", "ƒ", "»", "_—", "Jhgg", "ll/", "~~", "Q", "(@", "tW", "--", "|i"]
    return " ".join(rng.choice(junk) + rng.choice(["", rng.choice(string.ascii_letters)]) for _ in range(rng.randint(2, 6)))


def ocr_noise(s: str, rng, p: float) -> str:
    out, i = [], 0
    while i < len(s):
        two = s[i:i + 2]
        if two in OCR_SWAP and rng.random() < p:
            out.append(OCR_SWAP[two])
            i += 2
            continue
        c = s[i]
        r = rng.random()
        if c in OCR_SWAP and r < p:
            out.append(OCR_SWAP[c])
        elif c == " " and r < p / 3:
            out.append("")                    # parole attaccate
        elif c.isalpha() and r < p / 6:
            out.append(c + " ")               # parola spezzata
        else:
            out.append(c)
        i += 1
    return "".join(out)


def render(d: Doc, rng, mode: Optional[str] = None) -> Tuple[str, dict, list]:
    """Assembla il testo applicando una "lettura" (PDF, OCR, maiuscolo...) e tiene le posizioni esatte."""
    mode = mode or rng.choices(["pulito", "pdf", "ocr", "ocr_pesante", "maiuscolo", "minuscolo", "pdf_ocr"],
                       [34, 20, 18, 7, 5, 4, 12])[0]
    p = {"ocr": 0.03, "ocr_pesante": 0.09, "pdf_ocr": 0.04}.get(mode, 0.0)
    text, ents, negs = [], {k: [] for k in LABELS}, []
    pos = 0
    header = None
    if mode in ("pdf", "pdf_ocr") and rng.random() < 0.4:   # intestazione ripetuta e numeri di pagina
        header = rng.choice(["Pagina 1 di 2", "pag. 1/1", "Documento generato il 12/03/2026 alle 10:42", "Stampato da: sistema"])
    for s, lab in d.parts:
        if mode in ("pdf", "pdf_ocr") and lab is None and " " in s and rng.random() < 0.25:
            k = rng.choice([m.start() for m in re.finditer(" ", s)])
            s = s[:k] + "\n" + s[k + 1:]      # a capo del PDF a meta' frase (mai dentro un dato: resta intero)
        if p:
            s = ocr_noise(s, rng, p if lab not in LABELS else p * 0.8)
        if mode == "maiuscolo" or (mode == "ocr_pesante" and rng.random() < 0.2):
            s = s.upper()
        elif mode == "minuscolo":
            s = s.lower()
        if lab in LABELS and s.strip():
            lead = len(s) - len(s.lstrip())
            core = s.strip()
            ents[lab].append({"text": core, "start": pos + lead, "end": pos + lead + len(core)})
        elif lab == "_neg":
            negs.append(s.strip())
        text.append(s)
        pos += len(s)
        if header and lab is None and "\n" in s and rng.random() < 0.05:
            text.append(header + "\n")
            pos += len(header) + 1
    return "".join(text), ents, negs


def example(rng, mode: Optional[str] = None) -> dict:
    lang = rng.choices(["it", "en", "fr", "de", "es", "pt", "nl"], [70, 7, 5, 5, 5, 4, 4])[0]
    if lang == "it":
        fn = rng.choices([t for t, _ in TEMPLATES], [w for _, w in TEMPLATES])[0]
        d = fn(rng, "it")
    else:
        d = t_estero(rng, lang)
    text, ents, negs = render(d, rng, mode)
    for lab in ents:                      # stesso valore, stessa posizione: una sola volta
        seen, uniq = set(), []
        for e in ents[lab]:
            if (e["start"], e["end"]) not in seen:
                seen.add((e["start"], e["end"]))
                uniq.append(e)
        ents[lab] = uniq
    labels = list(LABELS) if rng.random() < 0.7 else rng.sample(list(LABELS), rng.randint(3, len(LABELS)))
    if "person" not in labels:
        labels.append("person")
    return {"input": text, "output": {"entities": {k: ents[k] for k in labels},
                                       "entity_descriptions": {k: LABELS[k] for k in labels}},
            "meta": {"lingua": lang, "negativi": negs}}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--esempi", type=int, default=1000)
    ap.add_argument("--seme", type=int, default=1)
    ap.add_argument("--uscita", required=True)
    ap.add_argument("--modo", default=None, help="pulito: testo senza rumore, base per fabbrica_file.py")
    a = ap.parse_args()
    rng = random.Random(a.seme)
    Faker.seed(a.seme)
    with open(a.uscita, "w", encoding="utf-8") as fh:
        for i in range(a.esempi):
            ex = example(rng, a.modo)
            for lab, vals in ex["output"]["entities"].items():
                for v in vals:
                    assert ex["input"][v["start"]:v["end"]] == v["text"], (lab, v)
            fh.write(json.dumps(ex, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
