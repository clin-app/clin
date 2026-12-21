// Shifter - logica pura (nessun accesso a pagina, rete o modelli): si prova con `node --test tests/consegne.test.mjs`.
// Dalla trascrizione alle note per paziente: frasi, indizi di letto, righe del modello, fusione, controlli.

export const CATEGORIE = ["ATTENZIONE", "SITUAZIONE", "TERAPIA", "DA FARE"];
export const ETICHETTE = { "ATTENZIONE": "Attenzione", "SITUAZIONE": "Situazione", "TERAPIA": "Terapia", "DA FARE": "Da fare" };

const PAROLE = ["zero", "uno", "due", "tre", "quattro", "cinque", "sei", "sette", "otto", "nove", "dieci", "undici", "dodici",
  "tredici", "quattordici", "quindici", "sedici", "diciassette", "diciotto", "diciannove", "venti", "ventuno", "ventidue",
  "ventitré", "ventiquattro", "venticinque", "ventisei", "ventisette", "ventotto", "ventinove", "trenta"];
const NUM = "(\\d{1,3}|un\\b|" + PAROLE.slice(1).sort((a, b) => b.length - a.length).join("|").replace("ventitré", "ventitr[eéè]") + ")";
const numero = (s) => /^\d/.test(s) ? String(parseInt(s, 10)) : s.toLowerCase() === "un" ? "1" : String(PAROLE.indexOf(s.toLowerCase().replace(/^ventitr.$/, "ventitré")));

// Whisper, sul silenzio o sul rumore, inventa spesso queste frasi: si scartano.
const INVENTATE = /sottotitoli (creati|a cura|e revisione)|amara\.org|grazie (a tutti )?per (l['’]attenzione|aver guardato|la visione)|iscrivetevi al canale|^\s*(grazie|ciao)[.! ]*$/i;
export const inventata = (t) => !t.trim() || INVENTATE.test(t) || /^[\s.…♪\[\]()*-]*$/.test(t) || /^\s*[\[(][^\])]*[\])]\s*$/.test(t);

