// Clin - pagina d'accesso, un passaggio alla volta. Con #rinnova (cornice nascosta dell'app web) rinnova soltanto la licenza.
const $ = (id) => document.getElementById(id);
const ESTENSIONE = location.protocol === "chrome-extension:";
const passi = [...document.querySelectorAll("[data-passo]")];
let passo = 0;

function vai(n, quanti = Math.max(2, n + 1)) {      // i puntini dicono a che punto si e'
  passo = n; passi.forEach((p, i) => { p.hidden = i !== n; });
  $("indietro").hidden = !n; $("male").hidden = true;
  const conto = document.createElement("span"), nome = document.createElement("div");
  conto.append(...Array.from({ length: quanti }, (_, i) => Object.assign(document.createElement("i"), { className: i < n ? "ok" : i === n ? "qui" : "" })));
  nome.textContent = `Passaggio ${n + 1} di ${quanti}`;
  $("passi").replaceChildren(nome, conto);
  const nuova = primaVolta();
  $("dati-titolo").textContent = nuova ? "Crea il tuo account" : "Accedi";
  $("dati-nota").textContent = nuova ? "Arriva un messaggio con il collegamento per scegliere la password. Chi lavora in una struttura che usa Clin scrive l’email istituzionale."
    : "Con l’email e la password del proprio account Clin.";
  $("riga-password").hidden = $("riga-scordata").hidden = nuova; $("riga-privacy").hidden = !nuova;
  $("vai-testo").textContent = !n ? "Continua" : nuova ? "Crea l’account" : "Accedi";
  if (n) (n === 1 && !nuova && $("email").value ? $("password") : passi[n].querySelector("input")).focus();
}
const primaVolta = () => document.querySelector("[name=come]:checked").value === "prima";
const scegli = (come) => { document.querySelector(`[name=come][value=${come}]`).checked = true; vai(1); };
function fine({ stato, titolo, testo, chi, dove, altro, avanti }) {
  $("entra").hidden = true; $("fatto").hidden = false;
  $("fatto-stato").textContent = stato; $("fatto-titolo").textContent = titolo; $("fatto-testo").textContent = testo;
  $("chi").textContent = chi; $("dove").textContent = dove; $("altro").textContent = altro; $("avanti").hidden = !avanti;
}
const daCapo = () => { $("azioni").hidden = true; $("fatto").hidden = true; $("entra").hidden = false; $("password").value = $("codice").value = ""; scegli("password"); };
// subito dopo l'accesso: le cose da aprire, non solo una conferma
const SITO = "https://clin-app.github.io/clin/";
const ICONE = { chat: '<path d="M5 6.5A2.5 2.5 0 0 1 7.5 4h9A2.5 2.5 0 0 1 19 6.5v6a2.5 2.5 0 0 1-2.5 2.5H11l-4 3.5V15h0A2 2 0 0 1 5 13z"/>',
  app: '<rect x="3.5" y="5" width="17" height="12" rx="2"/><path d="M9 20h6M12 17v3"/>', pezzo: '<path d="M9 4.5h3.5v2a1.75 1.75 0 1 0 3.5 0v-2H19.5V9h-2a1.75 1.75 0 1 0 0 3.5h2V19.5H15v-2a1.75 1.75 0 1 0-3.5 0v2H4.5V15h2a1.75 1.75 0 1 0 0-3.5h-2V4.5z"/>',
  pagina: '<path d="M14 3.5H7.5A1.5 1.5 0 0 0 6 5v14a1.5 1.5 0 0 0 1.5 1.5h9A1.5 1.5 0 0 0 18 19V7.5z"/><path d="M14 3.5v4h4M9 12h6M9 15.5h4"/>' };
