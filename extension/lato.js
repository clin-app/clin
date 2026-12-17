// Clin - barra laterale: raccoglie i dati dalle pagine aperte, li copre sul computer, li fa controllare al medico,
// manda all'IA scelta il solo testo approvato e rimette i nomi nella bozza. Testi e nomi stanno solo nella memoria
// di questa pagina: chiudendo la barra si cancellano.
import { TIPI, controlla, indirizzo, inLocale, modelli, permesso, scrivi, sistema } from "./ia.js";
import { leggiPagina } from "./pagina.js";

const $ = (s) => document.querySelector(s);
const t = clinLingua.t;
const send = (msg) => chrome.runtime.sendMessage({ target: "background", ...msg });
const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
const CODICE = /\[[A-Z_]+_\d+\]/g;
const MAX_FILE = 35 * 1024 * 1024;

let fonti = [];        // { titolo, sito, kind, text | data, name, type }
let messaggi = [];     // conversazione con l'IA, tutta pseudonimizzata
let rev = null;        // controllo in corso: { job, items, keep, chiari, add, r, prima }
let bozza = null;      // ultima bozza mostrata al medico, per capire se l'ha corretta
let conf = null, conto = null, gestita = false, ferma = null, prossimo = null;

// ---------------------------------------------------------------- schermate
const PASSO = { raccogli: 1, attesa: 2, controlla: 2, lettera: 3 };
let schermo = "raccogli", prima = "raccogli";
function mostra(s, passo = PASSO[s]) {
  if (s === "ia" && schermo !== "ia") prima = schermo;
  schermo = s;
  for (const m of document.querySelectorAll("main")) m.hidden = m.dataset.s !== s;
  $(".passi").hidden = false;
  if (passo) for (const li of document.querySelectorAll(".passi li")) {
    li.classList.toggle("ok", li.dataset.p < passo); li.classList.toggle("qui", li.dataset.p == passo);
    if (li.dataset.p == passo) li.setAttribute("aria-current", "step"); else li.removeAttribute("aria-current");
  }
  $("#copri-sel").hidden = true;
  avvisa("");
}
function avvisa(msg) { $("#avviso").textContent = msg; $("#avviso").hidden = !msg; }
function attesa(titolo, sotto, scrive) {
  mostra("attesa", scrive ? 3 : 2);
  $(".attesa").classList.toggle("scrive", scrive);
  $("#attesa-t").textContent = titolo; $("#attesa-s").textContent = sotto;
}

// ---------------------------------------------------------------- 1. raccogli
function disegnaFonti() {
  $("#fonti").replaceChildren(...fonti.map((f) => {
    const li = el("li"), box = el("div"), b = el("b", "", f.titolo), x = el("button", "ib"), segno = el("span", "tondo");
    segno.append($(f.sito ? "#piu-pagina svg" : "#piu-file svg").cloneNode(true));
    b.translate = false;
    box.append(b, el("span", "", f.selezione ? "Solo il testo selezionato" : f.text ? `${f.text.length.toLocaleString()} caratteri` : "File"));
    x.type = "button"; x.title = "Togli"; x.setAttribute("aria-label", "Togli");
    x.innerHTML = '<svg viewBox="0 0 24 24" class="i"><path d="M7 7l10 10M17 7L7 17"/></svg>';
    x.addEventListener("click", () => { fonti = fonti.filter((y) => y !== f); disegnaFonti(); });
    li.append(segno, box, x);
    return li;
  }));
  $("#fonti-vuote").hidden = fonti.length > 0;
  $("#piu-schede").hidden = !fonti.some((f) => f.sito);
}

