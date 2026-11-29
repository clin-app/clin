"""
Seconda fabbrica: dagli esempi puliti di fabbrica.py produce FILE VERI e ne estrae il testo con lo stesso
codice con cui Clin li legge, cosi' il modello impara sul testo che vedra' davvero.

  * PDF nativi (una o due colonne, caratteri piccoli, intestazioni e numeri di pagina) -> PyMuPDF
  * scansioni rovinate: pagina ruotata, sfocata, rumorosa, JPEG compresso, firme a mano (blu o nere) sopra i
    nomi, timbri, macchie -> OCR di Clin (Tesseract, con le righe ricostruite come in clin_ocr)
  * Word (paragrafi e tabelle) -> estrazione di Clin (clin_text)
  * Excel e CSV -> lettura di Clin (tabular_engine), come la vede il modello dei nomi

Le posizioni dei dati si ritrovano nel testo estratto (esatte; per l'OCR per somiglianza): un esempio in cui
un dato non si ritrova viene scartato, perche' un nome rimasto senza etichetta insegnerebbe il contrario.

    python3 addestramento/fabbrica_file.py --da lavoro/puliti.jsonl --uscita lavoro/file.jsonl --processi 8
"""
from __future__ import annotations

import argparse
import io
import json
import math
import multiprocessing as mp
import random
import re
import sys
import tempfile
from difflib import SequenceMatcher
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
FONT_SIZES = [8.5, 9, 9.5, 10, 10.5, 11, 12]


# --------------------------------------------------------------------------- scrittura dei file
def _pdf(text: str, rng: random.Random):
    import fitz
    doc = fitz.open()
    two_cols = rng.random() < 0.15
    fs = rng.choice(FONT_SIZES)
    font = rng.choice(["helv", "tiro", "cour"])
    header = rng.random() < 0.4
    w, h = 595, 842
    lines = []
    for line in text.split("\n"):
        width = 45 if two_cols else int(95 * 10 / fs)
        while len(line) > width:
            cut = line.rfind(" ", 0, width)
            cut = cut if cut > width // 2 else width
            lines.append(line[:cut])
            line = line[cut:].lstrip()
        lines.append(line)
    page, y, col = None, 0, 0
    for line in lines:
        if page is None or y > h - 60:
            if page is not None and two_cols and col == 0:
                col, y = 1, 70
            else:
                page, y, col = doc.new_page(width=w, height=h), 70, 0
                if header:
                    page.insert_text((50, 35), "Pagina %d" % len(doc), fontsize=7, fontname="helv")
        x = 50 + col * 270
        page.insert_text((x, y), line, fontsize=fs, fontname=font)
        y += fs * 1.35
    return doc


def _scribble(page, x, y, wdt, color, rng):
    sh = page.new_shape()
    px, py = x, y
    for i in range(rng.randint(14, 30)):
        nx, ny = x + wdt * i / 25 + rng.uniform(-4, 4), y + rng.uniform(-12, 9)
        sh.draw_bezier((px, py), (px + 6, py - 11), (nx - 6, ny + 11), (nx, ny))
        px, py = nx, ny
    sh.finish(color=color, width=rng.uniform(1.0, 2.2), closePath=False)
    sh.commit()


def _scan(text: str, rng: random.Random):
    """Scansione rovinata: ritorna un PDF di una pagina fatta solo di pixel."""
    import fitz
    from PIL import Image, ImageFilter
    src = _pdf(text, rng)
    page = src[0]
    # firme sopra i nomi dopo «Dott.», «Firma», «Il medico»: inchiostro che copre in parte le lettere
    for m in re.finditer(r"(?:Dott\.(?:ssa)?|Dr\.|Prof\.|Firma[^\n]{0,20}|Il Medico)", page.get_text()):
        hits = page.search_for(m.group(0))
        if hits and rng.random() < 0.6:
            r = hits[0]
            _scribble(page, r.x1 + rng.uniform(-10, 20), r.y1 - 2, rng.uniform(70, 160),
                      rng.choice([(0.05, 0.05, 0.1), (0.1, 0.2, 0.75), (0.15, 0.15, 0.55)]), rng)
    if rng.random() < 0.35:   # timbro: cerchio con scritta, inchiostro blu o rosso
        cx, cy = rng.uniform(380, 520), rng.uniform(600, 780)
        col = rng.choice([(0.2, 0.25, 0.7), (0.7, 0.15, 0.15)])
        page.draw_circle((cx, cy), 38, color=col, width=2)
        page.insert_text((cx - 30, cy + 3), "U.O. TIMBRO", fontsize=7, color=col)
    dpi = rng.choice([150, 200, 200, 300])
    pix = page.get_pixmap(dpi=dpi)
    img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
    if rng.random() < 0.8:
        img = img.rotate(rng.uniform(-2.5, 2.5), expand=True, fillcolor=(250, 250, 248))
    if rng.random() < 0.5:
        img = img.filter(ImageFilter.GaussianBlur(rng.uniform(0.3, 1.2)))
    if rng.random() < 0.4:   # rumore e grigio di fondo
        px = img.load()
        for _ in range(int(img.width * img.height * rng.uniform(0.001, 0.006))):
            x, y = rng.randrange(img.width), rng.randrange(img.height)
            v = rng.randint(0, 120)
            px[x, y] = (v, v, v)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=rng.randint(25, 80))
    out = fitz.open()
    p = out.new_page(width=595, height=842 * img.height / img.width * 595 / 595)
    p.insert_image(p.rect, stream=buf.getvalue())
    return out


