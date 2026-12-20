"""Registro unico degli strumenti di Jarvis e del loro stato reale nella sessione.

Lo leggono la risposta «cosa puoi fare», il pannello delle capacità e le istruzioni del
modello locale: un solo elenco, così nessuno dei tre dichiara capacità diverse.
"""

import importlib.util
from dataclasses import asdict, dataclass

import aree_lettura
import ollama_locale
import fornitori

OPERATIVO, NON_CONFIGURATO, INDISPONIBILE = "operativo", "non configurato", "non disponibile"
STATI = (OPERATIVO, NON_CONFIGURATO, INDISPONIBILE)


@dataclass(frozen=True)
class Strumento:
    nome: str
    descrizione: str
    parametri: tuple
    permessi: str
    rischio: str
    conferma: str
    esempi: tuple
    stato: str
    motivo: str = ""


def _ollama_attivo(modello=None):
    return ollama_locale.disponibile(modello) if modello else ollama_locale.disponibile()


def _installato(modulo):
    try:
        return importlib.util.find_spec(modulo) is not None
    except (ImportError, ValueError):
        return False


def _area(env, nome):
    esito = aree_lettura.stato(nome, env)
    if esito.codice in ("ok", "vuota"):
        return OPERATIVO, ""
    if esito.codice in ("sconosciuta", "non_configurata"):
        return NON_CONFIGURATO, "cartella non configurata"
    return INDISPONIBILE, esito.messaggio


