"""
Modelli di documenti per il DPO, da completare: valutazione d'impatto, informativa, comunicazione al Garante.

    python3 tools/modelli.py            # scrive docs/modelli/*.docx

I testi stanno qui, cosi' una correzione vale per tutti i file e si legge nel diff. Le parti tra parentesi quadre
le completa la struttura e risultano evidenziate. Fonti: GDPR; L. 23 settembre 2025 n. 132, artt. 7 e 8; Decalogo
del Garante sull'IA in sanita' (2023); Linee guida EDPB 01/2025 e 02/2026.
"""
import datetime as dt
import re
from pathlib import Path

from docx import Document
from docx.enum.text import WD_COLOR_INDEX
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

USCITA = Path(__file__).resolve().parent.parent / "docs" / "modelli"
AGGIORNATO = dt.datetime(2026, 12, 17)
AVVISO = ("Modello da completare, aggiornato a dicembre 2026. Le parti evidenziate tra parentesi quadre vanno sostituite; le righe che "
          "non riguardano la struttura vanno tolte. È una traccia di lavoro e non un parere legale: il testo finale lo "
          "approvano il titolare e il DPO, dopo aver verificato le norme in vigore.")

VIP = [
    ("t", "Valutazione d’impatto sulla protezione dei dati", "Uso di sistemi di IA su documenti clinici pseudonimizzati con Clin (art. 35 GDPR)"),
    ("tab", ["Dati del documento", ""], [
        ["Titolare del trattamento", "[denominazione, sede, contatti]"], ["DPO", "[nome e contatti]"],
        ["Referente del progetto", "[nome, ruolo]"], ["Reparti o unità coinvolti", "[elenco]"],
        ["Versione e data", "[1.0, data]"], ["Prossimo riesame", "[data, al massimo entro 12 mesi]"]]),
    ("h", "1. Descrizione del trattamento"), ("nota", "Art. 35, par. 7, lett. a."),
    ("tab", ["Aspetto", "Descrizione"], [
        ["Finalità", "[es. riassunto della cartella, stesura di lettere di dimissione, analisi di dati per uno studio]"],
        ["Persone interessate", "Pazienti; familiari e contatti citati nei documenti; personale sanitario che li firma"],
        ["Categorie di dati", "Dati identificativi e di contatto; dati sulla salute; [dati genetici, altro]"],
        ["Documenti e formati", "[referti, lettere, diari, tabelle: PDF, Word, Excel, immagini, HL7, FHIR]"],
        ["Volume", "[numero di pazienti o documenti al mese]"],
        ["Sistema di IA che riceve le copie", "[nome, fornitore, versione, contratto]"],
        ["Dove il fornitore elabora i dati", "[UE / altro Paese, con garanzie degli artt. 44-49]"],
        ["Chi può usarlo", "[ruoli autorizzati, numero di persone]"],
        ["Conservazione", "Copie: [durata]. Tabella delle corrispondenze: [durata]. Presso il fornitore di IA: [durata]"]]),
    ("p", "Il trattamento si svolge così:"),
    ("n", ["La persona autorizzata sceglie il documento. Clin lo elabora sul computer o sul server della struttura.",
           "Clin sostituisce nomi, contatti, codici e altri dati identificativi con codici o etichette. La tabella che li collega alle persone resta nella struttura.",
           "Clin mostra la copia e segnala le frasi che potrebbero far riconoscere la persona anche senza il nome. La persona legge, copre ciò che manca e decide.",
           "Solo dopo l’approvazione esplicita («Ok, può andare all’IA») la copia diventa disponibile per il sistema di IA. Se la copia cambia, serve una nuova approvazione.",
           "La risposta torna nella struttura, dove i codici possono essere ricollegati ai dati reali. Il professionista la controlla prima di usarla."]),
    ("p", "Le copie sono dati pseudonimizzati (art. 4, n. 5 GDPR) e restano dati personali: tutti gli obblighi del GDPR continuano ad applicarsi."),
    ("h", "2. Ruoli"),
    ("tab", ["Soggetto", "Ruolo", "Atto"], [
        ["[Struttura sanitaria]", "Titolare", "—"],
        ["[Fornitore del sistema di IA]", "Responsabile (art. 28) [o altro ruolo, motivato]", "[contratto e data]"],
        ["[Chi gestisce il server o la piattaforma, se diverso dalla struttura]", "Responsabile (art. 28)", "[contratto e data]"],
        ["Autori di Clin", "Nessun trattamento, se Clin è installato nella struttura: il programma non invia loro documenti né dati", "Licenza AGPL-3.0"],
        ["Personale autorizzato", "Autorizzati (art. 29 GDPR, art. 2-quaterdecies Codice privacy)", "[istruzioni e data]"]]),
    ("h", "3. Necessità, proporzionalità e base giuridica"), ("nota", "Art. 35, par. 7, lett. b. Tenere solo le righe che si applicano."),
    ("tab", ["Finalità", "Condizione", "Motivazione della struttura"], [
        ["Diagnosi, assistenza e terapia", "Art. 6, par. 1, lett. [c / e] e art. 9, par. 2, lett. h e par. 3 GDPR", "[perché il trattamento rientra nella cura]"],
        ["Compiti di interesse pubblico rilevante", "Art. 6, par. 1, lett. e e art. 9, par. 2, lett. g GDPR; art. 2-sexies Codice privacy", "[norma che lo prevede]"],
        ["Ricerca scientifica", "Art. 6, par. 1, lett. [a / e] e art. 9, par. 2, lett. [a / j] GDPR; art. 89 GDPR; artt. 110 e 110-bis Codice privacy", "[protocollo, parere del comitato etico]"],
        ["Ricerca per realizzare sistemi di IA in sanità", "Art. 8 L. 132/2025 e art. 9, par. 2, lett. g GDPR (con comunicazione al Garante)", "[ruolo del soggetto, progetto]"]]),
    ("b", ["Perché serve un sistema di IA e quali alternative sono state valutate: [motivazione].",
           "Minimizzazione: si inviano solo [documenti o campi necessari]; i dati identificativi diretti vengono sostituiti prima dell’invio.",
           "Trasparenza: informativa [pubblicata il, dove]. L’interessato ha diritto di essere informato sull’impiego dell’IA (art. 7, c. 3, L. 132/2025).",
           "Diritti degli interessati: le richieste arrivano a [contatto]; con la tabella delle corrispondenze la struttura ritrova i dati di una persona nelle copie."]),
    ("h", "4. Rischi per le persone"), ("nota", "Art. 35, par. 7, lett. c. Le valutazioni (bassa, media, alta) le assegna la struttura."),
    ("tab", ["Rischio", "Misure previste", "Probabilità", "Gravità", "Rischio residuo"], [
        ["Un dato identificativo non viene riconosciuto e arriva all’IA", "Controllo e approvazione della copia da parte di una persona; elenco del personale e campi dei moduli della struttura; misura periodica (sezione 6)", "[ ]", "[ ]", "[ ]"],
        ["La persona è riconoscibile da una frase (evento, ruolo, caso raro)", "Segnalazione delle frasi a rischio, che può essere incompleta; lettura della copia; istruzioni sui casi rari", "[ ]", "[ ]", "[ ]"],
        ["La copia viene approvata senza leggerla", "Istruzioni e formazione; controlli a campione [frequenza]; limite all’approvazione di più copie insieme [regola]", "[ ]", "[ ]", "[ ]"],
        ["Dati reali scritti a mano nella chat, fuori dal controllo di Clin", "Regola interna, formazione, [filtri di rete o soli strumenti autorizzati]", "[ ]", "[ ]", "[ ]"],
        ["Accesso non autorizzato alla tabella delle corrispondenze", "Permessi di accesso, cifratura, copie di sicurezza separate, registro degli accessi [dettagli]", "[ ]", "[ ]", "[ ]"],
        ["Perdita della tabella delle corrispondenze", "Copie di sicurezza [frequenza, luogo]", "[ ]", "[ ]", "[ ]"],
        ["Il fornitore riusa o conserva i dati oltre il necessario", "Contratto: nessun addestramento sui dati, durata limitata, sub-responsabili noti, luogo di elaborazione", "[ ]", "[ ]", "[ ]"],
        ["La risposta dell’IA contiene errori o omissioni", "Verifica del professionista prima dell’uso; la decisione resta al medico (art. 7, c. 5, L. 132/2025)", "[ ]", "[ ]", "[ ]"],
        ["Risultati peggiori per alcuni gruppi di pazienti", "Verifica periodica dei risultati per [età, sesso, lingua, patologia]", "[ ]", "[ ]", "[ ]"]]),
    ("h", "5. Misure di sicurezza e garanzie"), ("nota", "Art. 35, par. 7, lett. d; artt. 25 e 32."),
    ("tab", ["Misura", "Stato", "Responsabile e data"], [
        ["Pseudonimizzazione nella struttura, prima di ogni invio", "[attiva]", "[ ]"],
        ["Approvazione umana obbligatoria di ogni copia", "[attiva]", "[ ]"],
        ["Tabella delle corrispondenze cifrata, con chiave custodita separatamente", "[attiva: variabile CLIN_CHIAVE]", "[ ]"],
        ["Solo strumenti di IA autorizzati, con contratto ex art. 28", "[ ]", "[ ]"],
        ["Istruzioni scritte e formazione sull’uso dell’IA", "[ ]", "[ ]"],
        ["Aggiornamenti del programma e verifica dopo ogni aggiornamento", "[ ]", "[ ]"],
        ["Procedura per le violazioni di dati (artt. 33 e 34)", "[ ]", "[ ]"],
        ["Cancellazione delle copie e della tabella alla scadenza", "[ ]", "[ ]"]]),
    ("h", "6. Misura dell’efficacia"),
    ("p", "La prova si fa su cartelle della struttura controllate da una persona e non usate per adattare il programma. Contano sia i dati coperti sia le cartelle in cui non è sfuggito nulla: basta un dato sfuggito perché una cartella sia riconoscibile."),
    ("tab", ["Misura", "Risultato", "Soglia accettata"], [
        ["Cartelle controllate", "[n]", "[n]"], ["Dati identificativi coperti", "[n su n, %]", "[%]"],
        ["Cartelle senza nemmeno un dato sfuggito", "[n su n, %]", "[%]"], ["Parole coperte per errore", "[n]", "[n]"],
        ["Data della prova, versione di Clin", "[data, versione]", "—"]]),
    ("h", "7. Altre norme da verificare"),
    ("b", ["Regolamento (UE) 2024/1689 sull’IA: classificazione del sistema e obblighi di chi lo usa, compresa la formazione del personale: [esito].",
           "Dispositivi medici (Regolamento (UE) 2017/745): il sistema dà indicazioni sul singolo paziente? [esito].",
           "Sicurezza informatica (NIS2, misure AgID o ACN): [esito].",
           "Se si registra l’attività dei singoli lavoratori: art. 4 L. 300/1970 [accordo o autorizzazione]."]),
    ("h", "8. Pareri, decisione e riesame"),
    ("tab", ["Passaggio", "Esito"], [
        ["Parere del DPO (art. 35, par. 2)", "[testo e data]"],
        ["Opinione degli interessati o dei loro rappresentanti (art. 35, par. 9)", "[raccolta / motivo per cui non è stata raccolta]"],
        ["Rischio residuo", "[accettabile / elevato]"],
        ["Consultazione preventiva del Garante (art. 36), se il rischio residuo resta elevato", "[non necessaria / inviata il]"],
        ["Decisione del titolare", "[approvata / approvata con condizioni / respinta]"], ["Firma del titolare e data", "[ ]"]]),
    ("p", "Il documento va riesaminato quando cambiano il sistema di IA, il fornitore, la finalità o il tipo di documenti, e dopo ogni incidente."),
    ("h", "Allegato. Corrispondenza con il Decalogo del Garante (2023)"),
    ("tab", ["Punto del Decalogo", "Dove se ne parla"], [
        ["1. Basi giuridiche", "Sezione 3"], ["2. Responsabilizzazione, protezione fin dalla progettazione", "Sezioni 1 e 5"], ["3. Ruoli", "Sezione 2"],
        ["4. Conoscibilità, non esclusività, non discriminazione", "Sezioni 1, 3 e 4"], ["5. Valutazione d’impatto", "Questo documento"],
        ["6. Qualità dei dati", "Sezioni 4 e 6"], ["7. Integrità e riservatezza", "Sezione 5"], ["8. Correttezza e trasparenza", "Sezione 3 e informativa"],
        ["9. Supervisione umana", "Sezioni 1 e 4"], ["10. Ulteriori profili", "Sezione 7"]]),
]

