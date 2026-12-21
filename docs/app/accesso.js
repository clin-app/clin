// Clin - accesso con l'account e licenza, per estensione e app web (sul computer: clin_accesso.py, stesse regole).
// La firma della licenza si controlla qui, quindi Clin lavora anche senza rete per 14 giorni e si rinnova una volta al giorno.
// Al servizio vanno email e password all'ingresso, poi il solo gettone. Con accesso.json vuoto l'accesso non e' richiesto.
globalThis.clinAccesso = (() => {
  const VERSIONE = "3.1.0";      // la stessa di extension/manifest.json
  const ESTENSIONE = Boolean(globalThis.chrome?.runtime?.id && chrome.storage?.local);
  const leggiConto = async () => (ESTENSIONE ? (await chrome.storage.local.get("conto")).conto : JSON.parse(localStorage.getItem("clin.conto") || "null")) || null;
  const salvaConto = async (c) => {
    if (ESTENSIONE) { if (c) await chrome.storage.local.set({ conto: c }); else await chrome.storage.local.remove("conto"); }
    else if (c) localStorage.setItem("clin.conto", JSON.stringify(c)); else localStorage.removeItem("clin.conto");
  };
  let conf = null;
  const configura = async () => (conf ||= await (await fetch(new URL("accesso.json", location.href))).json());
  const da64 = (t) => Uint8Array.from(atob(t.replace(/-/g, "+").replace(/_/g, "/")), (c) => c.charCodeAt(0));
  const oggi = () => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; };

  async function leggi(licenza) {      // contenuto della licenza se la firma e' buona, altrimenti null
    try {
      const [corpo, firma] = licenza.split("."), { chiave } = await configura();
      const k = await crypto.subtle.importKey("raw", da64(chiave), { name: "ECDSA", namedCurve: "P-256" }, false, ["verify"]);
      if (!(await crypto.subtle.verify({ name: "ECDSA", hash: "SHA-256" }, k, da64(firma), new TextEncoder().encode(corpo)))) return null;
      const d = JSON.parse(new TextDecoder().decode(da64(corpo)));
      return /^\d{4}-\d\d-\d\d$/.test(d.fino) ? d : null;
    } catch (_) { return null; }
  }
  async function chiama(percorso, corpo, gettone) {
    const { servizio } = await configura();
    let r;
    try {
      r = await fetch(servizio + percorso, { method: "POST", headers: { "Content-Type": "application/json", ...(gettone ? { Authorization: `Bearer ${gettone}` } : {}) },
        body: JSON.stringify(corpo), credentials: "omit", cache: "no-store", referrerPolicy: "no-referrer", redirect: "error", signal: AbortSignal.timeout(15000) });
    } catch (_) { throw new Error("Servizio Clin non raggiungibile: controllare la connessione e riprovare."); }
    const d = await r.json().catch(() => ({}));
    if (!r.ok) throw Object.assign(new Error(d.error?.message || "Il servizio Clin ha risposto con un errore."), { stato: r.status });
    return d;
  }

  // l'accesso e' richiesto? Se accesso.json non si legge la risposta e' si'
  const serve = async () => { try { const c = await configura(); return Boolean(c.servizio || c.chiave); } catch (_) { return true; } };

  async function licenza(rinnova = true) {      // la licenza in uso, rinnovata se ha piu' di un giorno; null se serve l'accesso
    const c = await leggiConto();
    let l = await leggi(c?.licenza || ""), valida = Boolean(l && l.fino >= oggi());
    if (rinnova && c?.gettone && (!valida || (l.dal < oggi() && Date.now() - (c.provato || 0) > 3600e3))) {
      try { const r = await chiama("/v1/licenza", {}, c.gettone); c.licenza = r.licenza; c.modelli = r.modelli || []; l = await leggi(c.licenza); valida = Boolean(l && l.fino >= oggi()); }
      catch (err) { if ([401, 402, 403].includes(err.stato)) { await salvaConto(null); return null; } }      // tolto dalla struttura: vale da subito
      await salvaConto({ ...c, provato: Date.now() });
    }
    return valida ? l : null;
  }
  async function entra(email, password) {
    const r = await chiama("/v1/accesso", { email, password });
    if (!(await leggi(r.licenza))) throw new Error("Questa copia di Clin non riconosce la licenza: aggiornarla.");
    await salvaConto({ url: (await configura()).servizio, gettone: r.gettone, nome: r.nome, struttura: r.struttura?.nome || "", licenza: r.licenza, modelli: r.modelli || [], provato: Date.now() });
    return true;
  }
  const modelli = async () => (await leggiConto())?.modelli || [];      // tipi di documento insegnati dalla struttura
  // Conteggi d'uso dell'app web: solo voci di un elenco chiuso e numeri. La pagina che legge i documenti non puo' collegarsi,
  // quindi li mette in coda qui; li spedisce accedi.html#rinnova. L'estensione ha i suoi (background.js).
  const USO = "clin.uso", leggiUso = () => JSON.parse(localStorage.getItem(USO) || "[]");
  async function conta(e) {
    if (!(await serve()) || !(await leggiConto())?.gettone) return;
    localStorage.setItem(USO, JSON.stringify([...leggiUso(), { funzione: "copertura", canale: "web", sistema: "nessuno", versione: VERSIONE, quando: Math.floor(Date.now() / 1000), ...e }].slice(-200)));
  }
  async function spedisciUso() {
    const coda = leggiUso(), c = await leggiConto();
    if (!coda.length || !c?.gettone) return;
    try { await chiama("/v1/uso", { eventi: coda }, c.gettone); } catch (err) { if (err.stato === 401) await salvaConto(null); if (err.stato !== 400) return; }      // sospeso: vale da subito; senza rete si riprova
    localStorage.setItem(USO, JSON.stringify(leggiUso().slice(coda.length)));
  }
  async function esci() {
    const c = await leggiConto();
    await salvaConto(null);
    if (c?.gettone) await chiama("/v1/esci", {}, c.gettone).catch(() => {});
  }
  const manca = async () => (await serve()) && !(await licenza());      // da chiedere prima di ogni lavoro
  // insegnare un tipo di documento: solo chi amministra Clin per la struttura (il servizio lo controlla)
  const conGettone = async (percorso, corpo) => { const c = await leggiConto(); if (!c?.gettone) throw new Error("Fare prima l’accesso."); return chiama(percorso, corpo, c.gettone); };
  const doveInsegnare = () => conGettone("/v1/modelli", {});
  async function salvaModello(struttura, modello) {
    const r = await conGettone("/v1/modelli/salva", { struttura, modello });
    await licenza(false).then(async () => { const c = await leggiConto(); const l = await chiama("/v1/licenza", {}, c.gettone); await salvaConto({ ...c, licenza: l.licenza, modelli: l.modelli || [] }); }).catch(() => {});
    return r;
  }
  return { configura, serve, manca, licenza, entra, esci, conta, spedisciUso, modelli, doveInsegnare, salvaModello, registrati: async (email) => Boolean((await chiama("/v1/registrati", { email })).posta) };
})();
