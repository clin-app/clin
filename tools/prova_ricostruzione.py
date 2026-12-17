"""
Prova di ricostruzione: un agente che lavora SOLO sulle copie anonime arriva agli stessi risultati che avrebbe
ottenuto sui dati veri, una volta che Clin li riconduce ai nomi e alle date reali?

    python3 tools/prova_ricostruzione.py            # tutti gli scenari
    python3 tools/prova_ricostruzione.py 4 9        # solo alcuni

Per ogni scenario (dal piu' semplice al piu' complesso), con dati inventati:
  1. genera i documenti originali (PDF, scansioni, Word, Excel, CSV);
  2. esegue l'analisi sugli originali: e' il risultato atteso, con nomi e date veri;
  3. crea le copie con `clin copie` (come /clin), in una cartella dati di Clin separata;
  4. esegue LA STESSA analisi sulle copie, come farebbe l'agente, e ne scrive i risultati (CSV, Excel, Word,
     Markdown) con codici e date spostate;
  5. riconduce quei risultati ai dati reali con Clin;
  6. confronta, campo per campo, il risultato ricondotto con quello atteso.
"""
import csv
import io
import json
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import date, timedelta
from pathlib import Path

import fitz
import openpyxl
from docx import Document

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
NOMI = ["Giulia", "Mario", "Anna", "Luca", "Sara", "Paolo", "Elena", "Marco", "Chiara", "Andrea", "Francesca",
        "Davide", "Laura", "Stefano", "Marta", "Ionut", "Fatima", "Jonathan", "Nguyen Thi", "Maria Grazia"]
COGNOMI = ["Bianchi", "Rossi", "Ferri", "Esposito", "Conti", "Greco", "Bruno", "Galli", "Costa", "Fontana",
           "Moretti", "Barbieri", "Lombardi", "Popescu", "El Amrani", "De Luca", "Lo Iacono", "Russo", "Marino", "Villa"]
MEDICI = ["Andrea Bonetti", "Chiara Lombardi", "Paolo Neri", "Luigi Ferraresi"]
GERMI = ["Klebsiella pneumoniae", "Escherichia coli", "Staphylococcus aureus", "Pseudomonas aeruginosa",
         "Chlamydophila pneumoniae", "Enterococcus faecium"]
FARMACI = ["meropenem", "piperacillina/tazobactam", "ceftriaxone", "vancomicina", "amoxicillina/clavulanato"]
CF_LETTERE = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"


def d(s: str) -> date:
    g, m, a = map(int, s.split("/"))
    return date(a, m, g)


def fmt(x: date) -> str:
    return x.strftime("%d/%m/%Y")


def cf(nome: str, cognome: str, nascita: date, rnd: random.Random) -> str:
    base = (re.sub(r"[^A-Z]", "", cognome.upper()) + "XXX")[:3] + (re.sub(r"[^A-Z]", "", nome.upper()) + "XXX")[:3]
    return base + f"{nascita.year % 100:02d}" + "ABCDEHLMPRST"[nascita.month - 1] + f"{nascita.day:02d}" + \
        rnd.choice(CF_LETTERE) + f"{rnd.randint(100, 999)}" + rnd.choice(CF_LETTERE)


def pazienti(n: int, seed: int):
    rnd = random.Random(seed)
    out, usati = [], set()
    while len(out) < n:
        nome, cognome = rnd.choice(NOMI), rnd.choice(COGNOMI)
        if (nome, cognome) in usati:
            continue
        usati.add((nome, cognome))
        nascita = date(rnd.randint(1925, 1995), rnd.randint(1, 12), rnd.randint(1, 28))
        out.append({"nome": nome, "cognome": cognome, "nascita": nascita, "cf": cf(nome, cognome, nascita, rnd),
                    "sesso": rnd.choice("MF")})
    return out


