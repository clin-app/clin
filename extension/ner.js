// Clin - modello per i nomi nel browser, lo stesso del servizio locale su computer, eseguito con
// onnxruntime-web in WebAssembly. Due modelli possibili, secondo cio' che la build ha messo in vendor/gliner/model:
//   CLINER (gliner2_config.json): GLiNER2 addestrato da Clin sui documenti clinici, tools/export_gliner2_onnx.py
//   GLiNER (gliner_config.json):  urchade/gliner_multi_pii-v1, tools/export_gliner_onnx.py
// Trova i nomi e gli indirizzi senza etichetta ("Elira Shehu, 45enne, giunge in PS").
// Se model.onnx e' incluso nell'estensione (build locale/GitHub) non fa alcuna richiesta di rete;
// nella build per il Chrome Web Store lo scarica una sola volta da GitHub Releases, ne verifica
// l'impronta SHA-256 e lo salva nella Cache API del browser per funzionare poi 100% offline.

const BASE = new URL("vendor/gliner/", location.href).href;
// modello da scaricare una volta sola quando non e' incluso (build per il Chrome Web Store), secondo quale
// dei due la build ha previsto; impronta SHA-256 verificata prima di usarlo
const REMOTES = {
  gliner: { cache: "clin-gliner-v1", url: "https://github.com/clin-app/clin/releases/download/modello-gliner-v1/model.onnx",
            sha: "559ae3e5c5303b008796a4543b315a66812c9458f4c8196bc91de291c2db716e" },
  cliner: { cache: "clin-cliner-v1", url: "https://github.com/clin-app/clin/releases/download/modello-cliner-v1/model.onnx",
            sha: "b27fef2f55b1d7483652619ba1070d786b51c8b98d369b0789321665985c21b5" },
};
const remote = async () => REMOTES[(await cliner()) ? "cliner" : "gliner"];
const LABELS = ["person", "address"];
const CHUNK = 1200, OVERLAP = 120;   // caratteri: il modello legge al massimo 384 token per volta

let model = null, loading = null, localOk = null, tokenizerOk = null, clinerCfg;

// CLINER: etichette e larghezza massima scritte dall'esportazione; null se il modello incluso e' GLiNER
async function cliner() {
  if (clinerCfg !== undefined) return clinerCfg;
  try {
    const r = await fetch(BASE + "model/gliner2_config.json");
    clinerCfg = r.ok ? await r.json() : null;
  } catch (_) { clinerCfg = null; }
  return clinerCfg;
}
let downloading = null, downloadProgress = 0, downloadError = "";

async function hasLocalModel() {
  if (localOk !== null) return localOk;
  try { localOk = (await fetch(BASE + "model/model.onnx", { method: "HEAD" })).ok; }
  catch (_) { localOk = false; }
  return localOk;
}

async function hasTokenizer() {
  if (tokenizerOk !== null) return tokenizerOk;
  try { tokenizerOk = (await fetch(BASE + "model/tokenizer.json", { method: "HEAD" })).ok; }
  catch (_) { tokenizerOk = false; }

  return tokenizerOk;
}

async function getCachedResponse() {
  if (typeof caches === "undefined") return null;
  try {
    const { cache: name, url } = await remote();
    const cache = await caches.open(name);
    return (await cache.match(url)) || null;
  } catch (_) {
    return null;
  }
}

async function sha256Hex(buffer) {
  const digest = await crypto.subtle.digest("SHA-256", buffer);
  return Array.from(new Uint8Array(digest), (b) => b.toString(16).padStart(2, "0")).join("");
}

function startDownload() {
  if (downloading) return downloading;
  downloadProgress = 0;
  downloadError = "";
  downloading = (async () => {
    try {
      const { url: REMOTE_URL, sha: REMOTE_SHA256, cache: CACHE_NAME } = await remote();
      const resp = await fetch(REMOTE_URL, { credentials: "omit", cache: "no-store" });
      if (!resp.ok) throw new Error(`HTTP ${resp.status} scaricando model.onnx`);
      const total = Number(resp.headers.get("content-length")) || 0;
      let bytes;
      if (resp.body && total > 0) {
        bytes = new Uint8Array(total);
        const reader = resp.body.getReader();
        let received = 0;
        while (true) {
          const { done, value } = await reader.read();
          if (done) break;
          if (received + value.length > bytes.length) {
            const grown = new Uint8Array(received + value.length);
            grown.set(bytes.subarray(0, received));
            bytes = grown;
          }
          bytes.set(value, received);
          received += value.length;
          downloadProgress = Math.min(99, Math.round((received / total) * 100));
        }
        if (received < bytes.length) bytes = bytes.subarray(0, received);
      } else {
        bytes = new Uint8Array(await resp.arrayBuffer());
        downloadProgress = 99;
      }
      const actual = await sha256Hex(bytes);
      if (actual !== REMOTE_SHA256) {
        throw new Error(`Impronta SHA-256 non valida per model.onnx (${actual})`);
      }
      if (typeof caches !== "undefined") {
        const cache = await caches.open(CACHE_NAME);
        await cache.put(REMOTE_URL, new Response(bytes, {
          headers: { "Content-Type": "application/octet-stream", "Content-Length": String(bytes.byteLength) },
        }));
      }
      downloadProgress = 100;
      return bytes;
    } catch (err) {
      downloadError = String(err.message || err);
      console.error("[Clin GLiNER download]", err);
      throw err;
    } finally {
      downloading = null;
    }
  })();
  return downloading;
}

