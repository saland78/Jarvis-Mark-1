"""Unico ingresso per chat personale autenticata e scrivania loopback."""
import re,time,sqlite3
from contextlib import closing
from pathlib import Path
from . import archivio_bozze as ab, risolutore_live as nlu, composizione_wa as comp
from . import risposta_posta_wa as posta, bozza_diretta as bozza, continuita_mail as multi
from . import stato_bozze as controllo
from . import invii, regole, voce_live, decisione_posta
from .lettura_posta_wa import norm

def _label(row):
    return str(row['ordinal'])+'. '+(row['subject'] or 'Senza oggetto')[:70]+' per '+(row['recipient'] or 'destinatario da indicare')

def _elenco(ar,keys=()):
    m={x['draft_id']:x for x in ar.righe}
    righe=[_label(m[k])+' — '+controllo.dettaglio(ar,m[k]) for k in (keys or m) if k in m]
    return '\n'.join(righe)[:3100] or 'Non ho bozze aperte.'

def _risposta(s):
    return posta._esito(s)

_CONFERME_PROPOSTE = {
    'vi-': {'si', 'ok', 'okay', 'va bene', 'confermo', 'salva la regola', 'procedi', 'si confermo', 'no', 'annulla', 'lascia perdere'},
    'stile-': {'si', 'ok', 'procedi', 'annulla', 'no', 'confermo', 'confermo la preferenza', 'salva la regola'},
    'regola-': {'si', 'confermo', 'salva la regola', 'ok', 'no', 'annulla'},
}

def _proposta_continua(t, direzione_id):
    if not isinstance(direzione_id, str):
        return False
    prefisso = next((p for p in _CONFERME_PROPOSTE if direzione_id.startswith(p)), None)
    if prefisso is None:
        return False
    if norm(t) in _CONFERME_PROPOSTE[prefisso]:
        return True
    if prefisso == 'vi-':
        import vi_correzioni
        vi_correzioni.scarta(direzione_id)
    elif prefisso == 'stile-':
        from . import apprendimento
        apprendimento.scarta(direzione_id)
    else:
        import direzione
        direzione.scarta(direzione_id)
    return False

def _salva(ar,k,s,esito,mac):
    if not esito:return
    testo,extra=esito
    d=extra.get('_anteprima_wa')
    if d:
        m=d['dati']
        base=dict(a=m['a'],oggetto=m['oggetto'],corpo=m['corpo'],files=d['file_originali'],richiesta=True)
        if not d['stato'].get('diretta'):base['stato']=d['stato']
        if s and s.get('tono'):base['tono']=s['tono']
        k=ar.save(base,k,'draft' if mac else 'pending_confirmation',d['impronta'])
        ar.mem['pending_action']='review' if mac else 'confirm'
        d['draft_id']=k
        if mac:
            return _desktop(base)
    elif s:
        if s.get('ultimo_passo'):s['ultimo_passo']=list(s['ultimo_passo'])
        ar.save(s,k)
        ar.mem['pending_action']='fill'
    return esito

def _desktop(s):
    testo='Destinatario: '+(s.get('a') or 'da indicare')+'\nOggetto: '+(s.get('oggetto') or 'da indicare')+'\n'+s.get('corpo','')
    if s.get('files'):
        testo+='\nAllegati: '+', '.join(comp.nome_visibile(f) for f in s['files'])
    return testo+'\nPuoi riprenderla su WhatsApp per confermare.',dict(testo_integrale=True,voce='Hai la bozza sullo schermo.')

def _mostra(env,ar,k,mac,nota=''):
    s=ar.get(k)
    if not s:return None
    ar.focus(k)
    if mac:return _desktop(s)
    return _salva(ar,k,s,comp._passo(env,ar.owner,s,nota),mac)

def _riapri(ar,db):
    # Il registro di consegna è autorevole anche dopo un arresto fra SMTP e commit.
    for row in ar.righe:
        if not row['idempotency_key']:continue
        with closing(sqlite3.connect(Path(db).resolve().as_uri()+'?mode=ro',uri=True)) as con:
            if not con.execute("select 1 from sqlite_master where name='vi_consegne_mail'").fetchone():break
            record=con.execute("select stato from vi_consegne_mail where impronta=?",(row['idempotency_key'],)).fetchone()
        if record and record[0]!=row['delivery']:
            ar.stato(row['draft_id'],'sent' if record[0] in ('smtp_accettata','smtp_senza_copia','accettata') else 'failed',record[0])
    ar.righe=[x for x in ar.righe if x['draft_id'] in ar.stack]

