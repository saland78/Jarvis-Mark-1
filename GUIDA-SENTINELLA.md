# Jarvis sul Mac · Sentinella, voce e ricerca

Aggiornamento del 15 dicembre 2026 sul ramo `mark-v-prototipo`. [Apri Jarvis](http://127.0.0.1:8773/). Il servizio deve restare acceso e il Mac deve essere sveglio. Chiudendo la pagina la sentinella continua mentre il server rimane in esecuzione. Dopo un riavvio del Mac usa [Apri Jarvis.command](Apri%20Jarvis.command). Non è stato installato un nuovo elemento di login.

[Direzione commerciale e collaudo](GUIDA-CRM.md) · [Apri il CRM sul Mac](http://127.0.0.1:8773/crm.html)

## Comandi provati

| Cosa dire | Cosa aspettarsi |
| --- | --- |
| «Prova la nuova voce» | Nicola, voce italiana maschile generata sul Mac. |
| «Leggi il mio Second Brain in Obsidian» | Numero di note consultabili ed estratti recenti. |
| «Cerca nel Second Brain AndreaDesign» | Fino a sei estratti letterali con percorso e riga. L'indice in RAM si aggiorna quando le note cambiano. |
| «Quando dico mare intendo Carta blu» | Una proposta che richiede il tuo sì e vale per le sole ricerche nelle note nel progetto attivo. «Cerca nel Second Brain mare» usa l'alias. |
| «Mostrami la formazione» e «Dimentica alias mare» | Elenco delle regole o proposta di rimozione. |
| «Stato sentinella», «Cosa devo fare oggi» o «Mostrami gli avvisi» | Riepilogo delle fonti, promemoria e avvisi con esito. |
| «Ricordami tra dieci minuti di richiamare lo studio» | Registra un promemoria in locale. Sono disponibili minuti e ore. |
| «Metti in pausa la sentinella» e «Riattiva la sentinella» | La preferenza rimane nel database dopo il riavvio. |
| «Trovami tre nuovi clienti tra i ristoranti a Modena» | Siti ed estratti da valutare e bozze da personalizzare. Nessuna comunicazione esterna ai candidati. |

## Cosa viene controllato

Ogni 20 secondi Jarvis verifica promemoria e avvisi gravi della telemetria. Ogni due minuti cerca attività Markdown aperte con data esplicita, messaggi non letti che indicano possibili urgenze nell'indice locale di Mail e appuntamenti del calendario configurato. Una scadenza riconosciuta ha la forma `- [ ] Preparare il preventivo 📅 2026-12-18`. Le liste di esempio dentro i blocchi di codice e le attività spuntate sono escluse. Gli avvisi ordinari di posta e il riepilogo partono fra le 8 e le 21 italiane. Le notifiche di macOS dipendono dalle impostazioni di sistema.

## Primo avvio e diario

La prima apertura con audio attivato o dal terminale produce il resoconto una volta al giorno secondo il fuso italiano. Per richiamarlo dica «Fammi il resoconto di oggi». Il pannello riporta servizi, carico del processore, memoria, disco e impegni ancora in corso o futuri. Il 15 dicembre sono stati consultati dieci calendari locali. Il principale Google è «Lavoro». Jarvis usa la copia sincronizzata da Calendario macOS e distingue il calendario degli eventi dalla casella degli inviti. Il 15 dicembre 2026 i due appuntamenti del mese corrispondevano a Google per titolo, inizio e fine. Per limitare la ricerca al principale chieda «Ho appuntamenti sul calendario Google principale domani?». Le domande generiche e il resoconto includono anche gli altri calendari locali. Se il profilo cambia identificativo o perde il permesso, Jarvis segnala che il principale non è verificato.

La posta proviene dall’indice locale di Mail. Il resoconto esamina i messaggi non letti negli ultimi sette giorni, la sentinella le ultime ventiquattro ore. Il filtro considera mittente, oggetto e anteprima, cerca possibili richieste di clienti in italiano e inglese ed esclude indicatori di newsletter e promozioni. Sono possibili omissioni o falsi positivi.

Nel vault apra `workspace/Jarvis/jarvis-conversazioni.md`. Ogni giorno ha una o più note collegate all’indice. Vi confluiscono le richieste scritte e dettate, comprese le trascrizioni WhatsApp. Il diario conserva la trascrizione originale anche se l’interprete corregge una parola. I segreti riconosciuti vengono omessi. Non detti password o credenziali. Il diario collega note consultate e schede clienti quando trova riferimenti corrispondenti.

Per creare una nota provi «Crea una nota Piano in Obsidian con testo Consegna prevista lunedì». Controlli l’anteprima e dica «Va bene» o «Annulla». Per aggiungere testo usi «Aggiungi alla nota Piano in Obsidian con testo Seconda parte». Il diario si aggiorna automaticamente, mentre le modifiche esplicite alle note vanno approvate sul Mac.

## Voce e riservatezza

Nicola è l’unica voce del profilo personale, sia sul Mac sia per i vocali. Se la sintesi non riesce resta il testo. Nessuna chiamata a Fish Audio. Il pulsante Dettatura passa da IT a EN. Per i vocali WhatsApp il rilevamento della lingua è automatico con Whisper locale, fino a tre minuti. Le risposte sono in italiano.

Le chiavi sono in file privati del profilo del Mac in `~/.config/jarvis-mark-v`, fuori dal repository, senza cifratura aggiuntiva. Non condivida la cartella. Per le domande ambigue sul vault, Groq riceve soltanto una sequenza filtrata di parole generiche. Il modello non ottiene il testo delle note. Le ricerche e le risposte sull’accesso usano il filesystem reale. «Guarda qui» legge il testo con Vision di macOS, dando precedenza alle righe di errore. Il confronto delle patch dispone di un conteggio locale e di una verifica specifica per la conversione in intero.

## Direzione operativa

[Profilo, limiti e prove di Mark 5](ANALISI-DIREZIONE-MARK-5.md) · [Dieci bozze per la Toscana](CAMPAGNA-TOSCANA.md)

## Groq e Tavily

La scrivania e [Jarvis Terminale](Jarvis%20Terminale.command) usano lo stesso server locale. Apri prima Jarvis. Nel Terminale scrivi una frase e premi Invio, poi usa «esci» per chiudere. Per le operazioni con anteprima e codice usa la pagina. «Stato motori» indica se le chiavi sono configurate. [Collega Groq e Tavily](Collega%20Groq%20e%20Tavily.command) le verifica e le salva nel profilo locale. Usa il piano gratuito di Groq senza fatturazione abilitata. Il controllo dei modelli disponibili non verifica la fatturazione di Groq.

- «Ciao Jarvis, che tempo fa oggi?» consulta direttamente Open-Meteo. La città predefinita è Modena. Jarvis può riutilizzare i dati meteo per un massimo di tre minuti, ricontrollando la data.
- «Proponi uno slogan per una libreria» passa a Groq, modello GPT-OSS 20B. Il programma invia il profilo pertinente e la domanda generale. Per una variante può aggiungere la precedente proposta pubblica. Per scegliere una fonte può inviare estratti pubblici con la domanda. Non allega il diario o i fascicoli. I filtri sulle parole non riconoscono tutti i possibili dati personali. Usa «senza usare internet» per tenere una richiesta sul Mac.
- «Quali sono le ultime notizie su Modena?» consulta Tavily in modalità base, previa verifica della quota gratuita. Un titolo datato indica quello che la fonte ha pubblicato. Non è una verifica indipendente della notizia. Le richieste riservate e il ragionamento sui progetti aperti restano locali e possono richiedere più tempo.
- Per WhatsApp la sintesi degli avvisi è locale, senza consumare crediti Fish Audio. Meta rende gratuite le risposte di servizio entro la [finestra di 24 ore](https://business.whatsapp.com/products/platform-pricing).

## WhatsApp personale come destinatario

Il 15 dicembre 2026 è stata collegata l’app non pubblicata **Jarvis Avvisi** del portfolio NetBay. L’autorizzazione riguarda il solo account di messaggistica di prova. L’app può gestire questo account e le relative conversazioni. Il destinatario personale è quello configurato sul Mac. Nessun servizio di produzione o metodo di pagamento è stato attivato.

- Il collegamento è attivo sul server della porta 8773. «Stato WhatsApp» verifica il mittente, indica la scadenza prevista e segnala lo stato della ricezione. Il token di sistema è rinnovabile automaticamente. Per la credenziale attiva al collaudo del 15 dicembre, la prima rotazione è prevista dal 30 gennaio 2027. La scadenza corrente è il 13 febbraio 2027. Le date cambiano a ogni rinnovo.
- [localhost.run](https://localhost.run/docs/security) inoltra gli eventi al solo ricevitore WhatsApp sul Mac e può vedere il contenuto degli eventi, inclusi testo e riferimenti ai vocali. Non espone la scrivania. Il ricevitore verifica firma Meta, account, mittente, destinatario, data e identificativo. Il servizio gratuito può cambiare indirizzo o interrompersi. Jarvis tenta di ricollegarsi. Per interrompere la ricezione imposti `JARVIS_RICEZIONE=0` e riavvii il server.
- Un messaggio al [numero di prova](https://wa.me/15556321760) aggiorna la finestra automaticamente quando arriva al ricevitore. Jarvis usa un margine di dieci minuti prima della scadenza. Nessun comando di conferma della finestra è necessario. I vocali vengono scaricati da Meta e trascritti sul Mac. Da WhatsApp si può consultare e annotare nel diario. Le azioni operative restano sulla scrivania.
- Il 15 dicembre alle 17.21 Jarvis ha ricevuto il vocale reale, lo ha trascritto, ha scritto nel diario e ha inviato una risposta vocale. Andrea ha confermato la consegna. La variante «Darby se riesce» è stata corretta in seguito e riprovata sulla scrivania. Meta ha confermato nuovamente la sottoscrizione dopo il riavvio.
- **Avvisi gratuiti**. Gli avvisi urgenti e quelli brevi sono testuali. I riepiloghi di almeno 145 caratteri possono diventare [vocali OGG/Opus](https://developers.facebook.com/documentation/business-messaging/whatsapp/messages/audio-messages) sintetizzati sul Mac. Se la finestra è chiusa gli avvisi restano locali. Non vengono inviati modelli a pagamento né ripetuti gli invii incerti.

## Rinnovo del collegamento a Meta

L’utente di sistema Jarvis Avvisi è un dipendente di NetBay. Ha accesso di test all’app e permessi parziali sul numero (lettura e messaggi). Solo Test Messaging Account ha l’accesso completo autorizzato per l’invio, che include anche gestione utenti e visibilità dei dati di pagamento per questa risorsa. Nessun acquisto e nessuna modifica dei pagamenti. Il token richiede i due permessi WhatsApp di gestione e messaggistica.

Jarvis usa il [rinnovo dei token di sistema di Meta](https://developers.facebook.com/docs/business-management-apis/system-users/install-apps-and-generate-tokens). Il server sulla porta 8773 controlla la scadenza all’avvio e ogni ora, indipendentemente dalla pausa degli avvisi. Verifica giornalmente identità, app, permessi, numero e sottoscrizione. A 14 giorni dalla scadenza richiede un token di altri 60 giorni e lo sostituisce solo se la nuova scadenza è successiva alla precedente e i controlli riescono. Un messaggio arrivato durante la rotazione conserva la sua finestra di servizio. In caso di errore il server riprova dopo un minuto, con intervalli crescenti fino a un’ora.

Il Mac deve avere accesso alla rete e Jarvis deve poter girare almeno una volta durante i 14 giorni utili al rinnovo. Se Meta revoca l’accesso o la credenziale scade prima che il server possa rinnovarla, occorre una nuova autorizzazione. Il rinnovo non prolunga la finestra gratuita delle risposte. Per le ricevute degli invii il server conserva localmente l’impronta dell’identificativo, l’ora e lo stato. Il controllo alla ricezione elimina le ricevute di oltre sette giorni.

Nel collaudo del 15 dicembre 2026 è stata anticipata la data passata al controllo, mantenendo l’ora reale del Mac. Meta ha emesso un nuovo token con scadenza successiva. Dopo l’assegnazione della risorsa di messaggistica, il messaggio di prova inviato tramite tale token ha ottenuto le ricevute di invio, consegna e lettura. Il servizio è stato riavviato e il collegamento è stato verificato nuovamente.

## Limiti e collaudo

- 290 test Python superati con rete esterna disattivata per la suite. 11 prove linguistiche e 13 di autonomia superate. Sintassi JavaScript verificata separatamente.
- Sulla 8773 la frase «Ciao Jarvis che tempo fa oggi?» è passata da un errore dopo 25,04 secondi a un bollettino in 0,65 secondi. Il comando è stato riprovato anche nella scheda della scrivania e con un audio italiano sintetico. Il microfono fisico non è stato usato.
- Nella stessa sessione una proposta creativa di Groq ha richiesto 0,45 secondi e un titolo datato con fonte da Tavily 2,44 secondi. Sono misure di singole richieste HTTP, escluse registrazione e riproduzione vocale.
- La conversione locale del riepilogo per WhatsApp è stata verificata con ffprobe in formato Opus mono a 48 kHz. Non è una prova di consegna.
- Sulla 8773 sono stati letti 536 dei 1.217 file Markdown rilevati. Il filtro ha escluso 663 file in cartelle tecniche, 15 nascosti e 3 con nomi riservati. Questa misura precede l’attivazione del diario. In seguito è stata verificata la scrittura nel vault reale con una nota temporanea, poi rimossa.
- «Cerca nel Second Brain AndreaDesign» è passata da 102.442 ms senza pannello a 2.014 ms dopo l'avvio e 352–371 ms nelle ripetizioni. I tempi riguardano la risposta HTTP, senza microfono e riproduzione.
- Sulla 8774 un promemoria di prova è comparso nel registro. Sono stati verificati anche l'annullamento dei duplicati dopo un riavvio simulato e gli errori del canale WhatsApp con risposte simulate.
- Le domande fattuali riconosciute passano dalla ricerca e restituiscono estratti con fonte o un limite esplicito. La verifica di informazioni variabili richiede fonti datate. Non è garantita la verifica universale di qualsiasi frase generata dal modello. Tavily è collegato. Per le notizie viene richiesto un titolo pertinente con data nelle ultime 24 ore.
- Le aziende sono candidati. Il controllo esclude domini già individuati nelle note o nella posta inviata locale. Non copre automaticamente alias, caselle non sincronizzate, rimbalzi e tutto lo storico Gmail. Il collaudo non ha inviato messaggi a terzi.
