# Direzione commerciale sul Mac

[Apri il CRM](http://127.0.0.1:8773/crm.html) · [Scrivania di Jarvis](http://127.0.0.1:8773/) · [Sentinella](GUIDA-SENTINELLA.md)

## Uso quotidiano

1. Apri **Scadenze** per vedere azioni, offerte e consegne scadute o previste da oggi fino al sesto giorno successivo. Verifica la nota originale e l’ultimo scambio prima di decidere come procedere. Una data calcolata dalla validità dell’offerta è indicativa.
2. In **Relazioni**, cerca per nome, indirizzo o dominio. Apri la scheda per correggere i recapiti, indicare il canale di acquisizione, scegliere la fase e fissare la prossima azione. Per un contatto nuovo usa **Nuova scheda**. Puoi indicare più indirizzi separati da virgole.
3. Per registrare un risultato, apri **Registra attività, esito e tempo impiegato**. Compila la nota, la data, il canale effettivo, l’esito e il tempo commerciale in ore decimali. Per mezz’ora indica 0,5. Premi **Salva sul Mac**. Non inserire chiavi o password. L’attività entra nello storico, la fase si cambia separatamente.
4. Per un incarico scegli **Aggiungi commessa**. Indica compenso e costi diretti sulla stessa base, ore previste, ore già svolte, stima delle ore ancora necessarie e data di consegna. Per un costo sicuramente nullo scrivi 0. Un campo vuoto esprime un dato sconosciuto. Le ore svolte sono il totale aggiornato, non le sole ore dell’ultima giornata.
5. In **Canali**, valuta i risultati dichiarati. Un suggerimento prepara il campo prossima azione della scheda scelta. Controlla il testo, scegli una data e salva solo se lo condividi. Con **Annulla** il suggerimento resta fuori dal registro.

Nessun pulsante del CRM invia messaggi, crea bozze in Gmail, modifica eventi o contatta clienti. Le fasi conclusa, persa ed esclusa rimuovono la prossima azione commerciale. Le consegne di commesse ancora in corso rimangono visibili. Le nuove ricerche tengono conto dei domini aziendali censiti, inclusi quelli esclusi e quelli già presenti nella posta inviata. Un nominativo privo di dominio aziendale può sfuggire al controllo. Una casella condivisa come Gmail non viene esclusa per intero.

## Cosa chiedere a Jarvis

| Comando | Risultato sul Mac |
|---|---|
| Mostrami il CRM | Elenco delle schede, fase e storico disponibile |
| CRM di seguito dal nome | Stato della scheda, ultimo scambio e riferimenti ai preventivi |
| Mostrami i clienti persi | Trattative chiuse come perse e senza solleciti |
| Scadenze commerciali | Verifiche ordinate per data nella vista Scadenze |
| Mostrami le commesse | Ore residue note, resa stimata o effettiva e carico |
| Risultati per canale | Risposte utili, appuntamenti, offerte accettate e suggerimenti |
| Aggiorna il CRM | Rilettura delle fonti locali |

La chat consulta. Le modifiche avvengono nella schermata CRM. I comandi diretti del CRM su WhatsApp restituiscono una sintesi senza l’elenco clienti. Il resoconto del primo avvio e la sentinella comprendono il riepilogo commerciale. I nuovi avvisi del CRM sono locali. La sentinella rilegge le fonti circa ogni due minuti mentre è attiva e il Mac è sveglio. Per aggiornare una scheda aperta premi **Aggiorna**.

## Criteri e limiti

- **Posta.** Jarvis usa Gmail e la casella professionale di AndreaDesign configurate in JARVIS_CRM_GMAIL e JARVIS_CRM_IMAP. Per Gmail usa Tutti i messaggi e le etichette della casella selezionata. Per la casella professionale consulta In arrivo, Inviata e Archivio. Bozze, cestino e spam restano esclusi. Le copie con lo stesso identificativo Mail contano una volta per scheda nel totale. Una fonte mancante lascia visibili le altre con un avviso di copertura parziale. Le ricerche di nuovi contatti vengono sospese se manca una fonte configurata. La lettura dell’indice è in sola lettura e dipende dall’aggiornamento di Mail. Il filtro dei messaggi automatici è euristico. L’indirizzo preciso prevale sul dominio aziendale univoco. I conteggi per dominio potrebbero includere altri interlocutori della stessa organizzazione. Le corrispondenze ambigue restano da verificare. Sono visibili fino a 12 scambi per scheda e 20 possibili richieste recenti non associate. Il CRM non archivia corpi, oggetti o allegati. I controlli generali della posta già presenti in Jarvis rimangono distinti.
- **Obsidian.** La fonte iniziale sono le schede cliente e lead in projects/clienti e projects/prospect, nella cartella del soggetto o in 00-anagrafica. I preventivi provengono da 02-preventivi-e-accordi. Le correzioni locali ai singoli campi prevalgono sugli stessi campi della fonte, salvo la chiusura esplicita di una trattativa in Obsidian. Con il campo status impostato a persa nella nota, la fase rimane chiusa e le precedenti azioni commerciali restano sospese. La riapertura richiede prima una modifica della nota. Nessun rifiuto esplicito viene dedotto dal silenzio. Il nome del file identifica la scheda. Una rinomina richiede una verifica dei collegamenti. Le sette voci storiche trovate nel registro del fatturato 2026 sono riferimenti da riconciliare.
- **Scrittura.** Modifiche e revisioni risiedono nel database privato di Jarvis sul Mac. La nota workspace/Jarvis/jarvis-crm.md è un riepilogo collegato al diario e alle fonti. Le anagrafiche originali restano intatte. Scrivi liberamente dopo il blocco gestito, nella sezione Appunti personali. Se modifichi il blocco generato la pubblicazione si sospende per proteggere il testo. Conserva una copia delle modifiche, ripristina il blocco originale e premi Aggiorna. Il riepilogo è sintetico e non sostituisce un backup del database.
- **Redditività.** Margine diretto uguale a compenso meno costi diretti, prima di imposte, costi fissi e remunerazione del proprio lavoro. La resa divide il margine per le ore previste in stima, per le ore svolte più quelle residue in corso, per le ore effettive a conclusione. Senza stima residua si usa il piano solo se le ore svolte sono note e inferiori alle previste. Allarme sotto 30 €/ora. Una resa di 30 €/ora è in soglia.
- **Capacità.** Fuso di Roma, lunedì–venerdì 9–13 e 14–18. Il calcolo sottrae gli impegni locali disponibili, incluso il calendario Google principale, unendo le sovrapposizioni. Sono esclusi compleanni, iscrizioni e appuntamenti annullati. Un evento a giornata intera occupa le ore lavorative. Assenze, festività e attività non registrate possono ridurre il tempo effettivo. Il confronto verifica le ore note delle commesse in corso entro ogni consegna. A calendario non verificabile la disponibilità resta indeterminata.
- **Risultati.** Gli esiti sono conteggi cumulativi per attività registrata. Le email ricevute non alimentano automaticamente i risultati. Un valore zero significa che nessun esito è stato registrato. Le ore commerciali restano distinte dalle ore di esecuzione della commessa.

## Estensione alla posta professionale del 15 dicembre 2026

Il collaudo dopo il riavvio ha verificato entrambe le caselle, 133 associazioni su 16 schede e due trattative perse. Verificati anche la vista filtrata, gli scambi per indirizzo, l’assenza di solleciti e la conservazione dei collegamenti in Obsidian. Nessun messaggio ai clienti. Sono passati 348 test Python, inclusi 29 relativi al CRM, oltre a 11 prove di italiano e 13 di autonomia. Il validatore ha contato 591 note e le stesse segnalazioni di prima.

## Collaudo iniziale del 15 dicembre 2026

Sul ramo mark-v-prototipo sono passati 342 test Python, inclusi 23 sul CRM, 11 controlli di italiano e 13 di autonomia. Sintassi JavaScript e verifica delle differenze Git riuscite. Sulla 8774 sono stati provati creazione, modifica, rilettura con un processo distinto, conflitti tra revisioni, richiesta da origine esterna respinta e salvataggio di una proposta nel browser. Su una commessa simulata di 1.800 € con costi di 300 € e 32 ore complessive, la resa è stata di 46,88 €/ora. La prova dell’allarme a 50 €/ora usava solo l’archivio temporaneo.

Sulla 8773, dopo il riavvio, sono stati verificati nel browser i conteggi, le due scadenze, le preferenze e la disponibilità. Un controllo diretto in Gmail ha confermato un campione di tre messaggi. Le altre associazioni dipendono dall’indice locale. Il validatore di Obsidian ha analizzato una nota aggiuntiva senza nuove segnalazioni rispetto ai 3.029 problemi preesistenti. La ricezione WhatsApp e la sottoscrizione Meta sono risultate attive. Nessun messaggio di prova a clienti.
