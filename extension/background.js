// Clin - service worker dell'estensione.
// Tiene la tabella dei segnaposto in chrome.storage.session (solo in memoria, cancellata
// alla chiusura del browser, invisibile ai siti) e inoltra il lavoro al documento offscreen,
// dove gira il motore (Pyodide + GLiNER). Mantiene vivo il service worker durante le
// elaborazioni lunghe (PDF/OCR) e inoltra lo stato di avanzamento alla scheda.

importScripts("accesso.js");
const MAP_KEY = "map";

// account: senza licenza il motore non parte. Rimettere i nomi (restore) funziona sempre.
const apriAccesso = (come) => chrome.tabs.create({ url: chrome.runtime.getURL("accedi.html") + (come === "crea" || come === "accedi" ? "#" + come : "") });
const CON_ACCESSO = new Set(["anonymize", "redact", "ner"]);
// la pausa vale fino alla chiusura del browser o al prossimo aggiornamento: non resta accesa per sbaglio per giorni
chrome.runtime.onStartup.addListener(() => chrome.storage.local.remove("attivo"));
chrome.runtime.onInstalled.addListener(async () => {
  chrome.storage.local.remove("attivo");
  // le schede dell'app web gia' aperte non hanno ancora il ponte (o hanno quello della versione precedente, che non risponde piu')
  const [{ matches, js }] = chrome.runtime.getManifest().content_scripts.filter((c) => c.js.includes("ponte.js"));
  for (const t of await chrome.tabs.query({ url: matches })) chrome.scripting.executeScript({ target: { tabId: t.id }, files: js }).catch(() => {});
  if (await clinAccesso.manca()) apriAccesso();
});

async function ensureEngine() {
  if (await chrome.offscreen.hasDocument()) return;
  try {
    await chrome.offscreen.createDocument({
      url: "offscreen.html",
      reasons: ["WORKERS"],
      justification: "Motore di pseudonimizzazione locale (Python/WebAssembly)",
    });
  } catch (err) {
    if (!String(err).includes("single offscreen")) throw err;  // gia' in creazione
  }
}

async function getMap() {
  return (await chrome.storage.session.get(MAP_KEY))[MAP_KEY] || {};
}

async function engine(op, payload) {
  await ensureEngine();
  if (op === "anonymize" || op === "redact")      // tipi di documento insegnati dalla struttura, arrivati con la licenza
    payload = { ...payload, modelli: (await chrome.storage.local.get("conto")).conto?.modelli || [] };
  // In Manifest V3 il service worker puo' essere sospeso dopo ~30s di attesa:
  // un ping periodico all'API Chrome lo mantiene attivo finche' offscreen non risponde.
  const keepAlive = setInterval(() => {
    try { chrome.runtime.getPlatformInfo(() => {}); } catch (_) {}
  }, 15000);
  try {
    for (let i = 0; i < 6; i++) {  // il documento appena creato puo' non ascoltare ancora
      const res = await chrome.runtime.sendMessage({ target: "offscreen", op, ...payload }).catch(() => null);
      if (res) return res;
      await new Promise((r) => setTimeout(r, 350));
    }
    throw new Error("motore non disponibile");
  } finally {
    clearInterval(keepAlive);
  }
}

