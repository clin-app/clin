// Clin - barra laterale: raccoglie i dati dalle pagine aperte, li copre sul computer, li fa controllare al medico,
// manda all'IA scelta il solo testo approvato e rimette i nomi nella bozza. Testi e nomi stanno solo nella memoria
// di questa pagina: chiudendo la barra si cancellano.
import { CHAT, TIPI, controlla, csv, dividi, indirizzo, inLocale, modelli, mostraChat as apriChat, ordina, permesso, quantiPazienti, scrivi, scriviInChat, sistema } from "./ia.js";
import { leggiPagina } from "./pagina.js";

const $ = (s) => document.querySelector(s);
const t = clinLingua.t;
const send = (msg) => chrome.runtime.sendMessage({ target: "background", ...msg });
const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
const CODICE = /\[[A-Z_]+_\d+\]/g;
const MAX_FILE = 35 * 1024 * 1024;

let fonti = [];        // { titolo, sito, kind, text | data, name, type }
let messaggi = [];     // conversazione con l'IA, tutta pseudonimizzata
let rev = null;        // controllo in corso: { job, items, keep, chiari, add, r, prima }
let bozza = null;      // ultima bozza mostrata al medico, per capire se l'ha corretta
let conf = null, conto = null, gestita = false, ferma = null;

// ---------------------------------------------------------------- schermate
const PASSO = { raccogli: 1, attesa: 2, controlla: 2, lettera: 3 };
let schermo = "raccogli", prima = "raccogli";
function mostra(s, passo = PASSO[s]) {
  if (s === "ia" && schermo !== "ia") prima = schermo;
  schermo = s;
  if (s === "raccogli") motoreQui();
  // il cambio di schermata si anima; la prima no, perche' all'apertura si muove solo il riquadro di Chrome
  for (const m of document.querySelectorAll("main")) { const era = m.hidden; m.hidden = m.dataset.s !== s; if (era && !m.hidden && document.body.dataset.via) m.animate([{ opacity: 0, transform: "translateY(6px)" }, {}], { duration: matchMedia("(prefers-reduced-motion: reduce)").matches ? 0 : 300, easing: "cubic-bezier(.2,.8,.2,1)" }); }
  document.body.dataset.via = 1;
  $(".passi").style.visibility = $("#apri-ia").style.visibility = $("#nuovo-paziente").style.visibility = s === "accesso" ? "hidden" : "";
  if (passo) for (const li of document.querySelectorAll(".passi li")) {
    li.classList.toggle("ok", li.dataset.p < passo); li.classList.toggle("qui", li.dataset.p == passo);
    if (li.dataset.p == passo) li.setAttribute("aria-current", "step"); else li.removeAttribute("aria-current");
  }
  $("#copri-sel").hidden = true;
  avvisa("");
}
function avvisa(msg) { $("#avviso").textContent = msg; $("#avviso").hidden = !msg; }
function attesa(titolo, sotto, scrive) {
  mostra("attesa", scrive ? 3 : 2);
  $("#tappe").hidden = true;
  $(".attesa").classList.toggle("scrive", scrive);
  $("#attesa-t").textContent = titolo; $("#attesa-s").textContent = sotto;
}
// il medico vede a che punto e': n e' la tappa in corso
function tappa(n, nomi) {
  if (nomi) $("#tappe").replaceChildren(...nomi.map((x) => el("li", "", x)));
  $("#tappe").hidden = false;
  [...$("#tappe").children].forEach((li, i) => { li.className = i < n ? "ok" : i === n ? "qui" : ""; });
}

// ---------------------------------------------------------------- 1. raccogli
const disegnate = new WeakSet();       // fonti gia' sullo schermo: solo le nuove entrano con l'animazione
function disegnaFonti() {
  // la X di Chrome chiude senza chiedere: lo si dice appena c'e' qualcosa da perdere
  $("#resta-qui").textContent = fonti.length ? "Occhio: se chiudi la barra dovrai ricaricare fonti e pagine." : "Fin qui tutto resta su questo computer.";
  $("#fonti").replaceChildren(...fonti.map((f) => {
    const li = el("li", disegnate.has(f) ? "" : "nuova"), box = el("div"), b = el("b", "", f.titolo), x = el("button", "ib"), segno = el("span", "tondo");
    if (f.incollato) segno.innerHTML = '<svg viewBox="0 0 24 24" class="i"><path d="M5 7h14M5 12h14M5 17h9"/></svg>';      // testo incollato: righe, non un link
    else segno.append($(f.sito ? "#piu-pagina svg" : "#piu-file svg").cloneNode(true));
    disegnate.add(f);
    // il nome si cambia toccandolo (resta qui: all'IA arriva solo il contenuto); «Apri» lo mostra in una nuova scheda
    b.translate = false; b.title = "Tocca per rinominare"; b.contentEditable = "plaintext-only"; b.spellcheck = false;
    b.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); b.blur(); } if (e.key === "Escape") { b.textContent = f.titolo; b.blur(); } });
    b.addEventListener("blur", () => { const n = b.textContent.trim(); if (n) f.titolo = n; b.textContent = f.titolo; b.scrollLeft = 0; });
    const apri = el("button", "apri", "Apri"); apri.type = "button"; apri.title = "Apri in una nuova scheda";
    for (const z of [segno, apri]) z.addEventListener("click", () => apriFonte(f));
    box.append(b, el("span", "", f.selezione ? "Solo il testo selezionato" : f.text ? `${f.text.length.toLocaleString()} caratteri` : "File"));
    x.type = "button"; x.title = "Togli"; x.setAttribute("aria-label", "Togli");
    x.innerHTML = '<svg viewBox="0 0 24 24" class="i"><path d="M7 7l10 10M17 7L7 17"/></svg>';
    x.addEventListener("click", () => { fonti = fonti.filter((y) => y !== f); li.classList.add("via"); setTimeout(disegnaFonti, 180); });      // tolta subito: «Avanti» non la manda piu'
    for (const m of [...(f.manca || []), ...[...(f.siti || [])].map((o) => `Riquadro di un altro sito non letto: ${new URL(o).hostname}`)]) box.append(el("small", "manca", m));
    li.append(segno, box, apri, x);
    return li;
  }));
  $("#fonti-vuote").hidden = fonti.length > 0;
  disegnaPaziente(); disegnaSchede(); inVista().then(segnaPagina, () => {});
}

// il medico rivede che cosa ha messo: la pagina dal suo indirizzo, file e PDF dai loro dati, il testo incollato com'e'
function apriFonte(f) {
  if (f.sito && !f.data) { if (/^https?:/i.test(f.sito)) chrome.tabs.create({ url: f.sito }); return; }
  const blob = f.data ? new Blob([Uint8Array.from(atob(f.data), (c) => c.charCodeAt(0))], { type: f.type || "application/octet-stream" })
    : new Blob([f.text || ""], { type: "text/plain;charset=utf-8" });
  chrome.tabs.create({ url: URL.createObjectURL(blob) });      // shortcut: l'URL resta finche' la barra e' aperta
}

// ---- lettura della pagina: fino in fondo, pagina dopo pagina, e poi le altre parti della cartella scelte dal medico
const CLINICA = /esam|laborat|anamnes|diari|\bnot[ae]\b|terap|farmac|consulen|refert|radiolog|diagnos|allerg|parametr|intervent|operator|dimission|ricover|letter|epicris|problem|microbiolog|istolog|\becg\b|ecograf|obiettiv|histor|notes|results|vital|imaging|report|medication|discharge/i;
const dorme = (ms) => new Promise((r) => setTimeout(r, ms));
// una pagina bloccata, o che non finisce mai di caricarsi, non risponde: nessuna attesa e' senza limite, e «Ferma» le interrompe tutte
const entro = async (lavoro, scaduto) => {
  let giro;
  try { return await Promise.race([lavoro, leggendo?.stop || new Promise(() => {}), new Promise((_, no) => { giro = setInterval(() => { if (scaduto()) no(new Error("silenzio")); }, 250); })]); }
  finally { clearInterval(giro); }
};
const oltre = (ms) => { const fine = Date.now() + ms; return () => Date.now() > fine; };
const SILENZIO = 15000;        // durante la lettura arriva un segnale al secondo (pagina.js)
const inietta = (target, func, args = []) => chrome.scripting.executeScript({ target, func, args, injectImmediately: true });
const esegui = (tab, frameIds, op, arg = null) => {
  const battiti = leggendo?.battiti, id = frameIds[0], da = Date.now();
  return entro(inietta({ tabId: tab, frameIds }, leggiPagina, [op, arg]).then((r) => r[0]?.result),
    op === "leggi" && battiti ? () => Date.now() - Math.max(da, battiti.get(id) || 0) > SILENZIO : oltre(op === "pdf" ? 60000 : 15000));
};
const guarda = () => ({ vede: innerWidth > 100 && innerHeight > 20, scelto: String(getSelection() || "").trim().length > 40 });
const riquadri = async (tab) => (await entro(inietta({ tabId: tab, allFrames: true }, guarda), oltre(6000))
  .catch((err) => { if (leggendo?.ferma) throw err; return entro(inietta({ tabId: tab, frameIds: [0] }, guarda), oltre(6000)); }))      // un riquadro bloccato non ferma la pagina
  .filter((r) => r.frameId === 0 || r.result?.vede);
let leggendo = null, parti = [];       // parti: { nome, i, via, frame, scheda, pdf, on }

async function schedaPronta(tab) {
  await dorme(250);
  for (let i = 0; i < 80 && !leggendo?.ferma && (await chrome.tabs.get(tab)).status !== "complete"; i++) await dorme(250);
}
// preme una voce nel riquadro in cui sta. Se la pagina cambia indirizzo la risposta non torna: vuol dire che ha funzionato
async function premi(tab, voce, frame) {
  const ids = (await riquadri(tab)).map((r) => r.frameId);
  for (const id of [...ids.filter((x) => x === frame), ...ids.filter((x) => x !== frame)]) {
    if ((await esegui(tab, [id], "premi", voce).catch(() => !leggendo?.ferma)) === false) continue;
    await schedaPronta(tab);
    return true;
  }
  return false;
}
// il paziente letto dalla schermata si vede e si corregge prima di tutto il resto; cio' che scrive il medico non si tocca piu'
let pazienteMio = false;
const persona = (nome) => nome.toLowerCase().split(/[\s-]+/).sort().join(" ");
function disegnaPaziente() {
  const nomi = [...new Map(fonti.filter((f) => f.paziente).map((f) => [persona(f.paziente), f.paziente])).values()], campo = $("#paziente");
  if (!pazienteMio) campo.value = nomi.length === 1 ? nomi[0] : "";
  $("#chi").hidden = !fonti.some((f) => f.sito);
  $("#persone").replaceChildren(...[...new Set([...nomi, ...fonti.flatMap((f) => f.persone || [])])].map((n) => { const o = el("option"); o.value = n; return o; }));
  $("#chi").classList.toggle("dubbio", nomi.length > 1);      // arancione solo se c'e' davvero un problema
  $("#chi-nota").textContent = nomi.length > 1 ? `Attenzione, pagine di pazienti diversi: ${nomi.join(" · ")}`
    : campo.value ? (pazienteMio ? "Scritto a mano." : "Letto dalla pagina. Se è sbagliato, correggerlo.") : "Non l’ho trovato nella pagina. Scriverlo aiuta l’IA a non confondere paziente e medici.";
}
$("#paziente").addEventListener("input", () => { pazienteMio = Boolean($("#paziente").value.trim()); });
$("#paziente").addEventListener("change", disegnaPaziente);