# ------------------------------------------------------------------ scrittura dei documenti
def pdf(path: Path, righe, scansione=False):
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    y = 70
    for r in righe:
        page.insert_text((60, y), r, fontsize=10.5)
        y += 19
    if scansione:   # come una scansione: solo pixel, nessun testo
        pix = page.get_pixmap(dpi=200)
        doc = fitz.open()
        p = doc.new_page(width=595, height=842)
        p.insert_image(p.rect, pixmap=pix)
    doc.save(path)


def docx(path: Path, righe):
    doc = Document()
    for r in righe:
        doc.add_paragraph(r)
    doc.save(path)


def csv_write(path: Path, header, rows):
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(header)
        w.writerows(rows)


def lettera(p, ricovero, dimissione, diagnosi, medico, extra=()):
    return ["U.O.C. Medicina Interna - Lettera di dimissione",
            f"Paziente: {p['nome']} {p['cognome']}, nata il {fmt(p['nascita'])}" if p["sesso"] == "F"
            else f"Paziente: {p['nome']} {p['cognome']}, nato il {fmt(p['nascita'])}",
            f"Codice fiscale: {p['cf']}",
            f"Ricoverato dal {fmt(ricovero)} al {fmt(dimissione)} per {diagnosi}.", *extra,
            "Condizioni alla dimissione buone.", "Distinti saluti", f"Dott. {medico}"]


# ------------------------------------------------------------------ lettura (la stessa per originali e copie)
def text_of(path: Path) -> str:
    ext = path.suffix.lower()
    if ext == ".pdf":   # una scansione senza testo si legge con l'OCR, come farebbe l'agente
        import clin_ocr
        return "\n".join(pg.get_text(sort=True).strip() or " ".join(w[4] for w in clin_ocr.ocr_words(pg))
                         for pg in fitz.open(path))
    if ext == ".docx":
        return "\n".join(p.text for p in Document(str(path)).paragraphs)
    return path.read_text(encoding="utf-8-sig")


def rows_of(path: Path, sheet=None):
    if path.suffix.lower() in (".xlsx",):
        ws = openpyxl.load_workbook(path, data_only=True)[sheet] if sheet else openpyxl.load_workbook(path).active
        vals = [[("" if c is None else str(c)) for c in r] for r in ws.iter_rows(values_only=True)]
        return [dict(zip(vals[0], r)) for r in vals[1:]]
    with open(path, encoding="utf-8-sig") as fh:
        return list(csv.DictReader(fh))


RX_PAZ = re.compile(r"Paziente:\s*(.+?)\s*,?\s+nat[oa]\s+il")
RX_DATE = re.compile(r"\d{2}/\d{2}/\d{4}")
RX_RIC = re.compile(r"Ricoverat[oa]\s+dal\s+(\d{2}/\d{2}/\d{4})\s+al\s+(\d{2}/\d{2}/\d{4})")


def chi(text: str) -> str:
    m = RX_PAZ.search(" ".join(text.split()))
    return m.group(1).strip() if m else "?"


def files(folder: Path, pattern: str):
    return sorted(p for p in folder.glob(pattern) if p.is_file())


# ------------------------------------------------------------------ scenari: (genera, analizza)
# `analizza(cartella_documenti, cartella_risultati)` e' il codice che l'agente scriverebbe: non sa se legge
# originali o copie, e scrive i risultati in formati diversi.
def chiave(nome: str) -> str:
    """Stessa persona scritta in modi diversi: «ROSSI MARIO», «Mario Rossi» -> stessa chiave (o il codice PAZ)."""
    return " ".join(sorted(set(nome.casefold().translate(str.maketrans("l1", "ii")).split())))


def s1_gen(dst):
    ps = pazienti(8, 1)
    csv_write(dst / "registro.csv", ["cognome", "nome", "sesso", "data_nascita", "data_ricovero"],
              [[p["cognome"], p["nome"], p["sesso"], fmt(p["nascita"]), fmt(date(2026, 3, 1 + i))] for i, p in enumerate(ps)])