// ---------------------------------------------------------------- conteggi per la struttura
// Con l'account partono verso la piattaforma della struttura soltanto conteggi: quante volte, dove, quale tipo di
// documento, quanti dati coperti. Mai testi, nomi di file, indirizzi. Senza account non parte nulla.
// shortcut: il gettone sta in storage.local, leggibile anche da content.js; da' accesso solo a conteggi e scrittura.
const SISTEMI = { "chatgpt.com": "chatgpt", "chat.openai.com": "chatgpt", "claude.ai": "claude", "gemini.google.com": "gemini", "copilot.microsoft.com": "copilot", "chat.mistral.ai": "mistral" };
async function piattaforma(conto, percorso, corpo) {
  let r;
  try {
    r = await fetch(conto.url + percorso, {
      method: "POST", headers: { "Content-Type": "application/json", ...(conto.gettone ? { Authorization: `Bearer ${conto.gettone}` } : {}) },
      body: JSON.stringify(corpo), credentials: "omit", cache: "no-store", referrerPolicy: "no-referrer", redirect: "error",
    });
  } catch (_) { throw new Error("Servizio Clin non raggiungibile."); }
  const d = await r.json().catch(() => ({}));
  if (r.ok) return d;
  throw Object.assign(new Error(d.error?.message || "Servizio Clin non raggiungibile."), { stato: r.status });
}
let invio = Promise.resolve();
function conta(e, chat) {
  invio = invio.then(async () => {
    const { conto, lingua = "it", uso = [] } = await chrome.storage.local.get(["conto", "lingua", "uso"]);
    if (!conto) return;
    const coda = [...uso, { ...e, ...(chat ? { canale: "chat", sistema: SISTEMI[chat] || "nessuno" } : { canale: "barra" }),
      lingua, versione: chrome.runtime.getManifest().version, quando: Math.floor(Date.now() / 1000) }].slice(-200);
    await chrome.storage.local.set({ uso: coda });
    try { await piattaforma(conto, "/v1/uso", { eventi: coda }); await chrome.storage.local.remove("uso"); }
    catch (err) {      // senza rete si riprova al prossimo utilizzo; una coda rifiutata non si ripete
      if (err.stato === 400) await chrome.storage.local.remove("uso");
      if (err.stato === 401) await chrome.storage.local.remove(["uso", "conto"]);
    }
  }).catch((err) => console.error("[Clin]", err));
}

let queue = Promise.resolve();
function serialized(fn) {
  const next = queue.then(fn, fn);
  queue = next.catch(() => {});
  return next;
}