INFORMATIVA = [
    ("t", "Uso dell’intelligenza artificiale sui documenti clinici", "Informativa ai pazienti (artt. 13 e 14 GDPR; art. 7, c. 3, L. 132/2025)"),
    ("p", "[Nome della struttura] usa sistemi di intelligenza artificiale per [finalità in parole semplici, es. preparare la bozza della lettera di dimissione]. Questa informativa completa quella generale, disponibile in [luogo o indirizzo web]."),
    ("h", "Chi decide sulle cure"),
    ("p", "Le cure le decide sempre il personale sanitario. L’intelligenza artificiale prepara bozze o sintesi che una persona controlla prima dell’uso. Nessuna decisione sulla Sua salute viene presa solo da un sistema automatico."),
    ("h", "Come proteggiamo i Suoi dati"),
    ("b", ["Prima di usare l’intelligenza artificiale, un programma installato nella nostra struttura sostituisce nome, contatti, codice fiscale e altri dati identificativi con dei codici.",
           "Una persona autorizzata controlla il testo e dà l’approvazione. Senza approvazione il testo non viene inviato.",
           "L’elenco che collega i codici alle persone resta nella nostra struttura.",
           "Il sistema può ricevere informazioni sulla salute (per esempio diagnosi, esami, terapie) senza il Suo nome. Questi restano dati personali e sono protetti dalla legge."]),
    ("h", "Chi tratta i dati"),
    ("tab", ["", ""], [
        ["Titolare", "[denominazione, indirizzo, contatti]"], ["Responsabile della protezione dei dati (DPO)", "[contatti]"],
        ["Fornitore dell’intelligenza artificiale", "[nome], che lavora per nostro conto e non può usare i dati per scopi propri"],
        ["Dove vengono elaborati", "[Unione europea / altro Paese e garanzie adottate]"],
        ["Da dove provengono i dati", "Dalla Sua cartella clinica e dai documenti che ci ha consegnato [altre fonti]"]]),
    ("h", "Perché possiamo farlo"), ("nota", "Tenere solo le righe che si applicano."),
    ("b", ["Per la cura: art. 6, par. 1, lett. [c / e] e art. 9, par. 2, lett. h del GDPR.", "Per un interesse pubblico rilevante: art. 6, par. 1, lett. e e art. 9, par. 2, lett. g del GDPR e [norma].",
           "Per la ricerca scientifica: [art. 6, par. 1, lett. e e art. 9, par. 2, lett. j del GDPR, artt. 110 e 110-bis del Codice privacy / consenso / art. 8 L. 132/2025]. Progetto: [titolo e responsabile]."]),
    ("h", "Per quanto tempo"),
    ("p", "La cartella clinica è conservata secondo la legge. Le copie senza nome sono conservate per [durata]; il fornitore le cancella entro [durata]."),
    ("h", "I Suoi diritti"),
    ("p", "Può chiedere di vedere i Suoi dati, correggerli, cancellarli nei casi previsti, limitarne l’uso o opporsi (artt. 15-22 del GDPR), e può chiedere spiegazioni su come usiamo l’intelligenza artificiale. Scriva a [contatto]. Può anche presentare reclamo al Garante per la protezione dei dati personali (www.garanteprivacy.it). [Se la base è il consenso: può ritirarlo in ogni momento, senza conseguenze per le cure.]"),
    ("p", "[Se si può chiedere che i propri documenti non vengano elaborati con l’intelligenza artificiale: indicare come, precisando che le cure non cambiano.]"),
    ("p", "Ultimo aggiornamento: [data]"),
    ("salto",),
    ("t", "Testo breve per sala d’attesa e moduli", ""),
    ("p", "In questa struttura usiamo l’intelligenza artificiale come aiuto per [finalità]. I dati che La identificano vengono sostituiti con codici prima dell’uso, e una persona controlla ogni testo. Le cure le decide sempre il personale sanitario. Informazioni complete: [indirizzo web o QR code]. Domande: [contatto del DPO]."),
    ("h", "Nota per il personale"),
    ("p", "Per coprire anche i nomi di chi lavora qui, il programma usa un elenco con cognome, nome e [ruolo] del personale. L’elenco resta nella struttura, serve solo a questo scopo e viene aggiornato [frequenza]. Base giuridica: [indicare]. Diritti e contatti: [contatto del DPO]."),
]

