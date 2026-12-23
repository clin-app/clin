"""
Prova in Chromium dei tipi di documento insegnati, con l'app web vera (web/dist) e la piattaforma su questo computer:
chi amministra la struttura carica due verbali inventati, corregge e salva; un medico qualunque non puo' insegnare, ma riceve
il modello con la licenza e nel terzo verbale i dati di quei campi spariscono. Nel servizio non finisce nessun valore.

    python3 tools/prova_insegna.py CARTELLA       (dopo web/build.py)
"""
import asyncio, functools, http.server, json, os, shutil, sys, tempfile, threading
from pathlib import Path
from playwright.async_api import async_playwright

RADICE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RADICE / "piattaforma"))
import archivio as ar, licenze, server

FUORI, PORTA, APP, TMP = Path(sys.argv[1]), 8798, 8797, Path(tempfile.mkdtemp())
http.server.ThreadingHTTPServer.request_queue_size = 64      # con 5, il valore di Python, a computer carico un file della pagina viene rifiutato
FUORI.mkdir(parents=True, exist_ok=True)
SERVIZIO, PASSWORD = f"http://localhost:{PORTA}", "una prova lunga e inventata"
os.environ.update(CLIN_ARCHIVIO=str(TMP / "prova.db"), CLIN_INDIRIZZO=SERVIZIO)
ar.prepara(server.ARCHIVIO())
with server.archivio() as db:
    db.execute("INSERT INTO strutture(nome,tipo,piano,stato,posti,canone,scadenza,limite_giorno,creata) VALUES('Ospedale di Prova','ospedale','Ospedale','attiva',20,0,'2099-01-01',10,0)")
    for email, ruolo, permessi in (("capo@clin.test", "gestore", ["ottimizzazione", "abbonamento"]), ("medico@clin.test", "utente", [])):
        i = ar.crea_utente(db, email, email.split("@")[0].title(), ruolo, 1, None, permessi)
        db.execute("UPDATE utenti SET password=?, stato='attivo' WHERE id=?", (ar.cifra(PASSWORD), i))
    chiave = licenze.pubblica(db)
threading.Thread(target=server.avvia, args=(PORTA, "127.0.0.1"), daemon=True).start()

# verbali inventati, con un'intestazione fissa e i dati in posizioni diverse; il terzo serve per la prova
VERBALE = ["AZIENDA OSPEDALIERA DI PROVA", "U.O.C. Pronto Soccorso e Medicina d'Urgenza", "VERBALE DI PRONTO SOCCORSO", "", "Assistito",
           "{nome}   Nato il {nascita}", "Accesso n. {accesso}", "Rif. int.: {rif}", "", "Accompagnatore", "{accomp}", "", "Anamnesi", "{anamnesi}", "", "Medico di turno", "{medico}"]
CASI = [dict(nome="QUARTARARO ELVIRA", nascita="03/04/1951", accesso="2026/88412", rif="PZ-77120", anamnesi="Dolore toracico da due ore.", medico="Tancredi Ugo", accomp="Giuffrida Santo"),
        dict(nome="BRAMBILLA OTTAVIO", nascita="21/11/1949", accesso="2026/90001", rif="PZ-80233", anamnesi="Caduta accidentale, trauma al polso.", medico="Lorusso Ida", accomp="Melchiorre Dina"),
        dict(nome="ZANFAGNINI ROSALBA", nascita="09/09/1960", accesso="2026/91234", rif="PZ-90111", anamnesi="Dispnea ingravescente.", medico="Pellegatti Nives", accomp="Scuderi Amalio")]


def pdf(i):
    import pymupdf
    doc = pymupdf.open(); pg = doc.new_page()
    for n, riga in enumerate(VERBALE):
        pg.insert_text((56, 70 + 18 * n), riga.format(**CASI[i]), fontsize=11)
    f = TMP / f"verbale_{i + 1}.pdf"; doc.save(f); return f


