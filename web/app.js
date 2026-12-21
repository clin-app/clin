// Clin - app web. Tutto avviene nel browser: motore Python (Pyodide),
// OCR (Tesseract.js) e lettura PDF (pdf.js) sono ospitati insieme all'app.

import { chiediDonazione } from "./dona.js";
import { readOriented, boxBack, visualLines } from "./ocr-orient.js";
import { detectSignatures } from "./firme.js";
import { initRicerca } from "./ricerca.js";
import { initInsegna } from "./insegna.js";

const $ = (id) => document.getElementById(id);
const MAP_KEY = "clin.map";
const MAP_TTL_MS = 12 * 60 * 60 * 1000; // la tabella segnaposto scade dopo 12 ore
const MAX_SIDE = 2200;                  // lato massimo delle foto elaborate

let py = null;        // modulo clin_web
let tess = null;      // worker OCR, creato al primo uso
let pdfjs = null;     // pdf.js, caricato al primo uso
let pending = null;   // { kind, file } in attesa del motore
let image = null;     // { bitmap, words, redacted:Set, scale }

// ------------------------------------------------------------------ stato
function status(msg, error = false) {
  $("status").textContent = msg;
  $("status").classList.toggle("error", error);
}

// App installata sul telefono: la tabella resta 12 ore (serve al menu Condividi).
// Nel browser (es. un computer dell'ospedale): solo per questa scheda, cancellata alla chiusura.
const INSTALLED = matchMedia("(display-mode: standalone)").matches || navigator.standalone === true;
function store() {
  try { return INSTALLED ? localStorage : sessionStorage; } catch (_) { return null; }
}

function loadMap() {
  try {
    const raw = JSON.parse(store()?.getItem(MAP_KEY) || "null");
    if (raw && Date.now() - raw.saved < MAP_TTL_MS) return raw.map || {};
    if (raw) dropLabels();
    store()?.removeItem(MAP_KEY);
  } catch (_) { /* archiviazione non disponibile */ }
  return {};
}

function saveMap(map) {
  try { store()?.setItem(MAP_KEY, JSON.stringify({ saved: Date.now(), map })); } catch (_) {}
  refreshMapInfo();
}

function refreshMapInfo() {
  const n = Object.keys(loadMap()).length;
  $("map-info").textContent = !n ? "Nessun segnaposto salvato."
    : INSTALLED ? `${n} segnaposto salvati su questo telefono. Vengono cancellati automaticamente dopo 12 ore.`
    : `${n} segnaposto, solo in questa scheda: chiudendola vengono cancellati.`;
}

// ------------------------------------------------------------------ account
// Questa pagina non puo' collegarsi a nulla: legge la licenza salvata, e il rinnovo lo fa accedi.html in una cornice nascosta.
const senzaLicenza = async () => (await clinAccesso.serve()) && !(await clinAccesso.licenza(false));
async function rinnovaLicenza() {
  if (!(await clinAccesso.serve())) return;
  const f = document.createElement("iframe");
  f.hidden = true; f.src = "accedi.html#rinnova";
  document.body.append(f);
  setTimeout(() => { f.remove(); annuncio(); }, 20000);
}
// un utilizzo per il cruscotto, uno per lavoro: solo numeri, li spedisce accedi.html
async function conta(esito, lavoro = last) {
  if (!lavoro || lavoro.contato) return;
  lavoro.contato = true;
  const tipi = new Set(lavoro.tipi), tipo = tipi.size > 1 ? "misto" : [...tipi][0] || "testo";
  await clinAccesso.conta({ formato: tipo === "email" ? "testo" : tipo, esito, lingua: clinLingua.lang, documenti: Math.min(lavoro.tipi.length, 1000),
    coperti: lavoro.coperti || 0, aggiunti: added.length, scoperti: keep.size, allarmi: 0, durata: Math.min(Math.round(lavoro.ms || 0), 3600000) });
  rinnovaLicenza();
}
// avviso dell'amministratore a tutti gli account: arriva con la licenza, si vede finche' non si tocca «Ho letto»
async function annuncio() {
  const testo = (await clinAccesso.licenza(false))?.avviso || "", a = $("annuncio");
  a.firstElementChild.textContent = testo; a.hidden = !testo || localStorage.getItem("clin.letto") === testo;
  a.lastElementChild.onclick = () => { localStorage.setItem("clin.letto", testo); a.hidden = true; };
}

