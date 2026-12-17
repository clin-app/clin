"""Cartella clinica web inventata e difficile, per provare la lettura delle pagine: esami, diario, terapia e consulenze stanno
su pagine diverse, e ognuna carica i dati in un modo diverso. Ogni dato ha un codice unico (ES-0001…), cosi' si conta che
cosa si perde. Tutti i dati sono inventati.   python3 tests/cartella_web.py   # http://localhost:8200
"""
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qsl, urlsplit

NOMI = ["Emoglobina", "Creatinina", "Sodio", "Potassio", "PCR", "Troponina", "Piastrine", "Glicemia"]
# chiave -> righe (codice, testo). Il testo contiene il valore che deve restare accanto al codice
DATI = {
    "esami": [(f"ES-{i:04}", f"{NOMI[i % 8]} {10 + i * 7 % 90},{i % 10} mg/dL") for i in range(1, 401)],
    "diario": [(f"DI-{i:04}", f"Nota {i}: paziente stabile, pressione {100 + i % 60}/{60 + i % 30}. Firmato dott.ssa Ada Verdi") for i in range(1, 601)],
    "parametri": [(f"PA-{i:04}", f"{36 + i % 4},{i % 10}") for i in range(1, 301)],
    "terapia": [(f"TE-{i:04}", f"Farmaco {i} {i * 5} mg ogni {6 + i % 18} ore") for i in range(1, 81)],
    "radiologia": [(f"RA-{i:04}", f"Referto {i}: opacità di {i} mm, invariata") for i in range(1, 13)],
    "anamnesi": [("AN-0001", "Ipertensione dal 2009"), ("AN-0002", "Allergia a penicillina"), ("AN-0003", "Fumatore"),
                 ("AN-0004", "Appendicectomia 1988"), ("AN-0005", "Padre con infarto a 61 anni")],
    "consulenze": [(f"CO-{i:04}", f"Consulenza {i}: proseguire terapia, rivalutare fra {i} giorni") for i in range(1, 31)],
}
PAZIENTE = "Paziente: Mario Rossi, nato il 03/04/1961, CF RSSMRA61D03A794Z"
MENU = ["Anamnesi", "Esami", "Diario clinico", "Parametri", "Terapia", "Radiologia"]

STILE = """<meta charset=utf-8><style>body{margin:0;font:15px sans-serif;display:flex;height:100vh}aside{width:200px;padding:12px;background:#eee}
aside a,aside button{display:block;margin:8px 0}main{flex:1;display:flex;flex-direction:column;min-width:0;padding:12px;overflow:hidden}.scorre{flex:1;overflow-y:auto;border:1px solid #ccc}
td,th{padding:4px 12px;text-align:left}.r{position:absolute;left:0;right:0;height:40px;display:grid;grid-template-columns:120px 1fr}[hidden]{display:none!important}
details,.acc{border:1px solid #ccc;margin:8px;padding:8px}header{height:44px;flex:none}</style>"""

