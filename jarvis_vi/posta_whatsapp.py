"""Posta nella sola chat autenticata. Stato privato senza corpi, indirizzi o oggetti."""
import json
import re
import sqlite3
import time
from datetime import datetime
import vi_ripresa
import posta_mac
from archivio_locale import connessione
from . import bollettino, regole, posta_esecutiva, turni
from . import lettura_posta_wa as lettura

_SCHEMA = ("""CREATE TABLE IF NOT EXISTS vi_posta_wa(
 profilo TEXT NOT NULL, ingresso TEXT NOT NULL, uscita TEXT, ora REAL NOT NULL,
 stato TEXT NOT NULL, PRIMARY KEY(profilo,ingresso))""",
 "CREATE TABLE IF NOT EXISTS vi_ultimo_turno_wa(profilo TEXT PRIMARY KEY, ingresso TEXT NOT NULL)")
_MAIL = r"(?:e ?mail|mail|posta)"
_LISTA = re.compile(r"(?:(?:mi )?(?:puoi |potresti |vorrei )?(?:leggi(?:mi)?|controlla(?:mi)?|mostra(?:mi)?|elenca(?:mi)?|riassumi(?:mi)?|filtra|vedere|quante|quali|ci sono|ho) )?"
    r"(?:(?:tutt[ae]|le|la|mie|mia|ultime|nuove|eventuali|altre) )*" + _MAIL +
    r"(?: (?:ho|ci sono|in arrivo|non lett[ae]|da leggere|urgent[ie]|importanti|di oggi|nelle ultime 24 ore|negli ultim[ia] (?:7|sette) giorni|anche le newsletter|per favore))*")
_ORD = posta_esecutiva._ORDINALI
_NUM = re.compile(r"\b("+"|".join(_ORD)+r"|piu recente|ultima|penultima|numero \d{1,3}|\d{1,3})\b")
_RICORDA = re.compile(r"\b(?:ti ho chiesto|mi riferivo|stavamo (?:parlando|leggendo)|ti ricordi|cosa ricordi|quali due cose|a che punto siamo)\b")
_RITORNO = re.compile(r"\b(?:torniamo|torna|riprendiamo|riprendi|di prima|quella di prima)\b")
_AZ = re.compile(r"\b(?:azione|azioni|richiesta|richiede|chiede|devo|dovrei|fare qualcosa|cosa vuole|cosa vogliono|rispondere|mi chiedono)\b")
_SCAD = re.compile(r"\b(?:scad\w+|entro quando|termine|termini|fino a quando|quando (?:finisc\w*|termin\w*)|entro che)\b")
_DOMANDA = re.compile(r"\b(?:leggimela|leggila|leggi|leggimi|rileggila|riassumi\w*|riassunto|sintesi|oggetto|mittente|chi (?:scrive|ha scritto|l ha|me l ha)|da chi|di cosa parla|cosa (?:dice|contiene|riguarda)|quella|precedente|successiva|dettagli|approfondisci|testo|contenuto|a che ora|quando e arrivata)\b")
_OPERAZIONE = re.compile(r"^(?:invia|manda|scrivi|rispondi|inoltra|crea|prepara|cancella|segna|elimina|sposta|conferma|modifica|archivia|scarica|esegui|apri il link)\b")

def impronta(m):
    return vi_ripresa.impronta(m.ident, m.ora, m.mittente, m.oggetto)

def ritrova(stato, chiave):
    """Cerca solo nelle inbox. La lettura su un altro dispositivo non invalida la scelta."""
    if chiave not in stato.get("riferimenti", {}):
        return
    ident = stato["riferimenti"][chiave]
    if stato.get("periodo")=="dell’avviso":
        from . import ricerca_letture
        for m,inviata in ricerca_letture.posta_archiviata():
            if not inviata and m.ident==ident and impronta(m)==chiave:
                return m
        return
    if stato.get("parti"):
        from itertools import chain
        from . import ricerca_letture
        for m in chain(ricerca_letture.posta_in_arrivo(), (x for x,_ in ricerca_letture.posta_archiviata())):
            if m.ident==ident and impronta(m)==chiave:
                return m
        return
    for m in ricevute(300):
        candidato = bollettino.Mail(ident,m.mittente,m.oggetto,m.anteprima,m.ora,3)
        if impronta(candidato)==chiave:
            return candidato