function chiediAccesso() {
  const a = $("annuncio");
  a.firstElementChild.textContent = "Per usare Clin bisogna fare l’accesso con il proprio account.";
  a.lastElementChild.textContent = "Accedi"; a.lastElementChild.onclick = () => location.assign("accedi.html");
  a.hidden = false; a.scrollIntoView({ block: "center" });
}

// ------------------------------------------------------------------ motore
async function boot() {
  if ("serviceWorker" in navigator) {
    navigator.serviceWorker.register("sw.js").catch(() => {});
  }
  refreshMapInfo();
  // senza licenza si entra; chi ha una tabella in memoria resta qui, perche' rimettere i nomi funziona sempre
  if (await senzaLicenza() && !Object.keys(loadMap()).length) { location.replace("accedi.html" + location.search + (location.hash === "#insegna" ? "#insegna" : "")); return; }
  if (await senzaLicenza()) chiediAccesso(); else { rinnovaLicenza(); annuncio(); }
  try {
    const { loadPyodide } = await import("./vendor/pyodide/pyodide.mjs");
    const pyodide = await loadPyodide({ indexURL: new URL("vendor/pyodide/", location.href).href });
    for (const f of ["anonymize_engine.py", "clin_text.py", "tabular_engine.py", "clin_ocr.py", "clin_llm.py", "clin_lingue.py", "clin_anonimato.py", "clin_formati.py", "clin_indizi.py", "clin_modelli.py", "clin_ospedale.py", "clin_web.py"]) {
      const src = await (await fetch(`py/${f}`, { cache: "no-cache" })).text();
      pyodide.FS.writeFile(f, src);
    }
    pyodide.runPython("import sys; sys.path.insert(0, '.')");
    py = pyodide.pyimport("clin_web");
    window.__clinPyodide = pyodide;
    status(INSTALLED ? "Pronto. Nessun dato lascia il telefono." : "Pronto. Nessun dato lascia questo dispositivo.");
    $("run").disabled = false;
    ricerca.ready(); insegna.ready();
    await consumeShared();
    if (pending) { pending = null; await runAll(); }
    else if (queue.length) status("Documenti pronti: premere «Pseudonimizza».");
  } catch (err) {
    console.error(err);
    status("Impossibile avviare il motore: " + err.message, true);
  }
}

function level() { return 10; }  // nessuna scala: si rimuove sempre tutto

function apply(resJson) {
  const res = JSON.parse(resJson);
  saveMap({ ...loadMap(), ...res.mapping });
  return res;
}

// ------------------------------------------------------------------ modello tramite l'estensione
// L'app web non porta con se' il modello per i nomi (centinaia di MB): se sul computer c'e' l'estensione Clin
// lo chiede a lei (extension/ponte.js). I testi passano dalla pagina all'estensione, mai alla rete.
let askSeq = 0, hasExtension = null;
function askExtension(op, data = {}, ms = 300000) {
  return new Promise((resolve) => {
    const id = ++askSeq;
    const done = (v) => { removeEventListener("message", on); clearTimeout(timer); resolve(v); };
    const on = (e) => {
      if (e.source === window && e.origin === location.origin && e.data?.clin === "estensione" && e.data.id === id) done(e.data);
    };
    const timer = setTimeout(() => done(null), ms);
    addEventListener("message", on);
    postMessage({ clin: "app", id, op, ...data }, location.origin);
  });
}

// [[valore, tipo]] trovati dal modello dell'estensione; null se l'estensione non c'e' o il modello non e' pronto
async function modelEntities(texts) {
  if (!hasExtension) hasExtension =      // ogni volta: l'estensione puo' arrivare a pagina gia' aperta
    Boolean(await askExtension("ping", {}, 500));
  if (!hasExtension) return null;
  const r = await askExtension("ner", { texts: texts.filter((t) => typeof t === "string" && t.trim()) });
  return r?.ok && r.found ? r.found : null;
}

// pagine di testo di un documento (PDF, Word, testo) per la scheda Ricerca
async function readDoc(file) {
  if (kindOf(file) === "PDF") return pdfPages(file);
  return [await viaFS(file, (p) => py.extract(p))];
}
const ricerca = initRicerca({ getPy: () => py, modelEntities, readDoc });
const insegna = initInsegna({ getPy: () => py, modelEntities, readDoc });
function apriInsegna() {      // dal cruscotto, passando da accedi.html#insegna che controlla il permesso
  document.querySelectorAll(".seg button").forEach((x) => x.setAttribute("aria-selected", "false"));
  for (const t of ["anon", "restore", "study"]) $(`tab-${t}`).hidden = true;
  $("tab-insegna").hidden = false; document.querySelector("details.help").hidden = true; insegna.apri();
}
if (location.hash === "#insegna") apriInsegna();
addEventListener("hashchange", () => { if (location.hash === "#insegna") apriInsegna(); });

