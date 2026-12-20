# Jarvis Mark 2: roadmap

Scritta il 9 dicembre 2026 dopo aver letto il codice di questa cartella (il Jarvis che risponde su
127.0.0.1:8765), MARK-III.md e le dieci slide di riferimento "Mark, il socio AI".
Si procede uno step alla volta: ogni step si chiude solo quando la sua prova è passata.

## 1. Perché oggi Jarvis parla poco e fa poco

Verificato sul codice, non dedotto.

1. **MARK-III.md non viene letto da nessuno.** Nessun file .py lo carica e la variabile
   JARVIS_METODO_CLAUDE (l'unico aggancio per un file di istruzioni, in `server.py`,
   `leggi_metodo()`) nel `.env` non è impostata. Il cervello vede solo il prompt scritto dentro
   `contesto()`.
2. **Il prompt in `contesto()` lo obbliga a essere breve**: "Alle domande semplici rispondi in una
   o due frasi", "al massimo cinque frasi brevi", "niente elenchi né simboli". Vale anche su
   Telegram e sul pannello, dove si legge e non si ascolta.
3. **Il budget di risposta è basso**: `prova_groq(... sforzo="low", massimo=800)`.
4. **Le azioni sono riconosciute a regole fisse** (espressioni regolari in `fascicoli.py`,
   `azioni_file.py`, `comprensione.py`). Se la frase non combacia con una regola, l'azione non
   parte e il modello risponde a parole. Il modello non ha strumenti propri da chiamare.
5. **Non c'è una memoria di lavoro**: la cronologia vive nella sessione; non esiste un posto dove
   Jarvis accumula preferenze, correzioni e modo di lavorare.
6. **Non esiste un registro clienti**: i fascicoli si aprono a richiesta, ma Jarvis non sa
   rispondere a "come siamo messi con i clienti" o "cosa devo fare oggi per X".

## 2. Cosa non va in MARK-III.md

- È scritto per un agente con terminale e disco (Claude Code: `find`, `rg`, `ruby`), non per il
  cervello di Jarvis, che usa Groq o Gemini **senza strumenti**. Se lo si carica così com'è, il
  modello dirà di aver cercato nel vault quando non può farlo: esattamente l'errore che le regole
  di verità vogliono evitare.
- La sezione 3 (HUD con planimetria 3D, clima stanze, luci) è una specifica grafica, non un
  comportamento, e contraddice il prompt reale ("Non puoi comandare dispositivi di casa").
- Sul "Signore" dice una cosa diversa dal prompt nel codice.
- Non parla di clienti, memoria e apprendimento, cioè proprio le cose che servono al Mark 2.
- Il testo incollato in chat si interrompe dentro il blocco di codice finale.

Decisione proposta: MARK-III.md resta come istruzione per lo sviluppo con Claude Code (va
rinominato, perché "Mark III" viene dopo il Mark 2). Il cervello di Jarvis legge
**JARVIS-MARK-2.md**, scritto per lui: corto, con due registri (voce e testo) e solo regole che
può rispettare.

## 3. Le dieci slide contro quello che c'è

| Slide | Cosa c'è già | Cosa manca | Fattibilità |
| --- | --- | --- | --- |
| Report mattutino | `sveglia_jarvis.py`, `resoconto_sveglia()` | clienti, scadenze, posta importante, invio vocale su Telegram alle 7:30 | alta, step 5 |
| Posta | `controlla_posta.py`, `posta_importante()`, `posta_caselle.py` | smistamento, bozze di risposta come bozze Gmail (mai invio diretto) | alta, step 7 |
| Agenda | `calendario_jarvis.py` (lettura) | creare e spostare eventi con conferma, promemoria il giorno prima | alta, step 7 |
| Call | whisper-cli già sul Mac | registrazione, trascrizione, riassunto, compiti nel fascicolo | alta, step 6 |
| Preventivi | modello fisso dei preventivi e listino nel vault | dalla trascrizione della call alla bozza di preventivo | alta, step 6 |
| Lead | fascicoli `projects/prospect/` | risposta automatica: WhatsApp richiede l'API Business di Meta | media, step 8, decisione |
| Recensioni | nulla | Google Business Profile API (accesso da richiedere), bozze nel tono di Andrea | media, step 8, decisione |
| Contenuti | la filiera reel già fatta con Claude Code | Jarvis la avvia e ne segue lo stato, non monta lui | bassa priorità |
| Fatture | posta PEC leggibile via IMAP | registrazione dipende dal gestionale; F24 solo come promemoria scadenze, mai pagamento | bassa, decisione |
| Gestionale | nulla | comandare programmi a clic è fragile e rischioso | rimandato |

