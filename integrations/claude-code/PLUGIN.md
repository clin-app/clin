# Clin per Claude Code

Clin pseudonimizza in locale documenti sanitari e dati di ricerca prima che l'agente li
legga. Questo plugin porta in Claude Code la Skill `/clin`, la guardia sugli
originali e il server MCP di Clin, in un'installazione sola.

Clin non è nel catalogo ufficiale di Anthropic: si aggiunge il suo catalogo (il repository
`clin-app/clin`) e da lì si installa. In una sessione di Claude Code, uno alla volta:

```text
/plugin marketplace add clin-app/clin
/plugin install clin@clin
```

Poi, facoltativo e consigliato, `/clin modello` scarica CLINER, il modello di Clin per i
dati senza etichetta (circa 800 MB, una volta sola, impronta SHA-256 verificata).

## Accesso

Clin si usa con un account: gratuito e personale, oppure quello della propria struttura. Nel proprio terminale, non nella chat:
`~/.clin/bin/clin accedi`; la prima volta `~/.clin/bin/clin accedi --registrami EMAIL`, poi si sceglie la password dal
messaggio ricevuto. Vale 14 giorni anche senza rete e si rinnova da solo. `~/.clin/bin/clin esci` toglie l'account.

## Come si usa

Si apre Claude Code nella cartella dei dati e si scrive `/clin`. Da quel momento:

- la cartella è protetta: gli originali non si possono leggere, cercare né stampare;
- Clin prepara le copie pseudonimizzate di PDF, Word, PowerPoint, email, foto, Excel, CSV e
  dataset statistici e apre una pagina sul computer: ogni copia passa in `Clin_anonimizzati/` solo
  dopo «Ok, può andare all'IA», e l'agente lavora solo su quelle approvate;
- a fine risposta i risultati (tabelle, relazioni, presentazioni) vengono ricondotti
  ai dati reali in una cartella che l'agente non vede.

`/clin stato` mostra che cosa è attivo, `/clin off` disattiva la protezione.

Sul Mac si può fare lo stesso dal Finder: `~/.clin/bin/clin cartelle installa`, una volta, nel proprio terminale, e si accende
l'interruttore che il Mac propone; poi tasto destro su una cartella, «Abilita Clin su questa cartella». I documenti che vi arrivano si preparano da soli e aspettano l'ok.
Prima di togliere il plugin: `~/.clin/bin/clin cartelle rimuovi`.

Per un ospedale, `~/.clin/bin/clin ospedale personale elenco.xlsx` (nel terminale, non nella chat) fa riconoscere tutto il
personale; un profilo già preparato si installa con `~/.clin/bin/clin ospedale installa ospedale.clin`.
I tipi di documento che la struttura insegna dal cruscotto arrivano da soli con l'account e valgono anche qui.

## Che cosa fa sul computer

Tutta l'elaborazione avviene in locale. I documenti non vengono mai inviati in rete
dal plugin.

- **Primo uso**: crea un ambiente Python dedicato in `~/.clin/plugin-venv` e vi
  installa da PyPI due pacchetti in versione fissa (PyMuPDF 1.28.0, openpyxl 3.1.5).
  Scarica poi da GitHub il modello OCR italiano di Tesseract (2,6 MB), verificandone
  l'impronta SHA-256. Oltre all'accesso e al rinnovo della licenza, sono le uniche connessioni che il plugin apre. Serve Python
  3.10 o successivo.
- **Dati locali**: la tabella che collega segnaposto e pseudonimi ai dati reali sta
  in `~/.clin`, leggibile solo dall'utente. La guardia ne nega l'accesso all'agente.
- **Hook**: intercetta `Read`, `Bash`, `Monitor`, `Grep`, `Glob` e `LS` sui documenti originali delle sole
  cartelle protette, ripulisce l'output dei comandi, ferma i messaggi che contengono
  dati personali e a fine risposta riconduce i risultati ai dati reali. Fuori dalle
  cartelle protette non interviene.
- **Server MCP** `clin`: strumenti `anonimizza_documento` e `crea_copie_anonime`.

## Aggiornamenti

Ogni modifica pubblicata riceve un nuovo numero di versione. Claude Code la scarica
quando si aggiorna il plugin (`/plugin` › Installed › clin › Update) oppure da solo,
se per questo marketplace è attivo l'aggiornamento automatico (`/plugin` ›
Marketplaces › clin).

## Limiti

L'ok si dà nella pagina che si apre da sola o con `~/.clin/bin/clin approva` nel proprio terminale: l'agente non
può darlo. Ciò che si scrive a mano nella chat non viene mostrato né coperto.

Clin pseudonimizza: riduce i dati che raggiungono il fornitore dell'IA, ma non
sostituisce le autorizzazioni necessarie al trattamento. Uno script scritto
dall'agente ed eseguito può aprire un originale senza che il comando lo riveli: la
guardia ripulisce l'output, ma non è una barriera assoluta.

## Progetto

Codice, documentazione completa, estensione per Chrome ed Edge e applicazione
desktop: <https://github.com/clin-app/clin> · <https://clin-app.github.io/clin/>.
Licenza AGPL-3.0.