// ------------------------------------------------------------------ revisione sul testo
// Scelte dell'utente sull'ultimo lavoro: valori da lasciare in chiaro e parole da coprire in piu'.
let last = null;                        // { items, tables, notes }: gia' letti (OCR compreso), si rielaborano senza rileggerli
const keep = new Set(), added = [];
const labels = {};                      // segnaposto -> nome scelto dall'utente («caso A» diventa [CASO_A_1])
const past = [], future = [];           // per annullare e ripetere
function dropLabels() {                 // tabella cancellata: [PAZIENTE_1] sara' un'altra persona
  Object.keys(labels).forEach((k) => delete labels[k]);
  past.length = future.length = 0;
}
const snapshot = () => JSON.stringify([[...keep], added, labels]);
function change(edit) {                 // ogni scelta passa di qui
  const before = snapshot();
  edit();
  if (snapshot() === before) return;
  past.push(before); future.length = 0;
  process();
}
function travel(from, to) {
  if (!from.length || !last || $("run").disabled) return;
  to.push(snapshot());
  const [k, a, l] = JSON.parse(from.pop());
  keep.clear(); k.forEach((o) => keep.add(o));
  added.splice(0, added.length, ...a);
  Object.keys(labels).forEach((x) => delete labels[x]); Object.assign(labels, l);
  process();
}
const undo = () => travel(past, future), redo = () => travel(future, past);
const same = (a, b) => a.toLowerCase() === b.toLowerCase();

const uncover = (originals) => change(() => {           // quel dato resta in chiaro
  for (const o of originals) {
    keep.add(o);
    const i = added.findIndex((a) => same(a, o));
    if (i >= 0) added.splice(i, 1);
  }
});

// tocco su un segnaposto: il dato vero, il nome del segnaposto, «lascia in chiaro»
let open = null;                        // { base, originals } del segnaposto aperto
function openPh(button, ph, base, originals) {
  open = { base, originals };
  $("ph-orig").textContent = originals.join(" · ");
  $("ph-name").value = ph.slice(1, -1).replace(/_/g, " ");
  const box = $("ph-edit"), r = button.getBoundingClientRect();
  box.hidden = false;
  box.style.left = Math.max(8, Math.min(innerWidth - box.offsetWidth - 8, r.left)) + "px";
  box.style.top = Math.max(8, Math.min(innerHeight - box.offsetHeight - 8, r.bottom + 6)) + "px";
  $("ph-name").select();
}
const closePh = () => { $("ph-edit").hidden = true; open = null; };

function cover(word) {                  // parola selezionata nel testo: viene coperta ovunque compaia
  word = (word || "").replace(/\s+/g, " ").trim();
  if (word.length < 2) return;
  change(() => {
    for (const o of [...keep]) if (same(o, word)) keep.delete(o);
    if (!added.some((a) => same(a, word))) added.push(word);
  });
}

function chip(label, value, title, undo) {
  const b = document.createElement("button");
  b.type = "button"; b.className = "chip"; b.title = title;
  b.append(Object.assign(document.createElement("small"), { textContent: label }),
           Object.assign(document.createElement("span"), { textContent: value, translate: false }), " ✕");
  b.addEventListener("click", undo);
  return b;
}

function drawResult(text, found) {
  const byPh = new Map(), baseOf = new Map();
  for (const [ph, orig, base] of found) {
    (byPh.get(ph) || byPh.set(ph, []).get(ph)).push(orig);
    baseOf.set(ph, base);
  }
  closePh();
  const box = $("result");
  box.replaceChildren();
  let at = 0;
  for (const m of text.matchAll(/\[[A-Z_]+_\d+\]/g)) {
    box.append(text.slice(at, m.index));
    const orig = byPh.get(m[0]);
    const b = document.createElement(orig ? "button" : "span");
    b.className = "ph"; b.textContent = m[0];
    if (orig) {
      b.type = "button";
      b.title = orig.join(" · ");
      b.addEventListener("click", () => openPh(b, m[0], baseOf.get(m[0]), orig));
    }
    box.append(b);
    at = m.index + m[0].length;
  }
  box.append(text.slice(at));
  const chips = $("rv-chips");
  chips.replaceChildren(
    ...[...keep].map((o) => chip("in chiaro", o, "Coprirlo di nuovo", () => change(() => keep.delete(o)))),
    ...added.map((a) => chip("coperto a mano", a, "Non coprirlo più", () => change(() => added.splice(added.indexOf(a), 1)))),
  );
  $("review").hidden = !last;
  $("undo").disabled = !past.length; $("redo").disabled = !future.length;
  $("selb").hidden = true;
}