def _gestisci(env,db,ar,t,d,mac,m,cfg,ora,vocale,citazione,verificata):
    p=ar.owner
    i=d.intent
    c=norm(t)
    k=d.active_entity
    s=ar.get(k)
    attesa=posta._attese.get(p)
    riga=next((x for x in ar.righe if x['draft_id']==ar.active),None)
    if attesa and (not riga or riga['status']!='pending_confirmation' or attesa.get('draft_id')!=ar.active
                   or attesa['impronta']!=riga['idempotency_key']):
        posta._ritira(p)
        attesa=None
    if i=='blocked':
        posta._ritira(p)
        return _risposta('Per le fatture serve la tua conferma sul portale SdI.' if 'fattur' in c or 'sdi' in c else
                         'Uso solo la casella aziendale. Serve una conferma per ciascuna mail. Nessun invio.')
    if i=='pause':
        posta._ritira(p)
        ar.mem.update(queue=[],pending_action='paused')
        if ar.active:ar.stato(ar.active,'draft')
        return _risposta('Ho fermato gli invii. Nessuna operazione eseguita. '+controllo.riepilogo(ar))
    if i=='list_drafts':
        return _risposta(_elenco(ar))
    if i=='clarify':
        if 'quei due' in c:return _risposta('A quali due mittenti vuoi rispondere?')
        return _risposta('Quale intendi?\n'+_elenco(ar,d.targets))
    if i=='status_check' and ('mail' in c or ar.righe):
        if 'arriv' in c or 'partita' in c:
            return _risposta('La conferma del server non dimostra la consegna. Per quale oggetto vuoi controllare?')
        return _risposta(controllo.riepilogo(ar))
    if i=='read_mail' and 'ha risposto' in c:
        from . import bollettino
        nomi=nlu.riferimenti(t,ar,nlu.config(ar))
        if len(nomi)>1:return _risposta('Di quale destinatario parli?\n'+_elenco(ar,nomi))
        persona=ar.get(next(iter(nomi))) if nomi else s
        if not persona or not persona.get('a') or (not nomi and re.search(r'risposto \w+',c)):
            return _risposta('Di chi vuoi controllare la risposta?')
        ar.mem['last_tool']='read_mail'
        try:
            ricevute=bollettino.non_lette(tutte=not regole.piano().solo_urgenti)
        except (OSError,sqlite3.Error):
            return _risposta('Non riesco ad accedere alla posta sul Mac.')
        indirizzo=persona['a']
        trovate=[x for x in ricevute if x.mittente.casefold()==indirizzo.casefold()]
        oggetto=norm(persona.get('oggetto',''))
        stessa=any(oggetto and norm(re.sub(r'^(?:re|r|rif) *: *','',x.oggetto,flags=re.I))==oggetto for x in trovate)
        scope='nelle mail urgenti non lette' if regole.piano().solo_urgenti else 'tra le non lette'
        if stessa:return _risposta(f'Ho trovato una mail di {indirizzo} con lo stesso oggetto {scope} degli ultimi sette giorni.')
        if trovate:return _risposta(f'Ci sono mail di {indirizzo} {scope} degli ultimi sette giorni, ma non posso collegarle a questa bozza.')
        return _risposta(f'Non trovo messaggi di {indirizzo} {scope} degli ultimi sette giorni.')
    if i=='read_mail' or i=='briefing':
        ar.mem['last_tool']=i
        return
    if i=='queue_mail':
        posta._ritira(p)
        if not d.targets:return _risposta('Quali bozze vuoi mettere in coda?\n'+_elenco(ar))
        escluse=[x['draft_id'] for x in ar.righe if x['draft_id'] in d.targets and not controllo.pronta(ar,x)]
        if escluse:
            return _risposta('Coda invariata. Prima va completata la verifica.\n'+_elenco(ar,escluse))
        ar.mem['queue']=list(d.targets)
        ar.mem['pending_action']='review_each'
        return _risposta('Ho messo le bozze in questo ordine. Ogni invio richiede la tua conferma.\n'+_elenco(ar,d.targets))
    if c in ('avanti','prossima','la prossima','mostra la prossima','inizia','procedi con la coda') and ar.mem.get('queue'):
        k=next((x for x in ar.mem['queue'] if x in ar.stack),None)
        if k:
            posta._ritira(p)
            return _mostra(env,ar,k,mac)
    if d.origin=='llm' and i not in ('other','briefing','read_mail','draft_mail','select_draft','send_mail','cancel_draft'):
        if not s:return
        return _risposta('Vuoi modificare la bozza per '+(s.get('a') or 'il destinatario da indicare')+'?')
    if d.origin=='llm' and i in ('send_mail','select_draft','cancel_draft') and not k:
        return _risposta('Intendi preparare una mail?' if i=='draft_mail' else 'Ti riferisci a una delle bozze aperte?')
    if i=='cancel_draft' and not s:return _risposta('Quale bozza vuoi scartare?\n'+_elenco(ar)) if ar.righe else None
    if i=='cancel_draft' and s:
        posta._ritira(p)
        if ar.mem.get('discard')==k and c in ('scarta','confermo scarto','scarta la bozza','annulla definitivamente','si scartala','scartala'):
            ar.mem['queue']=[x for x in ar.mem.get('queue',[]) if x!=k]
            ar.stato(k,'discarded')
            ar.mem.pop('discard',None)
            return _risposta('Bozza scartata. Le altre sono rimaste intatte.')
        ar.focus(k)
        ar.mem['discard']=k
        return _risposta('Vuoi scartare la bozza '+_label(next(x for x in ar.righe if x['draft_id']==k))+'?')
    if i=='select_draft':
        posta._ritira(p)
        origine=ar.get(ar.active)
        assegna=bool(re.match(r'^(?:allega\w*|aggiungi\w*|abbina\w*|metti\w*)\b',c) or
                     re.fullmatch(r'(?:(?:la|alla|per la|nella|sulla) )?(?:(?:bozza|mail|numero) )?(?:'+
                                  '|'.join(nlu.ORD)+r'|[0-9]+)(?: bozza| mail)?',c))
        if origine and origine.get('da_assegnare') and s and d.targets and assegna:
            files=origine.pop('da_assegnare')
            if k!=ar.active:ar.save(origine,ar.active)
            else:s=origine
            for file in files:comp._aggiungi(s,file)
            s.pop('attende_file',None)
            return _salva(ar,k,s,comp._passo(env,p,s),mac)
        return _mostra(env,ar,k,mac)
    if i=='send_mail' and not posta.comando(t):
        posta._ritira(p)
        return _mostra(env,ar,k,mac)
    if posta.comando(t):
        if mac:return _risposta('Per inviare serve la conferma sulla singola anteprima.')
        if not attesa:
            if ar.mem.get('queue'):
                return _mostra(env,ar,ar.mem['queue'][0],mac)
            return _mostra(env,ar,k,mac) if s else _risposta('Non ho una bozza attiva. Nessun invio.')
        result=posta.gestisci(env,db,p,t,vocale=vocale,citazione=citazione,ora=ora,inoltrato=False,voce_verificata=verificata)
        _riapri(ar,db)
        if k not in ar.stack:
            ar.mem['queue']=[x for x in ar.mem.get('queue',[]) if x in ar.stack]
            ar.mem['pending_action']='review_each' if ar.mem['queue'] else None
        return result
    if i=='style':
        if nlu.VOCE.search(t):
            ultimo=ar.mem.get('last_public')
            if not ultimo or time.time()-ultimo['time']>DURATA_PUBBLICO:
                return _risposta('Non ho più la risposta precedente sotto mano. A quale argomento ti riferisci?')
            return voce_live.parlato(ultimo['text']),{'_parla_live':True}
        stile=next((x for x in ('cordiale','diretta','asciutta','breve','formale','conciso','professionale') if x in c),'naturale')
        if 'meno formale' in c:stile='naturale'
        if s and not re.search(r'\b(?:da ora|d ora in poi|quando parli|con me|rispondimi|quando rispondi)\b',c):
            posta._ritira(p)
            s['tono']=stile
            corpo=s.get('corpo','')
            if corpo and stile=='cordiale' and 'cordiali saluti' not in corpo.lower():s['corpo']=corpo+'\n\nCordiali saluti'
            if corpo and stile in ('diretta','asciutta','breve','conciso'):
                s['corpo']=re.sub(r'(?i)^(?:volevo solo dirti che |con la presente |ti scrivo per dirti che )','',corpo)
            if corpo!=s.get('corpo'):
                return _salva(ar,k,s,comp._passo(env,p,s),mac)
            ar.save(s,k)
            ar.mem['pending_action']='review'
            return _risposta('Ho impostato il tono per questa bozza. Il testo è invariato.')
        ar.mem['tone']=stile
        return _risposta('Va bene, ne tengo conto per questa conversazione.')
    if i=='other' and not m and (re.search(r'\b(?:meteo|tempo fa|agenda|commess\w*|fattur\w*|prezz\w*|sdi|second brain|vault)\b',c) or
        ('?' in t and not re.search(r'\b(?:scrivi|testo|allegat\w*|mail)\b',c)) or 'voglio dire' in c):
        return
    nuova=multi._NUOVA.match(t)
    if i=='draft_mail' or nuova:
        testo=re.sub(r"(?i)^(?:vorrei |potresti |puoi )?(?:butta giù|metti giù|scrivere|preparare) ","Scrivi ",t)
        testo=re.sub(r"(?i)^.*?\b(?:scrivere|preparare) (un['’]altra|una nuova|una seconda) (?:e-?)?mail ","Nuova mail ",testo)
        nuova=multi._NUOVA.match(testo)
        campi=multi.destinazione(env,testo[nuova.end():] if nuova else testo,vocale)
        if not campi and testo.count('@')==1 and not re.search(r'(?i)\b(?:cc|copia|ccn|bcc|allega\w*)\b',testo):
            recapito=invii._EMAIL.search(testo)
            if recapito:campi=bozza.seguito(env,testo[recapito.start():])
        if not campi and not re.search(r'@|chiocciola',testo,re.I) and re.search(r'\b(?:ristorant\w*|hotel|sito(?: web)?)\b',c):
            return None
        if not campi and ('@' in testo or 'chiocciola' in c):
            return _risposta('Qual è l’unico indirizzo a cui vuoi scrivere?')
        posta._ritira(p)
        files=[]
        if s and s.get('da_assegnare'):
            files=s.pop('da_assegnare')
            ar.save(s,k)
        elif s and not s.get('a') and not s.get('corpo') and not s.get('oggetto'):
            files=s.get('files',[])
        else:
            k=None
        if not s or s.get("a") or s.get('corpo') or s.get('oggetto'):k=None
        base=dict(campi or {},files=files,richiesta=True)
        return _salva(ar,k,base,comp._passo(env,p,base),mac)
    if i=='update_draft' and s:
        t=re.sub(r'(?i)^(aggiungi al testo|continua con|scrivi anche)[, ]+(?:ehm+|eh)[, ]+',r'\1 ',decisione_posta.senza_comando(t))
        if k!=ar.active:
            t=re.sub(r"(?i)^.*?\b(aggiungi al testo|scrivi anche|continua con)\b",r"\1",t)
        dettatura=multi._TESTO_ESPLICITO.match(t)
        oggetto=multi._OGGETTO.match(t)
        corpo=multi._CORPO_ESPLICITO.match(t)
        if oggetto or corpo or dettatura:
            if citazione and citazione!=(attesa or {}).get('uscita'):
                return _risposta('Quella è una vecchia anteprima. A quale bozza aggiungo il testo?')
            posta._ritira(p)
            if dettatura:
                multi.aggiungi_testo(s,dettatura[1].strip())
            elif corpo:
                s['corpo']=bozza._senza_virgolette(corpo[1].strip())
            else:
                if s.get('stato') and not s['stato'].get('diretta'):
                    return _risposta('Per cambiare oggetto prepara una nuova mail separata.')
                valore=oggetto[1].strip()
                campi=bozza.nuova(env,"Scrivi una mail a "+s['a']+" con oggetto "+valore) if s.get('a') else None
                s['oggetto']=campi['oggetto'] if campi else bozza._senza_virgolette(valore)
                if campi and campi['corpo']:s['corpo']=campi['corpo']
                s.pop('stato',None)
            s['richiesta']=True
            return _salva(ar,k,s,comp._passo(env,p,s),mac)
        cambio=re.search(r"(?i)(?:destinatario|indirizzo)(?: di questa bozza)?(?: è| in| con)?[ :]+("+invii._EMAIL.pattern+r")[. !]*$",t)
        titolo=re.search(r"(?i)(?:nell[’']oggetto|cambia (?:l[’'])?oggetto)(?: metti| in| con)?[ :]+(.+)",t)
        if cambio or titolo:
            posta._ritira(p)
            if cambio:
                if s.get('stato') and not s['stato'].get('diretta'):return _risposta('Per cambiare destinatario prepara una nuova mail.')
                s['a']=cambio[1]
            else:
                if s.get('stato') and not s['stato'].get('diretta'):return _risposta('Per cambiare oggetto prepara una nuova mail separata.')
                s['oggetto']=titolo[1].strip()
            s.pop('stato',None)
            return _salva(ar,k,s,comp._passo(env,p,s),mac)
    if mac and not s:return
    if i=='update_draft' and k!=ar.active:
        posta._ritira(p)
        attesa=None
        t=re.sub(r"(?i)^.*?\b(aggiungi al testo|scrivi anche|continua con)\b",r"\1",t)
    if mac and attesa:
        posta._ritira(p)
        attesa=None
    if s and not attesa:
        if s.get('ultimo_passo'):s['ultimo_passo']=tuple(s['ultimo_passo'])
        comp._salva(p,s)
    if m:
        res=comp.documento(env,db,p,m,cfg,ora)
    else:
        res=posta.gestisci(env,db,p,t,vocale=vocale,citazione=citazione,ora=ora,inoltrato=False,voce_verificata=verificata)
    tmp=comp._apri(p)
    sospesa=comp._apri(('sospesa',p))
    if sospesa and k:
        ar.save(sospesa,k)
        k=None
    if res and res[1].get('_anteprima_wa') and s and s.get('a'):
        nuovi=res[1]['_anteprima_wa']['dati']
        if nuovi['a'].casefold()!=s['a'].casefold():k=None
    if tmp or (res and res[1].get('_anteprima_wa')):
        return _salva(ar,k,tmp,res,mac)
    return res

