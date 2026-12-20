"""L'avviso conserva impronte di messaggi, mai il contenuto o gli indirizzi."""
import hashlib
import json
import re
import sqlite3
import time
import posta_mac
import resoconto
from archivio_locale import connessione
from . import bollettino, conferma_whatsapp, lettura_posta_wa as lettura, posta_whatsapp as posta, regole

_SCHEMA=("CREATE TABLE IF NOT EXISTS vi_avvisi_posta(utente TEXT,uscita TEXT PRIMARY KEY,ora INTEGER,lista TEXT)",)

def _utente(cfg):
    return hashlib.sha256((str(cfg['mittente'])+'|'+str(cfg['numero'])).encode()).hexdigest()

def _mail(r):
    i,da,oggetto,estratto,ts=r
    return bollettino.Mail(i,da or '',oggetto or '',estratto or '',ts,3)

def registra(db,cfg,uscita,righe):
    if not uscita or not righe:return
    dati=[(r[0],posta.impronta(_mail(r))) for r in righe]
    with connessione(db,_SCHEMA) as c:
        c.execute('INSERT OR IGNORE INTO vi_avvisi_posta VALUES (?,?,?,?)',
                  (_utente(cfg),uscita,int(time.time()),json.dumps(dati)))

def _elenco(db,cfg,citazione):
    with connessione(db,_SCHEMA) as c:
        sql="SELECT ora,lista FROM vi_avvisi_posta WHERE utente=?"
        args=[_utente(cfg)]
        if citazione:
            sql+=" AND uscita=?"
            args.append(citazione)
        r=c.execute(sql+" ORDER BY ora DESC,rowid DESC LIMIT 1",args).fetchone()
        if citazione and not r:return None
        if not r:
            vecchio=c.execute("""SELECT ora FROM avvisi WHERE esito LIKE '%accettato%'
                AND (testo LIKE '%messaggi da controllare nella posta%' OR testo LIKE '%richieste di clienti non lette%')
                ORDER BY ora DESC LIMIT 1""").fetchone()
    if not r:
        if not vecchio:return [],"Non trovo un avviso di posta recente."
        istante=vecchio[0]
        righe=resoconto.posta(istante,1)[2]
        if not righe:
            from . import ricerca_letture
            possibili=[m for m,out in ricerca_letture.posta_archiviata()
                        if not out and istante-86400<=m.ora<=istante
                        and resoconto.cliente(m.mittente,m.oggetto,m.anteprima)]
            if possibili:
                return sorted(possibili,key=lambda m:-m.ora),"L’avviso non aveva identificativi. Queste mail dello stesso intervallo potrebbero corrispondere."
            return [],"Il vecchio avviso non conteneva riferimenti precisi. Non trovo mail corrispondenti in quell’intervallo. Ricordi chi scriveva?"
        return [_mail(x) for x in righe],"L’avviso precedente non aveva riferimenti precisi. Queste sono le possibili corrispondenze."
    attese=json.loads(r[1])
    from . import ricerca_letture
    ids=dict(attese)
    _,indice=posta_mac._archivi()
    with posta_mac._apri(indice) as con:
        righe=con.execute(ricerca_letture._INBOX,(r[0]-86400-300,r[0]+60))
        trovate={m.ident:m for m in map(_mail,righe) if m.ident in ids and posta.impronta(m)==ids[m.ident]}
    # Le mail aperte dopo l'avviso non sono più tra le non lette.
    if len(trovate)<len(ids):
        for m,inviata in ricerca_letture.posta_archiviata():
            if not inviata and m.ident in ids and posta.impronta(m)==ids[m.ident]:
                trovate[m.ident]=m
                if len(trovate)==len(ids):break
    nota=""
    mancanti=set(ids)-set(trovate)
    if mancanti:
        from dataclasses import replace
        for m in posta.ricevute(300,cartelle=("/cestino","/trash","/deleted messages","/deleted%20messages")):
            for i in list(mancanti):
                if posta.impronta(replace(m,ident=i))==ids[i]:
                    mancanti.remove(i)
                    nota="La mail segnalata è nel Cestino. La salto." if len(ids)==1 else "Ho escluso la posta nel Cestino."
            if not mancanti:break
        if mancanti:nota+=" Non ritrovo tutte le mail segnalate."
    return [trovate[i] for i,_ in attese if i in trovate],nota.strip()