export function status() {
  if (model) return { state: "ready", progress: 100 };
  if (downloading) return { state: "downloading", progress: downloadProgress };
  if (loading) return { state: "loading", progress: 0 };
  if (downloadError) return { state: "error", progress: 0, error: downloadError };
  return { state: "missing", progress: 0 };
}

export async function available() {
  if (model) return true;
  if (await hasLocalModel()) return true;
  if (!(await hasTokenizer())) return false;
  return Boolean(await getCachedResponse());
}

async function resolveModelSource(preloadedBytes = null) {
  if (await hasLocalModel()) return BASE + "model/model.onnx";
  if (preloadedBytes) return preloadedBytes;
  const cached = await getCachedResponse();
  if (cached) return new Uint8Array(await cached.arrayBuffer());
  return null;
}

async function load(preloadedBytes = null) {
  if (model) return model;
  if (!loading) loading = (async () => {
    const modelSource = await resolveModelSource(preloadedBytes);
    if (!modelSource) throw new Error("model.onnx non disponibile");
    const { Gliner } = await import("./vendor/gliner/gliner.mjs");
    const { env, AutoTokenizer } = await import("./vendor/gliner/transformers.min.js");
    env.allowRemoteModels = false;      // il tokenizer si legge solo dall'estensione
    env.allowLocalModels = true;
    env.localModelPath = BASE;
    env.useBrowserCache = false;
    const ort = (await import("./vendor/gliner/ort.wasm.min.mjs")).default;
    // piu' thread solo se il documento e' isolato (COOP/COEP nel manifest): altrimenti niente SharedArrayBuffer
    const threads = self.crossOriginIsolated ? Math.max(1, Math.min(4, (navigator.hardwareConcurrency || 2) - 1)) : 1;
    ort.env.wasm.numThreads = threads;
    ort.env.wasm.proxy = false;
    const cfg = await cliner();
    if (cfg) {
      ort.env.wasm.wasmPaths = BASE;
      const session = await ort.InferenceSession.create(modelSource, { executionProviders: ["wasm"] });
      const tokenizer = await AutoTokenizer.from_pretrained("model");
      model = { cliner: clinerModel(ort, session, tokenizer, cfg) };
      return model;
    }
    const g = new Gliner({
      tokenizerPath: "model",
      onnxSettings: { modelPath: modelSource, executionProvider: "wasm", wasmPaths: BASE, multiThread: false },
      transformersSettings: { allowLocalModels: true, useBrowserCache: false },
      maxWidth: 12,
    });
    await g.initialize();
    model = g;
    return g;
  })();
  try { return await loading; } catch (err) { loading = null; throw err; }
}

