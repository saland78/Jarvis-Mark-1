# Jarvis Mark VI sul Mac

Apri [Jarvis](http://127.0.0.1:8773/) e chiedi «Stato Mark VI». Se la scheda era già aperta, ricaricala. I moduli usano il profilo personale di Mark V. Non serve cambiare chiavi o porta.

## Saluto e voce

Jarvis segue l’ora di Roma anche quando il browser è impostato su un altro fuso. Dalle 5 alle 12.59 usa «Buongiorno», dalle 13 alle 17.59 «Buon pomeriggio», dalle 18 alle 4.59 «Buonasera». Il saluto cambia all’avvio, in risposta a un saluto e nelle nuove bozze standard. Il resoconto completo continua a partire una sola volta al giorno. Per sentire il nome del dispositivo, Jarvis pronuncia «Mac».

## 1. Correzioni

- Dopo una ricerca nel Second Brain o nella memoria semantica, prova «No, intendevo sito aziendale». Controlla i due termini e rispondi «sì» o «annulla».
- Per insegnare una sostituzione esplicita, di’ «Correzione, quando dico vetrina intendo sito aziendale».
- Per le bozze commerciali del modulo Direzione, prova «Correzione, nelle email usa Salve invece di Buongiorno».
- Per rettificare un fatto, prova «Correzione, Alfa ha saldato». Il dato personale compare accanto alle fonti. La scheda contabile resta invariata.
- Per cambiare una proposta, detta una nuova correzione prima di confermare. «Mostrami le correzioni» elenca i numeri. «Revoca correzione 1» richiede conferma sul Mac.

La proposta dura cinque minuti, vale sul canale e nel progetto di origine e decade al riavvio. La regola confermata resta in SQLite. Senza progetto attivo vale in generale. Le regole di progetto prevalgono su quelle generali per lo stesso termine. Solo le regole confermate modificano le ricerche e le bozze. Il diario Obsidian continua a registrare le richieste secondo le impostazioni del profilo. Revocare una regola non cancella la conversazione.

### Riprendere conversazioni e bozze dopo giorni

Ogni progetto ha un filo sul Mac e un altro nella chat WhatsApp autorizzata. La ripresa funziona dopo la chiusura del browser o il riavvio del servizio. Seleziona lo stesso progetto e usa lo stesso canale. Sul Mac puoi anche riaprire Jarvis in una nuova scheda.

| Cosa vuoi fare | Comando |
| --- | --- |
| Riprendere l’argomento attivo | «Di cosa parlavamo?» |
| Cercare uno scambio storico | «Cronologia delle conversazioni di ieri» oppure «Riprendi la conversazione su Modena» |
| Ritrovare una bozza | «Riprendi l’ultima bozza», «Riprendi la bozza per l’hotel» oppure «Riprendi la bozza di sette giorni fa» |
| Rivedere una versione precisa | «Cronologia delle bozze», poi «Riprendi la bozza numero 12» usando il numero mostrato |
| Modificare la versione attiva | «Rendila più breve», «Nella bozza sostituisci venerdì con martedì» o «Aggiungi alla bozza Propongo un incontro.» |
| Dettare un testo esatto | «Crea una bozza con testo Le confermo la disponibilità per martedì.» |
| Chiudere il filo lasciando lo storico consultabile | «Nuova conversazione» |

Una domanda su un altro argomento cambia il filo. Per tornare al precedente, chiedi di riprendere la bozza o la conversazione. Gli elenchi mostrano fino a 12 risultati recenti per ricerca. Le risposte storiche sono datate. «E domani?» dopo il meteo o l’agenda avvia una nuova verifica. Una modifica crea una versione separata. Il saluto di una bozza già scritta resta invariato. Se il passaggio da sostituire è ambiguo, Jarvis chiede un chiarimento.

Il database SQLite privato sul Mac conserva senza scadenza automatica gli scambi ammessi e i testi delle nuove bozze. Le vecchie versioni di Jarvis conservavano solo alcuni riferimenti, perciò il testo integrale precedente potrebbe mancare. Il diario Obsidian resta separato. Le conferme operative, le autorizzazioni e i dati riconosciuti come segreti sono esclusi dalla ripresa. Per i seguiti pubblici il modello può ricevere la precedente proposta pubblica. Il recupero delle bozze e le modifiche testuali indicate in tabella avvengono sul Mac.

Su WhatsApp il contesto è legato alla coppia di numeri verificata. Una risposta entra nella cronologia dopo l’accettazione dell’invio da parte di Meta. La finestra del servizio WhatsApp resta invariata. Le risposte lunghe possono essere abbreviate nella chat. Nessun comando di ripresa invia messaggi ai clienti.

## 2. Analisi commerciale

«Analisi commerciale» distingue offerte in attesa, accettazioni documentate e trattative perse. Ogni scheda pesa una volta. Firma o esito esplicito hanno valore probatorio, il pagamento da solo non basta. «Quali opportunità sono aperte?» mostra gli stati da verificare. I risultati dipendono dalla completezza delle schede.

Il confronto usa i totali della precedente giornata archiviata. I tempi indicano la mediana degli intervalli tra una mail ricevuta e la successiva inviata allo stesso contatto nella stessa casella, fino agli ultimi 12 scambi per scheda. Non è garantito che riguardino lo stesso argomento. La resa oraria richiede compenso, costi e ore. La soglia è quella impostata nel CRM.

## 3. Memoria con fonti

«A che punto siamo con Neta?» privilegia la scheda attuale. «Cerca nella memoria semantica tempi di consegna» recupera estratti locali. Gli estratti storici possono essere superati. Sono indicati fonte e, quando disponibili, riga o data.

Il confronto in italiano usa NaturalLanguage di macOS tramite un piccolo programma Swift locale. Senza modello o compilatore è disponibile il confronto per parole. La ricerca riordina una selezione di passaggi, non tutti i documenti del Mac. La posta è limitata a oggetto e anteprima disponibili in Mail per indirizzi univoci associati al cliente. La consultazione incrociata completa avviene sul Mac. Nessun allegato viene inviato al modello.

## 4. Procedure verificate

«Impara a controllare una sitemap», «Verifica il file catalogo.csv nei Documenti», «Controlla dati.json» e «Mostrami le procedure apprese». Il primo utilizzo consulta un URL pubblico predefinito. Il nome e il contenuto del documento restano sul Mac. Ogni procedura deve superare quattro prove prima del salvataggio e del riuso. Dopo 30 giorni si richiede una nuova lettura della fonte. «Aggiorna la procedura CSV» anticipa il controllo.

- [Sitemaps.org](https://www.sitemaps.org/protocol.html) per sitemap XML semplici con elementi urlset, loc e un solo dominio. Sono esclusi gli indici e i file con dichiarazioni DTD.
- [RFC 4180](https://www.rfc-editor.org/rfc/rfc4180.txt) per il profilo CSV con virgole e numero di colonne uniforme.
- [RFC 8259](https://www.rfc-editor.org/rfc/rfc8259.txt) per la sintassi JSON. Il controllo locale applica anche la raccomandazione di usare chiavi univoche.

Sono controlli parziali su file UTF-8 fino a 1 MiB nella cartella di lettura abilitata. Il sistema non installa software né esegue codice scaricato. Nuovi argomenti richiedono una fonte, un verificatore e casi di prova.

## 5. Revisione giornaliera

«Revisione giornaliera» ricalcola il quadro corrente. «Aggiorna la revisione giornaliera» lo salva. «Mostrami la revisione di ieri» legge la copia archiviata.

Con CRM disponibile e Sentinella attiva, il primo controllo dalle 18 italiane archivia il riepilogo sul Mac. Se manca la copia precedente, al riavvio prima delle 18 può recuperare ieri dai dati disponibili. Priorità e scadenze riflettono il CRM al momento del controllo. Gli eventi operativi dettagliati vengono conservati per 90 giorni. I riepiloghi restano nel database. Nessun sollecito parte dalla revisione.

Il sistema apprende regole e conserva dati verificabili. Non riaddestra Groq, non modifica il proprio codice e non decide autonomamente di contattare clienti.

## Collaudo della memoria del 15 dicembre 2026

- Superati 408 test automatici, 11 prove di italiano e 13 di autonomia. Controllati anche gli script JavaScript.
- Istanza di prova su porta 8774 con rete esterna bloccata e archivio dedicato. Ho salvato una bozza per un hotel sul Mac e una per un ristorante nella coda WhatsApp. Ho retrodatato di 35 giorni solo gli scambi di prova, poi ho riavviato il servizio. Il confronto integrale ha verificato il testo di partenza e la versione abbreviata, comprese le aggiunte personalizzate.
- Ho aperto cinque sessioni separate del browser per recuperare una versione storica, accorciarla, aggiungere una frase, riprendere il filo e consultare l’elenco. La bozza del ristorante è rimasta separata.
- La prova WhatsApp locale ha usato audio Ogg sintetico, trascrizione sul Mac, coda e router reali. Il collaudo ha intercettato l’uscita prima della trasmissione. Corretto e riprovato il riconoscimento di «rende la più breve». Verificato che un rifiuto del trasporto lasci intatta la versione precedente.
- Il primo vocale dal telefono ha evidenziato la trascrizione «Almeno prepara una male per un ristorante». Aggiunta una correzione limitata alla richiesta vocale completa. Ho riprovato la stessa trascrizione nella coda isolata e sul Mac. Ho verificato la frase aggiunta sul giovedì con quattro richieste di ripresa dopo un ulteriore riavvio e 365 giorni simulati sul database di prova.
- Dopo il riavvio del servizio principale su porta 8773 ho verificato il pannello nel browser, l’integrità di SQLite, la sottoscrizione attiva di Meta e l’associazione dell’app. La verifica del vault non ha rilevato nuovi problemi.