def costruisci(*, env, mark_iv, mark_v, ollama=None, sentinella=None):
    """Elenca gli strumenti con lo stato verificato adesso, senza eseguirli."""
    ollama = ollama or _ollama_attivo
    scrive = env.get("JARVIS_SCRITTURA_VAULT")=="1" and env.get("JARVIS_OBSIDIAN_VAULT")
    modello = env.get("OLLAMA_MODEL") or env.get("JARVIS_MARK_III_OLLAMA")
    personale = env.get("JARVIS_PERSONALE") == "1"
    crea = personale and mark_v is not None and env.get("JARVIS_BANCA_PRIORITARIA")=="1"
    cervello_locale = ollama(modello) if modello and not personale else False
    repo = env.get("JARVIS_CARTA_BLU_REPO")

    def mark(oggetto, nome_mark, extra_ok=True, motivo_extra=""):
        if oggetto is None:
            return NON_CONFIGURATO, f"{nome_mark} non è attivo in questa sessione"
        if not extra_ok:
            return INDISPONIBILE, motivo_extra
        return OPERATIVO, ""

    stato_vault = _area(env, "second brain")
    stato_documenti = _area(env, "documenti")
    from pathlib import Path
    import os
    lavoro = env.get("JARVIS_AREA_LAVORO")
    scrivibile = bool(lavoro and Path(lavoro).is_dir() and os.access(lavoro, os.W_OK | os.X_OK))
    voci = [
        ("modifica documenti", "Crea cartelle, modifica testi, Word, Excel, PowerPoint e OpenDocument e aggiunge pagine PDF.",
         ("nome", "contenuto"), "cartella di lavoro", "medio", "Anteprima salvo «Salva il documento Word» per file nuovi sul Mac",
         ("Crea il file Piano.docx nei Documenti con testo Consegna", "Leggi Piano.docx nei Documenti"),
         mark(mark_v, "Mark", scrivibile and all(_installato(m) for m in ("docx","pptx","openpyxl","pypdf","reportlab","odf")),
              "verificare la cartella di lavoro e i moduli per i documenti")),
        ("gestione del Mac", "Analizza disco, processi e memoria, apre applicazioni e cartelle autorizzate.",
         ("applicazione",), "sessione locale", "medio", "", ("Analizza il Mac", "Apri la calcolatrice"),
         mark(mark_v, "Mark", _installato("psutil") and Path("/usr/bin/open").exists(), "servizi Mac assenti")),
        ("memoria operativa", "Registra errori e procedure locali senza il testo dei file.",
         (), "archivio locale", "basso", "", ("Cosa hai imparato?",), mark(mark_v, "Mark")),
        ("vocabolari", "Controlla le parole in italiano e inglese sul Mac.",
         ("parola",), "lettura locale", "basso", "", ("Mostrami i vocabolari",),
         mark(mark_v, "Mark", _installato("spellchecker"), "mancano i vocabolari locali")),
        ("meteo", "Consulta Open-Meteo al momento della domanda per oggi, domani o dopodomani.",
         ("città", "giorno"), "rete", "basso", "", ("Che tempo fa domani a Londra?",), (OPERATIVO, "")),
        ("ricerca pubblica", "Consulta Tavily e verifica le date delle notizie." if fornitori.chiave("tavily", env)
         else "Consulta Wikipedia in italiano. La ricerca web generale non è configurata.",
         ("argomento",), "rete", "basso", "", ("Cerca sul web Alessandro Manzoni",), (OPERATIVO, "")),
        ("conversazione locale", "Risponde con il modello sul Mac, senza inviare dati in rete.", (), "nessuno",
         "basso", "", ("Spiegami questo errore",),
         (OPERATIVO, "") if cervello_locale else ((INDISPONIBILE, "Ollama non risponde o il modello non è installato")
                                                  if modello else (NON_CONFIGURATO, "nessun modello locale configurato"))),
        ("ora e appunti", "Dice l'ora e salva appunti dettati sul Mac.", ("testo",), "scrittura appunti locali",
         "basso", "", ("Che ore sono?", "Appunta: richiamare il cliente"), (OPERATIVO, "")),
        ("cartelle e fascicoli", "Elenca e legge le cartelle autorizzate e i fascicoli dei clienti.",
         ("cartella", "documento"), "sola lettura", "basso", "",
         ("Riesci a vedere i documenti?", "Cerca il fascicolo di Monica Verdi", "A quali cartelle hai accesso?"),
         stato_documenti if stato_documenti[0] == OPERATIVO else stato_vault),
        ("second brain", "Consulta le note e crea file e cartelle. Modifica solo le proprie note invariate.",
         ("argomento",), "lettura e creazione protetta", "medio", "Comando esplicito, ripristino sul Mac",
         ("Appunta nel vault Verificare le foto", "Mostrami le operazioni nel vault"), stato_vault) if crea else
        ("second brain", "Legge le note di Obsidian e propone modifiche." if scrive else "Consulta le note di Obsidian.",
         ("argomento",), "lettura e scrittura" if scrive else "sola lettura", "basso", "Anteprima e conferma" if scrive else "",
         ("Puoi guardare nel mio Second Brain?", "Mostrami le ultime note"), stato_vault),
        ("memoria dei progetti", "Riprende un progetto, le decisioni e il prossimo passo.", ("progetto",),
         "archivio locale", "basso", "le decisioni si salvano dopo conferma",
         ("Riprendiamo il progetto Carta blu", "Quali decisioni abbiamo preso?", "Qual è il prossimo passo?"),
         (OPERATIVO, "") if env.get("JARVIS_MARK_III_CRONOLOGIA") else (NON_CONFIGURATO, "archivio non configurato")),
        ("telemetria", "Mostra CPU, memoria e processi del Mac.", (), "sola lettura", "basso", "",
         ("Mostrami la telemetria",), mark(mark_iv, "Mark")),
        ("prova in sandbox", "Esegue e corregge il report di Carta blu su una copia temporanea, in background.",
         ("progetto",), "copia temporanea", "medio", "",
         ("Esegui il report di prova di Carta blu", "A che punto sei con il report?", "Mostrami il risultato di Carta blu"),
         mark(mark_iv, "Mark")),
        ("analisi del diff", "Esamina sul Mac la patch prodotta in sandbox.", (), "sola lettura",
         "basso", "", ("Analizza il diff di Carta blu", "Mostrami le modifiche"),
         mark(mark_v, "Mark", personale or cervello_locale, "il modello locale non risponde")),
        ("promozione", "Prepara l'anteprima della patch validata e la applica al repository autorizzato.",
         ("codice",), "scrittura sul ramo di lavoro di Carta blu", "alto",
         "serve «Conferma codice» con le sei cifre dell'anteprima; un sì generico non basta",
         ("Prepara la promozione di Carta blu", "Conferma codice 123456", "Annulla la promozione"),
         mark(mark_v, "Mark", bool(repo), "repository di Carta blu non configurato")),
        ("memoria episodica", "Cerca nelle sessioni, nei diff confermati e nelle note di lavoro.", ("domanda",),
         "sola lettura", "basso", "", ("Cosa ricordi di Carta blu?", "Cerca in memoria la promozione"),
         mark(mark_v, "Mark", _installato("sqlite_vec"), "manca la dipendenza sqlite-vec")),
        ("visione attiva", "Legge il testo nella finestra che sceglie di condividere.", ("finestra",), "sola lettura dello schermo condiviso",
         "medio", "la finestra la sceglie lei ogni volta", ("Guarda qui", "Controlla questo errore"),
         mark(mark_v, "Mark", (Path(__file__).with_name(".venv")/"lettura-schermo").is_file() if personale else ollama(env.get("JARVIS_VISION_OLLAMA") or "gemma3:4b"),
              "il lettore dello schermo non è disponibile" if personale else "il modello di visione non è installato in Ollama")),
        ("diagnostica", "Mostra come ho interpretato l'ultimo comando e quanto ho impiegato.", (), "sola lettura",
         "basso", "", ("Mostrami la diagnostica dell'ultimo comando",), (OPERATIVO, "")),
        ("agenda", "Legge gli impegni dal Calendario del Mac.", ("giorno",), "sola lettura del calendario", "basso", "",
         ("Cosa ho domani?",), _agenda()),
    ]
    if mark_v is not None:
        voci += [
            ("ricerca nelle note", "Mostra estratti e righe delle note locali, senza inviarle sul web.",
             ("argomento",), "lettura locale", "basso", "", ("Cerca nel Second Brain AndreaDesign",), stato_vault),
            ("formazione", "Impara un alias locale per le ricerche nel progetto.",
             ("termine",), "memoria locale", "medio", "Conferma la proposta", ("Quando dico mare intendo Carta blu",), (OPERATIVO, "")),
            ("ricerca commerciale", "Esamina siti pubblici e segnala i limiti dello storico. Nessun invio.",
             ("settore","città"), "web e indice locale", "basso", "", ("Trovami clienti tra i ristoranti a Modena",), (OPERATIVO, "")),
        ]
    if personale and mark_v is not None:
        voci += [
            ("correzioni personali","Propone, ricorda e revoca correzioni per progetto.", ("regola",), "memoria locale", "medio",
             "Confermare la proposta", ("Mostrami le correzioni",), (OPERATIVO, "")),
            ("memoria locale","Confronta estratti locali con fonti e ripiego testuale.", ("argomento",), "lettura", "basso",
             "", ("Cerca nella memoria semantica tempi di consegna",), (OPERATIVO, "")),
            ("procedure verificate","Controlla CSV, JSON e sitemap da fonti pubbliche fisse.", ("formato",), "rete e lettura", "basso",
             "", ("Mostrami le procedure apprese",), (OPERATIVO, "")),
        ]
        if env.get("JARVIS_CRM_GMAIL") and env.get("JARVIS_MARK_III_CRONOLOGIA"):
            voci += [
                ("analisi commerciale","Confronta esiti, tempi di risposta e redditività.", (), "lettura", "basso",
                 "", ("Analisi commerciale",), (OPERATIVO, "")),
                ("revisione giornaliera","Riepiloga attività, problemi e scadenze sul Mac.", (), "memoria locale", "basso",
                 "", ("Revisione giornaliera",), (OPERATIVO, "")),
            ]
    if mark_v is not None and fornitori.chiave("groq", env):
        voci.append(("conversazione con Groq", "Risponde alle domande generali senza allegare lo storico del Mac.",
                     ("domanda",), "rete", "basso", "", ("Proponi uno slogan per una libreria",), (OPERATIVO, "")))
    if sentinella is not None:
        voci.append(("sentinella", "Avvisi sul Mac e promemoria.", (), "archivio locale", "basso", "",
                     ("Stato sentinella",), (INDISPONIBILE, "in pausa") if sentinella.pausa else (OPERATIVO, "")))
        if sentinella.stati.get("Agenda") != "calendario locale":
            voci = [(*v[:-1], (INDISPONIBILE, sentinella.stati.get("Agenda","in verifica")))
                    if v[0] in ("agenda","calendario") else v for v in voci]
    return [Strumento(n, d, p, perm, r, c, e, s, m) for n, d, p, perm, r, c, e, (s, m) in voci]


