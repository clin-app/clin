// Shifter - motore (Web Worker): riconoscimento vocale e modello di linguaggio, sul dispositivo.
// I modelli arrivano da huggingface.co la prima volta; poi restano sul dispositivo (cartella privata dell'app nel browser) e non serve più la rete.
import { env, pipeline, AutoTokenizer, AutoModelForCausalLM } from "./vendor/transformers/transformers.min.js";

const qui = new URL(".", self.location.href).href;
env.allowLocalModels = false;
env.backends.onnx.wasm.wasmPaths = qui + "vendor/transformers/";
if (!self.crossOriginIsolated) env.backends.onnx.wasm.numThreads = 1;

// Dove restano i file scaricati. La cache normale del browser rifiuta in silenzio i file grandi quando lo spazio è poco
// (e l'app li riscaricava ogni volta): qui si scrive direttamente su disco, a pezzi, e un file «.ok» dice che è intero.
const cartella = () => navigator.storage.getDirectory().then((d) => d.getDirectoryHandle("modelli", { create: true }));
const nome = (k) => String(k.url || k).replace(/^https?:\/\/[^/]+\//, "").replace(/[^\w.-]/g, "_").slice(-180);
const deposito = {
  async match(k) {
    try {
      const d = await cartella(), n = nome(k);
      await d.getFileHandle(n + ".ok");
      const f = await (await d.getFileHandle(n)).getFile();
      return new Response(f, { headers: { "content-length": String(f.size) } });
    } catch { return undefined; }
  },
  async put(k, risposta) {
    const d = await cartella(), n = nome(k);
    const h = await (await d.getFileHandle(n, { create: true })).createSyncAccessHandle();
    try {
      h.truncate(0);
      // a pezzi, senza una seconda copia intera in memoria: sul telefono non ci sta
      const lettore = risposta.body.getReader();
      for (let at = 0; ;) {
        const { done, value } = await lettore.read();
        if (done) break;
        if (h.write(value, { at }) !== value.length) throw new Error("spazio finito");
        at += value.length;
      }
      h.flush();
    } catch (e) { h.close(); await d.removeEntry(n).catch(() => {}); throw e; }
    h.close();
    await d.getFileHandle(n + ".ok", { create: true });
  },
};
if (navigator.storage && navigator.storage.getDirectory) { env.useBrowserCache = false; env.useCustomCache = true; env.customCache = deposito; }

let voce = null, llm = null;

const scaricati = new Set();
const avanzamento = (id) => (p) => {
  if (p.status === "progress" && p.total) self.postMessage({ id, tipo: "avanzamento", file: p.name + "/" + p.file, fatto: p.loaded, totale: p.total });
  if (p.status === "done" && p.file) scaricati.add(p.name + "/resolve/main/" + p.file);
};

// Che cosa, di ciò che è stato caricato, non è rimasto sul dispositivo: senza rete l'app non partirebbe. Meglio saperlo subito.
async function mancanti() {
  let chiavi;
  if (env.useCustomCache) { chiavi = []; for await (const n of (await cartella()).keys()) if (n.endsWith(".ok")) chiavi.push(n.slice(0, -3)); }
  else chiavi = (await (await caches.open("transformers-cache")).keys()).map((k) => nome(k.url));
  return [...scaricati].filter((f) => !chiavi.includes(nome(f)));
}

async function libera(cosa) {
  if (cosa === "voce" && voce) { await voce.dispose(); voce = null; }
  if (cosa === "llm" && llm) { await llm.modello.dispose(); llm = null; }
}

const azioni = {
  async caricaVoce({ modello }, id) {
    if (voce && voce.id === modello.id) return {};
    await libera("voce"); await libera("llm");      // sul telefono la memoria basta per uno alla volta
    voce = await pipeline("automatic-speech-recognition", modello.id, { device: modello.device, dtype: modello.dtype, progress_callback: avanzamento(id) });
    voce.id = modello.id;
    return {};
  },
  async trascrivi({ audio }) {
    const r = await voce(audio, { language: "italian", task: "transcribe" });
    return { testo: (r.text || "").trim() };
  },
  async caricaLlm({ modello }, id) {
    if (llm && llm.id === modello.id) return {};
    await libera("voce"); await libera("llm");
    const tok = await AutoTokenizer.from_pretrained(modello.id, { progress_callback: avanzamento(id) });
    const m = await AutoModelForCausalLM.from_pretrained(modello.id, { device: modello.device, dtype: modello.dtype, progress_callback: avanzamento(id) });
    llm = { id: modello.id, tok, modello: m };
    return {};
  },
  async genera({ messaggi, max = 700 }) {
    const ingresso = llm.tok.apply_chat_template(messaggi, { add_generation_prompt: true, return_dict: true, enable_thinking: false });
    const n = ingresso.input_ids.dims[1];
    const uscita = await llm.modello.generate({ ...ingresso, max_new_tokens: max, do_sample: false, repetition_penalty: 1.05 });
    return { testo: llm.tok.decode(uscita.slice(null, [n, null])[0], { skip_special_tokens: true }) };
  },
  async libera({ cosa }) { await libera(cosa); return {}; },
  // i modelli girano qui dentro: conta la scheda grafica che si vede da qui, non dalla pagina
  async gpu() {
    const a = navigator.gpu && await navigator.gpu.requestAdapter();
    return { gpu: !!a, f16: !!a && a.features.has("shader-f16") };
  },
  async mancanti() { return { mancanti: await mancanti() }; },
  async elenco() { return { file: [...scaricati] }; },
};

// una richiesta alla volta, nell'ordine di arrivo
let coda = Promise.resolve();
self.onmessage = ({ data }) => {
  coda = coda.then(async () => {
    try { self.postMessage({ id: data.id, ok: true, ...(await azioni[data.tipo](data, data.id)) }); }
    catch (e) { self.postMessage({ id: data.id, ok: false, errore: String(e && e.message || e) }); }
  });
};