// niente si copia, si condivide o si salva prima che chi guarda abbia detto ok; ogni modifica lo richiede di nuovo
function approva(ok) {
  $("approva").hidden = ok;
  for (const b of document.querySelectorAll("#out .esce")) b.disabled = !ok;
  $("copy").hidden = $("share").hidden = !ok;
}

function show(res) {
  $("out").hidden = false;
  approva(false);
  const indizi = JSON.parse(py.indizi(res.text));
  $("indizi").hidden = !indizi.length;
  $("indizi").querySelector("ul").replaceChildren(...indizi.map((i) => {
    const li = document.createElement("li"), d = document.createElement("div");
    d.append(Object.assign(document.createElement("span"), { textContent: i.testo, translate: false }), Object.assign(document.createElement("small"), { textContent: i.tipo }));
    li.append(d);
    if (!/\[[A-Z_]+_\d+\]/.test(i.testo)) {
      const b = Object.assign(document.createElement("button"), { type: "button", className: "btn", textContent: "Copri" });
      b.addEventListener("click", () => cover(i.testo));
      li.append(b);
    }
    return li;
  }));
  $("summary").textContent = res.summary;
  drawResult(res.text, res.found || []);
  $("notes").textContent = (res.notes || []).map(clinLingua.t).join(" ");
  $("out").scrollIntoView({ behavior: "smooth", block: "start" });
}

// ------------------------------------------------------------------ documenti
const queue = [];     // file in attesa: { file, kind }

function kindOf(file) {
  const name = (file.name || "").toLowerCase();
  if (/\.tiff?$/.test(name) || file.type === "image/tiff") return "TIFF";  // fax e scanner, anche di piu' pagine
  if (/\.(msg|eml)$/.test(name)) return "email";
  if (file.type.startsWith("image/") || /\.(jpe?g|png|heic|webp)$/.test(name)) return "foto";
  if (file.type === "application/pdf" || name.endsWith(".pdf")) return "PDF";
  if (/\.(docx?|rtf)$/.test(name)) return "Word";
  if (/\.(csv|tsv)$/.test(name)) return "tabella";
  if (/\.(txt|md)$/.test(name)) return "testo";
  return null;
}

function addFiles(files) {
  for (const file of files) {
    const kind = kindOf(file);
    if (!kind) { status(`${file.name}: formato non supportato (Excel: salvarlo come CSV).`, true); continue; }
    queue.push({ file, kind });
  }
  renderQueue();
  if (queue.length && py) status(`${queue.length === 1 ? "1 documento pronto" : queue.length + " documenti pronti"}: premere «Pseudonimizza».`);
}

function renderQueue() {
  const ul = $("files");
  ul.hidden = !queue.length;
  ul.innerHTML = "";
  for (const q of queue) {
    const li = document.createElement("li");
    li.innerHTML = `<span class="k"></span><span class="nm" translate="no"></span><button type="button" aria-label="Togli">×</button>`;
    li.querySelector(".k").textContent = q.kind;
    li.querySelector(".nm").textContent = q.file.name;  // visibile solo qui, mai nel testo per l'IA
    li.querySelector("button").addEventListener("click", () => { queue.splice(queue.indexOf(q), 1); renderQueue(); });
    ul.appendChild(li);
  }
}

async function openPdf(file) {
  if (!pdfjs) {
    pdfjs = await import("./vendor/pdfjs/pdf.min.mjs");
    pdfjs.GlobalWorkerOptions.workerSrc = "vendor/pdfjs/pdf.worker.min.mjs";
  }
  return pdfjs.getDocument({ data: new Uint8Array(await file.arrayBuffer()), isEvalSupported: false }).promise;
}

async function pdfPages(file) {
  const doc = await openPdf(file), pages = [];
  for (let i = 1; i <= doc.numPages; i++) {
    const content = await (await doc.getPage(i)).getTextContent();
    pages.push(content.items.map((it) => it.str + (it.hasEOL ? "\n" : " ")).join(""));
  }
  await doc.destroy();
  return pages;
}

async function viaFS(file, fn) {
  const name = file.name.toLowerCase();
  const path = "/tmp/documento" + name.slice(name.lastIndexOf("."));  // il nome originale non viene usato
  window.__clinPyodide.FS.writeFile(path, new Uint8Array(await file.arrayBuffer()));
  try { return fn(path); } finally { window.__clinPyodide.FS.unlink(path); }
}

