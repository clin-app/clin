// Shifter - pagina: registrazione, coda di trascrizione, note per paziente, archivio locale.
import * as L from "./logica.js";

const $ = (s) => document.querySelector(s);
const el = (tag, props = {}, ...figli) => { const e = Object.assign(document.createElement(tag), props); e.append(...figli); return e; };
const mmss = (s) => String(Math.floor(s / 60)).padStart(2, "0") + ":" + String(Math.floor(s % 60)).padStart(2, "0");

let toastT;
function toast(t) { $("#toast").textContent = t; $("#toast").hidden = false; clearTimeout(toastT); toastT = setTimeout(() => ($("#toast").hidden = true), 3200); }
function mostra(id) {
  for (const s of ["casa", "ascolto", "lavoro", "report"]) $("#" + s).hidden = s !== id;
  $("#indietro").hidden = id !== "report";
  scrollTo(0, 0);
}

// ------------------------------------------------------------------ archivio (IndexedDB)
const db = new Promise((ok, no) => {
  const r = indexedDB.open("clin-consegne", 1);
  r.onupgradeneeded = () => { r.result.createObjectStore("consegne", { keyPath: "id" }); r.result.createObjectStore("audio", { keyPath: ["id", "n"] }); };
  r.onsuccess = () => ok(r.result); r.onerror = () => no(r.error);
});
const tx = async (store, modo, fn) => { const s = (await db).transaction(store, modo).objectStore(store); return new Promise((ok, no) => { const r = fn(s); r.onsuccess = () => ok(r.result); r.onerror = () => no(r.error); }); };
const salva = (c) => tx("consegne", "readwrite", (s) => s.put(c));
const leggi = (id) => tx("consegne", "readonly", (s) => s.get(id));
const tutte = () => tx("consegne", "readonly", (s) => s.getAll());
const pezziDi = (id) => IDBKeyRange.bound([id, 0], [id, Infinity]);
const audioDi = (id) => tx("audio", "readonly", (s) => s.getAll(pezziDi(id)));
const interi = (a) => a.i16 ? new Int16Array(a.pcm) : L.inInteri(new Float32Array(a.pcm));      // i pezzi salvati da versioni precedenti erano a virgola mobile

// ------------------------------------------------------------------ motore (worker)
let worker, prossimo = 1;
const attese = new Map();
function motore(tipo, dati = {}, suAvanzamento, passa = []) {
  if (!worker) {
    worker = new Worker("motore.js", { type: "module" });
    worker.onmessage = ({ data }) => {
      const a = attese.get(data.id);
      if (!a) return;
      if (data.tipo === "avanzamento") return a.av && a.av(data);
      attese.delete(data.id);
      data.ok ? a.ok(data) : a.no(new Error(data.errore));
    };
    worker.onerror = (e) => { for (const a of attese.values()) a.no(new Error(e.message || "motore fermo")); attese.clear(); worker = null; };
  }
  return new Promise((ok, no) => { const id = prossimo++; attese.set(id, { ok, no, av: suAvanzamento }); worker.postMessage({ id, tipo, ...dati }, passa); });
}

// somma l'avanzamento dei file di un modello in una barra sola
// tot (byte attesi in tutto) e base (già scaricati prima): con tot il testo dice quanto è arrivato, non la percentuale
function barra(elBarra, elTesto, etichetta, tot = 0, base = 0) {
  const file = new Map();
  elBarra.hidden = false;
  const passo = ({ file: f, fatto, totale }) => {
    file.set(f, [fatto, totale]);
    let a = 0, b = 0; for (const [x, y] of file.values()) { a += x; b += y; }
    passo.fatti = a; passo.intero = b > 0 && a >= b;
    const ora = base + a, su = Math.max(tot, base + b);
    elBarra.firstElementChild.style.width = (100 * ora / su).toFixed(1) + "%";
    if (elTesto) elTesto.textContent = etichetta + " · " + (tot ? L.quanto(ora) + " di " + L.quanto(su) : Math.floor(100 * ora / su) + "%");
  };
  passo.fatti = 0;
  return passo;
}