GARANTE = [
    ("t", "Comunicazione al Garante per la protezione dei dati personali", "Ricerca per la realizzazione di sistemi di IA in ambito sanitario (art. 8, c. 5, L. 23 settembre 2025, n. 132)"),
    ("h", "Prima di compilare: serve davvero?"),
    ("p", "La comunicazione riguarda la ricerca e la sperimentazione per realizzare sistemi di IA in sanità (art. 8, commi 1 e 2). L’uso quotidiano di un sistema di IA per la cura non rientra di per sé in questo articolo. Serve se tutte le risposte sono sì:"),
    ("c", ["Il titolare è un soggetto pubblico o privato senza scopo di lucro, un IRCCS, oppure un privato del settore sanitario che partecipa a un progetto con uno di questi.",
           "Lo scopo è la ricerca o sperimentazione per realizzare sistemi di IA per prevenzione, diagnosi, cura, farmaci, riabilitazione o le altre finalità del comma 1.",
           "Il trattamento è necessario per realizzare e usare banche dati e modelli di base."]),
    ("p", "Il trattamento può iniziare trascorsi trenta giorni dalla comunicazione, se il Garante non ne ha disposto il blocco. La valutazione d’impatto va conclusa prima; conviene allegarla."),
    ("salto",),
    ("p", "Al Garante per la protezione dei dati personali\n[canale di invio indicato dal Garante: verificare su www.garanteprivacy.it]"),
    ("p", "Oggetto: comunicazione ai sensi dell’art. 8, comma 5, della legge 23 settembre 2025, n. 132. Progetto «[titolo]»."),
    ("h", "1. Titolare e contatti"),
    ("tab", ["", ""], [
        ["Titolare", "[denominazione, sede, codice fiscale, PEC]"], ["Natura del soggetto (art. 8, c. 1)", "[pubblico / privato senza scopo di lucro / IRCCS / privato in progetto con questi soggetti]"],
        ["Legale rappresentante", "[nome]"], ["DPO", "[nome, contatti]"], ["Responsabile scientifico", "[nome, contatti]"],
        ["Altri partecipanti ed eventuali contitolari", "[elenco e ruolo; accordo ex art. 26]"]]),
    ("h", "2. Progetto e trattamento"),
    ("tab", ["", ""], [
        ["Finalità", "[sistema di IA da realizzare e finalità sanitaria, con riferimento all’art. 8, c. 1]"], ["Perché i dati sono necessari", "[motivazione]"],
        ["Interessati e numero", "[popolazione, periodo, numero stimato]"], ["Categorie di dati", "[dati clinici, immagini, altro]"],
        ["Origine dei dati", "[archivi della struttura / altri titolari] — uso secondario: [sì / no]"], ["Durata del progetto e conservazione", "[date, criteri di cancellazione]"],
        ["Parere del comitato etico", "[data, riferimento]"], ["Informativa", "[indirizzo web in cui è pubblicata l’informativa generale, data]"]]),
    ("h", "3. Assenza di elementi identificativi diretti (art. 8, c. 2)"),
    ("p", "I dati sono usati privi degli elementi identificativi diretti. La sostituzione avviene nella struttura con il programma Clin, versione [versione], prima che i dati siano disponibili per la ricerca. Ogni copia è controllata e approvata da una persona autorizzata. La tabella delle corrispondenze resta presso [luogo], con accesso riservato a [ruoli]. I dati così ottenuti restano dati personali pseudonimizzati."),
    ("tab", ["Verifica svolta", "Risultato"], [
        ["Cartelle controllate da una persona", "[n]"], ["Dati identificativi coperti", "[n su n, %]"], ["Cartelle senza nemmeno un dato sfuggito", "[n su n, %]"]]),
    ("h", "4. Informazioni richieste dall’art. 8, comma 5"),
    ("tab", ["Articolo del GDPR", "Informazioni"], [
        ["Art. 24, responsabilità del titolare", "[politiche interne, ruoli, istruzioni, formazione, controlli]"],
        ["Art. 25, protezione fin dalla progettazione", "Pseudonimizzazione prima dell’uso, approvazione umana di ogni copia, uso dei soli dati necessari [altro]"],
        ["Art. 32, sicurezza", "[cifratura, accessi, copie di sicurezza, registro, ambiente di elaborazione, prove periodiche]"],
        ["Art. 35, valutazione d’impatto", "Conclusa il [data], rischio residuo [esito], parere del DPO [esito]. Allegata."]]),
    ("h", "5. Responsabili del trattamento (art. 28)"),
    ("tab", ["Soggetto", "Attività", "Luogo del trattamento", "Contratto"], [["[nome]", "[attività]", "[Paese]", "[data]"], ["[nome]", "[attività]", "[Paese]", "[data]"]]),
    ("p", "[Se non ci sono responsabili: «Non sono stati individuati responsabili del trattamento».]"),
    ("h", "6. Inizio del trattamento"),
    ("p", "Il trattamento inizierà non prima del [data: almeno trenta giorni dopo la comunicazione], salvo provvedimento di blocco del Garante."),
    ("p", "Allegati: valutazione d’impatto; informativa; [protocollo; parere del comitato etico; contratti]."),
    ("p", "[Luogo, data]\n[Firma del legale rappresentante]"),
]