// TIFF: il motore lo trasforma in PDF, ogni pagina diventa un'immagine per l'OCR
async function tiffImages(file) {
  const out = "/tmp/pagine.pdf", fs = window.__clinPyodide.FS;
  await viaFS(file, (p) => py.tiff_to_pdf(p, out));
  const pdf = new Blob([fs.readFile(out)]);
  fs.unlink(out);
  const doc = await openPdf(pdf), images = [];
  for (let i = 1; i <= doc.numPages; i++) {
    const page = await doc.getPage(i), one = page.getViewport({ scale: 1 });
    const viewport = page.getViewport({ scale: MAX_SIDE / Math.max(one.width, one.height) });
    const canvas = Object.assign(document.createElement("canvas"), { width: viewport.width, height: viewport.height });
    await page.render({ canvasContext: canvas.getContext("2d"), viewport }).promise;
    images.push(await new Promise((ok) => canvas.toBlob(ok, "image/png")));
  }
  await doc.destroy();
  return images;
}

async function runAll() {
  if (!py) return;
  const text = $("input").value;
  if (!queue.length && !text.trim()) { status("Trascinare un documento o incollare un testo.", true); return; }
  if (await senzaLicenza()) { rinnovaLicenza(); chiediAccesso(); return; }
  $("run").disabled = true;
  conta("annullato");      // il lavoro di prima, se non e' mai stato approvato
  const inizio = performance.now(), tipi = [...queue.map((q) => q.kind), ...(text.trim() ? ["testo"] : [])];
  try {
    const items = [], tables = [], notes = [];
    let n = 0;
    $("image-wrap").hidden = true;
    for (const q of queue) {
      n++;
      status(`Lettura di ${n} di ${queue.length}…`);
      const title = `Documento ${n} (${q.kind})`;
      if (q.kind === "PDF") items.push({ titolo: title, pagine: await pdfPages(q.file) });
      else if (q.kind === "foto" || q.kind === "TIFF") {
        const pages = []; let weak = false;
        for (const img of q.kind === "TIFF" ? await tiffImages(q.file) : [q.file]) {
          pages.push(await ocrImage(img)); weak ||= image.weak;
        }
        items.push({ titolo: title, pagine: pages, ocr: true });
        if (pages.length > 1) $("image-wrap").hidden = true;   // l'immagine da condividere e' solo per le foto singole
        notes.push(weak ? `${title}: lettura OCR poco affidabile (foto sfocata, storta o piccola): controllare che nessun dato sia sfuggito.` : `${title}: testo letto con OCR, verificarlo.`);
      }
      else if (q.kind === "tabella") tables.push({ title, file: q.file });
      else items.push({ titolo: title, pagine: [await viaFS(q.file, (p) => py.extract(p))] });
    }
    if (text.trim()) items.push({ titolo: "Testo incollato", pagine: [text] });
    status("Ricerca dei nomi…");
    const texts = items.flatMap((i) => i.pagine);
    for (const t of tables) texts.push(await viaFS(t.file, (p) => py.table_text(p, true)));
    const ner = await modelEntities(texts);
    if (!ner) notes.push(hasExtension ? "Modello dell'estensione Clin non ancora pronto: i nomi senza etichetta possono sfuggire. Riprovare tra poco."
      : "Solo regole: un nome senza etichetta può sfuggire. Su computer, con l'estensione Clin installata, questa pagina usa anche il suo modello locale.");
    last = { items, tables, notes, ner, tipi, ms: performance.now() - inizio };
    keep.clear(); added.length = past.length = future.length = 0;   // i nomi scelti valgono anche per i documenti dopo
  } catch (err) {
    console.error(err);
    conta("errore", { tipi, ms: performance.now() - inizio });
    status("Errore durante la lettura: " + err.message, true);
    $("run").disabled = false;
    return;
  }
  await process();
}

