"""
Quanto serve il profilo dell'ospedale? Misura su un ospedale inventato, con moduli tutti suoi.

    python3 addestramento/prova_ospedale.py          (serve addestramento/lavoro: CLINER in ONNX e il suo venv)

Nessun dato vero: nomi, codici e moduli nascono qui. Le 40 cartelle della misura finale non vengono mai viste ne'
durante la verifica ne' durante l'addestramento, e i loro pazienti non compaiono altrove. I documenti da coprire
sono scritti come li scrive un reparto: etichette abbreviate, sigle dei turni, firme col solo cognome.
"""
import json
import os
import random
import sys
import tempfile
import time
from pathlib import Path

QUI = Path(__file__).resolve().parent
LAVORO = QUI / "lavoro"
DATI = Path(tempfile.mkdtemp(prefix="clin-prova-"))
os.environ.update(CLIN_DATI=str(DATI), CLIN_MODELLO_NER=str(LAVORO / "onnx_corpora"), CLIN_ADATTA_PYTHON=str(LAVORO / "venv" / "bin" / "python"))
(DATI / "ner").symlink_to(LAVORO / "venv")
sys.path.insert(0, str(QUI.parent))
import clin_ospedale as O  # noqa: E402

COGNOMI = """Vittani Sforni Brandolesi Cattarossi Delvai Ermacora Fumagalli Gavazzeni Invernizzi Locatelli Marchesan Nardelli Orsatti
Pedrotti Quaglia Rizzardi Scaramuzza Tassinari Ubaldini Venturelli Zanardi Boscolo Casagrande Dallapiccola Facchinetti Ghirardelli
Lorenzon Menegazzo Pasqualotto Romagnoli Stefanon Trevisan Visentin Zorzi Bertagnolli Cavagna Costa Serra Villa Monti Testa Riva
Abbiati Belotti Cortinovis Donadoni Epis Frigeni Gritti Lazzarini Manenti Nembrini Oberti Pesenti Rota Salvi Tironi Valsecchi""".split()
NOMI = "Olmo Rea Ines Dario Nives Ugo Tea Elio Alda Bruno Cloe Edda Furio Gaia Ivo Lidia Mirko Nora Oreste Pia Remo Silvana Tullio Vera Wanda Zeno".split()


def persona(r):
    return r.choice(COGNOMI), r.choice(NOMI)


def cartella(r, personale):
    c, n = persona(r)
    fc, fn = persona(r)
    op = [r.choice(personale) for _ in range(5)]
    cod = f"{r.choice('KWXJ')}{r.randint(10, 99)}/{r.randint(1000, 9999)}-{r.choice('ABCDEF')}"
    cod2 = f"VLD.{r.randint(100, 999)}.{r.randint(10, 99)}"
    tel = f"3{r.randint(20, 89)} {r.randint(100, 999)} {r.randint(1000, 9999)}"
    P, C, T, S = "Persona", "Numero di cartella o codice interno", "Telefono", "Struttura"
    pezzi = [("Presidio Valdora Nord", S), " · U.O. Medicina 2\nSCHEDA DI DEGENZA mod. 14-bis\n",
             "Sig.: ", (f"{c.upper()} {n[0]}.", P), "   Nosogr.int.: ", (cod, C), "   Let.: ", f"{r.randint(1, 40)}{r.choice('AB')}\n",
             "Braccialetto: ", (cod2, C), "   Acc.: ", r.choice(["deambula", "in carrozzina", "barellato"]), "\n",
             "Rif. fam.: ", (f"{fn} {fc}", P), f" ({r.choice(['figlia', 'moglie', 'fratello'])}) c/o ", (tel, T), "\n\n",
             "DIARIO\n",
             "M ", r.choice(["apiretico, PA 130/80", "vigile, SpO2 96% in aa", "dolore NRS 3 alla costa destra"]), " // ", (op[0][0].lower(), P), "\n",
             "P ", r.choice(["eseguito prelievo, Hb 11,2", "medicazione CVC, sede pulita", "globuli rossi 3.9, K 4.1"]), " // ", (f"{op[1][0]} {op[1][1][0]}.", P), "\n",
             "N ", r.choice(["riposa, nulla da segnalare", "somministrato paracetamolo 1 g ev", "glicemia 184, insulina 6 UI"]), " // ", (op[2][0].upper(), P), "\n",
             "Cons. ", r.choice(["cardiologica", "fisiatrica", "chirurgica"]), " rich. da ", (op[3][0], P), ": ", r.choice(["segno di Murphy negativo", "EF 55%", "utile FKT"]), "\n",
             "Prossimo ctrl ", (c, P), " tra 7 gg. Visto ", (f"{op[4][1]} {op[4][0]}", P), "\n"]
    testo, dati = "", []
    for p in pezzi:
        v, tipo = p if isinstance(p, tuple) else (p, None)
        if tipo:
            dati.append([len(testo), len(testo) + len(v), tipo])
        testo += v
    return {"nome": f"{cod2}.txt", "testo": testo, "dati": dati, "verificato": False}


def main():
    r = random.Random(11)
    personale = sorted({persona(r) for _ in range(220)})
    prova = [cartella(r, personale) for _ in range(40)]
    esempi = [{**cartella(r, personale), "verificato": True} for _ in range(O.MAX_ESEMPI)]
    righe = {}

    def riga(nome):
        m = O.misura(prova)
        righe[nome] = m
        print(f"{nome:34} coperti {m['coperti']}/{m['dati']} ({100 * m['coperti'] / m['dati']:.1f}%)  pulite {m['pulite']}/{m['cartelle']}  di troppo {m['inutili']}", flush=True)

    print(esempi[0]["testo"])
    riga("Clin appena installato")
    O.aggiungi_persone([[c, n, "Infermiere"] for c, n in personale])
    O.aggiungi_sede("Presidio Valdora Nord")
    riga("+ personale e sede")
    O.salva_esempi(esempi)
    t, ultimo = time.time(), [""]

    def avanza(fase, quota):
        if fase != ultimo[0]:
            ultimo[0] = fase
            print(f"  {time.time() - t:5.0f}s {fase}", flush=True)
    esito = O.adatta(avanza)
    print(json.dumps(esito, ensure_ascii=False), f"{(time.time() - t) / 60:.1f} minuti")
    riga("+ moduli e CLINER adattato")
    O.usa_modello(False)
    riga("  (solo personale e moduli)")
    O.usa_modello(True)
    f = O.esporta(DATI / "prova.clin", "password di prova")
    print("file per gli altri computer:", round(f.stat().st_size / 1e6, 1), "MB; campi imparati:", O.leggi()["campi"])
    # senza elenco del personale: quanto ha capito da solo il modello?
    O.scrivi(persone=[])
    riga("  (senza elenco del personale)")
    O._riavvia_modello()


if __name__ == "__main__":
    main()
