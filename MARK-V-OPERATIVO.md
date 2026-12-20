# Jarvis Mark V sul Mac

[Aggiornamento successivo · Sentinella, Fish Audio, Obsidian e WhatsApp](GUIDA-SENTINELLA.md)

Apri [la scrivania locale](http://127.0.0.1:8773/). Se era già aperta, ricaricala con **⌘R**. Puoi usare la casella **Chiedi a Jarvis** oppure premere **Parla** e poi **Fine ascolto**. Per percorsi, estensioni, formule e sostituzioni esatte conviene digitare il comando.

## Voce, vocabolari e meteo

- **«Salva il documento Word Offerta nella cartella preventivi con testo Consegna prevista lunedì»** crea un nuovo Word sul Mac. La cartella deve esistere. In caso di dubbi sul nome, interpretazioni diverse del comando o operazioni in attesa, controlla l'anteprima. «Salva» non sovrascrive i file. «Crea» richiede sempre l'anteprima.
- Con la dettatura di un nuovo Word, «Howard» nella posizione del formato viene proposto come Word. «Confermo» isolato a fine frase può essere escluso dal testo con avviso. Verifica l'anteprima. Per scrivere letteralmente la parola finale puoi digitare il comando completo. La parola nel testo non approva la scrittura.
- **«Mostrami i vocabolari»** e **«Controlla la parola consegna nel vocabolario italiano»** consultano le risorse locali di `pyspellchecker==0.9.1` (licenza MIT, dipendenza Mark V). I lessici non cambiano la lingua della voce e non addestrano il modello acustico.
- **«Che tempo fa domani?»** usa Modena come città configurata in questa installazione. **«Domani pioverà a Tokyo?»** interroga il servizio per la data locale di Tokyo. Per gli omonimi specifica città e paese. Il pannello mostra fonte e orario della consultazione.
- [Analisi del codice e sviluppo delle procedure per AndreaDesign](ANALISI-MARK-V.md)

## Una prova di lavoro

1. Scrivi «Crea la cartella Preventivi prova nei Documenti».
2. Controlla la destinazione sul pannello e rispondi «Confermo» oppure «Procedi pure».
3. Scrivi «Crea il file Preventivi prova/Piano.docx nei Documenti con testo Consegna prevista lunedì».
4. Dopo aver controllato l'anteprima, conferma la scrittura. Puoi usare «Annulla la scrittura» per scartarla.
5. Scrivi `Modifica il file Preventivi prova/Piano.docx nei Documenti, sostituisci «lunedì» con «martedì»`. Confronta le due versioni e conferma.
6. Scrivi «Leggi il file Preventivi prova/Piano.docx nei Documenti». Puoi poi dire «Riapri l'ultimo documento».

Ogni conferma riguarda la singola anteprima nella stessa scheda, scade dopo cinque minuti e si consuma al primo uso. Puoi usare «sì», «confermo», «procedi pure», «va bene così», «fallo pure» o «salvalo». Scegli «annulla», «no grazie» o «lascia stare» per scartare. Verifica prima il percorso e il contenuto. Le conferme brevi valgono solo per l’anteprima corrente. Un cambio di argomento la invalida. Una domanda o una risposta con riserva non autorizza il salvataggio. Se il documento cambia nel frattempo, Jarvis rifiuta la modifica. Le copie precedenti si trovano nella sottocartella privata `copie-file` accanto al database. Il backup conserva i byte originali con un nome casuale e la stessa estensione. Per recuperarlo controlla formato, orario e contenuto prima di sostituire l'originale.

## Dettare un documento Word

Dopo aver creato la cartella, puoi dire «Crea il documento Word Piano nella cartella Preventivi con testo Consegna prevista lunedì». Oppure scandisci «Preventivi barra Piano punto docx» nel comando di creazione. Se manca la barra in un nome dettato con «punto», Jarvis verifica se la prima parte corrisponde a una sola sottocartella esistente. Quando ci sono più corrispondenze chiede di indicare la barra. Per un nome composto senza sottocartella puoi digitare il nome con l’estensione, per esempio `Preventivi Piano.docx`.

## Comandi disponibili

| Obiettivo | Frase di prova |
| --- | --- |
| Strumenti attivi | Cosa puoi fare per me oggi? |
| Percorsi | A quali cartelle hai accesso? |
| Lettura del vault | Mostrami le ultime note |
| Risorse e processi | Analizza il Mac |
| Applicazioni | Apri la calcolatrice |
| Finder | Apri Documenti nel Finder |
| Aggiunta al PDF | Aggiungi al file Piano.pdf nei Documenti con testo Seconda parte |
| Ricerca esplicita | Cerca sul web Alessandro Manzoni |
| Procedure ed errori | Cosa hai imparato? |
| Interpretazione | Mostrami la diagnostica dell'ultimo comando |
| Prova isolata | Esegui il report di prova di Carta blu |
| Anteprima Git | Prepara la promozione di Carta blu |

Per la promozione occorre prima un report verificato nella sessione. Controlla destinazione, ramo, base e modifiche. Il codice di sei cifre è separato dalla conferma dei documenti. «Annulla la promozione» scarta la proposta.

## Permessi e formati

- In questa installazione la cartella di lavoro è `/Users/mac/Desktop/Documenti`. Usa un percorso relativo. La cartella di Jarvis Mark V e il vault annidato sono protetti dalle modifiche tramite Documenti. Il Second Brain rimane in sola lettura. Le cartelle nascoste, i collegamenti simbolici lungo il percorso dei file e i nomi riservati vengono rifiutati.
- Per il testo UTF-8 puoi creare, aggiungere, sostituire il contenuto o sostituire una singola corrispondenza. Il comando «Aggiorna» con testo libero sostituisce tutto il contenuto del file di testo. Il limite del nuovo testo dettato è 32 KiB.
- DOCX, XLSX, PPTX, ODT, ODS e ODP supportano documenti semplici. Puoi aggiungere paragrafi, righe o diapositive e sostituire una frase univoca in un blocco di testo o cella testuale. Per XLSX e ODS i valori aggiunti sono testo. La libreria può modificare impaginazione, grafici o caratteristiche avanzate. L'anteprima mostra il testo estratto. Verifica i documenti complessi nell'applicazione originale.
- Puoi creare PDF testuali, estrarne il testo e aggiungere pagine. Per cambiare una frase esistente usa il sorgente. Scansioni senza testo, PDF protetti, firme, formati proprietari come Pages e Numbers e vecchi formati binari Office richiedono un passaggio nell'applicazione originale. Limite per i documenti binari di 8 MiB e 100.000 caratteri estratti.
- La gestione del Mac comprende analisi delle risorse e dei processi, apertura di alcune app di sistema e delle cartelle autorizzate nel Finder. Non esegue comandi di shell suggeriti dal modello e non termina applicazioni.
- La ricerca esplicita usa la sola domanda pubblica. Il modello locale può richiedere una verifica per domande generali quando segnala incertezza. I filtri sono precauzioni e non possono individuare ogni informazione riservata. Evita di chiedere ricerche online con materiale privato. Senza una chiave Tavily il canale pubblico disponibile con Ollama è Wikipedia in italiano. Le risposte con fonte possono essere riutilizzate per 24 ore. «Cerca sul web» forza una nuova ricerca.
- La memoria registra categorie di errore, frequenze e procedure. Per Carta blu riutilizza la soluzione validata solo a parità di sorgente e test, la ricontrolla nella sandbox e richiede sempre un'autorizzazione separata per applicarla. Non modifica da sola il codice di Jarvis.

## Collaudo del 15 dicembre 2026

Sul ramo `mark-v-prototipo` la suite Python ha superato 239 test con rete esterna disattivata per il processo di prova. Per ripeterla dall'ambiente di questo Mac usa il comando seguente nella cartella del progetto.

```sh
PYTHONPATH="$PWD/.venv/mark-v" ../jarvis-base/.venv/bin/python -m unittest discover -s tests
```

Ultima sessione del 15 dicembre 2026

- Chrome con ingresso audio sintetico sulla 8774 ha trascritto «Prova» come «trova». Dopo la correzione, il nome incerto ha generato soltanto un'anteprima e nessun file. «Salva il documento Word Piano» ha creato un DOCX con il contenuto atteso, verificato leggendo il suo XML.
- Sulla 8773 riavviata sono stati verificati i due vocabolari, l'anteprima «Howard» con annullamento, il limite dichiarato sulla ricerca clienti e la consultazione online per Modena, Londra, Tokyo e Parigi. Il browser ha mostrato data, fonte e avviso sui dati discordanti.
- Il microfono fisico e la pronuncia di Andrea non sono stati collaudati. La sintesi delle risposte è stata esclusa dalle prove automatizzate del browser.

Prove delle sessioni precedenti

| Prova | Esito osservato |
| --- | --- |
| Trascrizioni dalla scheda di Andrea | «analizza al me» ha aperto Stato del Mac in 435 ms e «cos’hai imparato» ha aperto Esperienza locale in 7 ms sulla 8773. Singole misure HTTP di chat senza inferenza, trascrizione o sintesi |
| Prova Word sulla 8774 | Riprodotta la dettatura con «film», «punto doxa» e «contesto». Cartella creata con «confermo», file salvato con «va bene così», poi riletto e verificato anche nel contenuto XML. Sulla 8773 le anteprime sono state annullate |
| Browser Chrome e voce sintetica | Il pulsante Parla ha acquisito «prepara alla promozione di carta blu». Vosk, chat e pannello hanno prodotto l'anteprima. Annullamento riuscito |
| 8773 e cartella reale Documenti | Creata una sottocartella temporanea. Creati, modificati e riletti TXT, MD, JSON, CSV, DOCX, XLSX, PPTX, ODT, ODS, ODP e PDF. Verificati backup e rifiuto del salvataggio in conflitto. Rimossa la cartella di prova |
| Codice di promozione scaduto | Rifiutato a 300 secondi con orologio simulato, senza modifica o commit sul repository di prova |
| Memoria dopo riavvio | Primo report in due tentativi. Stesso report in un tentativo dopo riavvio. Quattro verifiche superate in entrambi i casi |
| Ricerca esterna separata | La domanda pubblica di prova su Alessandro Manzoni ha restituito una fonte Wikipedia sulla 8773 |
| Chrome | Comandi scritti, pannelli e controlli verificati a 1280, 850 e 390 pixel. Sintesi HTTP verificata separatamente con un WAV non silenzioso |
| Verifiche parziali | Apertura applicazioni provata con chiamata simulata. «Guarda qui» raggiunge la richiesta di condivisione. Microfono fisico, interruzione vocale dal vivo, visione di una finestra reale e ascolto dagli altoparlanti da verificare separatamente |
