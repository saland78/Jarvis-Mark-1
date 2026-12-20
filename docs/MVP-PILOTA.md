# MVP pilota locale

## Obiettivo e perimetro

Rendere Jarvis utilizzabile come assistente aziendale locale, con operazioni verificabili e azioni sensibili subordinate ad anteprima e conferma. Il MVP non è un assistente autonomo con accesso illimitato al computer.

La tabella indica il perimetro concordato e lo stato reale del repository; “presente” non significa ancora pronto per una produzione aziendale.

## Funzionalità confermate per il pilota

| Area | Funzionalità | Stato | Condizione di accettazione |
| --- | --- | --- | --- |
| Dashboard | Pannello web locale con chat, stato dei servizi e informazioni operative | Presente; smoke test locale da fare | Solo loopback; nessuna esposizione su internet |
| Chat e contesto | Routing di CRM, agenda, documenti, preventivi e ricerca pubblica tra i turni | Presente; test mirati | Il contesto non viene perduto o condiviso tra profili |
| CRM | Consultazione di clienti, commesse, scadenze e storico locale | Presente; validazione dei record corretta | Modifiche solo dal CRM con conferma; nessun invio automatico |
| Ricerca commerciale | Ricerca di candidati pubblici, controllo dei domini e bozze | Presente; test con rete e cache isolati | Nessun dato privato nelle query; record incompleti scartati |
| Agenda | Consultazione di appuntamenti, scadenze e promemoria locali | Moduli presenti; collaudo da fare | Scritture con anteprima, conferma e copia di sicurezza |
| Documenti | Lettura dei formati supportati e bozze in cartelle autorizzate | Moduli presenti; dipende dai formati installati | Percorso, contenuto e backup verificabili prima della scrittura |
| Comunicazioni | Preparazione di bozze email e WhatsApp con anteprime | Presente; invii non automatici nel MVP | Ogni invio richiede una conferma specifica e monouso |
| Voce | Dettatura e sintesi locali facoltative, con ripiego sul testo | Parziale; chat operativa senza modello | Assenza di modelli o filtro non blocca la chat; contenuto non verificato non viene letto |
| Ricerca pubblica | Consultazione di fonti pubbliche con citazioni e filtri di riservatezza | Presente; fonti e rete isolate nei test | Nessuna ricerca con dati privati o istruzioni delle fonti |
| Audit | Registro locale di intenti, strumenti ed esiti | Parziale; azioni sensibili da collaudare | Le operazioni sensibili lasciano una traccia verificabile |
| Backup | Copia delle bozze locali | Parziale; ripristino completo del database da aggiungere | Backup e ripristino provati su copie temporanee |
| Sicurezza | Host, origine, permessi e segreto sotto controllo | Presente; `.env` escluso dal repository | Nessun tunnel pubblico e nessun segreto committato |
| Qualità | Test di regressione e documentazione di avvio | In corso; test mirati verdi, suite completa da ripulire | Test senza cache, rete o file privati esterni |

## Esclusioni del MVP

- Controllo illimitato o autonomistico del PC.
- Invii, pagamenti, cancellazioni o pubblicazioni senza conferma umana.
- Tunnel pubblici o esposizione di servizi della sandbox.
- Modifica autonoma del codice di Jarvis o auto-miglioramento non revisionato.
- Multi-azienda, SSO, compliance enterprise e SLA production.
- Backup e ripristino completo del database: sono ancora da implementare e collaudare.

## Criteri di completamento

1. I test prioritari passano senza rete, cache personale o file esterni non documentati.
2. Le operazioni sensibili mostrano anteprima, conferma monouso e audit.
3. Backup e ripristino sono verificati su copie temporanee.
4. La procedura di installazione e i requisiti opzionali sono documentati.
5. Il MVP è provato con dati fittizi su un ambiente locale.

## Verifiche già eseguite

- Test vocali e di sicurezza del ripiego: 5 passed, 3 subtest.
- Test commerciali, storico e direzione: 49 passed, 21 subtest.
- Suite completa con home vuota: 962 passed, 115 failed, 14 skipped, 661 subtest; i fallimenti residui sono ancora da classificare e non sono tutti coperti da questo fix.

## Stima del prodotto finito

La stima definitiva sarà aggiornata dopo il collaudo del MVP. Dipenderà soprattutto da automazioni PC, integrazioni esterne, multi-azienda, sicurezza e requisiti di compliance.