def s1_an(src, out):
    rows = []
    for r in rows_of(src / "registro.csv"):
        nas, ric = d(r["data_nascita"]), d(r["data_ricovero"])
        eta = ric.year - nas.year - ((ric.month, ric.day) < (nas.month, nas.day))
        rows.append([r["cognome"], r["nome"], r["sesso"], eta, r["data_ricovero"]])
    csv_write(out / "eta_al_ricovero.csv", ["cognome", "nome", "sesso", "eta", "ricovero"], rows)


def s2_gen(dst):
    ps, rnd = pazienti(10, 2), random.Random(2)
    csv_write(dst / "anagrafe.csv", ["Cognome", "Nome", "Codice fiscale"], [[p["cognome"], p["nome"], p["cf"]] for p in ps])
    csv_write(dst / "laboratorio.csv", ["Codice fiscale", "data prelievo", "creatinina"],
              [[p["cf"], fmt(date(2026, 5, rnd.randint(1, 28))), f"{rnd.uniform(0.6, 3.2):.1f}"] for p in ps for _ in range(3)])


def s2_an(src, out):
    chi_e = {r["Codice fiscale"]: f"{r['Cognome']} {r['Nome']}" for r in rows_of(src / "anagrafe.csv")}
    mx = {}
    for r in rows_of(src / "laboratorio.csv"):
        v = float(r["creatinina"])
        if r["Codice fiscale"] not in mx or v > mx[r["Codice fiscale"]][0]:
            mx[r["Codice fiscale"]] = (v, r["data prelievo"])
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["paziente", "creatinina massima", "data"])
    for k in sorted(mx, key=lambda k: chi_e[k]):
        ws.append([chi_e[k], mx[k][0], mx[k][1]])
    wb.save(out / "creatinina_massima.xlsx")


def s3_gen(dst):
    ps, rnd = pazienti(12, 3), random.Random(3)
    wb = openpyxl.Workbook()
    a = wb.active
    a.title = "Arruolati"
    a.append(["ID studio", "Cognome", "Nome", "Data di nascita", "NYHA", "Data procedura"])
    f = wb.create_sheet("Follow-up")
    f.append(["Paziente", "Data controllo", "Esito"])
    for i, p in enumerate(ps):
        proc = date(2025, rnd.randint(1, 12), rnd.randint(1, 28))
        a.append([f"TAVI-{i + 1:03d}", p["cognome"], p["nome"], fmt(p["nascita"]), rnd.choice(["II", "III", "IV"]), fmt(proc)])
        f.append([f"{p['cognome'].upper()} {p['nome'].upper()}", fmt(proc + timedelta(days=365)), rnd.choice(["vivo", "vivo", "deceduto"])])
    wb.save(dst / "registro_TAVI.xlsx")


def s3_an(src, out):
    arr = rows_of(src / "registro_TAVI.xlsx", "Arruolati")
    fu = {chiave(r["Paziente"]): r for r in rows_of(src / "registro_TAVI.xlsx", "Follow-up")}
    righe, per = [], {}
    for r in arr:
        e = fu.get(chiave(f"{r['Cognome']} {r['Nome']}"))
        esito = e["Esito"] if e else "?"
        giorni = (d(e["Data controllo"]) - d(r["Data procedura"])).days if e else ""
        righe.append(f"| {r['Cognome']} {r['Nome']} | {r['NYHA']} | {esito} | {giorni} |")
        per.setdefault(r["NYHA"], []).append(esito == "deceduto")
    md = ["# Mortalita' a 12 mesi per classe NYHA", "", "| paziente | NYHA | esito | giorni |", "|---|---|---|---|", *righe, ""]
    md += [f"- NYHA {k}: {sum(v)}/{len(v)} decessi" for k, v in sorted(per.items())]
    (out / "mortalita.md").write_text("\n".join(md) + "\n", encoding="utf-8")


def s4_gen(dst):
    ps, rnd = pazienti(6, 4), random.Random(4)
    for p in ps:
        ric = date(2026, rnd.randint(1, 10), rnd.randint(1, 28))
        pdf(dst / f"dimissione_{p['cognome'].lower().replace(' ', '_')}.pdf",
            lettera(p, ric, ric + timedelta(days=rnd.randint(2, 20)), "polmonite", rnd.choice(MEDICI)))


