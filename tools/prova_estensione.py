"""
Prova dell'estensione dentro Chromium, su una finta pagina di chat con dati inventati:
incolla (passaggio diretto e finestra di controllo), PDF dal selettore di file, interruttori,
parola aggiunta, consegna al sito, pannello con la risposta ripristinata, Esc, PowerPoint, foto, email,
TIFF, nome scelto per un segnaposto, annulla e ripeti, cambio di lingua.

    python3 tools/prova_estensione.py [--dark]

Lavora su una copia temporanea di extension/dist in cui la pagina di prova (localhost) e'
tra i siti ammessi e lo shadow DOM e' aperto, cosi' Playwright puo' leggere l'interfaccia.
Richiede Playwright con Chromium e PyMuPDF. Gli screenshot restano nella cartella temporanea.
"""
import asyncio, functools, http.server, json, shutil, subprocess, sys, tempfile, threading, time
from pathlib import Path
from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parent.parent
SP = Path(tempfile.mkdtemp(prefix="clin-prova-"))
subprocess.run(["cp", "-Rc", str(ROOT / "extension" / "dist"), str(SP / "ext")], check=False)  # copia istantanea su APFS
if not (SP / "ext").exists():
    shutil.copytree(ROOT / "extension" / "dist", SP / "ext")
m = json.loads((SP / "ext" / "manifest.json").read_text())
m["content_scripts"][0]["matches"].append("http://localhost/*")
(SP / "ext" / "manifest.json").write_text(json.dumps(m))
c = (SP / "ext" / "content.js").read_text(encoding="utf-8")
assert 'mode: "closed"' in c
(SP / "ext" / "content.js").write_text(c.replace('mode: "closed"', 'mode: "open"'), encoding="utf-8")
(SP / "site").mkdir()
DARK = "--dark" in sys.argv
(SP / "site" / "index.html").write_text(f'''<!doctype html><meta charset="utf-8"><title>chat di prova</title>
<body style="margin:0;font:16px system-ui;background:{"#1e1f20" if DARK else "#fff"};color:{"#eee" if DARK else "#111"}">
<main style="max-width:760px;margin:40px auto;padding:0 20px"><h2>Chat di prova</h2>
<div data-message-author-role="assistant"><div class="markdown">Il paziente [PAZIENTE_1] va rivalutato tra 7 giorni.</div></div>
<form style="margin-top:40px"><textarea id="t" style="width:100%;height:160px;font:inherit"></textarea>
<input type="file" id="f" multiple></form></main></body>''', encoding="utf-8")
import fitz
doc = fitz.open()
for n in range(2):
    y = 72
    for line in ["OSPEDALE SAN GIOVANNI - U.O. Medicina Interna", "LETTERA DI DIMISSIONE", "",
                 "Paziente: Mario Rossi, nato il 12/03/1958 a Torino", "Codice fiscale: RSSMRA58C12L219X   Tel. 333 1234567",
                 "Residente in via Garibaldi 14, 10122 Torino", "", "Ricoverato dal 02/11/2026 al 09/11/2026 per polmonite lobare destra.",
                 "Emoglobina 13,5 g/dL, PCR 4,2 mg/dL.", "Il sig. Rossi viene dimesso in buone condizioni generali.", "", "Dott.ssa Giulia Bianchi"]:
        (doc.new_page() if y == 72 else doc[-1]).insert_text((72, y), line, fontsize=11); y += 22
doc.save(SP / "site" / "lettera.pdf")
import zipfile
with zipfile.ZipFile(SP / "site" / "caso.pptx", "w") as z:  # diapositiva minima, con una foto da svuotare
    z.writestr("[Content_Types].xml", "<Types/>")
    z.writestr("ppt/slides/slide1.xml", '<p:sld xmlns:a="x" xmlns:p="y"><a:p><a:r><a:t>Paziente: Mario Rossi, CF RSSMRA58C12L219X</a:t></a:r></a:p>'
                                        '<a:p><a:r><a:t>Emoglobina 13,5 g/dL.</a:t></a:r></a:p></p:sld>')
    z.writestr("ppt/media/image1.png", b"FOTO DEL REFERTO DI MARIO ROSSI")
