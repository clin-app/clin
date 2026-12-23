"""
Prova in Chromium della pagina con cui una persona da' l'ok (assets/approva.html), con copie inventate: testo selezionato e coperto,
doppio clic che non approva il documento dopo, tastiera, «Approva tutte», fine del lavoro, quattro lingue, computer e telefono.

    python3 tools/prova_approva.py [cartella per gli screenshot]
"""
import os, sys, tempfile, threading, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SP = Path(tempfile.mkdtemp(prefix="clin-approva-"))
FOTO = Path(sys.argv[1]) if len(sys.argv) > 1 else SP / "foto"
FOTO.mkdir(parents=True, exist_ok=True)
os.environ.update(CLIN_DATI=str(SP / "dati"), CLIN_FINESTRA="0")      # mai la coda vera
sys.path.insert(0, str(ROOT))
import fitz
from playwright.sync_api import sync_playwright
import clin, clin_approva as ca
assert Path(clin.MAP_DIR) == SP / "dati"

LETTERA = """LETTERA DI DIMISSIONE

Paziente: [PAZIENTE_1], nata il [DATA_NASCITA_1], codice PAZ-A1B2C3.
Ex calciatrice della nazionale, ricoverata per NSTEMI. Era caduta alla sagra del paese. Vive con Zorbetti Pia.

""" + "\n".join(f"Giorno {i}: apiretica, parametri stabili." for i in range(1, 60))


def prepara(quante):
    d, orig = ca.deposito(SP / "uscita"), {}
    for i in range(1, quante + 1):
        if i == 3:
            doc = fitz.open()
            for t in ("ECOCARDIOGRAMMA [PAZIENTE_1]", "Conclusioni"): doc.new_page().insert_text((60, 80), t, fontsize=13)
            doc.save(d / "c3.pdf"); orig["c3.pdf"] = "/x/Ecocardiogramma con un nome di file molto lungo che non sta nella riga.pdf"
        else:
            (d / f"c{i}.txt").write_text(LETTERA, encoding="utf-8"); orig[f"c{i}.txt"] = f"/x/Lettera {i}.docx"
    ca.segna(d, orig)


def attendi(pg, js):      # la pagina vieta eval: niente wait_for_function
    for _ in range(100):
        if pg.evaluate(js): return
        pg.wait_for_timeout(100)
    raise TimeoutError(js)


uscite = lambda: sorted(f.name for f in (SP / "uscita").rglob("*") if f.is_file())
prepara(5)
threading.Thread(target=ca.servi, kwargs={"browser": False, "inattivita": 60}, daemon=True).start()
while not (url := ca._leggi(ca.radice() / ca.FINESTRA, {}).get("url")): time.sleep(0.05)