const svg = (d) => `<svg class="i" viewBox="0 0 24 24" aria-hidden="true">${d}</svg>`;
function azioni(voci, nota) {
  $("azioni").replaceChildren(...voci.map(([titolo, sotto, icona, url, qui]) => {
    const a = document.createElement("a");
    a.className = "scelta-r"; a.href = url; if (!qui) { a.target = "_blank"; a.rel = "noopener"; }
    a.innerHTML = `<span class="tondo">${svg(ICONE[icona])}</span><div><b></b><span class="nota"></span></div>${svg('<path d="M10 7l5 5-5 5"/>')}`;
    a.querySelector("b").textContent = titolo; a.querySelector(".nota").textContent = sotto;
    return a;
  }), ...(nota ? [Object.assign(document.createElement("p"), { className: "nota", textContent: nota })] : []));
  $("azioni").hidden = false;
}
async function pronto() {
  const l = await clinAccesso.licenza(false);
  fine({ stato: "Accesso fatto", titolo: "Tutto pronto", chi: l.nome, dove: l.struttura, altro: "Esci dall’account", avanti: !ESTENSIONE,
    testo: ESTENSIONE ? "Si incolla o si allega come sempre: Clin copre i dati dei pazienti prima che arrivino all’IA."
      : "Clin copre i dati dei pazienti su questo dispositivo, prima che arrivino all’IA." });
  if (ESTENSIONE) azioni([["ChatGPT", "chatgpt.com", "chat", "https://chatgpt.com/", true],
    ["Claude", "claude.ai", "chat", "https://claude.ai/new", true],
    ["Gemini", "gemini.google.com", "chat", "https://gemini.google.com/app", true],
    ["App web di Clin", "Per i file sul computer: PDF, Word, Excel, foto", "pagina", SITO + "app/"]],
    "Per una pagina del gestionale: aprirla e premere l’icona di Clin in alto a destra.");
  else azioni([["Estensione per Chrome", "Clin dentro ChatGPT, Claude, Gemini e il gestionale", "pezzo", SITO + "#via-estensione"],
    ["App sul computer", "Per Mac e Windows, anche senza internet", "app", SITO + "#desktop"]]);
  $("altro").onclick = async () => { await clinAccesso.esci(); daCapo(); };
}
async function manda() {      // account nuovo o password dimenticata: lo stesso messaggio
  if (!$("email").reportValidity()) return;
  const email = $("email").value.trim(), spedita = await clinAccesso.registrati(email);
  if (spedita) localStorage.setItem("clin.noto", "1");
  fine({ stato: spedita ? "Richiesta ricevuta" : "Serve l’invito", titolo: spedita ? "Controllare la posta" : "Chiedere l’invito", chi: email, dove: "", altro: "Torna all’accesso", avanti: false,
    testo: spedita ? "Fra poco arriva un messaggio per scegliere la password. Se non arriva, guardare fra la posta indesiderata. Poi si torna qui per fare l’accesso."
      : "Il collegamento per scegliere la password lo manda chi gestisce Clin nella struttura." });
  $("altro").onclick = daCapo;
}
async function prosegui() {
  const email = $("email").value.trim();
  if (!passo) { vai(1); return; }
  if (primaVolta()) { await manda(); return; }
  if (!$("email").reportValidity()) return;
  if (!(await clinAccesso.entra(email, $("password").value, $("codice").value))) { vai(2); return; }
  $("password").value = $("codice").value = ""; localStorage.setItem("clin.noto", "1");
  if (ESTENSIONE) await pronto(); else location.replace("./" + location.search);
}

if (location.hash === "#rinnova") clinAccesso.licenza().then(clinAccesso.spedisciUso);
else {
  clinLingua.set(ESTENSIONE ? (await chrome.storage.local.get("lingua")).lingua : localStorage.getItem("clin-lingua"));
  clinLingua.watch(document.body); document.documentElement.lang = clinLingua.lang;
  const prova = async (lavoro) => {
    $("vai").disabled = true; $("male").hidden = true;
    try { await lavoro(); } catch (err) { $("male").textContent = err.message; $("male").hidden = false; } finally { $("vai").disabled = false; }
  };
  $("entra").addEventListener("submit", (e) => { e.preventDefault(); prova(prosegui); });
  $("scordata").addEventListener("click", () => prova(manda));
  $("indietro").addEventListener("click", () => vai(passo - 1));
  // chi ha gia' un account su questo browser trova subito email e password; gli altri scelgono
  if (await clinAccesso.licenza()) await pronto();
  else if (location.hash === "#crea") scegli("prima");
  else if (location.hash === "#accedi" || localStorage.getItem("clin.noto")) scegli("password");
  else vai(0);
}