async function leggi(scheda) {
  let pezzi;
  try {
    pezzi = await chrome.scripting.executeScript({ target: { tabId: scheda.id, allFrames: true }, func: leggiPagina });
  } catch (_) {
    avvisa("Per leggere questa pagina fare clic sull’icona di Clin nella barra del browser. Se è un PDF, aggiungerlo come file.");
    return;
  }
  const letti = pezzi.map((p) => p.result).filter((r) => r?.testo);
  const scelti = letti.some((r) => r.selezione) ? letti.filter((r) => r.selezione) : letti;
  const text = scelti.map((r) => r.testo).join("\n\n");
  if (text.length < 20) { avvisa("In questa pagina non c’è testo da leggere. Se è un PDF, aggiungerlo come file."); return; }
  const nuova = { kind: "pagina", titolo: scheda.title || "Pagina", sito: scheda.url || "", tab: scheda.id, text, selezione: Boolean(scelti[0].selezione) };
  const i = fonti.findIndex((f) => f.tab === scheda.id && f.sito === nuova.sito);
  if (i >= 0) fonti[i] = nuova; else fonti.push(nuova);      // la stessa pagina letta due volte si aggiorna
  avvisa("");
  disegnaFonti();
}

$("#piu-pagina").addEventListener("click", async () => {
  const [tab] = await chrome.tabs.query({ active: true, lastFocusedWindow: true });
  if (tab) leggi(tab);
});

// altre schede dello stesso sito: Chrome chiede il permesso solo per quel sito
$("#piu-schede").addEventListener("click", async () => {
  const siti = [...new Set(fonti.filter((f) => f.sito).map((f) => permesso(f.sito)))];
  if (!(await chrome.permissions.request({ origins: siti }).catch(() => false))) return;
  const prese = new Set(fonti.map((f) => f.tab));
  const tabs = (await chrome.tabs.query({ url: siti })).filter((x) => !prese.has(x.id));
  $("#schede").hidden = false;
  $("#schede").replaceChildren(...(tabs.length ? tabs.map((tab) => {
    const li = el("li"), b = el("button"), n = el("b", "", tab.title);
    n.translate = false; b.type = "button"; b.append(n);
    b.addEventListener("click", async () => { li.remove(); await leggi(tab); });
    li.append(b);
    return li;
  }) : [el("li", "nota", "Nessun’altra scheda aperta di questo sito.")]));
});

function tipoFile(f) {
  const n = f.name.toLowerCase();
  if (/\.(msg|eml|doc|rtf|txt|md)$/.test(n)) return "testo";
  if (/\.(jpe?g|png|heic|webp)$/.test(n)) return "foto";
  if (n.endsWith(".pdf")) return "PDF";
  if (/\.(docx|pptx)$/.test(n)) return "Word";
  return /\.(csv|tsv)$/.test(n) ? "tabella" : null;
}
const base64 = (file) => new Promise((ok, ko) => {
  const r = new FileReader();
  r.onload = () => ok(r.result.slice(r.result.indexOf(",") + 1)); r.onerror = () => ko(r.error);
  r.readAsDataURL(file);
});
async function aggiungiFile(lista) {
  for (const f of lista) {
    const kind = tipoFile(f);
    if (!kind) { avvisa(`Formato non supportato qui: ${f.name}`); continue; }
    if (f.size > MAX_FILE) { avvisa(`File oltre 35 MB: ${f.name}`); continue; }
    fonti.push({ kind, titolo: f.name, name: f.name, type: f.type, data: await base64(f) });
  }
  disegnaFonti();
}
$("#piu-file").addEventListener("click", () => $("#file").click());
$("#file").addEventListener("change", async (e) => { const l = [...e.target.files]; e.target.value = ""; await aggiungiFile(l); });
addEventListener("dragover", (e) => { e.preventDefault(); document.body.classList.toggle("trascina", schermo === "raccogli"); });
addEventListener("dragleave", (e) => { if (!e.relatedTarget) document.body.classList.remove("trascina"); });
addEventListener("drop", (e) => {
  e.preventDefault(); document.body.classList.remove("trascina");
  if (schermo === "raccogli" && e.dataTransfer.files.length) aggiungiFile([...e.dataTransfer.files]);
});
for (const b of document.querySelectorAll(".idee button")) b.addEventListener("click", () => { $("#richiesta").value = b.textContent; $("#richiesta").focus(); });

