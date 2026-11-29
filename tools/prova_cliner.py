"""
Prova di CLINER nel browser: dentro Chromium, l estensione deve preparare gli stessi token e trovare gli
stessi dati del modello in Python (frasi inventate scritte da tools/export_gliner2_onnx.py in prove.json).

    python3 tools/prova_cliner.py [extension/dist]
"""
import asyncio, json, sys, tempfile, time
from pathlib import Path
from playwright.async_api import async_playwright
EXT = str(Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent / "extension" / "dist").resolve())
prove = json.loads((Path(EXT) / "vendor/gliner/model/prove.json").read_text())
async def main():
    async with async_playwright() as p:
        ctx = await p.chromium.launch_persistent_context(tempfile.mkdtemp(prefix="clin-t-"), headless=True, channel="chromium",
            args=[f"--disable-extensions-except={EXT}", f"--load-extension={EXT}"])
        sw = ctx.service_workers[0] if ctx.service_workers else await ctx.wait_for_event("serviceworker")
        ep = await ctx.new_page()
        ep.on("console", lambda m: print("  console:", m.text[:300]))
        await ep.goto(sw.url.rsplit("/", 1)[0] + "/offscreen.html")
        ok = 0
        for d in prove:
            t = time.time()
            r = await ep.evaluate("async (t) => (await import('./ner.js')).clinerProbe(t)", d["testo"])
            same_ids, same = r["ids"] == d["ids"], r["dati"] == d["dati"]
            ok += same_ids and same
            print("%.1fs ids %s dati %s" % (time.time() - t, same_ids, same), "" if same else (r["dati"], d["dati"]))
        t = time.time()
        r = await ep.evaluate("async (t) => (await import('./ner.js')).entities([t])", "Rivalutata dal collega Ettore Savoldi; la nuora Mirella Zanotti abita in Corso Italia 44, 37121 Verona.")
        print("entities %.1fs" % (time.time() - t), r)
        assert ok == len(prove), f"browser diverso da Python: {ok}/{len(prove)}"
        print("CLINER nel browser uguale a Python:", ok, "/", len(prove))
        await ctx.close()


FRASE = "Elira Shehu, 45enne, giunge in PS per dolore toracico. Emoglobina 13,5 g/dL."


async def ponte():
    """L'app web chiede i nomi al modello dell'estensione (ponte.js): con l'estensione il nome senza etichetta sparisce."""
    import functools, http.server, json as _json, shutil, threading
    root = Path(__file__).resolve().parent.parent
    tmp = Path(tempfile.mkdtemp(prefix="clin-ponte-"))
    shutil.copytree(EXT, tmp / "ext")
    m = _json.loads((tmp / "ext" / "manifest.json").read_text())
    m["content_scripts"][1]["matches"].append("http://localhost/*")     # solo per la prova: l'app vera sta su GitHub Pages
    (tmp / "ext" / "manifest.json").write_text(_json.dumps(m))
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(root / "web" / "dist"))
    handler.log_message = lambda *a: None
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 8797), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    async with async_playwright() as p:
        for con in (False, True):
            args = [f"--disable-extensions-except={tmp / 'ext'}", f"--load-extension={tmp / 'ext'}"] if con else []
            ctx = await p.chromium.launch_persistent_context(tempfile.mkdtemp(prefix="clin-t-"), headless=True, channel="chromium", args=args)
            if con:
                sw = ctx.service_workers[0] if ctx.service_workers else await ctx.wait_for_event("serviceworker")
                ep = await ctx.new_page()
                await ep.goto(sw.url.rsplit("/", 1)[0] + "/manifest.json")
                for _ in range(120):       # motore e modello dell'estensione pronti
                    st = await ep.evaluate("chrome.runtime.sendMessage({target:'background', op:'warmup'}).then(() => chrome.runtime.sendMessage({target:'offscreen', op:'state'})).catch(() => null)")
                    if st and st.get("ner", {}).get("state") == "ready":
                        break
                    await asyncio.sleep(1)
            page = await ctx.new_page()
            await page.goto("http://localhost:8797/")
            await page.wait_for_function("!document.getElementById('run').disabled || document.getElementById('status').textContent.startsWith('Pronto')", timeout=120000)
            await page.fill("#input", FRASE)
            await page.click("#run")
            await page.wait_for_function("!document.getElementById('out').hidden", timeout=180000)
            text = await page.inner_text("#result")
            print("con estensione:" if con else "senza estensione:", text.replace("\n", " ")[:110])
            assert ("Shehu" not in text) == con, "il ponte con l'estensione non funziona come atteso"
            assert "13,5" in text
            await ctx.close()
    srv.shutdown()
    print("ponte app web - estensione: ok")


asyncio.run(main())
asyncio.run(ponte())