def s4_an(src, out):
    rows = []
    for f in files(src, "*.pdf"):
        t = text_of(f)
        m = RX_RIC.search(" ".join(t.split()))
        rows.append([chi(t), m.group(1), (d(m.group(2)) - d(m.group(1))).days])
    csv_write(out / "degenze.csv", ["paziente", "ricovero", "giorni"], sorted(rows))


def s5_gen(dst):
    ps, rnd = pazienti(6, 5), random.Random(5)
    ter = []
    for p in ps:
        ric = date(2026, rnd.randint(1, 10), rnd.randint(1, 20))
        pdf(dst / f"lettera_{p['cognome'].lower().replace(' ', '_')}.pdf", lettera(p, ric, ric + timedelta(days=9), "sepsi", rnd.choice(MEDICI)))
        ter.append([p["cognome"], p["nome"], rnd.choice(FARMACI), fmt(ric + timedelta(days=rnd.randint(0, 3)))])
    csv_write(dst / "terapie.csv", ["cognome", "nome", "farmaco", "data inizio"], ter)


def s5_an(src, out):
    ric = {}
    for f in files(src, "*.pdf"):
        t = text_of(f)
        ric[chiave(chi(t))] = RX_RIC.search(" ".join(t.split())).group(1)
    rows = []
    for r in rows_of(src / "terapie.csv"):
        k = chiave(f"{r['cognome']} {r['nome']}")
        rows.append([f"{r['cognome']} {r['nome']}", r["farmaco"], (d(r["data inizio"]) - d(ric[k])).days if k in ric else "?"])
    csv_write(out / "tempo_alla_terapia.csv", ["paziente", "farmaco", "giorni dal ricovero"], sorted(rows))


def s6_gen(dst):
    ps, rnd = pazienti(5, 6), random.Random(6)
    for p in ps:
        pdf(dst / f"referto_{p['cognome'].lower().replace(' ', '_')}.pdf",
            ["Laboratorio di Microbiologia - Referto", f"Paziente: {p['nome']} {p['cognome']}, nato il {fmt(p['nascita'])}",
             f"Emocoltura del {fmt(date(2026, 6, rnd.randint(1, 28)))}: isolato {rnd.choice(GERMI)}."], scansione=True)


def s6_an(src, out):
    rows = []
    for f in files(src, "*.pdf"):
        t = " ".join(text_of(f).split())
        g = re.search(r"isolato\s+([A-Z][a-z]+\s+[a-z]+)", t)
        dd = re.search(r"Emocoltura\s+del\s+(\d{2}/\d{2}/\d{4})", t)
        rows.append([chi(t), dd.group(1) if dd else "?", g.group(1) if g else "?"])
    doc = Document()
    doc.add_paragraph("Isolati da emocoltura")
    tab = doc.add_table(rows=1, cols=3)
    for c, h in zip(tab.rows[0].cells, ["paziente", "data", "germe"]):
        c.text = h
    for r in sorted(rows):
        for c, v in zip(tab.add_row().cells, r):
            c.text = v
    doc.save(out / "isolati.docx")


def s7_gen(dst):
    ps, rnd = pazienti(5, 7), random.Random(7)
    for p in ps:
        ric = date(2026, rnd.randint(1, 10), rnd.randint(1, 20))
        docx(dst / f"relazione_{p['cognome'].lower().replace(' ', '_')}.docx",
             lettera(p, ric, ric + timedelta(days=5), rnd.choice(["scompenso cardiaco", "BPCO riacutizzata", "NSTEMI"]),
                     rnd.choice(MEDICI), extra=[f"Il sig. {p['cognome']} ha tollerato la terapia."]))


