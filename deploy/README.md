# Clin sui server

Due servizi distinti: il **filtro per gli agenti**, nella rete dell'ospedale (qui sotto), e la **piattaforma** con
account, cruscotto e Gemini in UE ([in fondo](#piattaforma-account-cruscotto-gemini-in-ue)).

## Filtro per agenti

Clin come filtro di un agente che lavora da solo su dati ospedalieri: sorveglianza dell'antibioticoterapia,
audit, registri di ricerca. Vale con il ciclo dell'agente sulla Messages API (anche via Bedrock o Vertex in
regione UE) e con i Claude Managed Agents in ambiente self-hosted.

Principio: **tutto ciò che il modello legge è già passato da Clin**. Uno strumento che restituisce un testo
al modello lo sta inviando al fornitore; per questo Clin sta prima di ogni strumento, e la tabella che
riconduce ai dati reali non esce mai dalla rete dell'ospedale.

```text
RETE OSPEDALIERA                                                        FORNITORE DEL MODELLO
Gestionale ──export──▶ /export_raw (solo container clin, sola lettura)
                           │
                     clin copie --uscita /dati_anon      (job notturno o a evento)
                     clin approva --terminale            (l'ok di una persona)
                           │   tabelle di corrispondenza + registro: volume dati_clin, cifrato
                           ▼
                       /dati_anon ◀── worker dell'agente (solo strumenti personalizzati) ◀──▶ Claude
                           │              │  /verifica  /controlla      (CLIN_TOKEN_AGENTE)
                           │              ▼
                    segnalazioni PAZ-0001 ──▶ servizio notifiche ── /ripristina (CLIN_TOKEN_RIPRISTINO)
                                                        └──▶ team di infettivologia, con nomi e letti veri
```

## Avvio

```bash
python3 -c 'import secrets; print(secrets.token_urlsafe(32))'   # due volte: chiave agente e chiave ripristino
python3 clin.py chiave                                          # chiave di cifratura delle tabelle
```

Nel file `.env` (permessi 600, fuori dal repository): `CLIN_TOKEN_AGENTE`, `CLIN_TOKEN_RIPRISTINO`,
`CLIN_CHIAVE`, `EXPORT_RAW` (cartella degli export), `IMMAGINE_AGENTE`. Poi:

```bash
docker compose -f deploy/docker-compose.yml up -d
docker compose -f deploy/docker-compose.yml exec clin python clin.py copie /export_raw --uscita /dati_anon
docker compose -f deploy/docker-compose.yml exec clin python clin.py approva --terminale
```

Il secondo comando va pianificato (es. ogni mattina alle 6:30, e a ogni nuovo export di microbiologia):
rielabora solo i file nuovi o cambiati. Il terzo lo esegue **una persona**: le copie compaiono in `/dati_anon` solo dopo il suo ok,
e fino ad allora l'agente non le vede. In alternativa la struttura collega un proprio programma a `/attesa` e `/approva`.

Senza Docker: `CLIN_DATI=/percorso/dati CLIN_TOKEN_AGENTE=… CLIN_TOKEN_RIPRISTINO=… python3 clin.py servizio`,
con un utente di sistema dedicato proprietario di `CLIN_DATI`, diverso da quello dell'agente.

## Cosa arriva all'agente

| Dato | Diventa |
|---|---|
| Paziente (nome, cognome, in qualsiasi ordine e documento) | `PAZ-0001`, **lo stesso** in referti, export, HL7 e FHIR |
| Codice fiscale | `ID-0001` |
| Nosologico, cartella, MRN, stanza e letto | `IDC-0001` |
| Medici, operatori, familiari | `MED-0001`, `OPE-0001`, `PER-0001` / `[PERSONA_1]` |
| Date (nascita, ricovero, prelievi, terapie, anche «dal 01/11») | stessa data **400 anni dopo**: intervalli, giorni di terapia ed età esatti |
| Telefoni, indirizzi, email, documenti | eliminati o `[CONTATTO_1]` |
| Farmaci, dosi, vie, germi, MIC, S/I/R, esami, valori, ATC, LOINC, reparto | invariati |

Ripassare una copia da Clin non la cambia: codici, segnaposto e date già spostate restano identici.

## API (servizio HTTP, JSON)

Tutte le richieste con `Authorization: Bearer <chiave>`.

| Percorso | Chiave | Corpo | Risposta |
|---|---|---|---|
| `POST /pseudonimizza` | agente | `{"contenuto": "...", "nome": "terapie.csv", "schema": {...}}` (testo, HL7 v2, FHIR, CSV) | `{"tipo", "contenuto"}` |
| `POST /pseudonimizza` | agente | `{"file_base64": "...", "nome": "referto.pdf"}` (PDF, Word, PowerPoint, Excel, email `.msg`/`.eml`, foto; email, `.doc` e `.rtf` tornano come `.txt`, i TIFF come PDF) | `{"nome", "dati", "avvisi"}` |
| `POST /filtra_immagine` | agente | `{"file_base64": "...", "nome": "schermata.png"}` | `{"png_base64"}`, stesse dimensioni |
| `POST /verifica` | agente | `{"contenuto": "..."}` | `{"residui", "ammesso"}` |
| `POST /controlla` | agente | `{"contenuto": "..."}` | `{"ammesso", "motivi"}` |
| `POST /ripristina` | **ripristino** | `{"contenuto": "..."}` | `{"contenuto"}` con i dati reali |
| `GET /attesa`, `GET /attesa/<id>` | **ripristino** | | elenco delle copie da controllare; `{"nome", "impronta", "file_base64", "testo", "indizi"}` |
| `POST /approva` | **ripristino** | `{"id", "impronta", "ok": true}` | `{"stato"}`: approvato o trattenuto |
| `GET /stato` | entrambe | | stato del servizio |

`/pseudonimizza` e `/filtra_immagine` rispondono `202` con `"stato": "in_attesa"` finché una persona non decide, `403` con
`"trattenuto"` se dice no. La stessa richiesta, ripetuta dopo l'ok, riceve `200` e il contenuto; le consegne approvate si cancellano
dopo 7 giorni. L'ok è legato all'impronta SHA-256 del contenuto mostrato. Chi guarda gli schermi con un agente (computer use) deve
prevedere un'approvazione per ogni schermata nuova.

Ogni uscita verso l'agente viene riletta: se contiene ancora un dato originale noto (nome, codice fiscale,
recapito già visti) la risposta è `422` e il contenuto non viene restituito. Con la chiave dell'agente
`/ripristina` risponde `403`, e il tentativo resta nel registro.