MODELLI = {"valutazione-impatto": VIP, "informativa-pazienti": INFORMATIVA, "comunicazione-garante": GARANTE}
TITOLI = {"valutazione-impatto": "Valutazione d’impatto", "informativa-pazienti": "Informativa ai pazienti", "comunicazione-garante": "Comunicazione al Garante"}


def _testo(par, testo: str, grassetto: bool = False) -> None:
    for pezzo in re.split(r"(\[[^\]]+\])", testo):
        if pezzo:
            r = par.add_run(pezzo)
            r.bold = grassetto
            if pezzo[0] == "[":
                r.font.highlight_color = WD_COLOR_INDEX.YELLOW


def _xml(padre, nome: str, **attributi):
    e = OxmlElement(nome)
    for k, v in attributi.items():
        e.set(qn(f"w:{k}"), v)
    padre.append(e)


def _tabella(doc, testata, righe) -> None:
    con_testata = any(testata)
    t = doc.add_table(rows=0, cols=len(testata))
    t.style = "Table Grid"
    t.autofit = False
    n = len(testata)
    larghezze = {2: [5.5, 11.5], 3: [5.5, 6, 5.5], 4: [4.25] * 4, 5: [4.3, 6.1, 2.3, 2, 2.3]}[n]
    for col, cm in zip(t.columns, larghezze):      # anche nella griglia: la usano Anteprima e LibreOffice
        col.width = Cm(cm)
    for i, riga in enumerate(([testata] if con_testata else []) + righe):
        r = t.add_row()
        _xml(r._tr.get_or_add_trPr(), "w:cantSplit")
        if con_testata and i == 0:
            _xml(r._tr.get_or_add_trPr(), "w:tblHeader")
        for j, (cella, v) in enumerate(zip(r.cells, riga)):
            cella.width = Cm(larghezze[j])
            p = cella.paragraphs[0]
            p.paragraph_format.space_before = p.paragraph_format.space_after = Pt(3)
            _testo(p, v, grassetto=(con_testata and i == 0) or (not con_testata and j == 0))
            if con_testata and i == 0:
                _xml(cella._tc.get_or_add_tcPr(), "w:shd", val="clear", color="auto", fill="EEF4D8")
            for run in p.runs:
                run.font.size = Pt(9.5)
    doc.add_paragraph().paragraph_format.space_after = Pt(2)