$("#avanti").addEventListener("click", () => {
  const richiesta = $("#richiesta").value.trim() || t("Lettera di dimissione"), esempio = $("#esempio").value.trim();
  if (!fonti.length && richiesta.length < 80) { avvisa("Aggiungere almeno una pagina o un file con i dati del paziente."); return; }
  messaggi = [];
  copri([{ kind: "richiesta del medico", text: richiesta },
         ...fonti.map(({ kind, text, data, name, type }) => (text ? { kind, text } : { kind, data, name, type })),
         ...(esempio ? [{ kind: "esempio di stile", text: esempio }] : [])]);
});

// ---------------------------------------------------------------- 2. copri e controlla
async function copri(items) {
  lascia();
  rev = { job: crypto.randomUUID(), ms: 0, contato: false, items, keep: new Set(), chiari: new Map(), add: [], prima: true };
  attesa("Copro i dati personali…", "Il lavoro avviene su questo computer.", false);
  await ricopri();
}
// solo conteggi, e solo con l'account della struttura (decide background.js)
function conta(v, esito, allarmi = 0) {
  const dati = v.items.filter((i) => !["richiesta del medico", "esempio di stile"].includes(i.kind)), tipi = new Set(dati.map((i) => (i.kind.startsWith("bozza") ? "testo" : i.kind)));
  send({ op: "uso", evento: { funzione: messaggi.length ? "modifica" : "scrittura", formato: tipi.size > 1 ? "misto" : [...tipi][0] || "testo", sistema: pronta() ? sistema(conf) : "nessuno", esito,
    documenti: dati.length, coperti: new Set((v.r?.found || []).map((f) => f[0])).size, aggiunti: v.add.length, scoperti: v.chiari.size, allarmi, durata: v.ms } }).catch(() => {});
  v.contato = esito !== "errore";
}
function lascia() {
  if (rev) { if (!rev.contato) conta(rev, "annullato"); send({ op: "release", job: rev.job }).catch(() => {}); }
  rev = null;
}

let giro = 0;
async function ricopri() {
  const mio = ++giro, v = rev, inizio = Date.now();
  $("#testo").classList.add("aggiorna"); $("#scrivi").disabled = true;
  const review = { keep: [...v.keep], add: v.add, labels: {} };
  let r = await send({ op: "anonymize", job: v.job, items: v.prima ? v.items : undefined, review }).catch((e) => ({ error: String(e) }));
  if (r?.error === "job-missing") r = await send({ op: "anonymize", job: v.job, items: v.items, review }).catch((e) => ({ error: String(e) }));
  if (mio !== giro || rev !== v) return;
  $("#testo").classList.remove("aggiorna");
  if (!r?.ok) {
    console.error("[Clin]", r?.error);
    const torna = messaggi.length ? "lettera" : "raccogli";
    conta(v, "errore"); v.contato = true;
    lascia(); mostra(torna);
    avvisa("Non sono riuscito a leggere il materiale. Nulla è stato inviato.");
    return;
  }
  v.r = r;
  if (v.prima) v.ms = Date.now() - inizio;
  if (v.prima) mostra("controlla");
  disegnaControllo();
  v.prima = false;
  $("#scrivi").disabled = false;
}