export function frasi(testo) {
  return testo.replace(/\s+/g, " ").split(/(?<=[.!?…])\s+(?=[A-Za-zÀ-ÿ\d«"(])/).map((f) => f.trim()).filter(Boolean);
}

export const normNome = (n) => (n || "").replace(/\b(il|signor[ae]?|sig\.?(ra)?|paziente)\b\.?|^la\s/gi, "").replace(/\s+/g, " ").trim();
const chiaveNome = (n) => normNome(n).toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "");

const RE_LETTO = new RegExp("\\b(?:al)?(?:letto|posto letto|posto)\\s+(?:n(?:umero|\\.|°)?\\s*)?" + NUM + "(\\s*bis)?(?![\\d,.]*\\d)\\b", "i");
const RE_STANZA = new RegExp("\\b(?:stanza|camera)\\s+(?:n(?:umero|\\.|°)?\\s*)?" + NUM + "\\b", "i");
// «Al 12, la signora…», «Passiamo al 7.»: il numero da solo vale solo a inizio frase, e solo se non è un'ora, una dose o una data.
const RE_NUDO = new RegExp("^(?:(?:e |poi |allora |ok |bene |invece |ecco )*(?:passiamo|andiamo|torniamo|tornando|ritorno|torno|vado|veniamo|quanto|riguardo)?\\s*)?(?:al|il|la|nel|del|sul|per il|per la)\\s+(\\d{1,3})(\\s*bis)?\\b(?!\\s*(?:mg|ml|g\\b|gr|litri|l\\b|ore|h\\b|%|mmhg|gradi|°|[.:,]\\d|gennaio|febbraio|marzo|aprile|maggio|giugno|luglio|agosto|settembre|ottobre|novembre|dicembre|\\/))", "i");
// nome e cognome così come vengono detti: «signor Ferri», «la signora Maria De Luca»
const RE_NOME = /\b(?:signor[ae]?|sig\.(?:ra)?)\s+([A-ZÀ-Ý][A-Za-zÀ-ÿ'’]+(?:\s+(?:(?:De|Di|Del|Della|Dalla|Lo|La|D['’])\s*)?[A-ZÀ-Ý][A-Za-zÀ-ÿ'’]+){0,2})/;

// «Rossi» e «Mario Rossi» sono la stessa persona: tutte le parole del nome più corto stanno nel più lungo.
export function stessoNome(a, b) {
  const x = chiaveNome(a).split(" ").filter(Boolean), y = chiaveNome(b).split(" ").filter(Boolean);
  if (!x.length || !y.length) return false;
  const [corto, lungo] = x.length <= y.length ? [x, y] : [y, x];
  return corto.every((t) => lungo.includes(t));
}

// ------------------------------------------------------------------ reparto: un contesto che resta finché non cambia
const REPARTI = "medicina d['’]urgenza|medicina interna|medicina generale|medicina|chirurgia generale|chirurgia vascolare|chirurgia toracica|chirurgia plastica|chirurgia|cardiochirurgia|cardiologia|utic|neurochirurgia|neurologia|stroke unit|ortopedia|traumatologia|geriatria|pediatria|neonatologia|ostetricia|ginecologia|urologia|nefrologia|dialisi|pneumologia|gastroenterologia|oncologia|ematologia|malattie infettive|infettivi|rianimazione|terapia intensiva|subintensiva|semintensiva|pronto soccorso|obi|psichiatria|spdc|riabilitazione|lungodegenza|otorinolaringoiatria|otorino|oculistica|dermatologia|endocrinologia|reumatologia|hospice|day hospital";
const REP = "((?:" + REPARTI + ")(?:\\s+(?:\\d{1,2}|[A-D]|uomini|donne|maschile|femminile)\\b)?)";
// Un reparto solo nominato («l'ho chiesto in cardiologia») non cambia il contesto: serve che la frase lo annunci.
const RE_REPARTO = [
  new RegExp("\\b(?:reparto|unità operativa|u\\.?\\s?o\\.?)\\s+(?:di\\s+)?" + REP, "i"),
  new RegExp("\\b(?:passiamo|andiamo|siamo|cominciamo|iniziamo|partiamo|ripartiamo|continuiamo|proseguiamo|torniamo)\\b[^.,;]{0,20}?\\b(?:alla|all['’]|in|con la|con l['’]|dalla|dall['’]|con|dal|al|a)\\s*" + REP, "i"),
  new RegExp("\\bcons[ei]gn[ea]\\s+(?:della|dell['’]|del|di)\\s*" + REP, "i"),
  new RegExp("^(?:(?:allora|ok|bene|poi|ora|adesso|ecco|invece|e)[, ]+)*(?:per (?:la|l['’]|il)\\s*|in\\s+)?" + REP + "\\s*[,:.]", "i"),
];
export function repartoIn(frase) {
  for (const re of RE_REPARTO) { const m = frase.match(re); if (m) { const r = m[1].replace(/\s+/g, " ").trim().toLowerCase(); return /^(utic|obi|spdc)/.test(r) ? r.toUpperCase() : r[0].toUpperCase() + r.slice(1).replace(/ [a-d]$/, (x) => x.toUpperCase()); } }
  return "";
}

// Indizio su chi si sta parlando in una frase. `noti`: Set dei letti già nominati per esteso.
export function indizio(frase, noti = new Set()) {
  const nome = (frase.match(RE_NOME) || [])[1] || "";
  const l = frase.match(RE_LETTO), s = frase.match(RE_STANZA);
  if (l) return { letto: (s ? numero(s[1]) + "-" : "") + numero(l[1]) + (l[2] ? " bis" : ""), nome };
  if (s) return { letto: "stanza " + numero(s[1]), nome };
  const n = frase.match(RE_NUDO);
  if (n) {
    const id = String(parseInt(n[1], 10)) + (n[2] ? " bis" : "");
    const seguito = frase.slice(n[0].length);
    if (noti.has(id) || /^[\s,:]*(?:c['’]è\s+|abbiamo\s+)?(?:il|la|l['’])?\s*(?:signor|sig\.|pazient)/i.test(seguito)) return { letto: id, nome };
  }
  return nome ? { letto: "", nome } : null;
}

// Tutti i letti nominati per esteso («letto 12»): servono a capire i numeri detti da soli.
export function lettiNominati(testo) {
  const noti = new Set();
  for (const f of frasi(testo)) { const i = RE_LETTO.test(f) && indizio(f); if (i && i.letto) noti.add(i.letto); }
  return noti;
}

const CATEG = [
  ["ATTENZIONE", /allergi|isolament|rischio (?:di )?cadut|sponde|mi raccomando|a rischio|contenzion|digiun|non rianim|agitat|aggressiv|allontanament|lesion[ei] da pressione|\bmrsa\b|clostridi/i],
  ["DA FARE", /da fare|ricord|controll(?!at)|monitor|domani|stasera|in attesa|aspett|richied|prenot|chiam|avvis|prelievo|rivalut|sollecit|bisogna|va (?:fatt|ripetut|tra[ns]+fus|mobilizzat|sospes|tolt|mess)[oa]|vanno|dev[eo](?:no)?\b|dovete|c['’]è da|\bda [a-z]+(?:are|ere|ire)\b|programmat|alle (?:ore )?\d/i],
  ["TERAPIA", /terapia|\bmg\b|milligramm|\bml\b|\bev\b|endoven|antibiotic|infusion|insulin|eparin|ossigeno|\bo2\b|litri|flebo|fisiologica|morfina|paracetamolo|furosemide|lasix|ceftriaxone|pompa|unità/i],
];
export const categoria = (t) => (CATEG.find(([, re]) => re.test(t)) || ["SITUAZIONE"])[0];

// parole che portano significato, ridotte alla radice: «furose mide», «furosemide» e «Furosemide» si riconoscono
const VUOTE = new Set("alla alle allo agli della delle dello degli dalla dalle nella nelle sulla come anche sono stato stata fatto fatta deve devono questo questa quello quella molto ancora dopo prima però perché quindi sempre signor signora signore paziente letto allora dunque scusa dimenticavo tornando ecco bene invece ultima cosa".split(" "));
const radici = (t) => (t.toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "").match(/[a-z]{4,}/g) || []).filter((w) => !VUOTE.has(w));
const simili = (a, b) => a.slice(0, 5) === b.slice(0, 5) || (a.length > 4 && b.length > 4 && (a.includes(b) || b.includes(a)));
const CHIACCHIERE = /^(?:letto\s*\w*|ok|va bene|perfetto|grazie|segnato|buon (?:riposo|lavoro|turno|giorno)|buona (?:notte|giornata|serata)|ricord\w*(?: il paziente)?|nessuna? \w+)[\s.,!?]*$/i;

// Cognomi e nomi detti con «signor/signora»: dopo la prima volta bastano da soli («Moretti mangia?», «la Galli»).
function nomiDetti(testo) {
  const nomi = [];
  for (const f of frasi(testo)) { const n = (f.match(RE_NOME) || [])[1]; if (n && !nomi.some((x) => chiaveNome(x) === chiaveNome(n))) nomi.push(normNome(n)); }
  return nomi;
}
const pezziNome = (n) => chiaveNome(n).split(" ").filter((t) => t.length >= 4);
const quasi = (a, b) => a === b || (a.length >= 5 && b.length >= 5 && Math.abs(a.length - b.length) <= 1 && (a.startsWith(b) || b.startsWith(a)));   // «Gallia» è «Galli»

// Chi, tra le persone già sentite, corrisponde a un nome appena detto (magari storpiato o solo il cognome).
// Vale solo se la corrispondenza è una sola: un «Anna» condiviso da due pazienti non decide nulla.
function trovaPerNome(registro, nome, reparto) {
  const t = pezziNome(nome);
  const esatti = registro.filter((x) => x.nome && stessoNome(nome, x.nome));
  const simili = esatti.length ? esatti : registro.filter((x) => x.nome && pezziNome(x.nome).some((a) => t.some((b) => quasi(a, b))));
  const qui = simili.filter((x) => x.reparto === reparto);
  return qui.length === 1 ? qui[0] : simili.length === 1 ? simili[0] : null;
}

// Una frase in pezzi, alle virgole: così «scompenso, in ossigeno a 2 litri» diventa due note con la categoria giusta.
export function clausole(frase) {
  const out = [];
  let prima = "";                                     // pezzi senza contenuto («Allora», «ok») si attaccano al vicino
  for (const c of frase.split(/[,;]\s+/)) {
    if (radici(c).length) { out.push(prima + c); prima = ""; }
    else if (out.length) out[out.length - 1] += ", " + c;
    else prima += c + ", ";
  }
  return out.map((c) => c.trim()).filter(Boolean);
}
// «Poi a letto 4 c'è il signor Moretti»: dice solo chi è, e quello sta già nell'intestazione
const soloChi = (c, nome) => !!indizio(c, new Set(["x"])) && radici(c).filter((w) => !pezziNome(nome || "").some((n) => quasi(n, w)) && !/^allett/.test(w)).length === 0;

// Il cuore dell'attribuzione, senza modello: ogni frase va a un paziente secondo gli indizi detti.
// Tre «ascolti» sempre attivi: reparto (resta finché non cambia), letto, nome e cognome.
// Restituisce i tratti di conversazione, ognuno di un solo paziente: { reparto, letto, nome, testo }.
export function segmenti(testo, reparto = "", max = 700) {
  const noti = lettiNominati(testo), nomi = nomiDetti(testo), registro = [], out = [];
  const generale = (r) => registro.find((x) => x.letto === "generale" && x.reparto === r) || registro[registro.push({ reparto: r, letto: "generale", nome: "" }) - 1];
  let cur = generale(reparto);
  for (const fr of frasi(testo)) {
    const r = repartoIn(fr);
    if (r && r !== reparto) { reparto = r; cur = generale(reparto); }
    let i = indizio(fr, noti);
    if (!i) { const w = (fr.match(/[A-Za-zÀ-ÿ'’]+/g) || []).map(chiaveNome), n = nomi.find((x) => w.includes(chiaveNome(x).split(" ").pop())); if (n) i = { letto: "", nome: n }; }
    if (i && i.letto) {
      let p = registro.find((x) => x.reparto === reparto && x.letto === i.letto);
      // detto prima col solo nome, ora anche col letto: è la stessa persona
      if (!p && i.nome) { const q = trovaPerNome(registro.filter((x) => x.letto === "?"), i.nome, reparto); if (q) { q.letto = i.letto; q.reparto = reparto; p = q; } }
      if (!p) registro.push(p = { reparto, letto: i.letto, nome: "" });
      if (i.nome && (!p.nome || (stessoNome(i.nome, p.nome) && i.nome.length > p.nome.length))) p.nome = i.nome;
      cur = p;
    } else if (i) {
      // solo il nome: se è già stato detto (anche in un altro reparto) si torna a quel paziente
      const p = trovaPerNome(registro, i.nome, reparto);
      if (p && stessoNome(i.nome, p.nome) && i.nome.length > p.nome.length) p.nome = i.nome;
      cur = p || registro[registro.push({ reparto, letto: "?", nome: i.nome }) - 1];
    } else if (/^(?:(?:poi|allora|ok|bene|ecco|infine)[, ]+)*(?:per|in) (?:il |tutto il )?reparto\b|^in generale\b/i.test(fr)) cur = generale(reparto);
    if (fr.replace(/[^A-Za-zÀ-ÿ]/g, "").length < 12 || (r && !i && fr.length < 70) || (!i && fr.length < 45 && /\b(?:grazie|buon (?:riposo|lavoro|turno)|buona (?:notte|giornata))\b/i.test(fr))) continue;      // saluti, e frasi che annunciano solo il reparto
    const u = out[out.length - 1];
    if (u && u.chi === cur && u.testo.length + fr.length < max) u.testo += " " + fr; else out.push({ chi: cur, testo: fr });
  }
  // letto e nome completi, anche se sono arrivati dopo, valgono per tutti i tratti di quella persona
  return out.map(({ chi, testo: t }) => ({ reparto: chi.reparto, letto: chi.letto, nome: chi.nome, testo: t }));
}

// Toglie da una nota ciò che dice solo di chi si parla («Sì, il signor Moretti ha…» → «Ha…»): sta già nell'intestazione.
function senzaChi(c, nome) {
  const n = pezziNome(nome || "");
  const m = c.match(/^(.*?\b(?:signora|signore|signor)\s+)((?:[A-Za-zÀ-ÿ'’]+\s*)+)/i);
  if (m && n.length) {
    const w = m[2].split(/\s+/).filter(Boolean);
    let k = 0; while (k < w.length && n.some((x) => quasi(x, chiaveNome(w[k])))) k++;
    if (k) c = (w.slice(k).join(" ") + " " + c.slice(m[0].length)).trim();
  }
  return c.replace(/^(?:(?:per|in) (?:il |tutto il )?reparto|in generale)\b[,: ]*/i, "").trim();
}

// Senza modello: restano le parole dette, divise alle virgole; la categoria viene dalle parole. Non perde nulla.
export function estraiConRegole(seg, f = 0) {
  return frasi(seg.testo).flatMap(clausole).filter((c) => !soloChi(c, seg.nome)).map((c) => senzaChi(c, seg.nome)).filter((c) => radici(c).length && !CHIACCHIERE.test(c))
    .map((c) => ({ reparto: seg.reparto, letto: seg.letto, nome: seg.nome, cat: categoria(c), testo: c[0].toUpperCase() + c.slice(1).replace(/[.,;]+$/, ""), f }));
}

// ------------------------------------------------------------------ modello

export const SISTEMA = `Riscrivi in note brevi ciò che viene detto di un paziente durante il passaggio di consegne in ospedale. Il testo viene dal riconoscimento vocale e può avere parole sbagliate.
Scrivi una riga per ogni informazione, in questo formato esatto:
CATEGORIA: informazione

CATEGORIA è una di queste:
SITUAZIONE = diagnosi, condizioni, parametri, che cosa è successo
TERAPIA = farmaci, infusioni, ossigeno, dosi
DA FARE = che cosa deve fare o controllare chi monta il turno, con l'orario se è detto
ATTENZIONE = allergie, rischio di caduta, isolamento, digiuno, avvisi importanti

Regole:
- Scrivi solo ciò che viene detto. Non inventare nulla e copia numeri, dosi e orari esattamente come sono.
- Correggi solo gli errori evidenti nei termini medici (per esempio «fai parina» è «eparina»).
- Non ripetere letto e nome del paziente. Ignora saluti, domande e chiacchiere.
- Scrivi solo le righe, nient'altro.`;

export const ESEMPIO = [
  { role: "user", content: "Paziente: letto 4, Anna Conti.\n«Poi a letto 4 c'è la signora Anna Conti, entrata ieri per scompenso, è in furose mide 20 mg due volte al giorno, peso tutte le mattine. Stanotte ha saturato 89, messa in ossigeno a 2 litri. È allergica alla penicillina, ricordatevelo. Va sollecitato il referto della tac.»" },
  { role: "assistant", content: "SITUAZIONE: entrata ieri per scompenso\nTERAPIA: furosemide 20 mg due volte al giorno\nDA FARE: peso tutte le mattine\nSITUAZIONE: stanotte saturazione 89\nTERAPIA: ossigeno a 2 litri\nATTENZIONE: allergica alla penicillina\nDA FARE: sollecitare il referto della TC" },
  { role: "user", content: "Note generali del reparto.\n«Per il reparto, mancano le pompe, ne ho chieste due in rianimazione. Ok, grazie, buon lavoro.»" },
  { role: "assistant", content: "SITUAZIONE: mancano le pompe, chieste due in rianimazione" },
];

export function messaggi(seg) {
  const chi = seg.letto === "generale" ? "Note generali del reparto." : "Paziente: " + [seg.letto && seg.letto !== "?" ? "letto " + seg.letto : "", seg.nome].filter(Boolean).join(", ") + ".";
  return [{ role: "system", content: SISTEMA }, ...ESEMPIO, { role: "user", content: chi + "\n«" + seg.testo + "»" }];
}

const RE_RIGA = /^\s*(?:[-*•]\s*)?(?:\[[^\]]*\]\s*)?\**\s*(SITUAZIONE|TERAPIA|DA FARE|ATTENZIONE)\s*\**\s*[:\-–]\s*(.+?)\s*$/i;

// Righe scritte dal modello per un tratto → voci di quel paziente. Le righe che non rispettano il formato si scartano.
export function leggiRighe(uscita, seg, f = 0) {
  const voci = [];
  for (const riga of uscita.replace(/<think>[\s\S]*?(<\/think>|$)/g, "").split("\n")) {
    const m = riga.match(RE_RIGA);
    if (!m) continue;
    const testo = m[2].replace(/^\**\s*/, "").trim();
    if (testo.length > 2) voci.push({ reparto: seg.reparto, letto: seg.letto, nome: seg.nome, cat: m[1].toUpperCase(), testo: testo[0].toUpperCase() + testo.slice(1), f });
  }
  return voci;
}

const cifre = (t) => (t.match(/\d+(?:[.,]\d+)?/g) || []).map((n) => String(parseFloat(n.replace(",", "."))));
export function numeriDi(testo) {
  const s = new Set(cifre(testo));
  const parole = testo.toLowerCase().match(/[a-zàèéìòù]+/g) || [];
  for (const p of parole) { const i = PAROLE.indexOf(p); if (i >= 0) s.add(String(i)); if (p === "un" || p === "una") s.add("1"); if (p === "mezzo" || p === "mezza") s.add("0.5"); }
  return s;
}

// numeri di una nota, anche scritti in lettere («ventidue»); «un» e «una» non contano
const numeriNota = (t) => { const s = new Set(cifre(t)); for (const p of t.toLowerCase().match(/[a-zàèéìòù]+/g) || []) { const i = PAROLE.indexOf(p); if (i > 1) s.add(String(i)); } return [...s]; };

// Rete di sicurezza dopo il modello. Una nota resta solo se è fatta di parole e numeri realmente detti in quel tratto;
// ogni cosa detta che nessuna nota copre torna così com'è. Quindi: niente di inventato, niente di perso.
// La categoria la decidono le parole, non il modello: gli avvisi di sicurezza finiscono sempre in Attenzione.
export function controlla(voci, seg, f = 0) {
  const num = numeriDi(seg.testo), fonte = radici(seg.testo);
  const buone = voci.filter((v) => {
    const r = radici(v.testo);
    if (CHIACCHIERE.test(v.testo) || !r.length || soloChi(v.testo, seg.nome)) return false;
    if (numeriNota(v.testo).some((n) => !num.has(n))) return false;
    return r.filter((w) => fonte.some((x) => simili(w, x))).length / r.length >= 0.7;
  }).map((v) => ({ ...v, cat: categoria(v.testo) }));
  // una cosa detta è coperta solo da una nota della stessa categoria che ne riprende quasi tutte le parole:
  // «ricordare la penicillina» non sostituisce «è allergico alla penicillina»
  for (const v of estraiConRegole(seg, f)) {
    const r = radici(v.testo);
    const coperta = buone.some((b) => b.cat === v.cat && r.filter((w) => radici(b.testo).some((x) => simili(w, x))).length / r.length >= 0.67);
    if (!coperta) buone.push(v);
  }
  return buone;
}

const stessa = (a, b) => {
  const n = (t) => t.toLowerCase().replace(/[^a-z0-9àèéìòù ]/g, "").replace(/\s+/g, " ").trim();
  const x = n(a), y = n(b);
  return x === y || (x.length > 12 && y.includes(x)) || (y.length > 12 && x.includes(y));
};

let seme = 0;
const nuovoId = () => "p" + Date.now().toString(36) + (seme++).toString(36);

// Voci sparse → pazienti, ognuno con reparto, letto, nome e cognome.
// Un nome sentito una volta insieme al letto porta lì anche le note dette col solo nome; lo stesso letto in due reparti sono due pazienti.
export function fondi(voci) {
  const conLetto = [];                                  // { reparto, letto, nome }: chi è stato nominato insieme al suo letto
  const speciale = (l) => l === "generale" || l === "?";
  for (const v of voci) {
    if (speciale(v.letto)) continue;
    let p = conLetto.find((x) => x.reparto === (v.reparto || "") && x.letto === v.letto);
    if (!p) conLetto.push(p = { reparto: v.reparto || "", letto: v.letto, nome: "" });
    const n = normNome(v.nome);
    if (n && (!p.nome || (stessoNome(n, p.nome) && n.length > p.nome.length))) p.nome = n;
  }
  const gruppi = new Map(), ordine = [];
  for (const v of voci) {
    let reparto = v.reparto || "", letto = v.letto, nome = normNome(v.nome);
    if (letto === "?" && nome) {
      const p = conLetto.find((x) => x.nome && stessoNome(nome, x.nome) && x.reparto === reparto) || conLetto.find((x) => x.nome && stessoNome(nome, x.nome));
      if (p) ({ reparto, letto } = p);
    }
    if (!ordine.includes(reparto)) ordine.push(reparto);
    const noto = conLetto.find((x) => x.reparto === reparto && x.letto === letto);
    const chiave = reparto + "|" + (letto === "?" ? (nome ? "n:" + chiaveNome(nome) : "?") : letto);
    if (!gruppi.has(chiave)) gruppi.set(chiave, { id: nuovoId(), reparto, letto: letto === "?" ? "" : letto, nome: letto === "generale" ? "" : (noto && noto.nome) || nome, note: [] });
    const g = gruppi.get(chiave);
    const doppia = g.note.findIndex((n) => n.cat === v.cat && stessa(n.testo, v.testo));
    const nota = { cat: v.cat, testo: v.testo, f: v.f, ...(v.dubbio ? { dubbio: true } : {}) };
    if (doppia < 0) g.note.push(nota);
    else if (v.testo.length > g.note[doppia].testo.length) g.note[doppia] = nota;
  }
  return ordina([...gruppi.values()], ordine);
}

const peso = (p) => p.letto === "generale" ? 1e6 : !p.letto ? (p.nome ? 1e5 : 2e6) : (parseInt(p.letto.replace(/^stanza /, ""), 10) || 0) * 100 + (parseInt((p.letto.match(/-(\d+)/) || [])[1], 10) || 0) + (/bis/.test(p.letto) ? 0.5 : 0);
// reparti nell'ordine in cui sono stati nominati; dentro il reparto per numero di letto, in fondo le note generali
export function ordina(pazienti, ordine = [...new Set(pazienti.map((p) => p.reparto || ""))]) {
  return pazienti.sort((a, b) => ordine.indexOf(a.reparto || "") - ordine.indexOf(b.reparto || "") || peso(a) - peso(b));
}

export const titolo = (p) => p.letto === "generale" ? "Generale" : !p.letto ? (p.nome || "Da attribuire") : (/^stanza/.test(p.letto) ? "Stanza " + p.letto.slice(7) : "Letto " + p.letto) + (p.nome ? " · " + p.nome : "");

export function comeTesto(consegna) {
  const righe = ["CONSEGNE " + new Date(consegna.creato).toLocaleString("it-IT", { dateStyle: "short", timeStyle: "short" }) + (consegna.titolo ? " - " + consegna.titolo : ""), ""];
  let reparto = null;
  for (const p of consegna.pazienti || []) {
    if ((p.reparto || "") !== reparto) { reparto = p.reparto || ""; righe.push("REPARTO: " + (reparto || "non indicato").toUpperCase(), ""); }
    righe.push(titolo(p).toUpperCase());
    for (const c of CATEGORIE) {
      const note = p.note.filter((n) => n.cat === c);
      if (!note.length) continue;
      righe.push("  " + ETICHETTE[c] + ":");
      for (const n of note) righe.push("   " + (c === "DA FARE" ? (n.fatto ? "[x] " : "[ ] ") : "- ") + n.testo + (n.dubbio ? " (da verificare)" : ""));
    }
    righe.push("");
  }
  return righe.join("\n").trim() + "\n";
}

// ------------------------------------------------------------------ audio

// Taglia il parlato in pezzi per il riconoscimento: mai oltre `maxS`, di preferenza su una pausa.
// `energie`: una misura (RMS) ogni `passoS` secondi. Restituisce l'indice a cui tagliare, o -1 se è presto.
export function dovetagliare(energie, soglia, passoS = 0.1, minS = 6, maxS = 27, pausaS = 0.6) {
  const n = energie.length, pausa = Math.round(pausaS / passoS);
  if (n * passoS >= minS && n >= pausa && energie.slice(n - pausa).every((e) => e < soglia)) return n;
  if (n * passoS < maxS) return -1;
  let min = n - 1;                                   // nessuna pausa: si taglia nel punto più quieto degli ultimi 5 secondi
  for (let i = n - Math.round(5 / passoS); i < n; i++) if (energie[i] < energie[min]) min = i;
  return min + 1;
}

// ------------------------------------------------------------------ audio conservato
// L'audio resta sul dispositivo come interi a 16 bit: metà dello spazio dei numeri che usa il riconoscimento.
export const inInteri = (f) => { const i = new Int16Array(f.length); for (let k = 0; k < f.length; k++) i[k] = Math.max(-1, Math.min(1, f[k])) * 32767; return i; };
export const inReali = (i) => { const f = new Float32Array(i.length); for (let k = 0; k < i.length; k++) f[k] = i[k] / 32767; return f; };

// I pezzi di una registrazione (Int16Array, 16 kHz, mono) in un solo file WAV da riascoltare.
export function wav(pezzi) {
  const n = pezzi.reduce((s, p) => s + p.byteLength, 0), t = new DataView(new ArrayBuffer(44));
  const scrivi = (dove, testo) => [...testo].forEach((ch, i) => t.setUint8(dove + i, ch.charCodeAt(0)));
  scrivi(0, "RIFF"); t.setUint32(4, 36 + n, true); scrivi(8, "WAVEfmt "); t.setUint32(16, 16, true); t.setUint16(20, 1, true); t.setUint16(22, 1, true);
  t.setUint32(24, 16000, true); t.setUint32(28, 32000, true); t.setUint16(32, 2, true); t.setUint16(34, 16, true); scrivi(36, "data"); t.setUint32(40, n, true);
  return new Blob([t, ...pezzi], { type: "audio/wav" });
}

// ------------------------------------------------------------------ onda in caratteri
// Tre onde lente che si incrociano; la forza (da 0 a 1) le fa salire verso i caratteri più pieni.
const SCALA = " ..::-=+*#";
export function onda(t, forza, colonne = 52, righe = 9) {
  let s = "";
  for (let y = 0; y < righe; y++) {
    for (let x = 0; x < colonne; x++) {
      const a = Math.sin(x * 0.17 + t * 0.9) + Math.sin(y * 0.45 - t * 0.6) + Math.sin((x + 2 * y) * 0.09 + t * 0.35);
      s += SCALA[Math.max(0, Math.min(SCALA.length - 1, Math.floor((a / 6 + 0.5) * (0.3 + 0.7 * forza) * SCALA.length)))];
    }
    s += "\n";
  }
  return s;
}

// MB da scaricare per modello e precisione (somma dei file su huggingface.co, vocabolario compreso); da aggiornare se cambia modelliPer
const MB = {
  "whisper-base|q8": 80, "whisper-small|fp16": 413, "whisper-small|fp32": 589,
  "whisper-large-v3-turbo|fp16": 1611, "whisper-large-v3-turbo|fp32": 2885,
  "Qwen3.5-0.8B-Text-ONNX|q4f16": 469, "Qwen3.5-0.8B-Text-ONNX|q4": 551,
  "Qwen3-1.7B-ONNX|q4f16": 1426, "Qwen3-1.7B-ONNX|q4": 2147,
};
export const daScaricare = ({ voce, llm }) => [voce, llm].filter(Boolean)
  .reduce((s, m) => s + (MB[m.id.split("/")[1] + "|" + (m.dtype.encoder_model || m.dtype)] || 0), 0) * 1e6;
export const quanto = (byte) => byte >= 1e9 ? (byte / 1e9).toFixed(2).replace(".", ",") + " GB" : Math.round(byte / 1e6) + " MB";

export const modelliPer = ({ gpu, f16, mobile, memoria }) => {
  if (!gpu) return { livello: "base", voce: { id: "onnx-community/whisper-base", device: "wasm", dtype: "q8" }, llm: null };
  const enc = f16 ? "fp16" : "fp32";
  if (mobile) return {
    livello: memoria >= 8 ? "medio" : "leggero",
    voce: { id: "onnx-community/whisper-small", device: "webgpu", dtype: { encoder_model: enc, decoder_model_merged: "q4" } },
    llm: memoria >= 8 ? { id: "onnx-community/Qwen3-1.7B-ONNX", device: "webgpu", dtype: f16 ? "q4f16" : "q4" }
      : { id: "onnx-community/Qwen3.5-0.8B-Text-ONNX", device: "webgpu", dtype: f16 ? "q4f16" : "q4" },
  };
  return {
    livello: "pieno",
    voce: { id: "onnx-community/whisper-large-v3-turbo", device: "webgpu", dtype: { encoder_model: enc, decoder_model_merged: "q4" } },
    llm: { id: "onnx-community/Qwen3-1.7B-ONNX", device: "webgpu", dtype: f16 ? "q4f16" : "q4" },
  };
};
