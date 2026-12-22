<p align="center"><img src="assets/logo.svg" width="88" alt="Clin"></p>

<h1 align="center">Clin</h1>
<p align="center"><b>Clinical Data Pseudonymizer for AI</b><br>
Pseudonimizzazione locale di documenti sanitari prima dell'uso con l'intelligenza artificiale.</p>

---

## A cosa serve

Referti, lettere di dimissione, cartelle cliniche ed estrazioni di dati contengono
nomi, codici fiscali, date di nascita e recapiti dei pazienti. Quando questi
documenti vengono incollati in Claude, ChatGPT o in un altro assistente, i dati
raggiungono i server del fornitore.

Clin elimina i dati identificativi **in locale, prima dell'invio**.
All'IA arriva un testo come questo:

```text
Paziente: [PAZIENTE_1], nato il [DATA_NASCITA_1], CF [ID_1].
[PAZIENTE_1] riferisce febbre da 3 giorni. Visitato dal Dott. [MEDICO_1].
Emoglobina 13,5 g/dL, PCR 0,45 mg/dL.
```

Il contenuto clinico resta leggibile; i segnaposto sono stabili (la stessa persona
ha sempre lo stesso segnaposto, anche in documenti diversi della stessa sessione).
La tabella che collega i segnaposto ai dati originali resta in locale.

## Avvio rapido

```bash
git clone https://github.com/clin-app/clin.git && cd clin
python3 -m pip install -r requirements.txt
python3 clin.py ner installa  # facoltativo, consigliato: modello CLINER per i dati senza etichetta (~800 MB)
python3 clin.py installa      # una volta: collega Clin a Claude Code
```

In Claude Code c'è anche il **plugin**, senza terminale: Skill `/clin`, guardia
sugli originali e server MCP in un'installazione sola.

```text
/plugin marketplace add clin-app/clin
/plugin install clin@clin
```

Con Claude Code precedente alla 2.1.275: `/plugin marketplace add clin-app/clin`,
poi `/plugin install clin@clin`. Al primo uso il plugin prepara da solo un ambiente
Python dedicato in `~/.clin/plugin-venv` (PyMuPDF, openpyxl e modello OCR, circa un
minuto; serve Python 3.10 o successivo). Chi ha già installato Clin dal terminale non
ha bisogno del plugin: le due installazioni insieme eseguono la guardia due volte.

Poi si apre Claude Code (terminale, IDE o scheda Code di Claude Desktop) nella
cartella dei dati e si scrive `/clin`. Clin protegge la cartella, crea copie
pseudonimizzate di Excel, CSV, PDF, Word e file di testo in `Clin_anonimizzati/`
(sottocartelle comprese) e Claude lavora solo su quelle. Ogni copia e ogni
sottocartella ha un nome neutro (`FILE-0001`, `CART-0001`): il nome vero, che può
contenere quello del paziente, non arriva mai all'agente; Clin sa in locale da
quale originale viene ogni copia, e nei risultati `FILE-0003` torna il nome vero.
Ripetere `/clin` dopo aver aggiunto documenti rielabora solo quelli nuovi o
modificati. `/clin stato` (o `python3 clin.py stato`) mostra quali agenti sono
collegati, se la cartella è protetta e quali motori sono attivi.

Che cosa copre `/clin`:

- **Documenti di partenza**: PDF, foto, TIFF di più pagine, Word (anche `.doc` e
  `.rtf`), PowerPoint, email (`.msg`, `.eml`), testi, Excel, CSV e dataset
  SPSS, Stata e SAS (convertiti in CSV; servono `pandas` e `pyreadstat`, che
  l'installazione prova ad aggiungere). In Word e PowerPoint immagini, oggetti
  incorporati, autori di commenti e revisioni vengono svuotati. Email,
  `.doc` e `.rtf` escono come testo; gli allegati delle email vengono contati, non letti.
  DICOM e i vecchi `.xls`/`.ppt` restano chiusi e `/clin` lo segnala.
- **Date**: in fogli, dataset, PDF, Word, PowerPoint e testi, invece di essere
  oscurate vengono spostate di 400 anni esatti (14/05/2023 diventa 14/05/2423); nei
  PDF la data spostata è scritta al posto dell'originale, anche sulle scansioni.
  `python3 tools/prova_documenti.py` verifica la stessa lettera in quattro formati. Il calendario gregoriano si ripete identico ogni
  400 anni (146097 giorni, 20871 settimane): giorno, mese, giorno della settimana,
  stagione, anni bisestili, intervalli ed età restano quelli veri, anche tra file
  diversi, quindi ogni analisi è corretta. Nei risultati Clin riporta date e anni a
  quelli veri in ogni forma (`2423-05-14`, `14 maggio 2423`, `May 14, 2423`,
  `maggio 2423`, `Q2 2423`, `nel 2423`, colonne `anno`).
  La prova `python3 tools/prova_analisi.py` esegue le stesse analisi su uno studio
  simulato reale e sulle copie pseudonimizzate e confronta i risultati ricondotti con la
  verità, file per file.
  Limite dichiarato: giorno e mese sono quelli veri e la regola dei 400 anni è
  pubblica, quindi le date sono mascherate, non segrete. Chi preferisce date non
  ricostruibili da terzi usa `clin.py impostazioni date_calendario no`: le date
  vengono spostate di un numero segreto di giorni, restano esatti intervalli ed età
  ma non si possono fare analisi per anno o per stagione (Clin avvisa se nei
  risultati ne restano). Con `date_traslate no` le date tornano oscurate.
- **Risultati**: Word, PowerPoint, Excel, CSV, Markdown, HTML, LaTeX, quaderni
  `.ipynb`, R Markdown/Quarto, SVG tornano con i dati reali nella cartella dei
  risultati. PDF e immagini prodotti dall'agente no.
- **Analisi ricostruibili**: nelle copie i PDF portano il codice (`PAZ-0001`) al posto
  del nome e le scansioni un livello di testo invisibile già pseudonimizzato, così lettere,
  referti ed export si collegano; Cognome e Nome in colonne separate tornano ognuno
  al suo posto; due omonimi restano distinti dal codice fiscale o, se manca, dalla
  data di nascita; un nome
  letto male dall'OCR («lacono» per «Iacono») resta lo stesso paziente.
  `python3 tools/prova_ricostruzione.py` esegue undici scenari (CSV, Excel, PDF,
  scansioni, Word, fino a ricoveri ripetuti con 29 febbraio ed età oltre i 90 anni e
  a uno studio con omonimi veri) e verifica che il risultato ricondotto coincida con quello sugli originali.
- **File senza dati di pazienti** (articoli, linee guida) nella stessa cartella:
  `python3 clin.py escludi <file o cartella>` li lascia leggibili così come sono.
  Lo può eseguire solo l'utente dal proprio terminale, come `originale`,
  `ripristina`, `dimentica`, `disinstalla` e la modifica delle impostazioni. Per i dettagli: «Guardia automatica per agenti».

Senza riga di comando: `python3 clin.py` apre l'applicazione grafica.

## Modi d'uso

| Modo | Per chi | Cosa riceve l'IA |
|---|---|---|
| **Applicazione** | Chi deve condividere file | PDF con oscuramento irreversibile, Excel e CSV con pseudonimi |
| **Collegamento MCP** | Chat di Claude Desktop, Cursor e altri client MCP | Solo il testo pseudonimizzato del file indicato |
| **Modalità appunti** | ChatGPT, Gemini, Copilot e qualunque chat nel browser | Il testo copiato, già pseudonimizzato al momento dell'incolla |
| **Estensione Chrome/Edge** | ChatGPT, Claude, Gemini, Copilot, Mistral nel browser | Testi e file intercettati nella pagina e pseudonimizzati prima dell'invio |
| **Barra laterale** (stessa estensione) | Chi scrive lettere e relazioni dalla cartella aperta nel browser | Il solo testo pseudonimizzato approvato dal medico, verso l'IA scelta |
| **Guardia per agenti** | Claude Code, Codex, Antigravity su cartelle di dati (`/clin`) | Solo copie pseudonimizzate: gli originali vengono intercettati dagli hook |
| **Telefono** | iPhone e Android, con qualunque app di IA | Foto con riquadri neri e testo con segnaposto, prodotti sul telefono |

---

## Consegne al cambio turno

**Shifter** (`docs/consegne/`) è un'app web per il telefono che ascolta il
passaggio di consegne e lo riordina in note per paziente: situazione, terapia,
cose da fare, avvisi. Riconoscimento vocale (Whisper) e modello di linguaggio
girano nel browser con transformers.js; dopo la prima preparazione funziona
senza rete e nessun dato lascia il dispositivo. La registrazione resta sul
dispositivo con le note, si riascolta, e si elimina solo per scelta. Dettagli nella
[guida tecnica](docs/guida.html#consegne).

Per registrare a iPhone bloccato c'è un guscio nativo da compilare con Xcode:
[`ios/shifter/`](ios/shifter/README.md).

```bash
node --test tests/consegne.test.mjs      # logica di attribuzione al paziente
python3 tools/consegne_icone.py          # icone dal logo
```

---

## Sul telefono

Clin funziona anche come **app web installabile** su iPhone e Android. Tutta
l'elaborazione avviene nel browser del telefono: lo stesso motore Python di Clin
(eseguito con Pyodide), l'OCR delle foto (Tesseract.js) e la lettura dei PDF
(pdf.js) sono ospitati insieme all'app. Il browser riceve una regola di
sicurezza (`Content-Security-Policy: connect-src 'self'`) che **impedisce
qualunque connessione verso altri siti**: i dati non possono lasciare il
telefono. Dopo il primo avvio l'app funziona anche senza rete.

Il testo pseudonimizzato si corregge direttamente: **toccare un segnaposto** lascia
quel dato in chiaro, **selezionare una parola** la copre ovunque compaia. Le
scelte fatte restano elencate sotto il testo e si annullano con un tocco.

**Con l'estensione, anche il modello.** L'app web da sola lavora con le regole.
Su un computer dove è installata l'estensione Clin, la pagina chiede i nomi senza
etichetta al modello locale dell'estensione (`extension/ponte.js`): i testi
passano dalla pagina all'estensione, mai alla rete.

**Scheda «Ricerca».** Prepara per uno studio tabelle (Excel, CSV) e documenti
(PDF, Word, testo):

- per ogni colonna si sceglie *Automatico*, *Codice*, *Togli* o *Mantieni*;
- lo stesso paziente riceve lo stesso codice in tutti i file; le date sono
  spostate in modo che i calcoli clinici restino giusti;
- due uscite: **pseudonimizzata** (si torna ai dati veri solo con il file chiave;
  resta un dato personale) o **verso l'anonimato** (nessuna chiave; età in fasce di
  5 anni, data di nascita all'anno, altre date al mese, CAP alle prime due cifre,
  combinazioni condivise da meno di 5 persone nascoste);
- per ogni tabella la **verifica dei tre criteri** delle Linee guida EDPB 02/2026
  sull'anonimizzazione (nessun record isolabile, nessun collegamento, nessuna
  inferenza), con l'approccio semplificato: Clin dice se il file può dirsi anonimo
  o resta un dato personale, e non lo chiama anonimo solo perché manca la chiave;
