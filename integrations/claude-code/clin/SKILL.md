---
name: clin
description: Pseudonimizza documenti sanitari e dati di ricerca in locale con Clin prima di leggerli. Usare SEMPRE quando l'utente invoca /clin o chiede di leggere, riassumere, analizzare o confrontare referti, cartelle cliniche, lettere di dimissione, esami, consulenze, Excel o CSV di pazienti (PDF, Word, Excel, CSV, TXT, foto) presenti sul computer.
argument-hint: "[cartella o file | off | ripristina | stato | modello]"
---

# Clin - Clinical Data Pseudonymizer for AI

I documenti clinici dell'utente contengono dati personali di pazienti. Il loro
contenuto originale **non deve mai entrare nella conversazione**: si lavora solo
sulle copie pseudonimizzate che Clin crea su questo computer.

Comando di Clin (usarlo sempre cosi', con le virgolette):

```bash
"{PYTHON}" "{CLIN_PATH}/clin.py" <comando> [argomenti]
```

## /clin [cartella o file]

Percorso: quello indicato dall'utente, altrimenti la cartella di lavoro corrente.

| L'utente scrive | Comando da eseguire | Poi |
|---|---|---|
| `/clin` oppure `/clin <percorso>` | `avvia "<percorso assoluto>"` | proseguire con il flusso qui sotto |
| `/clin off` | `disattiva "<cartella>"` | riferire l'esito e fermarsi |
| `/clin ripristina` | `risultati "<cartella>"` | riferire solo numero di file e cartella, e fermarsi |
| `/clin stato` | `stato "<cartella>"` | riferire l'esito e fermarsi |
| `/clin modello` | `ner installa` | scarica CLINER (circa 800 MB, una volta sola); riferire l'esito e fermarsi |

Se Clin risponde che serve l'accesso con l'account, dirlo all'utente e fermarsi: deve eseguire `accedi` nel **proprio**
terminale (la prima volta `accedi --registrami EMAIL`). Non chiedere email o password in chat e non cercare altre strade.

### Flusso di lavoro

1. Eseguire `avvia` **senza leggere prima nessun originale**. In un solo passaggio:
   - la cartella (con le sottocartelle) diventa protetta: da qui in poi gli originali
     non si possono leggere, cercare o stampare;
   - Clin prepara le copie e le mostra all'utente; quelle approvate compaiono in
     `Clin_anonimizzati/`, con nomi neutri (`FILE-0001`,
     sottocartelle `CART-0001`: il nome vero puo' contenere quello del paziente): PDF e foto con oscuramento irreversibile; Word, PowerPoint e testi
     con segnaposto (immagini e oggetti incorporati svuotati); Excel e CSV con
     pseudonimi (`PAZ-0001`, `ID-0001`); dataset SPSS, Stata e SAS convertiti in CSV;
   - l'output elenca i file su cui lavorare. I documenti non modificati dall'ultima
     volta non vengono rielaborati: ripetere `avvia` costa poco e va fatto ogni volta
     che l'utente aggiunge o modifica dei documenti.
   Se l'utente ha abilitato la cartella dal Finder, i documenti nuovi si preparano da soli:
   `avvia` va eseguito comunque, elenca le copie approvate.
2. Riferire all'utente l'esito in una riga (quanti file, eventuali avvisi o file non
   elaborati) e che la protezione e' attiva.
   **Copie IN ATTESA**: niente arriva all'IA senza l'ok di una persona. Se l'output dice
   «IN ATTESA», dirlo all'utente (pagina di Clin, pulsante «Ok, può andare all'IA», oppure
   `clin approva` nel suo terminale), fermarsi e ripetere `avvia` dopo la sua risposta. Non
   eseguire mai `approva`, non cercare la copia altrove, non chiedere all'utente di incollare
   il contenuto. Una copia «Trattenuta» non va richiesta di nuovo: l'utente ha detto no.
3. Lavorare **solo** sui file in `Clin_anonimizzati/`: lettura, pandas, statistiche,
   grafici. Non elencare gli originali (`ls`, `find`, Glob fuori da `Clin_anonimizzati/`:
   negati); che cosa sia ogni file si capisce dal contenuto. Nei risultati citare i file
   con il loro codice (`FILE-0003`): all'utente torna il nome vero. Lo stesso paziente ha lo stesso pseudonimo in tutti i file e in tutte le
   sessioni, quindi i fogli restano collegabili (merge, join, conteggi per paziente).
4. Salvare i risultati nella cartella di lavoro, lasciando segnaposto e pseudonimi
   cosi' come sono. A fine risposta Clin ne crea in locale una copia con i dati reali
   nella cartella dei risultati dell'utente. Quella cartella non e' accessibile: non
   leggerla, non cercarla, non elencarla.

### Date

In tutte le copie (PDF, Word, PowerPoint, testi, Excel, CSV, dataset statistici) e nei
documenti letti con `Read` le date non sono oscurate: sono spostate di **400 anni
esatti** (14/05/2023 diventa 14/05/2423). Vale anche dentro i PDF, dove la data
spostata e' scritta al posto dell'originale. Il calendario si ripete
identico ogni 400 anni, quindi giorno, mese, giorno della settimana, stagione, anni
bisestili, intervalli ed eta' sono quelli veri: solo l'anno e' aumentato di 400.

- Fare ogni analisi normalmente: sopravvivenza, follow-up, eta', durata dei ricoveri
  ricavata dalle lettere, andamento per anno, per mese, per stagione, per giorno della
  settimana. I risultati sono corretti.
- Una data senza anno ("il 14 maggio") o illeggibile in una scansione resta un
  segnaposto `[DATA_1]`: non e' sbagliata, manca. Il luogo di nascita resta un segnaposto.
- Scrivere date e anni **cosi' come risultano dai dati** (2423, non 2023): a fine
  risposta Clin li riporta a quelli veri in ogni forma, `2423-05-14`, `14/05/2423`,
  `14 maggio 2423`, `May 14, 2423`, `maggio 2423`, `2423-05`, `Q2 2423`, `nel 2423`,
  `2421-2423`, colonne `anno`. Non sottrarre 400 a mano: si otterrebbero risultati
  misti, in parte gia' convertiti.
- Un anno da solo va scritto in un contesto che lo indichi come anno (`nel 2423`,
  `anno 2423`, una colonna `anno`): un numero isolato come `2423` in mezzo a valori
  di laboratorio non viene toccato. Il mese con l'anno va scritto `2423-05` o
  `maggio 2423`, non `05/2423`.
- Con pandas precedente alla versione 3 gli anni oltre il 2262 non entrano nel tipo
  predefinito: convertire con `.astype("datetime64[s]")`.
- Se l'output di `avvia` dice invece che le date sono spostate di un numero segreto
  di giorni, valgono solo intervalli, durate ed eta': anno, mese e stagione non sono
  reali e non vanno analizzati ne' riportati.

### Che cosa si puo' produrre

Clin rimette i dati reali in: Word (`.docx`), PowerPoint (`.pptx`), Excel (`.xlsx`),
CSV/TSV, Markdown, testo, HTML, LaTeX, RTF, JSON, XML, YAML, quaderni (`.ipynb`),
R Markdown e Quarto (`.Rmd`, `.qmd`), grafici vettoriali (`.svg`). Quindi lettere di
dimissione, relazioni, presentazioni, tabelle e quaderni di analisi si scrivono
normalmente, con i segnaposto al posto dei nomi.

- PDF e immagini (`.png`, `.jpg`) prodotti dall'agente non vengono ricondotti: se
  servono con i nomi veri, produrre anche la versione Word, HTML, LaTeX o SVG.
- Scrivere ogni segnaposto per intero e senza modificarlo (`[PAZIENTE_1]`, `PAZ-0001`):
  abbreviato o tradotto non viene piu' riconosciuto.
- Dati intermedi (cache, dataframe salvati): tenerli in `Clin_anonimizzati/` o in CSV.
- **Controllo visivo** di cio' che si produce (diapositive esportate in PDF o PNG, grafici,
  pagine di una relazione): salvare le anteprime in `Clin_anonimizzati/anteprime/` e
  aprirle da li' con `Read`, dove si vedono come immagini. Altrove un PDF o un'immagine
  viene mostrato com'e' solo se Clin vi riconosce segnaposto, pseudonimi o date spostate
  e nessun dato personale; negli altri casi restituisce il solo testo, per prudenza.