def turno(env,db,p,t,*,mac=False,vocale=False,citazione=None,ora=None,inoltrato=False,verificata=False,m=None,cfg=None,audit=None,direzione_id=None):
    if _proposta_continua(t,direzione_id):return None
    if inoltrato:return _risposta('Un inoltro non autorizza modifiche o invii.')
    fonte='voice' if vocale else 'mac' if mac else 'whatsapp'
    with ab.sessione(db,p,fonte,copia=True) as ar:
        token=comp._gestita.set(True)
        comp.chiudi(p)
        comp.chiudi(('sospesa',p))
        try:
            _riapri(ar,db)
            if not mac and m:
                ar.mem.pop('opzioni_file',None)
            if not mac and not m and cfg:
                from . import letture_integrali, conferma_whatsapp
                numero = cfg.get("numero")
                autorizzata = numero and conferma_whatsapp.modalita(cfg,numero)=="automatica"
                if autorizzata:
                    from . import invio_chat
                    copia=invio_chat.richiesta(env,t,ar.mem,ora or time.time(),citazione)
                    if copia is not None:
                        # Nessuna anteprima di posta sopravvive come conferma
                        # attiva a un cambio di argomento verso una ricerca file.
                        posta._ritira(p)
                        ar.mem.pop('discard',None)
                        ar.mem.pop('last_public',None)
                        ar.mem.pop('scelta_lettura',None)
                        ar.mem.update(topic='file_chat',intent='file_chat',last_tool='file_chat',
                                      pending_action='choose_file' if ar.mem.get('opzioni_file') else None)
                        ar.con.execute("update email_drafts set status='draft' where owner=? and status='pending_confirmation'",(p,))
                        if isinstance(copia,str):
                            # Un esito di ricerca non è una bozza privata né una conferma.
                            return copia,{"testo_integrale":True,"_esito_ricerca_file":True}
                        return "",{"_file_diretto":copia,"_privata_wa":True}
                richiesta=letture_integrali.richiesta(env,t,ar.mem,vocale,citazione) if autorizzata else None
                if richiesta is not None:
                    posta._ritira(p)
                    ar.mem.pop('last_public',None)
                    ar.mem.pop('lettura_attiva',None)
                    ar.mem.pop('discard',None)
                    ar.mem.update(intent='read_aloud',source='whatsapp',confidence=1.0)
                    if ar.mem.get('pending_action') in ('confirm','discard','preview'):
                        ar.mem['pending_action']='review'
                    ar.con.execute("update email_drafts set status='draft' where owner=? and status='pending_confirmation'",(p,))
                    if isinstance(richiesta,str):
                        return richiesta, {"_lettura_posta_wa":True,"_privata_wa":True,"testo_integrale":True}
                    ar.mem.pop('scelta_lettura',None)
                    if not letture_integrali.consentita(p,richiesta[0]):
                        return _risposta("La lettura a voce è riservata. Controlla il testo sul Mac.")
                    return "", {"_lettura_lunga":richiesta,"_privata_wa":True,"testo_integrale":True}
            ar.mem.pop('scelta_lettura',None)
            if not mac and not m and norm(t) in ('ok','okay','ok grazie','va bene'):
                if posta._attese.get(p):
                    return _risposta("Non ho inviato la mail. Per confermarla serve un’indicazione esplicita di invio.")
                return _risposta("Va bene.")
            if ar.mem.get('pending_action')=='choose_file' and not ar.mem.get('opzioni_file'):
                ar.mem['pending_action']=None
            ar.mem.pop('lettura_attiva',None)
            d=nlu.risolvi(t,ar,regole.piano().riservata) if not m else nlu.Decisione('attachment',ar.active,'assign',1,False)
            if audit is not None:audit.append(d)
            if mac and not ar.righe and d.intent in ('send_mail','blocked') and re.match(
                    r'(?i)^(?:invia|manda|inoltra|spedisci|trasmetti|emetti|pubblica)\b',t):
                return None
            ar.mem.update(intent=d.intent,confidence=d.confidence)
            if d.pending_action:ar.mem['pending_action']=d.pending_action
            ar.mem['source']='mac' if mac else 'whatsapp'
            if d.intent!='cancel_draft':ar.mem.pop('discard',None)
            if not (d.intent=='style' and nlu.VOCE.search(t)):ar.mem.pop('last_public',None)
            if d.intent in ('draft_mail','update_draft','select_draft','attachment','send_mail','queue_mail','list_drafts'):
                ar.mem.update(topic='bozze',last_tool='posta')
            if d.intent in ('clarify','blocked','pause','queue_mail','list_drafts','read_mail','briefing') or (d.intent=='other' and meteo(t)):
                posta._ritira(p)
            ar.con.execute("update email_drafts set status='draft' where owner=? and status='pending_confirmation' and draft_id!=?",(p,(posta._attese.get(p) or {}).get('draft_id') or ''))
            res=_gestisci(env,db,ar,t,d,mac,m,cfg,ora or int(time.time()),vocale,citazione,verificata)
            presentata=(res[1].get('_anteprima_wa') if res else None) or posta._attese.get(p) or {}
            ar.con.execute("update email_drafts set status='draft' where owner=? and status='pending_confirmation' and draft_id!=?",(p,presentata.get('draft_id') or ''))
            if audit is not None and ar.mem.get('tone'):
                from dataclasses import replace
                audit[-1]=replace(d,tone=ar.mem['tone'])
            if ar.mem.get('queue'):
                # Una modifica può aver reso incompleta una voce già accodata.
                righe={x['draft_id']:x for x in ar.righe}
                ar.mem['queue']=[k for k in ar.mem['queue'] if k in ar.stack and k in righe and controllo.pronta(ar,righe[k])]
            if not presentata and ar.mem.get('pending_action')=='confirm':ar.mem['pending_action']='review'
            return res
        finally:
            comp._gestita.reset(token)
            comp.chiudi(p)
            comp.chiudi(('sospesa',p))