def s7_an(src, out):
    rows = []
    for f in files(src, "*.docx"):
        t = " ".join(text_of(f).split())
        diag = re.search(r"al \d{2}/\d{2}/\d{4} per (.+?)\.", t).group(1)
        med = re.search(r"Dott\.\s+(.+?)$", t).group(1).strip()
        rows.append([chi(t), med, diag])
    csv_write(out / "diagnosi_per_medico.csv", ["paziente", "medico", "diagnosi"], sorted(rows))


def s8_gen(dst):
    ps, rnd = pazienti(6, 8), random.Random(8)
    for p in ps:
        ric = date(2026, rnd.randint(1, 9), rnd.randint(1, 20))
        coltura = ric + timedelta(days=rnd.randint(0, 3))
        pdf(dst / f"lettera_{p['cognome'].lower().replace(' ', '_')}.pdf",
            lettera(p, ric, ric + timedelta(days=rnd.randint(8, 25)), "batteriemia", rnd.choice(MEDICI)))
        pdf(dst / f"emocoltura_{p['cognome'].lower().replace(' ', '_')}.pdf",
            ["Microbiologia", f"Paziente: {p['nome']} {p['cognome']}, nato il {fmt(p['nascita'])}",
             f"Emocoltura del {fmt(coltura)}: isolato {rnd.choice(GERMI)}."], scansione=True)


def s8_an(src, out):
    dim, col = {}, {}
    for f in files(src, "lettera_*.pdf"):
        t = text_of(f)
        dim[chiave(chi(t))] = (chi(t), RX_RIC.search(" ".join(t.split())).group(2))
    for f in files(src, "emocoltura_*.pdf"):
        t = " ".join(text_of(f).split())
        col[chiave(chi(t))] = re.search(r"Emocoltura\s+del\s+(\d{2}/\d{2}/\d{4})", t).group(1)
    rows = [[n, c, dd, (d(dd) - d(c)).days] for k, (n, dd) in dim.items() for c in [col.get(k)] if c]
    csv_write(out / "coltura_dimissione.csv", ["paziente", "coltura", "dimissione", "giorni"], sorted(rows))
    (out / "note.md").write_text(f"Pazienti con lettera e coltura collegate: {len(rows)} su {len(dim)}.\n", encoding="utf-8")


def s9_gen(dst):
    ps, rnd = pazienti(6, 9), random.Random(9)
    csv_write(dst / "registro.csv", ["COGNOME NOME", "CF"], [[f"{p['cognome'].upper()} {p['nome'].upper()}", p["cf"]] for p in ps])
    for p in ps:
        ric = date(2026, rnd.randint(1, 9), rnd.randint(1, 20))
        pdf(dst / f"doc_{p['cf'][:6].lower()}.pdf", lettera(p, ric, ric + timedelta(days=4), "polmonite", rnd.choice(MEDICI)))
        docx(dst / f"nota_{p['cf'][:6].lower()}.docx", [f"Colloquio con il paziente {p['nome']} {p['cognome']} (CF {p['cf']}).",
                                                          f"Il sig. {p['cognome']} chiede informazioni sulla terapia."])


def s9_an(src, out):
    reg = {r["CF"]: r["COGNOME NOME"] for r in rows_of(src / "registro.csv")}
    cnt = {cf_: 0 for cf_ in reg}
    for f in files(src, "*.pdf") + files(src, "*.docx"):
        t = " ".join(text_of(f).split())
        for cf_ in reg:
            if cf_ in t:
                cnt[cf_] += 1
    csv_write(out / "documenti_per_paziente.csv", ["paziente", "documenti"], sorted([reg[k], v] for k, v in cnt.items()))