Le stesse operazioni sono funzioni Python in `clin_api.py` (`pseudonimizza`, `pseudonimizza_file`,
`filtra_immagine`, `ripristina`, `controlla`, `residui`) e comandi: `clin pseudonimizza FILE|-`,
`clin immagine IN OUT.png`, `clin verifica CARTELLA`.

## Schema delle colonne degli export

Per gli export ripetuti il ruolo di ogni colonna si dichiara una volta, in `clin-colonne.json` nella
cartella degli export (o passato come `schema` all'API), invece di farlo dedurre dall'intestazione:

```json
{
  "terapie_*.csv": {
    "cognome": "paziente", "nome": "paziente", "codice fiscale": "id", "nosologico": "id_clinico",
    "data_nascita": "data_nascita", "reparto": "clinico", "letto": "id_clinico",
    "farmaco": "clinico", "dose": "clinico", "via": "clinico", "data_inizio": "data",
    "note": "testo", "*": "elimina"
  }
}
```

Ruoli: `paziente`, `id`, `id_clinico`, `medico`, `operatore`, `persona`, `data_nascita`, `data`, `contatto`,
`clinico` (non toccare), `testo` (analizzato cella per cella), `elimina` (il contenuto non esce).
`"*": "elimina"` fa uscire solo le colonne elencate: minimizzazione per costruzione. Un ruolo scritto male
blocca il file invece di lasciarlo passare.

## HL7 v2 e FHIR

Trattati campo per campo con regole fisse (`clin_sanitario.py`): PID, NK1, PV1, ORC, OBR, OBX, RXE, RXA,
SPM, NTE...; risorse Patient, Practitioner, RelatedPerson e riferimenti tra risorse. Dei segmenti anagrafici
restano solo i campi necessari; i campi di testo libero (NTE, OBX testuali, narrativa FHIR, note) passano dal
motore dei testi; i segmenti sconosciuti (anche Z) vengono analizzati per intero; gli allegati base64 dentro
FHIR vengono tolti. Le date in qualsiasi campo, anche dentro le componenti (inizio terapia in RXE-1), sono
spostate.

## Con i Claude Managed Agents (ambiente self-hosted)

- **Clin non va collegato come server MCP dell'agente**: nei Managed Agents i server MCP sono URL chiamati
  dall'infrastruttura del fornitore, e la tabella di corrispondenza deve restare in locale.
- **Gli strumenti del worker sono personalizzati e pochi** (vedi `esempio_strumenti.py`): leggere le copie in
  `/dati_anon` dopo `/verifica`, registrare una segnalazione, salvare una regola. Niente bash, niente
  lettura libera di file, niente web_search o web_fetch.
- **Memoria condivisa**: ogni regola appresa passa da `/controlla`, che la rifiuta se contiene nomi, codici
  di pazienti (`PAZ-0001`) o altri dati personali. Nella memoria vanno solo regole generali.
- **Il ritorno ai dati reali** lo fa un servizio separato con la chiave di ripristino
  (`esempio_notifiche.py`): l'agente, con la sua chiave, non può farlo.
- **Lo stesso nucleo** (Clin, schema, strumenti) serve anche il ciclo su Messages API: passare da un'architettura
  all'altra cambia solo chi gestisce il ciclo dell'agente.

## Protezioni e limiti

- Tabelle di corrispondenza cifrate con `CLIN_CHIAVE` (Fernet). Senza la chiave Clin si ferma con un errore:
  non riparte mai con una tabella vuota che sovrascriverebbe quella esistente.
- Registro `registro.jsonl` nella cartella dati: ora, operazione, dimensione e impronta dell'ingresso, esito.
  Nessun dato personale.
- `clin verifica` rilegge le copie e conta i dati originali noti ancora presenti, senza mostrarli: utile come
  prova da allegare alla DPIA.
- Lo screenshot filtrato (`/filtra_immagine`) dipende dall'OCR: scritte minuscole o su sfondi complessi possono
  sfuggire. Per il gestionale la via robusta restano gli export (o HL7/FHIR), non lo schermo.
- Il controllo in uscita trova solo i dati già visti da Clin: un nome mai comparso in nessun documento si
  riconosce dalle regole e dal modello locale, non dal confronto.
- I dati pseudonimizzati restano dati personali (GDPR, considerando 26): servono comunque DPIA, base giuridica
  e accordo con il fornitore del modello. Modelli da completare: [guida tecnica](https://clin-app.github.io/clin/guida.html#modelli).

## Su misura per un ospedale

Elenco del personale, sedi, campi dei moduli e CLINER riallenato sulle cartelle dell'ospedale. Si prepara su un computer
interno, dall'app desktop (sezione «Ospedale») o da terminale, e si distribuisce con un file cifrato:

```bash
clin ospedale personale elenco.xlsx
clin ospedale esempi ~/cartelle_tipiche   # controllarne almeno 10 nell'app
clin ospedale prepara                     # PyTorch, circa 1 GB, una volta
clin ospedale adatta
clin ospedale esporta ospedale.clin
```

Sulle altre postazioni `clin ospedale installa ospedale.clin`; negli script la password si passa con la variabile
`CLIN_PROFILO_PASSWORD`. Sul server Docker il profilo si installa nel volume dei dati, con la stessa `CLIN_CHIAVE` del servizio:

```bash
docker compose -f deploy/docker-compose.yml cp ospedale.clin clin:/dati_clin/ospedale.clin
docker compose -f deploy/docker-compose.yml exec clin python clin.py ospedale installa /dati_clin/ospedale.clin
```

L'immagine non contiene CLINER: lì valgono personale, sedi e campi, non il modello adattato. `CLIN_ADATTA_PYTHON` indica un Python
che ha già PyTorch, al posto di quello creato da `prepara`. Il cruscotto riceve solo otto numeri (`POST /v1/profilo`), con il
codice creato alla voce «Ottimizzazione». Dettagli e punti per il DPO:
[guida tecnica](https://clin-app.github.io/clin/guida.html#ospedale).

## Licenza per il filtro

Se la copia di Clin richiede l'account, il filtro usa una licenza per server, creata dall'amministratore nella scheda della
struttura: variabile `CLIN_LICENZA` oppure `python clin.py accedi --licenza CODICE`. Senza, le richieste ricevono 402.

## Piattaforma: account, cruscotto, Gemini in UE

Un solo programma (`piattaforma/server.py`) con un archivio SQLite su disco oppure in MongoDB. Rilascia le licenze, riceve conteggi d'uso
e, se attivata la scrittura, testo già pseudonimizzato: mai i documenti originali. Per vederla con dati inventati:

```bash
python3 piattaforma/demo.py
```

### Che cosa preparare

1. Un accordo sul trattamento dei dati con ogni struttura cliente (art. 28 GDPR) e la DPIA. Solo per la scrittura con
   Gemini: un progetto Google Cloud con Vertex AI attiva e fatturazione, e l'accordo con Google.
2. Una macchina **in UE** con disco persistente, oppure senza disco ma con MongoDB in UE, un dominio e un proxy che gestisca HTTPS (Caddy, nginx, bilanciatore).
   Su Google Cloud la macchina usa un account di servizio con il solo ruolo `roles/aiplatform.user`, senza chiavi su file.
3. I registri di Google Cloud in un contenitore in UE.

### Avvio

```bash
docker build -f piattaforma/Dockerfile -t clin-piattaforma .
docker run -d --name clin --restart unless-stopped -p 127.0.0.1:8080:8080 -v clin_piattaforma:/dati_clin --read-only --tmpfs /tmp \
  -e CLIN_INDIRIZZO=https://clin.esempio.it -e CLIN_PROXY=1 -e GOOGLE_CLOUD_PROJECT=mio-progetto clin-piattaforma
docker exec clin python piattaforma/server.py admin nome@esempio.it "Nome Cognome"
```

L'ultimo comando stampa un collegamento valido 72 ore e una volta sola: da lì l'amministratore sceglie la password. Per
entrare bastano email e password, per tutti i ruoli. Strutture e gestori si creano poi dal cruscotto; le persone si abilitano una per una o con un
elenco («Account», «Abilita un elenco»). Gli inviti partono per email se c'è `CLIN_SMTP`, altrimenti si scaricano e si
consegnano. La piattaforma non incassa pagamenti.

I tipi di documento della struttura (voce «Ottimizzazione», permesso omonimo per i gestori) si salvano con
`POST /v1/modelli/salva` e arrivano ai computer dentro le risposte di `/v1/accesso` e `/v1/licenza`; il cruscotto li elenca
con `/api/modelli` e li ritira con `/api/modelli/togli`. Contengono solo impronte delle righe fisse, etichette e tipi, mai
valori: [guida tecnica](https://clin-app.github.io/clin/guida.html#tipi).

### Su Cloud Run, in UE

Senza macchine da gestire: si spegne quando nessuno lo usa e riparte da solo alla prima richiesta. Serve MongoDB (Atlas, regione UE),
perché Cloud Run non ha un disco, e un progetto Google Cloud con la fatturazione attiva.

```bash
deploy/cloud-run.sh PROGETTO EMAIL_AMMINISTRATORE EMAIL_MITTENTE
```

Lo script chiede nel terminale gli indirizzi di MongoDB e del server di posta, li mette in Secret Manager e mette in servizio
una sola istanza in Belgio. Cloud Run esce da indirizzi che cambiano: in Atlas, «Network Access» deve accettare `0.0.0.0/0`,
quindi utente e password di MongoDB sono l'unica porta. Per indirizzi fissi servono Cloud NAT e un connettore VPC, a pagamento.
L'iscrizione aperta a tutti si accende con `CLIN_LIBERA=1` davanti al comando, quando la posta è collegata.
Rilanciandolo si aggiorna il servizio; con `CLIN_RISCRIVI=clin-mongo` (o `clin-smtp`) davanti chiede di nuovo quel segreto.
Il primo amministratore riceve il collegamento per email; senza posta lo si apre dai registri, entro 72 ore e una volta sola:

```bash
open "$(gcloud logging read 'textPayload:"Primo amministratore"' --project PROGETTO --freshness=3d --limit 1 --format='value(textPayload)' | grep -o 'https://.*')"
```

### Rendere obbligatorio l'account

Le app chiedono l'account solo se `accesso.json` contiene l'indirizzo del servizio e la sua chiave pubblica
(`python piattaforma/server.py chiave`). Un comando li legge dal servizio e li scrive; poi si compila e si pubblica:

```bash
python3 tools/attiva.py https://clin.esempio.it
```

Con `accesso.json` incompleto o illeggibile l'account resta richiesto: un errore non apre Clin a tutti. La chiave privata
sta nell'archivio della piattaforma: chi ha l'archivio può firmare licenze, e se l'archivio va perso quelle in uso scadono
entro 14 giorni e le app vanno ripubblicate con la chiave nuova. Tenerne una copia.

| Variabile | Significato |
|---|---|
| `CLIN_INDIRIZZO` | Indirizzo pubblico, usato negli inviti |
| `CLIN_ARCHIVIO` | File dei dati, predefinito `/dati_clin/piattaforma.db` |
| `CLIN_MONGO` | Indirizzo di MongoDB (da tenere fra i segreti del servizio). Al posto del disco: i dati si caricano all'avvio e ogni modifica viene scritta lì prima di essere confermata. Serve un replica set (Atlas lo è) e **una sola istanza** del servizio: se ne parte una seconda, la prima smette di scrivere |
| `CLIN_SMTP` | `smtps://utente:password@server:465` o `smtp://…:587`: manda inviti e password dimenticate |
| `CLIN_MITTENTE` | Indirizzo da cui partono le email |
| `CLIN_PROXY` | `1` solo se davanti c'è un proxy fidato che scrive `X-Forwarded-For` |
| `GOOGLE_CLOUD_PROJECT` | Attiva la scrittura con Gemini; senza, restano account e cruscotto |
| `CLIN_MODELLO` | `gemini-3.8-flash` (predefinito), `gemini-3.5-flash` o `gemini-3.5-flash-lite` |
| `CLIN_LIBERA` | `1` apre l'iscrizione a chiunque abbia un'email: crea la struttura «Clin gratuito» e ci mette chi si registra da sé (al massimo 250 al giorno). Serve `CLIN_SMTP` |
| `CLIN_ADMIN` | Email del primo amministratore: se non ce n'è ancora uno, all'avvio riceve l'invito (per email, altrimenti stampato nei registri) |
| `PORT` | Porta, predefinita 8080 |

### Vertex AI senza conservazione

- La memoria temporanea dei prompt è accesa in ogni progetto: si spegne una volta, con il ruolo
  `roles/aiplatform.admin`.

  ```bash
  curl -X PATCH -H "Authorization: Bearer $(gcloud auth print-access-token)" -H "Content-Type: application/json" \
    -d '{"name":"projects/mio-progetto/cacheConfig","disableCache":true}' \
    https://us-central1-aiplatform.googleapis.com/v1/projects/mio-progetto/cacheConfig
  ```

  `docker exec clin python piattaforma/server.py verifica` controlla che lo sia (esce con 1 se è accesa).
- Google può conservare prompt per la verifica degli abusi secondo il contratto: chiedere per iscritto l'esclusione al
  referente commerciale prima di trattare dati di pazienti.
- Documentazione: [residenza dei dati](https://docs.cloud.google.com/vertex-ai/generative-ai/docs/learn/data-residency),
  [conservazione zero](https://docs.cloud.google.com/vertex-ai/generative-ai/docs/vertex-ai-zero-data-retention).

### Gestione

- Copia di sicurezza, anche a servizio acceso: `python piattaforma/server.py copia /dati_clin/copia.db`. La copia contiene
  email e conteggi: va cifrata e tenuta in UE.
- Prezzi di Gemini (per i costi nel cruscotto) e durata del legame fra conteggi e persone: sezione «Servizio».
- Misure per ogni gestore: scheda dell'account, «Che cosa può vedere e fare». Si concede una voce intera o una misura alla volta.
- Avviso a tutti gli account, nelle app e a scelta per email: sezione «Servizio». Molte email insieme dipendono dal limite
  giornaliero di chi le spedisce.
- L'uso delle singole persone resta nascosto al gestore finché l'amministratore non scrive, nella scheda della struttura,
  il riferimento all'accordo sindacale o all'autorizzazione (art. 4 L. 300/1970).
- Nei computer dell'ospedale l'indirizzo si può imporre con i criteri di Chrome ed Edge: chiave `piattaforma` dell'estensione.

Ruoli, voci concesse e contenuto dei conteggi: [guida tecnica](https://clin-app.github.io/clin/guida.html#piattaforma).
