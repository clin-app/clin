// Clin - scheda «Ricerca» dell'app web: prepara per uno studio tabelle (Excel, CSV) e documenti.
// Lo stesso paziente riceve lo stesso codice in tutti i file; la corrispondenza sta in un file chiave cifrato
// che resta all'utente. Tutto avviene nel browser, con lo stesso motore delle altre schede.

const $ = (id) => document.getElementById(id);
const TABLE = /\.(xlsx|xlsm|csv|tsv)$/i, EXCEL = /\.(xlsx|xlsm)$/i;
const MODES = [["auto", "Automatico"], ["pseudo", "Codice"], ["all", "Togli"], ["keep", "Mantieni"]];
const AUTO = { pseudo: "codice", all: "tolta", keep: "mantenuta" };
const TYPES = { ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", ".xlsm": "application/vnd.ms-excel.sheet.macroEnabled.12",
                ".csv": "text/csv", ".tsv": "text/tab-separated-values", ".txt": "text/plain" };
const ext = (name) => name.slice(name.lastIndexOf(".")).toLowerCase();
const b64 = (buf) => { let s = ""; for (const b of new Uint8Array(buf)) s += String.fromCharCode(b); return btoa(s); };
const unb64 = (s) => Uint8Array.from(atob(s), (c) => c.charCodeAt(0));

// ------------------------------------------------------------------ file chiave (AES-GCM, chiave da parola d'ordine)
const ITER = 310000;
async function aesKey(password, salt) {
  const raw = await crypto.subtle.importKey("raw", new TextEncoder().encode(password), "PBKDF2", false, ["deriveKey"]);
  return crypto.subtle.deriveKey({ name: "PBKDF2", salt, iterations: ITER, hash: "SHA-256" }, raw,
                                 { name: "AES-GCM", length: 256 }, false, ["encrypt", "decrypt"]);
}
export async function sealKey(study, password) {
  const salt = crypto.getRandomValues(new Uint8Array(16)), iv = crypto.getRandomValues(new Uint8Array(12));
  const data = await crypto.subtle.encrypt({ name: "AES-GCM", iv }, await aesKey(password, salt),
                                           new TextEncoder().encode(JSON.stringify(study)));
  return JSON.stringify({ clin: "chiave-studio", v: 1, kdf: "PBKDF2-SHA256", iter: ITER, salt: b64(salt), iv: b64(iv), dati: b64(data) });
}
export async function openKey(text, password) {
  const f = JSON.parse(text);
  if (f.clin !== "chiave-studio") throw new Error("non è un file chiave di Clin");
  const raw = await crypto.subtle.importKey("raw", new TextEncoder().encode(password), "PBKDF2", false, ["deriveKey"]);
  const key = await crypto.subtle.deriveKey({ name: "PBKDF2", salt: unb64(f.salt), iterations: f.iter, hash: "SHA-256" }, raw,
                                            { name: "AES-GCM", length: 256 }, false, ["decrypt"]);
  try {
    return JSON.parse(new TextDecoder().decode(await crypto.subtle.decrypt({ name: "AES-GCM", iv: unb64(f.iv) }, key, unb64(f.dati))));
  } catch (_) { throw new Error("parola d'ordine sbagliata"); }
}