def _docx(text: str, path: Path, rng: random.Random):
    from docx import Document
    doc = Document()
    rows = [l for l in text.split("\n")]
    tabular = sum(1 for l in rows if " | " in l or "\t" in l or "; " in l) >= 3
    if tabular:
        sep = " | " if " | " in text else "\t" if "\t" in text else "; "
        cells = [l.split(sep) for l in rows if l.strip()]
        n = max(len(c) for c in cells)
        t = doc.add_table(rows=0, cols=n)
        for c in cells:
            r = t.add_row().cells
            for i, v in enumerate(c):
                r[i].text = v
    else:
        for l in rows:
            doc.add_paragraph(l)
    doc.save(path)


def _xlsx(text: str, path: Path):
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    for l in text.split("\n"):
        if l.strip():
            ws.append(re.split(r" \| |\t|; |,(?! )", l))
    wb.save(path)


# --------------------------------------------------------------------------- lettura come Clin
def read_pdf(doc) -> str:
    return "\n".join(p.get_text(sort=True) for p in doc)


def read_scan(doc) -> str:
    import clin_ocr
    out = []
    for page in doc:
        words = clin_ocr.ocr_words(page)
        rows = {}
        for w in words:
            rows.setdefault(w[6], []).append(w[4])
        out.append("\n".join(" ".join(r) for _, r in sorted(rows.items())))
    return "\n".join(out)


def read_docx(path: Path) -> str:
    from clin_text import _docx_text
    return _docx_text(path)


def read_table(path: Path) -> str:
    from tabular_engine import load_table
    doc = load_table(path, max_rows=200)
    return "\n".join(" ; ".join(str(c) for c in row if c is not None) for s in doc.sheets for row in s.rows)


# --------------------------------------------------------------------------- dove sono finiti i dati
def locate(value: str, text: str, fuzzy: bool, used: set):
    """Posizione del valore nel testo estratto: esatta (spazi e a capo liberi) o, per l'OCR, per somiglianza."""
    rx = re.compile(r"\s+".join(re.escape(t) for t in value.split()))
    for m in rx.finditer(text):
        if (m.start(), m.end()) not in used:
            return m.start(), m.end()
    if not fuzzy:
        return None
    toks = list(re.finditer(r"\S+", text))
    n = len(value.split())
    best, where = 0.0, None
    target = value.casefold()
    for i in range(len(toks)):
        for k in (n - 1, n, n + 1):
            if k < 1 or i + k > len(toks):
                continue
            s, e = toks[i].start(), toks[i + k - 1].end()
            if (s, e) in used:
                continue
            r = SequenceMatcher(None, text[s:e].casefold(), target).ratio()
            if r > best:
                best, where = r, (s, e)
    if best < 0.78:
        return None
    s, e = where
    while s < e and not text[s].isalnum():                       # «])» o «~» attaccati dall'OCR: fuori
        s += 1
    while e > s and not (text[e - 1].isalnum() or (text[e - 1] == "." and e - s <= 3 or text[e - 2:e - 1].isupper() and text[e - 1] == ".")):
        e -= 1
    return (s, e) if e > s else None


def convert(args):
    line, seed = args
    rng = random.Random(seed)
    ex = json.loads(line)
    text = ex["input"]
    kind = rng.choices(["pdf", "scan", "docx", "xlsx"], [35, 35, 15, 15])[0]
    tabular = sum(1 for l in text.split("\n") if " | " in l or "\t" in l or "; " in l) >= 3
    if kind == "xlsx" and not tabular:
        kind = "docx"
    try:
        with tempfile.TemporaryDirectory() as tmp:
            if kind == "pdf":
                out = read_pdf(_pdf(text, rng))
            elif kind == "scan":
                out = read_scan(_scan(text, rng))
            elif kind == "docx":
                p = Path(tmp) / "x.docx"
                _docx(text, p, rng)
                out = read_docx(p)
            else:
                p = Path(tmp) / ("x.xlsx" if rng.random() < 0.6 else "x.csv")
                if p.suffix == ".csv":
                    p.write_text("\n".join(re.sub(r" \| |\t|; ", ";", l) for l in text.split("\n")), encoding="utf-8")
                else:
                    _xlsx(text, p)
                out = read_table(p)
    except Exception:
        return None
    ents, used = {}, set()
    for lab, vals in ex["output"]["entities"].items():
        ents[lab] = []
        for v in vals:
            where = locate(v["text"], out, kind == "scan", used)
            if where is None:
                return None            # un dato non ritrovato: l'esempio insegnerebbe il contrario
            used.add(where)
            ents[lab].append({"text": out[where[0]:where[1]], "start": where[0], "end": where[1]})
    ex["input"] = out
    ex["output"]["entities"] = ents
    ex.setdefault("meta", {})["formato"] = kind
    return json.dumps(ex, ensure_ascii=False)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--da", required=True)
    ap.add_argument("--uscita", required=True)
    ap.add_argument("--processi", type=int, default=8)
    ap.add_argument("--seme", type=int, default=1)
    a = ap.parse_args()
    lines = open(a.da, encoding="utf-8").read().splitlines()
    ok = 0
    with mp.Pool(a.processi) as pool, open(a.uscita, "w", encoding="utf-8") as fh:
        for i, r in enumerate(pool.imap_unordered(convert, [(l, a.seme * 1_000_003 + i) for i, l in enumerate(lines)], chunksize=8)):
            if r:
                fh.write(r + "\n")
                ok += 1
            if i % 2000 == 0:
                print(f"{i}/{len(lines)} ({ok} tenuti)", flush=True)
    print(f"fatto: {ok} esempi da {len(lines)}")


if __name__ == "__main__":
    main()