# carta d'identita' (inventata) fotografata di lato: l'OCR deve leggerla nel verso giusto
card = fitz.open(); cp = card.new_page(width=450, height=280)
for i, (k, v) in enumerate([("Cognome", "ROSSI"), ("Nome", "MARIO"), ("nato il", "12/03/1958"), ("a", "Torino (TO)"),
                            ("Residenza", "Via Garibaldi 14"), ("Codice fiscale", "RSSMRA58C12L219X")]):
    cp.insert_text((20, 35 + i * 38), k, fontsize=13, fontname="tiro"); cp.insert_text((150, 35 + i * 38), v, fontsize=15, fontname="cour")
pix = cp.get_pixmap(dpi=200); rot = fitz.open(); rp = rot.new_page(width=pix.height, height=pix.width)
rp.insert_image(rp.rect, pixmap=pix, rotate=90); rp.get_pixmap(dpi=72).save(str(SP / "site" / "carta.png"))
# scansione (inventata) con una firma nera a mano vicino a «Il Medico» e un tracciato ECG che deve restare
import math, random
random.seed(7)
sd = fitz.open(); sp = sd.new_page(width=595, height=842)
sp.insert_text((60, 80), "Diagnosi: polmonite lobare destra. Terapia: amoxicillina.", fontsize=11)
for i in range(199):
    sp.draw_line((60 + i * 2.2, 300 + (math.sin(i / 3) * 6 if i % 25 else -25)), (60 + (i + 1) * 2.2, 300 + (math.sin((i + 1) / 3) * 6 if (i + 1) % 25 else -25)), width=0.8)
sp.insert_text((360, 560), "Il Medico", fontsize=11)
sh = sp.new_shape(); px, py = 350, 600
for i in range(28):
    nx, ny = 350 + 150 * i / 27 + random.uniform(-4, 4), 600 + random.uniform(-14, 10)
    sh.draw_bezier((px, py), (px + 6, py - 12), (nx - 6, ny + 12), (nx, ny)); px, py = nx, ny
sh.finish(color=(0.05, 0.05, 0.1), width=1.6, closePath=False); sh.commit()
sp.get_pixmap(dpi=150).save(str(SP / "site" / "firmata.png"))
(SP / "site" / "lettera.eml").write_text(
    "From: Anna Verdi <anna.verdi@example.org>\nTo: Dott. Luca Neri <luca.neri@example.org>\nSubject: Dimissione Mario Rossi\n"
    "Content-Type: text/plain; charset=utf-8\n\nSi dimette il paziente Mario Rossi, nato il 12/03/1958. Diagnosi: NSTEMI.\n", encoding="utf-8")
from PIL import Image
pages = [Image.frombytes("RGB", (x.width, x.height), x.samples) for x in (pg.get_pixmap(dpi=150) for pg in doc)]
pages[0].save(SP / "site" / "fax.tiff", save_all=True, append_images=pages[1:])
EXT = str(SP / "ext")
PAGE = "index.html"
h = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(SP / "site"))
h.log_message = lambda *a: None
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 8799), h)
threading.Thread(target=srv.serve_forever, daemon=True).start()
TXT = "Paziente Mario Rossi, nato il 12/03/1958, CF RSSMRA58C12L219X. Visitato dalla Dott.ssa Giulia Bianchi per dispnea. Tel 333 1234567. Emoglobina 13,5 g/dL. " * 3

PASTE = """(t) => { const el = document.querySelector('#t'); el.focus(); const dt = new DataTransfer(); dt.setData('text/plain', t);
  el.dispatchEvent(new ClipboardEvent('paste', {clipboardData: dt, bubbles: true, cancelable: true})); }"""

