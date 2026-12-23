"""
Prova dell'estensione con l'account obbligatorio, in Chromium, con la piattaforma vera su questo computer: senza accesso nulla
viene letto, dopo l'accesso la revisione riparte da sola, il cruscotto riceve i numeri giusti, un account sospeso si ferma subito.

    python3 tools/prova_accesso.py CARTELLA       (dopo extension/build.py)
"""
import asyncio, functools, http.server, json, os, shutil, subprocess, sys, tempfile, threading
from pathlib import Path
from playwright.async_api import async_playwright

RADICE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RADICE / "piattaforma"))
import archivio as ar, licenze, server

FUORI, TMP, SERVIZIO, PASSWORD = Path(sys.argv[1]), Path(tempfile.mkdtemp(prefix="clin-accesso-")), "http://localhost:8794", "una prova lunga e inventata"
http.server.ThreadingHTTPServer.request_queue_size = 64      # con 5, il valore di Python, a computer carico un file della pagina viene rifiutato
FUORI.mkdir(parents=True, exist_ok=True)
os.environ.update(CLIN_ARCHIVIO=str(TMP / "p" / "prova.db"), CLIN_INDIRIZZO=SERVIZIO, CLIN_LIBERA="1")
ar.prepara(server.ARCHIVIO())
with server.archivio() as db:
    ar.apri_a_tutti(db); chiave = licenze.pubblica(db)
    chi = ar.crea_utente(db, "medico@esempio.test", "Medico di prova", "utente", ar.libera(db)["id"])
    db.execute("UPDATE utenti SET password=?, stato='attivo' WHERE id=?", (ar.cifra(PASSWORD), chi))
threading.Thread(target=server.avvia, args=(8794, "127.0.0.1"), daemon=True).start()

subprocess.run(["cp", "-Rc", str(RADICE / "extension/dist"), str(TMP / "ext")], check=False)      # copia istantanea su APFS
if not (TMP / "ext").exists(): shutil.copytree(RADICE / "extension/dist", TMP / "ext")
m = json.loads((TMP / "ext/manifest.json").read_text()); m["content_scripts"][0]["matches"].append("http://localhost/*"); (TMP / "ext/manifest.json").write_text(json.dumps(m))
c = (TMP / "ext/content.js").read_text(); assert 'mode: "closed"' in c; (TMP / "ext/content.js").write_text(c.replace('mode: "closed"', 'mode: "open"'))
(TMP / "ext/accesso.json").write_text(json.dumps({"servizio": SERVIZIO, "chiave": chiave}))      # come dopo tools/attiva.py e web/build.py
f = TMP / "ext/accedi.html"; f.write_text(f.read_text().replace("connect-src 'self'", f"connect-src 'self' {SERVIZIO}", 1))
(TMP / "sito").mkdir(); (TMP / "sito/index.html").write_text('<!doctype html><meta charset="utf-8"><title>chat di prova</title><textarea id="t" style="width:90%;height:160px"></textarea>')
muto = type("Muto", (http.server.SimpleHTTPRequestHandler,), {"log_message": lambda *a: None})
threading.Thread(target=http.server.ThreadingHTTPServer(("127.0.0.1", 8793), functools.partial(muto, directory=str(TMP / "sito"))).serve_forever, daemon=True).start()

TESTO = "Paziente Mario Rossi, nato il 12/03/1958, CF RSSMRA58C12L219X. Dispnea e cardiopalmo, tel 333 1234567."
INCOLLA = """(t) => { const el = document.querySelector('#t'); el.value = ''; el.focus(); const d = new DataTransfer(); d.setData('text/plain', t);
  el.dispatchEvent(new ClipboardEvent('paste', { clipboardData: d, bubbles: true, cancelable: true })); }"""
FERMO = "!document.querySelector('clin-panel').shadowRoot.querySelector('.dlg').classList.contains('updating')"


async def eventi(n):
    for _ in range(80):
        with server.archivio() as db: e = [dict(r) for r in db.execute("SELECT * FROM eventi ORDER BY id")]; tutto = "".join(db.iterdump())
        if len(e) >= n: break
        await asyncio.sleep(0.1)
    assert len(e) == n and not any(x in tutto for x in ("Rossi", "RSSMRA", "cardiopalmo", "1234567")), e
    return e[-1] if e else None