async function unaPagina(tab) {
  const prima = await riquadri(tab), scelti = prima.filter((r) => r.result.scelto);
  let muta = false;
  const leggine = (ids) => Promise.all(ids.map((id) => esegui(tab, [id], "leggi").then((r) => r && { ...r, frame: id }, (err) => { muta ||= err.message === "silenzio"; return null; })));
  if (scelti.length) return leggine(scelti.map((r) => r.frameId));
  let capo = await leggine([0]);          // i riquadri possono comparire mentre la pagina scorre: si leggono dopo
  // la scheda ha cambiato pagina durante la lettura: si rilegge, o resterebbero solo i riquadri. Una pagina bloccata non si riprova
  if (!capo[0] && !muta && !leggendo?.ferma) { await schedaPronta(tab); capo = await leggine([0]); }
  return [...capo, ...(await leggine((await riquadri(tab)).map((r) => r.frameId).filter(Boolean)))];
}
// legge cio' che e' aperto ora, comprese le pagine «successive», e ne fa una fonte
async function fonte(tab, nome = "") {
  const f = { kind: "pagina", tab, manca: new Set(), siti: new Set() };
  let text = "", righe = [];
  const prendi = async () => {
    const l = await unaPagina(tab).catch((err) => { if (!leggendo?.ferma && !text) throw err; return []; });      // cio' che si e' gia' letto resta
    if (!l[0]) f.manca.add("Lettura interrotta prima della fine: il testo è incompleto.");      // la scheda ha cambiato pagina durante la lettura
    return l.filter(Boolean);
  };
  let letti = await prendi();
  const pdf = new Map();
  const voci = letti.flatMap((r) => (r.voci || []).map((v) => ({ ...v, frame: r.frame, capo: v.scheda ? r.capo : "" })));
  const scheda = await chrome.tabs.get(tab);
  f.sito = scheda.url || ""; f.selezione = Boolean(letti[0]?.selezione);
  f.sezione = f.selezione ? "" : nome || letti.map((r) => r.sezione).find(Boolean) || "";
  // chi e' il paziente: il riquadro che lo dice con piu' certezza (la cartella puo' stare in un riquadro interno, il nome fuori)
  const chi = letti.map((r) => r.chi).filter(Boolean);
  f.paziente = chi.filter((c) => c.paziente).sort((a, b) => b.punti - a.punti)[0]?.paziente || ""; f.utente = chi.find((c) => c.utente)?.utente || "";
  f.persone = [...new Set(chi.flatMap((c) => c.altri))];
  f.titolo = f.sezione || scheda.title || "Pagina"; f.da = scheda.title || "";
  for (let pagina = 1; ; pagina++) {
    const ora = letti.map((r) => r.testo).filter(Boolean).join("\n\n"), nuove = ora.split("\n");
    let uguali = 0; while (uguali < nuove.length && nuove[uguali] === righe[uguali]) uguali++;     // l'intestazione non si ripete
    if (pagina > 1 && uguali === nuove.length) { f.manca.add("Le pagine successive non si sono aperte."); break; }
    text += (text && "\n") + nuove.slice(uguali).join("\n"); righe = nuove;
    const origini = new Set(letti.map((r) => r.origine));
    for (const r of letti) for (const p of r.pdf || []) if (!pdf.has(p.url)) pdf.set(p.url, { ...p, frame: r.frame });      // il nome dato dalla pagina vale piu' di quello del file
    for (const r of letti) {
      if (r.interrotta) f.manca.add("Lettura interrotta prima della fine: il testo è incompleto.");
      if (r.dietro) { f.dietro = true; f.manca.add(nome ? "Letta in secondo piano: se manca qualcosa, rileggerla con la scheda in vista." : "Letta in secondo piano: quando la scheda torna in vista Clin controlla che ci sia tutto."); }
      if (r.immagini) f.manca.add("Contiene immagini o PDF: aggiungerli come file.");
      for (const o of r.riquadri || []) if (!origini.has(o)) f.siti.add(o);
    }
    const dopo = letti.find((r) => r.dopo);
    if (!dopo || leggendo?.ferma) { if (dopo) f.manca.add("Lettura interrotta prima della fine: il testo è incompleto."); break; }
    if (pagina >= 100 || !(await premi(tab, { dopo: true }, dopo.frame))) { f.manca.add("Le pagine successive non si sono aperte."); break; }
    letti = await prendi();
  }
  f.text = text.trim();
  await pdfDentro(tab, [...pdf.values()]); f.pdf = pdf.size;
  return { f, voci };
}
// PDF che la pagina mostra: dalla pagina stessa (blob e sessione), altrimenti dall'estensione con i cookie del sito
async function pdfDentro(tab, lista) {
  for (const p of lista) {
    if (leggendo?.ferma || fonti.some((x) => x.da_url === p.url)) continue;
    leggo(p.nome);
    const data = await esegui(tab, [p.frame ?? 0], "pdf", p.url).catch(() => null) || await pdfDaQui(p.url);
    if (data) fonti.push({ kind: "PDF", titolo: nomeDelPdf(p.nome, data), name: `${p.nome}.pdf`, type: "application/pdf", data, da_url: p.url });
    else avvisa(`PDF nella pagina non scaricabile: ${p.nome}. Aggiungerlo come file.`);
  }
  if (lista.length) disegnaFonti();
}
// il titolo scritto dentro il PDF (/Title), se la pagina non ne da' uno vero
function titoloPdf(data) {
  const b = atob(data), pezzo = b.slice(0, 200000) + b.slice(-200000);
  const m = pezzo.match(/\/Title\s*(\((?:\\.|[^\\)])*\)|<[0-9A-Fa-f\s]+>)/);
  if (!m) return "";
  let t = m[1].startsWith("(") ? m[1].slice(1, -1).replace(/\\([()\\])/g, "$1") : m[1].slice(1, -1).replace(/\s/g, "").replace(/../g, (h) => String.fromCharCode(parseInt(h, 16)));
  if (t.startsWith("\xfe\xff")) t = [...t.slice(2).matchAll(/[\s\S]{2}/g)].map(([c]) => String.fromCharCode(c.charCodeAt(0) * 256 + c.charCodeAt(1))).join("");
  t = t.replace(/^Microsoft (Word|Excel|PowerPoint) - /, "").replace(/\.(docx?|pdf|xlsx?)$/i, "").replace(/[\x00-\x1f]/g, "").trim();
  return t.length > 2 && !/^(untitled|senza titolo|document\d*|documento\d*)$/i.test(t) ? t.slice(0, 80) : "";
}
const nomeDelPdf = (nome, data) => (nome === "PDF nella pagina" && titoloPdf(data)) || nome;
async function pdfDaQui(url) {
  if (!/^https?:/.test(url)) return null;
  try {
    const r = await fetch(url, { credentials: "include" }), b = await r.blob();
    return r.ok && b.size <= MAX_FILE && (await b.slice(0, 5).text()) === "%PDF-" ? await base64(b) : null;
  } catch (_) { return null; }
}
function tieni(f) {
  const righe = (x) => new Set(x.text.split("\n").filter((r) => r.length > 3)), nuove = righe(f);
  // la stessa pagina letta due volte si aggiorna; un'altra parte con lo stesso indirizzo resta accanto
  const i = fonti.findIndex((x) => {
    if (x.tab !== f.tab || x.sito !== f.sito || !x.text || x.selezione !== f.selezione) return false;
    const prima = righe(x), comuni = [...nuove].filter((r) => prima.has(r)).length;
    return comuni * 2 >= Math.min(prima.size, nuove.size) && (x.sezione === f.sezione || comuni * 5 >= Math.max(prima.size, nuove.size) * 4);
  });
  if (i >= 0) fonti[i] = f; else fonti.push(f);
  disegnaFonti();
}
const chiave = (v) => `${v.nome}|${v.i}|${v.pdf}`;
function aggiungiParti(voci, via, fatte) {
  for (const v of voci) if (parti.length < 120 && !fatte.has(chiave(v)) && !parti.some((p) => chiave(p) === chiave(v))) parti.push({ ...v, via, on: v.scheda || CLINICA.test(v.nome) });
}
function disegnaParti() {
  $("#sezioni").hidden = !parti.length || Boolean(leggendo);
  $("#sezioni ul").replaceChildren(...[...parti].sort((a, b) => b.on - a.on || b.menu - a.menu).map((p) => {
    const li = el("li"), l = el("label", "spunta"), c = el("input"), n = el("span", "", p.nome);
    n.translate = false; c.type = "checkbox"; c.checked = p.on; c.addEventListener("change", () => { p.on = c.checked; bottone(); });
    l.append(c, n); li.append(l);
    return li;
  }));
  const bottone = () => { const n = parti.filter((p) => p.on).length; $("#leggi-sezioni").disabled = !n; $("#leggi-sezioni").textContent = n ? `${t("Leggi anche queste")} (${n})` : t("Leggi anche queste"); };
  bottone();
}
async function lettura(tab, lavoro) {
  if (leggendo) return;
  leggendo = { tab, ferma: false, nome: "", battiti: new Map() };
  leggendo.stop = new Promise((_, no) => { leggendo.alt = () => no(new Error("fermata")); }); leggendo.stop.catch(() => {});
  $("#leggo-ferma").disabled = false;
  $("#avanti").disabled = $("#piu-pagina").disabled = true; $("#leggo").hidden = false; avvisa(""); disegnaParti(); leggo("");
  // si puo' continuare a lavorare in altre schede: quella indicata si legge lo stesso, e il browser non la mette a riposo
  const riposo = (si) => chrome.tabs.update(tab, { autoDiscardable: si }).catch(() => {});
  try { await riposo(false); leggo((await chrome.tabs.get(tab)).title || ""); await lavoro(); } catch (err) {
    if (leggendo.ferma) { avvisa("Lettura fermata."); return; }
    const sch = await chrome.tabs.get(tab).catch(() => null), prima = fonti.length;      // una scheda che e' un PDF: il visore di Chrome non si legge, il file si'
    if (sch?.url) { await pdfDentro(tab, [{ url: sch.url, nome: sch.title || "PDF", frame: -1 }]); if (fonti.length > prima) { avvisa(""); return; } }
    console.error("[Clin]", err);
    // un PDF aperto in un'altra estensione (un visore PDF): Chrome non lascia leggerlo, il file scaricato si'
    if (/^chrome-extension:/.test(sch?.url || "") && !sch.url.startsWith(location.origin)) { avvisa("Questo PDF è aperto in un’altra estensione e Clin non può leggerlo da lì: scaricarlo (freccia in alto nel visore) e trascinarlo qui, o usare «File»."); return; }
    avvisa("Questa pagina non si può leggere: è un PDF, una pagina del browser, oppure non risponde. Aggiungere il documento come file.");
  } finally {
    leggendo = null; riposo(true); setTimeout(aggiornaVista, 300); $("#avanti").disabled = $("#piu-pagina").disabled = false; $("#leggo").hidden = true; disegnaParti();
  }
}
function leggo(nome, righe = 0) { if (leggendo) { leggendo.nome = nome; $("#leggo-t").textContent = (nome ? `Leggo: ${nome}` : "Leggo la pagina") + (righe ? ` · ${righe.toLocaleString()}` : "…"); } }
chrome.runtime.onMessage.addListener((m, da, rispondi) => {
  if (m?.op === "progress" && !m.tabId && m.pct && schermo === "attesa" && !ferma) $("#attesa-s").textContent = `Il lavoro avviene su questo computer. ${m.pct}%`;
  if (m?.target !== "lato" || !leggendo || da.tab?.id !== leggendo.tab || leggendo.ferma) return;
  leggendo.battiti.set(da.frameId, Date.now());
  if (m.op === "letto") leggo(leggendo.nome, m.righe);
  if (m.op === "pausa") { setTimeout(rispondi, m.ms, true); return true; }
});
// la pagina ha un secondo per consegnare cio' che ha letto; poi si smette comunque, anche se e' bloccata
$("#leggo-ferma").addEventListener("click", () => {
  if (!leggendo || leggendo.ferma) return;
  const questa = leggendo;
  questa.ferma = true; $("#leggo-ferma").disabled = true; $("#leggo-t").textContent = "Mi fermo…";
  inietta({ tabId: questa.tab, allFrames: true }, leggiPagina, ["ferma", null]).catch(() => {});
  setTimeout(questa.alt, 1000);
});