// ------------------------------------------------------------------ dispositivo e modelli
let modelli = null, dispositivo = null;
const LIVELLI = {
  base: () => L.modelliPer({ gpu: false }),
  leggero: (d) => L.modelliPer({ ...d, mobile: true, memoria: 4 }),
  medio: (d) => L.modelliPer({ ...d, mobile: true, memoria: 8 }),
  pieno: (d) => L.modelliPer({ ...d, mobile: false }),
};
async function scegliModelli() {
  if (!dispositivo) {
    let g = {};
    try { g = await motore("gpu"); } catch { /* niente WebGPU */ }
    dispositivo = {
      gpu: !!g.gpu, f16: !!g.f16,
      mobile: /Android|iPhone|iPad/i.test(navigator.userAgent) || (navigator.maxTouchPoints > 1 && /Mac/.test(navigator.platform)),
      memoria: navigator.deviceMemory || 4,
    };
  }
  const voluto = localStorage.getItem("consegne-livello") || "";
  const d = localStorage.getItem("consegne-senza-gpu") ? { ...dispositivo, gpu: false } : dispositivo;      // la voce migliore qui non è partita
  modelli = voluto && d.gpu && LIVELLI[voluto] ? LIVELLI[voluto](d) : L.modelliPer(d);
  if (localStorage.getItem("consegne-solo-voce") === modelli.voce.id) modelli = { ...modelli, llm: null };      // la parte delle note non è entrata: si va a regole
  $("#livello").value = voluto;
  $("#dispositivo").textContent = voluto ? "" : "Scelta in base a questo dispositivo.";
}
const chiavePronti = () => "consegne-pronti:" + modelli.voce.id + "+" + (modelli.llm ? modelli.llm.id : "");

// «Pronta» vale solo se i file ci sono davvero: il browser può averli tolti, e allora lo si dice subito.
async function presenti() {
  let lista; try { lista = JSON.parse(localStorage.getItem(chiavePronti())); } catch { lista = null; }
  if (!Array.isArray(lista)) return false;
  try {
    const d = await (await navigator.storage.getDirectory()).getDirectoryHandle("modelli");
    for (const n of lista) await d.getFileHandle(n + ".ok");
    return true;
  } catch { return false; }
}
let eraPronta = false;
const pronti = () => eraPronta;

async function statoCasa() {
  await scegliModelli();
  eraPronta = await presenti();
  $("#barra").hidden = true;
  $("#prepara").hidden = pronti();
  $("#prepara").textContent = "Prepara l’app · " + L.quanto(L.daScaricare(modelli));
  $("#registra").disabled = !pronti();
  $("#stato").textContent = pronti() ? "Pronta. Funziona anche senza rete." : "Prima di iniziare, prepara l’app. Si fa una volta sola.";
}

async function prepara() {
  $("#prepara").hidden = true;
  const poco = () => { $("#barra").hidden = true; $("#prepara").hidden = false; $("#stato").textContent = "Spazio insufficiente su questo dispositivo. Liberane un po’ e riprova."; };
  const nomeFile = (f) => f.replace(/[^\w.-]/g, "_").slice(-180);
  try {
    if (navigator.storage && navigator.storage.persist) await navigator.storage.persist();
    const tot = L.daScaricare(modelli), voce = barra($("#barra"), $("#stato"), "Scarico", tot);
    $("#stato").textContent = "Scarico · 0 MB di " + L.quanto(tot);
    // Un telefono può non reggere una parte: se è arrivata intera e non parte, o non riesce per la terza volta
    // (errore, app chiusa dal sistema), si scende di un gradino invece di riscaricare all'infinito.
    const tentativo = (fase) => {
      const [f, n] = (localStorage.getItem("consegne-prova") || "").split(":"), k = f === fase ? +n + 1 : 1;
      localStorage.setItem("consegne-prova", fase + ":" + k);
      return k;
    };
    const gpu = modelli.voce.device === "webgpu";
    const essenziale = async () => { localStorage.setItem("consegne-senza-gpu", "1"); localStorage.removeItem("consegne-prova"); await scegliModelli(); toast("Su questo telefono l’app usa la qualità essenziale."); return prepara(); };
    if (gpu && tentativo("voce") > 2) return essenziale();
    try { await motore("caricaVoce", { modello: modelli.voce }, voce); }
    catch (e) { if (gpu && voce.intero) { console.error(e); return essenziale(); } throw e; }
    let { mancanti } = await motore("mancanti");
    if (mancanti.length) return poco();
    let elenco = (await motore("elenco")).file;
    if (modelli.llm) {
      const note = barra($("#barra"), $("#stato"), "Scarico", tot, voce.fatti);
      let entra = tentativo("llm") <= 2;
      if (entra) try {
        await motore("caricaLlm", { modello: modelli.llm }, note);
        await motore("libera", { cosa: "llm" });
        ({ mancanti } = await motore("mancanti"));
        elenco = (await motore("elenco")).file;
        entra = !mancanti.length;
      } catch (e) { if (!note.intero) throw e; console.error(e); entra = false; }
      // la parte che riscrive le note non entra: l'app funziona lo stesso, le note restano con le parole dette
      if (!entra) { localStorage.setItem("consegne-solo-voce", modelli.voce.id); await scegliModelli(); }
    }
    localStorage.setItem(chiavePronti(), JSON.stringify(elenco.filter((f) => !mancanti.includes(f)).map(nomeFile)));
    localStorage.removeItem("consegne-prova");
  } catch (e) {
    console.error(e);
    await statoCasa();
    $("#stato").textContent = navigator.onLine ? "Preparazione non riuscita. Riprova. (" + String(e && e.message || e).slice(0, 160) + ")" : "Serve la rete, solo questa volta.";
    return;
  }
  statoCasa();
}

