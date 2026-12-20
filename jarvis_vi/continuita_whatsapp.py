"""Contesto conversazionale locale. Nessun testo, numero o consenso nella tabella."""
import re
import time
from archivio_locale import connessione
from . import turni

SCHEMA = """CREATE TABLE IF NOT EXISTS vi_passaggio_wa(
    spazio TEXT PRIMARY KEY, tipo TEXT NOT NULL, istante REAL NOT NULL)"""
DURATA = 15 * 60
COMANDI = ("Può scrivermi «Analisi di mercato», «Riprendi l’ultima bozza» o «Che tempo fa a Roma?». "
           "Nella chat personale può chiedermi le mail non lette. Il comando «Briefing» è sul Mac.")
SALUTI = {"ciao", "mark", "jarvis", "ciao mark", "ciao jarvis", "buongiorno",
          "buonasera", "salve", "buon giorno", "buona sera"}
LIMITI = {"mail": "La posta si consulta sul Mac. Qui non ho aperto alcuna email.",
          "briefing": "Il briefing si consulta sul Mac. Qui non ho avviato il riepilogo.",
          "blocco": "La richiesta precedente richiede la scrivania del Mac. Non ho eseguito l’operazione."}


def collega(evento, spazio, comando, extra, cortesia=False):
    """Associa il segnale all’esito del trasporto, senza ricopiare il messaggio."""
    if extra.get("_menu_wa"):
        tipo = "menu-" + extra["_menu_wa"]
    elif extra.get("_limite_wa") in LIMITI:
        tipo = extra["_limite_wa"]
    elif extra.get("_aiuto_mark"):
        tipo = "comandi"
    elif evento and ("tema" in evento or evento.get("selezione") is not None):
        tipo = "attivita"
    elif evento and "selezione" in evento:
        tipo = "fine"
    elif comando in SALUTI:
        tipo = "saluto"
    elif cortesia or turni.non_valore(comando) or (evento and "pausa" in evento):
        return evento
    else:
        tipo = "altro"
    return dict(evento or {"spazio": spazio, "_solo_passaggio": True}, _passaggio=tipo)


def registra(con, spazio, tipo):
    ora = time.time()
    con.execute("DELETE FROM vi_passaggio_wa WHERE istante < ?", (ora-DURATA,))
    if tipo == "saluto" and con.execute(
        "SELECT 1 FROM vi_passaggio_wa WHERE spazio=? AND (tipo='attivita' OR tipo LIKE 'menu-%')", (spazio,)
    ).fetchone():
        return
    con.execute("INSERT OR REPLACE INTO vi_passaggio_wa VALUES (?,?,?)", (spazio, tipo, ora))


def recente(db, spazio):
    ora = time.time()
    with connessione(db, (SCHEMA,)) as con:
        r = con.execute("SELECT tipo FROM vi_passaggio_wa WHERE spazio=? AND istante BETWEEN ? AND ?",
                        (spazio, ora-DURATA, ora)).fetchone()
    return r[0] if r else ""