def s10_gen(dst):
    ps, rnd = pazienti(14, 10), random.Random(10)
    ps[0]["nascita"] = date(1928, 2, 29)            # 29 febbraio e oltre i 90 anni
    ps[1].update(cognome=ps[2]["cognome"])          # omonimi: stesso cognome, nome diverso
    reg = []
    for i, p in enumerate(ps):
        n_ric = rnd.randint(1, 3)
        ric = date(2025, 12, rnd.randint(1, 31)) if i % 3 == 0 else date(2026, rnd.randint(1, 10), rnd.randint(1, 28))
        for k in range(n_ric):
            dim = ric + timedelta(days=rnd.randint(1, 15))
            reg.append([p["cognome"], p["nome"], fmt(p["nascita"]), p["cf"], fmt(ric), fmt(dim)])
            if k == 0:
                (pdf if i % 2 else docx)(dst / f"lettera_{i:02d}.{'pdf' if i % 2 else 'docx'}",
                                          lettera(p, ric, dim, "polmonite", MEDICI[i % 4]))
            ric = dim + timedelta(days=rnd.randint(20, 120))
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Cognome", "Nome", "Data di nascita", "Codice fiscale", "Ingresso", "Uscita"])
    for r in reg:
        ws.append(r)
    wb.save(dst / "ricoveri.xlsx")


def s10_an(src, out):
    per = {}
    for r in rows_of(src / "ricoveri.xlsx"):
        k = r["Codice fiscale"]
        e = per.setdefault(k, {"nome": f"{r['Cognome']} {r['Nome']}", "nascita": r["Data di nascita"], "ric": []})
        e["ric"].append((d(r["Ingresso"]), d(r["Uscita"])))
    lettere = {}
    for f in files(src, "lettera_*"):
        t = " ".join(text_of(f).split())
        cf_ = re.search(r"Codice fiscale:\s*(\S+)", t).group(1)
        lettere[cf_] = re.search(r"Dott\.\s+(.+?)$", t).group(1)
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["paziente", "eta al primo ricovero", "primo ricovero", "ricoveri", "giorni totali", "medico della lettera"])
    for k, e in sorted(per.items(), key=lambda kv: kv[1]["nome"]):
        first = min(e["ric"])[0]
        nas = d(e["nascita"])
        eta = first.year - nas.year - ((first.month, first.day) < (nas.month, nas.day))
        ws.append([e["nome"], eta, fmt(first), len(e["ric"]), sum((b - a).days for a, b in e["ric"]), lettere.get(k, "")])
    wb.save(out / "riepilogo_ricoveri.xlsx")
    doc = Document()
    doc.add_paragraph(f"Riepilogo: {len(per)} pazienti, {sum(len(e['ric']) for e in per.values())} ricoveri.")
    for k, e in sorted(per.items(), key=lambda kv: kv[1]["nome"]):
        doc.add_paragraph(f"{e['nome']}: primo ricovero il {fmt(min(e['ric'])[0])}.")
    doc.save(out / "relazione.docx")


def s11_gen(dst):
    """Omonimi veri: tre Mario Rossi, due Anna Conti, un Luca Rossi (stesso cognome), un Mario Bianchi (stesso
    nome). Le lettere hanno codice fiscale e nascita, le scansioni e le note Word solo la nascita."""
    rnd = random.Random(11)
    gente = [("Rossi", "Mario", date(1950, 3, 12)), ("Rossi", "Mario", date(1972, 7, 4)),
             ("Rossi", "Mario", date(1988, 11, 30)), ("Conti", "Anna", date(1945, 5, 9)),
             ("Conti", "Anna", date(1979, 1, 21)), ("Rossi", "Luca", date(1980, 1, 1)),
             ("Bianchi", "Mario", date(1965, 9, 15))]
    ps = [{"cognome": c, "nome": n, "nascita": b, "cf": cf(n, c, b, rnd), "sesso": "M" if n != "Anna" else "F"}
          for c, n, b in gente]
    reparti = ["Cardiologia", "Chirurgia", "Medicina", "Neurologia", "Ortopedia", "Medicina", "Cardiologia"]
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Cognome", "Nome", "Data di nascita", "Codice fiscale", "Reparto"])
    for p_, rep in zip(ps, reparti):
        ws.append([p_["cognome"], p_["nome"], fmt(p_["nascita"]), p_["cf"], rep])
    wb.save(dst / "registro.xlsx")
    k = 0
    for i, p_ in enumerate(ps):
        ric = date(2026, 1 + i, 10)
        for j in range(1 + i % 3):
            k += 1
            kind = ("lettera", "scansione", "nota")[(i + j) % 3]
            if kind == "lettera":
                pdf(dst / f"doc_{k:02d}.pdf", lettera(p_, ric, ric + timedelta(days=5), "polmonite", MEDICI[i % 4]))
            elif kind == "scansione":
                pdf(dst / f"doc_{k:02d}.pdf", ["Radiologia - Referto",
                                               f"Paziente: {p_['nome']} {p_['cognome']}, nato il {fmt(p_['nascita'])}",
                                               "RX torace: addensamento basale destro."], scansione=True)
            else:
                docx(dst / f"doc_{k:02d}.docx", [f"Paziente: {p_['nome']} {p_['cognome']}, nato il {fmt(p_['nascita'])}.",
                                                  "Colloquio con i familiari."])


