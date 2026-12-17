"""
Prova completa degli account in Chromium, con l'app web vera (web/dist) e la piattaforma su questo computer: primo amministratore
con secondo fattore, registrazione libera dall'app, password, primo lavoro, avviso a tutti. Le email non partono: si leggono qui.

    python3 tools/prova_registrazione.py CARTELLA
"""
import asyncio, functools, http.server, json, os, re, shutil, sys, tempfile, threading
from pathlib import Path
from playwright.async_api import async_playwright

RADICE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RADICE / "piattaforma"))
import archivio as ar, licenze, posta, server

FUORI, PORTA, APP, TMP = Path(sys.argv[1]), 8796, 8795, Path(tempfile.mkdtemp())
FUORI.mkdir(parents=True, exist_ok=True)
SERVIZIO, PASSWORD = f"http://localhost:{PORTA}", "una prova lunga e inventata"
os.environ.update(CLIN_ARCHIVIO=str(TMP / "prova.db"), CLIN_INDIRIZZO=SERVIZIO, CLIN_LIBERA="1", CLIN_ADMIN="capo@clin.test")
lettere = []
posta.attiva = lambda: True
posta.manda = lambda m: lettere.extend(m) or len(m)
threading.Thread(target=server.avvia, args=(PORTA, "127.0.0.1"), daemon=True).start()


def app_web():
    """web/dist com'e' dopo tools/attiva.py, ma verso il servizio di prova."""
    shutil.copytree(RADICE / "web/dist", TMP / "app")
    with server.archivio() as db: chiave = licenze.pubblica(db)
    (TMP / "app/accesso.json").write_text(json.dumps({"servizio": SERVIZIO, "chiave": chiave}))
    f = TMP / "app/accedi.html"; f.write_text(f.read_text().replace("connect-src 'self'", f"connect-src 'self' {SERVIZIO}", 1))
    muto = type("Muto", (http.server.SimpleHTTPRequestHandler,), {"log_message": lambda *a: None})
    http.server.ThreadingHTTPServer(("127.0.0.1", APP), functools.partial(muto, directory=str(TMP / "app"))).serve_forever()