// ------------------------------------------------------------------ ascolto
let asc = null;          // registrazione in corso
let codaTr = Promise.resolve(), inCoda = 0;

function nuovaConsegna() {
  const ora = new Date(), h = ora.getHours();
  return { id: "c" + ora.getTime().toString(36), creato: ora.getTime(), titolo: "Consegne " + (h < 11 ? "del mattino" : h < 18 ? "del pomeriggio" : "della sera"),
    stato: "ascolto", pezzi: [], pazienti: [], finestre: [], interruzioni: [] };
}

// Un pezzo di registrazione: prima sul disco (se l'app si chiude non si perde), poi, se c'è voce, in coda per il riconoscimento.
// L'audio resta sul dispositivo con le consegne, pause comprese, finché non lo elimina chi usa l'app.
async function accoda(c, pcm, t, voce = true) {
  const n = c.prossimoPezzo = (c.prossimoPezzo || 0) + 1;
  if (voce) { inCoda++; aggiornaCoda(); }
  await tx("audio", "readwrite", (s) => s.put({ id: c.id, n, t, i16: true, muto: !voce, pcm: L.inInteri(pcm).buffer }));
  if (!voce) return;
  codaTr = codaTr.then(() => trascrivi(c, n, t, pcm)).catch((e) => console.error(e));
  return codaTr;
}
async function trascrivi(c, n, t, pcm) {
  try {
    await motore("caricaVoce", { modello: modelli.voce });
    const { testo } = await motore("trascrivi", { audio: pcm }, null, [pcm.buffer]);
    if (!L.inventata(testo)) { c.pezzi.push({ n, t, testo }); c.pezzi.sort((a, b) => a.n - b.n); $("#vivo").textContent = testo; }
    (c.sentiti ||= []).push(n);       // trascritto: se l'app si chiude a metà non si rifà
    await salva(c);
  } finally { inCoda--; aggiornaCoda(); }
}
function aggiornaCoda() { $("#asc-coda").textContent = inCoda > 1 ? "Trascrizione in corso · " + inCoda + " parti in coda" : ""; }

// Riceve blocchi da 0,1 s e li raggruppa in pezzi tagliati sulle pause. Usato dal microfono e dai file importati.
function tagliatore(c, suPezzo) {
  let blocchi = [], energie = [], fondo = 0.01, t0 = 0, t = 0;
  const chiudi = (k) => {
    const soglia = Math.max(0.004, fondo * 3);
    const parlato = energie.slice(0, k).filter((e) => e > soglia).length / k;
    const pcm = new Float32Array(k * 1600);
    blocchi.slice(0, k).forEach((b, i) => pcm.set(b, i * 1600));
    const inizio = t0;
    blocchi = blocchi.slice(k); energie = energie.slice(k); t0 = t - blocchi.length * 0.1;
    return suPezzo(pcm, inizio, parlato > 0.08 && k >= 8);
  };
  return {
    blocco(b) {
      let somma = 0; for (let i = 0; i < b.length; i++) somma += b[i] * b[i];
      const rms = Math.sqrt(somma / b.length);
      fondo = Math.min(rms + 1e-5, fondo * 1.015 + 1e-6);      // rumore di fondo: segue i minimi, risale piano
      blocchi.push(b); energie.push(rms); t += 0.1;
      const k = L.dovetagliare(energie, Math.max(0.004, fondo * 3));
      return { rms, pezzo: k > 0 ? chiudi(k) : null };
    },
    fine() { return blocchi.length ? chiudi(blocchi.length) : null; },
    salta(s) { t += s; t0 += s; },
  };
}