function disegnaControllo() {
  const { r, prima: anima, chiari } = rev, gruppi = new Map();
  for (const [ph, vero] of r.found) gruppi.set(ph, (gruppi.get(ph) || new Set()).add(vero));
  $("#conta").textContent = gruppi.size === 1 ? "1 dato coperto" : `${gruppi.size} dati coperti`;
  // il testo esatto che ricevera' l'IA
  const box = $("#testo"), fermo = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const alto = box.parentElement.scrollTop;
  box.replaceChildren();
  let da = 0, n = 0;
  for (const m of r.text.matchAll(CODICE)) {
    box.append(r.text.slice(da, m.index));
    da = m.index + m[0].length;
    const b = el("button", "ph"), vero = gruppi.get(m[0])?.values().next().value;
    b.type = "button"; b.dataset.ph = m[0];
    if (vero) b.title = `${vero} · ${t("clic per lasciarlo in chiaro")}`;
    if (anima && vero && !fermo && n < 60) {       // oltre i primi 60 non si vede: gia' coperti
      b.classList.add("anima"); b.style.setProperty("--d", `${0.25 + n++ * 0.05}s`);
      const s = el("span", "vero", vero); s.setAttribute("aria-hidden", "true");
      b.append(s, el("span", "codice", m[0]));
      b.lastChild.addEventListener("animationend", () => { b.classList.remove("anima"); b.textContent = m[0]; }, { once: true });
    } else b.textContent = m[0];
    box.append(b);
  }
  box.append(r.text.slice(da));
  box.parentElement.scrollTop = anima ? 0 : alto;

  const riga = (ph, veri, on) => {
    const lab = el("label", on ? "" : "chiaro"), d = el("div"), b = el("b", "", [...veri].join(" · ")), sw = el("input", "sw");
    b.translate = false; sw.type = "checkbox"; sw.checked = on;
    sw.addEventListener("change", () => (sw.checked ? copriDiNuovo(ph) : scopri(ph, veri)));
    const c = el("code", "", on ? ph : "in chiaro"); if (on) c.translate = false;
    d.append(b, c);
    lab.append(d, sw);
    return lab;
  };
  $("#dati").replaceChildren(...[...chiari].filter(([ph]) => !gruppi.has(ph)).map(([ph, veri]) => riga(ph, veri, false)),
    ...[...gruppi].map(([ph, veri]) => riga(ph, veri, true)));
  if (!gruppi.size && !chiari.size) $("#dati").append(el("p", "nota", "Nessun dato personale riconosciuto."));
  $("#indizi").hidden = !r.indizi.length;
  $("#indizi ul").replaceChildren(...r.indizi.map((i) => {
    const li = el("li"), d = el("div"), frase = el("span", "", i.testo);
    frase.translate = false; d.append(frase, el("small", "", i.tipo)); li.append(d);
    if (!i.testo.match(CODICE)) { const b = el("button", "b", "Copri"); b.type = "button"; b.addEventListener("click", () => aggiungi(i.testo)); li.append(b); }
    return li;
  }));
  $("#note-motore").hidden = !r.notes.length; $("#note-motore").textContent = r.notes.map(t).join(" ");
  destinazione();
}
function scopri(ph, veri) { rev.chiari.set(ph, veri); for (const v of veri) rev.keep.add(v); rev.add = rev.add.filter((a) => ![...veri].some((v) => v.toLowerCase() === a.toLowerCase())); ricopri(); }
function copriDiNuovo(ph) { for (const v of rev.chiari.get(ph) || []) rev.keep.delete(v); rev.chiari.delete(ph); ricopri(); }
function aggiungi(parola) {
  parola = parola.replace(/\s+/g, " ").trim();
  if (!rev || parola.length < 2 || parola.match(CODICE)) return;
  for (const [ph, veri] of rev.chiari) if ([...veri].some((v) => v.toLowerCase() === parola.toLowerCase())) { copriDiNuovo(ph); return; }
  rev.add.push(parola);
  ricopri();
}
$("#testo").addEventListener("click", (e) => {
  const ph = e.target.closest(".ph")?.dataset.ph;
  if (!ph || String(getSelection()).trim().length > 1) return;
  const veri = new Set(rev.r.found.filter((f) => f[0] === ph).map((f) => f[1]));
  if (veri.size) scopri(ph, veri);
});
const sel = $("#copri-sel");
$("#testo").addEventListener("mouseup", () => setTimeout(() => {
  const s = getSelection(), testo = String(s).trim();
  if (testo.length < 2 || testo.length > 80 || !s.rangeCount) { sel.hidden = true; return; }
  const r = s.getRangeAt(0).getBoundingClientRect();
  sel.dataset.parola = testo; sel.hidden = false;
  sel.style.left = `${Math.max(8, Math.min(innerWidth - sel.offsetWidth - 8, r.left))}px`;
  sel.style.top = `${Math.min(innerHeight - 48, r.bottom + 6)}px`;
}));
$(".vista").addEventListener("scroll", () => { sel.hidden = true; });
sel.addEventListener("click", () => { sel.hidden = true; aggiungi(sel.dataset.parola); getSelection().removeAllRanges(); });
$("#aggiungi").addEventListener("submit", (e) => { e.preventDefault(); aggiungi($("#parola").value); $("#parola").value = ""; });
for (const b of document.querySelectorAll(".seg button")) b.addEventListener("click", () => {
  for (const x of document.querySelectorAll(".seg button")) x.setAttribute("aria-selected", String(x === b));
  $("#testo").hidden = b.dataset.v !== "testo"; $("#dati").hidden = b.dataset.v !== "dati"; sel.hidden = true;
});
$("#indietro").addEventListener("click", () => { lascia(); mostra(messaggi.length ? "lettera" : "raccogli"); });