async def main():
    async with async_playwright() as p:
        ctx = await p.chromium.launch_persistent_context(tempfile.mkdtemp(prefix="clin-t-"), headless=True, channel="chromium", viewport={"width": 1200, "height": 860}, locale="it-IT",
            args=[f"--disable-extensions-except={TMP / 'ext'}", f"--load-extension={TMP / 'ext'}"])
        sw = ctx.service_workers[0] if ctx.service_workers else await ctx.wait_for_event("serviceworker")
        base = sw.url.rsplit("/", 1)[0]; conto = lambda: sw.evaluate("chrome.storage.local.get('conto').then((x) => x.conto?.nome || '')")
        # 1. appena installata apre la pagina dell'accesso; la barra laterale mostra solo l'invito
        for _ in range(50):
            entra = next((x for x in ctx.pages if "accedi.html" in x.url), None)
            if entra: break
            await asyncio.sleep(0.1)
        assert entra, "la pagina dell'accesso non si e' aperta"
        barra = await ctx.new_page(); await barra.goto(base + "/lato.html"); await barra.wait_for_selector("main[data-s=accesso]:not([hidden])"); await barra.screenshot(path=str(FUORI / "e1_barra.png"))
        assert await barra.locator("main:visible").count() == 1
        # 2. nella chat: il testo incollato non entra, non viene elaborato e Clin chiede l'accesso
        chat = await ctx.new_page(); await chat.goto("http://localhost:8793/"); await chat.wait_for_timeout(800); await chat.evaluate(INCOLLA, TESTO)
        await chat.locator(".retry", has_text="Accedi").wait_for(timeout=60000); await chat.screenshot(path=str(FUORI / "e2_chat.png"))
        assert await chat.evaluate("document.querySelector('#t').value") == "" and not await chat.locator(".go").is_enabled(); await eventi(0)
        print("senza accesso: niente testo nella chat, niente conteggi")
        # 3. accesso: la revisione in attesa e la barra ripartono da sole
        await entra.bring_to_front(); await entra.click("label:has([value=password])"); await entra.click("#vai"); await entra.fill("#email", "medico@esempio.test"); await entra.fill("#password", "sbagliata-sbagliata"); await entra.click("#vai")
        await entra.wait_for_selector("#male:not([hidden]), .male:not([hidden])"); assert not await conto()
        await entra.fill("#password", PASSWORD); await entra.click("#vai")
        await chat.bring_to_front(); await chat.locator(".it").first.wait_for(timeout=20000); await chat.wait_for_function(FERMO); assert await conto() == "Medico di prova"
        await barra.wait_for_selector("main[data-s=raccogli]:not([hidden])"); print("dopo l'accesso: revisione e barra ripartono da sole")
        # la pagina dell'accesso non resta una semplice conferma: porta alle chat e all'app web
        await entra.bring_to_front(); await entra.wait_for_selector("#azioni:not([hidden]) a"); await entra.wait_for_timeout(300); await entra.screenshot(path=str(FUORI / "e3_pronto.png"))
        mete = await entra.eval_on_selector_all("#azioni a", "(l) => l.map((a) => a.href)")
        assert mete[:3] == ["https://chatgpt.com/", "https://claude.ai/new", "https://gemini.google.com/app"] and mete[3].endswith("/clin/app/"), mete
        assert await entra.evaluate("document.documentElement.scrollWidth <= innerWidth"), "pagina dopo l'accesso piu' larga dello schermo"
        # 4. due parole coperte, una annullata; un dato rimesso in chiaro: il cruscotto deve dire 1 e 1
        voci = await chat.locator(".it").count()
        for parola in ("cardiopalmo", "Dispnea"):
            await chat.fill(".word", parola); await chat.click(".add .b"); await chat.wait_for_function(f"[...document.querySelector('clin-panel').shadowRoot.querySelectorAll('.it-v')].some((e) => /{parola}/i.test(e.textContent)) && {FERMO}", timeout=60000)
        await chat.click(".undo"); await chat.wait_for_function(f"![...document.querySelector('clin-panel').shadowRoot.querySelectorAll('.it-v')].some((e) => /Dispnea/i.test(e.textContent)) && {FERMO}", timeout=60000)
        await chat.locator(".it .sw").first.click(); await chat.wait_for_function(f"document.querySelector('clin-panel').shadowRoot.querySelector('.it.off') && {FERMO}", timeout=60000)
        await chat.click(".go"); e = await eventi(1); print("conteggio:", e)
        assert (e["funzione"], e["canale"], e["formato"], e["esito"], e["documenti"], e["aggiunti"], e["scoperti"], e["coperti"]) == ("copertura", "chat", "testo", "ok", 1, 1, 1, voci), (voci, e)
        # 5. chiudere senza mandare e' un utilizzo annullato
        await chat.wait_for_timeout(400); await chat.evaluate(INCOLLA, TESTO); await chat.locator(".dlg-b").wait_for(state="visible", timeout=60000); await chat.wait_for_function(FERMO); await chat.keyboard.press("Escape")
        assert (await eventi(2))["esito"] == "annullato"
        # 6. account sospeso: al primo contatto con il servizio Clin si ferma
        with server.archivio() as db: db.execute("UPDATE utenti SET stato='sospeso' WHERE id=?", (chi,))
        await chat.wait_for_timeout(400); await chat.evaluate(INCOLLA, TESTO); await chat.locator(".dlg-b").wait_for(state="visible", timeout=60000); await chat.wait_for_function(FERMO); await chat.keyboard.press("Escape")
        for _ in range(50):
            if not await conto(): break
            await asyncio.sleep(0.1)
        assert not await conto(); await chat.evaluate(INCOLLA, TESTO); await chat.locator(".retry", has_text="Accedi").wait_for(timeout=60000); await eventi(2)
        print("sospeso: Clin richiede l'accesso, tutto a posto"); await ctx.close()


asyncio.run(main())
