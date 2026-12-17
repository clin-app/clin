// Clin - lettura della pagina aperta. La funzione viene eseguita dentro ogni riquadro della pagina (chrome.scripting):
// deve bastare a se stessa.
//   leggi     testo selezionato, se c'e'; altrimenti tutto il contenuto: scorre fino in fondo ogni parte che scorre, apre le
//             sezioni richiudibili e «mostra altro», ricuce le righe che la pagina toglie mentre si scorre
//   premi     passa a un'altra sezione o alla pagina dopo, fra quelle trovate da «leggi»
//   ferma     interrompe la lettura in corso
// Preme solo comandi che mostrano contenuto: mai quelli che salvano, firmano, cancellano, escono o cambiano paziente.
export async function leggiPagina(op = "leggi", arg = null) {
  if (op === "ferma") { globalThis.clinFerma = true; return null; }
  const SALTA = /^(SCRIPT|STYLE|NOSCRIPT|TEMPLATE|SVG|CANVAS|IFRAME|NAV|BUTTON)$/i, BLOCCO = /^(block|flex|grid|list-item|table|table-row|flow-root|table-caption)$/;
  const MAI = /\b(esci|uscita|logout|log ?out|sign ?out|disconne\w*|elimin\w*|cancell\w*|annull\w*|rimuov\w*|salv[ai]\w*|firm[ai]\w*|conferm\w*|invi[ao]\w*|stamp\w*|scaric\w*|esport\w*|modific\w*|nuov[oaie]|aggiung\w*|inseri\w*|crea|chiud\w*|dimett\w*|trasferi\w*|prenot\w*|delete|remove|save|sign|submit|print|download|export|edit|new|add|create|close|pazienti|patients|(prossim\w+|successiv\w+|precedent\w+|next|previous) (paziente|patient)|paziente (successiv\w+|precedent\w+)|home|agenda|impostazioni|settings|profilo|aiuto|help)\b/i;
  const ALTRO = /^(carica|mostra|visualizza|vedi|leggi|load|show|view|read|see) (altr[ioae]|tutt[ioae]|di più|more|all)( \S+){0,2}$/i;
  const DOPO = /^((pagina )?(successiva|seguente)|next( page)?|[›»>])$/i;
  const pausa = (ms) => new Promise((r) => setTimeout(r, ms));
  const nome = (n) => (n.getAttribute("aria-label") || n.innerText || n.textContent || "").replace(/\s+/g, " ").trim();
  const radice = (n) => { try { return globalThis.chrome?.dom?.openOrClosedShadowRoot(n) || n.shadowRoot; } catch (_) { return n.shadowRoot; } };
  const tutti = (sel, da = document) => { const out = []; const gira = (r) => { for (const n of r.querySelectorAll("*")) { if (n.matches(sel)) out.push(n); const s = radice(n); if (s) gira(s); } }; gira(da); return out; };
  const visibile = (n) => { const r = n.getBoundingClientRect(); return r.width > 0 && r.height > 0 && getComputedStyle(n).visibility !== "hidden"; };
  const spento = (n) => n.disabled || n.getAttribute("aria-disabled") === "true" || /\bdisabled\b/.test(n.className);

  // ---- sezioni della cartella: voci di menu e schede. Le schede interne (role=tab) fanno parte della sezione aperta
  const stessoSito = (a) => { try { return new URL(a.href, location.href).origin === location.origin; } catch (_) { return false; } };
  const voci = () => {
    const viste = new Map(), out = [];
    for (const n of tutti("nav a, nav button, aside a, aside button, [role=navigation] a, [role=navigation] button, [role=tab], [role=treeitem], main a[href], [role=main] a[href], td a[href], li a[href]")) {
      const nomeV = nome(n), scheda = n.getAttribute("role") === "tab";
      if (nomeV.length < 2 || nomeV.length > 70 || MAI.test(nomeV) || DOPO.test(nomeV) || ALTRO.test(nomeV) || !visibile(n) || spento(n) || n.hasAttribute("download") || n.hasAttribute("aria-haspopup") || (n.type === "submit" && n.form)) continue;
      const href = n.getAttribute("href") || "";
      if (n.tagName === "A" && (/^(mailto|tel):/i.test(href) || MAI.test(href.replace(/[/_?=&.-]+/g, " ")) || (!/^(#|javascript:|$)/i.test(href) && !stessoSito(n)))) continue;
      const i = viste.get(nomeV) || 0; viste.set(nomeV, i + 1);
      const qui = n.matches("[aria-current]:not([aria-current=false]), [aria-selected=true]") || (n.tagName === "A" && !/^(#|javascript:|$)/i.test(href) && n.href === location.href);
      out.push({ n, nome: nomeV, i, scheda, qui, menu: scheda || Boolean(n.closest("nav, aside, [role=navigation], [role=tree]")), pdf: /\.pdf($|[?#])/i.test(href) ? n.href : "" });
    }
    return out;
  };
  const dopo = () => tutti("a, button, [role=button]").find((n) => {
    if (n.type === "submit" && n.form) return false;
    const s = nome(n), rel = n.getAttribute("rel") === "next";
    if ((!rel && !DOPO.test(s)) || /pazient|patient/i.test(s) || spento(n) || !visibile(n)) return false;
    // una freccia o «Successiva» vale solo dentro un elenco di pagine: altrove potrebbe cambiare paziente
    for (let c = n.parentElement, k = 0; c && k < 3; c = c.parentElement, k++) if (/pagin/i.test(`${c.className} ${c.getAttribute("aria-label") || ""}`) || /\b\d+\s*(di|of|\/)\s*\d+\b|\b1\s+2\b/.test(c.innerText.slice(0, 300))) return true;
    return false;
  });
  if (op === "premi") {
    const n = arg.dopo ? dopo() : voci().find((v) => v.nome === arg.nome && v.i === arg.i)?.n;
    if (!n) return false;
    const prima = document.body.innerText;
    if (n.tagName === "A" && n.target && n.target !== "_self" && n.href) location.assign(n.href); else n.click();
    // finche' il contenuto non cambia si leggerebbe ancora la sezione di prima
    for (let k = 0; k < 60 && document.body.innerText === prima; k++) await pausa(100);
    return true;
  }
  if (op === "pdf") {      // referto in PDF collegato alla pagina: si prende con la sessione gia' aperta, come farebbe il clic
    const r = await fetch(arg, { credentials: "include" }), b = await r.blob();
    if (!r.ok || b.size > 35 * 1024 * 1024 || (await b.slice(0, 5).text()) !== "%PDF-") return null;
    return new Promise((ok) => { const f = new FileReader(); f.onload = () => ok(f.result.slice(f.result.indexOf(",") + 1)); f.readAsDataURL(b); });
  }

  // ---- testo di cio' che c'e' adesso nella pagina, riga per riga
  const testo = () => {
    let out = "";
    const riga = () => { if (out && !out.endsWith("\n")) out += "\n"; };
    const visita = (n) => {
      if (n.nodeType === 3) { out += n.data.replace(/\s+/g, " "); return; }
      if (n.nodeType !== 1) return;
      // il titolo di una parte richiudibile e' spesso un pulsante
      if (SALTA.test(n.tagName) && !(n.tagName === "BUTTON" && (n.hasAttribute("aria-controls") || n.closest("h1,h2,h3,h4,h5,h6,summary")))) return;
      const st = getComputedStyle(n);
      if (st.display === "none" || st.visibility === "hidden") return;
      if (n.tagName === "BR") { out += "\n"; return; }
      if (/^(INPUT|TEXTAREA|SELECT)$/.test(n.tagName)) {
        if (/^(password|hidden|button|submit|reset|image|file)$/.test(n.type)) return;
        if (/^(checkbox|radio)$/.test(n.type)) out += n.checked ? " [x] " : " [ ] ";
        else out += " " + (n.tagName === "SELECT" ? [...n.selectedOptions].map((o) => o.textContent.trim()).join(", ") : n.value) + " ";
        return;
      }
      const blocco = BLOCCO.test(st.display);
      if (blocco) riga();
      for (const c of n.tagName === "SLOT" ? n.assignedNodes({ flatten: true }) : (radice(n) || n).childNodes) visita(c);
      if (blocco) riga();
      else if (st.display === "table-cell") out += "\t";
    };
    if (document.body) visita(document.body);
    return out.replace(/[  ]+/g, " ").replace(/[ \t]*\n ?/g, "\n").replace(/\n{3,}/g, "\n\n").trim();
  };

  const scelto = String(getSelection() || "").trim();
  if (scelto.length > 40) return { testo: scelto, selezione: true };

  globalThis.clinFerma = false;
  let fine = Date.now() + 150000;                       // oltre due minuti e mezzo si smette e lo si dice
  const basta = () => globalThis.clinFerma || Date.now() > fine;
  let mosso = Date.now();
  const occhio = new MutationObserver(() => { mosso = Date.now(); });
  occhio.observe(document, { childList: true, subtree: true, characterData: true });
  const CARICA = "[aria-busy=true], [role=progressbar], [class*=skeleton i], [class*=spinner i], [class*=loading i]";
  const carica = () => tutti(CARICA).some((n) => { const r = n.getBoundingClientRect(); return r.width > 0 && r.height > 0 && r.bottom > 0 && r.top < innerHeight && getComputedStyle(n).visibility !== "hidden"; });
  // aspetta che la pagina smetta di cambiare (e di mostrare segnaposto di caricamento)
  const ferma = async (minimo, quieto = 120, massimo = 900) => {
    // una scheda nascosta non carica altro contenuto: si riprende quando torna in vista
    while (document.hidden && !globalThis.clinFerma) { await pausa(300); fine += 300; }
    const da = Date.now(); await pausa(minimo);
    while (!basta() && ((Date.now() - mosso < quieto && Date.now() - da < massimo) || (Date.now() - da < 10000 && carica()))) await pausa(40);
  };

  // ---- unisce due letture successive. Le righe presenti una volta sola in entrambe fanno da ancora, nell'ordine; attorno si
  // allineano le uguali. Cosi' una riga tolta dalla pagina resta al suo posto e due valori identici non si confondono
  const unisci = (a, b) => {
    if (!a.length) return b;
    const conta = (r) => { const m = new Map(); r.forEach((x, i) => m.set(x, m.has(x) ? -1 : i)); return m; };
    let p = 0; while (p < a.length && p < b.length && a[p] === b[p]) p++;
    if (p === a.length) return b;
    // elenchi con molte righe uguali: la fine di cio' che si e' gia' letto ricompare, identica, all'inizio della finestra
    // nuova. Si prende la sovrapposizione piu' lunga, con o senza la coda fissa della pagina
    let coda = 0; while (coda < a.length - p && coda < b.length - p && a.at(-1 - coda) === b.at(-1 - coda)) coda++;
    let meglio = { k: 1 };
    for (const z of coda ? [coda, 0] : [0]) for (let x = a.length - z, y = b.length - z, s = 0; s <= p; s++) {
      for (let k = Math.min(x, y - s); k > meglio.k && k > p - s; k--) {
        let q = 0; while (q < k && a[x - k + q] === b[s + q]) q++;
        if (q === k) meglio = { k, x, y, s };
      }
    }
    if (meglio.x !== undefined) return [...a.slice(0, meglio.x), ...b.slice(meglio.s + meglio.k, meglio.y), ...b.slice(meglio.y)];
    const ca = conta(a), cb = conta(b), coppie = [];
    ca.forEach((i, x) => { if (i >= p && cb.get(x) >= p) coppie.push([i, cb.get(x)]); });
    // piu' lunga sequenza crescente
    const code = [], prec = new Array(coppie.length);
    coppie.forEach(([, j], k) => { let s = 0, e = code.length; while (s < e) { const m = (s + e) >> 1; if (coppie[code[m]][1] < j) s = m + 1; else e = m; } prec[k] = s ? code[s - 1] : -1; code[s] = k; });
    const fili = []; for (let k = code.length ? code.at(-1) : -1; k >= 0; k = prec[k]) fili.unshift(coppie[k]);
    const out = a.slice(0, p); let i = p, j = p;
    const fino = (x, y) => { let z = 0; while (x - z > i && y - z > j && a[x - z - 1] === b[y - z - 1]) z++; out.push(...a.slice(i, x - z), ...b.slice(j, y - z), ...b.slice(y - z, y)); i = x; j = y; };
    for (const [x, y] of fili) {
      if (x < i || y < j) continue;
      fino(x, y);
      while (i < a.length && j < b.length && a[i] === b[j]) { out.push(a[i]); i++; j++; }
    }
    fino(a.length, b.length);
    return out;
  };
  let righe = [];
  const fotografa = () => {
    righe = unisci(righe, testo().split("\n"));
    try { globalThis.chrome?.runtime?.sendMessage({ target: "lato", op: "letto", righe: righe.length })?.catch(() => {}); } catch (_) {}
  };

  // ---- apre cio' che e' richiuso, dentro il contenuto
  const aperti = [];
  const apri = async () => {
    for (let giri = 0; giri < 200 && !basta(); giri++) {
      const n = tutti("details:not([open]), [aria-expanded=false][aria-controls], button, a, [role=button]").find((x) => {
        if (aperti.includes(x) && !ALTRO.test(nome(x))) return false;
        if (x.closest("nav, aside, [role=navigation], [role=toolbar], [role=menubar], [role=combobox]") || x.hasAttribute("aria-haspopup")) return false;
        if (x.tagName === "DETAILS") return visibile(x);
        if (!/^(BUTTON|A|DIV|SPAN)$/.test(x.tagName) || (x.type === "submit" && x.form) || MAI.test(nome(x)) || !visibile(x) || spento(x)) return false;
        if (x.getAttribute("aria-expanded") === "false" && x.hasAttribute("aria-controls")) return true;
        return ALTRO.test(nome(x)) && (x.tagName !== "A" || /^(#|javascript:|$)/i.test(x.getAttribute("href") || ""));
      });
      if (!n) return;
      aperti.push(n);
      if (n.tagName === "DETAILS") n.open = true; else n.click();
      await ferma(30);
    }
  };

  // ---- scorre una parte fino in fondo, fotografando a ogni passo
  const scorre = async (box) => {
    const inizio = box.scrollTop, vai = (y) => box.scrollTo({ top: y, behavior: "instant" });
    for (let alto = -1; box.scrollTop > 0 && alto !== box.scrollHeight && !basta();) { alto = box.scrollHeight; vai(0); await ferma(120); }      // elenchi che caricano verso l'alto
    fotografa();
    for (let fermo = 0; !basta();) {
      const y = box.scrollTop, alto = box.scrollHeight;
      vai(y + Math.max(80, box.clientHeight * 0.75));
      await ferma(60);
      if (Math.abs(box.scrollTop - y) > 1) { fermo = 0; fotografa(); continue; }
      if (box.scrollHeight > alto + 4) continue;
      // in fondo: si aspetta che arrivi altro, poi basta
      if (++fermo > 8) break;
      box.dispatchEvent(new Event("scroll")); await ferma(200);
    }
    fotografa(); vai(inizio);
  };
  const scorrevoli = () => [document.scrollingElement, ...tutti("*").filter((n) => n !== document.scrollingElement && n !== document.body && n.clientHeight > 80 && n.clientWidth > 120 && /auto|scroll|overlay/.test(getComputedStyle(n).overflowY)
      && !n.closest("nav, aside, [role=navigation]") && !/^(TEXTAREA|SELECT)$/.test(n.tagName))].filter((n) => n && n.scrollHeight > n.clientHeight + 8);
  let interrotta = false;
  try {
    await ferma(50, 250, 3000);
    await apri();
    fotografa();
    const fatti = new Set();
    for (let box; !basta() && (box = scorrevoli().find((n) => !fatti.has(n)));) { fatti.add(box); await scorre(box); await apri(); }
    if (!basta()) fotografa();
    interrotta = basta();
  } finally { occhio.disconnect(); }
  const elenco = voci(), attive = elenco.filter((v) => v.qui), qui = attive.map((v) => v.nome);
  // cio' che non e' testo e non si puo' leggere da qui: va detto, non saltato
  const grandi = (sel) => tutti(sel).filter((n) => n.clientWidth > 200 && n.clientHeight > 60 && visibile(n));
  return {
    testo: righe.join("\n").replace(/\n{3,}/g, "\n\n").trim(), selezione: false, interrotta,
    capo: attive.filter((v) => !v.scheda).map((v) => v.nome).join(" · "),       // la sezione, senza le schede interne
    sezione: qui.join(" · ") || nome(tutti("h1, h2").find(visibile) || document.createElement("i")).slice(0, 70),
    dopo: Boolean(dopo()), origine: location.origin,
    voci: elenco.filter((v) => !v.qui).map(({ n, ...v }) => v),
    riquadri: grandi("iframe").map((n) => { try { return new URL(n.src, location.href).origin; } catch (_) { return ""; } }).filter((o) => /^https?:/.test(o) && o !== location.origin),
    immagini: grandi("canvas, embed, object").length,
  };
}