let blocco = null;       // blocco dello schermo acceso
async function tieniAcceso() { try { blocco = navigator.wakeLock ? await navigator.wakeLock.request("screen") : null; } catch { blocco = null; } }

async function inizia() {
  let flusso;
  try { flusso = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, noiseSuppression: true, autoGainControl: true, echoCancellation: false } }); }
  catch { return toast("Serve il permesso di usare il microfono."); }
  const c = nuovaConsegna();
  await salva(c);
  const ctx = new AudioContext({ sampleRate: 16000, latencyHint: "playback" });
  await ctx.audioWorklet.addModule("cattura.js");
  const mic = ctx.createMediaStreamSource(flusso);
  const alti = new BiquadFilterNode(ctx, { type: "highpass", frequency: 90 });      // via rombi e colpi sul tavolo
  const nodo = new AudioWorkletNode(ctx, "cattura");
  const muto = new GainNode(ctx, { gain: 0 });
  mic.connect(alti).connect(nodo).connect(muto).connect(ctx.destination);
  const taglio = tagliatore(c, (pcm, t, voce) => { accoda(c, pcm, t, voce); });
  asc = { c, ctx, flusso, taglio, secondi: 0, pausa: false, ultimo: performance.now() };
  nodo.port.onmessage = ({ data }) => {
    if (!asc || asc.pausa) return;
    const ora = performance.now(), buco = (ora - asc.ultimo) / 1000;
    asc.ultimo = ora;
    if (buco > 3) { c.interruzioni.push({ t: Math.round(asc.secondi), durata: Math.round(buco) }); taglio.salta(buco); asc.secondi += buco; toast("Ascolto ripreso dopo " + Math.round(buco) + " secondi"); }
    const { rms } = taglio.blocco(data);
    asc.secondi += 0.1;
    if (Math.round(asc.secondi * 10) % 10 === 0) $("#tempo").textContent = $("#nero-tempo").textContent = mmss(asc.secondi);
    forzaVoce += (Math.min(1, rms * 14) - forzaVoce) * 0.3;
  };
  flusso.getAudioTracks()[0].onended = () => asc && toast("Microfono scollegato");
  motore("caricaVoce", { modello: modelli.voce }).catch(() => {});
  tieniAcceso();
  $("#tempo").textContent = "00:00"; $("#vivo").textContent = ""; $("#ascolto").classList.remove("in-pausa");
  $("#asc-stato").textContent = "In ascolto"; $("#pausa").textContent = "Pausa";
  mostra("ascolto");
}

document.addEventListener("visibilitychange", () => {
  if (document.visibilityState !== "visible" || !asc) return;
  tieniAcceso();
  if (asc.ctx.state !== "running") asc.ctx.resume();
});

function pausa() {
  asc.pausa = !asc.pausa; asc.ultimo = performance.now();
  $("#ascolto").classList.toggle("in-pausa", asc.pausa);
  $("#asc-stato").textContent = asc.pausa ? "In pausa" : "In ascolto";
  $("#pausa").textContent = asc.pausa ? "Riprendi" : "Pausa";
}

async function fine() {
  const { c, ctx, flusso, taglio } = asc;
  asc = null;
  taglio.fine();
  flusso.getTracks().forEach((t) => t.stop());
  ctx.close();
  if (blocco) blocco.release().catch(() => {});
  $("#nero").hidden = true;
  await elabora(c);
}

async function importa(file) {
  const c = nuovaConsegna();
  c.titolo = file.name.replace(/\.[^.]+$/, "");
  await salva(c);
  mostra("lavoro");
  $("#lav-stato").textContent = "Lettura della registrazione…";
  try {
    const grezzo = await new AudioContext().decodeAudioData(await file.arrayBuffer());
    const off = new OfflineAudioContext(1, Math.ceil(grezzo.duration * 16000), 16000);
    const s = new AudioBufferSourceNode(off, { buffer: grezzo });
    s.connect(new BiquadFilterNode(off, { type: "highpass", frequency: 90 })).connect(off.destination); s.start();
    const pcm = (await off.startRendering()).getChannelData(0);
    const taglio = tagliatore(c, (p, t, voce) => { accoda(c, p, t, voce); });
    for (let i = 0; i + 1600 <= pcm.length; i += 1600) taglio.blocco(pcm.slice(i, i + 1600));
    taglio.fine();
  } catch (e) { console.error(e); toast("Registrazione non leggibile."); return apriCasa(); }
  await elabora(c);
}