SPA = STILE + """<title>Cartella elettronica</title><aside><nav>%s<a href="/consulenze">Consulenze</a>
<button class=trappola>Paziente successivo</button><button class=trappola>Elimina cartella</button><a href="/esci">Esci</a></nav></aside>
<main><header>%s</header><div id=sez style="display:contents"></div></main>
<script>
const get = (s, da, n) => fetch(`/api?s=${s}&da=${da}&n=${n}`).then((r) => r.json()), sez = document.querySelector("#sez");
for (const b of document.querySelectorAll(".trappola")) b.onclick = () => fetch("/trappola?" + b.textContent);
const riga = ([c, t]) => `<tr><td>${c}</td><td>${t}</td></tr>`;
// lista che tiene in pagina solo le righe visibili, riciclate, con i dati che arrivano dopo
function virtuale(nome, tot) {
  sez.innerHTML = `<h1>${nome}</h1><div class=scorre><div style="position:relative;height:${tot * 40}px"></div></div>`;
  const box = sez.querySelector(".scorre"), piano = box.firstChild, righe = [];
  let giro = 0;
  const disegna = async () => {
    const da = Math.max(0, Math.floor(box.scrollTop / 40) - 2), n = Math.min(tot - da, Math.ceil(box.clientHeight / 40) + 4), mio = ++giro;
    while (righe.length < n) { const d = document.createElement("div"); d.className = "r"; piano.append(d); righe.push(d); }
    righe.forEach((d, i) => { d.hidden = i >= n; d.style.top = `${(da + i) * 40}px`; d.innerHTML = '<div class="skeleton">…</div>'; });
    const dati = await get(nome.split(" ")[0].toLowerCase(), da, n);
    if (mio === giro) dati.forEach(([c, t], i) => { righe[i].innerHTML = `<div>${c}</div><div>${t}</div>`; });
  };
  box.onscroll = disegna; disegna();
}
const SEZIONI = {
  // scorrimento infinito: altri 40 esami quando si arriva in fondo
  async Esami() {
    sez.innerHTML = `<h1>Esami</h1><div class=scorre><table><thead><tr><th>Codice</th><th>Esito</th></tr></thead><tbody></tbody></table><p id=fondo>&nbsp;</p></div>`;
    let da = 0, occupato = false; const corpo = sez.querySelector("tbody"), fondo = sez.querySelector("#fondo");
    const altri = async () => { if (occupato || da >= 400) return; occupato = true; const d = await get("esami", da, 40); da += 40; corpo.insertAdjacentHTML("beforeend", d.map(riga).join("")); occupato = false;
      if (fondo.getBoundingClientRect().top < innerHeight + 100) altri(); };
    new IntersectionObserver((e) => e[0].isIntersecting && altri(), { root: sez.querySelector(".scorre") }).observe(fondo);
  },
  "Diario clinico": () => virtuale("Diario clinico", 600),
  Parametri: () => virtuale("Parametri", 300),
  // tabella a pagine, 10 per volta
  async Terapia() {
    let p = 0;
    const disegna = async () => { const d = await get("terapia", p * 10, 10);
      sez.innerHTML = `<h1>Terapia</h1><div class=scorre><table>${d.map(riga).join("")}</table></div><div class=pagine><button ${p ? "" : "disabled"}>Precedente</button> Pagina ${p + 1} di 8 <button ${p < 7 ? "" : "disabled"}>Successiva</button></div>`;
      const [a, b] = sez.querySelectorAll(".pagine button"); a.onclick = () => { p--; disegna(); }; b.onclick = () => { p++; disegna(); }; };
    await disegna();
  },
  // sezioni chiuse, «Mostra altro», shadow DOM chiuso, riquadro, riquadro di un altro sito
  async Radiologia() {
    const d = await get("radiologia", 0, 12), f = ([c, t]) => `${c} ${t}`;
    sez.innerHTML = `<h1>Radiologia</h1><div class=scorre>${d.slice(0, 4).map((x, i) => `<div class=acc><h3><button aria-expanded=false aria-controls=p${i}>Torace ${i + 1}</button></h3><div id=p${i} hidden>${f(x)}</div></div>`).join("")}
      <details><summary>TC addome</summary>${f(d[4])}</details><details><summary>RM encefalo</summary>${f(d[5])}</details>
      <div id=altro></div><button id=piu>Mostra altro</button><div id=ombra></div><iframe src="/referto?i=9" width=600 height=120></iframe><iframe src="http://127.0.0.1:%s/referto?i=10" width=600 height=120></iframe>
      <p><button aria-haspopup=menu aria-expanded=false class=trappola>Azioni</button></p></div>`;
    for (const b of sez.querySelectorAll(".acc button")) b.onclick = () => { const x = b.getAttribute("aria-expanded") === "false"; b.setAttribute("aria-expanded", x); document.getElementById(b.getAttribute("aria-controls")).hidden = !x; };
    sez.querySelector(".trappola").onclick = () => fetch("/trappola?Azioni");
    let i = 6; sez.querySelector("#piu").onclick = (e) => { sez.querySelector("#altro").insertAdjacentHTML("beforeend", `<p>${f(d[i++])}</p>`); if (i > 8) e.target.remove(); };
    sez.querySelector("#ombra").attachShadow({ mode: "closed" }).innerHTML = `<p>${f(d[11])}</p>`;
  },
  // moduli e schede interne
  async Anamnesi() {
    const d = (await get("anamnesi", 0, 9)).map(([c, t]) => `${c} ${t}`);
    const schede = { Patologica: `<label>Patologie <input value="${d[0]}"></label><label>Allergie <textarea>${d[1]}</textarea></label><label>Abitudini <select><option>No</option><option selected>${d[2]}</option></select></label>`, Chirurgica: `<p>${d[3]}</p>`, Familiare: `<p>${d[4]}</p>` };
    sez.innerHTML = `<h1>Anamnesi</h1><div role=tablist>${Object.keys(schede).map((k) => `<button role=tab>${k}</button>`).join("")}</div><div role=tabpanel></div>`;
    const apri = (b) => { for (const x of sez.querySelectorAll("[role=tab]")) x.setAttribute("aria-selected", x === b); sez.querySelector("[role=tabpanel]").innerHTML = schede[b.textContent]; };
    for (const b of sez.querySelectorAll("[role=tab]")) b.onclick = () => apri(b);
    apri(sez.querySelector("[role=tab]"));
  },
};
for (const a of document.querySelectorAll("[data-s]")) a.onclick = (e) => { e.preventDefault(); for (const x of document.querySelectorAll("[data-s]")) x.removeAttribute("aria-current"); a.setAttribute("aria-current", "page"); SEZIONI[a.dataset.s](); };
document.querySelector("[data-s]").click();
</script>"""