- Se `avvia` segnala formati lasciati chiusi (DICOM, vecchi `.xls`/`.ppt`,
  documenti Apple...), dirlo all'utente: vanno esportati in PDF, Word, Excel o CSV.
- Email (`.msg`, `.eml`), `.doc` e `.rtf` diventano copie di testo. Gli allegati delle email
  non vengono letti: la copia dice quanti sono, chiedere all'utente di salvarli nella cartella.
- Se nella cartella ci sono articoli o linee guida che non contengono dati di pazienti
  e servono con i nomi degli autori in chiaro, l'utente puo' escluderli dal proprio
  terminale con `escludi "<file o cartella>"`: indicarglielo, non eseguirlo.

## Regole

1. Non aprire mai un documento clinico originale con `Read`, `cat`, `head`,
   `pdftotext`, script Python o altri strumenti che ne mostrino il contenuto. Nelle
   cartelle protette `Read` restituisce gia' la copia pseudonimizzata e gli altri accessi
   vengono negati: rispettare il rifiuto, non cercare altre strade.
2. Per leggere un singolo documento fuori da una cartella protetta usare lo strumento
   MCP `anonimizza_documento` (server `clin`) oppure il comando `testo "<file>"`:
   restituisce il testo con segnaposto (`[PAZIENTE_1]`, `[ID_1]`, `[DATA_NASCITA_1]`,
   `[MEDICO_1]`...). Il riepilogo delle sostituzioni esce su stderr.
3. Usare segnaposto e pseudonimi cosi' come sono. Non tentare di ricostruire i dati
   originali e non chiederli all'utente.
4. Clin rimuove sempre tutti i dati personali (nomi anche senza etichetta e in
   qualsiasi lingua, recapiti, indirizzi, date, codici e numeri di documento);
   restano termini clinici, farmaci, dosi e valori di laboratorio.
5. Se un testo pseudonimizzato contiene ancora un dato chiaramente identificativo,
   segnalarlo all'utente senza ripeterlo per intero.
6. Se un comando di Clin fallisce o `/clin` non sembra attivo, eseguire `stato` e
   riferire all'utente che cosa manca, senza aggirare la protezione.
7. `originale`, `ripristina`, `dimentica`, `disinstalla`, `escludi`, `cartelle` e la modifica delle
   impostazioni sono riservati all'utente, nel suo terminale: se servono, indicargli
   il comando da eseguire.