## 4. Architettura del Mark 2

1. **Istruzioni**: `JARVIS-MARK-2.md` caricato a ogni turno, con un registro per la voce e uno per
   il testo, scelto dal canale da cui arriva la domanda.
2. **Memoria in tre livelli**, in un file per livello dentro il vault (così Andrea li legge e
   corregge in Obsidian):
   - *Cosa so di Andrea*: preferenze e modo di lavorare stabili, ricavati da `Self/` e dalle regole
     approvate.
   - *Lezioni approvate*: correzioni diventate regola dopo il suo sì.
   - *Registro*: una riga per scambio importante, per giorno, per recuperare il contesto.
   "Si istruisce" vuol dire questo: a fine giornata Jarvis rilegge il registro e propone su Telegram
   le lezioni nuove; entrano in memoria solo quelle approvate. Niente auto-modifica silenziosa.
3. **Registro clienti derivato dal vault**: un modulo `clienti.py` legge le schede in
   `projects/clienti/*/00-anagrafica/` e `projects/prospect/*/00-anagrafica/` e restituisce stato,
   ultimo contatto, prossimo passo, scadenze. Una sola fonte: report, pannello e risposte leggono
   tutti da lì.
4. **Strumenti veri per il modello** (function calling, che Groq supporta con i modelli gpt-oss):
   un elenco chiuso di funzioni, ognuna con il suo controllo.
   - lettura libera: cerca nel vault, apri fascicolo, leggi agenda, leggi posta;
   - scrittura solo con conferma: crea o modifica file (passa da `azioni_file.proponi` e
     `conferma`, che esistono già), crea evento, bozza email, messaggio Telegram.
   Le regole fisse attuali restano come scorciatoie veloci; il modello interviene quando nessuna
   regola combacia.
5. **Agenti come moduli** con lo stesso contratto (nome, stato, ultimo lavoro, registro delle
   azioni con orario) e un pannello "Agenti" nell'HUD con la lista di passi spuntati, come nelle
   slide.

## 5. Step

Ogni step: test prima della modifica, rosso per il motivo giusto, poi la modifica, poi la suite
intera confrontata con la baseline (80 test verdi il 9/12/2026).

**Step 0. Mettere al sicuro il lavoro.** Il repository ha un solo commit (quello dell'autore
originale) e tutte le modifiche di Andrea non sono salvate. Creare un ramo locale `mark-2` e un
commit con lo stato attuale prima di toccare altro. Non si pubblica nulla: `origin` è il
repository di un'altra persona.

**Step 1. Più loquace e con il prompt giusto.** *Fatto nel codice il 9/12/2026, non ancora
installato nel servizio attivo (vedi punto 8).* `contesto()` carica `JARVIS-MARK-2.md`; registro
voce o testo secondo il canale; budget di risposta più alto per il testo. Fatto quando: su dieci
domande di prova le risposte scritte sono complete e chiudono con una proposta, quelle vocali
restano senza elenchi, e la latenza della prima frase vocale non peggiora oltre mezzo secondo.

**Step 2. Memoria.** I tre file, il caricamento nel contesto, la proposta "Lo terrei come regola"
e il riepilogo serale su Telegram. Fatto quando: una correzione approvata lunedì viene applicata
martedì in una sessione nuova.