def _numera(doc, par, primo: bool) -> None:
    """Ogni elenco numerato riparte da 1."""
    if primo:
        num = doc.part.numbering_part.numbering_definitions._numbering
        base = doc.styles["List Number"].element.pPr.numPr.numId.val
        nuovo = num.add_num(next(n for n in num.num_lst if n.numId == base).abstractNumId.val)
        nuovo.add_lvlOverride(0).add_startOverride(1)
        doc._elenco = nuovo.numId
    pr = par._p.get_or_add_pPr().get_or_add_numPr()
    pr.get_or_add_numId().val, pr.get_or_add_ilvl().val = doc._elenco, 0


def documento(nome: str) -> Document:
    doc = Document()
    s = doc.sections[0]
    s.page_width, s.page_height = Cm(21), Cm(29.7)
    s.left_margin = s.right_margin = s.top_margin = s.bottom_margin = Cm(2)
    for stile, punti in (("Normal", 10.5), ("Title", 20), ("Heading 1", 13)):
        st = doc.styles[stile]
        st.font.name, st.font.size, st.font.color.rgb = "Arial", Pt(punti), RGBColor(0x11, 0x14, 0x0F)
        fonti = st.element.get_or_add_rPr().get_or_add_rFonts()
        for k in [k for k in fonti.attrib if "Theme" in k]:
            del fonti.attrib[k]
        for k in ("eastAsia", "cs"):
            fonti.set(qn(f"w:{k}"), "Arial")
    _xml(doc.styles["Normal"].element.get_or_add_rPr(), "w:lang", val="it-IT")
    doc.styles["Normal"].paragraph_format.space_after = Pt(6)
    doc.styles["Heading 1"].paragraph_format.space_before = Pt(14)
    doc.styles["Heading 1"].paragraph_format.space_after = Pt(4)
    for bordo in doc.styles["Title"].element.iter(qn("w:bottom")):
        bordo.set(qn("w:color"), "D4F06B")
    c = doc.core_properties
    c.title, c.author, c.last_modified_by, c.language, c.comments = TITOLI[nome], "Clin", "Clin", "it-IT", ""
    c.created = c.modified = AGGIORNATO
    piede = s.footer.paragraphs[0].add_run("Modello fornito con Clin (clin-app.github.io/clin). Da completare e approvare a cura del titolare e del DPO.")
    piede.font.size = Pt(8)
    avviso = False
    for tipo, *v in MODELLI[nome]:
        if tipo == "t":
            doc.add_paragraph(v[0], style="Title")
            if v[1]:
                _testo(doc.add_paragraph(), v[1])
            if not avviso:
                avviso = True
                r = doc.add_paragraph().add_run(AVVISO)
                r.italic, r.font.size = True, Pt(9)
        elif tipo == "h":
            doc.add_heading(v[0], 1)
        elif tipo == "tab":
            _tabella(doc, *v)
        elif tipo == "salto":
            doc.add_page_break()
        elif tipo in ("n", "b"):
            for i, voce in enumerate(v[0]):
                p = doc.add_paragraph(style="List Number" if tipo == "n" else "List Bullet")
                if tipo == "n":
                    _numera(doc, p, i == 0)
                _testo(p, voce)
        elif tipo == "c":
            for voce in v[0]:
                _testo(doc.add_paragraph(), "☐  " + voce)
        else:
            p = doc.add_paragraph()
            _testo(p, v[0])
            if tipo == "nota":
                for r in p.runs:
                    r.italic, r.font.size = True, Pt(9)
    return doc


if __name__ == "__main__":
    USCITA.mkdir(parents=True, exist_ok=True)
    for nome in MODELLI:
        documento(nome).save(USCITA / f"clin-{nome}.docx")
        print(USCITA / f"clin-{nome}.docx")