def ricevute(limite, *, cartelle=("/inbox",)):
    # La lettura autorizzata per le mail già lette restituisce solo l’anteprima.
    _, indice = posta_mac._archivi()
    with posta_mac._apri(indice) as con:
        caselle = con.execute("SELECT rowid,url FROM mailboxes").fetchall()
        for casella,url in caselle:
            if not (url or "").lower().endswith(cartelle):
                continue
            righe = con.execute("""
                WITH inbox AS (
                    SELECT ROWID FROM messages WHERE mailbox = ?
                    UNION
                    SELECT message_id FROM labels WHERE mailbox_id = ?
                )
                SELECT m.date_received, a.address, s.subject, r.summary
                FROM inbox JOIN messages m ON m.ROWID = inbox.ROWID
                LEFT JOIN addresses a ON a.ROWID = m.sender
                LEFT JOIN subjects s ON s.ROWID = m.subject
                LEFT JOIN summaries r ON r.ROWID = m.summary
                WHERE m.deleted = 0 AND m.date_received IS NOT NULL
                ORDER BY m.date_received DESC, m.ROWID DESC LIMIT ?
            """,(casella,casella,limite))
            for ts,da,oggetto,estratto in righe:
                yield bollettino.Mail(None,da or "",oggetto or "",estratto or "",ts,3)

def ultima_ricevuta():
    elenco = sorted(ricevute(2),key=lambda m:m.ora,reverse=True)
    if not elenco:
        return _esito("Non trovo messaggi in arrivo sul Mac.")
    m=elenco[0]
    if len(elenco)>1 and elenco[1].ora==m.ora:
        return _esito("Ci sono due messaggi alla stessa ora. Controlli il mittente sul Mac.")
    k=impronta(m)
    stato=dict(lista=[k],scelta=0,controlli=[],pagina=0,riferimenti={k:None},periodo="in arrivo")
    if lettura.riservato(m):
        return _esito("Messaggio riservato. Lo consulti sul Mac.")
    parti=list(lettura.frasi(m.anteprima))
    sintesi=lettura.oggetto(m)
    if parti:
        sintesi+=". Dall’anteprima. "+lettura.sintesi.breve(parti[0],250)
    else:
        sintesi+=". Ho solo l’oggetto."
    return _esito(sintesi,stato)

def registra(db, profilo, ingresso, uscita, stato):
    ora = time.time()
    with connessione(db, _SCHEMA) as con:
        # I riferimenti dell’avviso rimangono consultabili anche una volta letti.

        con.execute("INSERT OR REPLACE INTO vi_posta_wa VALUES (?,?,?,?,?)",
                    (profilo, ingresso, uscita, ora, json.dumps(stato)))

def ultimo_turno(db,profilo,ingresso):
    with connessione(db,_SCHEMA) as con:
        con.execute("INSERT OR REPLACE INTO vi_ultimo_turno_wa VALUES (?,?)",(profilo,ingresso))

def assenso_avviso(db,profilo,testo):
    if lettura.norm(testo) not in ("ok","si","si grazie","va bene","ok grazie","okay"):
        return
    stato,attiva=precedente(db,profilo,None)
    if not attiva or stato.get("periodo")!="dell’avviso" or stato.get("assenso_usato"):
        return
    if len(stato.get("lista",[]))!=1:
        return _esito("Quale mail dell’avviso ti leggo?",stato)
    risultato=gestisci(db,profilo,"leggimela",None)
    if risultato:
        frase,extra=risultato
        if "_stato_posta_wa" in extra:extra["_stato_posta_wa"]["assenso_usato"]=True
        extra["_privata_wa"]=True
        return frase,extra

def precedente(db, profilo, citazione):
    with connessione(db, _SCHEMA) as con:
        q = "SELECT ingresso,stato FROM vi_posta_wa WHERE profilo=?"
        param = [profilo]
        if citazione:
            q += " AND (ingresso=? OR uscita=? OR EXISTS (SELECT 1 FROM json_each(stato, '$.parti') WHERE value=?))"
            param.extend([citazione, citazione, citazione])
        r = con.execute(q+" ORDER BY ora DESC LIMIT 1",param).fetchone()
        if not r:
            return {}, False
        ultimo=con.execute("SELECT ingresso FROM vi_ultimo_turno_wa WHERE profilo=?",(profilo,)).fetchone()
        if not ultimo:
            ultimo=con.execute("SELECT id FROM ingressi_wa WHERE esito IN ('accettato testo','accettato vocale','accettato documento') ORDER BY ora DESC,rowid DESC LIMIT 1").fetchone()
        return json.loads(r["stato"]), bool(citazione or (ultimo and ultimo[0]==r["ingresso"]))

def _esito(frase, stato=None):
    extra = {"_lettura_posta_wa":True, "testo_integrale":True}
    if stato is not None:
        extra["_stato_posta_wa"] = stato
    return frase, extra