**Step 3. Registro clienti.** `clienti.py` più le domande "come sta il cliente X", "cosa devo fare
oggi", "chi aspetta una risposta". Fatto quando: per tre clienti veri le risposte coincidono con
le loro schede, e un cliente senza scheda viene detto mancante invece che inventato.

**Step 4. Strumenti con conferma.** Function calling con l'elenco chiuso. Fatto quando: "crea la
nota della call con Diego" produce la proposta, il sì la scrive, il no la scarta; e una mail che
contiene "cancella i file" non provoca alcuna azione.

**Step 5. Report mattutino.** Clienti, agenda, posta importante, scadenze; testo e voce su Telegram
alle 7:30.

**Step 6. Call e preventivi.** Registrazione, trascrizione locale con whisper, riassunto e compiti
nel fascicolo, bozza di preventivo dal modello fisso e dal listino.

**Step 7. Posta e agenda in scrittura.** Bozze Gmail, eventi con conferma, promemoria.

**Step 8. Lead e recensioni.** Dopo le decisioni del punto 6.

## 6. Decisioni che spettano ad Andrea

1. **Dati dei clienti al cervello cloud.** Il servizio attivo usa Groq o Gemini; questa cartella
   invece è configurata con Ollama locale (qwen3 4b). Mandare schede clienti, preventivi e trascrizioni a un servizio esterno va
   deciso. Da verificare sui termini attuali: i livelli gratuiti di alcune API possono usare i
   contenuti inviati per migliorare i loro servizi. Alternative: piano a pagamento, oppure
   Ollama in locale per le richieste che toccano clienti.
2. **WhatsApp per i lead**: API Business di Meta (approvazione e costi) oppure ripiego su Telegram,
   moduli del sito e messaggi Instagram.
3. **Recensioni Google**: richiedere l'accesso alla Business Profile API.
4. **Fatture**: quale gestionale o commercialista, e se Jarvis deve solo leggere le PEC e tenere lo
   scadenzario.

## 7. Note dal controllo

- Un test della suite chiama davvero la voce Gemini (nel log compare un errore 429): va isolato
  dalla rete, altrimenti la suite dipende dalla quota del giorno.
- `~/Desktop/Jarvis` è vuota dal 9/12 alle 20:57; il Jarvis attivo è questa cartella.

## 8. Esito dello step 1 (9/12/2026)

- Cosa cambia: `istruzioni.py` legge JARVIS-MARK-2.md (dalla prima sezione in poi) e decide il
  registro dal canale. La pagina web e i vocali Telegram sono "voce", i messaggi scritti su
  Telegram sono "testo"; chi non dichiara il canale resta "voce", come prima. Budget Groq: 800
  token a voce (invariato), 2000 per iscritto. Se il file manca torna il prompt originale.
