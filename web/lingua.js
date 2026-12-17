// Clin - lingua dell'interfaccia (italiano, inglese, francese, tedesco), per l'app web e per l'estensione.
// I testi restano scritti in italiano nel codice: qui si traducono quelli presenti in lingue.json mentre compaiono.
// Cio' che sta in un elemento translate="no" (testi dei pazienti, nomi di file, segnaposto) non si tocca mai.
(() => {
  const TESTI = {};  // lingue.json, inserito dalla costruzione
  const LINGUE = ["it", "en", "fr", "de"], ATTR = ["title", "placeholder", "aria-label"];
  const system = () => { const l = (navigator.language || "en").slice(0, 2).toLowerCase(); return LINGUE.includes(l) ? l : "en"; };
  let lang = system();
  const roots = [], known = new WeakMap();   // nodo -> { attributo o "": [italiano, scritto] }
  const patterns = Object.keys(TESTI).filter((k) => k.includes("{}"))
    .sort((a, b) => b.length - a.length)
    .map((k) => [new RegExp("^" + k.split("{}").map((p) => p.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("([^]+?)") + "$"), k]);

  function t(text) {
    if (lang === "it" || !text) return text;
    const [, before, core, after] = /^(\s*)([^]*?)(\s*)$/.exec(text);
    const key = core.replace(/\s+/g, " "), i = LINGUE.indexOf(lang) - 1;
    if (Object.hasOwn(TESTI, key)) return before + TESTI[key][i] + after;
    for (const [rx, k] of patterns) {
      const m = rx.exec(key);
      if (m) { let n = 0; return before + TESTI[k][i].replace(/\{\}/g, () => t(m[++n])) + after; }
    }
    return text;
  }

  function put(node, slot, value, write) {
    const seen = known.get(node) || known.set(node, {}).get(node), old = seen[slot];
    const it = old && old[1] === value ? old[0] : value;   // scritto da noi: si riparte dall'italiano
    const out = t(it);
    seen[slot] = [it, out];
    if (out !== value) write(out);
  }
  function walk(node) {
    if (node.nodeType === 3) {
      const p = node.parentElement;
      if (p && !p.closest("[translate='no'],script,style,textarea")) put(node, "", node.data, (v) => { node.data = v; });
      return;
    }
    if (node.nodeType === 1) {
      if (node.closest("[translate='no'],script,style")) return;
      for (const a of ATTR) if (node.hasAttribute(a)) put(node, a, node.getAttribute(a), (v) => node.setAttribute(a, v));
    }
    for (const child of node.childNodes) walk(child);
  }

  globalThis.clinLingua = {
    t, LINGUE,
    get lang() { return lang; },
    set(value) {           // null: come il browser
      lang = LINGUE.includes(value) ? value : system();
      roots.forEach(walk);
    },
    watch(root) {
      roots.push(root);
      walk(root);
      new MutationObserver((list) => {
        for (const m of list) {
          if (m.type === "childList") m.addedNodes.forEach(walk);
          else if (m.type === "attributes") { if (!m.target.closest("[translate='no']") && m.target.hasAttribute(m.attributeName)) put(m.target, m.attributeName, m.target.getAttribute(m.attributeName), (v) => m.target.setAttribute(m.attributeName, v)); }
          else walk(m.target);
        }
      }).observe(root, { subtree: true, childList: true, characterData: true, attributes: true, attributeFilter: ATTR });
    },
  };
})();