// ---------------------------------------------------------------- 3. scrivi
const pronta = () => Boolean(conf?.url && (inLocale(conf.url) || conf.chiave));   // chiave non ricordata: va reinserita
const nomeIA = () => (conf.tipo === "compatibile" ? new URL(conf.url).hostname : TIPI[conf.tipo].nome);
function destinazione() {
  const riga = $("#destino");
  riga.textContent = !pronta() ? "Prima scegliere l’IA che scrive."
    : inLocale(conf.url) ? "Scrive un’IA su questo computer: il testo non esce." : `Parte solo questo testo, verso ${new URL(conf.url).hostname}`;
  $("#scrivi").textContent = pronta() ? "Ok, può andare all’IA" : "Scegli l’IA";
}
$("#scrivi").addEventListener("click", async () => {
  if (!pronta()) { $("#apri-ia").click(); return; }
  if (!(await chrome.permissions.request({ origins: [permesso(conf.url)] }).catch(() => false))) return;
  const inizio = Date.now(), v = rev, giri = [...messaggi, { role: "user", content: v.r.text }];
  ferma = new AbortController();
  attesa(`${nomeIA()} scrive…`, "Legge solo i codici, mai i nomi.", true);
  try {
    const { testo, avviso } = await scrivi(conf, giri, ferma.signal);
    const esito = controlla(testo, giri.filter((m) => m.role === "user").map((m) => m.content).join("\n\n"));
    const codici = [...new Set(testo.match(CODICE))];
    const r = await send({ op: "restore", text: testo }), voci = await send({ op: "restore", text: codici.join("\n") });
    if (!r?.ok || !voci?.ok) throw new Error("Non sono riuscito a rimettere i nomi nella bozza.");
    if (rev !== v) return;
    v.ms += Date.now() - inizio;
    conta(v, "ok", esito.esempio.length + esito.inventati.length + esito.numeri.length);
    messaggi = [...giri, { role: "assistant", content: testo }];
    lascia();
    disegnaLettera(r.text, codici, voci.text.split("\n"), esito, avviso);
  } catch (err) {
    if (rev !== v) return;
    mostra("controlla");
    if (err.name !== "AbortError") { conta(v, "errore"); avvisa(err.message); }
  } finally { ferma = null; }
});
$("#ferma").addEventListener("click", () => {
  if (ferma) { ferma.abort(); return; }
  giro++; lascia(); mostra(messaggi.length ? "lettera" : "raccogli");
});