def _risposta(t,stato=None):
    testo,extra=posta._esito(t,stato)
    extra["_privata_wa"]=True
    return testo,extra

def _newsletter(m):
    if resoconto._ESCLUDI.search(" ".join((m.mittente,m.oggetto,m.anteprima))):return True
    for raw in lettura.posta_esecutiva._messaggi_locali(m):
        msg=lettura.email.message_from_bytes(raw,policy=lettura.policy.default)
        if lettura.parseaddr(str(msg.get("From","")))[1].casefold()!=m.mittente.casefold() or str(msg.get("Subject",""))!=m.oggetto:continue
        if msg.get("List-Unsubscribe") or msg.get("List-Id") or str(msg.get("Precedence","")).lower() in ("list","bulk"):return True
        corpo,tipo=lettura.fonte(m)
        if resoconto._ESCLUDI.search(corpo):return True
        if tipo not in ("anteprima","oggetto"):return False
    return None

def turno(env,db,riferimento,testo,cfg,citazione=None,inoltrato=False):
    if inoltrato or not cfg or not cfg.get('numero') or conferma_whatsapp.modalita(cfg,cfg['numero'])!='automatica':return
    c=lettura.norm(testo)
    filtro=bool(re.fullmatch(r"(?:(?:si|ok|leggimele|leggile|leggimela|ma|per favore) )*(?:solo se non (?:sono|e|si tratta di)|escludi|tranne|senza|salta|evita|escludendo) (?:(?:le|una|delle) )?newsletter(?: grazie)?",c))
    if filtro:c="mail segnalate"
    if re.search(r'\b(?:invia|rispondi|inoltra|cancella|elimina|sposta|scrivi|non|annulla|bozza|manda a)\b',c.replace('non lette','')):return
    if not citazione and re.fullmatch(r"(?:puoi |mi )?(?:segnalami|segnalarmi|segnali|notificami|notificarmi) (?:l |la )?(?:ultima (?:e ?mail|mail)(?: arrivata| ricevuta)?|mail piu recente)",c):
        if regole.piano().solo_urgenti:return _risposta("Ho attivo il filtro per le sole urgenze.")
        from . import ricerca_letture
        try:
            ultimo=max(posta.ricevute(2),key=lambda m:m.ora,default=None)
            if not ultimo:return _risposta("Non trovo messaggi in arrivo.")
            trovato=next((m for m,out in ricerca_letture.posta_archiviata() if not out and
                (m.ora,m.mittente,m.oggetto)==(ultimo.ora,ultimo.mittente,ultimo.oggetto)),None)
            if not trovato:return posta.ultima_ricevuta()
            if lettura.riservato(ultimo):return _risposta("L’ultima mail contiene dati di accesso o contenuto protetto.")
            k=posta.impronta(trovato)
            stato=dict(lista=[k],riferimenti={k:trovato.ident},scelta=0,controlli=[],pagina=0,periodo="dell’avviso")
            frase,extra=_risposta("L’ultima mail ha per oggetto «"+lettura.oggetto(ultimo)+"». Vuoi che te la legga?",stato)
            extra["_avviso_richiesto"]=[(trovato.ident,trovato.mittente,trovato.oggetto,"",trovato.ora)]
            return frase,extra
        except (OSError,ValueError,TypeError,LookupError,sqlite3.Error):
            return _risposta("Non riesco a identificare l’ultima mail con certezza.")
    avviso=bool(re.search(r'\b(?:avvis\w*|notific\w*|segnal\w*|da controllare|da verificare|di cui mi hai parlato|mi hai detto|hai appena detto)\b',c))
    mail=bool(re.search(r'\b(?:e ?mail|mail|posta|messaggi|richieste di clienti)\b',c))
    if not citazione and not avviso and not re.search(r"\b(?:mandami|scrivimi|spedisci|conferma|confermo|rispondere|risposta|replica)\b",c):
        stato,attivo=posta.precedente(db,riferimento,None)
        if attivo and stato.get("periodo")=="dell’avviso":
            if c in ("ok","si","va bene","ok grazie","si grazie","okay"):
                return posta.assenso_avviso(db,riferimento,testo)
            if re.search(r"^(?:(?:si|ok|per favore|puoi|mi) )*(?:legg|rilegg|dimmi|riassum|cosa dice|che cosa dice|qual e l oggetto|chi scrive|chi ha scritto|chi l ha mandata|chi l ha inviata|da chi|la prima|la seconda|la terza|quella|quando e arrivata)",c):
                seguito=posta.gestisci(db,riferimento,testo,None)
                if seguito:
                    frase,extra=seguito
                    extra["_privata_wa"]=True
                    return frase,extra
    breve=bool(c) and set(c.split())<=set('ok|si|allora|per favore|puoi|me|le|mi|pure|quali|sono|queste|quelle|e|quale|che|cosa|dicono|dice|di|chi|dimmi|leggi|leggerle|leggimele|leggimeli|leggimela|leggile|leggili|leggila|dettagli|parlano|mostramele|riassumimele|fammi|sentire|grazie'.split('|')) and c not in ('ok','si') and bool(re.search(r'legg|qual|dicon|dice|dettagli|mostra|riassum|sentire|di chi',c))
    breve=breve or c in {"ok","si","si grazie","va bene","ok leggile","si leggimele"}
    if not (filtro or (avviso and mail) or (citazione and (breve or mail)) or breve):return
    try:
        if breve and not citazione and not (avviso and mail):
            with connessione(db,_SCHEMA) as con:
                last=con.execute("SELECT max(ora) FROM ingressi_wa WHERE esito LIKE 'accettato%'").fetchone()[0] or 0
                recente=con.execute("SELECT max(ora) FROM vi_avvisi_posta WHERE utente=?",(_utente(cfg),)).fetchone()[0]
                if not recente or recente<=last:return
        risultato=_elenco(db,cfg,citazione)
        if risultato is None:return
        ms,nota=risultato
        if not ms:return _risposta(nota)
        if regole.piano().solo_urgenti:
            urgenti={posta.impronta(m) for m in bollettino.non_lette(tutte=True) if m.livello==0}
            ms=[m for m in ms if posta.impronta(m) in urgenti]
            if not ms:return _risposta("Nessuna mail urgente fra quelle segnalate.")
        if filtro:
            valutate=[(m,_newsletter(m)) for m in ms]
            ms=[m for m,n in valutate if n is False]
            if any(n is None for m,n in valutate):nota+=" Non posso escludere che una delle mail sia una newsletter. La salto."
            if not ms:return _risposta(nota.strip() or "Ho escluso le newsletter. Non restano altre mail nell’avviso.")
        elenco=[nota] if nota else []
        ids={}
        for i,m in enumerate(ms[:10],1):
            ids[posta.impronta(m)]=m.ident
            if lettura.riservato(m):
                elenco.append(f"{i}. Mail con dati di accesso o contenuto protetto.")
                continue
            mittente=lettura.sintesi.breve(m.mittente.split('@')[0].replace('.',' '),55,'Mittente sconosciuto')
            frase=f"{i}. Da {mittente}, {lettura.oggetto(m)}."
            parti=list(lettura.frasi(m.anteprima))
            if parti and not lettura._PRIVATO.search(parti[0]):
                frase+=" "+lettura.sintesi.breve(parti[0],135,'Anteprima non disponibile.')
            elenco.append(frase)
        if len(ms)>10:elenco.append("Ho riportato le prime dieci.")
        elenco.append("Quale ti leggo?" if len(ids)>1 else "Vuoi che te la legga?")
        stato=dict(lista=list(ids),riferimenti=ids,scelta=0 if len(ids)==1 else None,controlli=[],pagina=0,periodo="dell’avviso")
        if filtro and len(ms)==1 and not lettura.riservato(ms[0]):
            return _risposta((nota+" "+lettura.risposta(ms[0],"leggimela",False)).strip(),stato)
        return _risposta("\n".join(elenco),stato)
    except (OSError,ValueError,TypeError,LookupError,sqlite3.Error):
        return _risposta("Non riesco a verificare la posta in questo momento.")