def meteo(t):
    return bool(re.search(r'\b(?:meteo|tempo fa|che tempo|previsioni del tempo)\b',norm(t)))

def per_strumenti(t,audit):
    if not audit:return t
    i=audit[-1].intent
    c=norm(t)
    if i=='briefing' and len(c.split())<=6:return 'Aggiornami'
    if i=='read_mail' and re.search(r'\b(?:voce|vocale|audio|scritto|testo|vocalmente)\b',c):return t
    if i=='read_mail' and not re.search(r'\b(?:rispost\w*|ieri|oggi|ultima|prima|da|di|oggetto|cerca|allegat\w*|con)\b|@',t,re.I):
        return 'Leggimi le mail non lette'
    if meteo(t):return nlu.VOCE.sub('',t).strip(' ,')
    return t

DURATA_PUBBLICO = 900

def meteo_verificato(extra):
    dettagli=extra.get('dati_pannello') or {}
    return (extra.get('pannello')=='meteo' and isinstance(dettagli,dict)
            and dettagli.get('fornitore') in ('3B Meteo','Open-Meteo')
            and not any(extra.get(k) for k in ('_privata_wa','_lettura_posta_wa','_anteprima_wa',
                                               'rapporto','fonti_azienda','testo_integrale','lettura_id')))

