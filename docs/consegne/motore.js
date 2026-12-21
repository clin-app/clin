// Shifter - motore (Web Worker): riconoscimento vocale e modello di linguaggio, sul dispositivo.
// I modelli arrivano da huggingface.co la prima volta; poi la libreria li tiene sul dispositivo (Cache API) e non serve più la rete.
import { env, pipeline, AutoTokenizer, AutoModelForCausalLM } from "./vendor/transformers/transformers.min.js";

const qui = new URL(".", self.location.href).href;
env.allowLocalModels = false;
env.backends.onnx.wasm.wasmPaths = qui + "vendor/transformers/";
if (!self.crossOriginIsolated) env.backends.onnx.wasm.numThreads = 1;

let voce = null, llm = null;

const scaricati = new Set();
const avanzamento = (id) => (p) => {
  if (p.status === "progress" && p.total) self.postMessage({ id, tipo: "avanzamento", file: p.name + "/" + p.file, fatto: p.loaded, totale: p.total });
  if (p.status === "done" && p.file) scaricati.add(p.name + "/resolve/main/" + p.file);
};

// Il browser può rifiutare di tenere un file grande (poco spazio): senza rete l'app non partirebbe. Meglio saperlo subito.
async function salvati() {
  const chiavi = (await (await caches.open("transformers-cache")).keys()).map((k) => k.url);
  return [...scaricati].every((f) => chiavi.some((u) => u.endsWith(f)));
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
  async salvati() { return { salvati: await salvati() }; },
};

// una richiesta alla volta, nell'ordine di arrivo
let coda = Promise.resolve();
self.onmessage = ({ data }) => {
  coda = coda.then(async () => {
    try { self.postMessage({ id: data.id, ok: true, ...(await azioni[data.tipo](data, data.id)) }); }
    catch (e) { self.postMessage({ id: data.id, ok: false, errore: String(e && e.message || e) }); }
  });
};
