# Jarvis Mark

Apri **Apri Jarvis Mark.command** sulla Scrivania. L'interfaccia è su [127.0.0.1:8773](http://127.0.0.1:8773/). Con **Stato Mark** vedi esempi di comandi. Il nome delle cartelle tecniche resta quello della copia originale per mantenere validi i percorsi della memoria e dei modelli.

## Come lavora

| Livello | Responsabilità | Modulo |
| --- | --- | --- |
| Personalità | Adatta ascolto e formulazione alla richiesta | [personalita.py](jarvis_vi/personalita.py) |
| Comprensione | Riconosce il bisogno e gli indizi linguistici | [comprensione.py](jarvis_vi/comprensione.py) |
| Contesto | Recupera il filo pertinente e chiede chiarimenti in caso di ambiguità | [contesto.py](jarvis_vi/contesto.py) |
| Ragionamento | Confronta alternative e prepara un piano | [ragionamento.py](jarvis_vi/ragionamento.py) |
| Operatività | Decide quando fermarsi, chiarire o passare agli strumenti | [operativita.py](jarvis_vi/operativita.py) |
| Apprendimento | Propone, registra e revoca preferenze nel relativo contesto | [apprendimento.py](jarvis_vi/apprendimento.py) |

Modifica [REGOLE-JARVIS.md](REGOLE-JARVIS.md) nella sezione **Le mie regole**. Chiedi **Mostrami le regole di Jarvis** per controllare cosa ha riconosciuto. La voce originale è Nicola, sintetizzata sul Mac.

## Quali informazioni recupera

- [connected_tools.py](jarvis_vi/connected_tools.py) assegna ad ogni modulo gli ingressi ammessi e i campi che può restituire. [assist.py](jarvis_vi/assist.py) separa l’analisi di mercato, il preventivo, il fascicolo e la bozza. Prova **Riprendiamo l’analisi di mercato** oppure **Riprendi l’ultima bozza**. I contesti della scrivania e di WhatsApp restano distinti.
- Per le ricerche aziendali [fonti_vault.py](fonti_vault.py) usa la tabella di CLAUDE.md e la ricerca mirata nel Second Brain. [deals.py](jarvis_vi/deals.py) tratta i preventivi e [missions.py](jarvis_vi/missions.py) segue le analisi di mercato. Le fonti esterne e la memoria non concedono permessi.
- La cronologia resta nel database locale configurato nel progetto. Per aggiungere una funzione, mantieni i confini di ingresso e uscita in connected_tools e aggiungi una prova di isolamento in tests.

## Filo della chat

Su WhatsApp **Ciao Mark** è un saluto. **Stato Mark** mostra i comandi direttamente nella chat. Per 15 minuti Mark conserva sul Mac il tipo di passaggio più recente per profilo e progetto, separato da bozze e attività. Il promemoria di contesto entra in memoria solo dopo l’accettazione della risposta da parte di Meta. Non contiene il testo della chat. Un sollecito come **Sto aspettando** può recuperare la domanda aperta senza compilare campi o confermare operazioni.

## Invii

Apple Mail usa il mittente aziendale con anteprima e conferma sul Mac. Per lo SdI si esporta il file XML, da controllare e trasmettere sul portale dell’Agenzia delle Entrate. Per provare WhatsApp invia **Ciao Mark** dal numero personale autorizzato al numero di prova Meta. Mark risponde direttamente nella tua chat verificata, anche ai vocali. Se cambia il profilo autorizzato, l’automatismo si blocca. Per i promemoria e gli avvisi proattivi resta la conferma **Invia questo messaggio** sul Mac. Le risposte in chat non autorizzano azioni esterne.