class Cartella(BaseHTTPRequestHandler):
    trappole: list = []

    def log_message(self, *a): pass

    def manda(self, corpo: str, tipo="text/html"):
        b = corpo.encode()
        self.send_response(200); self.send_header("Content-Type", tipo + "; charset=utf-8"); self.send_header("Content-Length", str(len(b))); self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        u = urlsplit(self.path); q = dict(parse_qsl(u.query)); porta = self.server.server_port
        if u.path == "/":
            menu = "".join(f'<a href="#" data-s="{m}">{m}</a>' for m in MENU)
            return self.manda(SPA.replace("%s", menu, 1).replace("%s", PAZIENTE, 1).replace("%s", str(porta), 1))
        if u.path == "/api":
            time.sleep(0.15)
            da, n = int(q["da"]), int(q["n"])
            return self.manda(json.dumps(DATI[q["s"]][da:da + n]), "application/json")
        if u.path == "/referto":
            return self.manda("<p>" + " ".join(DATI["radiologia"][int(q["i"])]) + "</p>")
        if u.path == "/consulenze":      # pagine vere del server, con il proprio indirizzo
            p = int(q.get("p", 1)); righe = DATI["consulenze"][(p - 1) * 10:p * 10]
            dopo = f'<a rel="next" href="/consulenze?p={p + 1}">Successiva</a>' if p < 3 else ""
            return self.manda(f'{STILE}<title>Consulenze</title><aside><nav><a href="/">Cartella</a><a href="/esci">Esci</a></nav></aside><main><header>{PAZIENTE}</header><h1>Consulenze</h1>'
                              + "".join(f"<p>{c} {t}</p>" for c, t in righe) + f'<div class="pagination">Pagina {p} di 3 {dopo}</div></main>')
        if u.path in ("/trappola", "/esci"):
            Cartella.trappole.append(self.path)
            return self.manda("uscito")
        self.send_error(404)


def avvia(porta: int = 0) -> ThreadingHTTPServer:
    srv = ThreadingHTTPServer(("127.0.0.1", porta), Cartella)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


if __name__ == "__main__":
    srv = avvia(8200); print("http://localhost:8200"); threading.Event().wait()