// anonimizza l'ultimo lavoro con le scelte correnti (prima volta e dopo ogni tocco o selezione)
async function process() {
  if (!py || !last) return;
  const { items, tables, notes } = last, inizio = performance.now();
  $("run").disabled = true;
  status("Pseudonimizzazione…");
  py.review(JSON.stringify([...keep]), JSON.stringify(added), JSON.stringify(labels));
  py.set_ner(last.ner ? JSON.stringify(last.ner) : "");
  window.__clinPyodide.pyimport("clin_modelli").imposta(JSON.stringify(await clinAccesso.modelli()));      // tipi di documento della struttura
  try {
    let out = { text: "", summary: "", notes: [] };
    if (items.length) out = apply(py.run_bundle(JSON.stringify(items), level(), JSON.stringify(loadMap())));
    for (const t of tables) {  // pseudonimi per colonna, stessa tabella dei segnaposto
      const r = apply(await viaFS(t.file, (p) => py.run_file(p, level(), JSON.stringify(loadMap()))));
      out.text += (out.text ? "\n\n" : "") + `### ${t.title}\n${r.text}`;
      out.notes = (out.notes || []).concat(r.notes || []);
    }
    out.found = JSON.parse(py.review_found());
    const docs = items.length + tables.length, n = new Set((out.text.match(/\[[A-Z_]+_\d+\]/g) || [])).size;
    out.summary = `${docs === 1 ? "1 documento" : docs + " documenti"} · ${n} dati personali sostituiti con segnaposto.`;
    out.notes = notes.concat(out.notes || []);
    last.coperti = new Set(out.found.map((f) => f[0])).size; last.ms += performance.now() - inizio;
    show(out);
    status("Fatto. Leggere il risultato e, se va bene, dare l’ok.");
  } catch (err) {
    console.error(err);
    conta("errore");
    status("Errore durante l'elaborazione: " + err.message, true);
  } finally {
    py.review_end();
    $("run").disabled = false;
  }
}

async function handleFile(file) {  // menu Condividi (Android)
  addFiles([file]);
  if (py) await runAll(); else pending = true;
}

// ------------------------------------------------------------------ foto
function loadScript(src) {
  return new Promise((ok, ko) => {
    const s = document.createElement("script");
    s.src = src; s.onload = ok; s.onerror = () => ko(new Error("script " + src));
    document.head.appendChild(s);
  });
}

async function ocrWorker() {
  if (tess) return tess;
  await loadScript("vendor/tess/tesseract.min.js");
  const base = new URL("vendor/tess/", location.href).href;
  tess = await window.Tesseract.createWorker("ita", 1, {
    workerPath: base + "worker.min.js",
    corePath: base,
    langPath: base.replace(/\/$/, ""),
    workerBlobURL: false,
    gzip: true,
    cacheMethod: "none",   // il modello e' gia' nella cache dell'app
  }, {
    user_words_suffix: "",  // il modello chiede "ita.special-words", che non esiste: evita l'errore in console
  });
  return tess;
}

async function ocrImage(file) {
  const bitmap = await createImageBitmap(file, { imageOrientation: "from-image" });
  // foto piccole ingrandite: sotto i ~20 pixel di altezza delle lettere Tesseract perde nomi e numeri
  const long = Math.max(bitmap.width, bitmap.height);
  const scale = long < 1400 ? Math.min(2.5, 1800 / long) : Math.min(1, MAX_SIDE / long);
  const canvas = $("canvas");
  canvas.width = Math.round(bitmap.width * scale);
  canvas.height = Math.round(bitmap.height * scale);
  const ctx = canvas.getContext("2d");
  ctx.imageSmoothingQuality = "high";
  ctx.drawImage(bitmap, 0, 0, canvas.width, canvas.height);

  // foto girata di lato o capovolta: si legge nella rotazione piu' leggibile, i riquadri tornano sulla foto
  const worker = await ocrWorker();
  const { data, back, mean } = await readOriented(canvas, async (img) => (await worker.recognize(img)).data);

  // Testo ricostruito riga per riga, con la posizione (in code-point Unicode) di ogni parola.
  const words = [];
  let text = "", cp = 0;
  for (const line of visualLines(data)) {   // righe visive: etichetta e valore restano insieme
    line.forEach((w, i) => {
      if (i > 0) { text += " "; cp += 1; }
      const wLen = Array.from(w.text).length;
      const [x0, y0, x1, y1] = boxBack(w.bbox, back);
      words.push({ start: cp, end: cp + wLen, bbox: { x0, y0, x1, y1 } });
      text += w.text;
      cp += wLen;
    });
    text += "\n";
    cp += 1;
  }

  const spans = JSON.parse(py.spans(text, level(), JSON.stringify(loadMap())));
  const redacted = new Set();
  words.forEach((w, i) => {
    if (spans.some(([s, e]) => w.start < e && w.end > s)) redacted.add(i);
  });
  // firme a mano e timbri: cercati sulla foto pulita, coperti come i nomi
  const sigs = detectSignatures(canvas, words.map((w) => ({ str: text.slice(w.start, w.end), box: [w.bbox.x0, w.bbox.y0, w.bbox.x1, w.bbox.y1] })));
  image?.bitmap?.close?.();
  image = { bitmap, words, redacted, scale, sigs };
  drawImage();
  $("image-wrap").hidden = false;  // l'immagine oscurata si puo' anche condividere com'e'
  image.weak = mean < 0.6;
  return text;
}