def _agenda():
    import calendario_jarvis
    return (OPERATIVO, "") if calendario_jarvis.APP.exists() else (NON_CONFIGURATO, "app Jarvis Calendario non compilata")


def risposta(strumenti):
    """Testo parlato e dati per il pannello, divisi per stato."""
    gruppi = {s: [x for x in strumenti if x.stato == s] for s in STATI}
    parti = []
    if gruppi[OPERATIVO]:
        parti.append("Oggi posso: " + ", ".join(s.nome for s in gruppi[OPERATIVO]) + ".")
    if any(s.nome == "modifica documenti" for s in gruppi[OPERATIVO]):
        parti.append("Dopo aver controllato l’anteprima può dire «confermo», «procedi» oppure «annulla».")
    sensibili = [s.nome for s in gruppi[OPERATIVO] if s.conferma and s.rischio == "alto"]
    if sensibili:
        parti.append("Con il suo codice di conferma: " + ", ".join(sensibili) + ".")
    if gruppi[NON_CONFIGURATO]:
        parti.append("Presenti ma non configurati: " + ", ".join(s.nome for s in gruppi[NON_CONFIGURATO]) + ".")
    if gruppi[INDISPONIBILE]:
        parti.append("Al momento non disponibili: " + "; ".join(f"{s.nome}, {s.motivo}" for s in gruppi[INDISPONIBILE]) + ".")
    return " ".join(parti), {"titolo": "Capacità di questa sessione",
                             "strumenti": [{k: v for k, v in asdict(s).items()} for s in strumenti]}


def per_prompt(strumenti):
    """Istruzioni per il modello: cosa esiste davvero, e con quale frase si attiva."""
    operativi = [s for s in strumenti if s.stato == OPERATIVO]
    altri = [s for s in strumenti if s.stato != OPERATIVO]
    righe = ["\n\nStrumenti operativi in questa sessione, eseguiti dal programma e non da te:"]
    righe += [f"- {s.nome}: {s.descrizione} Si attiva con frasi come «{s.esempi[0]}»." for s in operativi]
    righe.append("Non dire che non hai accesso a una funzione operativa: indica la frase che la attiva. "
                 "Non dire di averla eseguita: il risultato lo fornisce solo il programma.")
    if altri:
        righe.append("Non operativi: " + "; ".join(f"{s.nome} ({s.stato}: {s.motivo})" for s in altri) + ".")
    return "\n".join(righe)
