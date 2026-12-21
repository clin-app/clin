# Shifter per iPhone

Guscio nativo minimo per l'app web di `docs/consegne/`. Scopo unico: registrare il passaggio di consegne anche
a iPhone bloccato, cosa che Safari non permette alle app web. Trascrizione e note restano quelle dell'app web,
sul dispositivo; l'app non apre connessioni proprie (resta solo lo scaricamento dei modelli già previsto dalla pagina).

## Com'è fatto

| File | Che cosa fa |
|---|---|
| `Sorgenti/Registratore.swift` | Registra con `AVAudioRecorder` (WAV, 16 kHz, mono) e background mode «audio»; pausa, ripresa, interruzioni (telefonate); ripara il file se l'app viene chiusa a metà |
| `Sorgenti/Pagina.swift` | `WKWebView` che serve `docs/consegne/` dal bundle con lo schema `shifter://`; consegna la registrazione alla pagina per la stessa via di «Usa una registrazione» |
| `Sorgenti/Onda.swift` | L'onda in caratteri della schermata di ascolto: segue la voce (stessa formula dell'app web) |
| `Sorgenti/ShifterApp.swift` | Schermate native: ascolto, registrazione da recuperare |

L'app web non è copiata: `project.yml` la include così com'è. Il pulsante «Registra» della pagina avvia la
registrazione nativa; a «Fine» il file passa alla pagina, che trascrive e scrive le note.

## L'audio non si perde

- Finché le note non sono sullo schermo, la registrazione resta «da elaborare»: alla riapertura l'app chiede se
  preparare le note o scartarla. Vale anche se l'app o l'iPhone si spengono a metà.
- A note pronte l'audio è quello che l'app web conserva insieme alle consegne: «Registrazione audio» in fondo alle
  note. Il file nativo, ormai un doppione, viene tolto.
- Eliminando le consegne la pagina chiede sempre: «Elimina note e audio» oppure «Elimina le note, conserva l'audio».

## Compilare

Serve Xcode 16 o successivo (provato con Xcode 26, simulatore iOS 26).

```bash
open ios/shifter/Shifter.xcodeproj
```

Nel simulatore: scegliere un iPhone e premere Esegui. Su un iPhone vero: in «Signing & Capabilities» scegliere
il proprio team. Dopo una modifica a `project.yml` o l'aggiunta di un file:

```bash
cd ios/shifter && xcodegen generate
```

## Provato nel simulatore

Preparazione dell'app, registrazione, schermo bloccato (il file continua a crescere), pausa e ripresa, «Fine» con
note nella pagina, recupero di una registrazione lasciata a metà, riascolto dalle note, le scelte all'eliminazione.
Nel simulatore manca WebGPU: la pagina usa la qualità «Essenziale» (solo trascrizione, frasi come dette).

## Da verificare su un iPhone vero

1. **Schermo bloccato**: registrare almeno 30 minuti a telefono bloccato e in tasca; controllare durata e audio.
2. **Interruzioni**: telefonata, sveglia, Siri durante la registrazione. La ripresa è automatica; se iOS non la
   concede a schermo bloccato, la schermata dice «Interrotto» e si riprende a mano. Il numero di interruzioni
   finisce nel titolo delle note.
3. **WebGPU nella web view**: se manca, le note restano come dette. Controllare anche che i modelli scaricati
   (0,9–1,8 GB) restino dopo la chiusura dell'app.
4. **Registrazioni lunghe**: la pagina legge l'intera registrazione in memoria prima di trascriverla; oltre
   30–40 minuti la web view può essere chiusa dal sistema. L'audio non si perde (torna «da elaborare»), ma le
   note non arrivano: in quel caso va consegnato a pezzi.
5. **Attesa dopo «Fine»**: la trascrizione parte a registrazione finita, non durante; l'app deve restare aperta
   finché le note compaiono. Misurare i tempi.
6. «Stampa» e «Condividi» della pagina dentro la web view; cuffie e microfoni Bluetooth.

## Limiti noti

- Note e audio (nomi e dati clinici) stanno nell'archivio della web view, che rientra nel backup del dispositivo.
- Nessuna icona dell'app; solo iPhone, solo verticale.