function drawImage() {
  const canvas = $("canvas");
  const ctx = canvas.getContext("2d");
  ctx.drawImage(image.bitmap, 0, 0, canvas.width, canvas.height);
  ctx.fillStyle = "#000";
  const pad = 3;
  for (const i of image.redacted) {
    const b = image.words[i].bbox;
    ctx.fillRect(b.x0 - pad, b.y0 - pad, b.x1 - b.x0 + 2 * pad, b.y1 - b.y0 + 2 * pad);
  }
  for (const [x0, y0, x1, y1] of image.sigs || []) ctx.fillRect(x0, y0, x1 - x0, y1 - y0);
}

function toggleWord(ev) {
  if (!image) return;
  const canvas = $("canvas");
  const rect = canvas.getBoundingClientRect();
  const x = (ev.clientX - rect.left) * (canvas.width / rect.width);
  const y = (ev.clientY - rect.top) * (canvas.height / rect.height);
  const i = image.words.findIndex(({ bbox: b }) => x >= b.x0 - 4 && x <= b.x1 + 4 && y >= b.y0 - 4 && y <= b.y1 + 4);
  if (i < 0) return;
  image.redacted.has(i) ? image.redacted.delete(i) : image.redacted.add(i);
  approva(false);
  drawImage();
}

function imageBlob() {
  // La ricodifica dal canvas elimina i metadati EXIF (posizione, dispositivo, data).
  return new Promise((ok) => $("canvas").toBlob(ok, "image/jpeg", 0.9));
}

// ------------------------------------------------------------------ condivisione
async function share(data) {
  if (navigator.share && (!data.files || navigator.canShare?.(data))) {
    try { await navigator.share(data); return true; } catch (_) { return true; }
  }
  return false;
}

async function copy(text, okMsg) {
  try { await navigator.clipboard.writeText(text); status(okMsg); }
  catch (_) { status("Copia non riuscita: selezionare il testo e copiarlo a mano.", true); }
}

// Android: file o testo arrivati dal menu Condividi (vedi sw.js).
async function consumeShared() {
  if (!new URLSearchParams(location.search).has("condiviso")) return;
  history.replaceState(null, "", location.pathname);
  const cache = await caches.open("clin-share");
  const fileRes = await cache.match("file");
  const textRes = await cache.match("text");
  await caches.delete("clin-share");
  if (textRes) $("input").value = await textRes.text();
  if (fileRes) {
    const blob = await fileRes.blob();
    const name = fileRes.headers.get("X-Name") || "condiviso";
    await handleFile(new File([blob], name, { type: blob.type }));
  } else if (textRes) {
    await runAll();
  }
}

// ------------------------------------------------------------------ eventi
document.querySelectorAll(".seg button").forEach((b) => b.addEventListener("click", () => {
  document.querySelectorAll(".seg button").forEach((x) => x.setAttribute("aria-selected", x === b));
  $("tab-anon").hidden = b.dataset.tab !== "anon";
  $("tab-restore").hidden = b.dataset.tab !== "restore";
  $("tab-study").hidden = b.dataset.tab !== "study";
  $("tab-insegna").hidden = true; document.querySelector("details.help").hidden = false;
  refreshMapInfo();
}));