// ------------------------------------------------------------------ scheda
export function initRicerca({ getPy, modelEntities, readDoc }) {
  const files = [];                 // { file, table, sheets: [{foglio, colonne}], modes: {foglio: {i: modo}} }
  let study = null;                 // chiave aperta: { creato, giorni, book, mappa }
  let outputs = [], report = "";
  const fs = () => window.__clinPyodide.FS;
  const say = (msg, error = false) => { $("st-status").textContent = msg; $("st-status").classList.toggle("error", error); };
  const anon = () => document.querySelector('input[name="st-mode"]:checked').value === "anon";
  const newStudy = () => ({ creato: new Date().toISOString().slice(0, 10), book: {}, mappa: {},
                            giorni: (crypto.getRandomValues(new Uint32Array(1))[0] % 151 + 30) * (crypto.getRandomValues(new Uint8Array(1))[0] % 2 ? 1 : -1) });
  let wheels = false;
  async function excelReady() {
    if (wheels) return;
    const base = new URL("vendor/wheels/", location.href).href;
    await window.__clinPyodide.loadPackage([base + "et_xmlfile-2.0.0-py3-none-any.whl", base + "openpyxl-3.1.5-py2.py3-none-any.whl"]);
    wheels = true;
  }
  async function onDisk(file, fn) {   // il nome originale non entra nel file system del motore
    const path = "/tmp/studio-in" + ext(file.name);
    fs().writeFile(path, new Uint8Array(await file.arrayBuffer()));
    try { return await fn(path); } finally { fs().unlink(path); }
  }

  function drawKey() {
    $("st-key").hidden = anon();
    $("st-key-info").textContent = study && study.aperta
      ? `Chiave aperta (studio iniziato il ${study.creato}): i pazienti già visti riceveranno gli stessi codici.`
      : "Nessuna chiave aperta: ne verrà creata una nuova. Per continuare uno studio, aprire il suo file chiave.";
  }

  function drawFiles() {
    const box = $("st-list");
    box.replaceChildren();
    for (const f of files) {
      const card = document.createElement("div");
      card.className = "st-file";
      const head = document.createElement("p");
      head.className = "st-name";
      const x = Object.assign(document.createElement("button"), { type: "button", textContent: "×", className: "st-x" });
      x.setAttribute("aria-label", `Togli ${f.file.name}`);
      x.addEventListener("click", () => { files.splice(files.indexOf(f), 1); drawFiles(); });
      head.append(Object.assign(document.createElement("span"), { textContent: f.file.name, translate: false }), x);       // visibile solo qui, mai nei file prodotti
      card.append(head);
      for (const s of f.sheets || []) {
        if (f.sheets.length > 1) card.append(Object.assign(document.createElement("p"), { className: "st-sheet", textContent: s.foglio, translate: false }));
        const grid = document.createElement("div");
        grid.className = "st-cols";
        for (const c of s.colonne) {
          const lab = document.createElement("label");
          const sel = document.createElement("select");
          for (const [v, t] of MODES) {
            sel.append(new Option(v === "auto" ? `Automatico${c.auto ? " (" + AUTO[c.auto] + ")" : ""}` : t, v));
          }
          sel.addEventListener("change", () => { ((f.modes[s.foglio] ||= {}))[c.i] = sel.value; });
          lab.append(Object.assign(document.createElement("span"), { textContent: c.nome || `Colonna ${c.i + 1}`, translate: !c.nome }), sel);
          grid.append(lab);
        }
        card.append(grid);
      }
      box.append(card);
    }
    $("st-run").disabled = !files.length || !getPy();
  }

  async function add(list) {
    for (const file of list) {
      const f = { file, table: TABLE.test(file.name), sheets: [], modes: {} };
      try {
        if (f.table) {
          if (EXCEL.test(file.name)) await excelReady();
          f.sheets = JSON.parse(await onDisk(file, (p) => getPy().table_columns(p)));
        }
        files.push(f);
      } catch (err) {
        console.error(err);
        say(`Impossibile leggere ${file.name}: ${err.message}`, true);
      }
    }
    drawFiles();
  }

  async function run() {
    const py = getPy();
    if (!py || !files.length) return;
    $("st-run").disabled = true;
    const isAnon = anon(), st = isAnon ? newStudy() : (study ||= newStudy());
    const lines = [], verdicts = [];
    outputs = [];
    let usedModel = false, n = 0;
    py.review("[]", "[]");
    try {
      for (const f of files) {
        say(`Elaborazione di ${++n} di ${files.length}…`);
        const out = { name: "", blob: null };
        if (f.table) {
          const e = ext(f.file.name), outPath = "/tmp/studio-out" + e;
          const r = await onDisk(f.file, async (p) => {
            const ner = await modelEntities([py.table_text(p, true)]);
            usedModel ||= Boolean(ner);
            py.set_ner(ner ? JSON.stringify(ner) : "");
            return JSON.parse(py.redact_table(p, outPath, JSON.stringify(st.book), JSON.stringify(st.mappa),
                                              JSON.stringify({ colonne: f.modes, giorni: st.giorni, anonimo: isAnon, generalizza: isAnon, k: 5 })));
          });
          st.book = r.book; Object.assign(st.mappa, r.mapping);
          out.blob = new Blob([fs().readFile(outPath)], { type: TYPES[e] || "application/octet-stream" });
          const checks = JSON.parse(py.anonimato(outPath, 5));
          fs().unlink(outPath);
          out.name = py.safe_name(f.file.name.slice(0, f.file.name.lastIndexOf(".")), JSON.stringify(r.mapping)) + "_studio" + e;
          lines.push(`\n${out.name}`, ...f.sheets.map((s) => (f.sheets.length > 1 ? `  Foglio «${s.foglio}»: ` : "  Colonne: ") + s.colonne.map((c) => {
            const m = (f.modes[s.foglio] || {})[c.i] || "auto";
            return `${c.nome || "colonna " + (c.i + 1)} = ${m === "auto" ? "automatico" + (c.auto ? " (" + AUTO[c.auto] + ")" : "") : AUTO[m] || m}`;
          }).join("; ")), `  Celle modificate: ${r.celle}` + Object.entries(r.conteggi).map(([k, v]) => `; ${k}: ${v}`).join(""));
          for (const g of r.generalizzazione || []) {
            lines.push(`  Generalizzazione: ${g.generalizzate.length ? g.generalizzate.join(", ") + " resi meno precisi" : "nessuna colonna da rendere meno precisa"}; `
              + `${g.persone_nascoste} persone su ${g.persone} con combinazioni condivise da meno di ${g.k} persone: attributi nascosti (*).`);
          }
          for (const c of checks) {
            lines.push(...c.rapporto.map((l) => "  " + l));
            const failed = [!c.isolamento && "record isolabili", !c.collegamento && "collegamento possibile", !c.inferenza && "inferenza possibile"].filter(Boolean);
            verdicts.push({ name: out.name, ok: c.anonimo, maybe: c.da_confermare, failed });
          }
          for (const w of r.avvisi || []) lines.push(`  Avviso: ${w}`);
        } else {
          const pages = await readDoc(f.file);
          const ner = await modelEntities(pages);
          usedModel ||= Boolean(ner);
          py.set_ner(ner ? JSON.stringify(ner) : "");
          const r = JSON.parse(py.run_bundle(JSON.stringify([{ titolo: `Documento ${n}`, pagine: pages }]), 10, JSON.stringify(st.mappa)));
          Object.assign(st.mappa, r.mapping);
          out.blob = new Blob([r.text], { type: "text/plain" });
          out.name = py.safe_name(f.file.name.slice(0, f.file.name.lastIndexOf(".")), JSON.stringify(r.mapping)) + "_studio.txt";
          lines.push(`\n${out.name}`, "  Documento: testo con segnaposto" + Object.entries(r.counts || {}).map(([k, v]) => `; ${k}: ${v}`).join(""),
            "  Valutazione dell'anonimato: un testo libero descrive una persona in modo unico (primo criterio violato) e non si puo' verificare parola per parola: va trattato come dato personale pseudonimizzato, anche senza chiave.");
          verdicts.push({ name: out.name, ok: false, maybe: false, failed: ["testo libero"] });
          for (const w of r.notes || []) lines.push(`  Avviso: ${w}`);
        }
        outputs.push(out);
      }
      report = [
        "CLIN - RAPPORTO DI PREPARAZIONE DEI DATI PER LA RICERCA", "",
        `Data: ${new Date().toLocaleString("it-IT")}`,
        `Tipo di uscita: ${isAnon ? "VERSO L'ANONIMATO (nessuna chiave creata, attributi generalizzati; se il risultato è anonimo lo dice la valutazione di ogni file, qui sotto)"
          : "PSEUDONIMIZZATO (codici al posto dei dati; si risale ai dati di partenza solo con il file chiave): dato personale ai sensi del GDPR"}`,
        "Riferimento: Linee guida EDPB 02/2026 sull'anonimizzazione (7 luglio 2026), approccio semplificato. La valutazione è prudente: un file giudicato «non anonimo» può risultarlo con l'approccio contestuale, che spetta al titolare.",
        `Riconoscimento: regole di Clin${usedModel ? " e modello locale dell'estensione Clin" : " (modello locale non disponibile: un nome senza etichetta nel testo libero può sfuggire)"}`,
        "Elaborazione: interamente nel browser di questo dispositivo; nessun dato inviato in rete.",
        isAnon ? "Date: spostate tutte dello stesso intervallo e poi ridotte ad anno e mese (la data di nascita al solo anno)."
          : "Date: spostate tutte dello stesso intervallo, così durate e distanze tra eventi restano esatte.",
        `File prodotti: ${outputs.length}`, ...lines, "",
        "Questo rapporto non contiene dati personali: va conservato insieme ai file come documentazione del processo (par. 41). L'anonimato va rivalutato periodicamente (par. 35). I file prodotti vanno ricontrollati prima della condivisione.",
      ].join("\n");
      if (!isAnon) study.aperta = true;
      drawOut(isAnon, verdicts);
      drawKey();
      say("Fatto. Controllare i file prima di condividerli.");
    } catch (err) {
      console.error(err);
      say("Errore durante l'elaborazione: " + err.message, true);
    } finally {
      py.review_end();
      py.set_ner("");
      $("st-run").disabled = false;
    }
  }

  function download(name, blob) {
    const a = Object.assign(document.createElement("a"), { href: URL.createObjectURL(blob), download: name });
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 10000);
  }

  function drawOut(isAnon, verdicts) {
    $("st-out").hidden = false;
    $("st-empty").hidden = true;
    const ul = $("st-files");
    ul.replaceChildren(...outputs.map((o) => {
      const li = document.createElement("li");
      // prima si guarda il contenuto, poi compare «Scarica»
      const b = Object.assign(document.createElement("button"), { type: "button", className: "btn", textContent: clinLingua.t("Controlla") });
      const testo = Object.assign(document.createElement("pre"), { className: "st-vista", hidden: true, tabIndex: 0 });
      let visto = false, approvato = false;
      b.addEventListener("click", async () => {
        if (approvato) { download(o.name, o.blob); return; }
        if (visto) { approvato = true; b.textContent = clinLingua.t("Scarica"); testo.hidden = true; return; }
        b.disabled = true;
        try {
          const file = new File([o.blob], o.name);
          testo.textContent = TABLE.test(o.name) ? await onDisk(file, (p) => getPy().table_text(p)) : await o.blob.text();
          testo.hidden = false; visto = true;
          b.textContent = clinLingua.t("Ok, può andare all’IA");
        } catch (err) { say(`Impossibile mostrare ${o.name}: ${err.message}`, true); } finally { b.disabled = false; }
      });
      li.append(Object.assign(document.createElement("span"), { textContent: o.name }), b, testo);
      return li;
    }));
    $("st-warn").replaceChildren(...verdicts.map((v) => Object.assign(document.createElement("p"), {
      className: v.ok ? "ok" : "",
      textContent: v.ok ? `${v.name}: i tre criteri sono soddisfatti, può essere considerato anonimo.`
        : v.maybe ? `${v.name}: record unici, ma nessun attributo confrontabile riconosciuto. Anonimo solo se lo confermi colonna per colonna (vedi rapporto).`
        : `${v.name}: non può essere considerato anonimo (${v.failed.join(", ")}). Resta un dato personale: vedi rapporto.`,
    })));
    $("st-save").hidden = isAnon;
    $("st-out-note").textContent = isAnon
      ? "Nessuna chiave è stata creata. Se un file è anonimo lo dice la verifica qui sopra, non l'assenza della chiave."
      : "Senza il file chiave non si può tornare ai dati veri, né dare gli stessi codici ai prossimi file: salvarlo e custodirlo a parte dai dati.";
  }

  const password = () => {
    const p = $("st-pass").value;
    if (p.length < 8) { say("Scrivere la parola d'ordine del file chiave (almeno 8 caratteri).", true); $("st-pass").focus(); return null; }
    return p;
  };
  $("st-save").addEventListener("click", async () => {
    const p = password();
    if (!p || !study) return;
    const { aperta, ...data } = study;
    download(`chiave-studio-${study.creato}.clinkey`, new Blob([await sealKey(data, p)], { type: "application/json" }));
    say("File chiave salvato nei Download: custodirlo a parte dai dati.");
  });
  $("st-key-open").addEventListener("click", () => { if (password()) $("st-key-file").click(); });
  $("st-key-file").addEventListener("change", async (e) => {
    const file = e.target.files[0];
    e.target.value = "";
    if (!file) return;
    try {
      study = { ...(await openKey(await file.text(), $("st-pass").value)), aperta: true };
      say("Chiave aperta.");
    } catch (err) { say("Impossibile aprire il file chiave: " + err.message, true); }
    drawKey();
  });
  document.querySelectorAll('input[name="st-mode"]').forEach((r) => r.addEventListener("change", drawKey));
  $("st-file").addEventListener("change", (e) => { add([...e.target.files]); e.target.value = ""; });
  $("st-drop").addEventListener("drop", (e) => { e.preventDefault(); e.stopPropagation(); document.body.classList.remove("dragging"); add([...e.dataTransfer.files]); });
  $("st-run").addEventListener("click", run);
  $("st-report").addEventListener("click", () => download(`rapporto-clin-${new Date().toISOString().slice(0, 10)}.txt`, new Blob([report], { type: "text/plain" })));
  drawKey();
  return { ready: drawFiles };
}
