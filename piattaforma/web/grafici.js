// Grafici del cruscotto: SVG e HTML senza librerie. Ogni grafico ha il valore al passaggio del mouse; la tabella con
// gli stessi numeri la aggiunge la scheda che lo contiene (app.js).
export const el = (tag, cls, ...figli) => { const e = document.createElement(tag); if (cls) e.className = cls; e.append(...figli.filter((x) => x != null)); return e; };
const NS = "http://www.w3.org/2000/svg";
const s = (tag, attr) => { const e = document.createElementNS(NS, tag); for (const k in attr) e.setAttribute(k, attr[k]); return e; };
const punta = document.querySelector("#punta");

export function suggerisci(e, titolo, righe) {
  punta.replaceChildren(el("b", "", titolo), ...righe.map(([nome, valore, colore]) => {
    const d = el("div"); if (colore) { const i = el("i"); i.style.background = colore; d.append(i); } d.append(`${nome ? nome + ": " : ""}${valore}`); return d; }));
  punta.hidden = false;
  const r = punta.getBoundingClientRect();
  punta.style.left = `${Math.max(8, Math.min(innerWidth - r.width - 8, e.clientX + 14))}px`;
  punta.style.top = `${e.clientY + 18 + r.height > innerHeight ? e.clientY - r.height - 12 : e.clientY + 18}px`;
}
export const via = () => { punta.hidden = true; };
addEventListener("scroll", via, true);

const tondo = (m) => { const p = 10 ** Math.floor(Math.log10(m || 1)); return [1, 1.2, 1.6, 2, 2.4, 3, 4, 6, 8, 10].map((k) => k * p).find((x) => x >= m) || m || 1; };
export function legenda(serie) {
  return el("ul", "legenda", ...serie.map((x) => { const i = el("i"); i.style.background = x.colore; return el("li", "", i, x.nome); }));
}

// Linee (tipo "linea") o colonne impilate (tipo "colonne"): stesse ascisse per tutte le serie
export function tempo({ etichette, serie, formato, tipo = "linea", alto = 220, minimo = 0, massimo }) {
  const box = el("div", "graf"), L = 46, B = 22, T = 8;
  const somme = etichette.map((_, i) => serie.reduce((a, x) => a + (x.valori[i] || 0), 0));
  const picco = Math.max(...(tipo === "colonne" ? somme : serie.flatMap((x) => x.valori.filter((v) => v != null))), 0);
  const M = massimo ?? tondo(picco);
  function disegna() {
    const W = box.clientWidth || 600, w = W - L - 4, h = alto - B - T, n = etichette.length;
    const x = (i) => L + (tipo === "colonne" ? (i + 0.5) * w / n : n < 2 ? w / 2 : i * w / (n - 1)), y = (v) => T + h - (v - minimo) / (M - minimo || 1) * h;
    const g = s("svg", { viewBox: `0 0 ${W} ${alto}`, height: alto, role: "img", "aria-label": serie.map((q) => q.nome).join(", ") });
    for (let k = 0; k <= 4; k++) {
      const v = minimo + (M - minimo) * k / 4, t = s("text", { x: L - 8, y: y(v) + 4, "text-anchor": "end" });
      t.textContent = formato(v, true); g.append(s("line", { class: "assi", x1: L, x2: W, y1: Math.round(y(v)), y2: Math.round(y(v)) }), t);
    }
    const passo = Math.ceil(n / Math.max(2, Math.floor(w / 74)));
    for (let i = 0; i < n; i += passo) { const t = s("text", { x: x(i), y: alto - 4, "text-anchor": "middle" }); t.textContent = etichette[i].breve; g.append(t); }
    if (tipo === "colonne") {
      const largo = Math.max(1, Math.min(24, w / n - 2));
      etichette.forEach((_, i) => { let base = 0;
        serie.forEach((q, k) => { const v = q.valori[i] || 0; if (!v) return;
          const y1 = y(base + v), y0 = y(base), ultimo = !serie.slice(k + 1).some((z) => z.valori[i]), r = ultimo ? Math.min(4, largo / 2, y0 - y1) : 0, hh = Math.max(0.5, y0 - y1 - (base ? 2 : 0)), x0 = x(i) - largo / 2;
          g.append(s("path", { fill: q.colore, d: `M${x0} ${y1 + hh}v${-(hh - r)}q0 ${-r} ${r} ${-r}h${largo - 2 * r}q${r} 0 ${r} ${r}v${hh - r}z` })); base += v; }); });
    } else for (const q of serie) {
      let d = "", prima = false;
      q.valori.forEach((v, i) => { if (v == null) { prima = false; return; } d += `${prima ? "L" : "M"}${x(i).toFixed(1)} ${y(v).toFixed(1)}`; prima = true; });
      if (serie.length === 1 && d && !q.valori.includes(null)) g.append(s("path", { d: `${d}L${x(n - 1)} ${y(minimo)}L${x(0)} ${y(minimo)}Z`, fill: q.colore, opacity: .1 }));
      g.append(s("path", { d, fill: "none", stroke: q.colore, "stroke-width": 2, "stroke-linejoin": "round", "stroke-linecap": "round", ...(q.tratto ? { "stroke-dasharray": "2 5" } : {}) }));
    }
    const mira = s("line", { class: "mira", y1: T, y2: T + h }), zona = s("rect", { x: L, y: 0, width: w, height: alto, fill: "transparent" });
    zona.addEventListener("pointermove", (e) => {
      const px = (e.clientX - g.getBoundingClientRect().left) * W / g.getBoundingClientRect().width;
      const i = Math.max(0, Math.min(n - 1, tipo === "colonne" ? Math.floor((px - L) / w * n) : Math.round((px - L) / w * (n - 1))));
      mira.setAttribute("x1", x(i)); mira.setAttribute("x2", x(i)); mira.style.opacity = 1;
      const righe = serie.map((q) => [serie.length > 1 ? q.nome : "", formato(q.valori[i]), q.colore]);
      suggerisci(e, etichette[i].lunga, tipo === "colonne" && serie.length > 1 ? [...righe.filter((_, k) => serie[k].valori[i]), ["Totale", formato(somme[i])]] : righe);
    });
    zona.addEventListener("pointerleave", () => { mira.style.opacity = 0; via(); });
    g.append(mira, zona);
    box.replaceChildren(g);
  }
  new ResizeObserver(() => disegna()).observe(box);
  return serie.length > 1 ? el("div", "", legenda(serie), box) : box;
}

