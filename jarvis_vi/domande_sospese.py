"""Richieste di sola consultazione su WhatsApp. Nessuna delega a strumenti di scrittura."""
import time, re, hashlib, threading, json, logging
from archivio_locale import connessione
import vi_ripresa, dialogo_whatsapp as dialogo
from . import argomenti, fatti_web, regole, conferma_whatsapp

SCHEMA=(
"CREATE TABLE IF NOT EXISTS rinvii_wa(chiave TEXT PRIMARY KEY,creata REAL,n INTEGER)",
"""CREATE TABLE IF NOT EXISTS domande_wa(
 chiave TEXT PRIMARY KEY, profilo TEXT NOT NULL, domanda TEXT NOT NULL,
 stato TEXT NOT NULL, creata REAL NOT NULL, prossima REAL NOT NULL,
 tentativi INTEGER DEFAULT 0, audio INTEGER, risposta TEXT, fonte TEXT, locale INTEGER NOT NULL DEFAULT 0)""",
"CREATE INDEX IF NOT EXISTS da_cercare ON domande_wa(stato,prossima)",
"CREATE TABLE IF NOT EXISTS tema_wa(profilo TEXT PRIMARY KEY, contenuto TEXT NOT NULL)")
_POST=re.compile(r"\s*[,.;?! ]*\b(?:e )?(?:poi )?(?:fammi sapere|aggiornami|rispondimi|avvisami|ricontattami|scrivimi)(?: su whatsapp)? (?:appena (?:lo sai|puoi|trovi la risposta)|quando (?:lo sai|puoi|hai la risposta)|pi[uù] tardi|dopo|in seguito|con calma)(?: su whatsapp)?[?!. ]*$",re.I)
_MANCANTE=re.compile(r"non (?:ho trovato|riesco a (?:verificare|confermare|trovare)|sono riuscito a (?:verificare|trovare)|ho (?:dati|informazioni|una risposta|fonti)|so rispondere)|limite temporaneo|riprova tra poco|nessuna fonte",re.I)

def pubblica(q,env):
    return bool(9<len(q)<=300 and argomenti._FATTO.match(q) and argomenti._pubblica(q)
                and dialogo._pubblico(q,env) and not re.search(r"\b(?:sua|mio|mia|nostr\w*|lui|lei|quell\w*|quest\w*|ieri|domani|oggi|qui|privat\w*|password|pin|iban|codice fiscale|senza web)\b",q,re.I))

def locale(q,env):
    if not (9<len(q)<=300 and re.match(r"(?i)^(?:chi|quali?|quanto|quando|dove|che cosa|cosa|come|cerca|verifica|mi dici)\b",q)):return False
    if re.search(r"(?i)\b(?:invia|manda|scrivi|elimina|posta|email|mail|allega|autorizza|password|codice|iban|pin|otp|segreto)\b",q):return False
    return bool(re.search(r"(?i)\b(?:nelle note|nel vault|secondo cervello|second brain|banca dati)\b",q) or dialogo.contiene_cliente(q,env))

def nel_vault(q,env):
    import fonti_vault as f
    from . import sintesi
    import aree_lettura
    if not aree_lettura.vault(env):return
    q=re.sub(r"(?i)\b(?:nelle note|nel vault|nel secondo cervello|nel second brain|nella banca dati)\b","",q)
    righe=f.cerca(f.radice(env),q)
    if not righe or f.discordi(righe):return
    r=righe[0]
    if (not r.chiavi or not sintesi.sicura(r.testo) or f.PERICOLO.search(r.testo)
            or re.search(r"@|https?:|/Users/|\b(?:password|token|otp|iban|pin|api key)\b",r.testo,re.I)):return
    return "Nelle note ho trovato questo passaggio. "+r.testo[:550],["locale"]

def tema(db,p,dati=None):
    # Solo dialogo pubblico descrittivo, senza flussi di autorizzazione.
    with connessione(db,SCHEMA) as c:
        if dati is None:
            r=c.execute("SELECT contenuto FROM tema_wa WHERE profilo=?",(p,)).fetchone()
            return dict(json.loads(r[0]),ora=time.monotonic()) if r else {}
        c.execute('DELETE FROM tema_wa WHERE profilo=?',(p,))
        if dati.get('tipo')=='ricerca':
            info={k:dati[k] for k in ('tipo','domanda','richieste') if k in dati}
            c.execute('INSERT INTO tema_wa VALUES (?,?)',(p,json.dumps(info)))

