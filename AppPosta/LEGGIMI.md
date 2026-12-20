# Jarvis Mark e Mail sul Mac

L’app dedicata è in `~/Applications/Jarvis Mark.app`. macOS avvia il lettore e Mark all’accesso dell’utente. Il lettore opera sul Mac senza ascoltare porte di rete. Il servizio principale resta su 127.0.0.1, porta 8773.

## Abilitazione

In Impostazioni di Sistema → Privacy e sicurezza → Accesso completo al disco, aggiungi **Jarvis Mark.app** dalla cartella Applicazioni dell’utente e attiva l’interruttore. Nella finestra di scelta puoi premere ⇧⌘G e inserire `~/Applications`. Se macOS chiede di chiudere e riaprire l’app, accetta. Non serve concedere il permesso a Python, Terminale o altri interpreti.

L’autorizzazione di macOS è ampia. Il lettore nativo limita le operazioni agli archivi locali di Accounts e Mail. Per revocarla disattiva l’interruttore della sola app.

## Funzionamento

La firma locale è ad hoc. Se ricompili l’app potrebbe essere necessario autorizzarla di nuovo. Il servizio `it.andreadesign.jarvis-mark.posta` accetta solo il processo registrato come `it.andreadesign.jarvis-mark`. Il canale è un socket Unix nella cartella privata dell’utente. Le interrogazioni consentite sono compilate in Letture.h. Il codice non esegue Python né carica script per interrogare Mail. I messaggi originali sono letti su richiesta per identificativo. La conferma dell’invio rimane nel flusso di Mark.

Per la manutenzione, dalla radice del progetto usa il Python del progetto per AppPosta/genera.py prima di una nuova compilazione. AppPosta/installa.py è per una prima installazione, non sovrascrive un’app o un servizio già presenti.

La diagnostica è disponibile sulla scrivania di Mark nella voce Posta. Verifica che indichi «indice locale». Un controllo lanciato dal terminale da solo non prova che il servizio in background sia autorizzato.