export function barre(righe, formato) {
  const M = Math.max(...righe.map((r) => r.valore || 0), 0) || 1;
  return el("ul", "barre", ...righe.map((r) => {
    const i = el("i"), nome = el("span", "", r.nome); i.style.width = `${100 * (r.valore || 0) / M}%`; nome.title = r.nome;
    const li = el("li", "", nome, el("span", "pista", i), el("b", "", formato(r.valore)));
    li.addEventListener("pointermove", (e) => suggerisci(e, r.nome, [["", formato(r.valore)], ...(r.altro || [])])); li.addEventListener("pointerleave", via);
    return li;
  }));
}

export const GIORNI = ["lun", "mar", "mer", "gio", "ven", "sab", "dom"];
// testo sopra una casella colorata: chiaro sui due verdi estremi (scuri di giorno, accesi di notte)
export const scritta = (q) => (q > .6 ? "var(--carta)" : q > .4 ? "#0f1210" : "var(--ink)");
export const colore = (q) => `var(--q${q <= 0 ? 0 : Math.min(5, 1 + Math.floor(q * 4.999))})`;
export function calore(celle, formato) {      // celle: Map("giorno-ora" -> valore)
  const M = Math.max(...celle.values(), 1), box = el("div", "calore");
  GIORNI.forEach((g, d) => {
    box.append(el("span", "", g));
    for (let o = 0; o < 24; o++) {
      const v = celle.get(`${d}-${o}`) || 0, i = el("i"); i.style.background = colore(v ? v / M * .999 : 0);
      i.addEventListener("pointermove", (e) => suggerisci(e, `${g}, ore ${o}–${o + 1}`, [["", formato(v)]])); i.addEventListener("pointerleave", via);
      box.append(i);
    }
  });
  box.append(el("span"), ...Array.from({ length: 24 }, (_, o) => el("span", "o", o % 3 ? "" : String(o))));
  return box;
}

export function scintilla(valori) {
  const M = Math.max(...valori, 1), n = valori.length, g = s("svg", { viewBox: "0 0 84 26", width: 84, height: 26, "aria-hidden": "true" });
  g.append(s("path", { d: valori.map((v, i) => `${i ? "L" : "M"}${(i * 82 / (n - 1 || 1) + 1).toFixed(1)} ${(24 - v / M * 22).toFixed(1)}`).join(""), fill: "none", stroke: "var(--s1)", "stroke-width": 2, "stroke-linejoin": "round", "stroke-linecap": "round" }));
  return g;
}