chrome.runtime.onMessage.addListener((msg, sender, reply) => {
  if (!msg || msg.target !== "background" || sender.id !== chrome.runtime.id) return false;
  if (msg.op === "progress") {
    if (msg.tabId) {
      chrome.tabs.sendMessage(msg.tabId, {
        target: "content",
        op: "progress",
        step: msg.step || "",
        pct: typeof msg.pct === "number" ? msg.pct : null,
      }).catch(() => {});
    }
    return false;
  }
  const tabId = sender.tab?.id || null;
  if (msg.op === "lato") {   // pulsante di Clin nella chat: subito, finche' vale il clic
    chrome.sidePanel.open({ windowId: sender.tab?.windowId }).then(() => reply({ ok: true }), (err) => reply({ ok: false, error: String(err.message || err) }));
    return true;
  }
  (async () => {
    try {
      if (CON_ACCESSO.has(msg.op) && await clinAccesso.manca()) throw new Error("serve-accesso");
      if (msg.op === "anonymize") {
        const res = await serialized(async () => {
          const map = await getMap();
          const r = await engine("anonymize", { job: msg.job, items: msg.items, previous: map, review: msg.review, tabId });
          if (r.error) throw new Error(r.error);
          await chrome.storage.session.set({ [MAP_KEY]: { ...(await getMap()), ...r.mapping } });
          return r;
        });
        reply({ ok: true, text: res.text, count: Object.keys(res.mapping || {}).length, notes: res.notes || [], found: res.found || [], indizi: res.indizi || [] });
      } else if (msg.op === "redact") {
        const res = await serialized(async () => {
          const map = await getMap();
          const { book = {} } = await chrome.storage.session.get("book");
          const r = await engine("redact", { job: msg.job, items: msg.items, previous: map, book, review: msg.review, tabId });
          if (r.error) throw new Error(r.error);
          await chrome.storage.session.set({ [MAP_KEY]: { ...(await getMap()), ...r.mapping }, book: r.book });
          return r;
        });
        reply({ ok: true, files: res.files, notes: res.notes || [], found: res.found || [], indizi: res.indizi || [] });
      } else if (msg.op === "ner") {
        const res = await serialized(() => engine("ner", { texts: msg.texts }));
        if (res.error) throw new Error(res.error);
        reply({ ok: true, found: res.found, ner: res.ner });
      } else if (msg.op === "restore") {
        const res = await engine("restore", { text: msg.text, mapping: await getMap() });
        if (res.error) throw new Error(res.error);
        reply({ ok: true, text: res.text });
      } else if (msg.op === "status") {
        const { attivo = true } = await chrome.storage.local.get("attivo");
        // stato del motore senza crearlo: se il documento offscreen non c'e' ancora, e' "in avvio"
        const st = (await chrome.offscreen.hasDocument())
          ? await chrome.runtime.sendMessage({ target: "offscreen", op: "state" }).catch(() => null) : null;
        reply({ ok: true, attivo, n: Object.keys(await getMap()).length,
                engine: Boolean(st?.engine), ner: st?.ner || { state: "loading", progress: 0 } });
      } else if (msg.op === "toggle") {
        await chrome.storage.local.set({ attivo: !!msg.attivo });
        reply({ ok: true });
      } else if (msg.op === "forget") {
        await serialized(() => chrome.storage.session.remove([MAP_KEY, "book"]));
        reply({ ok: true });
      } else if (msg.op === "release") {
        if (await chrome.offscreen.hasDocument()) {
          await chrome.runtime.sendMessage({ target: "offscreen", op: "release", job: msg.job }).catch(() => {});
        }
        reply({ ok: true });
      } else if (msg.op === "font") {
        const buf = new Uint8Array(await (await fetch(chrome.runtime.getURL("fonts/AlbertSans.woff2"))).arrayBuffer());
        let bin = "";
        for (let i = 0; i < buf.length; i += 0x2000) bin += String.fromCharCode.apply(null, buf.subarray(i, i + 0x2000));
        reply({ ok: true, data: btoa(bin) });
      } else if (msg.op === "uso") {
        conta(msg.evento, sender.tab && sender.url && !sender.url.startsWith(location.origin) ? new URL(sender.url).hostname : "");
        reply({ ok: true });
      } else if (msg.op === "accedi") {
        await apriAccesso(msg.come);
        reply({ ok: true });
      } else if (msg.op === "entra" && await clinAccesso.serve()) {
        await clinAccesso.entra(msg.email, msg.password);
        reply({ ok: true });
      } else if (msg.op === "entra") {
        const r = await piattaforma({ url: msg.url }, "/v1/accesso", { email: msg.email, password: msg.password });
        if (r.gettone) await chrome.storage.local.set({ conto: { url: msg.url, gettone: r.gettone, nome: r.nome, struttura: r.struttura?.nome || "" } });
        reply({ ok: true });
      } else if (msg.op === "esci") {
        const { conto } = await chrome.storage.local.get("conto");
        await chrome.storage.local.remove(["conto", "uso"]);
        if (conto) await piattaforma(conto, "/v1/esci", {}).catch(() => {});
        reply({ ok: true });
      } else if (msg.op === "mostrami") {      // la chat nascosta chiede al medico di premere Invio
        if (sender.tab) await chrome.windows.update(sender.tab.windowId, { state: "normal", focused: true });
        reply({ ok: true });
      } else if (msg.op === "warmup") {
        await ensureEngine();
        reply({ ok: true });
      }
    } catch (err) {
      reply({ ok: false, error: String(err.message || err) });
    }
  })();
  return true;  // risposta asincrona
});

// la barra tiene aperto un filo: quando si chiude, si chiude anche la sua finestra della chat nascosta
chrome.runtime.onConnect.addListener((filo) => {
  if (filo.name !== "chat-nascosta" || filo.sender?.id !== chrome.runtime.id) return;
  let tab = null;
  filo.onMessage.addListener((x) => { tab = x; });
  filo.onDisconnect.addListener(() => { if (tab) chrome.tabs.remove(tab).catch(() => {}); });
});

// clic sull'icona: sempre e solo la barra laterale, che legge subito la pagina in primo piano.
// Una chat non e' una cartella clinica: li' la barra si apre senza leggere nulla.
const CHAT = chrome.runtime.getManifest().content_scripts[0].matches.map((m) => m.replace(/\*$/, ""));
chrome.action.onClicked.addListener(async (tab) => {
  if (!tab.id) return;
  chrome.sidePanel.open({ windowId: tab.windowId }).catch((err) => console.error(err));   // subito: vale solo durante il clic
  if (CHAT.some((c) => tab.url?.startsWith(c))) return;
  await chrome.storage.session.set({ scheda: { id: tab.id, url: tab.url || "", title: tab.title || "", t: Date.now() } });
});
