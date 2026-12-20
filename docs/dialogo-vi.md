# Jarvis Mark VI · Dialogo in italiano

Questa è una copia di prova sul ramo `mark-vi-dialogo-italiano`. L'installazione in uso, il collegamento Meta e il progetto inglese restano separati. La copia non contiene le credenziali della produzione. I dati e le cifre seguenti appartengono allo scenario di prova.

## Una prova di due minuti

1. Chiedere «Preventivo SEO» e indicare il nome di un cliente fittizio presente nell'archivio di prova.
2. Scegliere «Direi il primo, grazie». La domanda successiva riguarda la durata.
3. Interrompere con «Che tempo fa domani a Modena?», poi «Bene, torniamo a quello di prima». Jarvis deve riprendere la stessa proposta.
4. Chiedere «E se fossero dodici mesi?». Il calcolo è un'ipotesi. La bozza resta invariata.
5. Dire «Facciamo sei» e poi «E in totale?». Un canone di partenza di 600 euro dà un totale di partenza di 3.600 euro. Una durata minima scritta nel listino resta vincolante.
6. Provare «Come stai?» e «Sono stanco». L'ironia è riservata alla conversazione personale leggera. Nessuna battuta viene aggiunta ai testi del cliente.

## Dove si trova il contesto

- `vi_dialoghi.py` conserva in SQLite i riferimenti ai lavori interrotti per canale, profilo e progetto. La tabella `vi_sospesi` non contiene copie dei messaggi. «Ripartiamo da zero» toglie i riferimenti in quello spazio e mantiene lo storico.
- `server.py` apre lo spazio già autorizzato. `dialogo_vi.py` interpreta alcune risposte brevi in italiano in base alla domanda aperta. Su WhatsApp una citazione esplicita ha priorità. La selezione è registrata dopo la risposta accettata.
- `preventivi_vault.py` conserva la provenienza del canone del pacchetto e distingue un importo dettato da quello di listino. Le simulazioni usano i dati della bozza, senza rivalutare automaticamente vecchi accordi. Una vecchia bozza senza provenienza va verificata. Non vengono suggeriti sconti.
- La ripresa riapre dati e bozze. Non riesegue comandi, non ripristina permessi e non invia nulla. Le due conversazioni restano distinte anche con lo stesso cliente.

## Come ripetere i controlli

Dalla copia sul Mac, con l'ambiente Python locale già disponibile e senza configurare credenziali, eseguire

```sh
export PYTHONPATH="$PWD/.venv/mark-v:$PWD:$PWD/.venv"
PY=/Users/mac/Desktop/Documenti/jarvis-base/.venv/bin/python
"$PY" -B -m unittest discover -s tests -p test_dialogo_vi.py
fase=controllo "$PY" -B .venv/sttqa/suite.py
node --test tests/alias_mac.mjs tests/scrittura_mac.mjs
```

La copia parte dal commit `432342d` con i moduli locali già presenti sul Mac, inclusi quelli non tracciati. I soli commit del ramo non costituiscono un pacchetto installabile su un altro computer. Il collaudo usa il percorso HTTP sul Mac e la coda WhatsApp con il trasporto Meta simulato. Il riconoscimento audio è stato provato su voce sintetica locale. Nessuna prova sulla linea reale o dal microfono di Andrea.