const leggi = (scheda) => lettura(scheda.id, async () => {
  if ((await chrome.tabs.get(scheda.id)).discarded) { await chrome.tabs.reload(scheda.id); await dorme(500); await schedaPronta(scheda.id); }      // messa a riposo dal browser
  let { f, voci } = await fonte(scheda.id);
  if (f.text.length < 20 && f.manca.size) { await schedaPronta(scheda.id); ({ f, voci } = await fonte(scheda.id)); }      // pagina cambiata: si legge quella aperta ora
  if (f.text.length < 20 && f.pdf) return;      // la pagina e' solo il visore di un PDF, gia' preso
  if (f.text.length < 20) { avvisa(leggendo.ferma ? "Lettura fermata." : "In questa pagina non c’è testo da leggere. Se è un PDF, aggiungerlo come file."); return; }
  tieni(f); if (leggendo.ferma) avvisa("Lettura fermata.");
  if (f.selezione) return;
  parti = []; aggiungiParti(voci, [], new Set());
});

$("#leggi-sezioni").addEventListener("click", async () => {
  const tab = fonti.findLast((f) => f.tab)?.tab;
  if (!tab) return;
  await lettura(tab, async () => {
    const inizio = (await chrome.tabs.get(tab)).url, coda = parti.filter((p) => p.on).sort((a, b) => b.scheda - a.scheda), fatte = new Set(coda.map(chiave)), perse = [];
    let ultima = null; perse.dietro = [];
    parti = parti.filter((p) => !p.on);
    while (coda.length && !leggendo.ferma) {
      const p = coda.shift(); leggo(p.nome);
      try {
        if (p.pdf) {
          const data = await esegui(tab, [p.frame], "pdf", p.pdf);
          if (!data) throw new Error("pdf");
          fonti.push({ kind: "PDF", titolo: nomeDelPdf(p.nome, data), name: `${p.nome}.pdf`, type: "application/pdf", data }); disegnaFonti();
          continue;
        }
        if (!(await premi(tab, p, p.frame))) {        // non c'e' piu' nella pagina: si riparte dall'inizio e si rifa' la strada
          await chrome.tabs.update(tab, { url: inizio }); await schedaPronta(tab); await dorme(800);
          for (const v of p.via) await premi(tab, v, v.frame);
          if (!(await premi(tab, p, p.frame))) throw new Error("non trovata");
        }
        const { f, voci } = await fonte(tab, [p.capo, p.nome].filter(Boolean).join(" · "));
        if (f.text.length < 20 || f.text === ultima) throw new Error("uguale a prima");
        ultima = f.text;
        f.parte = true; if (f.dietro) perse.dietro.push(p);
        if (!fonti.some((x) => x.text === f.text)) tieni(f);
        // le schede interne appena comparse sono parte di questa sezione; le altre voci nuove le sceglie il medico
        const nuove = voci.filter((v) => !fatte.has(chiave(v)) && !parti.some((x) => chiave(x) === chiave(v)));
        if (p.via.length < 2) for (const v of nuove.filter((x) => x.scheda)) { fatte.add(chiave(v)); coda.unshift({ ...v, via: [...p.via, p] }); }
        aggiungiParti(nuove.filter((x) => !x.scheda), [...p.via, p], fatte);
      } catch (err) { console.error("[Clin]", p.nome, err); perse.push(p); }
    }
    if ((await chrome.tabs.get(tab)).url !== inizio) await chrome.tabs.update(tab, { url: inizio });
    perse.push(...coda);
    for (const p of [...perse.dietro, ...perse]) parti.unshift({ ...p, on: false });
    if (perse.length) avvisa(`Parti non lette: ${perse.map((p) => p.nome).join(", ")}`);
  });
});

// il permesso di leggere le pagine arriva con l'installazione; se il browser o l'ospedale l'ha tolto, lo si richiede qui
const PAGINE = { origins: ["https://*/*", "http://*/*"] };
// solo finestre normali: la finestra della chat nascosta (popup) non e' mai «la pagina in vista»
const inVista = async () => { const w = await chrome.windows.getLastFocused({ windowTypes: ["normal"] }); return (await chrome.tabs.query({ active: true, windowId: w.id }))[0]; };
async function leggiQuesta() {
  // la richiesta parte prima di qualsiasi await: Chrome la accetta solo durante il clic (se il permesso c'e' gia', risponde si' e basta)
  const permesso = chrome.permissions.request(PAGINE).catch(() => false);
  const tab = await inVista();
  if (!(await permesso)) { avvisa("Senza il permesso del browser Clin non può leggere la pagina."); return; }
  if (tab) await leggi(tab);
}
$("#piu-pagina").addEventListener("click", leggiQuesta);
// il pulsante dice quale pagina leggera': segue la scheda in vista, senza leggerla
// alcuni siti caricano le righe solo se la scheda e' in vista: una pagina letta in secondo piano si completa appena ci si torna
function segnaPagina(tab) {
  const letta = Boolean(tab && fonti.some((f) => f.tab === tab.id && f.sito === tab.url));
  $("#pagina-ora").textContent = letta ? t("Già letta: toccare per rileggerla") : tab?.title || ""; $("#piu-pagina").classList.toggle("fatta", letta);
}
const aggiornaVista = async () => {
  const tab = await inVista().catch(() => null);
  segnaPagina(tab);
  mostraChat(tab);
  if (tab && !leggendo && schermo === "raccogli" && fonti.some((f) => f.dietro && !f.parte && f.tab === tab.id && f.sito === tab.url)) leggi(tab);
};
chrome.tabs.onActivated.addListener(aggiornaVista);
chrome.tabs.onUpdated.addListener((_, c) => { if (c.title || c.status === "complete") aggiornaVista(); });
chrome.windows.onFocusChanged.addListener(aggiornaVista);
aggiornaVista();

// questa chat: Clin acceso o in pausa, e l'ultima risposta dell'IA con i nomi veri (solo qui, la chat non la vede)
const SITI_CHAT = chrome.runtime.getManifest().content_scripts[0].matches.map((m) => new URL(m.replace(/\*$/, "")));
const suChat = (url) => { try { const u = new URL(url); return SITI_CHAT.some((m) => m.protocol === u.protocol && m.hostname === u.hostname); } catch (_) { return false; } };
let tabChat = null;
async function mostraChat(tab) {
  const chat = tab && suChat(tab.url) ? tab.id : null;
  if (chat !== tabChat) { tabChat = chat; $("#chat-out").hidden = true; }
  $("#chat").hidden = !chat;
  $("#piu-pagina").parentElement.hidden = Boolean(chat);      // una chat non e' la cartella del paziente: da li' non si legge
  if (chat) disegnaChat((await chrome.storage.local.get("attivo")).attivo !== false);
}
const disegnaChat = (on) => { $("#chat-on").checked = on; $("#chat-stato").textContent = on ? "Copre testi e file prima dell’invio" : "In pausa: testi e file passano in chiaro"; };
$("#chat-on").addEventListener("change", (e) => { disegnaChat(e.target.checked); send({ op: "toggle", attivo: e.target.checked }).catch(() => {}); });
$("#chat-risposta").addEventListener("click", async () => {
  const r = await chrome.tabs.sendMessage(tabChat, { target: "content", op: "ultima" }).catch(() => null);
  if (!r) { avvisa("Ricaricare la pagina della chat, poi riprovare."); return; }
  if (!r.testo?.trim()) { avvisa("Ancora nessuna risposta in questa chat."); return; }
  const v = await send({ op: "restore", text: r.testo }).catch(() => null);
  if (!v?.ok) { avvisa("Non riesco a rimettere i nomi: ricaricare la pagina e riprovare."); return; }
  avvisa(""); $("#chat-out .chat-testo").textContent = v.text; $("#chat-out").hidden = false;
});
$("#chat-copia").addEventListener("click", async () => {
  await navigator.clipboard.writeText($("#chat-out .chat-testo").textContent).then(() => avvisa("Copiato con i nomi veri."), () => avvisa("Copia non riuscita: selezionare il testo e copiarlo."));
});
$("#chat-dimentica").addEventListener("click", async () => {
  await send({ op: "forget" }).catch(() => {});
  if (tabChat) await chrome.tabs.sendMessage(tabChat, { target: "content", op: "dimentica" }).catch(() => {});
  $("#chat-out").hidden = true; avvisa("Segnaposto dimenticati.");
});