def app_web():
    shutil.copytree(RADICE / "web/dist", TMP / "app")
    (TMP / "app/accesso.json").write_text(json.dumps({"servizio": SERVIZIO, "chiave": chiave}))
    f = TMP / "app/accedi.html"; f.write_text(f.read_text().replace("connect-src 'self'", f"connect-src 'self' {SERVIZIO}", 1))
    muto = type("Muto", (http.server.SimpleHTTPRequestHandler,), {"log_message": lambda *a: None})
    http.server.ThreadingHTTPServer(("127.0.0.1", APP), functools.partial(muto, directory=str(TMP / "app"))).serve_forever()


SELEZIONA = """(parola) => { const pre = document.getElementById('in-testo'), w = document.createTreeWalker(pre, NodeFilter.SHOW_TEXT);
  for (let n; (n = w.nextNode());) { const i = n.data.indexOf(parola); if (i >= 0) { const r = document.createRange(); r.setStart(n, i); r.setEnd(n, i + parola.length);
    getSelection().removeAllRanges(); getSelection().addRange(r); return true; } } return false; }"""


async def main():
    threading.Thread(target=app_web, daemon=True).start()
    file = [pdf(i) for i in range(3)]
    async with async_playwright() as p:
        b = await p.chromium.launch(); errori = []
        async def pagina(**k):
            pg = await (await b.new_context(locale="it-IT", **k)).new_page()
            pg.on("console", lambda m: errori.append(m.text) if m.type == "error" and "401" not in m.text and "403" not in m.text else None); pg.on("pageerror", lambda e: errori.append(str(e)))
            return pg
        async def entra(pg, email):
            await pg.wait_for_selector("#email:visible"); await pg.fill("#email", email); await pg.fill("#password", PASSWORD); await pg.click("#vai")

        # 1. un medico qualunque non puo' insegnare
        medico = await pagina(viewport={"width": 1280, "height": 860})
        await medico.goto(f"http://localhost:{APP}/accedi.html#insegna"); await medico.click("label:has([value=password])"); await medico.click("#vai"); await entra(medico, "medico@clin.test")
        await medico.wait_for_selector("text=Riservato a chi amministra"); await medico.screenshot(path=str(FUORI / "i0_negato.png"))

        # 2. chi amministra la struttura: esempi, correzioni, controllo
        capo = await pagina(viewport={"width": 1360, "height": 900})
        await capo.goto(f"http://localhost:{APP}/accedi.html#insegna"); await capo.click("label:has([value=password])"); await capo.click("#vai"); await entra(capo, "capo@clin.test")
        await capo.wait_for_selector("#tab-insegna:not([hidden])"); await capo.fill("#in-nome", "Verbale di pronto soccorso")
        await capo.set_input_files("#in-file", [str(f) for f in file[:2]]); await capo.wait_for_selector("#in-avanti:not([disabled])", timeout=120000)
        await capo.screenshot(path=str(FUORI / "i1_esempi.png"))
        await capo.click("#in-avanti"); await capo.wait_for_selector("#in-2:not([hidden])", timeout=60000)
        trovati = await capo.locator("#in-testo mark").all_inner_texts(); print("Clin trova da solo:", trovati)
        assert CASI[0]["accomp"] not in trovati      # senza modello l'accompagnatore sfugge: e' il caso da insegnare
        for esempio in range(2):      # come farebbe una persona: segna cio' che manca, corregge il tipo sbagliato
            await capo.click(f"#in-schede button >> nth={esempio}")
            for valore, tipo in ((CASI[esempio]["rif"], "Cartella o codice"), (CASI[esempio]["accesso"], "Cartella o codice"), (CASI[esempio]["medico"], "Medico o operatore"), (CASI[esempio]["nome"], "Paziente o persona"), (CASI[esempio]["accomp"], "Paziente o persona")):
                segno = capo.locator(f"#in-testo mark:text-is('{valore}')")
                if await segno.count():
                    if await segno.get_attribute("data-tipo") == tipo: continue
                    await segno.click()
                else:
                    assert await capo.evaluate(SELEZIONA, valore), valore
                await capo.wait_for_selector("#in-menu:not([hidden])"); await capo.click(f"#in-menu button:text-is('{tipo}')")
                assert await capo.locator(f"#in-testo mark:text-is('{valore}')").get_attribute("data-tipo") == tipo, valore
                if esempio == 0 and valore == CASI[0]["rif"]: await capo.screenshot(path=str(FUORI / "i2_segnato.png"))
        assert await capo.evaluate(SELEZIONA, CASI[1]["nome"]); await capo.wait_for_selector("#in-menu:not([hidden])"); await capo.screenshot(path=str(FUORI / "i2_menu.png"))
        await capo.keyboard.press("Escape"); await capo.evaluate("getSelection().removeAllRanges()")
        await capo.click("#in-prova"); await capo.wait_for_selector("#in-3:not([hidden])")
        esito = await capo.inner_text("#in-3"); print(esito); assert "tutto coperto" in esito and "Esempio" not in esito and esito.count("Paziente o persona") == 2, esito
        await capo.screenshot(path=str(FUORI / "i3_controllo.png"))
        await capo.click("#in-salva"); await capo.wait_for_selector("#salva:visible"); await capo.screenshot(path=str(FUORI / "i4_salva.png"))
        await capo.click("#salva"); await capo.wait_for_selector("text=Clin ha imparato"); await capo.screenshot(path=str(FUORI / "i5_salvato.png"))
        with server.archivio() as db: tutto = "".join(db.iterdump())
        for caso in CASI[:2]:
            for v in caso.values():
                for parola in v.replace("/", " ").replace(",", " ").replace(".", " ").split():
                    assert len(parola) <= 3 or parola.lower() not in tutto.lower(), parola      # nessun valore degli esempi nel servizio
        assert "Verbale di pronto soccorso" in tutto

        # 3. il medico riceve il modello con la licenza: nel terzo verbale quei dati spariscono
        await medico.evaluate("localStorage.removeItem('clin.conto')"); await medico.goto(f"http://localhost:{APP}/accedi.html"); await entra(medico, "medico@clin.test")
        await medico.wait_for_selector("#input", timeout=60000); await medico.wait_for_selector("#run:not([disabled])", timeout=120000)
        assert len(await medico.evaluate("clinAccesso.modelli()")) == 1
        await medico.set_input_files("#file", str(file[2])); await medico.click("#run"); await medico.wait_for_selector("#out:not([hidden])", timeout=120000)
        fuori = await medico.inner_text("#result"); print(fuori)
        for v in ("ZANFAGNINI", "PZ-90111", "2026/91234", "Pellegatti", "09/09/1960", "Scuderi"): assert v not in fuori, v
        assert "Dispnea ingravescente" in fuori
        await medico.screenshot(path=str(FUORI / "i6_medico.png"))

        # 4. nel cruscotto, alla voce Ottimizzazione: il tipo insegnato, da togliere; sul telefono la schermata in cui si segna
        cr = await pagina(viewport={"width": 1360, "height": 900})
        await cr.goto(SERVIZIO); await cr.fill("#entra [name=email]", "capo@clin.test"); await cr.fill("#entra [name=password]", PASSWORD); await cr.click("#entra .pri")
        await cr.wait_for_selector("#voci a"); await cr.goto(f"{SERVIZIO}/#profili"); await cr.wait_for_selector("text=Verbale di pronto soccorso"); await cr.screenshot(path=str(FUORI / "i7_cruscotto.png"), full_page=True)
        tel = await pagina(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
        await tel.goto(f"http://localhost:{APP}/accedi.html#insegna"); await tel.click("label:has([value=password])"); await tel.click("#vai"); await entra(tel, "capo@clin.test")
        await tel.wait_for_selector("#tab-insegna:not([hidden])"); await tel.fill("#in-nome", "Verbale"); await tel.set_input_files("#in-file", str(file[0]))
        await tel.wait_for_selector("#in-avanti:not([disabled])", timeout=120000); await tel.click("#in-avanti"); await tel.wait_for_selector("#in-2:not([hidden])", timeout=60000)
        assert await tel.evaluate("document.documentElement.scrollWidth") <= 390
        await tel.screenshot(path=str(FUORI / "i8_telefono.png"), full_page=True)
        print("errori:", errori); assert not errori, errori
        await b.close()


asyncio.run(main())