function disegnaLettera(testo, codici, voci, esito, avviso) {
  mostra("lettera");
  const veri = voci.filter((v, i) => v && v !== codici[i]);
  const fuori = /[.*+?^${}()|[\]\\]/g, box = $("#lettera");
  // nomi rimessi (sottolineati) e numeri che nel materiale non ci sono (da verificare)
  const pezzi = [...veri.sort((a, b) => b.length - a.length).map((v) => v.replace(fuori, "\\$&")), "\\[[^\\]\\n]{3,}\\]", "\\d+(?:[.,]\\d+)*"];
  const rx = new RegExp(pezzi.join("|"), "g"), noti = new Set(veri), dubbi = new Set(esito.numeri);
  box.replaceChildren();
  let da = 0;
  for (const m of testo.matchAll(rx)) {
    const nome = noti.has(m[0]), dubbio = m[0][0] === "[" || dubbi.has(m[0].replace(/,/g, "."));
    if (!nome && !dubbio) continue;
    box.append(testo.slice(da, m.index), el("mark", nome ? "" : "dubbio", m[0]));
    da = m.index + m[0].length;
  }
  box.append(testo.slice(da));
  box.parentElement.scrollTop = 0;
  bozza = box.innerText;
  const righe = [];
  if (avviso) righe.push(avviso);
  if (esito.esempio.length) righe.push("Attenzione: contiene dati del paziente dell’esempio.");
  if (esito.inventati.length) righe.push("L’IA ha usato codici che non esistono: verificare i punti evidenziati.");
  if (esito.numeri.length) righe.push(`Numeri non trovati nel materiale: ${esito.numeri.join(" · ")}`);
  $("#allarmi").replaceChildren(...righe.map((r) => el("li", "", r)));
}

$("#modifica").addEventListener("submit", (e) => {
  e.preventDefault();
  const testo = $("#cambia").value.trim(), ora = $("#lettera").innerText;
  if (!testo) return;
  $("#cambia").value = "";
  // se il medico ha corretto la bozza, la versione corretta torna all'IA (di nuovo coperta e controllata)
  copri([{ kind: "richiesta del medico", text: testo }, ...(ora !== bozza ? [{ kind: "bozza corretta dal medico", text: ora }] : [])]);
});
$("#copia").addEventListener("click", async () => {
  await navigator.clipboard.writeText($("#lettera").innerText);
  $("#copia").textContent = "Copiato";
  setTimeout(() => { $("#copia").textContent = "Copia"; }, 1600);
});
$("#nuova").addEventListener("click", () => {
  fonti = []; messaggi = []; bozza = null; lascia();
  $("#lettera").replaceChildren(); $("#testo").replaceChildren(); $("#dati").replaceChildren();
  $("#richiesta").value = $("#esempio").value = ""; $("#schede").hidden = true;
  disegnaFonti(); mostra("raccogli");
});

