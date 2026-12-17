"""
Prova del cruscotto in Chromium con i dati inventati di piattaforma/demo.py: tutte le sezioni come amministratore e come
gestore, su computer e telefono, nuovo account con invito e secondo fattore. Screenshot nella cartella data.

    python3 tools/prova_cruscotto.py CARTELLA
"""
import asyncio, os, sys, tempfile, threading
from pathlib import Path
from playwright.async_api import async_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "piattaforma"))
import archivio as ar, demo, server

FUORI, PORTA = Path(sys.argv[1]), 8797
os.environ.update(CLIN_ARCHIVIO=str(Path(tempfile.mkdtemp()) / "demo.db"), CLIN_DIMOSTRAZIONE="1", CLIN_INDIRIZZO=f"http://localhost:{PORTA}")
demo.riempi(server.ARCHIVIO())
threading.Thread(target=server.avvia, args=(PORTA, "127.0.0.1"), daemon=True).start()


async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch()
        errori = []
        for chi in ("admin", "gestore", "ricerca"):
            c = await b.new_context(viewport={"width": 1360, "height": 900}, locale="it-IT"); pg = await c.new_page()
            pg.on("console", lambda m: errori.append(m.text) if m.type == "error" and "401" not in m.text else None); pg.on("pageerror", lambda e: errori.append(str(e)))
            await pg.goto(f"http://localhost:{PORTA}/")
            await pg.wait_for_selector("#entra"); await pg.screenshot(path=str(FUORI / "z_accesso.png")); await pg.fill("#entra [name=email]", f"{chi}@clin.test"); await pg.fill("#entra [name=password]", demo.DEMO); await pg.click("#entra .pri")
            await pg.wait_for_selector("#voci a")
            voci = [(await a.get_attribute("href"))[1:] for a in await pg.locator("#voci a").all()]
            print(chi, voci)
            for v in voci:
                await pg.goto(f"http://localhost:{PORTA}/#{v}"); await pg.wait_for_timeout(700)
                await pg.screenshot(path=str(FUORI / f"{chi}_{v}.png"), full_page=True)
                largo = await pg.evaluate("document.documentElement.scrollWidth"); assert largo <= 1360, (v, largo)
            if chi == "admin":
                await pg.goto(f"http://localhost:{PORTA}/#utenti"); await pg.click("text=Nuovo account")
                await pg.fill("dialog [name=nome]", "Nuovo Gestore"); await pg.fill("dialog [name=email]", "nuovo@clin.test")
                await pg.click("dialog label:has([value=gestore])"); await pg.select_option("dialog [name=struttura]", "2"); await pg.screenshot(path=str(FUORI / "z_nuovo.png"))
                await pg.click("dialog .pri"); link = await pg.inner_text("dialog .invito"); await pg.screenshot(path=str(FUORI / "z_invito.png"))
                c2 = await b.new_context(viewport={"width": 420, "height": 860}); q = await c2.new_page()
                await q.goto(link); await q.wait_for_selector("#invito-chi:not(:empty)"); chiave = (await q.text_content("#totp-chiave")).replace(" ", ""); await q.screenshot(path=str(FUORI / "z_password.png"))
                await q.fill("#invito [name=password]", "una-frase-di-prova"); await q.click("#invito .pri"); await q.screenshot(path=str(FUORI / "z_codice.png")); await q.fill("#invito [name=codice]", ar.codice_totp(chiave, ar.adesso() // 30)); await q.click("#invito .pri")
                await q.wait_for_selector("#entra:not([hidden])"); await q.fill("#entra [name=email]", "nuovo@clin.test"); await q.fill("#entra [name=password]", "una-frase-di-prova"); await q.click("#entra .pri")
                await q.wait_for_selector("#riga-codice:not([hidden])"); await q.fill("#entra [name=codice]", ar.codice_totp(chiave, ar.adesso() // 30 + 1)); await q.click("#entra .pri")
                await q.wait_for_selector("#voci a"); assert "Santa Chiara" in await q.inner_text("#dove")
                # una misura alla volta: l'amministratore lascia solo «Documenti protetti», il gestore vede solo quella
                await pg.goto(f"http://localhost:{PORTA}/"); await pg.goto(f"http://localhost:{PORTA}/#utenti"); await pg.fill("#vista .ricerca input", "nuovo@clin.test"); await pg.click("#vista button:has-text('Modifica')")
                for m in ("sistemi", "qualita", "utilizzo"): await pg.set_checked(f"dialog input[value={m}]", False)
                await pg.set_checked("dialog input[value=documenti]", True); assert await pg.evaluate("document.querySelector('dialog input[value=utilizzo]').indeterminate")
                await pg.screenshot(path=str(FUORI / "z_misure.png")); await pg.click("dialog .pri"); await pg.wait_for_selector("dialog", state="hidden")
                await q.set_viewport_size({"width": 1360, "height": 900})
                for v in ("panoramica", "utilizzo", "esplora", "reparti", "strutture", "avvisi"):
                    await q.goto(f"http://localhost:{PORTA}/"); await q.goto(f"http://localhost:{PORTA}/#{v}"); await q.wait_for_timeout(700); await q.screenshot(path=str(FUORI / f"z_solo_{v}.png"), full_page=True)
                    testo = await q.inner_text("#vista"); assert "Dati non concessi" not in testo, (v, testo)
                    if v == "panoramica": assert "Documenti protetti" in testo and "Account attivi" not in testo, testo
                assert await q.evaluate("fetch('/api/dati?misure=azioni&per=&da=2026-01-01&a=2026-12-31').then((r) => r.status)") == 403
            else:
                await pg.set_viewport_size({"width": 390, "height": 844})
                for v in voci:
                    await pg.goto(f"http://localhost:{PORTA}/#{v}"); await pg.wait_for_timeout(500)
                    largo = await pg.evaluate("document.documentElement.scrollWidth"); assert largo <= 390, (v, largo)
                await pg.goto(f"http://localhost:{PORTA}/#panoramica"); await pg.wait_for_timeout(600)
                await pg.emulate_media(color_scheme="dark"); await pg.screenshot(path=str(FUORI / f"{chi}_telefono.png"), full_page=True)
        print("errori:", errori); assert not errori
asyncio.run(main())