def ricorda_pubblico(db,p,richiesta,testo,extra):
    import diario_jarvis
    if not meteo_verificato(extra) or not testo or '@' in testo or diario_jarvis._RISERVATO.search(testo):
        return
    with ab.sessione(db,p,'whatsapp',copia=True) as ar:
        ar.mem.update(last_tool='meteo',topic='meteo',last_public=dict(time=time.time(),text=testo[:2600]))
    return time.monotonic() + DURATA_PUBBLICO

def presenta(risposta,extra,audit=()):
    from . import guardia_live
    with regole.turno():
        riservata=regole.piano().riservata
        risultato=voce_live.presenta(risposta,extra,riservata=riservata)
        if audit and not riservata and not any(extra.get(x) for x in ('testo_integrale','_privata_wa','_lettura_posta_wa','dati_pannello','rapporto','anteprima')):
            tono=audit[-1].tone
            testo,dati=risultato
            if tono in ('conciso','breve','asciutta','diretta'):
                testo=re.sub(r'(?i)^(?:certamente|cert[o]|va bene|signore)[,!. ]+','',testo)
                if tono in ('conciso','breve') and not re.search(r'(?i)https?://|@|\b(?:non|attenzione|conferm\w*)\b',testo):
                    testo=' '.join(re.split(r'(?<=[.!?])\s+(?=[A-ZÀ-Ü])',testo)[:2])
                    dati['voce']=voce_live.parlato(testo)
            risultato=testo,dati
        return (*guardia_live.voce(riservata,*risultato),riservata)

def ripristina(db,p):
    """Riparte dal registro degli invii. Non ricarica mai una vecchia conferma."""
    with ab.sessione(db,p,'mac',copia=True) as ar:
        nlu.config(ar)
        _riapri(ar,db)
        ar.con.execute("update email_drafts set status='draft' where owner=? and status='pending_confirmation'",(p,))
        ar.mem.pop('discard',None)
        if ar.mem.get('pending_action') in ('confirm','discard','preview'):
            ar.mem['pending_action']='review'

def cambio_consultazione(db,p):
    """Una consultazione gestita prima del router cambia il tema, non elimina la bozza."""
    with ab.sessione(db,p,'whatsapp',copia=True) as ar:
        posta._ritira(p)
        for k in ('opzioni_file','discard','last_public','scelta_lettura','lettura_attiva'):
            ar.mem.pop(k,None)
        ar.mem.update(topic='consultazione',intent='consultazione',pending_action=None)
        ar.con.execute("update email_drafts set status='draft' where owner=? and status='pending_confirmation'",(p,))