// Stessa preparazione di clin_ner.cliner_inputs (Python): parole minuscole, tokenizzate una alla volta;
// schema «( [P] entities ( [E] etichetta ... ) ) [SEP_TEXT]» davanti al testo.
const CLINER_WORD = /(?:https?:\/\/[^\s]+|www\.[^\s]+)|[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,}|@[a-z0-9_]+|[\p{L}\p{N}_]+(?:[-_][\p{L}\p{N}_]+)*|\S/giu;
function clinerModel(ort, session, tokenizer, cfg) {
  const pieces = new Map();
  const piece = (t) => {
    let ids = pieces.get(t);
    if (!ids) {
      // lo spazio davanti fa da inizio di parola («▁»), come nel tokenizer Python; i segnaposto [P] [E] no
      ids = tokenizer.encode(/^\[[A-Z_]+\]$/.test(t) ? t : " " + t, null, { add_special_tokens: false });
      if (pieces.size > 50000) pieces.clear();
      pieces.set(t, ids);
    }
    return ids;
  };
  const head = ["(", "[P]", "entities", "(", ...cfg.labels.flatMap((l) => ["[E]", l]), ")", ")", "[SEP_TEXT]"];
  const i64 = (a, dims) => new ort.Tensor("int64", BigInt64Array.from(a, BigInt), dims);
  function inputs(text) {
    if (!/[.!?]$/.test(text)) text += ".";
    const words = [...text.matchAll(CLINER_WORD)].map((m) => [m[0].toLowerCase(), m.index, m.index + m[0].length]);
    const ids = [], schema = [], pos = [];
    for (const t of head) {
      if (t === "[P]" || t === "[E]") schema.push(ids.length);
      ids.push(...piece(t));
    }
    for (const [w] of words) {
      pos.push(ids.length);
      ids.push(...piece(w));
    }
    return { words, ids, schema, pos };
  }
  // [[etichetta, inizio, fine]]: per ogni etichetta vince l'intervallo piu' sicuro tra quelli che si toccano
  async function predict(text, threshold = 0.5) {
    const { words, ids, schema, pos } = inputs(text);
    if (!words.length) return [];
    const out = await session.run({
      input_ids: i64(ids, [1, ids.length]), attention_mask: i64(ids.map(() => 1), [1, ids.length]),
      text_positions: i64(pos, [pos.length]), schema_positions: i64(schema, [schema.length]),
    });
    const count = out.count.data;
    let best = 0;
    for (let i = 1; i < count.length; i++) if (count[i] > count[best]) best = i;
    if (best === 0) return [];           // il modello dice: nessun dato in questo testo
    const sc = out.scores.data, L = words.length, W = cfg.max_width, found = [];
    cfg.labels.forEach((lab, f) => {
      const cand = [];
      for (let s = 0; s < L; s++) for (let w = 0; w < W && s + w < L; w++) {
        const v = sc[(f * L + s) * W + w];
        // una parola sola come persona solo se il modello e' sicuro (come clin_ner.CLINER_SINGLE)
        if (v >= threshold && !(lab === "person" && w === 0 && v < cfg.single)) cand.push([v, words[s][1], words[s + w][2]]);
      }
      cand.sort((a, b) => b[0] - a[0]);
      const kept = [];
      for (const [, a, b] of cand) {
        if (a < text.length && !kept.some(([x, y]) => a < y && x < b)) kept.push([a, b]);
      }
      for (const [a, b] of kept) found.push([lab, a, b]);
    });
    return found.sort((a, b) => a[1] - b[1]);
  }
  return { inputs, predict, kinds: cfg.kinds };
}

// per le prove (tools/prova_estensione.py): identificativi dei token e dati trovati da CLINER
export async function clinerProbe(text) {
  const m = await load();
  if (!m.cliner) return null;
  return { ids: m.cliner.inputs(text).ids, dati: (await m.cliner.predict(text)).map(([lab, a, b]) => [lab, text.slice(a, b)]) };
}

function chunks(text) {
  const out = [];
  for (let start = 0; start < text.length; ) {
    let end = Math.min(text.length, start + CHUNK);
    if (end < text.length) {  // si taglia su uno spazio, mai a meta' di una parola
      const cut = text.lastIndexOf(" ", end);
      if (cut > start + CHUNK / 2) end = cut;
    }
    out.push(text.slice(start, end));
    if (end >= text.length) break;
    start = Math.max(end - OVERLAP, start + 1);
  }
  return out;
}

