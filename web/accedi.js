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
  azione(); passi[n].querySelector("input").focus();
}
const primaVolta = () => document.querySelector("[name=come]:checked").value === "prima";
function azione() { $("vai-testo").textContent = passo ? "Accedi" : primaVolta() ? "Mandami il messaggio" : "Continua"; }
function fine({ stato, titolo, testo, chi, dove, altro, avanti }) {
  $("entra").hidden = true; $("fatto").hidden = false;
  $("fatto-stato").textContent = stato; $("fatto-titolo").textContent = titolo; $("fatto-testo").textContent = testo;
  $("chi").textContent = chi; $("dove").textContent = dove; $("altro").textContent = altro; $("avanti").hidden = !avanti;
}
const daCapo = () => { $("fatto").hidden = true; $("entra").hidden = false; $("password").value = $("codice").value = ""; vai(0); };
async function pronto() {
  const l = await clinAccesso.licenza(false);
  fine({ stato: "Accesso fatto", titolo: "Tutto pronto", chi: l.nome, dove: l.struttura, altro: "Esci dall’account", avanti: !ESTENSIONE,
    testo: ESTENSIONE ? "Aprire ChatGPT, Claude o Gemini e incollare o allegare come sempre: Clin copre i dati prima. Per scrivere un documento, fare clic sull’icona di Clin."
      : "Clin copre i dati dei pazienti su questo dispositivo, prima che arrivino all’IA." });
  $("altro").onclick = async () => { await clinAccesso.esci(); daCapo(); };
}
async function prosegui() {
  const email = $("email").value.trim();
  if (!passo) {
    if (!$("email").reportValidity()) return;
    if (!primaVolta()) { $("per").textContent = email; vai(1); return; }
    const spedita = await clinAccesso.registrati(email);
    fine({ stato: spedita ? "Richiesta ricevuta" : "Serve l’invito", titolo: spedita ? "Controllare la posta" : "Chiedere l’invito", chi: email, dove: "", altro: "Torna all’accesso", avanti: false,
      testo: spedita ? "Fra poco arriva un messaggio per scegliere la password. Se non arriva, guardare fra la posta indesiderata. Poi si torna qui per fare l’accesso."
        : "Il collegamento per scegliere la password lo manda chi gestisce Clin nella struttura." });
    $("altro").onclick = daCapo;
    return;
  }
  if (!(await clinAccesso.entra(email, $("password").value, $("codice").value))) { vai(2); return; }
  $("password").value = $("codice").value = "";
  if (ESTENSIONE) await pronto(); else location.replace("./" + location.search);
}

if (location.hash === "#rinnova") clinAccesso.licenza().then(clinAccesso.spedisciUso);
else {
  clinLingua.set(ESTENSIONE ? (await chrome.storage.local.get("lingua")).lingua : localStorage.getItem("clin-lingua"));
  clinLingua.watch(document.body); document.documentElement.lang = clinLingua.lang;
  $("entra").addEventListener("submit", async (e) => {
    e.preventDefault(); $("vai").disabled = true; $("male").hidden = true;
    try { await prosegui(); } catch (err) { $("male").textContent = err.message; $("male").hidden = false; } finally { $("vai").disabled = false; }
  });
  $("indietro").addEventListener("click", () => vai(0));
  for (const r of document.querySelectorAll("[name=come]")) r.addEventListener("change", azione);
  if (await clinAccesso.licenza()) await pronto(); else vai(0);
}
