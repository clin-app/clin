// Cruscotto di Clin. Chi vede che cosa lo decide il server (archivio.py): qui si nasconde soltanto cio' che sarebbe negato.
import { GIORNI, barre, calore, colore, el, scintilla, scritta, tempo } from "./grafici.js";

const $ = (s) => document.querySelector(s);
// icone a tratto, 24 x 24
const DISEGNI = {
  panoramica: '<rect x="4" y="4" width="6.5" height="6.5" rx="1.6"/><rect x="13.5" y="4" width="6.5" height="6.5" rx="1.6"/><rect x="4" y="13.5" width="6.5" height="6.5" rx="1.6"/><rect x="13.5" y="13.5" width="6.5" height="6.5" rx="1.6"/>',
  avvisi: '<path d="M6 10a6 6 0 0 1 12 0c0 5 2 6.5 2 6.5H4S6 15 6 10z"/><path d="M10 19.5a2.2 2.2 0 0 0 4 0"/>', grafico: '<path d="M4 20h16"/><rect x="5.5" y="11" width="3.4" height="6" rx="1"/><rect x="10.8" y="5" width="3.4" height="12" rx="1"/><rect x="16.1" y="8.5" width="3.4" height="8.5" rx="1"/>',
  scintille: '<path d="M10 5l1.6 4.4L16 11l-4.4 1.6L10 17l-1.6-4.4L4 11l4.4-1.6z"/><path d="M18 4v4M16 6h4M18.5 16v3M17 17.5h3"/>', scudo: '<path d="M12 3.5l7 2.6v5.2c0 4.3-2.9 7.6-7 9.2-4.1-1.6-7-4.9-7-9.2V6.1z"/><path d="M9 12l2.1 2.1 4-4.2"/>',
  persone: '<circle cx="9" cy="8.5" r="3.2"/><path d="M3.5 19c.5-3.4 2.6-5.2 5.5-5.2s5 1.8 5.5 5.2z"/><path d="M15.5 5.6a3.1 3.1 0 0 1 0 5.8M17 14.2c2 .6 3.2 2.2 3.5 4.8"/>', reparti: '<circle cx="12" cy="5.5" r="2.3"/><circle cx="5.5" cy="18" r="2.3"/><circle cx="18.5" cy="18" r="2.3"/><path d="M12 7.8v4.2M5.5 15.7V12h13v3.7"/>',
  cerca: '<circle cx="11" cy="11" r="6.5"/><path d="M16 16l4 4"/>', filtri: '<path d="M4 7h9m5 0h2M4 17h2m5 0h9"/><circle cx="15.5" cy="7" r="2.5"/><circle cx="8.5" cy="17" r="2.5"/>', edificio: '<path d="M5 20V6a1.5 1.5 0 0 1 1.5-1.5h7A1.5 1.5 0 0 1 15 6v14M15 10h2.5A1.5 1.5 0 0 1 19 11.5V20M3 20h18"/><path d="M8.5 8.5h3M8.5 12h3M8.5 15.5h3"/>',
  registro: '<circle cx="12" cy="12" r="8"/><path d="M12 7.5V12l3 2"/>', servizio: '<rect x="4" y="4.5" width="16" height="6.5" rx="2"/><rect x="4" y="13" width="16" height="6.5" rx="2"/><path d="M7.5 7.8h.01M7.5 16.3h.01"/>', documento: '<path d="M14 3.5H7.5A1.5 1.5 0 0 0 6 5v14a1.5 1.5 0 0 0 1.5 1.5h9A1.5 1.5 0 0 0 18 19V7.5z"/><path d="M14 3.5v4h4M9 12h6M9 15.5h4"/>',
  penna: '<path d="M5 19l1-4L15.5 5.5a1.8 1.8 0 0 1 2.6 0l.4.4a1.8 1.8 0 0 1 0 2.6L9 18z"/><path d="M13.5 7.5l3 3"/>', orologio: '<circle cx="12" cy="13" r="7"/><path d="M12 9.5V13l2 1.5M9.5 3.5h5"/>', allarme: '<circle cx="12" cy="12" r="8"/><path d="M12 8v4.5M12 15.8h.01"/>', euro: '<circle cx="12" cy="12" r="8"/><path d="M15 9.2a3.7 3.7 0 1 0 0 5.6M7.8 11h4.5M7.8 13.2h4.5"/>',
  mira: '<circle cx="12" cy="12" r="8"/><circle cx="12" cy="12" r="3.6"/><path d="M12 2.5v3M12 18.5v3M2.5 12h3M18.5 12h3"/>', spunta: '<path d="M5.5 12.5l4 4 9-9"/>', fatto: '<circle cx="12" cy="12" r="8"/><path d="M8.5 12.2l2.5 2.4 4.5-4.8"/>', asterisco: '<path d="M12 4v16M5 8l14 8M19 8L5 16"/>', sinistra: '<path d="M14 7l-5 5 5 5"/>', destra: '<path d="M10 7l5 5-5 5"/>', aiuto: '<circle cx="12" cy="12" r="8"/><path d="M9.8 9.7a2.3 2.3 0 1 1 3 2.2c-.6.3-.8.7-.8 1.4M12 16h.01"/>', esci: '<path d="M14 5H7a1.5 1.5 0 0 0-1.5 1.5v11A1.5 1.5 0 0 0 7 19h7M10.5 12H20M17 8.5l3.5 3.5-3.5 3.5"/>', tabella: '<rect x="4" y="5" width="16" height="14" rx="2"/><path d="M4 10h16M10 10v9"/>', scarica: '<path d="M12 4.5v10M8 11l4 4 4-4M5 19.5h14"/>', piu: '<path d="M12 5.5v13M5.5 12h13"/>', collegamento: '<path d="M10 14a3.6 3.6 0 0 0 5.2 0l3-3A3.7 3.7 0 0 0 13 5.8l-1 1M14 10a3.6 3.6 0 0 0-5.2 0l-3 3A3.7 3.7 0 0 0 11 18.2l1-1"/>',
};
function icona(nome) { const x = document.createElement("template"); x.innerHTML = `<svg class="i" viewBox="0 0 24 24" aria-hidden="true">${DISEGNI[nome]}</svg>`; return x.content.firstChild; }
const tondo = (nome) => el("span", "tondo", icona(nome));
for (const x of document.querySelectorAll("[data-icona]")) x.append(icona(x.dataset.icona));
const iniziali = (nome) => nome.split(/[\s.-]+/).filter(Boolean).slice(0, 2).map((p) => p[0].toUpperCase()).join("");
let io = null, permesso = new Set(), filtri = {}, periodo = "30", elenchi = { strutture: [], reparti: [], avvisi: [] }, giro = 0, ricerca = "";

async function chiama(percorso, corpo) {
  const r = await fetch(percorso, corpo === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(corpo) });
  const d = await r.json().catch(() => ({}));
  if (r.ok) return d;
  if (r.status === 401 && io) { location.hash = ""; location.reload(); }
  throw new Error(d.error?.message || "Servizio non raggiungibile.");
}