def accoda(db,p,q,audio,ritardo,interna=False):
    ora=time.time()
    k=hashlib.sha256((p+' '+' '.join(q.casefold().strip(' ?.!').split())).encode()).hexdigest()
    with connessione(db,SCHEMA) as c:
        c.execute('BEGIN IMMEDIATE')
        r=c.execute('SELECT stato FROM domande_wa WHERE chiave=?',(k,)).fetchone()
        if r and r[0] in ('attesa','ricerca','pronta','invio','incerto'):
            if r[0] in ('invio','incerto'):return "Ho già tentato la consegna. Per evitare duplicati non la ripeto.",{}
            c.execute("UPDATE domande_wa SET audio=max(audio,?) WHERE chiave=?",(int(audio),k))
            return "La domanda è già in sospeso. Ti aggiorno qui.",{}
        c.execute("INSERT OR REPLACE INTO domande_wa(chiave,profilo,domanda,stato,creata,prossima,audio,locale) VALUES(?,?,?,'attesa',?,?,?,?)",(k,p,q,ora,ora+ritardo,int(audio),int(interna)))
    return "Ho salvato la domanda. Controllo le fonti e ti aggiorno qui.",{}

def prima(db,p,t,env,audio):
    if re.fullmatch(r"(?:quali |che |mostrami le )?(?:domande|ricerche) (?:sono |ho )?(?:ancora )?(?:in sospeso|aperte|in corso)[?.! ]*",t,re.I):
        with connessione(db,SCHEMA) as c:
            n=c.execute("SELECT count(*) FROM domande_wa WHERE profilo=? AND stato IN ('attesa','ricerca','pronta')",(p,)).fetchone()[0]
            incerti=c.execute("SELECT count(*) FROM domande_wa WHERE profilo=? AND stato IN ('incerto','rifiutata','riservata')",(p,)).fetchone()[0]
        if incerti:return f"Ricerche ancora in corso, {n}. Risposte senza conferma di consegna, {incerti}."
        return ("Non ci sono ricerche in sospeso." if n==0 else "Una ricerca è in sospeso." if n==1 else f"Ci sono {n} ricerche in sospeso."),{}
    if re.fullmatch(r"(?:annulla|ferma|interrompi) (?:tutte )?le (?:ricerche|domande) (?:in sospeso|aperte|in corso)[.! ]*",t,re.I):
        with connessione(db,SCHEMA) as c:
            n=c.execute("DELETE FROM domande_wa WHERE profilo=? AND stato IN ('attesa','ricerca','pronta')",(p,)).rowcount
        return ("Ho interrotto le ricerche in sospeso." if n else "Non ci sono ricerche da interrompere."),{}
    m=_POST.search(t)
    if m:
        q=t[:m.start()].strip(' ,.!?')
        if locale(q,env):return accoda(db,p,q,audio,90,True)
        if pubblica(q,env):return accoda(db,p,q,audio,90)

def dopo(db,p,t,env,audio,risposta):
    if _MANCANTE.search(risposta) and locale(t,env):return accoda(db,p,t,audio,35,True)
    if _MANCANTE.search(risposta) and pubblica(t,env):
        return accoda(db,p,t,audio,35)

