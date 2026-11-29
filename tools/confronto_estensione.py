"""
Confronto diretto: lo stesso testo passato dal motore del computer (Python, GLiNER locale) e
dall'estensione vera dentro Chromium (Pyodide, GLiNER in WebAssembly). Devono dare lo stesso risultato.

    python3 extension/build.py
    python3 tools/confronto_estensione.py [--referti 150]

Corpus: i referti sintetici di tests/benchmark/generate.py (dati inventati, risposte esatte).
Un dato conta come tolto se il suo testo non compare piu' nel risultato; un termine clinico
(«negativo» del corpus) deve restare. Stampa i totali dei due sistemi e ogni referto in cui differiscono.
"""
import argparse
import asyncio
import collections
import json
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests" / "benchmark"))

ap = argparse.ArgumentParser()
ap.add_argument("--referti", type=int, default=150)
ap.add_argument("--estensione", default=str(ROOT / "extension" / "dist"))
ap.add_argument("--uscita", default="")
args = ap.parse_args()

import generate  # noqa: E402

docs = generate.generate(args.referti)


def desktop(text: str) -> str:
    from clin_text import anonymize_text
    return anonymize_text(text, level=10).text


async def extension(texts):
    from playwright.async_api import async_playwright
    out = []
    async with async_playwright() as p:
        ctx = await p.chromium.launch_persistent_context(
            tempfile.mkdtemp(prefix="clin-confronto-"), headless=True, channel="chromium",
            args=[f"--disable-extensions-except={args.estensione}", f"--load-extension={args.estensione}"])
        sw = ctx.service_workers[0] if ctx.service_workers else await ctx.wait_for_event("serviceworker")
        await sw.evaluate("chrome.offscreen.createDocument({url: 'offscreen.html', reasons: ['WORKERS'], "
                          "justification: 'confronto'}).catch(() => {})")
        page = await ctx.new_page()
        await page.goto(sw.url.rsplit("/", 1)[0] + "/manifest.json")
        for _ in range(120):   # motore e modello pronti
            st = await page.evaluate("chrome.runtime.sendMessage({target: 'offscreen', op: 'state'})")
            if st and st.get("engine") and (st.get("ner") or {}).get("state") == "ready":
                break
            await asyncio.sleep(1)
        print("estensione:", st)
        for t in texts:
            r = await page.evaluate("(t) => chrome.runtime.sendMessage({target: 'offscreen', op: 'anonymize', "
                                    "items: [{kind: 'testo incollato', text: t}], previous: {}})", t)
            out.append(r.get("text", "") if isinstance(r, dict) else "")
        await ctx.close()
    return out


def score(outs):
    rem, tot, kept, ktot = (collections.Counter() for _ in range(4))
    miss = collections.defaultdict(set)
    for d, out in zip(docs, outs):
        for s in d["spans"]:
            tot[s["label"]] += 1
            if s["text"] not in out:
                rem[s["label"]] += 1
            else:
                miss[d["id"]].add(s["text"])
        for n in d["negatives"]:
            ktot[n["kind"]] += 1
            kept[n["kind"]] += n["text"] in out
    return rem, tot, kept, ktot, miss


def main():
    t0 = time.time()
    a = [desktop(d["text"]) for d in docs]
    ta = time.time() - t0
    t0 = time.time()
    b = asyncio.run(extension([d["text"] for d in docs]))
    tb = time.time() - t0
    ra, tot, ka, ktot, ma = score(a)
    rb, _, kb, _, mb = score(b)
    print(f"\n{len(docs)} referti. Computer {ta / len(docs):.2f}s/referto, estensione {tb / len(docs):.2f}s/referto")
    print(f"{'dato':<14}{'computer':>12}{'estensione':>12}   su")
    for k in sorted(tot):
        print(f"{k:<14}{ra[k]:>12}{rb[k]:>12}   {tot[k]}")
    print(f"{'TOTALE':<14}{sum(ra.values()):>12}{sum(rb.values()):>12}   {sum(tot.values())}")
    print("termini clinici rimasti (devono restare):")
    for k in sorted(ktot):
        print(f"  {k:<14}{ka[k]:>10}{kb[k]:>12}   {ktot[k]}")
    norm = lambda t: "\n".join(l.rstrip() for l in t.strip().splitlines() if l.strip())
    same = sum(norm(x) == norm(y) for x, y in zip(a, b))
    print(f"\nrisultati identici (a meno di righe vuote): {same}/{len(docs)}")
    import difflib
    shown = 0
    for x, y in zip(a, b):
        if norm(x) != norm(y) and shown < 8:
            shown += 1
            print("  ---", " | ".join(l for l in difflib.unified_diff(norm(x).splitlines(), norm(y).splitlines(),
                                                                       lineterm="", n=0) if l[:1] in "+-" and l[:3] not in ("+++", "---")))
    diff = []
    for d, x, y in zip(docs, a, b):
        if x != y:
            diff.append({"id": d["id"], "solo_computer_toglie": sorted(mb[d["id"]] - ma[d["id"]]),
                         "solo_estensione_toglie": sorted(ma[d["id"]] - mb[d["id"]])})
    for e in diff[:25]:
        if e["solo_computer_toglie"] or e["solo_estensione_toglie"]:
            print(" ", e)
    if args.uscita:
        Path(args.uscita).write_text(json.dumps({"computer": a, "estensione": b, "differenze": diff},
                                                ensure_ascii=False, indent=1), encoding="utf-8")


main()
