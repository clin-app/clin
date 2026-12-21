// Clin - insegnare un tipo di documento della struttura (app web, index.html#insegna). Chi amministra Clin per la struttura
// carica 2 o 3 esempi, corregge cio' che Clin trova e segna cio' che manca; il motore ne ricava il modello (clin_modelli.py):
// etichette e impronte delle righe fisse, nessun valore. Gli esempi non lasciano la pagina, che non puo' collegarsi a nulla:
// il modello lo salva accedi.html#salva-modello.
const $ = (id) => document.getElementById(id);
// tipo del motore -> [nome breve, gruppo di colore]
const TIPI = {
  "Persona": ["Paziente o persona", "p"], "Medico o operatore": ["Medico o operatore", "p"],
  "Numero di cartella o codice interno": ["Cartella o codice", "c"], "Codice fiscale o tessera": ["Codice fiscale o tessera", "c"],
  "Documento": ["Documento d’identità", "c"], "Data di nascita": ["Data di nascita", "d"], "Telefono": ["Telefono", "r"],
  "Email": ["Email", "r"], "Indirizzo": ["Indirizzo", "r"], "Struttura": ["Struttura o reparto", "s"],
};

export function initInsegna({ getPy, readDoc, modelEntities }) {
  const files = [], esempi = [];     // esempi: { nome, testo, segnati: [[inizio, fine, tipo]] }
  let qui = 0, pronto = false, risultato = null;
  const say = (msg, error = false) => { $("in-status").textContent = msg; $("in-status").classList.toggle("error", error); };
  const passo = (n) => {
    [1, 2, 3].forEach((i) => { $(`in-${i}`).hidden = i !== n; });
    [...$("in-passi").children].forEach((li, i) => { li.className = i + 1 < n ? "ok" : i + 1 === n ? "qui" : ""; });
    say(""); $("in-menu").hidden = true;
  };
  const puoAvanti = () => { $("in-avanti").disabled = !pronto || !files.length || !$("in-nome").value.trim(); };

  // ---------------------------------------------------------------- 1. esempi
  function aggiungi(lista) {
    for (const f of lista) if (files.length < 5 && !files.some((x) => x.name === f.name && x.size === f.size)) files.push(f);
    const ul = $("in-files");
    ul.replaceChildren(...files.map((f) => {
      const li = document.createElement("li"), x = Object.assign(document.createElement("button"), { type: "button", textContent: "×" });
      li.append(Object.assign(document.createElement("span"), { className: "nm", textContent: f.name }), x);
      x.setAttribute("aria-label", `Togli ${f.name}`);
      x.addEventListener("click", () => { files.splice(files.indexOf(f), 1); aggiungi([]); });
      return li;
    }));
    if (files.length === 1) say("Con 2 o 3 esempi Clin impara meglio.");
    else say(files.length >= 5 ? "Bastano 5 esempi." : "");
    puoAvanti();
  }
  $("in-file").addEventListener("change", (e) => { aggiungi([...e.target.files]); e.target.value = ""; });
  $("in-nome").addEventListener("input", puoAvanti);
  for (const ev of ["dragover", "drop"]) $("in-drop").addEventListener(ev, (e) => { e.preventDefault(); if (ev === "drop") aggiungi([...e.dataTransfer.files]); });

  $("in-avanti").addEventListener("click", async () => {
    $("in-avanti").disabled = true;
    try {
      esempi.length = 0;
      for (const [i, f] of files.entries()) {
        say(`Lettura di ${i + 1} di ${files.length}…`);
        const testo = (await readDoc(f)).join("\n\n").replace(/\r\n?/g, "\n");
        if (!testo.trim()) throw new Error(`${f.name}: nessun testo leggibile (una scansione va prima passata all’OCR).`);
        esempi.push({ nome: f.name, testo, segnati: [] });
      }
      say("Clin cerca ciò che riconosce già…");
      const ner = await modelEntities(esempi.map((e) => e.testo)).catch(() => null);
      const py = getPy();
      py.set_ner(ner ? JSON.stringify(ner) : "");
      for (const e of esempi) { e.segnati = JSON.parse(py.proposta(e.testo)); e.proposti = new Set(e.segnati.map((s) => s.join("|"))); }
      py.set_ner("");
      qui = 0; disegnaSchede(); disegna(); passo(2);
    } catch (err) { console.error(err); say(err.message, true); } finally { puoAvanti(); }
  });

  // ---------------------------------------------------------------- 2. segnare
  function disegnaSchede() {
    $("in-schede").replaceChildren(...esempi.map((e, i) => {
      const b = Object.assign(document.createElement("button"), { type: "button", textContent: `Esempio ${i + 1}` });
      b.setAttribute("role", "tab"); b.setAttribute("aria-selected", i === qui); b.title = e.nome;
      b.addEventListener("click", () => { qui = i; disegnaSchede(); disegna(); });
      return b;
    }));
    $("in-schede").hidden = esempi.length < 2;
  }
  function disegna() {
    const e = esempi[qui], pre = $("in-testo"), parti = [];
    let da = 0;
    e.segnati.sort((x, y) => x[0] - y[0]);
    for (const [a, b, tipo] of e.segnati) {
      if (a < da) continue;
      parti.push(document.createTextNode(e.testo.slice(da, a)));
      const m = document.createElement("mark"), [nome, gruppo] = TIPI[tipo] || [tipo, "p"];
      m.textContent = e.testo.slice(a, b); m.dataset.tipo = nome; m.dataset.gruppo = gruppo; m.dataset.a = a;
      m.tabIndex = 0; m.setAttribute("role", "button"); m.dataset.b = b; m.title = `${nome}: toccare per cambiare o togliere`;
      parti.push(m); da = b;
    }
    parti.push(document.createTextNode(e.testo.slice(da)));
    pre.replaceChildren(...parti);
  }
  // un dato segnato: lo stesso menu, con «Togli»
  let scelta = null;
  function menuSu(m) {
    scelta = [Number(m.dataset.a), Number(m.dataset.b)];
    mostra(m.getBoundingClientRect(), true);
    $("in-menu").querySelector("button").focus();
  }
  $("in-testo").addEventListener("click", (ev) => { const m = ev.target.closest("mark"); if (m && String(getSelection()).trim() === "") menuSu(m); });
  $("in-testo").addEventListener("keydown", (ev) => { const m = ev.target.closest("mark"); if (m && (ev.key === "Enter" || ev.key === " ")) { ev.preventDefault(); menuSu(m); } });
  function mostra(box, segnato) {
    const menu = $("in-menu"), card = $("in-2").getBoundingClientRect();
    menu.querySelector(".togli").hidden = !segnato;
    menu.style.left = `${Math.max(0, Math.min(box.left - card.left, card.width - 260))}px`;
    menu.style.top = `${box.bottom - card.top + 6}px`;
    menu.hidden = false;
  }
  const offset = (nodo, off) => { const r = document.createRange(); r.setStart($("in-testo"), 0); r.setEnd(nodo, off); return r.toString().length; };
  function offri() {
    const sel = getSelection(), pre = $("in-testo"), menu = $("in-menu");
    if ($("in-2").hidden || !sel.rangeCount || sel.isCollapsed || !pre.contains(sel.anchorNode) || !pre.contains(sel.focusNode)) { if (!menu.contains(document.activeElement)) menu.hidden = true; return; }
    const r = sel.getRangeAt(0), testo = esempi[qui].testo;
    let a = offset(r.startContainer, r.startOffset), b = offset(r.endContainer, r.endOffset);
    while (a < b && /\s/.test(testo[a])) a++;
    while (b > a && /[\s,;:.]/.test(testo[b - 1])) b--;
    if (b - a < 2 || b - a > 120) { menu.hidden = true; return; }
    scelta = [a, b];
    mostra(r.getBoundingClientRect(), false);
  }
  $("in-menu").replaceChildren(Object.assign(document.createElement("p"), { textContent: "Che cos’è?" }), ...Object.entries(TIPI).map(([tipo, [nome, gruppo]]) => {
    const b = Object.assign(document.createElement("button"), { type: "button", textContent: nome });
    b.dataset.gruppo = gruppo; b.setAttribute("role", "menuitem");
    b.addEventListener("mousedown", (ev) => ev.preventDefault());      // la selezione resta finche' non si sceglie
    b.addEventListener("click", () => {
      const [a, z] = scelta, e = esempi[qui];
      e.segnati = e.segnati.filter(([x, y]) => y <= a || x >= z).concat([[a, z, tipo]]);
      getSelection().removeAllRanges(); $("in-menu").hidden = true; disegna();
    });
    return b;
  }), Object.assign(document.createElement("button"), { type: "button", className: "togli", textContent: "Togli", onclick() {
    const [a] = scelta, e = esempi[qui]; e.segnati = e.segnati.filter(([x]) => x !== a); $("in-menu").hidden = true; disegna();
  } }));
  let attesa;
  document.addEventListener("selectionchange", () => { clearTimeout(attesa); attesa = setTimeout(offri, 120); });
  document.addEventListener("keydown", (ev) => { if (ev.key === "Escape") $("in-menu").hidden = true; });
  $("in-indietro").addEventListener("click", () => passo(1));

  // ---------------------------------------------------------------- 3. controllare e salvare
  // sulla prova si mostra una riga sola se va tutto bene, altrimenti solo gli esempi con qualcosa da dire
  function problemi(prova) {
    const voci = prova.map((p, i) => {
      // solo i dati aggiunti a mano: quelli che Clin trovava da solo li trova anche senza modello
      const persi = esempi[i].segnati.filter((s) => !esempi[i].proposti.has(s.join("|")) && !p.coperti.some(([x, y]) => x < s[1] && y > s[0])).length;
      return !p.riconosciuto ? voce(`Esempio ${i + 1}`, "impaginazione diversa dagli altri", false)
        : persi ? voce(`Esempio ${i + 1}`, `${persi === 1 ? "un dato non ha" : persi + " dati non hanno"} un posto fisso`, false) : null;
    }).filter(Boolean);
    return voci.length ? voci : [voce("Prova sugli esempi", "tutto coperto")];
  }
  const voce = (testo, nota, ok = true) => { const li = document.createElement("li"); li.className = ok ? "ok" : "no"; li.append(Object.assign(document.createElement("b"), { textContent: testo }), Object.assign(document.createElement("span"), { textContent: nota })); return li; };
  $("in-prova").addEventListener("click", () => {
    const r = JSON.parse(getPy().modello($("in-nome").value, JSON.stringify(esempi)));
    if (r.errore) { say(r.errore, true); return; }
    risultato = r.modello;
    const n = r.modello.campi.length;
    $("in-titolo").textContent = `Clin coprirà sempre ${n === 1 ? "un dato" : n + " dati"}`;
    $("in-esito").replaceChildren(
      ...r.modello.campi.map((c, i) => voce(TIPI[c.tipo]?.[0] || c.tipo, c.etichetta ? `dopo «${c.etichetta}»` : `${c.righe === 1 ? "nella riga" : c.righe + " righe"} sotto «${r.sopra[i] || "una riga fissa"}»`)),
      ...problemi(r.prova));
    $("in-nota").textContent = "Al servizio arriva solo dove stanno i dati, mai i dati.";
    passo(3);
  });
  $("in-indietro2").addEventListener("click", () => passo(2));
  $("in-salva").addEventListener("click", () => {
    sessionStorage.setItem("clin.insegna.modello", JSON.stringify(risultato));
    location.href = "accedi.html#salva-modello";
  });

  return {
    ready() { pronto = true; puoAvanti(); },
    apri() { passo(1); puoAvanti(); },
  };
}
