"""
Clin - firme scritte a mano (e timbri a colori) da togliere, come i loghi.

Una firma identifica chi l'ha fatta anche quando il nome stampato e' gia' coperto. Nei PDF puo' essere:
  - un'immagine incorporata: la toglie gia' la rimozione delle immagini (loghi, timbri, firme);
  - un'annotazione a inchiostro o un disegno vettoriale a mano libera (firma su tablet, editor PDF):
    `vector_signatures`;
  - pixel di una scansione o di una foto: `raster_signatures`.

Nelle scansioni una firma e' inchiostro che l'OCR non legge come testo. Per non cancellare grafici o tracciati
(un ECG scansionato) una macchia d'inchiostro conta come firma solo se e' a inchiostro colorato (penna blu), se
sta vicino a un indizio di firma («Firma», «Il medico», «Dott.», «Distinti saluti»...) o se copre un nome.
Lavora su un'immagine a bassa risoluzione, in Python puro: nessuna dipendenza in piu'.
"""
from __future__ import annotations

import re
from collections import deque
from typing import List, Optional, Sequence

try:
    import pymupdf as fitz
except ImportError:  # pragma: no cover
    import fitz

DPI = 50                        # una cella = 1/50 di pollice (circa mezzo millimetro)
CELL = 72 / DPI                 # lato di una cella in punti PDF
_CUE = re.compile(r"(?i)^(?:firm[ae]|firmato|timbro|medic[oa]|dott\.?(?:ssa)?|dr\.?(?:ssa)?|prof\.?(?:ssa)?|direttore|"
                  r"dirigente|primario|responsabile|referente|saluti|fede|infermier[ea]|coordinat(?:ore|rice)|"
                  r"operatore|tecnico|signature|signed|sincerely|regards|unterschrift|arzt|ärztin)\W*$")


def _is_printed(word: str) -> bool:
    """Parola letta bene dall'OCR (testo stampato), non i frammenti che l'OCR inventa su una firma. Valgono anche
    le parole composte («amoxicillina/clavulanato», «245.000/mm3», «post-operatorio») e le sigle («DRG», «INR»):
    altrimenti l'inchiostro di una terapia vicino a «Il medico» sembra una firma."""
    w = word.strip(".,;:()[]«»\"'’")
    parts = [x for x in re.split(r"[/\-.,:+()]+", w) if x]
    return bool(parts) and (len(w) >= 2) and all(_printed_part(x) for x in parts)


def _printed_part(w: str) -> bool:
    if re.fullmatch(r"\d+|[A-Za-zÀ-ÿ]{1,3}\d+|\d+[A-Za-zÀ-ÿ]{1,4}", w):   # 245, mm3, 10mg
        return True
    if not re.fullmatch(r"[A-Za-zÀ-ÿ]+", w):
        return False
    if len(w) < 3 or (w.isupper() and len(w) <= 5):                       # «g», «die», «DRG»
        return True
    vowels = sum(c in "aeiouàèéìòùAEIOUÀÈÉÌÒÙ" for c in w) / len(w)
    return 0.2 <= vowels <= 0.75


def _cue_rects(words: Sequence[tuple], names: Sequence[str] = ()) -> List["fitz.Rect"]:
    """Riquadri delle parole che annunciano o accompagnano una firma, e dei nomi noti (firma sopra il nome)."""
    known = {t.casefold() for n in names for t in re.findall(r"[^\W\d_]{4,}", n)}
    return [fitz.Rect(w[:4]) for w in words
            if _CUE.match(w[4]) or w[4].strip(".,;:").casefold() in known]


def _near(r: "fitz.Rect", cues: Sequence["fitz.Rect"], reach: float = 110) -> bool:
    for c in cues:
        dx = max(c.x0 - r.x1, r.x0 - c.x1, 0)
        dy = max(c.y0 - r.y1, r.y0 - c.y1, 0)
        if dx <= reach and dy <= reach * 0.8:
            return True
    return False