// altre schede aperte dello stesso sito: proposte da sole, una riga ciascuna
async function disegnaSchede() {
  const siti = [...new Set(fonti.filter((f) => f.sito).map((f) => permesso(f.sito)))], prese = new Set(fonti.map((f) => f.tab));
  const tabs = siti.length ? (await chrome.tabs.query({ url: siti }).catch(() => [])).filter((x) => !prese.has(x.id)).slice(0, 4) : [];
  $("#schede").hidden = !tabs.length;
  $("#schede").replaceChildren(...tabs.map((tab) => {
    const b = el("button", "voce"), n = el("b", "", tab.title || tab.url), testo = el("span");
    n.translate = false; b.type = "button"; testo.append(el("small", "", t("Altra scheda aperta")), n);
    b.append($("#piu-pagina .tondo").cloneNode(true), testo, $("#piu-pagina .piu").cloneNode(true));
    b.addEventListener("click", async () => { b.disabled = true; await leggi(tab); });
    return b;
  }));
}

// indirizzi o testo incollati: gli indirizzi si aprono in una scheda dietro e si leggono uno dopo l'altro, il testo e' una fonte
const INDIRIZZO = /^https?:\/\/\S+$/i;
async function incolla(testo, permessoChiesto) {
  const parti = testo.trim().split(/\s+/), indirizzi = parti.every((x) => INDIRIZZO.test(x)) ? parti : [];
  if (/^blob:/i.test(testo.trim())) { avvisa("È un collegamento temporaneo a un PDF: aprire la scheda del PDF e usare «Questa pagina», oppure scaricarlo e aggiungerlo come file."); return; }
  if (!indirizzi.length) {
    if (testo.trim().length < 20) { avvisa("Incollare un indirizzo che comincia con https:// oppure un testo più lungo."); return; }
    avvisa(""); fonti.push({ kind: "testo", incollato: true, titolo: testo.trim().split("\n")[0].slice(0, 70), text: testo.trim() }); disegnaFonti();
    return;
  }
  if (!(await permessoChiesto)) { avvisa("Senza il permesso del browser Clin non può leggere la pagina."); return; }
  for (const url of indirizzi) {
    while (leggendo) await dorme(300);
    const tab = await chrome.tabs.create({ url, active: false }).catch(() => null);
    if (!tab) { avvisa(`Indirizzo non valido: ${url}`); continue; }
    await schedaPronta(tab.id); await leggi(await chrome.tabs.get(tab.id));
  }
}
// la richiesta del permesso parte subito, durante il gesto: se c'e' gia', Chrome risponde si' e basta
const chiediPagine = () => chrome.permissions.request(PAGINE).catch(() => chrome.permissions.contains(PAGINE));
$("#indirizzo").addEventListener("paste", (e) => {
  const testo = e.clipboardData.getData("text"), dentro = $("#indirizzo").value;
  if (dentro.trim() || !testo.trim()) return;      // si sta scrivendo a mano: decide Invio
  e.preventDefault(); incolla(testo, chiediPagine());
});
$("#indirizzo").addEventListener("keydown", (e) => {
  if (e.key !== "Enter" || e.isComposing || !$("#indirizzo").value.trim()) return;
  e.preventDefault(); const testo = $("#indirizzo").value; $("#indirizzo").value = ""; incolla(testo, chiediPagine());
});

function tipoFile(f) {
  const n = f.name.toLowerCase();
  if (/\.(msg|eml|doc|rtf|txt|md)$/.test(n)) return "testo";
  if (/\.(jpe?g|png|heic|webp)$/.test(n)) return "foto";
  if (n.endsWith(".pdf")) return "PDF";
  if (/\.(docx|pptx)$/.test(n)) return "Word";
  return /\.(csv|tsv)$/.test(n) ? "tabella" : null;
}
const base64 = (file) => new Promise((ok, ko) => {
  const r = new FileReader();
  r.onload = () => ok(r.result.slice(r.result.indexOf(",") + 1)); r.onerror = () => ko(r.error);
  r.readAsDataURL(file);
});
async function aggiungiFile(lista) {
  for (const f of lista) {
    const kind = tipoFile(f);
    if (!kind) { avvisa(`Formato non supportato qui: ${f.name}`); continue; }
    if (f.size > MAX_FILE) { avvisa(`File oltre 35 MB: ${f.name}`); continue; }
    if (fonti.some((x) => x.name === f.name && x.peso === f.size)) { avvisa(`Già aggiunto: ${f.name}`); continue; }
    fonti.push({ kind, titolo: f.name, name: f.name, type: f.type, peso: f.size, data: await base64(f) });
  }
  disegnaFonti();
}
$("#piu-file").addEventListener("click", () => $("#file").click());
$("#file").addEventListener("change", async (e) => { const l = [...e.target.files]; e.target.value = ""; await aggiungiFile(l); });
addEventListener("dragover", (e) => { e.preventDefault(); document.body.classList.toggle("trascina", schermo === "raccogli"); });
addEventListener("dragleave", (e) => { if (!e.relatedTarget) document.body.classList.remove("trascina"); });
addEventListener("drop", (e) => {
  e.preventDefault(); document.body.classList.remove("trascina");
  if (schermo !== "raccogli") return;
  if (e.dataTransfer.files.length) aggiungiFile([...e.dataTransfer.files]);
  else if (e.dataTransfer.getData("text/uri-list")) incolla(e.dataTransfer.getData("text/uri-list").split("\n").filter((r) => r && !r.startsWith("#")).join("\n"), chiediPagine());      // un link trascinato da un'altra scheda
  else if (e.dataTransfer.getData("text/plain").trim()) incolla(e.dataTransfer.getData("text/plain"), chiediPagine());      // testo selezionato e trascinato
});
// Cmd+V fuori dai campi: file e foto copiati (anche una schermata) o testo vanno nel materiale del paziente
addEventListener("paste", (e) => {
  if (schermo !== "raccogli" || e.target.closest?.("input, textarea, [contenteditable]")) return;
  const file = [...e.clipboardData.files], testo = e.clipboardData.getData("text");
  if (file.length) { e.preventDefault(); aggiungiFile(file); }
  else if (testo.trim()) { e.preventDefault(); incolla(testo, chiediPagine()); }
});
for (const b of document.querySelectorAll(".idee button")) b.addEventListener("click", () => { $("#richiesta").value = b.textContent + (b.dataset.segue || ""); $("#richiesta").focus(); });

let esempioFile = null;    // esempio di stile scelto da un file
const conEsempio = () => $("#stile [value=si]").checked;
$("#piu-stile").addEventListener("click", () => { $(`#stile [value=${conEsempio() ? "no" : "si"}]`).checked = true; $("#stile").dispatchEvent(new Event("change")); });
// come in una chat: Invio manda, Maiuscolo+Invio va a capo
$("#richiesta").addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); $("#avanti").click(); } });
$("#stile").addEventListener("change", () => { $("#stile-si").hidden = !conEsempio(); avvisa(""); if (conEsempio()) $("#esempio").focus(); });
function disegnaEsempio() {
  if (esempioFile) avvisa("");
  $("#esempio").hidden = Boolean(esempioFile); $("#esempio-via").hidden = !esempioFile;
  $("#esempio-piu").textContent = esempioFile ? esempioFile.name : "Scegli un file"; $("#esempio-piu").translate = !esempioFile;
}
$("#esempio-piu").addEventListener("click", () => $("#esempio-file").click());
$("#esempio-via").addEventListener("click", () => { esempioFile = null; disegnaEsempio(); });
$("#esempio-file").addEventListener("change", async (e) => {
  const f = e.target.files[0]; e.target.value = "";
  if (!f) return;
  if (f.size > MAX_FILE) { avvisa(`File oltre 35 MB: ${f.name}`); return; }
  esempioFile = { kind: tipoFile(f), stile: true, name: f.name, type: f.type, data: await base64(f) };
  disegnaEsempio();
});

$("#avanti").addEventListener("click", () => {
  const aggiunta = !$("#torna-lettera").hidden;      // documenti in piu' per la lettera in corso: stessa conversazione
  const richiesta = $("#richiesta").value.trim() || (aggiunta ? t("Aggiorna il documento con questi nuovi dati.") : t("Lettera di dimissione")), esempio = $("#esempio").value.trim();
  if (!fonti.length && richiesta.length < 80) { leggiQuesta(); return; }      // nessuna fonte: si parte dalla pagina in vista
  if (!aggiunta && conEsempio() && !esempioFile && !esempio) { avvisa("Incollare l’esempio di stile o sceglierne il file, oppure toglierlo."); $("#esempio").focus(); return; }
  avvisa(""); if (!aggiunta) messaggi = [];
  $("#torna-lettera").hidden = true;
  // i ruoli scritti in testa valgono per tutto il materiale: il motore li riporta su ogni ricorrenza del nome
  const paziente = $("#chi").hidden ? "" : $("#paziente").value.trim(), utente = fonti.map((f) => f.utente).find((u) => u && persona(u) !== persona(paziente));
  copri([{ kind: "richiesta del medico", text: `${paziente && `Paziente: ${paziente}\n`}${utente ? `Operatore: ${utente}\n` : ""}\n${richiesta}`.trim() },
         ...fonti.map(({ kind, text, sezione, data, name, type }) => (text ? { kind, text: (sezione ? `Sezione: ${sezione}\n` : "") + text } : { kind, data, name, type })),
         ...(aggiunta || !conEsempio() ? [] : esempioFile ? [esempioFile] : [{ kind: "esempio di stile", text: esempio }])]);
});

// ---------------------------------------------------------------- 2. copri e controlla
// diretto: una modifica chiesta dalla lettera. Se non porta dati nuovi parte subito e la lettera resta in vista
async function copri(items, diretto = false) {
  lascia();
  rev = { job: crypto.randomUUID(), ms: 0, contato: false, items, keep: new Set(), chiari: new Map(), add: [], prima: true, diretto };
  if (diretto) inCorso(true); else attesa("Copro i dati personali…", "Il lavoro avviene su questo computer.", false);
  await ricopri();
}
// solo conteggi, e solo con l'account della struttura (decide background.js)
function conta(v, esito, allarmi = 0) {
  const dati = v.items.filter((i) => !i.stile && !["richiesta del medico", "esempio di stile"].includes(i.kind)), tipi = new Set(dati.map((i) => (i.kind.startsWith("bozza") ? "testo" : i.kind)));
  send({ op: "uso", evento: { funzione: messaggi.length ? "modifica" : "scrittura", formato: tipi.size > 1 ? "misto" : [...tipi][0] || "testo", sistema: sistemaUso(), esito,
    documenti: dati.length, coperti: new Set((v.r?.found || []).map((f) => f[0])).size, aggiunti: v.add.length, scoperti: v.chiari.size, allarmi, durata: v.ms } }).catch(() => {});
  v.contato = esito !== "errore";
}
function lascia() {
  if (rev) { if (!rev.contato) conta(rev, "annullato"); send({ op: "release", job: rev.job }).catch(() => {}); }
  rev = null;
}