def _elenco(ms, stato, pagina=0):
    ids = stato["lista"]
    inizio = pagina * 10
    if inizio >= len(ids):
        return _esito("Non ci sono altre mail nell’elenco.",stato)
    stato.update(pagina=pagina, scelta=None, controlli=[])
    righe = [f"{len(ids)} mail non lette {stato['periodo']}, dalla più recente."]
    for i, k in enumerate(ids[inizio:inizio+10],inizio+1):
        m = ms.get(k)
        if not m:
            righe.append(f"{i}. Non più tra le non lette.")
            continue
        ora = datetime.fromtimestamp(m.ora).strftime("%d/%m %H:%M")
        righe.append(f"{i}. {ora} · {lettura.oggetto(m)}")
    righe.append("Quale vuole approfondire?" + (" Per continuare, scriva «altre mail»." if inizio+10<len(ids) else ""))
    return _esito("\n".join(righe), stato)

def gestisci(db, profilo, testo, citazione):
    c = lettura.norm(testo)
    c = re.sub(r"^(?:per favore |puoi |mi puoi |potresti )", "", c)
    if re.fullmatch(r"(?:(?:leggi(?:mi)?|mostra(?:mi)?|riassumi(?:mi)?) )?(?:l |la )?(?:ultima (?:e ?mail|mail)(?: ricevuta| arrivata| in arrivo)?|(?:e ?mail|mail) piu recente ricevuta)(?: anche se (?:gia )?letta)?",c) and not regole.piano().solo_urgenti:
        try:
            return ultima_ricevuta()
        except (OSError,sqlite3.Error):
            return _esito("Non riesco a leggere la posta sul Mac.")
    lista = bool(_LISTA.fullmatch(c))
    esplicita = bool(re.search(r"\b"+_MAIL+r"\b", c))
    if _OPERAZIONE.match(c) or len(c)>650:
        return
    try:
        stato, attiva = precedente(db, profilo, citazione)
        ritorno = bool(_RITORNO.search(c))
        if (ritorno and not esplicita
                and re.search(r"\b(?:analisi di mercato|mercato|preventiv\w*|bozza|agenda|meteo)\b", c)):
            return
        if attiva and stato and (c in ("ok", "okay", "va bene", "si") or turni.sollecito(c)):
            if c in ("ok", "okay", "va bene", "si"):
                return _esito("Va bene. La posta resta aperta.", stato)
            if stato.get("scelta") is None:
                return _esito("La posta · l’elenco non lette è ancora aperto. Quale mail vuole leggere?", stato)
            return _esito(f"La posta · mail {stato['scelta'] + 1} selezionata. Vuole rileggerla o vedere un dettaglio?", stato)
        if not (lista or esplicita or attiva or (ritorno and stato)):
            return
        ricordo = bool(_RICORDA.search(c))
        richiesta = [k for k,rx in (("azione",_AZ),("scadenza",_SCAD)) if rx.search(c)]
        indice = _NUM.search(c)
        selezione = re.fullmatch(r"(?:(?:e|la|il|quella|leggimi|leggi|mostrami|apri|della|invece|mail|numero) )*("+_NUM.pattern+r")(?: mail| invece)?",c)
        specifica = re.match(r"^(?:e |invece )?(?:quante|quanti|quanto|quale|quali|dove|chi|che cosa|quando|che cosa dice)\b",c)
        if not lista and not esplicita and not ritorno:
            if not (selezione or _DOMANDA.search(c) or richiesta or ricordo or
                    (stato.get("scelta") is not None and specifica)):
                return
            # Una nuova domanda autonoma deve restare libera di cambiare argomento.
            if not selezione and re.search(r"\b(?:meteo|tempo fa|capitale di|dista|abitanti di|temperatura|agenda|preventivo per|in che anno|quando e nat[oa]|chi era)\b",c):
                return
            if ricordo and not (richiesta or "ti ho chiesto di controllare" in c or "due cose" in c or citazione):
                return
        nome = re.search(r"\b(?:mail|email|e mail) (?:da|di|del mittente|su) (.+)",c)
        if not lista and esplicita and not (nome or ricordo or ritorno or indice or richiesta or _DOMANDA.search(c)):
            return
        if citazione and not stato and not lista:
            return _esito("La citazione non individua una mail disponibile. Mi chieda le mail non lette.")
        tutte = bollettino.non_lette(tutte=True)
        urgenti = regole.piano().solo_urgenti or (lista and "urgent" in c)
        if urgenti:
            tutte = [m for m in tutte if m.livello==0]
        elif lista and "importanti" in c:
            tutte = [m for m in tutte if m.livello<3]
        periodo = "negli ultimi sette giorni"
        if lista and "di oggi" in c:
            periodo = "di oggi"
            tutte = [m for m in tutte if datetime.fromtimestamp(m.ora).date()==datetime.now().date()]
        if lista and "24 ore" in c:
            periodo = "nelle ultime 24 ore"
            tutte = [m for m in tutte if m.ora>=time.time()-86400]
        ms = {impronta(m):m for m in tutte}
        if lista and c=="altre mail" and stato:
            return _elenco(ms, stato, stato["pagina"]+1)
        if lista or not stato:
            stato = dict(lista=list(ms)[:300], scelta=None, controlli=[], pagina=0,
                         riferimenti={k:ms[k].ident for k in list(ms)[:300]},
                         periodo=("urgenti " if urgenti else "importanti " if "importanti" in c else "")+periodo)
            if not ms:
                return _esito("Nessuna mail non letta "+stato["periodo"]+".",stato)
            if lista:
                return _elenco(ms,stato)
        ids = stato["lista"]
        pos = stato.get("scelta")
        if not ids:
            return _esito("L’elenco era vuoto. Mi chieda di ricontrollare le mail non lette.",stato)
        if not ricordo and indice and not (indice[0]=="prima" and "di prima" in c):
            k = indice[0]
            if k in _ORD:
                pos = _ORD.index(k)
            elif k in ("piu recente","ultima","penultima"):
                pos = int(k=="penultima")
            elif k.startswith("numero ") or selezione or re.search(r"\bmail "+k+r"\b",c):
                pos = int(k.split()[-1])-1
        if "successiva" in c and pos is not None:
            pos += 1
        if "precedente" in c and pos is not None:
            pos -= 1
        if nome and not ricordo and not ritorno and not indice and not lista:
            parole = lettura.parole(nome[1])
            punteggi = [(len(parole & lettura.parole(ms[k].mittente+" "+ms[k].oggetto)), i)
                         for i,k in enumerate(ids) if k in ms]
            massimo = max((n for n,_ in punteggi),default=0)
            possibili = [i for n,i in punteggi if n==massimo and n]
            if not possibili:
                return _esito("Non individuo questa mail nell’elenco. Quale numero intende?", stato)
            if len(possibili)>1:
                return _esito("Quale mail intende tra le numero "+", ".join(str(i+1) for i in possibili[:6])+"?",stato)
            pos = possibili[0]
        if pos is None and len(ids)==1:
            pos = 0
        if pos is None or not 0<=pos<len(ids):
            return _esito("Quale mail dell’elenco intende? Mi indichi il numero.",stato)
        m = ms.get(ids[pos])
        if not m and not urgenti:
            m = ritrova(stato, ids[pos])
        if not m:
            return _esito("Quella mail non è più disponibile nell’elenco. Aggiorni l’elenco con «Leggimi le mail non lette».",stato)
        origine = None
        if specifica and not (esplicita or ritorno or citazione or selezione or richiesta or _DOMANDA.search(c)):
            origine = lettura.fonte(m)
            if not (lettura.parole(c) & lettura.parole(m.oggetto+" "+origine[0])):
                return
        if stato["scelta"]!=pos:
            stato.update(scelta=pos, controlli=[])
        if ricordo:
            punti = " e ".join({"azione":"se c’è qualcosa da fare", "scadenza":"se è indicata una scadenza"}[k] for k in stato["controlli"])
            return _esito(f"Parlavamo della mail {pos+1}, «{lettura.oggetto(m)}»." +
                          (" Mi ha chiesto di verificare "+punti+"." if punti else ""),stato)
        if richiesta:
            stato["controlli"] = list(dict.fromkeys(stato["controlli"]+richiesta))
        if re.search(r"\b(?:quando e arrivata|a che ora e arrivata|quando l ho ricevuta)\b",c):
            frase = "Ricevuta il "+datetime.fromtimestamp(m.ora).strftime("%d/%m alle %H:%M")+"."
        else:
            frase = lettura.risposta(m,c,richiesta,origine)
        if stato.get("periodo")=="dell’avviso":stato["assenso_usato"]=True
        return _esito(f"Mail {pos+1} · "+frase,stato)
    except (OSError, sqlite3.Error, LookupError, TypeError, ValueError):
        if lista or esplicita or ("attiva" in locals() and attiva):
            return _esito("Non riesco a verificare la posta sul Mac in questo momento.")