def stato_tema(t):
    """Legge solo i dati della richiesta selezionata, anche se il turno è citato."""
    tipo = t.get("tipo")
    attesa = t.get("attesa")
    if tipo == "ricerca_clienti":
        from . import ricerca_clienti
        i = ricerca_clienti.leggi(t)
        if i:
            return ricerca_clienti.riepilogo(i)
    if tipo == "analisi_mercato":
        from brief_mercato import DOMANDE
        if attesa in DOMANDE:
            campi = t.get("campi", {})
            noti = ", ".join(f"{k} {campi[k]}" for k in DOMANDE if campi.get(k))
            return ("Per l’analisi ho già " + noti + ". " if noti else "Per avviare l’analisi, ") + (
                DOMANDE[attesa].capitalize() if noti else DOMANDE[attesa])
        if t.get("rapporto"):
            return "L’analisi è conclusa. Può chiedermi di rileggere il rapporto."
    if tipo in ("preventivo", "offerta"):
        manca = {"cliente":"il cliente","prezzo":"il prezzo","durata":"la durata","servizio":"il servizio",
                 "consegna":"i tempi di consegna","scelta_pacchetto":"il pacchetto","verifica_nome":"il nome esatto"}.get(attesa)
        return ("Per il preventivo mi manca " + manca + ".") if manca else "Il preventivo è in bozza. Nessun invio."
    if tipo in ("bozza","testo"):
        return "La bozza è pronta. Può chiedermi di rileggerla o modificarla. Nessun invio."
    if tipo == "editoria":
        if attesa in ("pubblico","eta","mercato"):
            from domande_lavoro import _domanda
            return _domanda(attesa)
        return "Stavamo confrontando libri. Può chiedermi le fonti o precisare la fascia di età."
    if tipo == "documenti":
        return ("Ho trovato più documenti. Quale numero vuole aprire?" if len(t.get("voci") or [])>1
                else "Stavamo consultando un fascicolo. Quale dato devo verificare?")
    if tipo == "idee":
        return "Stavamo lavorando a una proposta. Vuole un’altra versione o una modifica?"
    if tipo == "ricerca":
        return "Stavamo consultando una ricerca pubblica. Quale punto vuole approfondire?"
    if tipo == "meteo":
        return "Stavamo parlando del meteo. Vuole cambiare giorno o località?"
    if tipo == "agenda":
        return "Stavamo consultando l’agenda. Quale giorno vuole controllare?"


def gestisci(db, spazio, c, turno, ident):
    if turno.get("canale") != "whatsapp" or not spazio or turno.get("_citazione_assente"):
        return
    citato = turno.get("_in_risposta_a")
    tema = turno.get("dialogo") or {}
    ritorno = re.fullmatch(r"torna (?:alla|al) (.+)", c) if tema.get("tipo") == "idee" else None
    indice = turni.INDICE.fullmatch(ritorno[1] if ritorno else c)
    sollecito = turni.sollecito(c)
    cortesia = c in ("ok", "grazie", "va bene", "okay", "perfetto", "va bene grazie", "ok grazie")
    if not (sollecito or indice or cortesia or c in ("quello di prima","quella di prima")):
        return
    segnale = "" if citato else recente(db, spazio)
    if cortesia:
        if segnale in LIMITI or segnale == "comandi" or segnale.startswith("menu-"):
            turno["_consulta"] = True
            return ("È un piacere, Signore." if "grazie" in c else "D’accordo, Signore."), {}
        return
    if segnale.startswith("menu-"):
        from . import contesto
        turno["_consulta"] = True
        return contesto.chiarisci(db, spazio, c if indice else "quello di prima", turno,
                                 menu=segnale[5:])
    if segnale in LIMITI:
        turno["_consulta"] = True
        return LIMITI[segnale], {}
    if indice and ident and tema.get("tipo") == "idee":
        # Una scelta qui è solo lettura. Non interpretare mai frasi o comandi salvati.
        from . import contesto
        turno["_consulta"] = True
        turno["_selezione"] = ident
        testo = tema.get("proposta", "")
        voci = re.findall(r"(?m)^\s*([1-8])[.)]\s+([^\n]+)$", testo)
        n = contesto.numero(indice[1])
        if len(voci) >= n and all(str(i) == voce[0] for i,voce in enumerate(voci,1)):
            return f"Signore, la proposta numero {n} è «{voci[n-1][1].strip()}».", {}
        return "Signore, quale proposta intende? Può citare il messaggio con l’elenco.", {}
    if not sollecito:
        return
    turno["_consulta"] = True
    if segnale == "comandi":
        return "Signore, ecco i comandi. " + COMANDI, {}
    if segnale == "saluto":
        return "Signore, dopo il saluto non ho ricevuto un compito. " + COMANDI, {}
    if ident:
        frase = stato_tema(turno.get("dialogo") or {})
        if frase:
            turno["_selezione"] = ident
            return "Signore, " + frase[:1].lower() + frase[1:], {}
    return "Signore, quale risultato sta aspettando? Può citare il messaggio della richiesta.", {}