let giro = 0;
async function ricopri() {
  const mio = ++giro, v = rev, inizio = Date.now();
  $("#testo").classList.add("aggiorna"); $("#scrivi").disabled = true;
  const review = { keep: [...v.keep], add: v.add, labels: {} };
  let r = await send({ op: "anonymize", job: v.job, items: v.prima ? v.items : undefined, review }).catch((e) => ({ error: String(e) }));
  if (r?.error === "job-missing") r = await send({ op: "anonymize", job: v.job, items: v.items, review }).catch((e) => ({ error: String(e) }));
  if (mio !== giro || rev !== v) return;
  $("#testo").classList.remove("aggiorna");
  if (!r?.ok) {
    console.error("[Clin]", r?.error);
    const torna = messaggi.length ? "lettera" : "raccogli";
    conta(v, "errore"); v.contato = true;
    lascia(); inCorso(false); mostra(torna);
    avvisa("Non sono riuscito a leggere il materiale. Nulla è stato inviato.");
    porta();
    return;
  }
  r.text = ordina(r.text); v.r = r;
  if (v.prima) v.ms = Date.now() - inizio;
  // modifica senza codici nuovi ne' frasi da guardare: l'ok e' l'invio della richiesta, nulla di nuovo da controllare
  const gia = new Set(messaggi.map((m) => m.content).join("\n").match(CODICE));
  if (v.prima && v.diretto && !(r.text.match(CODICE) || []).some((c) => !gia.has(c)) && !r.indizi?.length) { v.prima = false; invia(true); return; }
  if (v.prima) { inCorso(false); mostra("controlla"); }
  disegnaControllo();
  v.prima = false;
  // un elenco di pazienti non va all'IA per sbaglio: lo decide il medico
  const n = v.molti ? 0 : quantiPazienti(r.text);
  $("#molti").hidden = n < 3; $("#molti-t").textContent = `Sembrano esserci ${n} pazienti`;
  $("#scrivi").disabled = n >= 3;
}
$("#molti-ok").addEventListener("click", () => { rev.molti = true; $("#molti").hidden = true; $("#scrivi").disabled = false; });

function disegnaControllo() {
  const { r, prima: anima, chiari } = rev, gruppi = new Map();
  for (const [ph, vero] of r.found) gruppi.set(ph, (gruppi.get(ph) || new Set()).add(vero));
  $("#conta").textContent = gruppi.size === 1 ? "Ne ho coperto 1: un clic lo lascia in chiaro." : `Ne ho coperti ${gruppi.size}: un clic su uno lo lascia in chiaro.`;
  // il testo esatto che ricevera' l'IA
  const box = $("#testo"), fermo = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const alto = box.parentElement.scrollTop;
  box.replaceChildren();
  let da = 0, n = 0;
  // «### Documento 2 (pagina)» serve all'IA per separare i documenti: qui si vede come un titoletto, «Pagina»
  const testo = (x) => x.split(/^### Documento \d+ \((.+)\)\n?/m).forEach((p, i) =>
    box.append(i % 2 ? el("b", "sezione", p[0].toUpperCase() + p.slice(1)) : p));
  for (const m of r.text.matchAll(CODICE)) {
    testo(r.text.slice(da, m.index));
    da = m.index + m[0].length;
    const b = el("button", "ph"), vero = gruppi.get(m[0])?.values().next().value;
    b.type = "button"; b.dataset.ph = m[0];
    // passandoci sopra si vede subito che cosa c'e' sotto (la nuvoletta e' solo qui, nella barra)
    if (vero) { b.dataset.vero = vero; b.setAttribute("aria-label", `${m[0]}: ${vero} · ${t("clic per lasciarlo in chiaro")}`); }
    if (anima && vero && !fermo && n < 60) {       // oltre i primi 60 non si vede: gia' coperti
      b.classList.add("anima"); b.style.setProperty("--d", `${0.25 + n++ * 0.05}s`);
      const s = el("span", "vero", vero); s.setAttribute("aria-hidden", "true");
      b.append(s, el("span", "codice", m[0]));
      b.lastChild.addEventListener("animationend", () => { b.classList.remove("anima"); b.textContent = m[0]; }, { once: true });
    } else b.textContent = m[0];
    box.append(b);
  }
  testo(r.text.slice(da));
  box.parentElement.scrollTop = anima ? 0 : alto;

  const riga = (ph, veri, on) => {
    const lab = el("label", on ? "" : "chiaro"), d = el("div"), b = el("b", "", [...veri].join(" · ")), sw = el("input", "sw");
    b.translate = false; sw.type = "checkbox"; sw.checked = on;
    sw.addEventListener("change", () => (sw.checked ? copriDiNuovo(ph) : scopri(ph, veri)));
    const c = el("code", "", on ? ph : "in chiaro"); if (on) c.translate = false;
    d.append(b, c);
    lab.append(d, sw);
    return lab;
  };
  $("#dati").replaceChildren(...[...chiari].filter(([ph]) => !gruppi.has(ph)).map(([ph, veri]) => riga(ph, veri, false)),
    ...[...gruppi].map(([ph, veri]) => riga(ph, veri, true)));
  if (!gruppi.size && !chiari.size) $("#dati").append(el("p", "nota", "Nessun dato personale riconosciuto."));
  $("#indizi").hidden = !r.indizi.length;
  $("#indizi ul").replaceChildren(...r.indizi.map((i) => {
    const li = el("li"), d = el("div"), frase = el("span", "", i.testo);
    frase.translate = false; d.append(frase, el("small", "", i.tipo)); li.append(d);
    if (!i.testo.match(CODICE)) { const b = el("button", "b", "Copri"); b.type = "button"; b.addEventListener("click", () => aggiungi(i.testo)); li.append(b); }
    return li;
  }));
  $("#note-motore").hidden = !r.notes.length; $("#note-motore").textContent = r.notes.map(t).join(" ");
  destinazione();
}
function scopri(ph, veri) { rev.chiari.set(ph, veri); for (const v of veri) rev.keep.add(v); rev.add = rev.add.filter((a) => ![...veri].some((v) => v.toLowerCase() === a.toLowerCase())); ricopri(); }
function copriDiNuovo(ph) { for (const v of rev.chiari.get(ph) || []) rev.keep.delete(v); rev.chiari.delete(ph); ricopri(); }
function aggiungi(parola) {
  parola = parola.replace(/\s+/g, " ").trim();
  if (!rev || parola.length < 2 || parola.match(CODICE)) return;
  for (const [ph, veri] of rev.chiari) if ([...veri].some((v) => v.toLowerCase() === parola.toLowerCase())) { copriDiNuovo(ph); return; }
  rev.add.push(parola);
  ricopri();
}
$("#testo").addEventListener("click", (e) => {
  const ph = e.target.closest(".ph")?.dataset.ph;
  if (!ph || String(getSelection()).trim().length > 1) return;
  const veri = new Set(rev.r.found.filter((f) => f[0] === ph).map((f) => f[1]));
  if (veri.size) scopri(ph, veri);
});
const sel = $("#copri-sel");
$("#testo").addEventListener("mouseup", () => setTimeout(() => {
  const s = getSelection(), testo = String(s).trim();
  if (testo.length < 2 || testo.length > 80 || !s.rangeCount) { sel.hidden = true; return; }
  const r = s.getRangeAt(0).getBoundingClientRect();
  sel.dataset.parola = testo; sel.hidden = false;
  sel.style.left = `${Math.max(8, Math.min(innerWidth - sel.offsetWidth - 8, r.left))}px`;
  sel.style.top = `${Math.min(innerHeight - 48, r.bottom + 6)}px`;
}));
$(".vista").addEventListener("scroll", () => { sel.hidden = true; });
sel.addEventListener("click", () => { sel.hidden = true; aggiungi(sel.dataset.parola); getSelection().removeAllRanges(); });
// doppio clic su una parola: la si copre subito, senza passare dal tasto
$("#testo").addEventListener("dblclick", (e) => {
  const testo = String(getSelection()).trim().replace(/^[^\p{L}\p{N}]+|[^\p{L}\p{N}]+$/gu, "");
  if (e.target.closest(".ph") || testo.length < 2) return;
  sel.hidden = true; aggiungi(testo); getSelection().removeAllRanges();
});
$("#aggiungi").addEventListener("submit", (e) => { e.preventDefault(); aggiungi($("#parola").value); $("#parola").value = ""; });
for (const b of document.querySelectorAll(".seg button")) b.addEventListener("click", () => {
  for (const x of b.parentElement.children) {
    x.setAttribute("aria-selected", String(x === b));
    $(`#${x.dataset.v}`).hidden = x !== b;
  }
  sel.hidden = true;
});
$("#indietro").addEventListener("click", () => { lascia(); mostra(messaggi.length ? "lettera" : "raccogli"); });