# --------------------------------------------------------------------------- scansioni e foto
def raster_signatures(page: "fitz.Page", words: Sequence[tuple], names: Sequence[str] = ()) -> List["fitz.Rect"]:
    """Riquadri (coordinate della pagina) delle firme a mano e dei timbri a colori di una pagina-immagine.
    `words`: parole lette dall'OCR, nel formato di page.get_text('words')."""
    # al massimo ~700 celle per lato: una foto grande resterebbe lenta in Python puro
    dpi = min(DPI, 700 * 72 / max(page.rect.width, page.rect.height))
    cell = 72 / dpi
    pix = page.get_pixmap(dpi=dpi, alpha=False, colorspace=fitz.csRGB)
    W, H, n = pix.width, pix.height, pix.n
    data = pix.samples
    sx, sy = W / page.rect.width, H / page.rect.height
    # celle del testo stampato: li' l'inchiostro e' testo, non firma
    printed = bytearray(W * H)
    for w in words:
        if not _is_printed(w[4]):
            continue
        x0, y0 = max(0, int(w[0] * sx) - 1), max(0, int(w[1] * sy) - 1)
        x1, y1 = min(W - 1, int(w[2] * sx) + 1), min(H - 1, int(w[3] * sy) + 1)
        for y in range(y0, y1 + 1):
            printed[y * W + x0:y * W + x1 + 1] = b"\x01" * (x1 - x0 + 1)
    ink = bytearray(W * H)
    blue = bytearray(W * H)
    for i in range(W * H):
        if printed[i]:
            continue
        r, g, b = data[i * n], data[i * n + 1], data[i * n + 2]
        lum = (r * 299 + g * 587 + b * 114) // 1000
        coloured = b > r + 25 and b > g + 10 and max(r, g, b) - min(r, g, b) > 40   # penna blu o viola
        if lum < 150 or coloured:
            ink[i] = 1
            blue[i] = coloured
    cues = _cue_rects(words, names)
    seen = bytearray(W * H)
    out: List[fitz.Rect] = []
    for start in range(W * H):
        if not ink[start] or seen[start]:
            continue
        # gruppo di inchiostro: celle a distanza <= 2 (i tratti di una firma non si toccano sempre)
        q = deque([start])
        seen[start] = 1
        cells, coloured = 0, 0
        minx = maxx = start % W
        miny = maxy = start // W
        while q:
            i = q.popleft()
            cells += 1
            coloured += blue[i]
            x, y = i % W, i // W
            minx, maxx, miny, maxy = min(minx, x), max(maxx, x), min(miny, y), max(maxy, y)
            for dy in (-2, -1, 0, 1, 2):
                yy = y + dy
                if 0 <= yy < H:
                    for dx in (-2, -1, 0, 1, 2):
                        xx = x + dx
                        if 0 <= xx < W:
                            j = yy * W + xx
                            if ink[j] and not seen[j]:
                                seen[j] = 1
                                q.append(j)
        w_pt, h_pt = (maxx - minx + 1) * cell, (maxy - miny + 1) * cell
        density = cells / ((maxx - minx + 1) * (maxy - miny + 1))
        # forma di una firma o di un timbro: ne' un puntino, ne' una riga di tabella, ne' un'immagine piena
        if not (28 <= w_pt <= 360 and 10 <= h_pt <= 150 and cells >= 20 and 0.03 <= density <= 0.5):
            continue
        rect = fitz.Rect(minx / sx, miny / sy, (maxx + 1) / sx, (maxy + 1) / sy)
        if coloured >= 0.4 * cells or _near(rect, cues):
            out.append(rect + (-2, -2, 2, 2))
    return out


# --------------------------------------------------------------------------- PDF con testo
def vector_signatures(page: "fitz.Page") -> List["fitz.Rect"]:
    """Firme disegnate: annotazioni a inchiostro (sempre) e tratti a mano libera vicino a un indizio di firma.
    I tratti a mano libera sono curve fitte senza riempimento; tabelle, cornici e grafici sono fatti di linee
    rette o rettangoli e restano."""
    out: List[fitz.Rect] = []
    for annot in page.annots() or []:
        if annot.type[0] == fitz.PDF_ANNOT_INK:
            out.append(fitz.Rect(annot.rect))
    try:
        drawings = page.get_drawings()
    except Exception:
        return out
    cues = _cue_rects(page.get_text("words"))
    if not cues:
        return out
    for d in drawings:
        items = d.get("items", [])
        curves = sum(1 for it in items if it[0] == "c")
        r = fitz.Rect(d["rect"])
        if (curves >= 6 and curves >= 0.6 * len(items) and not d.get("fill")
                and 20 <= r.width <= 360 and 6 <= r.height <= 150 and _near(r, cues)):
            w = (d.get("width") or 1) + 3   # il tracciato va coperto per intero, spessore compreso
            out.append(r + (-w, -w, w, w))
    return out


def remove_vector_signatures(page: "fitz.Page") -> int:
    """Toglie dalla pagina le firme disegnate (il testo resta). Restituisce quante."""
    rects = vector_signatures(page)
    if not rects:
        return 0
    for annot in list(page.annots() or []):
        if annot.type[0] == fitz.PDF_ANNOT_INK:
            page.delete_annot(annot)
    for r in rects:
        page.add_redact_annot(r, fill=(1, 1, 1))
    kw = {"images": getattr(fitz, "PDF_REDACT_IMAGE_NONE", 0),
          # i tracciati che toccano il riquadro della firma: la verifica "coperto per intero" usa anche i punti di
          # controllo delle curve, che escono dal riquadro, e lascerebbe la firma nel file sotto il bianco
          "graphics": getattr(fitz, "PDF_REDACT_LINE_ART_REMOVE_IF_TOUCHED", 2)}
    if hasattr(fitz, "PDF_REDACT_TEXT_NONE"):
        kw["text"] = fitz.PDF_REDACT_TEXT_NONE
    page.apply_redactions(**kw)
    return len(rects)