async def main():
    while not lettere: await asyncio.sleep(0.1)
    threading.Thread(target=app_web, daemon=True).start()
    link = lambda: re.search(r"http://\S+#invito=\S+", lettere[-1][2])[0]
    async with async_playwright() as p:
        b = await p.chromium.launch(); errori = []
        async def pagina(**k):
            pg = await (await b.new_context(locale="it-IT", **k)).new_page()
            pg.on("console", lambda m: errori.append(m.text) if m.type == "error" and "401" not in m.text else None); pg.on("pageerror", lambda e: errori.append(str(e)))
            return pg
        # 1. l'amministratore sceglie la password e collega l'app di verifica
        capo = await pagina(viewport={"width": 1360, "height": 900})
        await capo.goto(link()); await capo.wait_for_selector("#invito-chi:not(:empty)"); await capo.screenshot(path=str(FUORI / "1_admin.png"))
        await capo.reload(); await capo.wait_for_selector("#invito-chi:not(:empty)")      # ricaricata a meta': l'invito resta
        segreto = (await capo.text_content("#totp-chiave")).replace(" ", "")
        await capo.fill("#invito [name=password]", PASSWORD); await capo.click("#invito .pri"); await capo.fill("#invito [name=codice]", ar.codice_totp(segreto, ar.adesso() // 30)); await capo.click("#invito .pri")
        await capo.wait_for_selector("#entra:not([hidden])"); await capo.fill("#entra [name=email]", "capo@clin.test"); await capo.fill("#entra [name=password]", PASSWORD); await capo.click("#entra .pri")
        await capo.wait_for_selector("#riga-codice:not([hidden])"); await capo.fill("#entra [name=codice]", ar.codice_totp(segreto, ar.adesso() // 30 + 1)); await capo.click("#entra .pri")
        await capo.wait_for_selector("#voci a"); print("amministratore dentro:", [await a.inner_text() for a in await capo.locator("#voci a").all()])
        # 2. una persona qualunque si registra dall'app web, sul telefono
        io = await pagina(viewport={"width": 390, "height": 844})
        await io.goto(f"http://localhost:{APP}/"); await io.wait_for_selector("[data-passo=Account]:visible"); await io.screenshot(path=str(FUORI / "2_scelta.png"), full_page=True); await io.click("#vai"); await io.fill("#email", "medico@esempio.test")
        await io.screenshot(path=str(FUORI / "2_registrazione.png"), full_page=True)
        n = len(lettere); await io.click("#vai"); await io.wait_for_selector("#fatto:not([hidden])"); await io.screenshot(path=str(FUORI / "3_posta.png"))
        assert len(lettere) == n + 1 and lettere[-1][0] == "medico@esempio.test"; print(lettere[-1][2])
        await io.goto(link()); await io.wait_for_selector("#invito-chi:not(:empty)"); await io.fill("#invito [name=password]", PASSWORD)
        await io.screenshot(path=str(FUORI / "4_password.png")); await io.click("#invito .pri"); await io.wait_for_timeout(2500); await io.screenshot(path=str(FUORI / "5_dopo.png"))
        # 3. accesso e primo lavoro
        async def entra():
            await io.goto(f"http://localhost:{APP}/accedi.html"); await io.fill("#email", "medico@esempio.test"); await io.fill("#password", PASSWORD); await io.click("#vai"); await io.wait_for_selector("#input")
        await entra()
        await io.fill("#input", "Paziente: Mario Rossi, nato il 12/03/1950. Ricoverato per polmonite."); await io.wait_for_function("!document.querySelector('#run').disabled", timeout=120000)
        await io.click("#run"); await io.wait_for_selector("#out:not([hidden])", timeout=60000); await io.screenshot(path=str(FUORI / "6_lavoro.png"), full_page=True)
        assert "Mario Rossi" not in await io.inner_text("#out")
        # il cruscotto conta il lavoro dopo l'ok: un utilizzo, dal web, senza testi. Uno ricominciato prima dell'ok e' annullato
        async def eventi(n):
            for _ in range(80):
                with server.archivio() as db: e = [dict(r) for r in db.execute("SELECT * FROM eventi ORDER BY id")]; tutto = "".join(db.iterdump())
                if len(e) >= n: break
                await asyncio.sleep(0.1)
            assert len(e) == n and "Rossi" not in tutto, e
            return e[-1]
        assert not await io.evaluate("localStorage.getItem('clin.uso')")
        await io.click("#approva"); e = await eventi(1); print("conteggio:", e)
        assert (e["funzione"], e["canale"], e["formato"], e["esito"], e["documenti"]) == ("copertura", "web", "testo", "ok", 1) and e["coperti"] >= 2 and e["durata"] > 0
        await io.fill("#input", "Paziente: Mario Rossi, ricoverato per polmonite."); await io.click("#run"); await io.wait_for_function("!document.querySelector('#run').disabled", timeout=60000); await io.wait_for_timeout(500)
        await io.click("#clear"); assert (await eventi(2))["esito"] == "annullato"
        assert (await capo.evaluate("fetch('/api/dati?misure=azioni,documenti,annullati,attivi&per=&da=2020-01-01&a=2099-01-01').then((r) => r.json())"))["righe"][0]["valori"] == [2, 1, 50, 1]
        # 4. avviso a tutti: email e messaggio nell'app, una volta sola
        await capo.goto(f"{SERVIZIO}/#servizio"); await capo.fill("textarea[maxlength]", "Dal 1° marzo Clin richiede una licenza. Fino ad allora resta gratuito."); await capo.click("form:has(textarea[maxlength]) .spunta input"); n = len(lettere)
        await capo.click("form:has(textarea[maxlength]) .pri"); await capo.wait_for_selector("text=Email in partenza: 2"); await capo.screenshot(path=str(FUORI / "7_avviso.png"), full_page=True); assert len(lettere) == n + 2
        await capo.goto(f"{SERVIZIO}/#strutture"); await capo.wait_for_timeout(700); await capo.screenshot(path=str(FUORI / "8_strutture.png"), full_page=True)
        await io.evaluate("localStorage.removeItem('clin.conto')"); await entra(); await io.wait_for_selector("#annuncio:not([hidden])"); await io.screenshot(path=str(FUORI / "9_annuncio.png"))
        await io.click("#annuncio button"); await io.reload(); await io.wait_for_selector("#input"); await io.wait_for_timeout(800); assert await io.locator("#annuncio").is_hidden()
        print("errori:", errori); await b.close()


asyncio.run(main())