// ---------------------------------------------------------------- 3. scrivi
// due strade: una chat del browser, con l'account del medico, oppure l'IA collegata nelle impostazioni
let chat = null, motore = localStorage.getItem("motore") || "";
const inChat = () => !gestita && Boolean(CHAT[motore]);
const sistemaUso = () => (inChat() ? motore : pronta() ? sistema(conf) : "nessuno");
// la riga sotto l'invio e' solo un avviso: chi scrive si cambia dal badge sopra la richiesta
$("#opzioni summary").addEventListener("click", (e) => e.preventDefault());
function disegnaMotori() {
  if (!CHAT[motore] && motore !== "collegata") motore = conf ? "collegata" : "chatgpt";
  $("#motori").hidden = gestita;
  const voci = [...Object.entries(CHAT).map(([k, v]) => [k, v.nome]), ["collegata", conf && pronta() ? nomeIA() : "Altra IA"]];
  $("#motori").replaceChildren($("#motori legend"), ...voci.map(([k, n]) => {
    const l = el("label"), i = el("input"), s = el("span", "", n);
    i.type = "radio"; i.name = "motore"; i.value = k; i.checked = k === motore;
    i.addEventListener("change", () => { motore = k; localStorage.setItem("motore", k); destinazione(); });
    l.append(i, s);
    return l;
  }));
}
const pronta = () => Boolean(conf?.url && (inLocale(conf.url) || conf.chiave));   // chiave non ricordata: va reinserita
const nomeIA = () => (conf.tipo === "compatibile" ? new URL(conf.url).hostname : TIPI[conf.tipo].nome);
function destinazione() {
  const riga = $("#destino");
  disegnaMotori();
  if (inChat()) {
    riga.textContent = `Questo testo viene spedito all’IA che hai scelto (${CHAT[motore].nome}) per l’elaborazione. Verifica che non ci siano dati sensibili residui in vista.`;
    $("#scrivi").textContent = `Ok, può andare a ${CHAT[motore].nome}`;
    return;
  }
  riga.textContent = !pronta() ? "Prima scegliere l’IA che scrive."
    : inLocale(conf.url) ? "Scrive un’IA su questo computer: il testo non esce." : `Questo testo viene spedito all’IA che hai scelto (${nomeIA()}) per l’elaborazione. Verifica che non ci siano dati sensibili residui in vista.`;
  $("#scrivi").textContent = pronta() ? "Ok, può andare all’IA" : "Scegli l’IA";
}
// la lettera resta in vista, sbiadita, mentre l'IA la modifica
function inCorso(si, chi = "") {
  $("#lettera").classList.toggle("aggiorna", si); $("#cambia").disabled = si;
  if (si) $("#resta").textContent = chi ? `${chi} modifica il documento…` : "Copro i dati personali…"; else resta();
  // sopra la richiesta: chi sta lavorando adesso, con il segno della chat
  const l = $("#lavora"); l.hidden = !si;
  l.querySelector(".scritta").textContent = chi ? `Clin sta usando ${chi}` : "Clin copre i dati personali";
  l.querySelector(".logo").innerHTML = chi && LOGO[motore] ? LOGO[motore] : "";
}
// sopra la richiesta, un piccolo segno: chi scrivera' il documento (scelto nelle impostazioni); cliccandolo si cambia
const TONDO = '<svg viewBox="0 0 24 24" class="i"><path d="M12 4.5l1.9 5.6 5.6 1.9-5.6 1.9L12 19.5l-1.9-5.6L4.5 12l5.6-1.9z"/></svg>';
function motoreQui() {
  const nome = inChat() ? CHAT[motore].nome : pronta() ? nomeIA() : "", b = $("#motore-qui");
  b.querySelector(".nome").textContent = nome ? `Scrive ${nome}` : "Scegli chi scrive";
  b.querySelector(".logo").innerHTML = inChat() ? LOGO[motore] : TONDO;
  b.classList.toggle("vuoto", !nome); b.hidden = gestita;
}
$("#motore-qui").addEventListener("click", () => $("#apri-ia").click());
$("#scrivi").addEventListener("click", () => invia(false));
async function invia(inLettera) {
  const qui = inChat();
  if (!qui && !pronta()) { $("#apri-ia").click(); return; }
  if (!qui && !(await chrome.permissions.request({ origins: [permesso(conf.url)] }).catch(() => false))) return;
  const inizio = Date.now(), v = rev, giri = [...messaggi, { role: "user", content: v.r.text }];
  $("#mostra-chat").hidden = true;
  ferma = new AbortController();
  const chi = qui ? CHAT[motore].nome : nomeIA();
  const aSchermo = () => { attesa(qui ? `Apro ${chi}` : `${chi} scrive…`, "Legge solo i codici, mai i nomi.", true); tappa(qui ? 0 : 1, [`Apro ${chi}`, "Scrive il documento", "Rimetto i nomi e i dati veri"]); };
  if (inLettera) inCorso(true, chi); else aSchermo();
  try {
    if (qui && (chat?.tipo !== motore || !messaggi.length)) chat = { tipo: motore, tab: chat?.tab };   // documento nuovo, conversazione nuova, stessa finestra
    const { testo: risposta, avviso } = qui ? await scriviInChat(chat, giri, ferma.signal, (n) => {
      try { filo.postMessage(chat.tab); } catch (_) {}      // filo caduto: lega() lo rimanda quando si ricollega
      const fuori = n === "accesso";
      if (fuori && inLettera) { inLettera = false; inCorso(false); aSchermo(); }      // serve l'accesso: lo si dice a schermo intero
      if (inLettera) return;
      $("#attesa-t").textContent = fuori ? `Fare l’accesso a ${chi}` : `${chi} scrive…`;
      $("#attesa-s").textContent = fuori ? "Non è ancora partito nulla. Entrare nella finestra che si è aperta: poi Clin la richiude e prosegue da solo." : "Legge solo i codici, mai i nomi.";
      if (!fuori) tappa(n);
    })
      : await scrivi(conf, giri, ferma.signal);
    tappa(2);
    const { testo, note, intera } = dividi(risposta);
    const esito = controlla(testo, giri.filter((m) => m.role === "user").map((m) => m.content).join("\n\n"));
    const codici = [...new Set(testo.match(CODICE))];
    const r = await send({ op: "restore", text: testo }), voci = await send({ op: "restore", text: codici.join("\n") });
    const punti = note.length ? await send({ op: "restore", text: note.join("\n") }) : { ok: true, text: "" };
    if (!r?.ok || !voci?.ok || !punti?.ok) throw new Error("Non sono riuscito a rimettere i nomi nella bozza.");
    if (rev !== v) return;
    if (!testo) throw new Error(punti.text ? `L’IA non ha scritto il documento: ${punti.text}` : "L’IA non ha scritto il documento. Controllare i dati raccolti e riprovare.");
    v.ms += Date.now() - inizio;
    conta(v, "ok", esito.esempio.length + esito.inventati.length + esito.numeri.length);
    messaggi = [...giri, { role: "assistant", content: risposta }];
    lascia();
    disegnaLettera(r.text, codici, voci.text.split("\n"), esito, avviso || (intera ? "" : "La lettera è stata interrotta prima della fine: è incompleta."), punti.text.split("\n").filter(Boolean));
  } catch (err) {
    if (rev !== v) return;
    inCorso(false); disegnaControllo(); mostra("controlla");
    if (err.name !== "AbortError") { conta(v, "errore"); avvisa(err.message); $("#mostra-chat").hidden = !(qui && chat?.tab); }
  } finally { ferma = null; }
}
// la chat lavora nascosta: la si guarda solo se qualcosa non va
$("#mostra-chat").addEventListener("click", () => apriChat(chat).catch(() => avvisa("La finestra della chat è stata chiusa: riprovare.")));
// chiudendo la barra si chiude anche la sua finestra della chat (la conversazione resta nell'account): lo fa background.js
// quando cade questo filo. Una chiamata nella chiusura della pagina non arriva a Chrome. Se dorme il service worker si ricollega
let filo;
const lega = () => { filo = chrome.runtime.connect({ name: "chat-nascosta" }); filo.onDisconnect.addListener(() => { void chrome.runtime.lastError; setTimeout(lega, 300); }); if (chat?.tab) filo.postMessage(chat.tab); };
lega();
$("#ferma").addEventListener("click", () => {
  if (ferma) { ferma.abort(); return; }
  giro++; lascia(); mostra(messaggi.length ? "lettera" : "raccogli");
});

// sotto il titolo niente, tranne mentre l'IA lavora (lo scrive inCorso); i punti da completare restano evidenziati nel testo
function resta() { $("#resta").textContent = ""; }
$("#lettera").addEventListener("input", resta);
$("#lettera").addEventListener("click", (e) => { const m = e.target.closest(".manca"); if (m) getSelection().selectAllChildren(m); });

function disegnaLettera(testo, codici, voci, esito, avviso, punti) {
  mostra("lettera"); inCorso(false);
  // niente scheda «Da verificare»: le note dell'IA restano solo nel DOM, per le prove (shortcut: non si vedono, rimetterle se servono)
  $("#punti ul").replaceChildren(...punti.map((x) => el("li", "", x)));
  const veri = voci.filter((v, i) => v && v !== codici[i]);
  const fuori = /[.*+?^${}()|[\]\\]/g, box = $("#lettera");
  // nomi rimessi (sottolineati) e numeri che nel materiale non ci sono (da verificare)
  const pezzi = [...veri.sort((a, b) => b.length - a.length).map((v) => v.replace(fuori, "\\$&")), "\\[[^\\]\\n]{3,}\\]", "\\d+(?:[.,]\\d+)*"];
  const rx = new RegExp(pezzi.join("|"), "g"), noti = new Set(veri), dubbi = new Set(esito.numeri);
  box.replaceChildren();
  let da = 0;
  for (const m of testo.matchAll(rx)) {
    const nome = noti.has(m[0]), dubbio = m[0][0] === "[" || dubbi.has(m[0].replace(/,/g, "."));
    if (!nome && !dubbio) continue;
    box.append(testo.slice(da, m.index), el("mark", nome ? "" : m[0][0] === "[" ? "dubbio manca" : "dubbio", m[0]));
    da = m.index + m[0].length;
  }
  box.append(testo.slice(da));
  box.parentElement.scrollTop = 0;
  bozza = box.innerText; resta(); $("#excel").hidden = !csv(testo);
  const righe = [];
  if (avviso) righe.push(avviso);
  if (esito.esempio.length) righe.push("Attenzione: contiene dati del paziente dell’esempio.");
  if (esito.inventati.length) righe.push("L’IA ha usato codici che non esistono: verificare i punti evidenziati.");
  if (esito.numeri.length) righe.push(`Numeri non trovati nel materiale: ${esito.numeri.join(" · ")}`);
  $("#allarmi").replaceChildren(...righe.map((r) => el("li", "", r)));
}

$("#modifica").addEventListener("submit", (e) => {
  e.preventDefault();
  const testo = $("#cambia").value.trim(), ora = $("#lettera").innerText;
  if (!testo) return;
  $("#cambia").value = "";
  // se il medico ha corretto la bozza, la versione corretta torna all'IA (di nuovo coperta e controllata)
  copri([{ kind: "richiesta del medico", text: testo }, ...(ora !== bozza ? [{ kind: "bozza corretta dal medico", text: ora }] : [])], true);
});
// altri documenti per la stessa lettera: la raccolta riparte vuota, la conversazione con l'IA resta
$("#aggiungi-doc").addEventListener("click", () => {
  fonti = []; $("#richiesta").value = ""; disegnaFonti(); $("#torna-lettera").hidden = false; mostra("raccogli");
});
$("#torna-lettera").addEventListener("click", () => { $("#torna-lettera").hidden = true; mostra("lettera"); });
$("#excel").addEventListener("click", () => {
  const dati = csv($("#lettera").innerText);
  if (!dati) { avvisa("Il testo non è più una tabella: righe con le colonne separate da «|»."); return; }
  const a = el("a"); a.href = URL.createObjectURL(new Blob([dati], { type: "text/csv" })); a.download = "clin-tabella.csv"; a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 2000);
});
$("#copia").addEventListener("click", async () => {
  await navigator.clipboard.writeText($("#lettera").innerText);
  $("#copia").textContent = "Copiato";
  setTimeout(() => { $("#copia").textContent = "Copia"; }, 1600);
});
// nuovo paziente: si dimentica tutto di questo (documenti, dati coperti, bozza, conversazione), dopo una conferma
$("#nuovo-paziente").addEventListener("click", () => {
  if (!(fonti.length || messaggi.length || bozza)) { $("#nuova").click(); return; }
  $("#nuovo-chiedi").hidden = !$("#nuovo-chiedi").hidden; if (!$("#nuovo-chiedi").hidden) $("#nuovo-no").focus();
});
$("#nuovo-no").addEventListener("click", () => { $("#nuovo-chiedi").hidden = true; });
$("#nuovo-si").addEventListener("click", () => { $("#nuovo-chiedi").hidden = true; $("#nuova").click(); });
document.addEventListener("keydown", (e) => { if (e.key === "Escape") $("#nuovo-chiedi").hidden = true; });
$("#nuova").addEventListener("click", () => {
  fonti = []; pazienteMio = false; parti = []; messaggi = []; bozza = null; lascia(); $("#torna-lettera").hidden = true;
  $("#lettera").replaceChildren(); $("#testo").replaceChildren(); $("#dati").replaceChildren();
  $("#richiesta").value = $("#esempio").value = ""; esempioFile = null; disegnaEsempio(); $("#stile [value=no]").checked = true; $("#stile-si").hidden = true; $("#schede").hidden = true;
  disegnaFonti(); disegnaParti(); mostra("raccogli");
});