// ---------------------------------------------------------------- numeri e nomi
const it = (n, d = 0) => n.toLocaleString("it-IT", { maximumFractionDigits: d, minimumFractionDigits: 0 });
const corto = (n) => (Math.abs(n) >= 1e6 ? `${it(n / 1e6, 1)} mln` : Math.abs(n) >= 1e4 ? `${it(n / 1e3, 1)} mila` : it(n, n % 1 ? 1 : 0));
const F = {
  n: (v, breve) => (v == null ? "–" : breve ? corto(v) : it(v, v % 1 ? 1 : 0)), pc: (v) => (v == null ? "–" : `${it(v, 1)}%`), s: (v) => (v == null ? "–" : `${it(v, 1)} s`),
  e: (v, breve) => (v == null ? "–" : v.toLocaleString("it-IT", { style: "currency", currency: "EUR", maximumFractionDigits: breve && v >= 10 ? 0 : 2 })),
};
// misura: nome, formato, e se crescere e' un bene (1), un male (-1) o ne' l'uno ne' l'altro (0)
const M = {
  azioni: ["Utilizzi", F.n, 1], documenti: ["Documenti protetti", F.n, 1], coperti: ["Dati personali coperti", F.n, 1], attivi: ["Account attivi", F.n, 1], scritti: ["Documenti scritti", F.n, 1],
  durata: ["Attesa media di Clin", F.s, -1], errori: ["Utilizzi non riusciti", F.pc, -1], annullati: ["Utilizzi annullati", F.pc, -1],
  aggiunti: ["Dati aggiunti a mano", F.n, -1], scoperti: ["Dati rimessi in chiaro", F.n, -1], allarmi: ["Avvisi sulle bozze", F.n, -1], precisione: ["Coperture confermate", F.pc, 1],
  chiamate: ["Richieste a Gemini", F.n, 0], gettoni_in: ["Gettoni letti", F.n, 0], gettoni_out: ["Gettoni scritti", F.n, 0], attesa: ["Attesa media", F.s, -1], attesa95: ["Attesa, 95 su 100 entro", F.s, -1], chiamate_errore: ["Richieste fallite", F.pc, -1], costo: ["Costo dell’IA", F.e, -1],
};
// icona e tinta dei riquadri
const ICONE = { attivi: ["persone", 4], documenti: ["documento", 2], coperti: ["scudo", 1], scritti: ["penna", 3], azioni: ["grafico", 1], chiamate: ["scintille", 4], attesa: ["orologio", 2], attesa95: ["orologio", 3], chiamate_errore: ["allarme", 5], precisione: ["scudo", 1], aggiunti: ["piu", 2], scoperti: ["documento", 3], allarmi: ["allarme", 5] };
const DI_QUALE = { utilizzo: ["azioni", "documenti", "coperti", "attivi", "scritti"], sistemi: ["durata", "errori", "chiamate", "gettoni_in", "gettoni_out", "attesa", "attesa95", "chiamate_errore"], qualita: ["precisione", "aggiunti", "scoperti", "annullati", "allarmi"], costi: ["costo"] };
const GEMINI = new Set(["chiamate", "gettoni_in", "gettoni_out", "attesa", "attesa95", "chiamate_errore", "costo"]);
const D = { giorno: "Giorno", settimana: "Settimana", mese: "Mese", ora: "Ora", giorno_settimana: "Giorno della settimana", struttura: "Struttura", reparto: "Reparto", funzione: "Funzione", canale: "Dove", formato: "Tipo di documento", sistema: "IA", lingua: "Lingua", versione: "Versione di Clin", modello: "Modello", esito: "Esito", utente: "Persona" };
const NOMI = {
  copertura: "Copertura per una chat", scrittura: "Scrittura di un documento", modifica: "Modifica di una bozza", ricerca: "Dati di ricerca", barra: "Barra laterale", chat: "Dentro la chat", computer: "App sul computer", web: "App web", agenti: "Agenti",
  testo: "Testo", pagina: "Pagina web", foto: "Foto", tabella: "Tabella", misto: "Più tipi", gemini_ue: "Gemini in UE (Clin)", claude: "Claude", chatgpt: "ChatGPT", gemini: "Gemini", copilot: "Copilot", mistral: "Mistral", locale: "IA sul computer", ospedale: "IA dell’ospedale", nessuno: "Nessuna IA",
  it: "Italiano", en: "Inglese", fr: "Francese", de: "Tedesco", ok: "Riuscito", errore: "Non riuscito", annullato: "Annullato", admin: "Amministratore", gestore: "Gestore", utente: "Medico",
};
const PERMESSI = { utilizzo: "Quanto e quando si usa Clin", reparti: "Confronto fra reparti", sistemi: "IA usate, tempi, errori", qualita: "Correzioni e avvisi", utenti: "Elenco degli account", gestione: "Invitare e sospendere account", abbonamento: "Piano, posti e scadenza", costi: "Costi dell’IA", esporta: "Scaricare i dati", registro: "Registro delle azioni", ottimizzazione: "Insegnare a Clin i documenti della struttura" };
// colore legato alla voce, non alla classifica: un filtro non cambia i colori
const COLORI = { gemini_ue: 1, chatgpt: 2, claude: 3, ospedale: 4, copertura: 2, scrittura: 1, modifica: 3, ricerca: 4, barra: 1, chat: 2, computer: 3, web: 4 };
const data = (g, o = { day: "numeric", month: "short" }) => new Date(`${g}T12:00`).toLocaleDateString("it-IT", o);
const quando = (t) => (t ? new Date(t * 1000).toLocaleString("it-IT", { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" }) : "mai");
const euro = (c) => F.e(c / 100, true);
const nomeDi = (d, r, i = 0) => (d === "giorno_settimana" ? GIORNI[r.chiavi[i]] : d === "ora" ? `ore ${r.chiavi[i]}` : d === "giorno" || d === "settimana" ? data(r.nomi[i]) : d === "mese" ? data(`${r.nomi[i]}-01`, { month: "short", year: "numeric" }) : NOMI[r.nomi[i]] || String(r.nomi[i] ?? "–"));

// ---------------------------------------------------------------- periodo e domande
const iso = (d) => d.toLocaleDateString("sv-SE", { timeZone: "Europe/Rome" });
function intervallo() {
  if (periodo === "altro") return { da: filtri.da, a: filtri.a };
  const d = new Date(); d.setDate(d.getDate() - (Number(periodo) - 1));
  return { da: iso(d), a: iso(new Date()) };
}
const passo = () => { const { da, a } = intervallo(), n = (new Date(a) - new Date(da)) / 864e5; return n > 400 ? "mese" : n > 100 ? "settimana" : "giorno"; };
function indirizzo(misure, per = [], altro = {}) {
  const q = new URLSearchParams({ misure: misure.join(","), per: per.join(","), ...intervallo() });
  for (const k of ["struttura", "reparto", "canale", "sistema"]) if (filtri[k] && !((k === "canale" || k === "sistema") && GEMINI.has(misure[0]))) q.set(k, filtri[k]);
  for (const k in altro) q.set(k, altro[k]);
  return q;
}
const chiedi = (misure, per, altro) => chiama(`/api/dati?${indirizzo(misure, per, altro)}`);

function ascisse(p) {      // tutte le date del periodo, anche quelle senza utilizzi
  const { da, a } = intervallo(), out = [], d = new Date(`${da}T12:00`), fine = new Date(`${a}T12:00`);
  if (p === "settimana") d.setDate(d.getDate() - (d.getDay() + 6) % 7);
  if (p === "mese") d.setDate(1);
  while (d <= fine) {
    out.push(p === "mese" ? iso(d).slice(0, 7) : iso(d));
    if (p === "mese") d.setMonth(d.getMonth() + 1); else d.setDate(d.getDate() + (p === "settimana" ? 7 : 1));
  }
  return out;
}
const etichette = (chiavi, p) => chiavi.map((k) => (p === "mese" ? { breve: data(`${k}-01`, { month: "short" }), lunga: data(`${k}-01`, { month: "long", year: "numeric" }) }
  : { breve: data(k), lunga: (p === "settimana" ? "Settimana dal " : "") + data(k, { weekday: p === "giorno" ? "short" : undefined, day: "numeric", month: "long", year: "numeric" }) }));
const VUOTO = { precisione: null, durata: null, attesa: null, attesa95: null, errori: null, annullati: null, chiamate_errore: null };

// ---------------------------------------------------------------- schede
const carta = (classe, ...f) => el("section", `carta ${classe}`, ...f);
function tabella(teste, righe, classi = []) {
  const tr = (celle, tag) => el("tr", "", ...celle.map((c, i) => { const x = el(tag, classi[i] || ""); x.append(c ?? "–"); return x; }));
  return el("div", "scorre", el("table", "", el("thead", "", tr(teste, "th")), el("tbody", "", ...righe.map((r) => tr(r, "td")))));
}
function bottone(testo, fai, cls = "b piccolo", disegno) { const b = el("button", cls, disegno ? icona(disegno) : null, testo); b.type = "button"; b.addEventListener("click", fai); return b; }
// riquadro: icona in un cerchio, nome, numero grande e una nota accanto
const riquadro = (nome, valore, nota, disegno, tinta = 1, ...altro) => carta(`c3 numero t${tinta}`, el("p", "", tondo(disegno), nome), el("div", "", el("b", "", valore), typeof nota === "string" ? el("span", "nota", nota) : nota, ...altro));
// schede con il numero di voci: [[chiave, nome, quante]]
const schede_ = (voci, scelta_, cambia) => { const d = el("div", "schede", ...voci.map(([k, nome, n]) => { const b = el("button", "", nome, el("span", "", ` (${it(n)})`)); b.type = "button"; b.setAttribute("role", "tab"); b.setAttribute("aria-selected", k === scelta_); b.addEventListener("click", () => cambia(k)); return b; })); d.setAttribute("role", "tablist"); return d; };
function cercatore(testo, valore, cambia) { const i = el("input"); i.type = "search"; i.placeholder = testo; i.setAttribute("aria-label", testo); i.value = valore; i.addEventListener("input", () => cambia(i.value)); return el("label", "ricerca", el("i", "", icona("cerca")), i); }

// scheda con grafico: la stessa domanda si puo' vedere come tabella e scaricare
async function scheda(classe, titolo, nota, misure, per, disegna, altro) {
  if (!permesso.has(misure[0])) return null;      // misura non concessa: la scheda non c'e'
  misure = misure.filter((m) => permesso.has(m));
  const corpo = el("div"), testa = el("div", "testa", el("div", "", el("h2", "", titolo), nota ? el("p", "nota", nota) : null)), c = carta(classe, testa, corpo);
  try {
    const r = await chiedi(misure, per, altro);
    if (!r.righe.length) { corpo.append(el("p", "vuoto", "Nessun utilizzo in questo periodo.")); return c; }
    const grafico = disegna(r); let tab = null;
    corpo.append(grafico);
    const b = bottone("Tabella", () => {
      tab ||= tabella([...per.map((d) => D[d]), ...misure.map((m) => M[m][0])], r.righe.map((x) => [...per.map((d, i) => nomeDi(d, x, i)), ...x.valori.map((v, i) => M[misure[i]][1](v))]), [...per.map(() => ""), ...misure.map(() => "n")]);
      const mostra = !tab.isConnected; corpo.replaceChildren(mostra ? tab : grafico); b.lastChild.data = mostra ? "Grafico" : "Tabella";
    }, "b piccolo", "tabella");
    testa.append(b);
    if (permesso.has("esporta")) { const a = el("a", "b piccolo", icona("scarica"), "CSV"); a.href = `/api/esporta?${indirizzo(misure, per, altro)}`; a.download = "clin-utilizzo.csv"; a.title = "Scarica i dati"; testa.append(a); }
  } catch (err) { corpo.append(el("p", "vuoto", err.message)); }
  return c;
}
const inTempo = (misura, prima) => (r) => {
  const p = r.per[0], chiavi = ascisse(p), v = new Map(r.righe.map((x) => [x.chiavi[0], x.valori[0]]));
  const serie = [{ nome: M[misura][0], valori: chiavi.map((k) => v.get(k) ?? (misura in VUOTO ? null : 0)), colore: "var(--s1)" }];
  if (prima && r.prima && p === "giorno") {
    const { da } = intervallo(), w = new Map(r.prima.map((x) => [x.chiavi[0], x.valori[0]])), n = chiavi.length;
    serie.push({ nome: "Periodo precedente", tratto: true, colore: "var(--s0)", valori: chiavi.map((_, i) => { const d = new Date(`${da}T12:00`); d.setDate(d.getDate() - n + i); return w.get(iso(d)) ?? 0; }) });
  }
  const pc = M[misura][1] === F.pc, minimo = pc && misura === "precisione" ? 90 : 0;
  return tempo({ etichette: etichette(chiavi, p), serie, formato: M[misura][1], minimo, massimo: minimo ? 100 : undefined });
};
const impilate = (d, misura) => (r) => {
  const p = r.per[0], chiavi = ascisse(p), gruppi = new Map();
  for (const x of r.righe) {
    const k = COLORI[x.chiavi[1]] ? x.chiavi[1] : "altre";
    if (!gruppi.has(k)) gruppi.set(k, new Map());
    gruppi.get(k).set(x.chiavi[0], (gruppi.get(k).get(x.chiavi[0]) || 0) + (x.valori[0] || 0));
  }
  const serie = [...gruppi].sort((a, b) => (COLORI[a[0]] || 9) - (COLORI[b[0]] || 9)).map(([k, v]) => ({ nome: k === "altre" ? "Altre" : NOMI[k] || k, colore: `var(--s${COLORI[k] || 0})`, valori: chiavi.map((c) => v.get(c) || 0) }));
  return tempo({ etichette: etichette(chiavi, p), serie, formato: M[misura][1], tipo: "colonne" });
};
const inBarre = (d, misura, quante = 12) => (r) => {
  const righe = r.righe.map((x) => ({ nome: nomeDi(d, x), valore: x.valori[0], altro: x.valori.slice(1).map((v, i) => [M[r.misure[i + 1]][0], M[r.misure[i + 1]][1](v)]) }));
  if (d !== "ora" && d !== "giorno_settimana" && d !== "mese") righe.sort((a, b) => (b.valore || 0) - (a.valore || 0));
  return barre(righe.slice(0, quante), M[misura][1]);
};

async function numeri(misure, conLinea = true) {      // riquadri con il confronto sul periodo precedente
  misure = misure.filter((m) => permesso.has(m));
  if (!misure.length) return [];
  const [r, t] = await Promise.all([chiedi(misure, [], { confronto: 1 }), conLinea ? chiedi(misure, [passo()]) : null]);
  const ora = r.righe[0]?.valori || [], prima = r.prima[0]?.valori || [], chiavi = ascisse(passo()), serie = new Map(t?.righe.map((x) => [x.chiavi[0], x.valori]));
  return misure.map((m, i) => {
    const [nome, f, verso] = M[m], d = prima[i] ? 100 * (ora[i] - prima[i]) / prima[i] : null;
    const diff = d == null || ora[i] == null ? el("span", "nota", "nessun confronto") : el("span", `nota ${!verso || Math.abs(d) < 1 ? "" : d * verso > 0 ? "bene" : "male"}`, `${d >= 0 ? "▲" : "▼"} ${it(Math.abs(d), Math.abs(d) < 10 ? 1 : 0)}%`);
    diff.title = `Periodo precedente: ${f(prima[i])}`;
    return riquadro(nome, f(ora[i] ?? 0, true), diff, ...ICONE[m], t ? scintilla(chiavi.map((k) => serie.get(k)?.[i] || 0)) : null);
  });
}

// ---------------------------------------------------------------- sezioni
const tutte = () => !io.struttura;
const luogo = () => (tutte() && !filtri.struttura ? "struttura" : "reparto");
const puoLuogo = () => luogo() === "struttura" || permesso.has("reparti");
async function doveSiUsa(classe) {
  const d = luogo();
  return scheda(classe, d === "struttura" ? "Dove si usa di più" : "Reparti, dal più al meno attivo", null, ["azioni", "attivi"], [d], inBarre(d, "azioni"));
}

const SEZIONI = {
  panoramica: ["Panoramica", "utilizzo", async () => {
    const gravi = elenchi.avvisi.filter((a) => a.grave).length, lievi = elenchi.avvisi.length - gravi;
    return [elenchi.avvisi.length ? carta("striscia", ...[[gravi, "grave", "da decidere"], [lievi, "lieve", "da tenere d’occhio"]].filter(([n]) => n).map(([n, c, t]) => el("span", "", el("i", `punto ${c}`), el("b", "", it(n)), t)), bottone("Apri gli avvisi", () => { location.hash = "avvisi"; }, "b piccolo", "avvisi")) : null,
      ...await numeri(["attivi", "documenti", "coperti", "scritti"]),
      ...await Promise.all([
        scheda("c8", "Andamento", "Utilizzi di Clin", ["azioni"], [passo()], inTempo("azioni", true), { confronto: 1 }),
        puoLuogo() ? doveSiUsa("c4") : scheda("c4", "Tipo di documento", null, ["azioni"], ["formato"], inBarre("formato", "azioni")),
        scheda("c8", "Quando si usa", "Giorno e ora, somma di tutto il periodo scelto", ["azioni"], ["giorno_settimana", "ora"], (r) => calore(new Map(r.righe.map((x) => [x.chiavi.join("-"), x.valori[0]])), (v) => `${it(v)} utilizzi`)),
        scheda("c4", "Come si usa", null, ["azioni"], ["funzione"], inBarre("funzione", "azioni")),
      ])];
  }],
  avvisi: ["Avvisi", "avvisi", sezioneAvvisi],
  utilizzo: ["Utilizzo", "utilizzo", async () => {
    const [righe, schede] = await Promise.all([numeri(["azioni", "attivi", "documenti", "scritti"]), Promise.all([
      scheda("c6", "Per funzione", null, ["azioni"], [passo(), "funzione"], impilate("funzione", "azioni")),
      scheda("c6", "Account attivi", "Persone diverse in ogni intervallo", ["attivi"], [passo()], inTempo("attivi")),
      scheda("c4", "Dove", null, ["azioni", "attivi"], ["canale"], inBarre("canale", "azioni")),
      scheda("c4", "Tipo di documento", null, ["azioni", "coperti"], ["formato"], inBarre("formato", "azioni")),
      scheda("c4", "Lingua dell’interfaccia", null, ["azioni", "attivi"], ["lingua"], inBarre("lingua", "azioni")),
      fedelta(),
    ])]);
    return [...righe, ...schede];
  }],
  sistemi: ["IA e tempi", "sistemi", async () => [
    ...await numeri(["chiamate", "attesa", "attesa95", "chiamate_errore"]),
    ...await Promise.all([
      permesso.has("utilizzo") && scheda("c8", "Quale IA", "Verso quale sistema va il testo pseudonimizzato", ["azioni"], [passo(), "sistema"], impilate("sistema", "azioni")),
      permesso.has("utilizzo") && scheda("c4", "Quota di ogni IA", null, ["azioni", "attivi"], ["sistema"], inBarre("sistema", "azioni")),
      scheda("c6", "Attesa di Gemini in UE", "95 risposte su 100 arrivano entro questo tempo", ["attesa95"], [passo()], inTempo("attesa95")),
      scheda("c6", "Utilizzi non riusciti", "Quota sul totale, per tipo di documento", ["errori"], ["formato"], inBarre("formato", "errori")),
      permesso.has("costi") && scheda("c6", "Costo di Gemini", "Con i prezzi scritti in Servizio", ["costo"], [passo()], inTempo("costo")),
      permesso.has("costi") && puoLuogo() && scheda("c6", "Costo, dal più alto", null, ["costo", "chiamate"], [luogo()], inBarre(luogo(), "costo")),
      scheda("", "Gettoni scritti", "Quanto testo produce Gemini", ["gettoni_out"], [passo()], inTempo("gettoni_out")),
    ].filter(Boolean))]],
  qualita: ["Qualità", "qualita", async () => [
    ...await numeri(["precisione", "aggiunti", "scoperti", "allarmi"]),
    carta("", el("p", "nota", "Le correzioni dei medici misurano Clin, non i medici. «Aggiunti a mano»: dati che Clin non aveva coperto. «Rimessi in chiaro»: coperture inutili. «Avvisi»: numeri o codici della bozza non trovati nel materiale. Non si registra mai quale fosse il dato.")),
    ...await Promise.all([
      scheda("c8", "Coperture confermate", "Quota di dati che il medico non ha dovuto correggere", ["precisione"], [passo()], inTempo("precisione")),
      scheda("c4", "Dati aggiunti a mano", "Per tipo di documento", ["aggiunti", "coperti"], ["formato"], inBarre("formato", "aggiunti")),
      scheda("c6", "Utilizzi annullati", "Il medico ha chiuso prima di finire", ["annullati"], [passo()], inTempo("annullati")),
      scheda("c6", "Dati rimessi in chiaro", "Per tipo di documento", ["scoperti"], ["formato"], inBarre("formato", "scoperti")),
    ])]],
  reparti: ["Reparti", "reparti", sezioneReparti],
  esplora: ["Esplora", "utilizzo", sezioneEsplora],
  utenti: ["Account", "utenti", sezioneUtenti],
  strutture: ["Strutture", "abbonamento", sezioneStrutture],
  profili: ["Ottimizzazione", "abbonamento", sezioneProfili],
  registro: ["Registro", "registro", async () => {
    const { registro } = await chiama("/api/registro");
    return [carta("", el("p", "nota", "Chi ha fatto che cosa nel cruscotto. Le ultime 500 azioni."), tabella(["Quando", "Chi", "Azione", "Su"], registro.map((r) => [quando(r.quando), r.chi_nome, r.azione, r.oggetto])))];
  }],
  servizio: ["Servizio", "admin", sezioneServizio],
};
// menu: gruppi, icona, frase sotto il titolo
const MENU = { Uso: ["panoramica", "avvisi", "utilizzo", "sistemi", "qualita", "reparti", "esplora"], Gestione: ["utenti", "strutture", "profili", "registro", "servizio"] };
const VOCI = { panoramica: ["panoramica", "Come si usa Clin, in sintesi"], avvisi: ["avvisi", "Ciò che aspetta una decisione"], utilizzo: ["grafico", "Quanto, quando e per che cosa"], sistemi: ["scintille", "Verso quali IA va il testo pseudonimizzato e quanto si aspetta"], qualita: ["scudo", "Quanto correggono i medici"], reparti: ["reparti", "Chi usa Clin e chi non ancora"], esplora: ["filtri", "Qualsiasi misura, divisa come serve"], utenti: ["persone", "Chi può usare Clin e chi vede questi dati"], strutture: ["edificio", "Piani, posti e scadenze"], profili: ["mira", "Clin allenato sui documenti e sul personale di ogni struttura"], registro: ["registro", "Chi ha fatto che cosa in questo cruscotto"], servizio: ["servizio", "Stato del server e impostazioni"] };
const SENZA_FILTRI = new Set(["avvisi", "reparti", "utenti", "strutture", "profili", "registro", "servizio"]);

// avvisi: elenco a gruppi a sinistra, dettaglio a destra
const TIPI = { abbonamento: ["Abbonamento", "edificio"], servizio: ["Servizio", "scintille"], reparto: ["Reparto", "reparti"] };
let guarda = { tipo: "", testo: "", quale: null };
function sezioneAvvisi() {
  const tutti = elenchi.avvisi, per = (t) => tutti.filter((a) => a.tipo === t).length, gravi = tutti.filter((a) => a.grave), corpo = el("div"), box = carta("piena");
  const apri = (a) => {
    const s = elenchi.strutture.find((x) => x.id === a.struttura), [nome, disegno] = TIPI[a.tipo];
    const fai = a.tipo === "abbonamento" && io.ruolo === "admin" && s ? ["Modifica struttura", () => finestraStruttura(s)] : a.tipo === "servizio" ? ["Apri IA e tempi", () => { location.hash = "sistemi"; }]
      : permesso.has("utenti") ? ["Vedi gli account", () => { ricerca = a.reparto ? a.titolo : s?.nome || ""; location.hash = "utenti"; }] : null;
    const bollo = el("span", `urgenza${a.grave ? " grave" : ""}`, icona("allarme"), a.grave ? "Da decidere" : "Da tenere d’occhio");
    return el("div", "dettaglio", el("header", "", tondo(disegno), el("div", "", el("h2", "", a.titolo), el("p", "nota", `${nome} · ${a.breve}`)), bollo),
      el("dl", "fatti", ...a.fatti.map(([k, v, n, q]) => { let b = null; if (q != null) { const i = el("i"); i.style.width = `${100 * q}%`; b = el("span", `barra${(q >= .95 && v !== "1 su 1") || a.tipo === "servizio" ? " piena" : ""}`, i); } return el("div", "", el("dt", "sigla", k), el("dd", "", v), b, el("span", "nota", n)); })),
      el("div", "", el("p", "sigla", "Avviso"), el("p", "", `${a.testo}.`)), el("div", "consiglio", el("p", "sigla", icona("asterisco"), "Che cosa sapere"), el("p", "", a.cosa)), fai ? el("div", "", bottone(fai[0], fai[1], "b pri")) : null);
  };
  const mostra = () => {
    const v = tutti.filter((a) => (!guarda.tipo || a.tipo === guarda.tipo) && `${a.titolo} ${a.testo}`.toLowerCase().includes(guarda.testo.toLowerCase())), qui = v.includes(guarda.quale) ? guarda.quale : v[0];
    const riga = (a) => { const b = el("button", "riga", tondo(TIPI[a.tipo][1]), el("b", "", a.titolo), el("span", "nota", a.breve), el("span", "nota", a.testo), el("p", "", el("span", "targa", TIPI[a.tipo][0]), `${a.fatti[0][0]} ${a.fatti[0][1]}`)); b.type = "button"; if (a === qui) b.setAttribute("aria-current", "true");
      b.addEventListener("click", () => { guarda.quale = a; mostra(); const d = corpo.querySelector(".dettaglio"); if (d.offsetTop > b.offsetTop + 40) d.scrollIntoView({ block: "start", behavior: "smooth" }); else corpo.querySelector("[aria-current]").focus({ preventScroll: true }); }); return b; };
    const gruppo = (nome, grave) => { const g = v.filter((a) => a.grave === grave); return g.length ? [el("p", `fascia${grave ? " grave" : ""}`, el("i", `punto ${grave ? "grave" : "lieve"}`), nome, el("em", "", it(g.length))), ...g.map(riga)] : []; };
    conto.textContent = `${it(v.length)} ${v.length === 1 ? "avviso" : "avvisi"}`;
    corpo.className = v.length ? "doppia" : ""; corpo.replaceChildren(...(v.length ? [el("div", "", ...gruppo("Da decidere", true), ...gruppo("Da tenere d’occhio", false)), apri(qui)] : [el("p", "vuoto", tutti.length ? "Nessun avviso corrisponde." : "Tutto in ordine: niente da decidere.")]));
  };
  const conto = el("p"), testa = () => schede_([["", "Tutti", tutti.length], ...Object.entries(TIPI).filter(([k]) => per(k)).map(([k, [n]]) => [k, n, per(k)])], guarda.tipo, (k) => { guarda.tipo = k; box.replaceChild(testa(), box.firstChild); mostra(); });
  box.append(testa(), el("div", "strumenti", conto, cercatore("Cerca negli avvisi", guarda.testo, (x) => { guarda.testo = x; mostra(); })), corpo); mostra();
  return [riquadro("Da decidere", it(gravi.length), gravi[0] ? gravi[0].titolo : "niente di urgente", "allarme", 5), riquadro("Da tenere d’occhio", it(tutti.length - gravi.length), "senza fretta", "avvisi", 3), riquadro("Abbonamenti", it(per("abbonamento")), "scadenze e posti", "edificio", 4), riquadro("Reparti fermi", it(per("reparto")), "nessun utilizzo da 30 giorni", "reparti", 2), box];
}

async function fedelta() {
  if (!permesso.has("attivi")) return null;
  const { coorti } = await chiama("/api/coorti"), n = Math.max(1, ...coorti.map((c) => Math.max(...Object.keys(c.valori).map(Number)) + 1));
  return carta("", el("div", "testa", el("div", "", el("h2", "", "Chi continua a usarlo"), el("p", "nota", "Account per mese del primo utilizzo, e quanti usano ancora Clin nei mesi dopo"))),
    tabella(["Primo utilizzo", "Account", ...Array.from({ length: n - 1 }, (_, i) => `+${i + 1} mesi`)], coorti.map((c) => [data(`${c.mese}-01`, { month: "long", year: "numeric" }), it(c.valori[0]),
      ...Array.from({ length: n - 1 }, (_, i) => { const v = c.valori[i + 1]; if (v == null) return ""; const q = v / c.valori[0], x = el("span", "", `${it(100 * q)}%`); x.style.background = colore(q); x.style.color = scritta(q); return x; })]), ["", "n", ...Array(n).fill("q")]));
}

async function sezioneReparti() {
  const { reparti } = await chiama("/api/reparti"), gestisce = permesso.has("gestione");
  elenchi.reparti = reparti;
  const uso = permesso.has("azioni") ? new Map((await chiama(`/api/dati?${new URLSearchParams({ misure: "azioni", per: "reparto", ...ultimi30() })}`)).righe.map((r) => [r.chiavi[0], r.valori])) : new Map();
  const righe = reparti.filter((r) => !filtri.struttura || r.struttura == filtri.struttura).map((r) => [el("div", "", r.nome, tutte() ? el("small", "", r.di) : null), it(r.account), it(r.entrati),
    r.piccolo ? el("span", "nota", "riservato") : r.account && r.attivi != null ? `${it(r.attivi)} (${it(100 * r.attivi / r.account)}%)` : "–", r.piccolo ? "" : F.n(permesso.has("azioni") ? uso.get(r.id)?.[0] || 0 : null), r.piccolo || !r.attivi || !permesso.has("azioni") ? "" : F.n((uso.get(r.id)?.[0] || 0) / r.attivi),
    ...(gestisce ? [el("div", "azioni", bottone("Rinomina", () => finestraReparto(r)))] : [])]);
  return [carta("", el("div", "testa", el("div", "", el("h2", "", "Ultimi 30 giorni"), el("p", "nota", "I reparti con meno di 5 account sono riservati: i numeri descriverebbero singole persone. Se serve a proteggerli, lo diventa anche il successivo.")), gestisce ? bottone("Nuovo reparto", () => finestraReparto({}), "b pri", "piu") : null),
    righe.length ? tabella(["Reparto", "Account", "Entrati", "Attivi", "Utilizzi", "Per persona attiva", ...(gestisce ? [""] : [])], righe, ["", "n", "n", "n", "n", "n", ""]) : el("p", "vuoto", "Nessun reparto."))];
}
const ultimi30 = () => { const d = new Date(); d.setDate(d.getDate() - 29); return { da: iso(d), a: iso(new Date()) }; };

let scelta = { misura: "azioni", per: "giorno", poi: "" };
async function sezioneEsplora() {
  const ok = (d) => (d !== "esito" || (permesso.has("errori") && permesso.has("annullati"))) && (d !== "reparto" || permesso.has("reparti")) && (d !== "utente" || io.persone) && (d !== "struttura" || tutte());
  const misure = Object.entries(DI_QUALE).filter(([p]) => permesso.has(p)).flatMap(([, m]) => m).filter((m) => permesso.has(m));
  if (!misure.includes(scelta.misura)) scelta.misura = misure[0];
  const g = GEMINI.has(scelta.misura), dims = Object.keys(D).filter((d) => ok(d) && (g ? !["funzione", "canale", "formato", "sistema", "lingua", "versione"].includes(d) : d !== "modello"));
  if (!dims.includes(scelta.per)) scelta.per = "giorno";
  if (!dims.includes(scelta.poi)) scelta.poi = "";
  const lista = (k, nome, voci) => { const s = el("select", "", ...voci.map(([v, t]) => new Option(t, v, false, v === scelta[k]))); s.addEventListener("change", () => { scelta[k] = s.value; disegna(); }); return el("label", "", nome, s); };
  const { misura, per, poi } = scelta, nel = ["giorno", "settimana", "mese"].includes(per), dim = poi && poi !== per ? [per, poi] : [per];
  const grafico = (r) => {
    if (dim.length === 1) return nel ? inTempo(misura)(r) : inBarre(per, misura, 40)(r);
    if (nel && COLORI[r.righe[0].chiavi[1]] !== undefined && !(misura in VUOTO) && misura !== "attivi") return impilate(poi, misura)(r);
    const x = [...new Map(r.righe.map((q) => [q.chiavi[1], nomeDi(poi, q, 1)]))].slice(0, 14), y = [...new Map(r.righe.map((q) => [q.chiavi[0], nomeDi(per, q, 0)]))];
    const v = new Map(r.righe.map((q) => [q.chiavi.join("|"), q.valori[0]])), max = Math.max(...v.values(), 1e-9);
    return tabella([D[per], ...x.map((q) => q[1])], y.map(([k, n]) => [n, ...x.map(([z]) => { const w = v.get(`${k}|${z}`); if (w == null) return ""; const c = el("span", "", M[misura][1](w, true)), t = w / max; c.style.background = colore(t * .999); c.style.color = scritta(t); return c; })]), ["", ...x.map(() => "q")]);
  };
  return [carta("", el("div", "strumenti", lista("misura", "Che cosa", misure.map((m) => [m, M[m][0]])), lista("per", "Diviso per", dims.map((d) => [d, D[d]])), lista("poi", "E per", [["", "Niente"], ...dims.filter((d) => d !== per).map((d) => [d, D[d]])]))),
    await scheda("", `${M[misura][0]} per ${dim.map((d) => D[d].toLowerCase()).join(" e ")}`, null, [misura], dim, grafico)];
}

// ---------------------------------------------------------------- account
async function sezioneUtenti() {
  const { utenti, persone } = await chiama("/api/utenti"), gestisce = permesso.has("gestione"), corpo = el("div");
  const ruolo = el("select", "", ...[["", "Tutti i ruoli"], ["utente", "Medici"], ["gestore", "Gestori"], ["admin", "Amministratori"]].map(([v, t]) => new Option(t, v)));
  ruolo.setAttribute("aria-label", "Ruolo"); let stato = "";
  const conto = el("p"), box = carta("piena"), cerca = ricerca; ricerca = ""; let q = cerca;
  const trova = (s) => utenti.filter((u) => (!s || u.stato === s) && (!ruolo.value || u.ruolo === ruolo.value) && (!filtri.struttura || u.struttura == filtri.struttura) && `${u.nome} ${u.email} ${u.reparto_nome || ""} ${u.di || ""}`.toLowerCase().includes(q.toLowerCase()));
  const testa = () => schede_([["", "Tutti"], ["attivo", "Attivi"], ["invitato", "Invitati"], ["sospeso", "Sospesi"]].map(([k, n]) => [k, n, trova(k).length]), stato, (k) => { stato = k; disegna_(); });
  const disegna_ = () => {
    const v = trova(stato); box.replaceChild(testa(), box.firstChild);
    conto.textContent = `${it(v.length)} account${v.length > 200 ? ", i primi 200 qui sotto" : ""}`;
    corpo.replaceChildren(v.length ? tabella(["Nome", tutte() ? "Struttura e reparto" : "Reparto", "Ruolo", "Stato", ...(persone ? ["Ultimo accesso", "Utilizzi, 30 giorni"] : []), ...(gestisce ? [""] : [])], v.slice(0, 200).map((u) => [
      el("div", "persona", el("span", "faccia", iniziali(u.nome)), el("div", "", u.nome, el("small", "", u.email))), tutte() ? el("div", "", u.di || "Clin", el("small", "", u.reparto_nome || "")) : u.reparto_nome || "–", NOMI[u.ruolo], el("span", `stato ${u.stato}`, u.stato),
      ...(persone ? [quando(u.visto), u.azioni == null ? "–" : `${it(u.azioni)} in ${it(u.giorni)} giorni`] : []), ...(gestisce ? [el("div", "azioni", bottone("Modifica", () => finestraUtente(u)))] : [])]), ["", "", "", "", ...(persone ? ["", "n"] : []), ""]) : el("p", "vuoto", "Nessun account corrisponde."));
  };
  ruolo.addEventListener("input", disegna_);
  box.append(el("div"), el("div", "strumenti", conto, cercatore("Cerca nome, email o reparto", cerca, (x) => { q = x; disegna_(); }), ...(tutte() ? [ruolo] : []), ...(gestisce ? [bottone("Nuovo account", () => finestraUtente({}), "b", "piu"), bottone("Abilita un elenco", finestraElenco, "b pri", "persone")] : [])), corpo); disegna_();
  return [persone ? null : el("p", "nota sotto-titolo", "L’uso delle singole persone non si vede: serve l’accordo sindacale o l’autorizzazione previsti dall’art. 4 della legge 300/1970. Lo attiva l’amministratore di Clin."), box];
}

// finestre: campi -> oggetto, errore in vista, chiusura dopo il salvataggio
function finestra(titolo, campi, salva, testoSalva = "Salva") {
  const d = $("#finestra"), male = el("p", "male"), ok = el("button", "b pri", testoSalva), f = el("form", "", el("h1", "", titolo), ...campi, male, el("div", "piede", bottone("Annulla", () => d.close(), "b"), ok));
  male.hidden = true; male.setAttribute("role", "alert");
  f.addEventListener("submit", async (e) => {
    e.preventDefault(); ok.disabled = true; male.hidden = true;
    try { const r = await salva(new FormData(f)); if (r?.invito) mostraInvito(r.invito); else if (r?.mostra) r.mostra(); else d.close(); await prepara(); await disegna(); }
    catch (err) { male.textContent = err.message; male.hidden = false; } finally { ok.disabled = false; }
  });
  d.replaceChildren(f); if (!d.open) d.showModal();
}
function campo(nome, testo, valore = "", tipo = "text", attr = {}) {
  const i = el("input"); i.name = nome; i.type = tipo; i.value = valore ?? ""; Object.assign(i, attr);
  return el("label", "", testo, i);
}
const scegli = (nome, testo, voci, valore) => { const s = el("select", "", ...voci.map(([v, t]) => new Option(t, v, false, String(v) === String(valore ?? "")))); s.name = nome; return el("label", "", testo, s); };
const spunta = (nome, testo, si, valore = "1") => { const i = el("input"); i.type = "checkbox"; i.name = nome; i.value = valore; i.checked = si; return el("label", "spunta", i, el("span", "", testo)); };
function mostraInvito(link) {
  const codice = el("code", "invito", link), copia = bottone("Copia il collegamento", async () => { await navigator.clipboard.writeText(link); copia.lastChild.data = "Copiato"; }, "b pri", "collegamento");
  $("#finestra").replaceChildren(el("div", "riuscito", el("span", "anello", icona("collegamento")), el("span", "stato attivo", icona("orologio"), "Vale 72 ore, una volta sola"), el("h1", "", "Invito pronto"), el("p", "nota", "Mandarlo alla persona. Da lì sceglie la propria password, che nessun altro conosce."), codice, el("div", "piede", bottone("Chiudi", () => $("#finestra").close(), "b"), copia)));
}

function finestraUtente(u) {
  const nuovo = !u.id, admin = io.ruolo === "admin";
  const struttura = scegli("struttura", "Struttura", [["", "Nessuna: vede tutte le strutture"], ...elenchi.strutture.map((s) => [s.id, s.nome])], u.struttura ?? filtri.struttura), reparto = scegli("reparto", "Reparto", [], "");
  const ruolo = el("fieldset", "", el("legend", "", "Ruolo"), ...[["utente", "Medico", "Usa Clin ogni giorno", "asterisco"], ["gestore", "Gestore", "Vede solo i dati che gli si concedono", "grafico"], ["admin", "Amministratore", "Vede e fa tutto, con il secondo passaggio", "scudo"]].map(([v, t, n, d]) => {
    const i = el("input"); i.type = "radio"; i.name = "ruolo"; i.value = v; i.checked = v === (u.ruolo || "utente"); return el("label", "scelta-r", i, tondo(d), el("div", "", el("b", "", t), el("span", "nota", n))); }));
  // una spunta per voce; dove la voce contiene numeri, sotto c'e' una spunta per ogni misura
  const permessi = el("fieldset", "", el("legend", "", "Che cosa può vedere e fare"), el("p", "nota", "Vale solo per la sua struttura. Si può concedere una voce intera o una misura alla volta."), ...Object.entries(PERMESSI).map(([k, t]) => {
    const si = nuovo ? ["utilizzo", "reparti", "sistemi", "qualita", "utenti", "gestione", "abbonamento"].includes(k) : u.permessi?.includes(k), tutta = spunta("permessi", t, si, k);
    if (!DI_QUALE[k]) return tutta;
    const t0 = tutta.querySelector("input"), sue = DI_QUALE[k].map((m) => spunta("permessi", M[m][0] + (GEMINI.has(m) && m.startsWith("attesa") ? " (Gemini)" : ""), nuovo ? si : u.permessi?.includes(m), m)), q = sue.map((x) => x.querySelector("input"));
    const segna = () => { const n = q.filter((i) => i.checked).length; t0.checked = n > 0; t0.indeterminate = n > 0 && n < q.length; };
    t0.addEventListener("change", () => { for (const i of q) i.checked = t0.checked; segna(); });
    for (const i of q) i.addEventListener("change", segna);
    segna(); return el("div", "voce-misure", tutta, el("div", "misure", ...sue));
  }));
  const s = struttura.querySelector("select"), rep = reparto.querySelector("select");
  const aggiorna = () => {
    const id = nuovo ? (tutte() ? s.value : io.struttura.id) : u.struttura;
    rep.replaceChildren(new Option("Nessuno", ""), ...elenchi.reparti.filter((x) => x.struttura == id).map((x) => new Option(x.nome, x.id, false, x.id === u.reparto)));
    const q = nuovo ? ruolo.querySelector(":checked").value : u.ruolo; permessi.hidden = q !== "gestore" || !admin; reparto.hidden = q !== "utente" || !permesso.has("reparti"); struttura.hidden = !nuovo || !tutte() || q === "admin";
  };
  s.addEventListener("change", aggiorna); ruolo.addEventListener("change", aggiorna); ruolo.hidden = !nuovo || !admin; aggiorna();
  const agisci = (azione, conferma) => async () => {
    if (conferma && !confirm(conferma)) return;
    try { const x = await chiama("/api/utenti/azione", { id: u.id, azione }); if (x.invito) mostraInvito(x.invito); else $("#finestra").close(); await disegna(); } catch (err) { alert(err.message); }
  };
  finestra(nuovo ? "Nuovo account" : u.nome, [campo("nome", "Nome e cognome", u.nome, "text", { required: true }), ...(nuovo ? [campo("email", "Email", "", "email", { required: true })] : [el("p", "nota", u.email)]), ruolo, struttura, reparto, permessi,
    ...(nuovo ? [] : [el("div", "strumenti", bottone("Nuovo invito", agisci("invito")), u.stato === "sospeso" ? bottone("Riattiva", agisci("riattiva")) : bottone("Sospendi", agisci("sospendi")), bottone("Cancella", agisci("cancella", `Cancellare l’account di ${u.nome}? I conteggi restano, senza più il suo nome. Non si può annullare.`)))])],
  (f) => chiama("/api/utenti", { id: u.id, nome: f.get("nome"), email: f.get("email") || undefined, ruolo: f.get("ruolo"), struttura: nuovo ? Number(f.get("struttura")) || null : undefined, reparto: Number(f.get("reparto")) || null, permessi: f.getAll("permessi") }), nuovo ? "Crea e invita" : "Salva");
}

// elenco di email istituzionali, incollato da Excel o preso da un CSV: una riga a persona, colonne in qualsiasi ordine
const E_EMAIL = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;
function leggiElenco(testo) {
  const righe = testo.split(/\r?\n/).filter((r) => r.trim()), sep = ["\t", ";", ","].find((s) => righe.some((r) => r.includes(s))) || "\t";
  const celle = righe.map((r) => (r.match(sep === "\t" ? /[^\t]+|(?<=\t|^)(?=\t|$)/g : new RegExp(`"(?:[^"]|"")*"|[^${sep}]+|(?<=${sep}|^)(?=${sep}|$)`, "g")) || []).map((c) => c.trim().replace(/^"([^]*)"$/, "$1").replaceAll('""', '"').trim()));
  const testa = celle[0] && !celle[0].some((c) => c.includes("@")) ? celle.shift() : [], dove = (x) => testa.findIndex((t) => x.test(t));
  const i = { cognome: dove(/cognome|surname|last/i), reparto: dove(/reparto|unit[aà]|servizio|struttura|dipartimento|ward/i) };
  i.nome = testa.findIndex((t, n) => n !== i.cognome && /nome|nominativo|dipendente|name/i.test(t));
  const persone = [], scarti = [];
  for (const c of celle) {
    const email = c.find((x) => E_EMAIL.test(x)), altre = c.filter((x) => x && x !== email);
    if (!email) { scarti.push(c.filter(Boolean).join(" ")); continue; }
    persone.push(testa.length ? { email, nome: [c[i.nome], c[i.cognome]].filter(Boolean).join(" "), reparto: c[i.reparto] || "" } : { email, nome: altre[0] || "", reparto: altre[1] || "" });
  }
  return { persone, scarti };
}
function scaricaCsv(nome, righe) {      // apostrofo davanti a = + - @: Excel non deve eseguire formule
  const a = el("a"), cella = (x) => `"${String(x).replace(/^(?=[=+\-@])/, "'").replaceAll('"', '""')}"`;
  a.href = URL.createObjectURL(new Blob(["\ufeff" + righe.map((r) => r.map(cella).join(";")).join("\r\n")], { type: "text/csv" })); a.download = nome; a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 5000);
}
function finestraElenco() {
  const testo = el("textarea"), file = el("input"), letto = el("p", "nota"); testo.rows = 7; testo.required = true; testo.placeholder = "Nome e cognome, email, reparto"; file.type = "file"; file.accept = ".csv,.tsv,.txt";
  const conta = () => {
    const { persone, scarti } = leggiElenco(testo.value), reparti = new Set(persone.map((p) => p.reparto.toLowerCase()).filter(Boolean));
    letto.textContent = !testo.value.trim() ? "Bastano le email; con nome e reparto il cruscotto è più leggibile." : `${it(persone.length)} ${persone.length === 1 ? "persona" : "persone"}${reparti.size ? `, ${it(reparti.size)} reparti` : ""}${scarti.length ? `. Righe senza email, saltate: ${it(scarti.length)} («${scarti[0].slice(0, 40)}»)` : ""}`;
  };
  testo.addEventListener("input", conta); conta();
  file.addEventListener("change", async () => {
    const b = await file.files[0]?.arrayBuffer(); if (!b) return;
    try { testo.value = new TextDecoder("utf-8", { fatal: true }).decode(b); } catch (_) { testo.value = new TextDecoder("windows-1252").decode(b); }
    conta();
  });
  const modo = el("fieldset", "", el("legend", "", "Come arrivano gli inviti"), ...[["posta", "Li manda Clin per email", "Ognuno riceve il suo collegamento e sceglie la password", "destra"], ["file", "Li mando io", "Scarico un file con un collegamento per persona, da usare con la posta dell’ospedale", "scarica"]]
    .filter(([v]) => v === "file" || io.posta).map(([v, t, n, d], i) => { const r = el("input"); r.type = "radio"; r.name = "modo"; r.value = v; r.checked = !i; return el("label", "scelta-r", r, tondo(d), el("div", "", el("b", "", t), el("span", "nota", n))); }));
  finestra("Abilita un elenco", [el("p", "nota", "Copiare da Excel le colonne con email, nome e reparto e incollarle qui, oppure scegliere un file CSV. Chi è già abilitato non cambia."),
    ...(tutte() ? [scegli("struttura", "Struttura", [["", "Scegliere…"], ...elenchi.strutture.map((s) => [s.id, s.nome])], filtri.struttura)] : []), el("label", "", "Elenco", testo), el("label", "", "Oppure un file CSV", file), letto, modo],
  async (f) => {
    const { persone } = leggiElenco(testo.value); if (!persone.length) throw new Error("Nell’elenco non c’è nessuna email.");
    const r = await chiama("/api/utenti/elenco", { struttura: Number(f.get("struttura")) || undefined, righe: persone, modo: f.get("modo") });
    return { mostra: () => mostraElenco(r) };
  }, "Abilita");
}
function mostraElenco(r) {
  const scarica = r.inviti.length ? bottone("Scarica gli inviti", () => scaricaCsv("inviti-clin.csv", [["Nome", "Email", "Collegamento"], ...r.inviti.map((x) => [x.nome, x.email, x.link])]), "b pri", "scarica") : null;
  const note = [r.gia ? `${it(r.gia)} erano già abilitate.` : "", r.spostati ? `${it(r.spostati)} avevano già un account gratuito: ora sono della struttura.` : "", r.errate.length ? `Email non valide, saltate: ${r.errate.slice(0, 5).join(", ")}${r.errate.length > 5 ? "…" : ""}.` : "",
    r.creati ? (r.spediti ? "Gli inviti stanno partendo: l’esito è nel registro." : "Ogni collegamento è personale: mandare a ciascuno solo il suo. Si vedono solo adesso.") : ""].filter(Boolean).join(" ");
  $("#finestra").replaceChildren(el("div", "riuscito", el("span", "anello", icona("spunta")), r.creati ? el("span", "stato attivo", icona("orologio"), "Inviti validi 14 giorni") : null, el("h1", "", r.creati === 1 ? "1 persona abilitata" : `${it(r.creati)} persone abilitate`), el("p", "nota", note), el("div", "piede", bottone("Chiudi", () => $("#finestra").close(), "b"), scarica)));
}
function finestraReparto(r) {
  const s = tutte() && !r.id ? [scegli("struttura", "Struttura", elenchi.strutture.map((x) => [x.id, x.nome]), filtri.struttura)] : [];
  finestra(r.id ? "Rinomina reparto" : "Nuovo reparto", [campo("nome", "Nome", r.nome, "text", { required: true }), ...s], (f) => chiama("/api/reparti", { id: r.id, nome: f.get("nome"), struttura: r.struttura || Number(f.get("struttura")) || undefined }));
}

// ---------------------------------------------------------------- strutture e abbonamenti
async function sezioneStrutture() {
  const { strutture } = await chiama("/api/strutture"), admin = io.ruolo === "admin";
  elenchi.strutture = strutture;
  const attive = strutture.filter((s) => s.stato === "attiva" && s.scadenza >= iso(new Date())), somma = (k, v = strutture) => v.reduce((a, s) => a + s[k], 0);
  return [riquadro(tutte() ? "Strutture attive" : "Piano", tutte() ? it(attive.length) : strutture[0].piano, tutte() ? `${it(strutture.length)} in tutto` : `scade il ${data(strutture[0].scadenza, { day: "numeric", month: "long", year: "numeric" })}`, "edificio", 2),
    riquadro("Canoni al mese", euro(somma("canone", attive)), tutte() ? `${euro(12 * somma("canone", attive))} l’anno` : "IVA esclusa", "euro", 1),
    riquadro("Posti occupati", `${it(somma("usati"))} su ${it(somma("posti"))}`, `${it(100 * somma("usati") / (somma("posti") || 1))}%`, "persone", 4), permesso.has("attivi") ? riquadro("Account attivi", it(somma("attivi")), "ultimi 30 giorni", "grafico", 3) : null,
    carta("", el("div", "testa", el("div", "", el("h2", "", tutte() ? "Clienti" : "Abbonamento")), admin ? bottone("Nuova struttura", () => finestraStruttura({}), "b pri", "piu") : null),
      tabella(["Struttura", "Stato", "Posti", "Attivi", "Utilizzi, 30 giorni", "Ultimo uso", "Canone al mese", "Scadenza", ...(admin ? [""] : [])], strutture.map((s) => [el("div", "", s.nome, el("small", "", `${s.piano} · ${s.tipo}`)), el("span", `stato ${s.stato}`, s.stato), `${it(s.usati)} su ${it(s.posti)}`, F.n(s.attivi), F.n(s.azioni), s.ultimo ? data(s.ultimo) : permesso.has("azioni") ? "mai" : "–", euro(s.canone),
        data(s.scadenza, { day: "numeric", month: "short", year: "numeric" }), ...(admin ? [el("div", "azioni", bottone("Modifica", () => finestraStruttura(s)))] : [])]), ["", "", "n", "n", "n", "", "n", "", ""]))];
}
function finestraStruttura(s) {
  const fra = new Date(); fra.setFullYear(fra.getFullYear() + 1);
  finestra(s.id ? s.nome : "Nuova struttura", [campo("nome", "Nome", s.nome, "text", { required: true }),
    el("div", "due", scegli("tipo", "Tipo", [["ospedale", "Ospedale"], ["ambulatorio", "Ambulatorio o studio"], ["singolo", "Medico singolo"]], s.tipo), scegli("stato", "Stato", [["prova", "In prova"], ["attiva", "Attiva"], ["sospesa", "Sospesa"]], s.stato || "prova")),
    el("div", "due", campo("piano", "Piano", s.piano || "Ospedale"), campo("scadenza", "Scadenza", s.scadenza || iso(fra), "date", { required: true })),
    el("div", "due", campo("posti", "Posti (medici)", s.posti || 10, "number", { min: 1, required: true }), campo("canone", "Canone al mese, euro", (s.canone || 0) / 100, "number", { min: 0, step: "0.01" })),
    campo("limite_giorno", "Documenti scritti con Gemini, massimo al giorno", s.limite_giorno ?? 200, "number", { min: 0 }),
    spunta("dettaglio", "Il gestore vede l’uso delle singole persone. È un controllo a distanza dei lavoratori: serve l’accordo sindacale o l’autorizzazione dell’Ispettorato (art. 4 L. 300/1970) e l’informativa al personale.", Boolean(s.dettaglio)),
    campo("accordo", "Riferimento dell’accordo o dell’autorizzazione", s.accordo), ...(s.id ? [el("div", "strumenti", bottone("Licenza per server", () => licenzaServer(s)))] : [])],
  (f) => chiama("/api/strutture", { id: s.id, nome: f.get("nome"), tipo: f.get("tipo"), stato: f.get("stato"), piano: f.get("piano"), scadenza: f.get("scadenza"), posti: Number(f.get("posti")), canone: Math.round(Number(f.get("canone")) * 100), limite_giorno: Number(f.get("limite_giorno")), dettaglio: f.has("dettaglio"), accordo: f.get("accordo") }));
}

// ---------------------------------------------------------------- personalizzazione: quanti, mai quali
const PASSI = [["Elenco del personale", "L’ufficio personale esporta i nomi dei dipendenti in Excel: Clin li riconosce in ogni documento.", (p) => p.persone > 0, (p) => `${it(p.persone)} persone, ${it(p.sedi)} ${p.sedi === 1 ? "sede" : "sedi"}`],
  ["Cartelle controllate", "Clin sceglie 30 documenti tipici, una persona ne controlla almeno 10: più sono, meglio impara.", (p) => p.adattato || p.verificati >= 10, (p) => `${it(p.verificati)} controllate su ${it(p.esempi)}`],
  ["Adattamento", "Clin impara da quelle cartelle, sul computer dell’ospedale, e misura quanto è migliorato.", (p) => p.adattato, (p) => `da ${F.pc(p.prima / 10)} a ${F.pc(p.dopo / 10)} dei dati coperti`]];
const fatti_ = (p) => PASSI.filter(([, , f]) => f(p)).length;
// tipi di documento: chi amministra la struttura segna i dati su qualche esempio, nell'app web; qui arrivano nome e tipi di dato
async function sezioneModelli() {
  const { modelli } = await chiama("/api/modelli"), insegna = bottone("Insegna un tipo di documento", () => open("https://clin-app.github.io/clin/app/accedi.html#insegna", "_blank", "noopener"), "b pri", "mira");
  const togli = (m) => bottone("Togli", async () => { if (!confirm(`Togliere «${m.nome}»?`)) return; try { await chiama("/api/modelli/togli", { id: m.id }); } catch (err) { alert(err.message); return; } await disegna(); });
  return carta("c12", el("div", "testa", el("div", "", el("h2", "", "Tipi di documento"), el("p", "nota", "Segnati una volta su 2 o 3 esempi, coperti sempre. Gli esempi restano sul computer.")), insegna),
    modelli.length ? tabella([...(tutte() ? ["Struttura"] : []), "Tipo di documento", "Dati coperti", "Aggiornato", ""],
      modelli.map((m) => [...(tutte() ? [m.di] : []), m.nome, m.campi.join(", "), quando(m.aggiornato), togli(m)]), [...(tutte() ? [""] : []), "", "", "", ""])
      : el("p", "vuoto", "Ancora nessuno. Cominciare dal modulo più usato."));
}
async function sezioneProfili() {
  const modelli = permesso.has("ottimizzazione") ? await sezioneModelli() : null;
  if (!permesso.has("abbonamento")) return [modelli];
  return [modelli, ...await sezioneProfiliStrutture()];
}
async function sezioneProfiliStrutture() {
  const { profili } = await chiama("/api/profili"), puo = permesso.has("gestione"), riservato = el("p", "nota", "Elenco del personale, cartelle e modello adattato restano sui computer dell’ospedale. Qui arrivano solo questi numeri.");
  const codice = (p, cls) => puo && bottone(p.collegata ? "Nuovo codice" : "Collega", () => collegaStruttura(p), cls);
  if (!tutte()) {
    const p = profili[0], primo = PASSI.findIndex(([, , f]) => !f(p));
    const riga = ([nome, testo, fatto, quanto], i) => el("li", fatto(p) ? "ok" : i === primo ? "qui" : "", el("span", "segno", fatto(p) ? icona("spunta") : String(i + 1)), el("div", "", el("b", "", nome), el("p", "nota", testo)), el("span", "quanto", (i === 1 ? p.esempi : fatto(p)) ? quanto(p) : ""));
    return [riservato, carta("", el("div", "testa", el("div", "", el("h2", "", primo < 0 ? "Clin è allenato su questa struttura" : `${fatti_(p)} passi su 3`), el("p", "nota", "Si fa nell’app Clin di un computer dell’ospedale, alla voce «Ospedale».")), codice(p, p.collegata ? "b" : "b pri") || null), el("ol", "percorso", ...PASSI.map(riga))),
      p.aggiornato ? el("p", "nota", `Ultimo aggiornamento: ${quando(p.aggiornato)}`) : null];
  }
  const pronte = profili.filter((p) => p.adattato), inizio = profili.filter((p) => !p.adattato && fatti_(p)), media = (k) => pronte.reduce((a, p) => a + p[k], 0) / (pronte.length || 1) / 10;
  return [riquadro("Strutture pronte", it(pronte.length), `su ${it(profili.length)}`, "fatto", 1), riquadro("In corso", it(inizio.length), inizio[0]?.nome || "nessuna", "orologio", 3),
    riquadro("Dipendenti riconosciuti", it(profili.reduce((a, p) => a + (p.persone || 0), 0)), "in tutte le strutture", "persone", 4), riquadro("Dati coperti", pronte.length ? F.pc(media("dopo")) : "–", pronte.length ? `erano ${F.pc(media("prima"))}` : "dopo il primo adattamento", "mira", 2), riservato,
    carta("", tabella(["Struttura", "A che punto è", "Personale", "Cartelle controllate", "Dati coperti", "Aggiornato", ...(puo ? [""] : [])], profili.map((p) => {
      const n = fatti_(p), tacche = el("span", "tacche", ...PASSI.map(([, , f]) => el("i", f(p) ? "ok" : ""))); tacche.setAttribute("aria-hidden", "true");
      return [p.nome, el("div", "", tacche, el("small", "", n === 3 ? "Pronta" : `Manca: ${PASSI.find(([, , f]) => !f(p))[0].toLowerCase()}`)), p.persone ? it(p.persone) : "–", p.esempi ? `${it(p.verificati)} su ${it(p.esempi)}` : "–", p.adattato ? el("span", "unita", `${F.pc(p.prima / 10)} → ${F.pc(p.dopo / 10)}`) : "–", p.aggiornato ? quando(p.aggiornato) : "mai", ...(puo ? [el("div", "azioni", codice(p))] : [])];
    }), ["", "", "n", "n", "n", "", ""]))];
}
async function collegaStruttura(p) {
  if (p.collegata && !confirm("Il codice di prima smetterà di funzionare. Crearne uno nuovo?")) return;
  let r; try { r = await chiama("/api/profili", { struttura: p.id }); } catch (err) { alert(err.message); return; }
  const copia = bottone("Copia il codice", async () => { await navigator.clipboard.writeText(r.codice); copia.lastChild.data = "Copiato"; }, "b pri", "collegamento");
  $("#finestra").replaceChildren(el("div", "riuscito", el("span", "anello", icona("mira")), el("h1", "", "Codice pronto"), el("p", "nota", `Nell’app Clin di ${p.nome}: Ospedale, poi «Collega al cruscotto». Il codice si vede solo adesso.`), el("code", "invito", r.codice), el("div", "piede", bottone("Chiudi", () => $("#finestra").close(), "b"), copia)));
  if (!$("#finestra").open) $("#finestra").showModal();
  await disegna();
}

async function licenzaServer(s) {      // per computer senza persone davanti: agenti, container, reti chiuse
  let r; try { r = await chiama("/api/licenza-server", { struttura: s.id }); } catch (err) { alert(err.message); return; }
  const copia = bottone("Copia la licenza", async () => { await navigator.clipboard.writeText(r.licenza); copia.lastChild.data = "Copiato"; }, "b pri", "collegamento");
  $("#finestra").replaceChildren(el("div", "riuscito", el("span", "anello", icona("scudo")), el("h1", "", "Licenza per server"), el("p", "nota", `Per i computer di ${s.nome} che lavorano senza una persona davanti. Vale fino al ${data(r.fino, { day: "numeric", month: "long", year: "numeric" })} anche senza rete. Sul server: clin accedi --licenza, oppure la variabile CLIN_LICENZA.`), el("code", "invito", r.licenza), el("div", "piede", bottone("Chiudi", () => $("#finestra").close(), "b"), copia)));
  if (!$("#finestra").open) $("#finestra").showModal();
}

async function sezioneServizio() {
  const s = await chiama("/api/salute");
  const ore = s.acceso_da / 3600, f = el("form");
  const modelli = ["gemini-3.8-flash", "gemini-3.5-flash", "gemini-3.5-flash-lite"];
  f.append(...modelli.map((m) => el("div", "due", campo(`${m}|0`, `${m}, € per milione letti`, s.prezzi[m]?.[0] || 0, "number", { step: "0.001", min: 0 }), campo(`${m}|1`, "€ per milione scritti", s.prezzi[m]?.[1] || 0, "number", { step: "0.001", min: 0 }))),
    campo("giorni_persona", "Giorni dopo cui i conteggi si staccano dalla persona", s.giorni_persona, "number", { min: 30, max: 1095 }));
  f.style.display = "grid"; f.style.gap = "14px"; f.style.maxWidth = "560px";
  const esito = el("p", "nota"), b = el("button", "b pri", "Salva"); b.style.justifySelf = "start"; f.append(b, esito);
  f.addEventListener("submit", async (e) => { e.preventDefault(); const d = new FormData(f); try { await chiama("/api/impostazioni", { prezzi: Object.fromEntries(modelli.map((m) => [m, [Number(d.get(`${m}|0`)), Number(d.get(`${m}|1`))]])), giorni_persona: Number(d.get("giorni_persona")) }); esito.textContent = "Salvato. I prezzi valgono per le richieste da ora in poi."; } catch (err) { esito.textContent = err.message; } });
  const a = el("form"), testo = el("textarea"), manda = el("input"), esitoA = el("p", "nota"), salva = el("button", "b pri", "Pubblica l’avviso");
  testo.rows = 4; testo.maxLength = 400; testo.value = s.avviso; testo.setAttribute("aria-label", "Testo dell’avviso"); manda.type = "checkbox"; manda.disabled = !s.posta;
  a.style.display = "grid"; a.style.gap = "14px"; a.style.maxWidth = "560px"; salva.style.justifySelf = "start";
  a.append(el("p", "nota", "Compare una volta in Clin a ogni account, entro un giorno. Vuoto: nessun avviso. Serve per esempio quando l’uso gratuito finisce."), testo, el("label", "spunta", manda, "Manda anche per email a tutti gli account"), salva, esitoA);
  a.addEventListener("submit", async (e) => { e.preventDefault(); salva.disabled = true; try { const r = await chiama("/api/avviso", { testo: testo.value, email: manda.checked }); manda.checked = false; esitoA.textContent = r.email ? `Pubblicato. Email in partenza: ${it(r.email)}. L’esito è nel registro.` : "Salvato."; } catch (err) { esitoA.textContent = err.message; } finally { salva.disabled = false; } });
  return [carta("c12", el("div", "testa", el("h2", "", "Avviso a tutti gli account")), a), riquadro("Acceso da", ore > 48 ? `${it(ore / 24)} giorni` : `${it(ore, 1)} ore`, `accessi aperti: ${it(s.sessioni)}`, "servizio", 1), riquadro("Gemini in UE", s.scrittura ? "Attivo" : "Spento", s.modello, "scintille", 4), riquadro("Richieste, 24 ore", it(s.chiamate), `${it(s.errori)} fallite · 95 su 100 entro ${F.s(s.attesa95 == null ? null : s.attesa95 / 1000)}`, "grafico", 2), riquadro("Archivio", `${it(s.archivio_byte / 1e6, 1)} MB`, `ultimo conteggio: ${quando(s.ultimo_conteggio)}`, "registro", 3),
    carta("c6", el("div", "testa", el("h2", "", "Versioni di Clin in uso")), s.versioni.length ? barre(s.versioni.map((v) => ({ nome: v.versione, valore: v.account })), (v) => `${it(v)} account`) : el("p", "vuoto", "Nessun dato.")), carta("c6", el("div", "testa", el("h2", "", "Impostazioni")), f)];
}

// ---------------------------------------------------------------- cornice
function disegnaFiltri(sezione) {
  const f = $("#filtri"); f.replaceChildren();
  const lista = (nome, voci, valore, cambia) => { const s = el("select", "", ...voci.map(([v, t]) => new Option(t, v, false, String(v) === String(valore ?? "")))); s.setAttribute("aria-label", nome); s.addEventListener("change", () => { cambia(s.value); disegna(); }); f.append(s); };
  if (tutte() && elenchi.strutture.length && !["strutture", "profili", "registro", "servizio"].includes(sezione)) lista("Struttura", [["", "Tutte le strutture"], ...elenchi.strutture.map((s) => [s.id, s.nome])], filtri.struttura, (v) => { filtri.struttura = v; filtri.reparto = ""; });
  if (SENZA_FILTRI.has(sezione)) return;
  const id = io.struttura?.id || filtri.struttura, rep = elenchi.reparti.filter((r) => r.struttura == id && !r.piccolo);
  if (rep.length) lista("Reparto", [["", "Tutti i reparti"], ...rep.map((r) => [r.id, r.nome])], filtri.reparto, (v) => { filtri.reparto = v; });
  lista("Dove", [["", "Ovunque"], ...["barra", "chat", "computer", "web", "agenti"].map((c) => [c, NOMI[c]])], filtri.canale, (v) => { filtri.canale = v; });
  lista("IA", [["", "Tutte le IA"], ...["gemini_ue", "chatgpt", "claude", "gemini", "copilot", "mistral", "ospedale", "locale"].map((c) => [c, NOMI[c]])], filtri.sistema, (v) => { filtri.sistema = v; });
  lista("Periodo", [["7", "Ultimi 7 giorni"], ["30", "Ultimi 30 giorni"], ["90", "Ultimi 90 giorni"], ["365", "Ultimi 12 mesi"], ["altro", "Date scelte"]], periodo, (v) => { if (v === "altro") Object.assign(filtri, intervallo()); periodo = v; });
  if (periodo === "altro") for (const k of ["da", "a"]) { const i = el("input"); i.type = "date"; i.value = filtri[k]; i.setAttribute("aria-label", k === "da" ? "Dal" : "Al"); i.addEventListener("change", () => { if (i.value) { filtri[k] = i.value; disegna(); } }); f.append(i); }
}
const concessa = (s) => (s === "profili" ? permesso.has("abbonamento") || permesso.has("ottimizzazione") : s === "avvisi" ? permesso.has("abbonamento") || permesso.has("chiamate_errore") || (permesso.has("reparti") && permesso.has("azioni")) : SEZIONI[s][1] === "admin" ? io.ruolo === "admin" : permesso.has(SEZIONI[s][1]));
function voce(v, qui) {
  const a = el("a", "", icona(VOCI[v][0]), el("span", "", nomeVoce(v))), gravi = elenchi.avvisi.filter((x) => x.grave).length;
  const n = v === "avvisi" ? (gravi ? `${it(gravi)} urgent${gravi === 1 ? "e" : "i"}` : elenchi.avvisi.length) : v === "strutture" && tutte() ? elenchi.strutture.length : v === "reparti" ? elenchi.reparti.length : 0;
  if (n) a.append(el("em", v === "avvisi" && gravi ? "nuovi" : "", String(n)));
  a.href = `#${v}`; if (v === qui) a.setAttribute("aria-current", "page"); return a;
}
const nomeVoce = (v) => (v === "strutture" && !tutte() ? "Abbonamento" : SEZIONI[v][0]);
async function disegna() {
  const voci = Object.keys(SEZIONI).filter(concessa), qui = voci.includes(location.hash.slice(1)) ? location.hash.slice(1) : voci[0], mio = ++giro;
  $("#voci").replaceChildren(...Object.entries(MENU).flatMap(([g, v]) => { const w = v.filter((x) => voci.includes(x)); return w.length ? [el("p", "sigla", g), ...w.map((x) => voce(x, qui))] : []; }));
  $("#voci [aria-current]")?.scrollIntoView({ block: "nearest", inline: "center" });
  if (!qui) { $("#vista").replaceChildren(carta("", el("p", "vuoto", "Nessun dato concesso a questo account."))); return; }
  $("#titolo").textContent = nomeVoce(qui); $("#sottotitolo").textContent = VOCI[qui][1];
  disegnaFiltri(qui); $("#vista").classList.add("attende");
  let schede;
  try { schede = await SEZIONI[qui][2](); } catch (err) { schede = [carta("", el("p", "vuoto", err.message))]; }
  if (mio !== giro) return;
  $("#vista").replaceChildren(...schede.filter(Boolean)); $("#vista").classList.remove("attende");
}
async function prepara() {
  if (permesso.has("abbonamento")) elenchi.strutture = (await chiama("/api/strutture")).strutture;
  if (permesso.has("reparti")) elenchi.reparti = (await chiama("/api/reparti")).reparti;
  if (concessa("avvisi")) elenchi.avvisi = (await chiama("/api/avvisi")).avvisi;
}
async function settimana() {      // riassunto nella colonna di sinistra, non cambia con i filtri
  if (!permesso.has("utilizzo")) return;
  const d = new Date(); d.setDate(d.getDate() - 6);
  const misure = ["documenti", "coperti", "attivi"].filter((m) => permesso.has(m));
  if (!misure.length) return;
  const v = (await chiama(`/api/dati?${new URLSearchParams({ misure: misure.join(","), per: "", da: iso(d), a: iso(new Date()) })}`)).righe[0]?.valori || [];
  $("#settimana").replaceChildren(el("p", "sigla", "Ultimi 7 giorni"), el("ul", "", ...misure.map((m, i) => { const p = el("i", "punto"); p.style.color = `var(--s${ICONE[m][1]})`; return el("li", "", p, el("span", "", { documenti: "Documenti", coperti: "Dati coperti", attivi: "Account attivi" }[m]), el("b", "", F.n(v[i] || 0, true))); }))); $("#settimana").hidden = false;
}
async function inizia(profilo) {
  io = profilo; permesso = new Set(io.permessi);
  $("#porta").hidden = true; $("#app").hidden = false;
  $("#io-nome").textContent = io.nome; $("#io-ruolo").textContent = NOMI[io.ruolo]; $("#dove").textContent = io.struttura?.nome || "Tutte le strutture";
  $("#io-sigla").textContent = iniziali(io.nome); $("#cerca").hidden = !permesso.has("utenti");
  await prepara(); settimana().catch(() => {}); await disegna();
}
addEventListener("hashchange", () => { if (io) { disegna(); scrollTo(0, 0); } else if (location.hash.startsWith("#invito=")) location.reload(); });
$("#esci").addEventListener("click", async () => { await chiama("/api/esci", {}).catch(() => {}); location.hash = ""; location.reload(); });

$("#cerca").addEventListener("submit", (e) => { e.preventDefault(); ricerca = $("#cerca input").value; if (location.hash === "#utenti") disegna(); else location.hash = "utenti"; });

// moduli a passaggi: un riquadro alla volta, i puntini in alto dicono a che punto si e'
function vai(f, n, quanti) {
  const p = [...f.querySelectorAll("[data-passo]")]; f.passo = n; p.forEach((x, i) => { x.hidden = i !== n; }); f.querySelector(".indietro").hidden = !n;
  f.querySelector(".passi").replaceChildren(...(quanti > 1 ? [`Passaggio ${n + 1} di ${quanti}: ${p[n].dataset.passo}`, el("span", "", ...Array.from({ length: quanti }, (_, i) => el("i", i < n ? "ok" : i === n ? "qui" : "")))] : []));
  p[n].querySelector("input").focus();
}
function modulo(f, fai) {
  f.querySelector(".indietro").addEventListener("click", () => { f.querySelector(".male").hidden = true; vai(f, 0, 2); });
  f.addEventListener("submit", async (e) => {
    e.preventDefault();
    const male = f.querySelector(".male"), b = f.querySelector(".pri"); male.hidden = true; b.disabled = true;
    try { await fai(Object.fromEntries(new FormData(f))); } catch (err) { male.textContent = err.message; male.hidden = false; } finally { b.disabled = false; }
  });
}
modulo($("#entra"), async (c) => {
  const r = await chiama("/api/entra", c);
  $("#entra").reset(); await inizia(r);
});
const invito = /^#invito=([\w-]+)$/.exec(location.hash)?.[1] || sessionStorage.getItem("clin.invito");
if (invito) {
  sessionStorage.setItem("clin.invito", invito);      // ricaricando la pagina a meta' non si perde; vale per questa scheda soltanto
  history.replaceState(null, "", "/");      // il collegamento non resta nella cronologia
  $("#porta").hidden = false; $("#entra").hidden = true; $("#invito").hidden = false;
  try {
    const r = await chiama("/api/invito", { invito });
    $("#invito-chi").textContent = `${r.nome}, ${r.email}`;
    vai($("#invito"), 0, 1);
  } catch (err) { sessionStorage.removeItem("clin.invito"); $("#invito-chi").textContent = err.message; for (const x of $("#invito").querySelectorAll("label, button")) x.hidden = true; }
  modulo($("#invito"), async (c) => {
    const r = await chiama("/api/invito/accetta", { invito, ...c });
    sessionStorage.removeItem("clin.invito"); $("#invito").hidden = true;
    if (r.ruolo === "utente") $("#fatto").hidden = false; else $("#entra").hidden = false;
  });
} else {
  const r = await fetch("/api/io");
  if (r.ok) await inizia(await r.json()); else $("#porta").hidden = false;
}