def s11_an(src, out):
    """Documenti per paziente del registro. Sugli originali la persona e' nome + nascita; sulle copie basta il
    codice, che deve gia' distinguere gli omonimi."""
    def who(name, birth):
        name = " ".join(name.split())
        return name if re.fullmatch(r"PAZ-\d{4}", name) else (chiave(name), birth)
    reg = {}
    for r in rows_of(src / "registro.xlsx"):
        name = r["Cognome"] if re.fullmatch(r"PAZ-\d{4}", r["Cognome"]) else f"{r['Cognome']} {r['Nome']}"
        reg[who(name, r["Data di nascita"])] = [name, r["Data di nascita"], r["Reparto"], 0]
    for f in files(src, "doc_*"):
        t = " ".join(text_of(f).split())
        m = re.search(r"Paziente:\s*(.+?),?\s+nat[oa]\s+il\s+(\d{2}/\d{2}/\d{4})", t)
        k = who(m.group(1), m.group(2)) if m else None
        if k in reg:
            reg[k][3] += 1
    csv_write(out / "documenti_per_paziente.csv", ["paziente", "nascita", "reparto", "documenti"],
              sorted(reg.values()))


SCENARI = {
    1: ("CSV: eta' al ricovero", s1_gen, s1_an),
    2: ("Due CSV collegati dal codice fiscale -> Excel", s2_gen, s2_an),
    3: ("Excel a due fogli (nomi scritti diversi) -> Markdown", s3_gen, s3_an),
    4: ("Lettere PDF: durata della degenza", s4_gen, s4_an),
    5: ("PDF + CSV: giorni dal ricovero alla terapia", s5_gen, s5_an),
    6: ("Scansioni: germi isolati -> Word", s6_gen, s6_an),
    7: ("Word: diagnosi e medico", s7_gen, s7_an),
    8: ("Lettere PDF + scansioni: coltura -> dimissione", s8_gen, s8_an),
    9: ("Registro + PDF + Word: documenti per paziente via CF", s9_gen, s9_an),
    10: ("Ricoveri ripetuti, omonimi, 29/2, 90+, Excel + Word", s10_gen, s10_an),
    11: ("Omonimi veri (stesso nome, cognome, nascita diversa) in PDF, scansioni, Word", s11_gen, s11_an),
}


# ------------------------------------------------------------------ confronto
def contenuto(path: Path):
    ext = path.suffix.lower()
    if ext == ".xlsx":
        return [[("" if c is None else str(c)) for c in r] for r in openpyxl.load_workbook(path).active.iter_rows(values_only=True)]
    if ext == ".docx":
        doc = Document(str(path))
        return [p.text for p in doc.paragraphs] + [[c.text for c in r.cells] for t in doc.tables for r in t.rows]
    return path.read_text(encoding="utf-8-sig").splitlines()