// ---------------------------------------------------------------- IA che scrive
// Indirizzo e modello restano in localStorage dell'estensione (i siti non lo vedono); la chiave solo se richiesto,
// altrimenti nella memoria del browser fino alla chiusura. La struttura puo' imporre tutto con i criteri di Chrome.
async function carica() {
  const { ia, piattaforma } = await chrome.storage.managed.get(["ia", "piattaforma"]).catch(() => ({}));
  if (piattaforma) { $("#conto-url").value = piattaforma; $("#conto-r-url").hidden = true; }
  conto = (await chrome.storage.local.get("conto")).conto || null;
  if (ia?.tipo === "clin") { gestita = true; conf = { ...TIPI.clin, ...ia }; }
  else if (ia?.url && TIPI[ia.tipo]) {
    try { conf = { ...ia, url: indirizzo(ia.url) }; gestita = true; } catch (err) { console.error("[Clin] criteri:", err.message); }
  }
  if (!gestita) conf = JSON.parse(localStorage.getItem("ia") || "null");
  if (conf?.tipo === "clin") collegaClin();
  else if (conf && !conf.chiave) conf.chiave = (await chrome.storage.session.get("iaChiave")).iaChiave || "";
}
// il servizio Clin non ha una chiave da copiare: indirizzo e accesso sono quelli dell'account
function collegaClin() { conf = { ...conf, url: conto ? `${conto.url}/v1` : "", chiave: conto?.gettone || "" }; }
const tipoIA = () => $("#ia-tipo :checked").value;
const NOTE = {
  clin: "Gemini su Google Cloud, con elaborazione solo nell’Unione europea. Serve l’account Clin della struttura.",
  claude: "Con la chiave API di un account professionale, non con l’abbonamento alla chat.",
  compatibile: "L’indirizzo finisce di solito con /v1. Va bene anche un modello installato in ospedale, se raggiungibile in https.",
  locale: "Il testo non esce dal computer. I modelli piccoli sbagliano di più: controllare con attenzione.",
};
function disegnaIA(tipo, cambio) {
  const c = conf && conf.tipo === tipo && !cambio ? conf : { ...TIPI[tipo], chiave: "" };
  $(`#ia-tipo [value=${tipo}]`).checked = true; $("#ia-nota").textContent = NOTE[tipo];
  $("#ia-url").value = c.url; $("#ia-modello").value = c.modello; $("#ia-chiave").value = c.chiave || "";
  $("#ia-ricorda").checked = Boolean(c.ricorda); $("#ia-dpa").checked = Boolean(c.dpa);
  $("#ia-r-url").hidden = tipo === "claude" || tipo === "clin"; $("#ia-r-modello").hidden = tipo === "clin";
  for (const s of ["chiave", "ricorda", "dpa"]) $(`#ia-r-${s}`).hidden = tipo === "locale" || tipo === "clin";
  $("#conto").open = tipo === "clin" || Boolean(conto);
  $("#conto-dentro").hidden = !conto; $("#conto-fuori").hidden = Boolean(conto);
  if (conto) $("#conto-chi").textContent = [conto.nome, conto.struttura].filter(Boolean).join(" · ");
  $("#ia-campi").disabled = gestita; $("#ia-gestita").hidden = !gestita;
  $("#ia-esito").hidden = true;
}
$("#apri-ia").addEventListener("click", () => {
  if (schermo === "ia") { mostra(prima); return; }
  if (schermo === "attesa") return;
  disegnaIA(conf?.tipo || "clin"); mostra("ia");
});
$("#ia-tipo").addEventListener("change", (e) => disegnaIA(e.target.value, conf?.tipo !== e.target.value));
$("#ia-chiudi").addEventListener("click", () => mostra(prima));
$("#ia").addEventListener("submit", async (e) => {
  e.preventDefault();
  const esito = (msg, male) => { $("#ia-esito").textContent = msg; $("#ia-esito").classList.toggle("male", male); $("#ia-esito").hidden = false; };
  const tipo = tipoIA(), chiave = gestita ? conf.chiave : $("#ia-chiave").value.trim();
  let nuova;
  try {
    if (tipo === "clin") {
      if (!conto) throw new Error("Prima entrare con l’account Clin, qui sotto.");
      $("#ia-salva").disabled = true;
      const prova = { tipo, url: `${conto.url}/v1`, chiave: conto.gettone }, [modello] = await modelli(prova);
      conf = { ...prova, modello };
      if (!gestita) localStorage.setItem("ia", JSON.stringify({ tipo, modello }));
      mostra(prima); if (rev?.r) destinazione();
      return;
    }
    nuova = gestita ? conf : { tipo, url: indirizzo($("#ia-url").value), modello: $("#ia-modello").value.trim(), ricorda: $("#ia-ricorda").checked, dpa: $("#ia-dpa").checked };
    if (!gestita && !inLocale(nuova.url)) {
      if (!chiave) throw new Error("Manca la chiave d’accesso.");
      if (!nuova.dpa) throw new Error("Serve la conferma dell’accordo sul trattamento dei dati.");
    }
    // il permesso va chiesto subito, dentro il clic
    if (!(await chrome.permissions.request({ origins: [permesso(nuova.url)] }).catch(() => false))) throw new Error("Senza il permesso del browser l’IA non si può raggiungere.");
    $("#ia-salva").disabled = true;
    const nomi = await modelli({ ...nuova, chiave });
    $("#ia-modelli").replaceChildren(...nomi.map((n) => { const o = el("option"); o.value = n; return o; }));
    if (!nuova.modello) {
      if (nomi.length !== 1) throw new Error("Collegamento riuscito. Ora scegliere un modello dall’elenco.");
      $("#ia-modello").value = nuova.modello = nomi[0];
    }
    if (nomi.length && !nomi.includes(nuova.modello)) throw new Error("Questo modello non è fra quelli disponibili: sceglierne uno dall’elenco.");
    conf = { ...nuova, chiave };
    if (!gestita) {
      localStorage.setItem("ia", JSON.stringify(nuova.ricorda ? conf : nuova));
      await chrome.storage.session.set({ iaChiave: chiave });
    }
    mostra(prima);
    if (rev?.r) destinazione();
  } catch (err) { esito(err.message, true); } finally { $("#ia-salva").disabled = false; }
});