async def main():
    async with async_playwright() as p:
        ctx = await p.chromium.launch_persistent_context(tempfile.mkdtemp(prefix="clin-t-"), headless=True, channel="chromium",
            viewport={"width": 1320, "height": 860}, locale="it-IT", args=[f"--disable-extensions-except={EXT}", f"--load-extension={EXT}"])
        sw = ctx.service_workers[0] if ctx.service_workers else await ctx.wait_for_event("serviceworker")
        page = await ctx.new_page()
        logs = []
        page.on("console", lambda m: logs.append(m.text))
        await page.goto(f"http://localhost:8799/{PAGE}")
        ep = await ctx.new_page(); await ep.goto(sw.url.rsplit("/", 1)[0] + "/manifest.json")
        t0 = time.time()
        while True:
            st = await ep.evaluate("chrome.runtime.sendMessage({target:'offscreen', op:'state'}).catch(e => ({err: String(e)}))")
            if st and st.get("engine") and st.get("ner", {}).get("state") == "ready": break
            if time.time() - t0 > 120: print("TIMEOUT state", st); break
            await asyncio.sleep(1)
        print("motore pronto in %.1fs" % (time.time() - t0), st)
        await page.bring_to_front()
        # A: anche un testo breve senza dati aspetta l'ok; gli indizi indiretti sono segnalati e si coprono con un clic
        await page.evaluate(PASTE, "riassumi in tre punti")
        await page.locator(".dlg-b").wait_for(state="visible", timeout=60000)
        assert await page.evaluate("document.querySelector('#t').value") == "" and await page.locator(".ind").count() == 0
        await page.locator(".go").click()
        await page.wait_for_function("document.querySelector('#t').value.includes('riassumi')", timeout=60000)
        print("A ok: entra solo dopo l'approvazione, dialog nascosto =", await page.locator(".ov").is_hidden())
        await page.evaluate("document.querySelector('#t').value=''")
        await page.evaluate(PASTE, "Uomo di 60 anni, sindaco del paese, caduto alla sagra.")
        await page.locator(".ind").first.wait_for(timeout=60000)
        n = await page.locator(".ind").count()
        await page.screenshot(path=str(SP / "shot_indizi_.png"))
        await page.locator(".ind .b").first.click()
        await page.wait_for_function(f"document.querySelector('clin-panel').shadowRoot.querySelectorAll('.ind').length === {n - 1} && !document.querySelector('clin-panel').shadowRoot.querySelector('.dlg').classList.contains('updating')", timeout=60000)
        print("  indizi segnalati:", n, "| dopo «Copri»:", n - 1)
        await page.keyboard.press("Escape"); await asyncio.sleep(.3)
        assert await page.evaluate("document.querySelector('#t').value") == ""
        # B: testo clinico -> revisione
        t = time.time(); await page.evaluate(PASTE, TXT)
        await page.locator(".dlg-b").wait_for(state="visible", timeout=120000)
        print("B revisione testo in %.2fs" % (time.time() - t), "righe:", await page.locator(".it").count(), "| contatore:", await page.locator(".cnt b").inner_text())
        print("  gruppi:", await page.locator(".gk").all_inner_texts())
        print("  righe:", await page.locator(".it").all_inner_texts())
        await page.screenshot(path=str(SP / "shot_text_.png"))
        t = time.time(); await page.locator(".it .sw").first.click()
        await page.wait_for_function("document.querySelector('clin-panel').shadowRoot.querySelector('.it.off .it-p')?.textContent === 'in chiaro' && !document.querySelector('clin-panel').shadowRoot.querySelector('.dlg').classList.contains('updating')", timeout=60000)
        print("  spunta tolta, rielaborato in %.2fs" % (time.time() - t), "|", await page.locator(".cnt-s").inner_text())
        await page.locator(".go").click()
        v = await page.evaluate("document.querySelector('#t').value")
        print("  inserito:", v[:150].replace("\n", " "))
        assert "[" in v and "RSSMRA58C12L219X" not in v
        await page.evaluate("document.querySelector('#t').value=''")
        await asyncio.sleep(.3)
        # C: PDF dal selettore file della pagina
        t = time.time(); await page.set_input_files("#f", str(SP / "site" / "lettera.pdf"))
        await page.locator(".dlg-b").wait_for(state="visible", timeout=180000)
        print("C revisione PDF in %.2fs" % (time.time() - t), "righe:", await page.locator(".it").count(), "| pagine:", await page.locator(".pv .pg").first.inner_text())
        print("  righe:", await page.locator(".it").all_inner_texts())
        await page.screenshot(path=str(SP / "shot_pdf_.png"))
        t = time.time(); await page.locator(".it .sw").nth(1).click()
        await page.wait_for_function("document.querySelector('clin-panel').shadowRoot.querySelector('.it.off .it-p')?.textContent === 'in chiaro' && !document.querySelector('clin-panel').shadowRoot.querySelector('.dlg').classList.contains('updating')", timeout=120000)
        print("  spunta PDF rielaborata in %.2fs" % (time.time() - t))
        # anteprima interattiva: clic su un riquadro coperto -> in chiaro; selezione di una parola -> «Copri»
        R = "document.querySelector('clin-panel').shadowRoot"
        n_cov = await page.evaluate(f"{R}.querySelectorAll('.words span.cov').length")
        n_w = await page.evaluate(f"{R}.querySelectorAll('.words span').length")
        assert n_w > 20 and n_cov > 0, (n_w, n_cov)
        await page.evaluate(f"{R}.querySelectorAll('.words span').forEach(x => x.style.outline = '1px solid rgba(37,99,235,.8)')")
        await page.screenshot(path=str(SP / "shot_parole_.png"))   # controllo a occhio: ogni parola nel suo riquadro
        await page.evaluate(f"{R}.querySelectorAll('.words span').forEach(x => x.style.outline = '')")
        ph = await page.evaluate(f"(() => {{ const s = {R}.querySelector('.words span.cov'); s.click(); return s.dataset.ph; }})()")
        await page.wait_for_function(f"[...{R}.querySelectorAll('.it.off')].some(l => l.dataset.ph === '{ph}') && !{R}.querySelector('.dlg').classList.contains('updating')", timeout=120000)
        print(f"  clic sul documento: {ph} lasciato in chiaro ({n_w} parole, {n_cov} riquadri)")
        word = await page.evaluate(f"""(() => {{ const s = [...{R}.querySelectorAll('.words span:not(.cov)')].find(x => /^polmonite/i.test(x.textContent));
            const r = document.createRange(); r.selectNodeContents(s.firstChild); const sel = {R}.getSelection ? {R}.getSelection() : getSelection();
            sel.removeAllRanges(); sel.addRange(r); s.dispatchEvent(new MouseEvent('mouseup', {{bubbles: true}})); return s.textContent.trim(); }})()""")
        await page.wait_for_function(f"!{R}.querySelector('.selb').hidden", timeout=5000)
        print("  selezione sul documento:", await page.evaluate(f"{R}.querySelector('.selb').textContent"))
        await page.evaluate(f"{R}.getSelection ? {R}.getSelection().removeAllRanges() : getSelection().removeAllRanges()")
        await page.locator(".word").fill("polmonite"); await page.locator(".add .b").click()
        await page.wait_for_function("[...document.querySelector('clin-panel').shadowRoot.querySelectorAll('.it-v')].some(e => /polmonite/i.test(e.textContent))", timeout=120000)
        print("  parola aggiunta ok")
        await page.locator(".go").click()
        await page.wait_for_function("document.querySelector('#f').files.length === 1", timeout=30000)
        print("  consegnato:", await page.evaluate("[...document.querySelector('#f').files].map(f => f.name + ' ' + f.size)"))
        await asyncio.sleep(.5)
        await page.screenshot(path=str(SP / "shot_toast_.png"))
        # D: niente pannello nella chat; la barra laterale mostra «Clin su questa chat» e rimette i nomi nella risposta
        assert await page.evaluate(f"!{R}.querySelector('.pop')"), "il vecchio pannello e' ancora nella pagina"
        await page.evaluate("""() => { const d = document.createElement('div'); d.setAttribute('data-message-author-role', 'assistant');
            d.textContent = 'Gentile collega, [PAZIENTE_1] sta meglio.'; document.body.append(d); }""")
        lato = await ctx.new_page(); await lato.goto(sw.url.rsplit("/", 1)[0] + "/lato.html"); await page.bring_to_front()
        await lato.locator("#chat").wait_for(state="visible", timeout=15000)
        assert await lato.locator("#chat-on").is_checked()
        await lato.locator("#chat-risposta").click()
        await lato.locator("#chat-out").wait_for(state="visible", timeout=15000)
        chiaro = await lato.locator("#chat-out .chat-testo").inner_text(); print("D risposta con i nomi veri:", chiaro)
        assert "[PAZIENTE_1]" not in chiaro and "Gentile collega" in chiaro, chiaro
        await lato.screenshot(path=str(SP / "shot_lato_chat_.png"))
        await lato.locator("#chat-on").click()                 # in pausa dalla barra: il pulsante nella chat lo dice
        await page.wait_for_function(f"{R}.querySelector('.fab').classList.contains('off')", timeout=5000)
        await lato.locator("#chat-on").click()
        await page.wait_for_function(f"!{R}.querySelector('.fab').classList.contains('off')", timeout=5000)
        await page.evaluate("document.querySelector('[data-message-author-role=assistant]').remove()")
        await lato.close(); await page.bring_to_front()
        # E: stretto
        await page.set_viewport_size({"width": 700, "height": 800})
        await page.evaluate(PASTE, TXT)
        await page.locator(".dlg-b").wait_for(state="visible", timeout=120000)
        await page.screenshot(path=str(SP / "shot_narrow_.png"))
        await page.keyboard.press("Escape"); await asyncio.sleep(.3)
        print("E Esc chiude:", await page.locator(".ov").is_hidden())
        # F: PowerPoint
        await page.set_viewport_size({"width": 1320, "height": 860})
        await page.evaluate("document.querySelector('#f').value = ''")
        await page.set_input_files("#f", str(SP / "site" / "caso.pptx"))
        await page.locator(".dlg-b").wait_for(state="visible", timeout=120000)
        shown = await page.locator(".pv .txt").inner_text()
        assert "Emoglobina 13,5" in shown and "Rossi" not in shown, shown
        await page.locator(".go").click()
        await page.wait_for_function("document.querySelector('#f').files.length === 1 && document.querySelector('#f').files[0].name.endsWith('.pptx')", timeout=30000)
        raw = await page.evaluate("document.querySelector('#f').files[0].text()")
        assert "Rossi" not in raw and "ROSSI" not in raw and "RSSMRA" not in raw
        print("F PowerPoint: anteprima e file consegnato senza dati personali")
        # G: foto ruotata di un documento d'identita'
        await page.evaluate("document.querySelector('#f').value = ''")
        t = time.time(); await page.set_input_files("#f", str(SP / "site" / "carta.png"))
        await page.locator(".dlg-b").wait_for(state="visible", timeout=180000)
        await page.wait_for_function("!document.querySelector('clin-panel').shadowRoot.querySelector('.dlg').classList.contains('updating') && document.querySelector('clin-panel').shadowRoot.querySelectorAll('.it').length > 0", timeout=180000)
        found = " ".join(await page.locator(".it").all_inner_texts())
        await page.screenshot(path=str(SP / "shot_carta_.png"))
        for v in ("ROSSI", "MARIO", "12/03/1958", "Torino", "RSSMRA58C12L219X"):
            assert v in found, (v, found)
        print("G carta d'identita' ruotata: dati trovati in %.1fs" % (time.time() - t))
        await page.locator(".go").click()
        # H: firma a mano su una scansione: coperta nel file che arriva al sito, il tracciato ECG resta
        await page.wait_for_function("document.querySelector('#f').files.length === 1", timeout=30000)
        await page.evaluate("document.querySelector('#f').value = ''")
        await page.set_input_files("#f", str(SP / "site" / "firmata.png"))
        await page.locator(".dlg-b").wait_for(state="visible", timeout=180000)
        await page.wait_for_function("!document.querySelector('clin-panel').shadowRoot.querySelector('.dlg').classList.contains('updating')", timeout=180000)
        await page.locator(".go").click()
        await page.wait_for_function("document.querySelector('#f').files.length === 1", timeout=30000)
        dark = await page.evaluate("""async () => {
          const bmp = await createImageBitmap(document.querySelector('#f').files[0]);
          const c = new OffscreenCanvas(bmp.width, bmp.height), x = c.getContext('2d'); x.drawImage(bmp, 0, 0);
          const f = (x0, y0, x1, y1) => { const sx = c.width / 595, sy = c.height / 842;
            const d = x.getImageData(x0 * sx, y0 * sy, (x1 - x0) * sx, (y1 - y0) * sy).data; let k = 0;
            for (let i = 0; i < d.length; i += 4) k += (d[i] + d[i + 1] + d[i + 2]) / 3 < 100; return k / (d.length / 4); };
          return { firma: f(355, 590, 495, 605), ecg: f(60, 270, 500, 315) };
        }""")
        assert dark["firma"] > 0.9 and dark["ecg"] < 0.3, dark
        print("H firma a mano coperta, tracciato intatto:", {k: round(v, 2) for k, v in dark.items()})
        # I: email e TIFF di due pagine; nome scelto per un segnaposto, annulla e ripeti, interfaccia in tedesco
        ready = "!document.querySelector('clin-panel').shadowRoot.querySelector('.dlg').classList.contains('updating')"
        for name in ("lettera.eml", "fax.tiff"):
            await page.evaluate("document.querySelector('#f').value = ''")
            await page.set_input_files("#f", str(SP / "site" / name))
            await page.locator(".dlg-b").wait_for(state="visible", timeout=180000)
            await page.wait_for_function(ready, timeout=180000)
            found = " ".join(await page.locator(".it").all_inner_texts())
            assert "Rossi" in found and "12/03/1958" in found, (name, found)
            if name == "lettera.eml":
                await page.locator(".it .it-p").first.click()
                await page.locator(".it-e").fill("caso A"); await page.keyboard.press("Enter")
                pills = lambda: page.locator(".it .it-p").all_inner_texts()
                async def wait(ph):
                    await page.wait_for_function(f"[...{R}.querySelectorAll('.it .it-p')].some(e => e.textContent === '{ph}') && {ready}", timeout=60000)
                await wait("[CASO_A_1]")
                await page.locator(".undo").click(); await wait("[PAZIENTE_1]")
                assert "[CASO_A_1]" not in await pills()
                await page.locator(".redo").click(); await wait("[CASO_A_1]")
                await ep.evaluate("chrome.storage.local.set({lingua: 'de'})")
                await page.wait_for_function(f"{R}.querySelector('.go').textContent.includes('darf zur KI')", timeout=5000)
                assert "Rossi" in " ".join(await page.locator(".it-v").all_inner_texts())
                await page.screenshot(path=str(SP / "shot_tedesco_.png"))
                await ep.evaluate("chrome.storage.local.set({lingua: 'it'})")
            await page.locator(".go").click()
            await page.wait_for_function("document.querySelector('#f').files.length === 1", timeout=30000)
            print("I consegnato:", await page.evaluate("document.querySelector('#f').files[0].name"))
            if name == "lettera.eml":
                sent = await page.evaluate("document.querySelector('#f').files[0].text()")
                assert "[CASO_A_1]" in sent and "Rossi" not in sent and "rossi" not in sent, sent
        errs = [l for l in logs if "Clin" in l or "rror" in l]
        print("console:", errs[:8])
        print("screenshot in", SP)
        await ctx.close()
asyncio.run(main())
