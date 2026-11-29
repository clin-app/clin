"""
Confronto sui file: gli stessi referti come PDF di testo e come scansioni (foto), anonimizzati
dall'app del computer (anonymize_document) e dall'estensione vera in Chromium (file con i dati coperti).

    python3 web/build.py && python3 extension/build.py
    python3 tools/confronto_file.py [--referti 40]

Un dato conta come rimasto se si legge ancora nel file prodotto: nel suo livello di testo o, rileggendo
la pagina con l'OCR, nell'immagine. Stesso controllo per i due sistemi. Dati inventati
(tests/benchmark/generate.py).
"""
import argparse
import asyncio
import base64
import collections
import re
import sys
import tempfile
import textwrap
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests" / "benchmark"))

ap = argparse.ArgumentParser()
ap.add_argument("--referti", type=int, default=40)
ap.add_argument("--estensione", default=str(ROOT / "extension" / "dist"))
args = ap.parse_args()

import fitz  # noqa: E402
import clin_ocr  # noqa: E402
import generate  # noqa: E402

docs = generate.generate(150)[: args.referti]
WORK = Path(tempfile.mkdtemp(prefix="clin-confronto-file-"))


def write_inputs():
    for i, d in enumerate(docs):
        pdf = fitz.open()
        page, y = pdf.new_page(width=595, height=842), 60
        for line in d["text"].splitlines():
            for part in textwrap.wrap(line, 95) or [""]:
                if y > 800:
                    page, y = pdf.new_page(width=595, height=842), 60
                page.insert_text((50, y), part, fontsize=9.5)
                y += 13
        pdf.save(WORK / f"r{i:03d}.pdf")
        pdf[0].get_pixmap(dpi=200).save(str(WORK / f"r{i:03d}.png"))   # la prima pagina fotografata


def readable(path: Path) -> str:
    """Tutto cio' che si legge nel file: livello di testo e testo rimasto nei pixel."""
    out = []
    for page in clin_ocr.open_as_pdf(path):
        out.append(page.get_text())
        tp = page.get_textpage_ocr(language="ita", dpi=300, full=True, tessdata=str(clin_ocr.tessdata_dir()))
        out.append(page.get_text(textpage=tp))
    return " ".join(" ".join(out).split())


def desktop(src: Path) -> Path:
    import anonymize_engine as ae
    dst = WORK / "computer" / (src.stem + src.suffix.replace(".png", "_png") + ".pdf")
    dst.parent.mkdir(exist_ok=True)
    ae.anonymize_document(src, dst, sensitivity_level=10)
    return dst


async def extension(paths):
    from playwright.async_api import async_playwright
    outs = []
    async with async_playwright() as p:
        ctx = await p.chromium.launch_persistent_context(
            tempfile.mkdtemp(prefix="clin-cf-"), headless=True, channel="chromium",
            args=[f"--disable-extensions-except={args.estensione}", f"--load-extension={args.estensione}"])
        sw = ctx.service_workers[0] if ctx.service_workers else await ctx.wait_for_event("serviceworker")
        await sw.evaluate("chrome.offscreen.createDocument({url: 'offscreen.html', reasons: ['WORKERS'], "
                          "justification: 'confronto'}).catch(() => {})")
        page = await ctx.new_page()
        await page.goto(sw.url.rsplit("/", 1)[0] + "/manifest.json")
        for _ in range(120):
            st = await page.evaluate("chrome.runtime.sendMessage({target: 'offscreen', op: 'state'})")
            if st and st.get("engine") and (st.get("ner") or {}).get("state") == "ready":
                break
            await asyncio.sleep(1)
        (WORK / "estensione").mkdir(exist_ok=True)
        for src in paths:
            kind, typ = ("PDF", "application/pdf") if src.suffix == ".pdf" else ("foto", "image/png")
            item = {"kind": kind, "name": src.name, "type": typ, "data": base64.b64encode(src.read_bytes()).decode()}
            r = await page.evaluate("(it) => chrome.runtime.sendMessage({target: 'offscreen', op: 'redact', "
                                    "items: [it], previous: {}, book: {}})", item)
            f = (r.get("files") or [{}])[0]
            dst = WORK / "estensione" / (src.stem + src.suffix.replace(".", "_") + (".pdf" if kind == "PDF" else ".jpg"))
            dst.write_bytes(base64.b64decode(f.get("data", "")))
            outs.append(dst)
        await ctx.close()
    return outs


def check(d, text):
    low = text.casefold()
    left = [s["text"] for s in d["spans"] if " ".join(s["text"].split()).casefold() in low]
    neg_words = [w for n in d["negatives"] for w in re.findall(r"[^\W\d_]{4,}", n["text"])]
    kept = sum(w.casefold() in low for w in neg_words)
    return left, kept, len(neg_words)


def main():
    write_inputs()
    srcs = {form: [WORK / f"r{i:03d}.{form}" for i in range(len(docs))] for form in ("pdf", "png")}
    res = {}
    for form, paths in srcs.items():
        a = [desktop(p) for p in paths]
        b = asyncio.run(extension(paths))
        res[form] = (a, b)
    for form, (a, b) in res.items():
        tot = sum(len(d["spans"]) for d in docs) if form == "pdf" else None
        stats = {}
        for who, outs in (("computer", a), ("estensione", b)):
            left, kept, ktot, by = [], 0, 0, collections.Counter()
            for d, o, src in zip(docs, outs, srcs[form]):
                if form == "png":   # la foto e' solo la prima pagina: contano i dati che vi compaiono
                    first = readable(src).casefold()
                    d = {**d, "spans": [s for s in d["spans"] if " ".join(s["text"].split()).casefold() in first],
                         "negatives": [n for n in d["negatives"] if n["text"].split()[0].casefold() in first]}
                l, k, kt = check(d, readable(o))
                left += l
                kept += k
                ktot += kt
                by.update(s["label"] for s in d["spans"] if s["text"] in l)
            stats[who] = (left, kept, ktot, by)
        print(f"\n=== {'PDF di testo' if form == 'pdf' else 'scansioni (foto)'}: {len(docs)} referti")
        for who, (left, kept, ktot, by) in stats.items():
            print(f"  {who:<11} dati ancora leggibili: {len(left):>3}  {dict(by)}   parole cliniche rimaste: {kept}/{ktot}")
            print(f"              esempi: {left[:8]}")
    print("\nfile in", WORK)


main()