// ------------------------------------------------------------------ dalla trascrizione alle note
async function elabora(c, soloNote = false) {
  mostra("lavoro");
  const stato = $("#lav-stato"), barraEl = $("#lav-barra"), passo = (p) => (barraEl.firstElementChild.style.width = Math.round(p * 100) + "%");
  passo(0);
  try {
    if (!soloNote) {
      // pezzi rimasti sul disco da una sessione chiusa a metà
      const fatti = new Set(c.sentiti || c.pezzi.map((p) => p.n));
      if (!inCoda) for (const a of await audioDi(c.id)) if (!a.muto && !fatti.has(a.n)) { inCoda++; codaTr = codaTr.then(() => trascrivi(c, a.n, a.t, L.inReali(interi(a)))); }
      const totale = Math.max(inCoda, 1);
      const giro = setInterval(() => { stato.textContent = "Trascrizione · " + (totale - inCoda) + " di " + totale; passo(0.5 * (totale - inCoda) / totale); }, 300);
      while (inCoda) { await codaTr; await new Promise((r) => setTimeout(r, 50)); }
      clearInterval(giro);
    }
    const testo = c.pezzi.map((p) => p.testo).join(" ").trim();
    if (!testo) { c.stato = "pronta"; c.vuota = true; await salva(c); return apriReport(c); }
    // chi è il paziente lo decide il codice, tratto per tratto; il modello riscrive soltanto in note brevi
    const tratti = L.segmenti(testo);
    c.finestre = tratti.map((t) => t.testo);
    let voci = [], conModello = !!modelli.llm;
    if (conModello) try {
      stato.textContent = "Preparo le note…";
      await motore("caricaLlm", { modello: modelli.llm }, barra(barraEl, stato, "Preparo le note"));
    } catch (e) { console.error(e); conModello = false; c.avviso = "Su questo dispositivo le note restano come sono state dette, senza riassunto."; }
    for (let i = 0; i < tratti.length; i++) {
      stato.textContent = "Note · " + (i + 1) + " di " + tratti.length; passo(0.5 + 0.5 * i / tratti.length);
      let nuove = [];
      if (conModello) try {
        const { testo: uscita } = await motore("genera", { messaggi: L.messaggi(tratti[i]), max: 400 });
        nuove = L.controlla(L.leggiRighe(uscita, tratti[i], i), tratti[i], i);
      } catch (e) { console.error(e); }
      if (!conModello) nuove = L.estraiConRegole(tratti[i], i);       // senza modello restano le frasi così come sono state dette
      voci.push(...nuove);
    }
    if (conModello) motore("libera", { cosa: "llm" });
    // nessun reparto detto: vale quello usato l'ultima volta su questo telefono (si corregge in cima alle note)
    if (voci.every((v) => !v.reparto)) { const solito = localStorage.getItem("consegne-reparto") || ""; voci.forEach((v) => (v.reparto = solito)); }
    c.pazienti = L.fondi(voci);
    c.stato = "pronta";
    await salva(c);
    apriReport(c);
  } catch (e) {
    console.error(e);
    await salva(c);
    toast("Elaborazione interrotta: le consegne restano salvate.");
    apriCasa();
  }
}

// ------------------------------------------------------------------ note (tutto modificabile)
let aperta = null, salvaT;
const segna = () => { clearTimeout(salvaT); salvaT = setTimeout(() => aperta && salva(aperta), 400); };