// account della struttura: email e password vanno solo al servizio, e non si conservano
$("#conto-fuori").addEventListener("submit", async (e) => {
  e.preventDefault();
  const esito = (msg) => { $("#conto-esito").textContent = msg; $("#conto-esito").hidden = !msg; };
  esito("");
  try {
    const url = indirizzo($("#conto-url").value);
    if (!(await chrome.permissions.request({ origins: [permesso(url)] }).catch(() => false))) throw new Error("Senza il permesso del browser il servizio non si può raggiungere.");
    $("#conto-entra").disabled = true;
    const r = await send({ op: "entra", url, email: $("#conto-email").value.trim(), password: $("#conto-password").value, codice: $("#conto-codice").value });
    if (!r?.ok) throw new Error(r?.error || "Servizio Clin non raggiungibile.");
    if (r.serve_codice) { $("#conto-r-codice").hidden = false; $("#conto-codice").focus(); return; }
    $("#conto-password").value = $("#conto-codice").value = "";
    conto = (await chrome.storage.local.get("conto")).conto;
    if (conf?.tipo === "clin") collegaClin();
    disegnaIA(tipoIA(), conf?.tipo !== tipoIA());
  } catch (err) { esito(err.message); } finally { $("#conto-entra").disabled = false; }
});
$("#conto-esci").addEventListener("click", async () => {
  await send({ op: "esci" }); conto = null;
  if (conf?.tipo === "clin") collegaClin();
  disegnaIA(tipoIA(), conf?.tipo !== tipoIA());
});

// ---------------------------------------------------------------- avvio
// clic sull'icona (background.js): la pagina in primo piano e' leggibile da quel momento
const arrivo = (s) => { if (s && s.t !== prossimo) { prossimo = s.t; if (schermo === "raccogli") leggi(s); } };
chrome.storage.onChanged.addListener((c, area) => {
  if (area === "session" && c.scheda) arrivo(c.scheda.newValue);
  if (area === "local" && c.lingua) clinLingua.set(c.lingua.newValue);
  if (area === "local" && c.conto) { conto = c.conto.newValue || null; if (conf?.tipo === "clin") collegaClin(); }   // uscito altrove o accesso scaduto
});
const { lingua } = await chrome.storage.local.get("lingua");
clinLingua.set(lingua); clinLingua.watch(document.body); document.documentElement.lang = clinLingua.lang;
mostra("raccogli"); disegnaFonti();
await carica();
send({ op: "warmup" }).catch(() => {});
arrivo((await chrome.storage.session.get("scheda")).scheda);
