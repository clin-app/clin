"""
Cartella clinica web inventata e verosimile (urosepsi in nove giorni di ricovero), per provare o mostrare la barra laterale:
esami, diario, parametri, terapia, radiologia e consulenze stanno ognuno in una pagina diversa.

    python3 tools/cartella_demo.py [porta]        poi aprire http://localhost:8200
"""
import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tests"))
import cartella_web as w  # noqa: E402


def g(n):
    return f"{n:02}/05/2026"


ESAMI = [(g(3 + d), f"{nome} {valore}") for d in range(9) for nome, valore in (
    ("Emoglobina", f"{11.2 + d / 10:.1f} g/dL"), ("Creatinina", f"{1.9 - d * 0.1:.1f} mg/dL"), ("Sodio", f"{136 + d % 3} mmol/L"),
    ("Potassio", f"{4.1 + d % 3 / 10:.1f} mmol/L"), ("PCR", f"{184 - d * 20} mg/L"), ("Piastrine", f"{210 + d} 10^3/uL"),
    ("Procalcitonina", f"{8.4 / (d + 1):.1f} ng/mL"), ("Glicemia", f"{110 + d} mg/dL"))]
DIARIO = (["Ingresso da PS per febbre a 39,2 e dolore lombare destro", "Avviata terapia antibiotica empirica dopo emocolture"]
          + ["Paziente vigile, collaborante, apiretico, obiettività invariata"] * 26
          + ["Episodio di fibrillazione atriale parossistica, risolto con amiodarone endovena", "Cardioversione farmacologica riuscita, ritmo sinusale"]
          + ["Apiretico, mobilizzato, buone condizioni generali"] * 4 + ["Condizioni stabili, dimissibile a domicilio"])
DATI = dict(
    esami=ESAMI + [(g(4), "Emocoltura positiva per Escherichia coli, sensibile a ceftriaxone")],
    diario=[(g(3 + i // 4), t) for i, t in enumerate(DIARIO)],
    parametri=[(g(3 + i // 6), f"{39.2 - min(i, 12) * 0.2:.1f}") for i in range(54)],
    terapia=[("In corso", "Ceftriaxone 2 g endovena ogni 24 ore, dal 04/05/2026 al 11/05/2026"), ("In corso", "Apixaban 5 mg ogni 12 ore"),
             ("In corso", "Bisoprololo 2,5 mg una volta al giorno"), ("Sospeso", "Metformina 1000 mg, sospesa per insufficienza renale acuta")]
            + [("In corso", "Paracetamolo 1000 mg al bisogno")] * 8 + [("Alla dimissione", "Cefixima 400 mg una volta al giorno per 5 giorni")],
    radiologia=[(g(5), "Ecografia addome: idronefrosi destra di primo grado, calcolo ureterale di 6 mm")] + [(g(6), "Radiografia torace: nessun addensamento")] * 9
               + [(g(7), "TC addome: calcolo ureterale distale destro di 6 mm, rene destro edematoso"), (g(10), "Ecografia di controllo: idronefrosi risolta")],
    anamnesi=[("Nota", "Diabete mellito tipo 2"), ("Nota", "Allergia ad amoxicillina, rash"), ("Nota", "Ex fumatore"), ("Nota", "Appendicectomia 1988"),
              ("Nota", "Padre con infarto a 61 anni")],
    consulenze=[(g(5), "Urologia: posizionato stent ureterale destro, rimozione fra 30 giorni")]
               + [(g(8), "Nefrologia: insufficienza renale acuta in risoluzione, controllo creatinina a 7 giorni")] * 19
               + [(g(9), "Cardiologia: iniziare apixaban, ecocardiogramma con frazione di eiezione 55%, controllo a 3 mesi")])


def avvia(porta=0):
    w.DATI.update(DATI)
    pagine = -(-len(DATI["terapia"]) // 10)
    # la finta cartella dei test ha lunghezze fisse: qui seguono i dati
    for prima, dopo in ((", 600)", f", {len(DATI['diario'])})"), (", 300)", f", {len(DATI['parametri'])})"), ("da >= 400", f"da >= {len(DATI['esami'])}"),
                        ("di 8 <", f"di {pagine} <"), ("p < 7", f"p < {pagine - 1}")):
        assert prima in w.SPA, prima
        w.SPA = w.SPA.replace(prima, dopo)
    return w.avvia(porta)


if __name__ == "__main__":
    s = avvia(int(sys.argv[1]) if len(sys.argv) > 1 else 8200)
    print(f"Cartella inventata su http://localhost:{s.server_port}", flush=True)
    threading.Event().wait()