function apriReport(c) {
  aperta = c;
  $("#rep-titolo").value = c.titolo;
  const daFare = c.pazienti.reduce((n, p) => n + p.note.filter((x) => x.cat === "DA FARE" && !x.fatto).length, 0);
  $("#rep-sotto").textContent = new Date(c.creato).toLocaleString("it-IT", { dateStyle: "long", timeStyle: "short" }) +
    " · " + c.pazienti.filter((p) => p.letto !== "generale").length + " pazienti · " + daFare + " da fare";
  const avvisi = [c.avviso, c.soloAudio && "Di queste consegne resta solo la registrazione audio.", c.vuota && "Non ho sentito parlare. Si può scrivere a mano o riprovare.",
    (c.interruzioni || []).length && "Ascolto interrotto " + c.interruzioni.map((i) => "al minuto " + mmss(i.t) + " per " + i.durata + " s").join(", ") + ": controllare che non manchi nulla."].filter(Boolean);
  $("#rep-avviso").hidden = !avvisi.length; $("#rep-avviso").textContent = avvisi.join(" ");
  $("#trascr-testo").value = c.pezzi.map((p) => p.testo).join("\n");
  disegna();
  mostraAudio(c);
  mostra("report");
}

// La registrazione si riascolta dalle note; il file si prepara solo quando la si apre.
let suono = null;
async function mostraAudio(c) {
  const d = $("#audio"), a = $("#audio-suono");
  a.pause(); a.removeAttribute("src"); d.open = false; d.hidden = true;
  if (suono) { URL.revokeObjectURL(suono); suono = null; }
  if (c && await tx("audio", "readonly", (s) => s.count(pezziDi(c.id))) && aperta === c) d.hidden = false;
}

function disegna() {
  const c = aperta, radice = $("#pazienti");
  const nodi = [];
  let reparto = null;
  for (const p of c.pazienti) {
    if ((p.reparto || "") !== reparto) {
      reparto = p.reparto || "";
      const qui = reparto, campo = el("input", { className: "reparto", value: reparto, placeholder: "Reparto", ariaLabel: "Reparto" });
      let vecchio = qui;
      campo.oninput = () => { const nuovo = campo.value.trim(); c.pazienti.forEach((x) => { if ((x.reparto || "") === vecchio) x.reparto = nuovo; }); vecchio = nuovo; localStorage.setItem("consegne-reparto", nuovo); segna(); };
      nodi.push(el("label", { className: "rep" }, el("span", { textContent: "Reparto" }), campo));
    }
    nodi.push(scheda(p));
  }
  radice.replaceChildren(...nodi);
}

function scheda(p) {
  const c = aperta, generale = p.letto === "generale";
  const carta = el("div", { className: "card paz" });
  const letto = el("input", { className: "letto", value: generale ? "" : p.letto, placeholder: "Letto", ariaLabel: "Letto", hidden: generale });
  const nome = el("input", { className: "nome", value: generale ? "Generale" : p.nome, placeholder: "Nome e cognome", ariaLabel: "Nome e cognome", readOnly: generale });
  letto.oninput = () => { p.letto = letto.value.trim(); segna(); };
  nome.oninput = () => { if (!generale) { p.nome = nome.value.trim(); segna(); } };
  carta.append(el("div", { className: "paz-testa" }, letto, nome));
  for (const cat of L.CATEGORIE) {
    const note = p.note.filter((n) => n.cat === cat);
    if (!note.length) continue;
    carta.append(el("p", { className: "cat " + cat.replace(" ", "-"), textContent: L.ETICHETTE[cat] }));
    for (const n of note) {
      const riga = el("div", { className: "nota" + (n.dubbio ? " dubbio" : "") + (n.fatto ? " fatto" : "") });
      if (cat === "DA FARE") { const sp = el("input", { type: "checkbox", checked: !!n.fatto, ariaLabel: "Fatto" }); sp.onchange = () => { n.fatto = sp.checked; riga.classList.toggle("fatto", n.fatto); segna(); }; riga.append(sp); }
      const t = el("div", { className: "testo", contentEditable: "plaintext-only", textContent: n.testo, role: "textbox", ariaLabel: "Nota" });
      t.oninput = () => { n.testo = t.textContent; if (n.dubbio) { delete n.dubbio; riga.classList.remove("dubbio"); riga.querySelector(".verifica")?.remove(); } segna(); };
      t.onblur = () => { if (!n.testo.trim()) { p.note.splice(p.note.indexOf(n), 1); segna(); disegna(); } };
      riga.append(t);
      if (n.dubbio) riga.append(el("span", { className: "verifica", textContent: "verificare" }));
      const altro = el("button", { className: "altro", type: "button", textContent: "⋯", ariaLabel: "Sposta, cambia o elimina" });
      altro.onclick = () => apriScheda(p, n);
      riga.append(altro);
      carta.append(riga);
    }
  }
  const piu = el("button", { className: "piu", type: "button", textContent: "+ Aggiungi una nota" });
  piu.onclick = () => { p.note.push({ cat: "SITUAZIONE", testo: "" }); disegna(); [...document.getElementById(p.id).querySelectorAll(".testo")].find((x) => !x.textContent)?.focus(); };
  carta.append(piu);
  carta.id = p.id;
  return carta;
}

