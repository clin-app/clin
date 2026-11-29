// Clin - ponte tra l'app web di Clin e l'estensione: la pagina chiede i nomi al modello che l'estensione
// ha gia' sul computer (CLINER o GLiNER). I testi passano dalla pagina all'estensione, mai alla rete.
(() => {
  const here = (e) => e.source === window && e.origin === location.origin && e.data && e.data.clin;
  const say = (data) => window.postMessage({ ...data, clin: "estensione" }, location.origin);
  window.addEventListener("message", async (e) => {
    if (!here(e) || e.data.clin !== "app") return;
    const { id, op, texts } = e.data;
    if (op === "ping") { say({ id, ok: true, version: chrome.runtime.getManifest().version }); return; }
    if (op !== "ner" || !Array.isArray(texts)) return;
    try {
      const r = await chrome.runtime.sendMessage({ target: "background", op: "ner", texts: texts.map(String) });
      say({ id, ok: Boolean(r && r.ok), found: r ? r.found : null, ner: r ? r.ner : null, error: r && r.error });
    } catch (err) {
      say({ id, ok: false, error: String(err && err.message || err) });
    }
  });
})();