def esegui(db,env,wa,leggi):
    cfg=leggi('whatsapp')
    if not wa.pronto(cfg) or cfg.get('numero')!=leggi('destinatario').get('numero'):return
    num=cfg['numero']
    if conferma_whatsapp.modalita(cfg,num)!='automatica':return
    p=vi_ripresa.impronta(cfg['mittente'],num)
    ora=time.time()
    with regole.turno():
        manda=0<=ora-cfg.get('ultimo_ingresso',0)<wa.FINESTRA and not regole.piano().riservata
    with connessione(db,SCHEMA) as c:
        c.execute('BEGIN IMMEDIATE')
        r=c.execute("SELECT * FROM domande_wa WHERE profilo=? AND (stato='attesa' OR (stato='pronta' AND ?)) AND prossima<=? ORDER BY prossima LIMIT 1",(p,manda,ora)).fetchone()
        if not r:return
        k,q=r['chiave'],r['domanda']
        if r['stato']=='attesa':
            c.execute("UPDATE domande_wa SET stato='ricerca',prossima=? WHERE chiave=?",(ora+300,k))
    if r['stato']=='attesa':
        esito=None
        try:
            if r['locale']:esito=nel_vault(q,env)
            elif pubblica(q,env):esito=fatti_web.rispondi(q,env)
        except Exception as e:logging.warning('Verifica differita: %s',type(e).__name__)
        if esito and esito[0] and esito[1] and not r['locale']:
            esito=(argomenti._MISURA.sub(argomenti._gruppi,esito[0]),esito[1])
        valido=bool(esito and esito[0] and esito[1] and not _MANCANTE.search(esito[0])
                    and not argomenti.diario_jarvis._RISERVATO.search(esito[0]))
        with connessione(db,SCHEMA) as c:
            if not valido and r['tentativi']<2:
                c.execute("UPDATE domande_wa SET stato='attesa',tentativi=tentativi+1,prossima=? WHERE chiave=? AND stato='ricerca'",(time.time()+(120,600)[r['tentativi']],k))
            else:
                testo,fonte=(esito[0],esito[1][0]) if valido else ("Non ho trovato una risposta verificabile dopo tre tentativi.",'')
                c.execute("UPDATE domande_wa SET stato='pronta',tentativi=tentativi+1,risposta=?,fonte=?,prossima=? WHERE chiave=? AND stato='ricerca'",(testo,fonte,time.time(),k))
        return
    if not (locale(q,env) if r["locale"] else pubblica(q,env)):
        with connessione(db,SCHEMA) as c:
            c.execute("UPDATE domande_wa SET stato='riservata' WHERE chiave=?",(k,))
        return
    with regole.turno():
        if regole.piano().riservata:return
    with connessione(db,SCHEMA) as c:
        if c.execute("SELECT 1 FROM ingressi_wa WHERE esito IN ('lettura','invio','in coda') LIMIT 1").fetchone():return
        if not c.execute("UPDATE domande_wa SET stato='invio' WHERE chiave=? AND stato='pronta'",(k,)).rowcount:return
    stato='incerto'
    try:
        msg='Riprendo la tua domanda «'+q.strip(' ?')+'». '+r['risposta']
        if r['audio']:
            from .voce_richiesta import parlato
            msg=parlato(msg)

        msg=dialogo.formato(msg,{} if r['audio'] or r['locale'] else {'fonte_pubblica':r['fonte']})
        esito=wa.invia(msg,True,cfg,vocale=bool(r['audio']),risposta_a=num)
        if esito in ('accettato testo','accettato vocale'):
            stato='accettata'
            from . import voce_richiesta
            voce_richiesta.ricorda(db,p,None if r['locale'] else r['risposta'])
        elif esito in ('vocale non disponibile','rifiutato 429'):
            with connessione(db,SCHEMA) as c:
                c.execute("INSERT INTO rinvii_wa VALUES (?,?,1) ON CONFLICT(chiave) DO UPDATE SET n=CASE WHEN creata=excluded.creata THEN n+1 ELSE 1 END,creata=excluded.creata",(k,r['creata']))
                stato='pronta' if c.execute("SELECT n FROM rinvii_wa WHERE chiave=?",(k,)).fetchone()[0]<3 else 'rifiutata'
        elif esito in ('locale' ,'attesa','scartato'):stato='pronta'
    finally:
        with connessione(db,SCHEMA) as c:
            c.execute("UPDATE domande_wa SET stato=?,prossima=? WHERE chiave=?",(stato,time.time()+60,k))

def avvia(db,env,stop,wa,leggi,online):
    def lavoro():
        primo=True
        while not stop.wait(4):
            try:
                if online():
                    with connessione(db,SCHEMA) as c:
                        if primo:
                            c.execute("UPDATE domande_wa SET stato='attesa',prossima=0 WHERE stato='ricerca'")
                            c.execute("UPDATE domande_wa SET stato='incerto' WHERE stato='invio'")
                        elif c.execute("SELECT 1 FROM domande_wa WHERE stato='ricerca' AND prossima<=?",(time.time(),)).fetchone():
                            c.execute("UPDATE domande_wa SET stato='attesa' WHERE stato='ricerca' AND prossima<=?",(time.time(),))
                        pronta=c.execute("SELECT 1 FROM domande_wa WHERE stato IN ('attesa','pronta') AND prossima<=? LIMIT 1",(time.time(),)).fetchone()
                    primo=False
                    if not pronta:continue
                    esegui(db,env,wa,leggi)
            except Exception as e:logging.warning('Coda domande: %s',type(e).__name__)
    threading.Thread(target=lavoro,daemon=True,name='domande-sospese').start()