function apriScheda(p, n) {
  const c = aperta, d = $("#scheda");
  $("#sch-cat").replaceChildren(...L.CATEGORIE.map((cat) => {
    const b = el("button", { type: "button", textContent: L.ETICHETTE[cat], ariaPressed: String(n.cat === cat) });
    b.onclick = () => { n.cat = cat; [...$("#sch-cat").children].forEach((x) => (x.ariaPressed = String(x === b))); };
    return b;
  }));
  $("#sch-paz").replaceChildren(...c.pazienti.map((x) => el("option", { value: x.id, textContent: (x.reparto ? x.reparto + " · " : "") + L.titolo(x), selected: x === p })));
  const fonte = n.f != null && c.finestre && c.finestre[n.f];
  $("#sch-fonte-t").hidden = $("#sch-fonte").hidden = !fonte;
  $("#sch-fonte").textContent = fonte || "";
  $("#sch-elimina").onclick = () => { p.note.splice(p.note.indexOf(n), 1); d.close(); };
  d.onclose = () => {
    const dest = c.pazienti.find((x) => x.id === $("#sch-paz").value);
    if (dest && dest !== p && p.note.includes(n)) { p.note.splice(p.note.indexOf(n), 1); dest.note.push(n); }
    c.pazienti = c.pazienti.filter((x) => x.note.length || x === dest);
    segna(); disegna();
  };
  d.showModal();
}

async function condividi() {
  const testo = L.comeTesto(aperta);
  if (navigator.share) try { await navigator.share({ title: aperta.titolo, text: testo }); return; } catch (e) { if (e.name === "AbortError") return; }
  copia();
}
async function copia() { try { await navigator.clipboard.writeText(L.comeTesto(aperta)); toast("Note copiate"); } catch { toast("Copia non riuscita"); } }

// ------------------------------------------------------------------ inizio
async function apriCasa() {
  aperta = null;
  mostraAudio(null);
  mostra("casa");
  const lista = (await tutte()).sort((a, b) => b.creato - a.creato);
  $("#elenco-titolo").hidden = !lista.length;
  $("#elenco").replaceChildren(...lista.map((c) => {
    const sospesa = c.stato !== "pronta";
    const b = el("button", { type: "button", className: sospesa ? "sospesa" : "" }, el("span", { textContent: c.titolo }),
      el("small", { textContent: new Date(c.creato).toLocaleString("it-IT", { dateStyle: "medium", timeStyle: "short" }) + (sospesa ? " · da completare" : c.soloAudio ? " · solo audio" : " · " + c.pazienti.filter((p) => p.letto !== "generale").length + " pazienti") }));
    b.onclick = () => sospesa ? (pronti() ? elabora(c) : toast("Prima prepara l’app.")) : apriReport(c);
    return el("li", {}, b);
  }));
  await statoCasa();
}