def esegui(n: int, base: Path) -> list:
    titolo, gen, an = SCENARI[n]
    sc = base / f"scenario_{n:02d}"
    orig, atteso = sc / "studio", sc / "atteso"
    for p in (orig, atteso):
        p.mkdir(parents=True)
    gen(orig)
    try:
        an(orig, atteso)                               # risultato sui dati veri
    except Exception as exc:
        return [f"analisi sugli originali fallita: {type(exc).__name__}: {exc}"]
    env = dict(os.environ, CLIN_DATI=str(sc / "dati_clin"), CLIN_CARTELLE=str(base), CLIN_LLM=os.environ.get("CLIN_LLM", "0"), CLIN_FINESTRA="0")
    r = subprocess.run([sys.executable, str(ROOT / "clin.py"), "copie", str(orig)], env=env, capture_output=True, text=True)
    subprocess.run([sys.executable, str(ROOT / "tests" / "persona.py")], env=env, check=True)   # la persona dice ok
    copie = orig / "Clin_anonimizzati"
    problemi = [] if r.returncode == 0 else [f"copie: {r.stderr.strip()[-300:]}"]
    analisi = orig / "analisi"
    analisi.mkdir()
    # le copie hanno nomi neutri (FILE-0001): qui, per riusare la stessa analisi, ognuna torna al nome del suo
    # originale (l'agente vero lavora sul contenuto, come nella prova con Claude Code)
    from clin_mcp import copy_of
    vista = sc / "vista_agente"
    vista.mkdir()
    for f in orig.iterdir():
        c = copy_of(orig, f) if f.is_file() else None
        if c and c.is_file():
            shutil.copy2(c, vista / (f.stem + c.suffix))
    nomi = [str(f.relative_to(copie)) for f in copie.rglob("*")]
    if any(c.casefold() in n.casefold() for n in nomi for c in COGNOMI):
        problemi.append("cognomi nei nomi delle copie")
    try:
        an(vista, analisi)
    except Exception as exc:
        problemi.append(f"analisi sulle copie fallita: {type(exc).__name__}: {exc}")
        return problemi
    r = subprocess.run([sys.executable, str(ROOT / "clin.py"), "risultati", str(orig)], env=env, capture_output=True, text=True)
    ris = orig / "Clin_risultati" / "analisi"
    for att in sorted(atteso.iterdir()):
        got = ris / att.name
        if not got.exists() and not re.search(r"(?:PAZ|MED|ID|IDC)-\d{4}|2[1-5]\d\d", json.dumps(contenuto(analisi / att.name))):
            got = analisi / att.name   # niente da ricondurre (nessun codice, nessuna data): resta dov'e'
        if not got.exists():
            problemi.append(f"{att.name}: non ricondotto ({r.stdout.strip()[-200:]})")
            continue
        a, g = sorted(map(repr, contenuto(att))), sorted(map(repr, contenuto(got)))   # l'ordine dipende dai nomi
        if a != g:
            diff = [(x, y) for x, y in zip(a, g) if x != y][:3] or [("righe", f"{len(a)} attese, {len(g)} ottenute")]
            problemi.append(f"{att.name}: diverso, es. atteso {diff[0][0]!r} / ottenuto {diff[0][1]!r}")
    # nessun dato personale nelle copie viste dall'agente
    leak = [f.name for f in vista.iterdir() if any(c in json.dumps(contenuto(f) if f.suffix != ".pdf" else text_of(f))
                                                   for c in COGNOMI if len(c) > 4 and c not in ("Costa", "Bruno", "Villa", "Galli", "Greco"))]
    if leak:
        problemi.append(f"cognomi in chiaro nelle copie: {leak}")
    return problemi


def main() -> int:
    scelti = [int(a) for a in sys.argv[1:]] or list(SCENARI)
    base = Path(tempfile.mkdtemp(prefix="clin-ricostruzione-"))
    ok = 0
    for n in scelti:
        problemi = esegui(n, base)
        print(f"{'OK ' if not problemi else 'NO '} {n:2d}. {SCENARI[n][0]}")
        for p in problemi:
            print(f"       - {p}")
        ok += not problemi
    print(f"\n{ok}/{len(scelti)} scenari ricostruiti esattamente. File in {base}")
    return 0 if ok == len(scelti) else 1


if __name__ == "__main__":
    sys.exit(main())
