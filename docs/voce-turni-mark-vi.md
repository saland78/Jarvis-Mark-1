# Jarvis Mark VI e la gestione delle pause

16 dicembre 2026 · Copia di collaudo italiana · [Schema SVG](voce-turni-mark-vi.svg)

Il Mac può sospendere la risposta mentre ascolta e riprenderla se il suono era un’esitazione. Su WhatsApp un vocale privo di parole utili termina nella coda senza avviare il router, il diario o una risposta. La versione installata sulla porta 8773 è rimasta invariata.

## Cosa ho ricavato dallo schema di Andrea

Il diagramma allegato mette al centro un modello vocale collegato ad audio, video, strumenti e livelli di ragionamento. OpenAI descrive l’ascolto e la risposta simultanei in [ChatGPT Voce](https://help.openai.com/it-it/articles/20001274-chatgpt-voice). La [pagina del prodotto](https://chatgpt.com/it-IT/features/voice/) mostra anche come consultare la trascrizione. Lo schema è un riferimento funzionale. I tre livelli disegnati non documentano l’implementazione interna di ChatGPT.

La [guida al rilevamento della voce](https://developers.openai.com/api/docs/guides/realtime-vad/) distingue il tempo di silenzio dalla probabilità che la persona abbia terminato. La [guida alle interruzioni](https://developers.openai.com/api/docs/guides/realtime-conversations/) descrive come coordinare l’audio riprodotto e la parte da annullare. Da queste indicazioni derivano due scelte locali. Una pausa può durare di più dopo una preposizione. Un’interruzione resta provvisoria finché ci sono solo indizi acustici.

Nel progetto inglese allegato, `viewer/3d.html` alle righe 2176–2252 sospende l’audio, lo riprende sui falsi allarmi e conferma il taglio quando arrivano parole. Il suo `server.py` sceglie fra servizi vocali remoti. Ho ripreso il comportamento di pausa e ripresa usando l’audio locale di Jarvis. Nessun servizio vocale esterno, account o microfono aggiuntivo. Ho lasciato invariati sia il progetto inglese sia il diagramma originale.

## Schema ASCII della copia di collaudo

```text
Mac  Parla / sveglia / interruzione     WhatsApp  vocale completo
              |                                   |
              +--------------+--------------------+
                             v
                    PCM mono 16 kHz
                   energia + spettro --------> rumore evidente: pausa
                             |
                  Parakeet / Vosk locali
                             |
            filtro esitazioni e prova del consenso
                 |                 |                |
             solo pausa      frase sospesa      turno completo
                 |                 |                |
       ripresa della voce    attesa sul Mac     router e contesto
       o coda WA chiusa      se interrotto      del canale
                                   |                |
                      altra voce? riascolta     strumenti consentiti
                      il comando completo           |
                                                 testo / voce
```

La pipeline resta a cascata con riconoscimento, elaborazione e sintesi separati. La sospensione e il riascolto avvengono nel client. Nessun modello vocale nativo full-duplex è stato attivato. La visione dello schermo e la scelta della profondità di analisi restano indipendenti dal filtro.

## Comportamento e codice

- [Filtro audio e linguistico](../pause_vocali.py). Su finestre di 40 ms controlla energia e distribuzione delle frequenze. Una porzione compatibile con il parlato preserva tutta la registrazione. Il filtro del testo conserva citazioni, dettati espliciti e unità come «3 mm». I messaggi digitati saltano questo passaggio.
- [Motore locale](../motore_stt.py), [microfono](../dettatura_locale.py) e [ingresso dei vocali](../audio_bilingue.py). Per gli assensi brevi riconosciuti da Parakeet entro un secondo viene confrontata la seconda lettura Vosk. Il controllo riguarda un insieme esplicito di espressioni. Sotto 300 ms il recupero è limitato a «no», «stop» e «basta». I controlli delle autorizzazioni restano necessari a valle.
- [Server](../server.py) e [comando Parla](../web/dettatura.js). Una pausa riconosciuta ha esito HTTP 200 con testo vuoto e indicatore `ignorato`. Il client ripristina la risposta precedente. Un file illeggibile resta un errore visibile.
- [Interruzione mentre Jarvis parla](../web/mark-v.js). Il microfono conserva i frame durante la trascrizione provvisoria. La prima lettura può iniziare dopo 1,05 secondi di silenzio invece di 1,6. Se la frase finisce ad esempio con «per» o un’esitazione, attende fino a 3,2 secondi di pausa. Se riprende la voce, la nuova registrazione include anche la prima parte e invalida l’ipotesi precedente. Sono tempi impostati per il collaudo, non misure di latenza complessiva. «Parla» resta manuale.
- [Coda WhatsApp](../ricezione_whatsapp.py). Un vocale ignorato mantiene il controllo del mittente e la deduplicazione. La coda conserva l’esito e rimuove il contenuto dell’evento. Non viene consumato il contesto. Due messaggi distinti restano due vocali distinti.

## Risultati

| Prova | Risultato osservato |
|---|---|
| Suite Python prima e dopo | 764 e 776 superati. Insiemi dei fallimenti entrambi vuoti, confronto con cmp riuscito |
| JavaScript e lingua | 15 test Node superati, di cui 7 sul turno vocale. 12 controlli di italiano superati |
| Registrazioni di Andrea, riproduzione locale | 50 Mac e 11 WhatsApp. Stessi SHA-256 e nessuna trascrizione cambiata rispetto al riferimento. Mediane di trascrizione 472 e 471 ms, esclusi trasporto Meta e generazione della risposta |
| Audio artificiale compresso | Silenzio, ronzio, fruscio, colpo e suono nasale. 10 casi ignorati su 10 fra Ogg e WebM |
| Voce sintetica Alice | Tre esitazioni isolate ignorate su entrambi gli ingressi HTTP e nella decodifica Ogg. «No» e «Confermo» conservati. Le frasi sul meteo e sulla mail arrivano senza esitazione |
| Coda e interfaccia | Nessun invio, diario o consumo della ripresa su pausa nel test con Meta simulata. Due prove dedicate ai risultati arrivati in ritardo |

Le [prove Python](../tests/test_esitazioni.py) e le [prove JavaScript](../tests/pause_vocali.mjs) coprono la logica del filtro e gli eventi del browser. I test mirati si eseguono dalla radice con l’ambiente locale di Jarvis attivo.

```sh
python -B -m unittest discover -s tests -p test_esitazioni.py
node --test tests/pause_vocali.mjs
```

## Limiti e prossima prova

Le 61 registrazioni verificano che i comandi preesistenti non cambino. Non forniscono una percentuale di riconoscimento delle esitazioni spontanee di Andrea. Una voce sintetica ha reso «ehm» come «Rim» e un’altra come «Okay». Il secondo caso è stato bloccato dalla verifica incrociata. Con Alice è stato scartato anche un vero «Okay» perché la seconda lettura era vuota. «Sì» è stato trascritto come «C» già prima della modifica. Nessuna conversione automatica di «C» in consenso. Per un assenso esplicito usare «Confermo».

La ripresa della riproduzione è stata provata con eventi audio simulati. Restano da verificare altoparlante, eco ambientale e ritardi di rete sul Mac reale. Le soglie locali non sono un classificatore semantico addestrato. Prima dell’attivazione servono prove spontanee su una pagina di collaudo e nella sola chat personale, dopo la revisione di Claude. Nessuna autorizzazione a contattare clienti.

**Prompt di ripresa**

> Leggi il canale Claude e controlla il ramo mark-vi-dialogo-italiano. Riparti da docs/voce-turni-mark-vi.md. Prova frasi interrotte, mugugni di Andrea e veri assensi brevi. Verifica che la voce riprenda nel punto giusto e che nessun falso consenso attivi azioni. Confronta gli errori con le prove precedenti. Mantieni i vocali sul Mac e non inviare nulla ai clienti.