$("#registra").onclick = inizia;
$("#prepara").onclick = prepara;
$("#pausa").onclick = pausa;
$("#fine").onclick = fine;
$("#file").onchange = (e) => { const f = e.target.files[0]; e.target.value = ""; if (f) pronti() ? importa(f) : toast("Prima prepara l’app."); };
$("#tasca").onclick = () => ($("#nero").hidden = false);
$("#nero").ondblclick = () => ($("#nero").hidden = true);
let tocco = 0;
$("#nero").ontouchend = (e) => { e.preventDefault(); const t = Date.now(); if (t - tocco < 400) $("#nero").hidden = true; tocco = t; };
$("#indietro").onclick = async () => { if (aperta) { clearTimeout(salvaT); await salva(aperta); } apriCasa(); };
$("#rep-titolo").oninput = () => { aperta.titolo = $("#rep-titolo").value; segna(); };
$("#piu-paziente").onclick = () => { const ultimo = aperta.pazienti.at(-1); aperta.pazienti.push({ id: "p" + Date.now().toString(36), reparto: ultimo ? ultimo.reparto || "" : localStorage.getItem("consegne-reparto") || "", letto: "", nome: "", note: [{ cat: "SITUAZIONE", testo: "" }] }); disegna(); $("#pazienti").lastElementChild.querySelector(".letto").focus(); };
$("#condividi").onclick = condividi;
$("#copia").onclick = copia;
$("#stampa").onclick = () => print();
$("#rigenera").onclick = async () => {
  if (!confirm("Rifare le note dalla trascrizione? Le modifiche fatte alle note vanno perse.")) return;
  aperta.pezzi = $("#trascr-testo").value.split("\n").filter((t) => t.trim()).map((testo, i) => ({ n: i + 1, t: 0, testo }));
  delete aperta.vuota; delete aperta.avviso;
  elabora(aperta, true);
};
$("#audio").ontoggle = async () => {
  const c = aperta;
  if (!$("#audio").open || suono || !c) return;
  const file = L.wav((await audioDi(c.id)).map(interi));
  if (aperta !== c) return;
  $("#audio-suono").src = suono = URL.createObjectURL(file);
};
// L'audio non si elimina mai da solo: se c'è, lo decide chi elimina le consegne.
$("#elimina").onclick = async () => {
  const c = aperta, d = $("#via");
  let scelta = "tutto";
  if ($("#audio").hidden) { if (!confirm("Eliminare queste consegne da questo dispositivo?")) return; }
  else {
    $("#via-note").hidden = !!c.soloAudio; d.returnValue = ""; d.showModal();
    scelta = await new Promise((ok) => (d.onclose = () => ok(d.returnValue)));
    if (!scelta) return;
  }
  clearTimeout(salvaT);
  if (scelta === "note") {      // restano titolo, data e registrazione
    Object.assign(c, { pazienti: [], pezzi: [], finestre: [], interruzioni: [], stato: "pronta", soloAudio: true });
    delete c.avviso; delete c.vuota;
    await salva(c);
  } else {
    await tx("consegne", "readwrite", (s) => s.delete(c.id));
    await tx("audio", "readwrite", (s) => s.delete(pezziDi(c.id)));
  }
  apriCasa();
};
$("#livello").onchange = () => { localStorage.setItem("consegne-livello", $("#livello").value); for (const k of ["consegne-solo-voce", "consegne-senza-gpu", "consegne-prova"]) localStorage.removeItem(k); statoCasa(); };
$("#svuota").onclick = async () => {
  if (!confirm("Liberare spazio? L’app andrà preparata di nuovo. Le consegne salvate restano.")) return;
  await caches.delete("transformers-cache");
  await (await navigator.storage.getDirectory()).removeEntry("modelli", { recursive: true }).catch(() => {});
  Object.keys(localStorage).filter((k) => k.startsWith("consegne-pronti:") || ["consegne-solo-voce", "consegne-senza-gpu", "consegne-prova"].includes(k)).forEach((k) => localStorage.removeItem(k));
  statoCasa();
};

// Onda in caratteri: in ascolto segue la voce, mentre si preparano le note scorre da sola. Ferma se il sistema chiede meno movimento.
let forzaVoce = 0;
const calmo = matchMedia("(prefers-reduced-motion: reduce)");
setInterval(() => {
  if (document.hidden) return;
  const t = calmo.matches ? 0 : performance.now() / 1000;
  if (!$("#ascolto").hidden) { if (asc && !asc.pausa) $("#asc-onda").textContent = L.onda(t, forzaVoce); }
  else if (!$("#lavoro").hidden) $("#lav-onda").textContent = L.onda(t, 0.75);
}, 66);

let invito = null;
addEventListener("beforeinstallprompt", (e) => { e.preventDefault(); invito = e; $("#installa").hidden = false; });
$("#installa").onclick = () => invito && invito.prompt();
$("#installa-ios").hidden = !(/iPhone|iPad/.test(navigator.userAgent) && !navigator.standalone);
addEventListener("beforeunload", (e) => { if (asc) e.preventDefault(); });

if ("serviceWorker" in navigator) navigator.serviceWorker.register("sw.js");
await apriCasa();
// registrazione arrivata da «Condividi» (Android)
if (new URLSearchParams(location.search).has("condiviso")) {
  history.replaceState(null, "", "./");
  const r = await (await caches.open("consegne-condiviso")).match("audio");
  await caches.delete("consegne-condiviso");
  if (r) pronti() ? importa(new File([await r.blob()], decodeURIComponent(r.headers.get("X-Name") || "Registrazione"))) : toast("Prima prepara l’app, poi condividi di nuovo.");
}