with sync_playwright() as p:
    b = p.chromium.launch(channel="chromium")

    def apri(lingua="it-IT", w=1280, h=820, scuro=False):
        pg = b.new_context(locale=lingua, viewport={"width": w, "height": h}, color_scheme="dark" if scuro else "light").new_page()
        pg.errori = []; pg.on("pageerror", lambda e: pg.errori.append(str(e)))
        pg.on("console", lambda m: pg.errori.append(m.text) if m.type == "error" and "404" not in m.text else None)      # 404: l'icona della scheda
        pg.goto(url); pg.wait_for_selector("#foglio pre"); return pg

    # quattro lingue, computer e telefono: niente testo italiano rimasto, niente che esce dallo schermo
    ita = apri(); fisse = "[...document.querySelectorAll('[data-t], #spiega, #manca-s, #indizi small, #tutte, #conta')].map((e) => e.textContent.trim())"
    italiano = ita.evaluate(fisse)
    for l in ("en-US", "fr-FR", "de-DE"):
        for w, h in ((1280, 820), (390, 780)):
            pg = apri(l, w, h); pg.wait_for_timeout(250)
            rimaste = [x for x, y in zip(italiano, pg.evaluate(fisse)) if x == y and len(x) > 1]
            assert not rimaste, (l, rimaste)
            assert pg.evaluate("document.documentElement.scrollWidth") <= w and not pg.errori, pg.errori
            pg.screenshot(path=str(FOTO / f"approva_{l[:2]}_{w}.png")); pg.context.close()
    ita.wait_for_timeout(300); assert ita.evaluate("document.fonts.check('14px \\'Clin Sans\\'') && [...document.fonts].some((f) => f.status === 'loaded')"), "carattere di Clin"
    assert "PAZ-A1B2C3" in ita.locator("mark:not(.ind)").all_inner_texts()

    # una frase dell'elenco porta al suo punto nel testo
    ita.evaluate("document.querySelector('#foglio').scrollTop = 9999"); ita.locator("#indizi .vai").last.click()
    ita.wait_for_timeout(200); assert ita.locator("mark.qui").count() == 1 and ita.evaluate("document.querySelector('#foglio').scrollTop") < 500

    # parola selezionata a meta': si copre intera e si resta dove si stava leggendo
    ita.evaluate("""() => { const pre = document.querySelector('#foglio pre'), n = [...pre.childNodes].find((x) => x.nodeType === 3 && x.data.includes('Zorbetti')), i = n.data.indexOf('Zorbetti');
      document.querySelector('#foglio').scrollTop = 60; const r = document.createRange(); r.setStart(n, i + 2); r.setEnd(n, i + 5); getSelection().removeAllRanges(); getSelection().addRange(r); }""")
    ita.wait_for_timeout(300); ita.wait_for_selector("#sel:visible"); ita.screenshot(path=str(FOTO / "approva_selezione.png")); ita.click("#sel")
    attendi(ita, "!document.querySelector('#foglio').textContent.includes('Zorbetti')")
    assert "Vive con [DATO_1] Pia" in ita.inner_text("#foglio") and ita.evaluate("document.querySelector('#foglio').scrollTop") == 60 and uscite() == []

    # doppio clic su Ok: parte solo il documento letto
    ita.dblclick("#ok"); ita.wait_for_timeout(1200); assert uscite() == ["c1.txt"], uscite()
    assert "Approvata" in ita.inner_text("#esito") and ita.inner_text("#nome") == "Lettera 2.docx"
    ita.keyboard.press("Control+Enter"); ita.wait_for_selector("#foglio img"); ita.wait_for_timeout(1000); assert uscite() == ["c1.txt", "c2.txt"]
    ita.screenshot(path=str(FOTO / "approva_pdf.png")); assert ita.locator("#foglio img").count() == 2
    ita.click("#no"); attendi(ita, "document.querySelector('#nome').textContent === 'Lettera 4.docx'"); ita.wait_for_timeout(900)
    assert "trattenuta" in ita.inner_text("#lista") and uscite() == ["c1.txt", "c2.txt"]

    # «Approva tutte» chiede conferma, e se si va altrove la richiesta decade
    ita.click("#tutte"); assert "senza leggerle" in ita.inner_text("#tutte"); ita.focus("#parola"); assert "senza leggerle" not in ita.inner_text("#tutte")
    ita.click("#tutte"); ita.click("#tutte"); ita.wait_for_selector("#vuoto:visible"); assert "Tutto controllato" in ita.inner_text("#vuoto")
    assert uscite() == ["c1.txt", "c2.txt", "c4.txt", "c5.txt"], uscite()
    ita.screenshot(path=str(FOTO / "approva_fine.png")); assert not ita.errori, ita.errori

    # un documento solo: niente elenco, tutto lo spazio al testo
    (ca.radice() / ca.voci()[0]["id"]).unlink(); prepara(1)
    uno = apri(scuro=True); uno.wait_for_timeout(300); assert uno.is_hidden("aside") and uno.is_hidden("#tutte"); uno.screenshot(path=str(FOTO / "approva_uno.png"))
    uno.click("#ok"); uno.wait_for_selector("#vuoto:visible"); assert "ora l’IA può leggerla" in uno.inner_text("#vuoto"); assert not uno.errori, uno.errori
    b.close()
print("OK, schermate in", FOTO)