// parole tutte minuscole o tutte maiuscole con l'iniziale maiuscola ("paola de santis", "ГЛЕБ ЗАЙЦЕВ"):
// GLiNER le riconosce come nomi solo cosi'. Stessa lunghezza del testo, come clin_llm.case_normalized
const WORD = /[\p{L}]+(?:['’\-][\p{L}]+)*/gu;
function caseNormalized(text) {
  return text.replace(WORD, (w) => {
    if (w.length < 2 || !(w === w.toLowerCase() || w === w.toUpperCase())) return w;
    const c = w[0].toUpperCase() + w.slice(1).toLowerCase();
    return c.length === w.length ? c : w;
  });
}

// risultati per brano gia' analizzato: la revisione rielabora lo stesso documento a ogni spunta,
// e il modello e' la parte piu' lenta. Chiave: il brano; valore: Map("valore|etichetta" -> [valore, tipo])
const memo = new Map();
const MEMO_MAX = 1500;

// sink[i]: Map in cui finiscono le entita' del brano parts[i]
async function run(g, parts, sink, original, avanza) {
  if (g.cliner) {   // CLINER legge gia' in minuscolo: una sola passata; tipi come clin_ner.CLINER_KINDS
    for (let i = 0; i < parts.length; i++) {
      await avanza?.(i, parts.length);
      for (const [lab, a, b] of await g.cliner.predict(parts[i])) {
        const value = parts[i].slice(a, b).trim();
        if (value && g.cliner.kinds[lab]) sink[i].set(value + "|" + lab, [value, g.cliner.kinds[lab]]);
      }
    }
    return;
  }
  for (let i = 0; i < parts.length; i += 4) {
    const batch = parts.slice(i, i + 4);
    await avanza?.(i, parts.length);
    const res = await g.inference({ texts: batch, entities: LABELS, flatNer: true, threshold: 0.5 });
    res.forEach((list, k) => {
      for (const e of list) {
        const value = (e.spanText || "").trim();
        if (!value) continue;
        const kind = e.label === "person" ? "PERSONA" : "INDIRIZZO";
        if (original) {  // dal testo normalizzato si torna a tutte le forme scritte nel documento
          const src = original[i + k], norm = batch[k];
          let from = 0;
          while (true) {
            const at = norm.indexOf(value, from);
            if (at < 0) break;
            const raw = src.slice(at, at + value.length);
            if (raw) sink[i + k].set(raw + "|" + e.label, [raw, kind]);
            from = at + Math.max(1, value.length);
          }
        } else {
          sink[i + k].set(value + "|" + e.label, [value, kind]);
        }
      }
    });
  }
}

// Negli elenchi lunghi (esami, parametri, diario) le righe sono quasi tutte uguali, numeri a parte: il modello ne legge una
// per forma. Le righe con qualcosa che somiglia a un codice o a un telefono si leggono tutte. I valori trovati si cercano poi in tutto il documento, quindi una riga uguale e' coperta lo stesso; se in una
// riga trova un dato che contiene cifre (un indirizzo con il civico) rilegge tutte quelle della stessa forma.
const forma = (riga) => riga.replace(/\d/g, "#").trim();
const codice = (riga) => /\d{5}|\p{L}[-\/_.]?\d{3}| \d{4}|(\d[ .\-\/]?){7}/u.test(riga.replace(/\b\d{1,2}[\/.\-]\d{1,2}[\/.\-]\d{2,4}\b|\b\d{1,2}:\d{2}\b/g, "|"));
export function diverse(texts) {
  const viste = new Set(), saltate = new Map();
  const ridotti = texts.map((t) => t.split("\n").filter((riga) => {
    const f = forma(riga);
    if (!f || !viste.has(f) || codice(riga)) { viste.add(f); return true; }
    if (f.includes("#")) saltate.set(f, (saltate.get(f) || new Set()).add(riga));
    return false;
  }).join("\n"));
  const lungo = (l) => l.reduce((n, t) => n + t.length, 0);
  // un testo normale resta com'e': il contesto attorno ai nomi aiuta il modello
  return lungo(ridotti) < lungo(texts) * 0.6 ? { ridotti, saltate } : { ridotti: texts, saltate: new Map() };
}

// [(valore, "PERSONA" | "INDIRIZZO")] per tutti i testi; null se il modello non e' ancora pronto.
// avanza(fatti, totale): chiamata prima di ogni brano; se solleva un errore l'analisi si ferma
export async function entities(texts, avanza) {
  if (!(await available())) {
    if (await hasTokenizer()) {
      startDownload().then((bytes) => load(bytes)).catch(() => {});
    }
    return null;
  }
  const g = await load();
  const { ridotti, saltate } = diverse(texts), found = new Map();
  for (const v of await analizza(g, ridotti, avanza)) found.set(v.join("|"), v);
  const conCifre = [...found.values()].map(([v]) => v).filter((v) => /\d/.test(v) && /\p{L}/u.test(v)).map(forma);
  const ancora = [...saltate].filter(([f]) => conCifre.some((c) => f.includes(c))).flatMap(([, righe]) => [...righe]);
  if (ancora.length) for (const v of await analizza(g, [ancora.join("\n")], avanza)) found.set(v.join("|"), v);
  return [...found.values()];
}

async function analizza(g, texts, avanza) {
  const parts = [...new Set(texts.flatMap((t) => chunks(t)).filter((t) => t.trim().length >= 8))];
  const fresh = parts.filter((p) => !memo.has(p));
  if (fresh.length) {
    const sink = fresh.map(() => new Map());
    await run(g, fresh, sink, null, avanza);
    const norm = g.cliner ? fresh : fresh.map(caseNormalized);
    const changed = norm.map((t, i) => (t !== fresh[i] ? i : -1)).filter((i) => i >= 0);
    if (changed.length) await run(g, changed.map((i) => norm[i]), changed.map((i) => sink[i]), changed.map((i) => fresh[i]), avanza);
    if (memo.size + fresh.length > MEMO_MAX) memo.clear();
    fresh.forEach((p, i) => memo.set(p, sink[i]));
  }
  const found = new Map();
  for (const p of parts) for (const [k, v] of memo.get(p) || []) found.set(k, v);
  return [...found.values()];
}

export async function ready() {
  if (await available()) {
    await load();
    return true;
  }
  if (await hasTokenizer()) {
    const bytes = await startDownload();
    await load(bytes);
    return true;
  }
  return false;
}