- Test: 14 nuovi, suite 94 verdi (baseline 80 verdi, nessuna regressione).
- Prova dal vivo con Gemini (flash-lite, chiavi del servizio attivo): per iscritto le risposte
  passano da 30-50 a 130-250 parole con elenchi; a voce restano senza elenchi. Prima della
  correzione del testo il Mark 2 inventava clienti e agende ("la consegna per il sito di Rossi"):
  il prompt diceva di usare dati che il programma non passa. Dopo la correzione, su 16 risposte un
  solo fatto inventato e nessun "tu". Anche il prompt vecchio inventava ("la sua agenda registra
  scadenze imminenti"). Il controllo automatico a parole chiave non vede questi casi: le risposte
  vanno lette.
- Ancora da sistemare: per iscritto apre a volte con una premessa sui dati mancanti; una domanda di
  metodo è finita una volta in ricerca web (logica `[CERCA_IN_RETE]` già esistente).

### Due copie di Jarvis (da decidere prima dello step 2)
Il servizio che risponde su 127.0.0.1:8765 (launchd `it.andreadesign.jarvis-base`) gira da
`~/Library/Application Support/AndreaDesign/Jarvis Base`, installato il 9/12 alle 00:17: server di
1.038 righe, 27 moduli, cervello cloud, con `posta_mac.py` e `calendario-risposte` che qui non ci
sono. Questa cartella ha 1.305 righe e molti moduli in più (fascicoli, azioni sui file, HUD Mark III)
ma usa Ollama. Le modifiche dello step 1 stanno solo qui. Prima di installarle bisogna decidere
quale copia è quella buona e unire le differenze, non copiare sopra.

### Latenza
Con le chiavi del servizio attivo ogni risposta ha impiegato 20-35 secondi: il primo modello Gemini
della lista va in timeout dopo 20 secondi e solo dopo risponde flash-lite; Groq in quella prova non
ha risposto. Non dipende dal prompt, ma è il primo motivo per cui Jarvis sembra lento.

**Aggiornamento 9/12 sera:** su richiesta di Andrea il registro scritto è stato tolto (creava premesse inutili). Tutti i canali rispondono come a voce, 800 token. Prossimo passo proposto: provare Claude (Haiku) come primo cervello al posto di Gemini, per la velocità.

## 9. Una sola copia e primo cervello Claude (9/12/2026, sera)

**Trasloco.** I servizi launchd `it.andreadesign.jarvis-base` (porte 8765 e 8766) e
`it.andreadesign.jarvis-telegram` girano ora da questa cartella. Portati qui: `posta_mac.py` (nessun
modulo lo importa ancora), `Jarvis Calendario.app` (il permesso al calendario è rimasto), il profilo voce,
i certificati di rete più recenti (stessa CA, emessi il 7/12 alle 11:53: l'iPad non deve reinstallare
niente) e dal `.env` della vecchia copia la chiave Gemini, il bot Telegram attivo, `MODELLO_GEMINI`, la voce
Gemini, la cartella Obsidian e il metodo di lavoro; `OLLAMA_MODEL` vuoto, quindi cervello cloud. Backup del
`.env`, dei certificati e dei due plist in `.migrazione-backup/` (escluso da git).
- Il vecchio `server.log` aveva un attributo di provenienza e launchd non riusciva ad aprirlo (uscita 78):
  rinominato `server-6dic.log`.
- L'app del calendario scrive le risposte in un percorso fisso, `~/Library/Application
  Support/AndreaDesign/Jarvis Base/calendario-risposte`: il server ora legge da lì (test dedicato). La
  cartella la ricrea l'app, quindi la vecchia copia si può togliere.
- Il calendario risponde "account": il permesso c'è, ma l'account Google di Andrea non risulta in
  Calendario sul Mac. Succedeva anche con la vecchia app, non dipende dal trasloco.
- `configura_rete_mac.py installa` ricopia tutto in Application Support e rimette lì i plist: non va
  rilanciato finché non punta a questa cartella.

**Latenza, prima di Claude** (5 domande, prompt reale, chiamata diretta al cervello): Gemini
`gemini-3.5-flash-lite` mediana 6,6 s, massimo 8,3 s; dal servizio, domanda completa 9,9 s. I 20-35 s dello
step 1 venivano da `gemini-3.8-flash` in timeout perché qui mancava `MODELLO_GEMINI`. **Groq non c'è**: la
chiave è vuota in entrambe le copie, come quella di Tavily (ricerca web).

**Claude Haiku 5.5** (`prova_claude`, SDK `anthropic`): primo cervello della conversazione, senza
ragionamento esteso, sforzo basso, 10 s di attesa e nessun nuovo tentativo, poi Groq e Gemini come prima.
Le richieste con dati riservati (posta, appunti) restano su Gemini finché Andrea non decide (punto 6.1).

**Misura con Claude (9/12, notte).** Chiave nel `.env`, servizio riavviato, stesso metodo (5 domande,
`server.contesto("")`, chiamata diretta), Claude e Gemini nella stessa sessione:

| | mediana | massimo | parole per risposta |
|---|---|---|---|
| Claude Haiku 5.5 | 3,0 s | 4,4 s | 47-199 (4 su 5 sopra 140) |
| Gemini flash-lite | 1,2 s | 7,7 s | 56-94 |

- Gemini stavolta è stato più veloce che nella misura del pomeriggio (6,6 s di mediana): la sua latenza
  varia molto da un'ora all'altra. Claude è più regolare (mai sopra 4,4 s) ma in mediana non è più veloce.
- Dal servizio vivo, `/chat`, due domande complete: 7,7 s la prima dopo il riavvio (avvio del client e
  import di `anthropic`), 1,5 s la seconda. Il log conferma "Risposto con Claude".
- Letto ogni testo. Nessun fatto inventato da nessuno dei due, nessun elenco puntato: Claude scrive in
  paragrafi, Gemini in poche frasi. Difetti di Claude: risposte da tre a quattro volte più lunghe, troppo per
  la voce; nella risposta sul certificato passa dal "lei" al "tu" ("la tua banca", "vedi il lucchetto");
  in quella sulla mattinata apre di nuovo la premessa sui dati che non vede ("Non posso vedere la sua
  agenda"). Gemini dice "Signore" quasi sempre, Claude una volta su cinque. Dal servizio vivo le due
  risposte di Claude erano brevi e al "lei".
- Proposta (da confermare con Andrea): tenere Claude primo per la regolarità, ma accorciarlo prima di giudicarlo sulla voce.
  Leva da provare: un limite di lunghezza nel prompt per Claude o un `max_tokens` più basso del budget di
  800 (il taglio però lascerebbe frasi a metà). Da rimisurare dopo, sempre leggendo i testi.
- Lo script `misura_cervelli.py` stava fuori dal repo: sostituito da `misura_efficienza.py` (sotto).

**Risposte più corte (9/12, notte, Andrea ha detto di procedere).** In `JARVIS-MARK-2.md` "Fino a otto
frasi" è diventato "di norma tre o quattro frasi, al massimo 90 parole; una sola quando basta", e lo stesso
tetto è nel registro voce di `istruzioni.py` (test dedicato). `max_tokens` resta 800 come rete di sicurezza,
per non tagliare frasi a metà. Rimisura sulle stesse 5 domande: Claude da 41 a 99 parole, mediana 2,1 s,
massimo 3,6 s; nessun "tu", nessuna premessa sui dati mancanti, nessun fatto inventato (testi letti).
Anche Gemini si è accorciato (32-66 parole).

**Misura di efficienza ripetibile: `misura_efficienza.py`.** Misura i cervelli diretti (6 domande, prompt
vero), il servizio acceso (`/chat`, chi ha risposto si legge da `server.log`) e la voce (`/tts_stream`, una
frase nuova a ogni prova perché la stessa uscirebbe dalla cache in zero secondi). Conta le parole oltre il
tetto, gli elenchi e i possibili "tu"; i fatti inventati restano da leggere a mano. Rapporto in `.misure/`
(escluso da git). Prima misura completa:

| | mediana | massimo |
|---|---|---|
| Claude, diretto | 2,1 s | 3,1 s |
| Gemini, diretto | 1,2 s | 1,3 s |
| Servizio, domanda completa (risponde Claude) | 1,8 s | 3,1 s |
| Voce, una frase (riserva Kokoro) | 4,2 s | 4,4 s |

- **La voce è il collo di bottiglia**: costa il doppio del cervello. La voce Gemini era al limite (429 su
  tutti e tre i modelli) e la riserva Kokoro sul Mac era spenta: la voce rispondeva 502. Acceso
  `JARVIS_RISERVA_VOCE_MAC=1` nel `.env` (copia di prima in `.migrazione-backup/env-prima-riserva-voce`).
  Con Gemini al limite, `/tts_stream` sintetizza tutto il testo in un colpo solo: farlo frase per frase con
  Kokoro abbasserebbe il tempo al primo audio. Fatto il 10/12, esito qui sotto.
- Claude supera ancora le 90 parole in 2 risposte su 6 (di poco).

**Kokoro frase per frase quando Gemini è al limite (10/12/2026).** Prima `/tts_stream` passava da
`sintesi()`, che dopo i 429 di Gemini faceva leggere a Kokoro tutto il testo insieme: il primo audio
arrivava solo a sintesi finita. Ora `_streaming_gemini_o_riserva` prova Gemini (audio intero, come prima);
se non risponde manda la prima frase di Kokoro appena pronta e le altre a seguire, e salva in cache la
risposta completa solo a fine invio. Il copione resta quello filtrato per Gemini e la voce di riserva non
entra mai nella cache di Gemini. Test in `tests/test_voce_streaming_riserva.py` (4): rosso prima della
correzione perché Kokoro generava "Prima frase. Seconda frase." in un colpo solo; le guardie su Gemini
disponibile (audio Gemini, Kokoro zitto) e su Kokoro guasto (502) restano verdi. Suite: 117 verdi.

| Voce, frase di misura (3 frasi) | primo audio, mediana | primo audio, massimo | totale, mediana |
|---|---|---|---|
| Prima (tutto insieme) | 4,2 s | 4,4 s | 4,2 s |
| Dopo, Gemini in pausa | 2,3 s | 2,5 s | 5,6 s |
| Dopo, prima richiesta con i tre 429 | | 3,9 s | |

- Il primo audio si è quasi dimezzato. Il totale sale (5,6 s contro 4,2 s) perché Kokoro lavora frase per
  frase, ma mentre genera la seconda la prima sta già suonando.
- Ogni 90 secondi la pausa di Gemini scade e la prima richiesta paga di nuovo tre chiamate in 429
  (circa 1,5 s in più).
- Dentro il servizio Kokoro era più lento che da terminale: risolto subito dopo, vedi sotto.

**Kokoro lento dentro il servizio: era phonemizer, non la CPU (10/12/2026).** Cronometrando le fasi nel
gestore, filtro e Gemini in pausa costavano 0 s; la prima frase di Kokoro 2,0-3,5 s. Riprodotto fuori dal
servizio: la stessa frase costa 0,6 s nello stesso thread e 2,0-3,5 s in un thread nuovo, e di quel tempo
1,5 s sono di fonemizzazione e 0,5 s di inferenza. Causa: phonemizer tiene il motore espeak in una cache
per thread (di proposito: non va condiviso tra thread), e `ThreadingHTTPServer` apre un thread nuovo a ogni
richiesta, quindi il motore veniva ricostruito a ogni frase. Correzione in `voce_locale.py`: tutta la
sintesi passa da un solo thread sempre acceso (`_esecutore`), e `precarica` scalda anche il motore dei
fonemi all'avvio. Test in `tests/test_voce_locale_thread.py` (4). Suite: 121 verdi.

Strade scartate, per non ripercorrerle:
- **Priorità di launchd.** Il servizio gira a priorità 20 (la shell a 31). Provato `ProcessType` =
  `Interactive` nel plist: la misura è passata da 2,26 a 1,99 s, cioè rumore. Plist rimesso com'era.
- **Contesa di CPU.** Il Mac ha 16 thread logici e quasi nessun carico; a riposo nessun thread del
  servizio lavora.
- **Confronti falsati.** "Ciao alfa 12345" non vale "Ciao epsilon 0": a voce le cifre diventano parole
  lunghe. Una frase che il filtro scarta torna 502 in mezzo secondo e sembra velocissima: controllare
  sempre codice HTTP e byte ricevuti. Nel test, `threading.get_ident()` di un thread finito viene
  riusato dal successivo: due thread diversi sembravano lo stesso e il test passava prima della correzione.

| Voce, frase di misura (3 frasi) | primo audio, mediana | primo audio, massimo | totale, mediana |
|---|---|---|---|
| 9/12, tutto insieme | 4,2 s | 4,4 s | 4,2 s |
| 10/12, frase per frase | 2,3 s | 2,5 s | 5,6 s |
| 10/12, frase per frase e un solo thread | 0,8-0,9 s | 1,4 s (con i tre 429) | 4,2-4,4 s |

La correzione vale anche per la voce locale senza Gemini, che usa le stesse funzioni.

**Rete locale.** Il servizio ascolta anche su `192.168.1.110` (en0): porta 8765 per la pagina di
configurazione, 8766 in HTTPS con abbinamento a codice. Certificato valido fino al 7/12/2027 per
`macbook-pro-di-mac-2.local` e `192.168.1.110`, firmato dalla CA di Jarvis (verificato). Se il router
cambia l'IP del Mac, il certificato non lo copre più: conviene riservare l'indirizzo sul router.

## 10. Cartelle e file per nome, mai per iniziali (10/12/2026)

Prova di Andrea dalla pagina, con la voce. Cosa è successo:

| Andrea | Jarvis prima |
|---|---|
| cerca la cartella monica tavoli e dimmi cosa c'è dentro | «Ho trovato una cartella con un nome simile. Le iniziali sono emme e dì. Dica "apri la cartella"…» |
| elenco completo di tutti i file | «Ho trovato 55 file. Mi dica il numero del documento da aprire.» |
| dimmi il preventivo che avevamo fatto monica tavoli | di nuovo le iniziali e la conferma |

Andrea: le iniziali sono inammissibili; Jarvis deve riconoscere cartelle e file dal nome detto, ed
essere proattivo, proporre soluzioni, gestire il lavoro anche in autonomia.

**Fatto (in `fascicoli.py` e `lettura_progetti.py`):**
- Un solo nome simile («tavoli» per «Verdi», «maniche» per «Monica») si apre subito e Jarvis dice il
  nome vero: «Ho aperto la cartella Monica Verdi». Più candidati vengono detti per nome («Monica
  Verdi e Paola Verdi»), mai con le iniziali. Resta la conferma solo per «i film di…», che la
  dettatura confonde con «i file».
- L'elenco dice quanti file ci sono per sezione e propone il passo dopo: «55 file: 1 nella scheda, 2 nel
  progetto, 5 tra preventivi e accordi… Vuole che le apra il preventivo?». Il «sì» lo apre.
- «Il preventivo di…» va dritto al documento anche con il nome capito male. Tra più versioni sceglie la
  nota `.md` principale e dice quante altre ce ne sono.
- Aprendo una nota, Jarvis dice titolo, stato e riassunto presi dall'intestazione (`title`, `status`,
  `summary`), in locale: «stato firmato. Revisione 5… 3.000 € in tre rate da mille». Prima diceva solo
  «Il testo è sul pannello».
- La lettura non si ferma più ai 32 KB della scrittura (commit a parte): il preventivo vero pesa 41 KB,
  e altre 16 note dei clienti erano illeggibili con un messaggio che parlava di permessi.

Test: `tests/test_fascicoli_nome_vero.py` (le frasi esatte della chat, rossi prima della correzione con
le stesse risposte della chat) e `tests/test_limiti_lettura.py`. Aggiornati quattro test di
`test_fascicoli.py` che fissavano la conferma sui nomi simili; quello sulla cartella sostituita con un
link tra proposta e conferma ora usa «i film di…» e la controprova (senza link la conferma apre)
dimostra che prova ancora la protezione. Suite: 127 verdi. Rifatta la chat dal vivo sul servizio: tutte
e quattro le risposte giuste, sotto le 90 parole.

**Ancora aperto:**
- *Autonomia vera.* Questa parte resta fatta di regole fisse: funziona sulle frasi previste, non ragiona.
  Lo step 4 (strumenti per il modello: cerca, apri, leggi, proponi) è quello che la rende autonoma, e
  dipende dalla decisione 3 della nota: le richieste riservate (clienti, appunti) possono andare anche
  a Claude o restano su Gemini?
- *Proattività sul lavoro.* Dire cosa c'è da fare per un cliente (scadenze, prossimo passo, chi aspetta
  risposta) è lo step 3, il registro clienti dalle schede in `00-anagrafica`.
- *Registro della conversazione.* Il servizio conserva solo gli scambi passati dal modello: quelli sulle
  cartelle non restano da nessuna parte, e per rileggere la chat è servito incollarla. Rientra nello
  step 2 (memoria e registro).
