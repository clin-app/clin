// Clin - lettura della pagina aperta. La funzione viene eseguita dentro la pagina (chrome.scripting): deve bastare
// a se stessa. Restituisce il testo selezionato, se c'e', altrimenti tutto cio' che si vede, compresi i valori dei campi.
export function leggiPagina() {
  const scelto = String(getSelection() || "").trim();
  if (scelto.length > 40) return { testo: scelto, selezione: true };
  const BLOCCO = /^(block|flex|grid|list-item|table|table-row|flow-root|table-caption)$/;
  const SALTA = /^(SCRIPT|STYLE|NOSCRIPT|TEMPLATE|SVG|CANVAS|IFRAME|NAV|BUTTON)$/i;
  let out = "";
  const riga = () => { if (out && !out.endsWith("\n")) out += "\n"; };
  const visita = (n) => {
    if (n.nodeType === 3) { out += n.data.replace(/\s+/g, " "); return; }
    if (n.nodeType !== 1 || SALTA.test(n.tagName)) return;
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
    for (const c of n.tagName === "SLOT" ? n.assignedNodes({ flatten: true }) : (n.shadowRoot || n).childNodes) visita(c);
    if (blocco) riga();
    else if (st.display === "table-cell") out += "\t";
  };
  if (document.body) visita(document.body);
  return { testo: out.replace(/[  ]+/g, " ").replace(/ ?\n ?/g, "\n").replace(/\n{3,}/g, "\n\n").trim(), selezione: false };
}