- il **file chiave** (`.clinkey`) è cifrato con una parola d'ordine (AES-GCM,
  PBKDF2) e resta all'utente: riaprendolo, i file successivi dello studio ricevono
  gli stessi codici;
- un **rapporto** senza dati personali riassume scelte, generalizzazione ed esito
  dei criteri con i paragrafi di riferimento: è la documentazione del processo
  che le linee guida chiedono di conservare, utile a comitato etico e DPO.

Dal terminale, la stessa verifica su qualunque CSV o Excel (`clin_anonimato.py`):

```bash
python3 clin.py anonimato dataset.csv                       # esito dei tre criteri
python3 clin.py anonimato dataset.csv --generalizza out.csv # prima rende i dati meno precisi
```

| Contenuto | Cosa fa Clin sul telefono |
|---|---|
| Foto di un referto, di una ricetta, di una cartella | Legge il testo (OCR), copre con riquadri neri nomi, CF, date di nascita, medici e ogni sequenza che somiglia a un codice (l'OCR può deformare un CF); produce una nuova immagine senza metadati (posizione GPS, dispositivo) e il testo con segnaposto |
| PDF | Estrae il testo di tutte le pagine e lo restituisce con segnaposto |
| Email (.msg, .eml), vecchi Word (.doc), .rtf | Testo con segnaposto: oggetto, mittente, destinatari e corpo; gli allegati vanno aggiunti a parte |
| TIFF, anche di più pagine | Letto con l'OCR, testo con segnaposto |
| Word (.docx), CSV, TXT | Testo con segnaposto; nei CSV le colonne identificative sono riconosciute dall'intestazione |
| Audio | La registrazione va trascritta con il telefono (iPhone: Note vocali o dettatura; Android: Registratore); la trascrizione si incolla in Clin |
| Testo copiato | «Incolla dagli appunti» → «Pseudonimizza» |

Ogni parola dell'immagine si può oscurare o scoprire con un tocco, prima di
condividerla. Nel testo, toccando un segnaposto gli si dà un altro nome («caso A»
diventa `[CASO_A_1]`) o si lascia il dato in chiaro; «Annulla» e «Ripeti» (Cmd/Ctrl+Z)
tornano sulle scelte.

**Lingue.** App web, estensione e app desktop sono in italiano, inglese, francese e
tedesco. I testi restano in italiano nel codice; le traduzioni stanno in `lingue.json`,
che `web/lingua.js` e `clin_lingua.py` applicano mentre i testi compaiono. I segnaposto
e i rapporti restano in italiano.

**Indirizzo: https://clin-app.github.io/clin/app/**

### Installazione sul telefono

1. Aprire l'indirizzo nel browser (Safari su iPhone, Chrome su Android).
2. iPhone: Condividi → «Aggiungi alla schermata Home». Android: menu → «Installa app».
3. Al primo avvio vengono scaricati circa 25 MB (motore e OCR), poi l'app lavora offline.

### Dal menu Condividi

- **Android:** dopo l'installazione Clin compare tra le app del menu Condividi
  (foto, PDF, testo): basta scegliere Clin dalla Galleria, da File o da WhatsApp.
- **iPhone:** iOS non permette alle app web di ricevere file dal menu
  Condividi. Per foto e PDF si apre Clin e si sceglie il file (libreria foto,
  fotocamera o File). Per il testo si può creare un Comando Rapido:
  1. app **Comandi Rapidi** → «+» → nome «Clin»;
  2. impostazioni del comando → «Mostra nel foglio di condivisione», tipi:
     Immagini, PDF, Testo;
  3. azioni: «Estrai testo da Input comando rapido» (lettura sul telefono),
     «Copia negli appunti», «Apri URL» con l'indirizzo di Clin;
  4. in Clin: «Incolla dagli appunti» → «Pseudonimizza».

### Pubblicazione dell'app web

```bash
python3 web/build.py
```

Il comando crea `web/dist` (circa 25 MB) e verifica ogni libreria con SHA-256.
La cartella si pubblica su un qualunque hosting statico con HTTPS (GitHub Pages,
Vercel, Netlify, server interno della struttura). L'hosting serve solo file
statici: non riceve i documenti, che restano nel telefono.

La versione pubblica è in `docs/app/` di questo repository, servita da GitHub
Pages insieme al sito. Per aggiornarla dopo una modifica si usa lo script di
pubblicazione (vedi «Pubblicazione di una nuova versione»), oppure solo:

```bash
python3 web/build.py && rm -rf docs/app && cp -R web/dist docs/app
git add docs/app && git commit -m "App web aggiornata" && git push
```

Al successivo avvio i telefoni scaricano la nuova versione e la conservano per
l'uso offline.

---

## Estensione per ChatGPT, Claude e Gemini

Per chi usa le chat IA nel browser (per esempio sul PC del reparto), l'estensione
**Clin per Chrome ed Edge** lavora direttamente nella pagina della chat:

- testo incollato, file trascinati e file scelti con la graffetta vengono fermati
  **prima** che il sito li riceva, pseudonimizzati sul computer e inseriti nel campo
  della chat come testo con segnaposto (PDF, Word, email, TXT, CSV e foto con OCR);
- prima che qualcosa entri nella chat si apre la **finestra di controllo**: a sinistra
  l'anteprima reale del documento già coperto (pagine, zoom), a destra i dati trovati,
  raggruppati per tipo, ciascuno con il suo interruttore per lasciarlo in chiaro. Una
  parola sfuggita si aggiunge scrivendola o selezionandola nell'anteprima, un clic sul
  segnaposto gli cambia nome, le frecce annullano e ripetono. Solo con
  «Ok, può andare all'IA» (Cmd/Ctrl+Invio) testo o file arrivano al sito; Esc annulla;
- la finestra si apre sempre, anche per un testo breve in cui non c'è nulla da coprire, e segnala
  le frasi che potrebbero far riconoscere la persona senza il nome;
- il documento viene letto una volta sola per revisione (pagine, OCR e risultati del
  modello restano in memoria): ogni correzione ricalcola solo la copertura, in una
  frazione di secondo. Le pagine scansionate si leggono in parallelo (fino a 3 worker
  OCR) e il modello usa più thread (il documento del motore è cross-origin isolated);
- l'icona di Clin e il pulsante **Clin** in basso a destra aprono la barra laterale: lì
  «Clin su questa chat» (acceso o in pausa) e l'ultima risposta dell'IA con i dati reali
  e «Copia», fuori dalla pagina: il sito della chat non può leggere i nomi ripristinati.
  La tabella dei segnaposto sta in `chrome.storage.session` (solo in memoria, cancellata
  alla chiusura del browser);
- l'IA riceve **i file stessi** con i dati coperti: PDF ridisegnati con riquadri che
  riportano il segnaposto (più un livello di testo invisibile già pseudonimizzato),
  foto senza EXIF, Word con i segnaposto, Excel e CSV con pseudonimi per colonna;
- i dati senza etichetta («Elira Shehu, 45enne, giunge in PS…») li trova **CLINER**,
  il modello addestrato da Clin sui documenti clinici, esportato in ONNX
  (`tools/export_gliner2_onnx.py`, 649 MB: compressa solo la tabella dei vocaboli)
  ed eseguito con onnxruntime-web: nomi, indirizzi, strutture sanitarie, numeri di
  cartella, codici, telefoni ed email. `tools/prova_cliner.py` verifica in Chromium
  che il browser dia gli stessi risultati di Python. Su documenti clinici mai visti
  (MultiGraSCCo, italiano) Clin con CLINER trova il 90% dei dati personali, contro il
  78% con il modello precedente;
- nessuna richiesta di rete nel pacchetto completo per pseudonimizzare: motore (Pyodide, pdf.js,
  Tesseract, CLINER) dentro l'estensione. Il pacchetto per il Chrome Web Store
  (limite di 128 MB) scarica `model.onnx` una sola volta dalla release
  `modello-cliner-v1`, ne verifica lo SHA-256 e lo conserva nella cache del browser.

Siti: chatgpt.com, claude.ai, gemini.google.com, copilot.microsoft.com, chat.mistral.ai.

### Barra laterale: scrivere un documento

Fuori dalle chat, l'icona apre una barra a destra (`extension/lato.html`), che resta aperta; «Questa pagina» legge la scheda in vista fino in
fondo (`extension/pagina.js`), le altre parti della cartella scelte dal medico, le altre schede aperte dello stesso sito (proposte da sole), gli indirizzi incollati (aperti in una scheda dietro), il testo incollato, i PDF mostrati nella pagina e i file aggiunti, in testo ordinato (titoli, «Etichetta: valore», elenchi, tabelle); ricava dalla schermata chi è il paziente e chi il personale (il nome si corregge nella barra); copre i dati sul computer; mostra il testo che partirà; dopo
l'approvazione lo manda all'IA scelta e rimette i nomi nella bozza, segnalando numeri e codici che non tornano. Se si chiede una tabella, «Scarica per Excel» la salva come CSV (`csv()` in `extension/ia.js`).
Con «Chi scrive» scrive in una chat del browser (ChatGPT, Gemini, Claude, Copilot, Mistral) che lavora in una finestra ridotta a
icona: la barra resta l'unica interfaccia, anche per le modifiche; la finestra si mostra solo per l'accesso o se la risposta non si trova.
La conversazione resta, pseudonimizzata, nella cronologia dell'account della chat. In alternativa l'IA collegata può essere Claude, una compatibile con OpenAI (Azure, Mistral, quella dell'ospedale), Ollama sul computer o il
servizio Clin con Gemini in UE. L'IT può imporre la scelta con i criteri di Chrome (`extension/criteri.json`).

### Account della struttura e cruscotto

Le copie distribuite di Clin chiedono un account, della propria struttura o personale, in ogni versione (`accesso.json`, `clin_accesso.py`,
`web/accesso.js`): una licenza firmata, verificata sul computer, valida 14 giorni anche senza rete. Con `accesso.json` vuoto,
com'è in questo repository, l'account non è richiesto. Dopo l'accesso la pagina porta subito alle chat, all'app web e, dal sito, all'estensione e all'app sul computer.

`piattaforma/` è il servizio delle strutture: elenchi di persone abilitate, inviti, accesso con email e password, licenze, tipi di documento della struttura, abbonamenti,
permessi voce per voce e misura per misura, avviso a tutti gli account, cruscotto dei conteggi d'uso (mai testi, nomi di file o conversazioni) e tramite verso Gemini in UE.
Per spiegarlo a un ospedale: [Clin in ospedale](https://clin-app.github.io/clin/ospedali.html). Per provarlo con dati inventati: `python3 piattaforma/demo.py`. Messa in
servizio: [deploy/README.md](deploy/README.md#piattaforma-account-cruscotto-gemini-in-ue).

### Installazione in modalità sviluppatore

1. Scaricare l'estensione completa:
   **https://github.com/clin-app/clin/releases/latest/download/clin-estensione.zip**
2. Estrarla in una cartella stabile (il browser la legge da lì).
3. `chrome://extensions` (o `edge://extensions`) › **Modalità sviluppatore** ›
   **Carica estensione non pacchettizzata** › cartella estratta.

Aggiornamento: sostituire il contenuto della cartella con il nuovo zip e premere
⟳ sulla scheda Clin. Dove le estensioni non sono consentite si usa l'app nel
browser: https://clin-app.github.io/clin/app/

### Compilazione dai sorgenti

```bash
python3 web/build.py && python3 extension/build.py           # completa: extension/dist e extension/clin-estensione.zip
python3 web/build.py && python3 extension/build.py --store   # Chrome Web Store: extension/clin-webstore.zip (< 128 MB)
```

Il modello si indica con `CLIN_MODELLO_ONNX=<cartella>`: CLINER (file della release
`modello-cliner-v1`, oppure esportato con `tools/export_gliner2_onnx.py`) o, in
alternativa, GLiNER (`tools/export_gliner_onnx.py`). `python3 tools/prova_cliner.py`
controlla in Chromium che il browser dia gli stessi risultati di Python.

### Pubblicazione di una nuova versione

1. Aumentare `"version"` in `extension/manifest.json`.
2. `python3 tools/pubblica.py`: compila l'app web e la copia in `docs/app/`.
3. `git add -A && git commit && git push`: il sito si aggiorna da solo; il flusso
   `.github/workflows/release.yml` compila l'estensione (completa e per lo Store, con
   CLINER dalla release `modello-cliner-v1`) e crea la release `vX.Y.Z`. Il pulsante
   «Scarica l'estensione» punta sempre all'ultima release.

## Installazione

Requisiti: Python 3.10 o successivo (gli installer del sito lo aggiungono da soli se manca).

```bash
git clone https://github.com/clin-app/clin.git
cd clin
python3 -m pip install -r requirements.txt
```

Facoltativo: OCR per i PDF scansionati e le immagini JPG/PNG. Lo script
scarica una sola volta il modello italiano di Tesseract (circa 2,6 MB,
`tessdata_fast` a un commit fisso) e ne verifica l'impronta SHA-256:

```bash
python3 scripts/fetch_ocr_model.py
```

Il motore Tesseract è già incluso in PyMuPDF, quindi non servono altri
pacchetti. Dopo il download l'OCR funziona senza rete. Senza il modello Clin
funziona come prima e si limita a segnalare le pagine senza testo.

Avvio dell'applicazione:

```bash
python3 clin.py
```

Su macOS è possibile creare **Clin.app** sulla Scrivania, con la propria icona:

```bash
python3 build_app.py
```

L'app usa l'interprete Python installato e i file di questa cartella: se la
cartella viene spostata, il comando va rieseguito.

**Riconoscimento contestuale (consigliato).** Per trovare anche i dati senza
etichetta, Clin usa CLINER, il suo modello per i documenti clinici, eseguito in
locale:

```bash
python3 clin.py ner installa   # ~/.clin/ner (onnxruntime) e ~/.clin/modelli/cliner (circa 800 MB)
python3 clin.py ner stato
```

I file del modello arrivano dalla release `modello-cliner-v1` e si usano solo se
l'impronta SHA-256 coincide. Il modello gira in un ambiente Python separato, come
servizio locale su un socket Unix leggibile solo dall'utente (nessuna porta di rete):
si avvia da solo quando serve e si chiude dopo 30 minuti di inattività. Le
installazioni precedenti alla 2.4 avevano GLiNER (`urchade/gliner_multi_pii-v1`,
con PyTorch): il servizio lo usa finché CLINER non è installato, e `ner installa`
le aggiorna.

**CLINER.** `addestramento/` contiene gli strumenti con cui il modello
GLiNER2 per i dati personali viene addestrato su corpora clinici pubblici con
licenza libera (MEDDOCAN, SPARCLING-DE, PARHAF) e misurato su documenti mai
visti (MultiGraSCCo, 10 lingue): `corpora.py` (conversione e divisione),
`addestra.py`, `valuta.py` (modelli da soli e Clin intero, regole + modello).
Il modello che ne esce si chiama CLINER; `tools/export_gliner2_onnx.py` lo esporta
in ONNX (649 MB) per il computer e per il browser. Se la cartella
`~/.clin/modelli/cliner` (o quella indicata da `CLIN_MODELLO_NER`) contiene
`model.onnx`, il servizio locale usa CLINER, e da lui prende strutture sanitarie,
numeri di cartella, codici, telefoni ed email oltre a nomi e indirizzi. I file di CLINER sono nella release `modello-cliner-v1`:
l'estensione completa li include, quella per il Chrome Web Store li scarica una
sola volta con verifica dell'impronta SHA-256.

In alternativa Clin usa un modello linguistico con [Ollama](https://ollama.com)
(`ollama pull gemma4:e4b`; anche `qwen3:4b`, `gemma4:12b`, `qwen2.5:7b`), più
lento. Il server deve essere locale (`127.0.0.1`): un indirizzo remoto viene
rifiutato. L'impostazione `motore` sceglie tra `auto` (CLINER se installato,
altrimenti Ollama), `gliner` (il modello locale) e `ollama`. Senza nessuno dei due Clin funziona
con le sole regole. Variabili: `CLIN_LLM=0` per disattivare il riconoscimento
contestuale, `CLIN_LLM_MODEL` per scegliere il modello Ollama.

---

## Uso con l'intelligenza artificiale

### Claude Desktop

```bash
python3 clin.py collega claude-desktop
```

Il comando aggiunge Clin ai server MCP di Claude Desktop e salva una copia della
configurazione precedente (`claude_desktop_config.json.bak`). Dopo il riavvio di
Claude Desktop è sufficiente indicare il file:

> Riassumi la lettera di dimissione in ~/Documenti/Referti/dimissione_0412.pdf

Claude chiama lo strumento `anonimizza_documento`; Clin apre il file in locale e
restituisce soltanto il testo con i segnaposto.

Nella chat di Claude Desktop non esiste il comando `/clin` (è della scheda
Code) né la guardia: Claude usa lo strumento MCP quando gli si indica un file.

### Claude Code

```bash
python3 clin.py installa
```

Registra il server MCP per l'utente, installa la skill `/clin` e la guardia
dormiente (vedi sotto). Per un singolo documento, anche senza Claude:

```bash
python3 clin.py testo referto.pdf
```

### ChatGPT, Gemini e altre chat nel browser

Queste chat non possono avviare programmi in locale, quindi Clin interviene
sugli appunti:

1. selezionare e copiare il testo del documento (Cmd+C);
2. eseguire `python3 clin.py appunti`, oppure dal menu **IA** dell'applicazione
   (Cmd+Shift+A);
3. incollare nella chat: il testo è già pseudonimizzato;
4. per rileggere la risposta con i dati reali, copiarla ed eseguire
   `python3 clin.py ripristina` (Cmd+Shift+R). Il ripristino avviene solo in
   locale e tollera le varianti prodotte dagli LLM (grassetto,
   spazi, parentesi omesse); un segnaposto con indice inesistente resta
   visibile, anziché essere attribuito al paziente sbagliato.

Per una scorciatoia di sistema su macOS: app **Comandi Rapidi** → nuovo comando
rapido → azione «Esegui script shell» con `python3 /percorso/clin/clin.py appunti`
→ assegnare una combinazione di tasti nelle impostazioni del comando.

`python3 clin.py dimentica` cancella la tabella dei segnaposto (e le copie di
lettura della guardia, che la usano).

### Cartelle abilitate dal Finder

Sul Mac: tasto destro su una cartella, **«Abilita Clin su questa cartella»**, direttamente nel menu. La cartella è protetta come
con `/clin` e i documenti nuovi si preparano da soli; le copie arrivano in `Clin_anonimizzati/` solo dopo l'ok di una
persona, e gli originali non si toccano. Su una cartella abilitata il menu permette di disabilitarla e di vedere le
cartelle abilitate, con ciò che non è pronto. La voce è un'estensione del Finder (`finder/`): la aggiunge
`python3 clin.py installa`, oppure il comando qui sotto, e il Mac chiede una volta di accenderla con un interruttore.

```bash
python3 clin.py cartelle installa            # voce nel Finder (rimuovi per toglierla)
python3 clin.py cartelle                     # cartelle abilitate e stato
python3 clin.py cartelle disabilita CARTELLA
```

Su Windows e Linux niente menu né preparazione automatica: `cartelle abilita`, poi `cartelle aggiorna`. Un programma
con accesso al disco ma senza la guardia di Clin può comunque leggere gli originali
([dettagli](https://clin-app.github.io/clin/guida.html#cartelle)).

### Guardia automatica per agenti: Claude Code, Codex, Antigravity

Si installa una volta:

```bash
python3 clin.py installa                  # Claude Code (anche nella scheda Code di Claude Desktop)
python3 clin.py installa --agente tutti   # anche Codex e Antigravity
```

La guardia resta **dormiente**: gli altri progetti non cambiano (unica modifica
globale: i file citati con `@` vengono letti con lo strumento Read, così passano
dalla guardia). Quando serve,
si apre Claude Code nella cartella dei dati (Excel, CSV, PDF, referti) e si scrive:

```text
/clin
```

Clin attiva la protezione su quella cartella (subito, senza riavvio), crea le copie pseudonimizzate in
`Clin_anonimizzati/` e l'agente lavora solo su quelle. Negli Excel e nei CSV
ogni paziente diventa uno pseudonimo (`PAZ-0001`), **lo stesso in tutti i
file e in tutte le sessioni**: i fogli restano collegabili per merge e
statistiche. La tabella pseudonimi resta in `~/.clin/pseudonimi.json` (permessi 600).

**Risultati con i dati reali.** Al termine di ogni risposta dell'agente, i file
che ha prodotto con segnaposto o pseudonimi (CSV, Excel, testo, Markdown,
JSON, HTML) vengono copiati con i dati reali in `Clin_risultati/`, o nella
cartella indicata nelle impostazioni, anche fuori dal progetto. I file hanno
permessi 600; l'agente non può leggere, cercare né elencare quella cartella, e
se uno script stampa un dato reale già noto l'output torna ai segnaposto. Il
ripristino manuale: `/clin ripristina` oppure `python3 clin.py risultati [cartella]`.

**Impostazioni.** Nell'applicazione (menu IA › Agenti IA) oppure da terminale:

```bash
python3 clin.py impostazioni                                  # elenco e valori
python3 clin.py impostazioni cartella_risultati ~/Ricerca/Risultati_TAVI
python3 clin.py impostazioni ripristino_automatico no
```

| Impostazione | Predefinito | Effetto |
|---|---|---|
| `ripristino_automatico` | si | Risultati ricondotti ai dati reali a fine risposta |
| `cartella_risultati` | `Clin_risultati` | Nome dentro la cartella protetta o percorso assoluto |
| `blocca_messaggi` | si | Messaggi con dati personali fermati prima dell'invio |
| `ripulisci_output` | si | Output dei comandi ripulito (Claude Code) |
| `modello_locale` | si | Modello locale per i nomi senza etichetta |
| `motore` | `auto` | `auto` (CLINER se installato, altrimenti Ollama), `gliner` (il modello locale) o `ollama` |
| `categorie_escluse` | nessuna | Categorie lasciate in chiaro (controllo manuale), es. `"Date, Struttura sanitaria"`; elenco con `clin.py impostazioni categorie` |
| `colonne_dal_contenuto` | si | Colonne di nominativi riconosciute dal contenuto, non solo dall'intestazione |
| `ocr` | si | OCR di scansioni e immagini |

`/clin off` la disattiva. Nella cartella attiva la guardia lavora con gli hook
dell'agente, quindi anche se il modello non segue le istruzioni:

| Cosa fa l'agente | Claude Code | Codex | Antigravity |
|---|---|---|---|
| Legge un documento (Read / view_file) | Legge la copia pseudonimizzata | Nessuno strumento di lettura documentato: le letture via shell sono negate | Legge la copia pseudonimizzata |
| `cat`, `head`, pandas sugli originali | Negato | Negato | Negato |
| Ricerca testuale negli originali | Negata | — | Negata |
| Output dei comandi | Ripulito da Clin | Non modificabile dagli hook | Non modificabile dagli hook |
| Messaggio con CF, telefoni, nominativi | Bloccato prima dell'invio | Bloccato prima dell'invio | Nessun hook disponibile |
| File citati con `@file` | Passano dalla guardia (`CLAUDE_CODE_DISABLE_FILE_MENTIONS=1`) | Non verificato | Non verificato |

Verifiche: su Claude Code 2.1.326 l'intero flusso è stato provato dal vivo
(lettura, comando negato, messaggio bloccato, `/clin`). Per Codex e
Antigravity la guardia segue la documentazione ufficiale degli hook (novembre
2026) ed è provata con payload simulati, non ancora dentro gli agenti. In
Codex l'hook va approvato con `/hooks`, in Antigravity va controllato in
Customizations > Hooks. Nella chat di Claude Desktop e su claude.ai non
esistono hook: lì valgono MCP e modalità appunti.

Nomi dei file: le copie di `/clin` hanno nomi neutri (`FILE-0001`), e la guardia
nega gli elenchi (`ls`, `find`, `tree`, Glob) delle cartelle con documenti originali,
perché `ROSSI_MARIO.pdf` mostrerebbe il nome: l'agente elenca `Clin_anonimizzati/`.
Gli strumenti MCP di terze parti che leggono file non passano dalla guardia.

### Altri client MCP

Qualunque client che supporti server MCP locali (stdio) può usare:

```json
{
  "mcpServers": {
    "clin": { "command": "python3", "args": ["/percorso/clin/clin.py", "mcp"] }
  }
}
```

| Strumento | Funzione |
|---|---|
| `anonimizza_documento` | Restituisce il testo pseudonimizzato di un PDF, DOCX, XLSX, CSV o TXT |
| `crea_copie_anonime` | Crea copie pseudonimizzate di un file o di una cartella; restituisce solo conteggi e percorso |

Per impostazione predefinita il server legge solo file nella cartella home. Per
limitarlo ulteriormente: variabile d'ambiente `CLIN_CARTELLE`
(più cartelle separate da `:`).

---

## Agenti su server (sorveglianza, audit, ricerca)

Per un agente che lavora da solo su dati ospedalieri, con la Messages API o con i Claude Managed Agents,
Clin gira come servizio nella rete dell'ospedale (`clin servizio`, immagine Docker in `deploy/`):

- lo stesso paziente ha lo stesso codice (`PAZ-0001`) in referti, export CSV/Excel, messaggi HL7 v2 e risorse FHIR;
- lo schema delle colonne (`clin-colonne.json`) dichiara una volta il ruolo di ogni colonna degli export,
  con `"*": "elimina"` per far uscire solo cio' che serve;
- due chiavi d'accesso: l'agente pseudonimizza e verifica, solo il servizio delle notifiche riconduce ai dati reali;
- ogni uscita verso l'agente viene riletta e bloccata se contiene un dato originale noto; la memoria
  dell'agente accetta solo regole senza dati di pazienti;
- tabelle cifrate (`CLIN_CHIAVE`), registro delle operazioni senza dati personali, `clin verifica` sulle copie.

Guida completa, API ed esempi di strumenti per il worker: [deploy/README.md](deploy/README.md).

## Su misura per un ospedale

Dalla sezione «Ospedale» dell'app (o con `clin ospedale`) Clin impara l'elenco del personale, i campi dei moduli e, riallenando
gli ultimi strati di CLINER, il modo di scrivere di quell'ospedale. Tutto resta sul computer; il miglioramento si misura su
cartelle mai usate per imparare, e un file cifrato porta il profilo sulle altre postazioni. Su un ospedale
inventato, 40 cartelle mai viste: dati coperti dall'88,1% al 99%, cartelle senza nemmeno un dato sfuggito da 1 a 35, parole coperte per sbaglio da 55 a 7
(`addestramento/prova_ospedale.py`).
Passi, controlli e limiti: [guida tecnica](https://clin-app.github.io/clin/guida.html#ospedale).

## L'ok di una persona

Niente di ciò che passa da Clin arriva a un'IA prima che una persona abbia visto il contenuto e detto «Ok, può andare all'IA»:
app nel browser, estensione, app desktop, agenti, riga di comando e servizio HTTP. Le copie aspettano in una cartella che gli
agenti non possono leggere; l'ok vale solo per il contenuto mostrato. Da terminale: `clin approva` (pagina locale) oppure
`clin approva --terminale`. Clin segnala anche gli indizi indiretti (ruoli pubblici, eventi, casi rari), da guardare a mano.
Dettagli: [guida tecnica](https://clin-app.github.io/clin/guida.html#approvazione).

## Modelli per il DPO

In `docs/modelli/`, da completare: valutazione d'impatto, informativa ai pazienti, comunicazione al Garante (art. 8 L. 132/2025).
Si rigenerano con `python3 tools/modelli.py`. [Quando servono](https://clin-app.github.io/clin/guida.html#modelli).

## Cosa viene riconosciuto

Non c'è una scala di sensibilità: per impostazione predefinita Clin rimuove
**tutti** i dati personali. Per un uso preciso (per esempio uno studio che deve
conservare le date degli esami) le singole categorie si possono lasciare in
chiaro a mano: menu **Aiuto › Cosa rimuovere** nell'applicazione, oppure

```bash
python3 clin.py impostazioni categorie                                  # stato di ogni categoria
python3 clin.py impostazioni categorie_escluse "Date, Struttura sanitaria"
python3 clin.py impostazioni categorie_escluse ""                       # di nuovo tutto
```

L'impostazione vale per l'applicazione, per `/clin` negli agenti e per il server MCP.

| Dati | Esempi |
|---|---|
| Persone, in qualsiasi lingua | Paziente, familiari («riferisce la figlia Giulia»), medici, operatori, firmatari, nomi citati nel testo libero |
| Identificativi ufficiali | Codice fiscale (anche omocodico, con carattere di controllo), tessera sanitaria TEAM, STP/ENI |
| Documenti | Carta d'identità (anche CIE `CA12345AB`), patente, passaporto, permesso di soggiorno |
| Identificativi clinici | Nosologico, nosografico, n° ricovero, episodio, verbale PS, pratica, impegnativa, NRE, referto, protocollo, cartella |
| Recapiti | Telefoni in ogni formato (`3471234567`, `333.123.4567`, `06 2345 6789`, `+39 …`), email e PEC |
| Indirizzi | Con o senza etichetta, anche «Via dei Mille 5», «Via XX Settembre 14/B», «00185 Roma (RM)», «residente a …» |
| Firme digitali | «Firmato digitalmente da …», «… ai sensi del D.Lgs. 82/2005 da: …», `CN=`, `SERIALNUMBER=TINIT-…` |
| Date ed età | Tutte le date (nascita, ricovero, esame, firma), età |
| Altro | IBAN (mod-97), partita IVA e carte (checksum), strutture sanitarie |
| Immagini nei PDF | Loghi, timbri, firme scansionate, codici a barre e QR, foto: rimossi senza cancellare il testo sovrapposto. Le pagine scansionate passano dall'OCR |
| Dati nascosti | Metadati e XMP, allegati, commenti, campi modulo, segnalibri, JavaScript, testo invisibile o fuori pagina |
| Nomi dei file prodotti | «ROSSI_MARIO_referto_12-03-2024» diventa «ANON_referto_ANON»; anche in minuscolo («dimissione_ferrari» → «dimissione_ANON») |

Restano leggibili termini clinici, eponimi («manovra di Giordano», «morbo di
Parkinson»), farmaci, posologie, durate («storia di 10 anni di diabete»),
valori di laboratorio, codici ICD/DRG, schemi terapeutici («FOLFOX-4») e microrganismi
(«Chlamydophila pneumoniae», «K. pneumoniae»). Sono coperti anche i nomi nel genitivo inglese
(«Jonathan's»), chi firma in chiusura dopo i saluti e, nelle scansioni, i nomi storpiati da una firma
a mano o da un timbro, quando somigliano a un nome già presente nel documento.

**Firme e timbri.** Vengono tolti come i loghi: immagini incorporate, firme disegnate e annotazioni a
inchiostro nei PDF, inchiostro di firme e timbri nelle scansioni e nelle foto (vicino a «Firma», «Il medico»,
«Dott.» o a inchiostro colorato), senza toccare testo, grafici e tracciati.

**Lingue.** Oltre all'italiano, Clin riconosce documenti in 40 lingue europee
(alfabeto latino, cirillico e greco): etichette di paziente e nascita, mesi e date
per esteso in tutti i formati nazionali (anche con l'anno davanti), titoli dei
medici, identificativi nazionali (NHS number, numéro de sécurité sociale,
Versichertennummer, DNI/NIE, número de utente, BSN, PESEL, CNP…), codici clinici
e di cartella, telefoni, indirizzi e strutture sanitarie. I nomi senza etichetta
(anche scritti tutti in minuscolo o tutti in maiuscolo) li trova il modello locale
CLINER, multilingue; le parole di parentela straniere servono solo a classificare un
familiare già trovato, così in tedesco i sostantivi comuni non generano falsi
positivi. Benchmark multilingue (`tests/benchmark/run_multi.py`, 160 referti), misurato con il
modello precedente GLiNER: 2080/2080 dati rimossi e 480/480 termini clinici intatti (1600/2080
con le sole regole, zero falsi positivi); Pan-European PII Benchmark (2000
referti in 40 lingue): 99,7% con GLiNER, 90% con le sole regole.

**Riconoscimento contestuale.** Le regole coprono i dati con forma
riconoscibile ed etichette. I nomi senza alcun contesto («Elira Shehu, 45enne,
giunge…») li trova il modello locale; ogni sua proposta viene verificata: deve
comparire nel testo, non contenere cifre, non essere un eponimo o un termine
clinico. Nell'applicazione l'anteprima resta immediata e si aggiorna quando il
modello ha finito di leggere il documento.

**Propagazione dei nominativi.** Ogni nome trovato (dopo un'etichetta, dal
contesto o dal modello) viene cercato in tutto il documento, anche nel testo
libero («Rossi riferisce…») e in ordine inverso («Mario Rossi»). Le parole
singole si cercano solo con l'iniziale maiuscola: «Neri» sì, «capelli neri» no.

**Fogli di calcolo e database.** Excel (.xlsx, .xlsm), CSV e TSV vengono
trattati colonna per colonna; la copia conserva fogli, colonne, formule e
formattazione.

| Colonna (dall'intestazione) | Trattamento |
|---|---|
| Nominativo: Cognome, Nome, Paziente, Assistito… | Pseudonimo `PAZ-0001`; «Rossi \| Mario» in due colonne, «ROSSI MARIO» e «Mario Rossi» ricevono lo stesso codice |
| Codice fiscale, tessera sanitaria, passaporto | Pseudonimo `ID-0001` |
| Nosologico, cartella, ID paziente, ricetta/NRE, impegnativa, campione, accession, ricovero, letto | Pseudonimo `IDC-0001` |
| Medico, refertante, firma, MMG | Pseudonimo `MED-0001` |
| Infermiere, operatore, compilatore | Pseudonimo `OPE-0001` |
| Familiare, caregiver, tutore, contatto di emergenza | Pseudonimo `PER-0001` |
| Documento, carta d'identità, patente | Pseudonimo `DOC-0001` |
| Ospedale, struttura, presidio, ASL, centro | Pseudonimo `STR-0001` |
| Colonna di nomi con intestazione qualsiasi («Coordinatore») | Riconosciuta dal contenuto con il modello locale: pseudonimo `PER-0001` |
| Data e luogo di nascita, telefono, email, indirizzo, comune di residenza | Oscurati |
| Età | Conservata; dai 90 anni in su diventa «90+» |
| Note e testo libero | Analizzati come un referto: familiari, medici, recapiti e date diventano segnaposto ripristinabili ([PERSONA_1], [CONTATTO_1]); il paziente della riga mantiene il suo PAZ |
| Variabili cliniche: valori, classi, punteggi, codici ICD, esiti | Invariate |

Gli pseudonimi sono gli stessi in tutti i file di un lotto e, con
`clin.py copie` o `/clin`, anche tra sessioni diverse: registro, follow-up ed
esami restano collegabili. La corrispondenza resta in `~/.clin/pseudonimi.json`
(permessi 600); `python3 clin.py originale PAZ-0147` mostra il valore
originale, solo in locale. Le date vengono rimosse: gli intervalli (giorni di
degenza, tempo al follow-up) vanno calcolati in una colonna numerica prima
della pseudonimizzazione. I file .xls e .ods vanno salvati in .xlsx.

**Validazione e confini di parola.** I codici senza etichetta (CF omocodico,
partita IVA, carte, IBAN) vengono oscurati solo se il carattere di controllo è
corretto; ogni corrispondenza viene estesa alla parola intera, così nessun
frammento di un valore resta leggibile.

**Falsi positivi evitati.** Valori di laboratorio, parametri, posologie,
durate, codici ICD, eponimi e schemi terapeutici restano leggibili.

**Anteprima.** Scorrendo oltre la fine della pagina si passa alla successiva
(e risalendo alla precedente), senza usare i pulsanti in alto.

---

## Sicurezza

| Misura | Dettaglio |
|---|---|
| Elaborazione locale | Nessuna connessione verso l'esterno per pseudonimizzare; testo approvato all'IA scelta solo dalla barra laterale, account, licenza e conteggi d'uso verso il servizio della struttura; il modello facoltativo gira in Ollama su `127.0.0.1` (un indirizzo remoto viene rifiutato) |
| Guardia per agenti | Hook locali: le letture degli originali vengono deviate sulla copia pseudonimizzata o negate; se Clin non riesce a pseudonimizzare, la lettura è negata |
| Oscuramento irreversibile | Nei PDF il testo viene rimosso dal file, non solo coperto |
| Testo nascosto | Rimossi strati invisibili (OCR), testo fuori dall'area visibile della pagina, campi modulo |
| Metadati | Rimossi autore, titolo, XMP, allegati, JavaScript, segnalibri, link, miniature |
| Excel | Rimosse note di cella, intestazioni di stampa e proprietà del documento |
| Nome del file | `ROSSI_MARIO_referto.pdf` diventa `ANON_referto_ANONIMIZZATO.pdf` |
| Verifica finale | Il PDF prodotto viene rianalizzato; i residui sospetti vengono segnalati |
| Server MCP | Solo formati ammessi, limite di 50 MB, cartelle autorizzate; la tabella dei segnaposto non viene mai restituita all'IA |
| File locali | `~/.clin/segnaposto.json` (segnaposto), `~/.clin/pseudonimi.json` (pseudonimi dei fogli), `~/.clin/letture/` (copie pseudonimizzate lette dalla guardia), `~/.clin/impostazioni.json`: cartella e file leggibili solo dall'utente (permessi 700/600) |
| Risultati | I file ricondotti ai dati reali hanno permessi 600 e la loro cartella è negata all'agente |

### Limiti

- Le pagine **scansionate** e le immagini JPG/PNG vengono lette con l'OCR: nella
  versione desktop solo se il modello è installato (`scripts/fetch_ocr_model.py`),
  altrimenti Clin le segnala ma non le legge; sul telefono l'OCR è sempre
  incluso. Una pagina letta con l'OCR viene salvata come immagine con i dati
  già coperti sui pixel: nell'output non restano né l'immagine originale né un
  livello di testo, ma il testo non è più selezionabile. L'opzione di
  rimozione delle immagini non si applica a queste pagine, perché lì
  l'immagine è il contenuto.
- L'OCR può sbagliare. Un nome scritto a mano, sbiadito o letto male non viene
  riconosciuto e resta visibile; per prudenza ogni sequenza che somiglia a un
  codice viene comunque coperta. Le pagine lette con l'OCR vanno controllate a
  vista, e Clin lo ricorda con un avviso. Per ora l'applicazione desktop non
  apre direttamente le immagini: si usano il comando, il server
  MCP, `anonymize_engine.process_batch_files` o l'app per telefono.
- Senza modello locale (CLINER o Ollama) un nome privo di etichetta e di contesto («Elira Shehu,
  45enne…») può sfuggire; per questi casi c'è la lista «Rimuovi sempre».
- Nei fogli di calcolo il modello locale legge tutte le celle di testo (a
  gruppi, per velocità): un nome scritto dentro una frase viene trovato anche
  senza una colonna di nomi, e una volta trovato viene tolto da tutto il
  foglio. Su fogli con migliaia di note servono alcune decine di secondi.
- I codici a barre disegnati come grafica vettoriale (non come immagine) nei
  PDF non vengono riconosciuti; quelli in forma di immagine vengono rimossi.
- I documenti reali vanno comunque controllati nell'anteprima o nelle copie
  prodotte.
- Nella modalità appunti, il testo incollato **prima** di passare da Clin è già
  stato inviato.
- Clin riduce il rischio, non sostituisce la verifica dell'operatore né le
  valutazioni previste dal GDPR per il trattamento di dati sanitari.

---

## Confronto con rizzo-pii

[rizzo-pii](https://github.com/Rizzo-AI-Academy/rizzo-pii) è uno strumento
locale generalista, nato per testi legali, basato su un modello neurale
(mmBERT, circa 1,2 GB) affiancato da regole. Clin ne ha ripreso le validazioni
con carattere di controllo, il principio dei confini di parola, il controllo dei
residui nel PDF prodotto e il ripristino tollerante delle risposte. Le
differenze principali:

| | Clin | rizzo-pii |
|---|---|---|
| Entità sanitarie (tessera TEAM, STP/ENI, nosologico, medici, personale, strutture) | Sì | No |
| Propagazione dei nominativi nel testo libero | Sì | Solo nel PDF |
| Collegamento diretto alle IA (MCP, skill Claude Code, appunti) | Sì | No (copia e incolla manuale) |
| DOCX, XLSX, CSV con pseudonimi per colonna | Sì | No |
| Testo nascosto e fuori pagina nei PDF | Rimosso | Non gestito |
| Nomi senza etichetta nel testo libero | Sì (CLINER o Ollama in locale, facoltativo) | Sì (mmBERT) |
| OCR di pagine scansionate e immagini | Sì: Tesseract integrato in PyMuPDF nella versione desktop (facoltativo, ~2,6 MB), Tesseract.js sul telefono | Sì, PaddleOCR su ONNX Runtime con analisi del layout e delle tabelle |
| Funzionamento sul telefono, offline | Sì (app web) | No |
| Dimensione | Pochi MB | Circa 1,2 GB |

Il confronto si basa sulla lettura del codice di rizzo-pii (commit `2f3fc39`,
novembre 2026); i valori di accuratezza dichiarati da rizzo-pii non sono stati
verificati.

Per l'OCR sono state valutate due strade. La pipeline di rizzo-pii
(PaddleOCR su ONNX Runtime) richiede onnxruntime, OpenCV, pyclipper e PyYAML,
cioè oltre 100 MB di pacchetti, più modelli da 40-160 MB. In cambio ricostruisce
il layout e le tabelle. Tesseract è già compilato dentro PyMuPDF e richiede
solo un file di lingua da 2,6 MB. Legge bene la stampa (circa 0,2 s a pagina
a 300 dpi), peggio le foto storte e la grafia. Clin usa Tesseract: deve solo
trovare le parole e i loro riquadri, non ricostruire il documento.

## Struttura

| File | Contenuto |
|---|---|
| `clin.py` | Comando unico: applicazione, `testo`, `appunti`, `ripristina`, `copie`, `risultati`, `originale`, `impostazioni`, `ospedale`, `installa`/`disinstalla`, `attiva`/`disattiva`, `proteggi`, `mcp`, `collega` |
| `clin_guard.py` | Guardia (hook) per Claude Code, Codex e Antigravity |
| `clin_results.py` | Risultati dell'agente ricondotti ai dati reali |
| `clin_settings.py` | Impostazioni per l'uso con gli agenti |
| `clin_gui.py` | Applicazione grafica (PySide6) |
| `anonymize_engine.py` | Motore di riconoscimento e redazione PDF |
| `clin_llm.py` | Riconoscimento contestuale con modello locale (CLINER o Ollama), solo localhost |
| `clin_ner.py` | Servizio del modello CLINER (socket Unix, ambiente separato in `~/.clin/ner`) |
| `clin_ospedale.py` | Profilo di un ospedale: personale, sedi, campi dei moduli, cartelle di esempio, file cifrato, numeri per il cruscotto |
| `clin_modelli.py` | Tipi di documento della struttura: impara da 2 o 3 esempi segnati dove stanno i dati (impronte ed etichette, mai valori) e li copre nei documenti con la stessa impaginazione |
| `clin_adatta.py` | Adattamento di CLINER in locale (ambiente separato in `~/.clin/adatta`) |
| `gui_ospedale.py` | Sezione «Ospedale» dell'app desktop |
| `clin_anonimato.py` | Verifica dei tre criteri delle Linee guida EDPB 02/2026 su una tabella e generalizzazione |
| `tabular_engine.py` | Motore per CSV, TSV ed Excel |
| `clin_text.py` | Testo con segnaposto per le IA (PDF, DOCX, XLSX, CSV, TXT) |
| `clin_mcp.py` | Server MCP senza dipendenze esterne |
| `clin_ocr.py` | OCR locale facoltativo e redazione sui pixel delle scansioni |
| `clin_lingue.py` | Regole e vocabolari per 40 lingue europee |
| `scripts/fetch_ocr_model.py` | Download del modello OCR con verifica SHA-256 |
| `anonymize_pdf.py` | Riga di comando per la pseudonimizzazione di PDF in lotto |
| `integrations/claude-code/` | Skill `/clin` (usata anche per Codex e Antigravity) |
| `build_app.py` | Creazione di Clin.app per macOS |
| `web/` | App web per browser e telefono (Pyodide, Tesseract.js, pdf.js) e script di build |
| `extension/` | Estensione per Chrome ed Edge (Pyodide, pdf.js, Tesseract.js, CLINER ONNX) |
| `clin_accesso.py`, `accesso.json` | Account e licenza in ogni versione |
| `clin_impara.py` | Impara dalle correzioni fatte a mano, sul computer dell'ospedale |
| `piattaforma/` | Account, licenze (`licenze.py`), MongoDB (`deposito.py`), email (`posta.py`), cruscotto d'uso (`server.py`, `archivio.py`, `web/`), Gemini in UE (`gemini.py`), dati inventati (`demo.py`) |
| `docs/` | Sito (GitHub Pages), informativa privacy, script di installazione rapida (`install.sh`, `install.ps1`) |
| `docs/app/` | App web compilata, pubblicata su https://clin-app.github.io/clin/app/ |
| `tools/` | Pubblicazione (`pubblica.py`), esportazione GLiNER e CLINER in ONNX, benchmark e prove dell'estensione |
| `addestramento/` | Addestramento e misura di CLINER su corpora clinici pubblici (dati e modelli in `lavoro/`, non nel repository) |
| `ui_kit.py` | Sistema di design dell'interfaccia |

## Test

```bash
python3 tools/prove.py
```

I test (quelli dell'OCR vengono saltati se il modello OCR non è installato) usano
solo documenti sintetici generati al momento e girano senza modello linguistico
(`CLIN_LLM=0`); nessun dato reale è incluso nel repository.

## Crediti

Carattere tipografico [Albert Sans](https://github.com/usted/Albert-Sans),
licenza SIL Open Font License 1.1 (`assets/OFL-AlbertSans.txt`).

## Licenza

Clin è software libero, distribuito con licenza
[GNU Affero General Public License v3.0](LICENSE) (AGPL-3.0): si può usare,
studiare, modificare e ridistribuire liberamente; chi distribuisce o offre in
rete una versione modificata deve renderne pubblico il codice con la stessa
licenza. La scelta è coerente con PyMuPDF, anch'esso AGPL-3.0.

Clin è fornito senza alcuna garanzia. Riduce il rischio di esporre dati
personali ma non sostituisce la verifica dell'operatore né le valutazioni
previste dal GDPR per il trattamento di dati sanitari.

Chi trova utile Clin può sostenerne lo sviluppo con un
contributo volontario dalla sezione «Sostieni» del sito.