// ---------------------------------------------------------------- IA che scrive
// Indirizzo e modello restano in localStorage dell'estensione (i siti non lo vedono); la chiave solo se richiesto,
// altrimenti nella memoria del browser fino alla chiusura. La struttura puo' imporre tutto con i criteri di Chrome.
async function carica() {
  const { ia, piattaforma } = await chrome.storage.managed.get(["ia", "piattaforma"]).catch(() => ({}));
  if (piattaforma) { $("#conto-url").value = piattaforma; $("#conto-r-url").hidden = true; }
  if (await clinAccesso.serve()) { $("#conto-url").value = (await clinAccesso.configura()).servizio; $("#conto-r-url").hidden = true; }
  conto = (await chrome.storage.local.get("conto")).conto || null;
  if (ia?.tipo === "clin") { gestita = true; conf = { ...TIPI.clin, ...ia }; }
  else if (ia?.url && TIPI[ia.tipo]) {
    try { conf = { ...ia, url: indirizzo(ia.url) }; gestita = true; } catch (err) { console.error("[Clin] criteri:", err.message); }
  }
  if (!gestita) conf = JSON.parse(localStorage.getItem("ia") || "null");
  if (conf?.tipo === "clin") collegaClin();
  else if (conf && !conf.chiave) conf.chiave = (await chrome.storage.session.get("iaChiave")).iaChiave || "";
}
// il servizio Clin non ha una chiave da copiare: indirizzo e accesso sono quelli dell'account
function collegaClin() { conf = { ...conf, url: conto ? `${conto.url}/v1` : "", chiave: conto?.gettone || "" }; }
const tipoIA = () => $("#ia-tipo :checked").value;
// chiave API di un fornitore: lo si riconosce dalla chiave, poi si sceglie il modello dall'elenco
const FORNITORI = [
  [/^sk-ant-/, { tipo: "claude", url: "https://api.anthropic.com/v1", nome: "Anthropic" }],
  [/^AIza/, { tipo: "compatibile", url: "https://generativelanguage.googleapis.com/v1beta/openai", nome: "Google Gemini" }],
  [/^sk-/, { tipo: "compatibile", url: "https://api.openai.com/v1", nome: "OpenAI" }],
  [/^[A-Za-z0-9]{32}$/, { tipo: "compatibile", url: "https://api.mistral.ai/v1", nome: "Mistral" }],
];
const fornitore = (k) => FORNITORI.find(([re]) => re.test(k))?.[1];
let rilevato = null, attesaChiave;
$("#ia-chiave").addEventListener("input", () => {
  if (tipoIA() !== "chiave") return;
  clearTimeout(attesaChiave);
  attesaChiave = setTimeout(async () => {
    const k = $("#ia-chiave").value.trim(), f = fornitore(k), nota = $("#ia-nota");
    rilevato = f || null; $("#ia-modelli").replaceChildren();
    if (!k) { nota.textContent = NOTE.chiave; return; }
    if (!f) { nota.textContent = "Chiave non riconosciuta: per altri fornitori scegliere «IA dell’ospedale o servizio compatibile»."; return; }
    $("#ia-url").value = f.url; nota.textContent = `Chiave ${f.nome}: cerco i modelli…`;
    const nomi = await modelli({ tipo: f.tipo, url: f.url, chiave: k }).catch(() => null);
    if ($("#ia-chiave").value.trim() !== k) return;
    if (!nomi) { nota.textContent = `Chiave ${f.nome}, ma il fornitore non risponde o non la accetta.`; return; }
    const lista = nomi.map((n) => n.replace(/^models\//, ""));
    $("#ia-modelli").replaceChildren(...lista.map((n) => { const o = el("option"); o.value = n; return o; }));
    if (!lista.includes($("#ia-modello").value)) $("#ia-modello").value = "";
    nota.textContent = `Chiave ${f.nome}: ${lista.length} modelli. Sceglierne uno qui sotto.`; $("#ia-modello").focus();
  }, 500);
});
const NOTE = {
  chiave: "Incollare la chiave: Clin riconosce il fornitore e mostra i modelli. Serve un account professionale, non l’abbonamento alla chat.",
  clin: "Gemini su Google Cloud, con elaborazione solo nell’Unione europea. Serve l’account Clin della struttura.",
  claude: "Con la chiave API di un account professionale, non con l’abbonamento alla chat.",
  compatibile: "L’indirizzo finisce di solito con /v1. Va bene anche un modello installato in ospedale, se raggiungibile in https.",
  locale: "Il testo non esce dal computer. I modelli piccoli sbagliano di più: controllare con attenzione.",
};
// le chat del browser nella stessa scelta: «chat-gemini». Si apre il sito in una scheda per l'accesso, poi scrive
// nella sua finestra ridotta a icona, con lo stesso accesso
// segni semplici, nei colori di ciascun servizio (disegnati qui: nessuna immagine scaricata dai siti)
const LOGO = {
  chatgpt: '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="11" fill="#0d0d0d"/><path d="M12 5.5l5.6 3.25v6.5L12 18.5l-5.6-3.25v-6.5z" fill="none" stroke="#fff" stroke-width="1.6" stroke-linejoin="round"/><path d="M12 5.5v6.5l5.6 3.25M12 12l-5.6 3.25" fill="none" stroke="#fff" stroke-width="1.6"/></svg>',
  gemini: '<svg viewBox="0 0 24 24"><defs><linearGradient id="lg-gem" x1="0" y1="1" x2="1" y2="0"><stop offset="0" stop-color="#1c7ef6"/><stop offset=".55" stop-color="#7b6cf6"/><stop offset="1" stop-color="#e3708b"/></linearGradient></defs><path d="M12 1.5c.7 5.6 4.9 9.8 10.5 10.5-5.6.7-9.8 4.9-10.5 10.5C11.3 16.9 7.1 12.7 1.5 12 7.1 11.3 11.3 7.1 12 1.5z" fill="url(#lg-gem)"/></svg>',
  claude: '<svg viewBox="0 0 24 24"><g stroke="#d97757" stroke-width="2.4" stroke-linecap="round"><path d="M12 2.5v19M2.5 12h19M5.3 5.3l13.4 13.4M18.7 5.3L5.3 18.7"/></g></svg>',
  copilot: '<svg viewBox="0 0 24 24"><defs><linearGradient id="lg-cop" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#2f8cf0"/><stop offset="1" stop-color="#18b9a3"/></linearGradient><linearGradient id="lg-cop2" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#f6a93b"/><stop offset="1" stop-color="#e8467c"/></linearGradient></defs><rect x="2" y="3" width="12" height="18" rx="5" fill="url(#lg-cop)"/><rect x="10" y="3" width="12" height="18" rx="5" fill="url(#lg-cop2)" opacity=".92"/></svg>',
  mistral: '<svg viewBox="0 0 24 24"><g><rect x="3" y="3" width="4" height="4" fill="#ffd800"/><rect x="17" y="3" width="4" height="4" fill="#ffd800"/><rect x="3" y="7" width="8" height="4" fill="#ffaf00"/><rect x="13" y="7" width="8" height="4" fill="#ffaf00"/><rect x="3" y="11" width="18" height="4" fill="#ff8205"/><rect x="3" y="15" width="4" height="4" fill="#fa500f"/><rect x="10" y="15" width="4" height="4" fill="#fa500f"/><rect x="17" y="15" width="4" height="4" fill="#fa500f"/><rect x="1" y="19" width="8" height="3" fill="#e10500"/><rect x="15" y="19" width="8" height="3" fill="#e10500"/></g></svg>',
};
// l'icona del sito come la conserva Chrome, se c'e': quella generica (il globo) non vale
const favicon = (url) => new Promise((ok) => { const i = new Image(); i.onload = () => { const c = document.createElement("canvas"); c.width = c.height = 32; c.getContext("2d").drawImage(i, 0, 0, 32, 32); ok(c.toDataURL()); }; i.onerror = () => ok(null); i.src = `/_favicon/?pageUrl=${encodeURIComponent(url)}&size=64`; });
const generica = favicon("https://clin.invalid/");
const icona = async (url) => { const [f, g] = await Promise.all([favicon(url), generica]); return f && f !== g ? f : null; };
const griglia = el("div", "griglia");
griglia.append(...Object.entries(CHAT).map(([k, v]) => {
  const l = el("label", "tessera-ia"), i = el("input"), s = el("span", "logo"); l.classList.add("scelta");
  i.type = "radio"; i.name = "tipo"; i.value = `chat-${k}`;
  // il logo vero: l'icona del sito che Chrome conserva gia' (nessun collegamento ai siti); se manca, il segno disegnato
  s.innerHTML = LOGO[k];
  icona(v.url).then((src) => { if (src) { const img = el("img"); img.alt = ""; img.src = src; s.replaceChildren(img); } });
  l.append(i, s, el("b", "", v.nome)); return l;
}));
$("#ia-tipo").prepend(el("p", "sotto", "Una chat nel browser, con il tuo account"), griglia);
griglia.after($("#ia-r-chat"));      // lo stato dell'accesso subito sotto i segni delle chat
let schedaChat = null, guardiaChat = null;
async function statoChat(k, apri) {
  const nome = CHAT[k].nome, stato = $("#ia-chat-stato");
  clearInterval(guardiaChat);
  // nella finestra della barra: altrimenti Chrome puo' aprirla in quella della chat, ridotta a icona
  if (apri) schedaChat = await chrome.tabs.create({ url: CHAT[k].url, active: true, windowId: (await chrome.windows.getCurrent()).id }).catch(() => null);
  const prova = async () => {
    if (schermo !== "ia" || tipoIA() !== `chat-${k}`) { clearInterval(guardiaChat); return; }
    const t = schedaChat && await chrome.tabs.get(schedaChat.id).catch(() => null);
    const ok = t && new URL(t.url || t.pendingUrl || CHAT[k].url).hostname === new URL(CHAT[k].url).hostname
      && (await chrome.tabs.sendMessage(t.id, { target: "content", op: "ci-sei" }).catch(() => null))?.pronta;
    stato.textContent = ok ? `Accesso fatto: ${nome} è collegato.` : t ? `Fai l’accesso a ${nome} nella scheda che si è aperta.` : `Apri ${nome} e fai l’accesso con il tuo account.`;
    stato.classList.toggle("bene", Boolean(ok));
  };
  $("#ia-chat-apri").textContent = `Apri ${nome}`;
  await prova(); guardiaChat = setInterval(prova, 1500);
}
$("#ia-chat-apri").addEventListener("click", () => statoChat(tipoIA().slice(5), true));
function disegnaIA(tipo, cambio) {
  if (tipo === "claude" || (tipo === "compatibile" && conf?.tipo === tipo && fornitore(conf.chiave || "")?.url === conf.url)) tipo = "chiave";      // salvata con una chiave
  const chat = tipo.startsWith("chat-") && tipo.slice(5);
  $(`#ia-tipo [value=${tipo}]`).checked = true;
  $("#ia-r-chat").hidden = !chat; $("#ia-salva").textContent = chat ? `Usa ${CHAT[chat].nome}` : "Prova e salva";
  // con una chat tutto sta sotto i suoi segni: stato, «Apri», «Indietro» e «Usa»; con le altre IA i tasti tornano in fondo
  const tasti = $("#ia-salva").parentElement, prova = $("#ia-prova");
  if (chat) $("#ia-r-chat").append(tasti); else $("#ia-esito").after(tasti, prova);
  prova.hidden = Boolean(chat);
  if (chat) {
    $("#ia-nota").textContent = "Clin scrive nella chat in una finestra ridotta a icona e mostra qui la risposta. La conversazione resta, pseudonimizzata, nella cronologia dell’account.";
    for (const s of ["url", "chiave", "ricorda", "modello", "dpa"]) $(`#ia-r-${s}`).hidden = true;
    $("#conto").open = Boolean(conto); $("#ia-campi").disabled = gestita; $("#ia-gestita").hidden = !gestita; $("#ia-esito").hidden = true;
    statoChat(chat, cambio);
    return;
  }
  const salvata = conf && (conf.tipo === tipo || (tipo === "chiave" && fornitore(conf.chiave || "")));
  const c = salvata && !cambio ? conf : { ...(TIPI[tipo] || { url: "", modello: "" }), chiave: "" };
  rilevato = tipo === "chiave" && salvata && !cambio ? fornitore(conf.chiave || "") : null;
  $("#ia-nota").textContent = NOTE[tipo];
  $("#ia-url").value = c.url; $("#ia-modello").value = c.modello; $("#ia-chiave").value = c.chiave || "";
  $("#ia-ricorda").checked = Boolean(c.ricorda); $("#ia-dpa").checked = Boolean(c.dpa);
  $("#ia-r-url").hidden = tipo === "chiave" || tipo === "clin"; $("#ia-r-modello").hidden = tipo === "clin";
  for (const s of ["chiave", "ricorda", "dpa"]) $(`#ia-r-${s}`).hidden = tipo === "locale" || tipo === "clin";
  $("#conto").open = tipo === "clin" || Boolean(conto);
  $("#conto-dentro").hidden = !conto; $("#conto-fuori").hidden = Boolean(conto);
  if (conto) $("#conto-chi").textContent = [conto.nome, conto.struttura].filter(Boolean).join(" · ");
  $("#ia-campi").disabled = gestita; $("#ia-gestita").hidden = !gestita;
  $("#ia-esito").hidden = true;
}
$("#apri-ia").addEventListener("click", () => {
  if (schermo === "ia") { mostra(prima); return; }
  if (schermo === "attesa" || schermo === "accesso") return;
  mostra("ia"); disegnaIA(inChat() ? `chat-${motore}` : conf?.tipo || "clin");
});
$("#ia-tipo").addEventListener("change", (e) => disegnaIA(e.target.value, e.target.value.startsWith("chat-") || conf?.tipo !== e.target.value));
$("#ia-chiudi").addEventListener("click", () => mostra(prima));
// salvata un'IA qui, e' lei che scrive (prima restava scelta la chat del browser e non si capiva chi scriveva)
const collegata = () => { motore = "collegata"; localStorage.setItem("motore", motore); };
$("#ia").addEventListener("submit", async (e) => {
  e.preventDefault();
  const esito = (msg, male) => { $("#ia-esito").textContent = msg; $("#ia-esito").classList.toggle("male", male); $("#ia-esito").hidden = false; };
  const chiave = gestita ? conf.chiave : $("#ia-chiave").value.trim();
  const tipo = tipoIA() === "chiave" ? rilevato?.tipo || "chiave" : tipoIA();
  let nuova;
  if (tipo.startsWith("chat-")) {
    clearInterval(guardiaChat); motore = tipo.slice(5); localStorage.setItem("motore", motore);
    mostra(prima); if (rev?.r) destinazione();
    return;
  }
  try {
    if (tipo === "clin") {
      if (!conto) throw new Error("Prima fare l’accesso con l’account Clin, qui sotto.");
      $("#ia-salva").disabled = true;
      const prova = { tipo, url: `${conto.url}/v1`, chiave: conto.gettone }, [modello] = await modelli(prova);
      conf = { ...prova, modello };
      if (!gestita) localStorage.setItem("ia", JSON.stringify({ tipo, modello }));
      collegata(); mostra(prima); if (rev?.r) destinazione();
      return;
    }
    nuova = gestita ? conf : { tipo, url: indirizzo($("#ia-url").value), modello: $("#ia-modello").value.trim(), ricorda: $("#ia-ricorda").checked, dpa: $("#ia-dpa").checked };
    if (!gestita && !inLocale(nuova.url)) {
      if (!chiave) throw new Error("Manca la chiave d’accesso.");
      if (!nuova.dpa) throw new Error("Serve la conferma dell’accordo sul trattamento dei dati.");
    }
    // il permesso va chiesto subito, dentro il clic
    if (!(await chrome.permissions.request({ origins: [permesso(nuova.url)] }).catch(() => false))) throw new Error("Senza il permesso del browser l’IA non si può raggiungere.");
    $("#ia-salva").disabled = true;
    const nomi = await modelli({ ...nuova, chiave });
    $("#ia-modelli").replaceChildren(...nomi.map((n) => { const o = el("option"); o.value = n; return o; }));
    if (!nuova.modello) {
      if (nomi.length !== 1) throw new Error("Collegamento riuscito. Ora scegliere un modello dall’elenco.");
      $("#ia-modello").value = nuova.modello = nomi[0];
    }
    if (nomi.length && !nomi.includes(nuova.modello)) throw new Error("Questo modello non è fra quelli disponibili: sceglierne uno dall’elenco.");
    conf = { ...nuova, chiave };
    if (!gestita) {
      localStorage.setItem("ia", JSON.stringify(nuova.ricorda ? conf : nuova));
      await chrome.storage.session.set({ iaChiave: chiave });
    }
    collegata(); mostra(prima);
    if (rev?.r) destinazione();
  } catch (err) { esito(err.message, true); } finally { $("#ia-salva").disabled = false; }
});

// account della struttura: email e password vanno solo al servizio, e non si conservano
$("#conto-fuori").addEventListener("submit", async (e) => {
  e.preventDefault();
  const esito = (msg) => { $("#conto-esito").textContent = msg; $("#conto-esito").hidden = !msg; };
  esito("");
  try {
    const url = indirizzo($("#conto-url").value);
    if (!(await clinAccesso.serve()) && !(await chrome.permissions.request({ origins: [permesso(url)] }).catch(() => false))) throw new Error("Senza il permesso del browser il servizio non si può raggiungere.");
    $("#conto-entra").disabled = true;
    const r = await send({ op: "entra", url, email: $("#conto-email").value.trim(), password: $("#conto-password").value });
    if (!r?.ok) throw new Error(r?.error || "Servizio Clin non raggiungibile.");
    $("#conto-password").value = "";
    conto = (await chrome.storage.local.get("conto")).conto;
    if (conf?.tipo === "clin") collegaClin();
    disegnaIA(tipoIA(), conf?.tipo !== tipoIA());
  } catch (err) { esito(err.message); } finally { $("#conto-entra").disabled = false; }
});
$("#conto-esci").addEventListener("click", async () => {
  await send({ op: "esci" }); conto = null;
  if (conf?.tipo === "clin") collegaClin();
  disegnaIA(tipoIA(), conf?.tipo !== tipoIA());
});

// ---------------------------------------------------------------- avvio
// senza licenza si vede solo l'invito a entrare; una lettera gia' pronta resta aperta, per copiarla e rimettere i nomi
async function porta() {
  const manca = await clinAccesso.manca();
  if (manca && schermo === "raccogli") mostra("accesso"); else if (!manca && schermo === "accesso") mostra("raccogli");
  annuncio();
}
// avviso dell'amministratore a tutti gli account: arriva con la licenza, si vede finche' non si tocca «Ho letto»
async function annuncio() {
  const testo = (await clinAccesso.licenza(false))?.avviso || "";
  $("#annuncio p").textContent = testo;
  $("#annuncio").hidden = !testo || (await chrome.storage.local.get("letto")).letto === testo;
}
$("#annuncio button").addEventListener("click", async () => { await chrome.storage.local.set({ letto: $("#annuncio p").textContent }); annuncio(); });
for (const come of ["crea", "accedi"]) $("#" + come).addEventListener("click", () => send({ op: "accedi", come }));
chrome.storage.onChanged.addListener((c, area) => {
  if (area === "local" && c.lingua) { clinLingua.set(c.lingua.newValue); $("#lingua").value = clinLingua.lang; }
  if (area === "local" && c.attivo && tabChat) disegnaChat(c.attivo.newValue !== false);
  if (area === "local" && c.conto) { conto = c.conto.newValue || null; if (conf?.tipo === "clin") collegaClin(); porta(); }   // uscito altrove o accesso scaduto
});
const { lingua } = await chrome.storage.local.get("lingua");
clinLingua.set(lingua); clinLingua.watch(document.body); document.documentElement.lang = clinLingua.lang;
$("#lingua").value = clinLingua.lang;
$("#lingua").addEventListener("change", (e) => chrome.storage.local.set({ lingua: e.target.value }));
mostra("raccogli"); disegnaFonti();
await porta();
await carica();
send({ op: "warmup" }).catch(() => {});
