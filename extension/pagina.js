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
  // in una scheda non in vista il browser rallenta gli orologi: il tempo lo tiene la barra laterale, che intanto sa che la lettura procede
  const pausa = (ms) => new Promise((r) => {
    setTimeout(r, ms);
    if (document.hidden) try { globalThis.chrome?.runtime?.sendMessage({ target: "lato", op: "pausa", ms })?.then((x) => x && r(), () => {}); } catch (_) {}
  });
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
  const bordo = (n) => { const r = document.createRange(); r.selectNodeContents(n); return r.getClientRects(); };
  const distanti = (a, b) => { if (!a) return false; const x = [...bordo(a)].at(-1), y = bordo(b)[0]; return Boolean(x && y) && (y.left - x.right > 2 || Math.abs(y.top - x.top) > x.height / 2); };
  const testo = () => {
    let out = "", ultimo = null, etichetta = false;      // etichetta: appena scritta un'etichetta, il testo dopo e' il suo valore
    const eEtichetta = (n) => n.matches("label, dt, [class*=label i], [class*=etichetta i], [class*=caption i]") && !/^(checkbox|radio)$/.test(n.control?.type || "") && !n.querySelector("input, select, textarea, label, dt")
      && /^[^\d:]{2,40}:?$/.test(n.textContent.trim())
      || BLOCCO.test(getComputedStyle(n).display) && !n.querySelector("input, select, textarea") && /^[^\d:\n]{2,40}:$/.test(n.textContent.trim());      // «Allergie:» in una casella a se'
    const titolo = (n) => /^H[1-6]$/.test(n.tagName) || n.getAttribute("role") === "heading";
    const valore = () => { if (etichetta) { out = out.replace(/[\s:]+$/, "") + ": "; etichetta = false; } };
    const riga = () => { if (out && !out.endsWith("\n")) out += "\n"; };
    const visita = (n) => {
      if (n.nodeType === 3) {
        const t = n.data.replace(/\s+/g, " ");
        if (!t.trim() && (!out || out.endsWith("\n"))) return;   // a capo fra due blocchi: altrimenti a video restano righe vuote a caso
        if (t.trim()) valore();
        // «<b>Operatore</b><span>Rossi</span>»: a video sono staccate, senza spazio il nome non si riconoscerebbe. «N<b>STEMI</b>» e «H<sub>2</sub>O» restano unite
        if (/[A-Za-zÀ-ÿ]{3}$/.test(out) && /^([A-ZÀ-Þ][a-zà-ÿ]|[A-ZÀ-Þ]{2}|\d)/.test(t) && (/[a-zà-ÿ]$/.test(out) || distanti(ultimo, n))) out += " ";
        out += t; if (t.trim()) ultimo = n; return;
      }
      if (n.nodeType !== 1) return;
      // il titolo di una parte richiudibile e' spesso un pulsante
      if (SALTA.test(n.tagName) && !(n.tagName === "BUTTON" && (n.hasAttribute("aria-controls") || n.closest("h1,h2,h3,h4,h5,h6,summary")))) return;
      const st = getComputedStyle(n);
      if (st.display === "none" || st.visibility === "hidden") return;
      if (n.tagName === "BR") { out += "\n"; return; }
      if (/^(INPUT|TEXTAREA|SELECT)$/.test(n.tagName)) {
        if (/^(password|hidden|button|submit|reset|image|file)$/.test(n.type)) return;
        if (/^(checkbox|radio)$/.test(n.type)) out += n.checked ? " [x] " : " [ ] ";
        else if (n.tagName === "SELECT" || n.value) valore(), out += (n.labels?.length || /: $/.test(out) ? " " : ` ${n.getAttribute("aria-label") || n.placeholder || ""} `) + (n.tagName === "SELECT" ? [...n.selectedOptions].map((o) => o.textContent.trim()).join(", ") : n.value) + " ";
        return;
      }
      const blocco = BLOCCO.test(st.display), eti = eEtichetta(n);
      if (eti) etichetta = false;                          // due etichette di fila: la prima non ha valore
      if (blocco) riga();
      if (st.display === "list-item") { etichetta = false; out += "- "; }      // gli elenchi restano elenchi
      if (titolo(n) && out && !out.endsWith("\n\n")) out += "\n";      // una riga vuota prima di ogni titolo: le parti si vedono
      for (const c of n.tagName === "SLOT" ? n.assignedNodes({ flatten: true }) : (radice(n) || n).childNodes) visita(c);
      if (blocco) riga();
      else if (st.display === "table-cell") out += "\t";
      if (eti) etichetta = true;
    };
    if (document.body) visita(document.body);
    return out.replace(/[  ]+/g, " ").replace(/[ \t]*\n ?/g, "\n").replace(/\n{3,}/g, "\n\n").trim();
  };

  // ---- chi e' chi, guardando la schermata: il paziente sta nel riquadro con eta', data di nascita o codice fiscale, in alto o
  // nel titolo; chi usa il programma sta vicino a «Esci» o nel menu dell'utente; medici e operatori hanno un'etichetta o un titolo
  const persone = () => {
    const P = "(?:[A-ZÀ-Þ][a-zà-ÿ]+(?:['’][A-ZÀ-Þ]?[a-zà-ÿ]+)?|[A-ZÀ-Þ]['’][A-ZÀ-Þ][A-Za-zÀ-ÿ]+|[A-ZÀ-Þ]{2,}(?:['’][A-ZÀ-Þ]+)?)", NOME = `${P}(?:[ -]${P}){1,3}`;
    const PAROLE = /\b(ps|uoc|uos|asl|pronto|soccorso|cartella|clinic[aoi]|ospedale|azienda|reparto|unità|pazient[ei]|patient|medic[oi]|infermier\w+|operator\w+|utente|esam[ei]|anamnesi|terapi[ae]|diario|diagnosi|referto|referti|radiologia|cardiologia|neurologia|chirurgia|pediatria|medicina|laboratorio|ricover[oi]|lettera|dimissione|triage|attesa|codice|data|nato|nata|nascita|residen\w+|allerg\w+|parametri|consulenz[ae]|visit[ae]|elenco|lista|home|menu|cerca|nuov[oa]|apri|salva|stampa|chiudi|esci|logout|profilo|impostazioni|benvenut[oa]|sesso|maschio|femmina|anni|mesi|risposta|definitiva|san|santa|via|servizio|sanitari[oa]|regione|comune|accesso|episodio|stanza|letto|note|eventi|farmac[io]|ecg|rx|tac|rm)\b/i;
    const CURA = /(?:medic[oi]|dottor(?:e|essa)|dott\.?(?:\s?ssa)?|dr\.?(?:\s?ssa)?|prof\.?(?:\s?ssa)?|infermier[aei]|operator[ei]|operatrice|ostetric[ao]|tecnico|refert\w+|firma\w*|richiedente|specializzando|specialista|autore|inserito da|eseguito da|validato da|compilato da|in carico(?: (?:med|inf)\w*)?|doctor|physician|nurse|operator|arzt|ärztin|médecin)(?:\s(?:di (?:guardia|base|famiglia|reparto)|in (?:turno|carico)|curante|referente|responsabile))?[\s:.,\-]*$/i;
    const PAZ = /(?:pazient[ei]|assistit[oa]|patient(?:in)?|nominativo|cognome e nome|sig\.?(?:\s?r?a)?|signor[ae]?)[\s:.,\-]*$/i, USCITA = /\b(esci|log ?out|disconnetti|sign out|abmelden|déconnexion|cambia password|benvenut[oa]|utente collegato)\b/i;
    const NATO = /\b\d{1,2}[\/.-]\d{1,2}[\/.-](?:19|20)\d\d\b/, ETA = /\b\d{1,3}\s?(?:ann[oi]|aa|mes[ei]|years?|y\/?o|ans|mois|jahre?|monate?)\b/i, CF = /\b[A-Z]{6}\d{2}[A-Z]\d{2}[A-Z]\d{3}[A-Z]\b/i;
    const chiave = (s) => s.toLowerCase().split(/[\s-]+/).sort().join(" "), trovati = new Map(), titolo = document.title.toLowerCase();
    const segna = (nomeP, paz, ute, alto = false) => { const k = chiave(nomeP), x = trovati.get(k) || { nome: nomeP, paz: 0, ute: 0, volte: 0 }; x.paz = x.volte ? Math.max(x.paz, paz) : paz; if (paz < 0) x.cura = true; x.ute = Math.max(x.ute, ute); x.volte++; x.alto ||= alto; trovati.set(k, x); };
    const fino = Date.now() + 1500, rx = new RegExp(`(?<![A-Za-zÀ-ÿ])${NOME}(?![A-Za-zÀ-ÿ])`, "g");
    const gira = (n) => {
      if (Date.now() > fino) return;
      if (n.nodeType === 3) {
        const t = n.data.replace(/\s+/g, " ").trim(), e = n.parentElement || n.parentNode.host;
        if (t.length < 5 || t.length > 160 || !e?.getClientRects().length) return;
        for (const m of t.matchAll(rx)) {
          // «Dott. Neri Paolo», «Paziente Rossi Mario»: la prima parola puo' essere l'etichetta
          const parole = m[0].split(" "); let via = "";
          while (parole.length > 2 && (PAZ.test(parole[0]) || CURA.test(parole[0]))) via += parole.shift() + " ";
          const nomeP = parole.join(" ");
          if (PAROLE.test(nomeP)) continue;
          let c = e, vicino = t, utente = false;
          for (let a = e, k = 0; a && k < 6; a = a.parentElement || a.getRootNode().host, k++) {
            if (a.textContent.length > 400) break;
            c = a; if (/\b(user|utente|account|profil[eo]?|login|avatar|logged)\b/i.test(`${a.className} ${a.id}`.replace(/[-_]|(?<=[a-z])(?=[A-Z])/g, " "))) utente = true;
          }
          vicino = (c.innerText ?? c.textContent).replace(/\s+/g, " ");
          const dove = Math.max(0, vicino.indexOf(nomeP)), prima = (vicino.slice(Math.max(0, dove - 40), dove) || t.slice(0, m.index)) + (vicino.slice(0, dove).endsWith(via) ? "" : via), dopoNome = vicino.slice(dove + nomeP.length, dove + nomeP.length + 130), altro = dopoNome.search(new RegExp(rx.source)), poi = altro < 0 ? dopoNome : dopoNome.slice(0, altro);      // fino al nome seguente: i dati dopo sono suoi
          const uscita = utente || USCITA.test(vicino.slice(Math.max(0, dove - 60), dove + nomeP.length + 60)), r = e.getBoundingClientRect(), st = getComputedStyle(e);
          if (CURA.test(prima)) { segna(nomeP, -9, uscita ? 8 : 0); continue; }
          let punti = PAZ.test(prima) ? 6 : 0;
          if (NATO.test(poi.slice(0, 60))) punti += 2; if (ETA.test(poi.slice(0, 60))) punti += 3; if (CF.test(poi)) punti += 4; if (/(^|[\s(,])[MF]([\s),]|$)/.test(poi.slice(0, 30))) punti += 1;
          if (punti >= 3 && r.top + scrollY < 260) punti += 2;
          if (punti && (parseFloat(st.fontSize) >= 17 || +st.fontWeight >= 600)) punti += 1;
          if (nomeP.toLowerCase().split(" ").every((w) => titolo.includes(w))) punti += 4;
          segna(nomeP, uscita && punti < 6 ? -9 : punti, uscita && punti < 6 ? 6 : 0, r.top + scrollY < 200);
        }
        return;
      }
      if (n.nodeType !== 1 || /^(SCRIPT|STYLE|NOSCRIPT|TEMPLATE|OPTION)$/.test(n.tagName)) return;
      for (const c of (radice(n) || n).childNodes) gira(c);
    };
    if (document.body) gira(document.body);
    // campi separati: «Cognome: Rossi», «Nome: Mario»
    const tutto = testo(), campo = (e) => tutto.match(new RegExp(`(?:^|[\\n\\t ])${e} ?[:\\t\\n] ?(${P}(?: ${P}(?! ?:)){0,2})(?=[\\n\\t ,]|$)`))?.[1].split(" ").reduce((v, w) => (v.fine || PAROLE.test(w) ? { ...v, fine: true } : { t: [...v.t, w] }), { t: [] }).t.join(" ");
    const cognome = campo("(?:Cognome|COGNOME|Surname|Nachname)"), proprio = campo("(?:Nome|NOME|First name|Vorname|Prénom)");
    if (cognome && proprio && !PAROLE.test(`${cognome} ${proprio}`)) segna(`${cognome} ${proprio}`, 7, 0);
    // cognome e nome su una o due righe, poi data di nascita ed eta': l'intestazione tipica dei gestionali
    const DATA = "\\d{1,2}[/.-]\\d{1,2}[/.-](?:19|20)\\d\\d", ANNI = "\\d{1,3} ?(?:anni|anno|mesi|mese|giorni|aa)", TRA = "[\\s,()\\-–]+(?:[MF][\\s,()]+)?";
    const teste = [...tutto.matchAll(new RegExp(`(?:^|\\n)(?:(${P}(?: ${P}){0,2})\\n)?(${P}(?: ${P}){0,3})${TRA}(?:(?:[Nn]at[oa](?: il)?|NAT[OA](?: IL)?|[Dd]ata di nascita|DATA DI NASCITA)[:\\s]+)?(?:${DATA}${TRA}${ANNI}|${ANNI}${TRA}${DATA})`, "g"))]
      .map(([, a, b]) => (b.includes(" ") && (!a || PAROLE.test(a) || a.includes(" ")) ? b : a && `${a} ${b}`)).filter((x) => x && !PAROLE.test(x));
    for (const x of new Set(teste)) segna(x, 8, 0);
    // un solo nome in cima alla pagina, senza altri indizi, prima del paziente: e' di chi ha fatto l'accesso
    const incima = [...trovati.values()].filter((x) => x.alto && !x.paz && !x.ute);
    if (incima.length === 1 && teste.length === 1) incima[0].ute = 2;
    const tra = [...trovati.values()], ordine = tra.filter((x) => x.paz > 0 && !(x.cura && x.paz < 6)).map((x) => ({ ...x, paz: x.paz + Math.min(2, x.volte - 1) })).sort((a, b) => b.paz - a.paz);
    // piu' persone con gli stessi indizi: e' un elenco, non si sceglie
    const primo = ordine[0], sicuro = primo && primo.paz >= 4 && primo.paz - (ordine[1]?.paz || 0) >= 2;
    return { paziente: sicuro ? primo.nome : "", punti: sicuro ? primo.paz : 0, utente: tra.filter((x) => x.ute).sort((a, b) => b.ute - a.ute)[0]?.nome || "", altri: ordine.slice(0, 8).map((x) => x.nome) };
  };
  const chiSono = () => { try { return persone(); } catch (err) { console.error("[Clin]", err); return null; } };

  const scelto = String(getSelection() || "").trim();
  if (scelto.length > 40) return { testo: scelto, selezione: true, chi: chiSono() };

  globalThis.clinFerma = false;
  let dietro = false;                                   // letta, almeno in parte, mentre la scheda non era in vista
  const fine = Date.now() + 150000;                       // oltre due minuti e mezzo si smette e lo si dice
  const basta = () => globalThis.clinFerma || Date.now() > fine;
  let mosso = Date.now();
  const occhio = new MutationObserver(() => { mosso = Date.now(); });
  occhio.observe(document, { childList: true, subtree: true, characterData: true });
  const CARICA = "[aria-busy=true], [role=progressbar], [class*=skeleton i], [class*=spinner i], [class*=loading i]";
  const sempre = new WeakSet();      // rotelline che non spariscono mai: aspettate una volta, poi ignorate
  const inCarica = () => tutti(CARICA).filter((n) => { if (sempre.has(n)) return false; const r = n.getBoundingClientRect(); return r.width > 0 && r.height > 0 && r.bottom > 0 && r.top < innerHeight && getComputedStyle(n).visibility !== "hidden"; });
  // aspetta che la pagina smetta di cambiare (e di mostrare segnaposto di caricamento)
  const ferma = async (minimo, quieto = 120, massimo = 900) => {
    if (document.hidden) { dietro = true; quieto *= 3; massimo *= 2; }      // non in vista: anche la pagina e' piu' lenta
    const da = Date.now(); await pausa(minimo);
    while (!basta() && ((Date.now() - mosso < quieto && Date.now() - da < massimo) || (Date.now() - da < 10000 && inCarica().length))) await pausa(40);
    if (Date.now() - da >= 10000) for (const n of inCarica()) sempre.add(n);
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
    const inizio = box.scrollTop;
    // gli eventi di scorrimento partono con il disegno della pagina: se non e' in vista si mandano a mano
    const avverti = () => (box === document.scrollingElement ? document : box).dispatchEvent(new Event("scroll", { bubbles: box === document.scrollingElement }));
    const vai = (y) => { box.scrollTo({ top: y, behavior: "instant" }); if (document.hidden) avverti(); };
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
      avverti(); await ferma(200);
    }
    fotografa(); vai(inizio);
  };
  const scorrevoli = () => [document.scrollingElement, ...tutti("*").filter((n) => n !== document.scrollingElement && n !== document.body && n.clientHeight > 80 && n.clientWidth > 120 && /auto|scroll|overlay/.test(getComputedStyle(n).overflowY)
      && !n.closest("nav, aside, [role=navigation]") && !/^(TEXTAREA|SELECT)$/.test(n.tagName))].filter((n) => n && n.scrollHeight > n.clientHeight + 8);
  // la barra sa cosi' che la lettura procede: se i segnali finiscono, la pagina e' bloccata e si va avanti senza
  const vivo = () => { try { globalThis.chrome?.runtime?.sendMessage({ target: "lato", op: "vivo" })?.catch(() => {}); } catch (_) {} };
  const battito = setInterval(vivo, 1000);
  let interrotta = false, chi = null;
  try {
    await ferma(50, 250, 3000);
    chi = chiSono();
    await apri();
    fotografa();
    const fatti = new Set();
    for (let box; !basta() && (box = scorrevoli().find((n) => !fatti.has(n)));) { fatti.add(box); await scorre(box); await apri(); }
    if (!basta()) fotografa();
    interrotta = basta();
  } finally { occhio.disconnect(); clearInterval(battito); }
  const elenco = voci(), attive = elenco.filter((v) => v.qui), qui = attive.map((v) => v.nome);
  // cio' che non e' testo e non si puo' leggere da qui: va detto, non saltato
  const grandi = (sel) => tutti(sel).filter((n) => n.clientWidth > 200 && n.clientHeight > 60 && visibile(n));
  // PDF mostrati nella pagina (visore incorporato, riquadro, blob): si prendono come file, con la sessione gia' aperta
  const pdfDi = (n) => {
    const src = n.src || n.data || "";
    if (!src || /^(about|javascript|data):/i.test(src)) return "";
    let pdf = n.type === "application/pdf" || /\.pdf($|[?#])/i.test(src);
    if (!pdf && n.tagName === "IFRAME") try { pdf = n.contentDocument?.contentType === "application/pdf"; } catch (_) {}
    return pdf ? new URL(src, location.href).href : "";
  };
  const nomePdf = (n, url) => (n?.title || n?.getAttribute("aria-label") || (/^blob:/.test(url) ? document.title : decodeURIComponent(new URL(url).pathname.split("/").pop() || "").replace(/\.pdf$/i, "")) || "PDF nella pagina").slice(0, 80);      // un blob ha per nome un codice a caso
  const conPdf = tutti("embed, object, iframe").filter((n) => visibile(n) && pdfDi(n));
  const pdf = [...(document.contentType === "application/pdf" ? [{ url: location.href, nome: nomePdf(null, location.href) }] : []), ...conPdf.map((n) => ({ url: pdfDi(n), nome: nomePdf(n, pdfDi(n)) }))];
  return {
    pdf,
    testo: righe.join("\n").replace(/\n{3,}/g, "\n\n").trim(), selezione: false, interrotta, dietro, chi,
    capo: attive.filter((v) => !v.scheda).map((v) => v.nome).join(" · "),       // la sezione, senza le schede interne
    sezione: qui.join(" · ") || nome(tutti("h1, h2").find(visibile) || document.createElement("i")).slice(0, 70),
    dopo: Boolean(dopo()), origine: location.origin,
    voci: elenco.filter((v) => !v.qui).map(({ n, ...v }) => v),
    riquadri: grandi("iframe").map((n) => { try { return new URL(n.src, location.href).origin; } catch (_) { return ""; } }).filter((o) => /^https?:/.test(o) && o !== location.origin),
    immagini: grandi("canvas, embed, object").filter((n) => !conPdf.includes(n)).length,
  };
}