$("file").addEventListener("change", (e) => { addFiles([...e.target.files]); e.target.value = ""; });
$("run").addEventListener("click", runAll);
$("clear").addEventListener("click", () => { conta("annullato"); queue.length = 0; renderQueue(); $("input").value = ""; $("out").hidden = true; last = null; status("Pronto."); });
// trascinamento su tutta la pagina (computer)
["dragenter", "dragover"].forEach((t) => document.addEventListener(t, (e) => { e.preventDefault(); document.body.classList.add("dragging"); }));
["dragleave", "drop"].forEach((t) => document.addEventListener(t, (e) => {
  e.preventDefault();
  if (t === "drop" || !e.relatedTarget) document.body.classList.remove("dragging");
  if (t === "drop" && e.dataTransfer?.files?.length) addFiles([...e.dataTransfer.files]);
}));
$("paste").addEventListener("click", async () => {
  try { $("input").value = await navigator.clipboard.readText(); }
  catch (_) { status("Accesso agli appunti negato: incollare a mano nel riquadro.", true); }
});
$("undo").addEventListener("click", undo);
$("redo").addEventListener("click", redo);
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") closePh();
  if (!(e.metaKey || e.ctrlKey) || e.altKey || /^(INPUT|TEXTAREA)$/.test(e.target.tagName) || $("tab-anon").hidden || !last) return;
  const k = e.key.toLowerCase();
  if (k === "z" || k === "y") { e.preventDefault(); (k === "y" || e.shiftKey ? redo : undo)(); }
});
$("ph-edit").addEventListener("submit", (e) => {
  e.preventDefault();
  const { base } = open, name = $("ph-name").value.trim();
  closePh();
  change(() => { if (name && name.toUpperCase().replace(/ /g, "_") !== base.slice(1, -1)) labels[base] = name; else delete labels[base]; });
});
$("ph-clear").addEventListener("click", () => { const { originals } = open; closePh(); uncover(originals); });
document.addEventListener("pointerdown", (e) => { if (open && !$("ph-edit").contains(e.target)) closePh(); });
// lingua: quella del browser, o quella scelta qui
{
  const LANG_KEY = "clin-lingua", pick = $("lang");
  const use = (v) => { clinLingua.set(v); pick.value = document.documentElement.lang = clinLingua.lang; };
  let saved = null;
  try { saved = localStorage.getItem(LANG_KEY); } catch (_) {}
  clinLingua.watch(document.body);
  use(saved);
  pick.addEventListener("change", () => { try { localStorage.setItem(LANG_KEY, pick.value); } catch (_) {} use(pick.value); });
}
const forChat = () => $("result").textContent;
$("approva").addEventListener("click", () => { conta("ok"); approva(true); status("Approvato: ora si può copiare."); $("copy").focus(); });
$("result").addEventListener("copy", (e) => { if ($("copy").disabled) { e.preventDefault(); status("Prima leggere il testo e dare l’ok.", true); } });
$("copy").addEventListener("click", () => copy(forChat(), "Copiato: incollarlo nella chat dell'IA."));
$("share").addEventListener("click", async () => {
  if (!(await share({ text: forChat() }))) copy(forChat(), "Testo copiato.");
});
// testo in chiaro selezionato nel risultato -> pulsante «Copri» accanto alla selezione
function offerCover() {
  const sel = getSelection(), word = String(sel || "").replace(/\s+/g, " ").trim(), btn = $("selb");
  const inside = sel.rangeCount && $("result").contains(sel.getRangeAt(0).commonAncestorContainer);
  if (!last || !inside || word.length < 2 || word.length > 80 || /\[[A-Z_]+_\d+\]/.test(word)) { btn.hidden = true; return; }
  const rect = sel.getRangeAt(0).getBoundingClientRect();
  btn.textContent = `Copri «${word.length > 28 ? word.slice(0, 27) + "…" : word}»`;
  btn.dataset.word = word;
  btn.style.left = Math.max(8, Math.min(innerWidth - 260, rect.left)) + "px";
  btn.style.top = Math.min(innerHeight - 56, rect.bottom + 8) + "px";
  btn.hidden = false;
}
["mouseup", "touchend", "keyup"].forEach((t) => $("result").addEventListener(t, () => setTimeout(offerCover)));
$("selb").addEventListener("click", (e) => { getSelection().removeAllRanges(); cover(e.currentTarget.dataset.word); });
$("canvas").addEventListener("click", toggleWord);
$("share-img").addEventListener("click", async () => {
  const file = new File([await imageBlob()], "clin-pseudonimizzata.jpg", { type: "image/jpeg" });
  if (!(await share({ files: [file] }))) status("Condivisione non disponibile: usare «Salva immagine».", true);
});
$("save-img").addEventListener("click", async () => {
  await chiediDonazione("Salvataggio dell'immagine");
  const a = document.createElement("a");
  a.href = URL.createObjectURL(await imageBlob());
  a.download = "clin-pseudonimizzata.jpg";
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 5000);
});

$("paste-reply").addEventListener("click", async () => {
  try { $("reply").value = await navigator.clipboard.readText(); } catch (_) {}
});
$("do-restore").addEventListener("click", () => {
  if (!py) return;
  const out = py.restore($("reply").value, JSON.stringify(loadMap()));
  $("restored").textContent = out;
  $("restored").hidden = false;
  $("copy-restored").hidden = false;
});
$("copy-restored").addEventListener("click", () => copy($("restored").textContent, "Copiata con i dati reali: si può incollare nella cartella clinica."));
$("forget").addEventListener("click", () => {
  try { store()?.removeItem(MAP_KEY); } catch (_) {}
  dropLabels();
  refreshMapInfo();
});

boot();
