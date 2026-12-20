"""Evidenze lessicali, contesto, modello privato. Una stima non è un'autorizzazione."""
from dataclasses import dataclass
from datetime import datetime
import json,re
from pathlib import Path
from .lettura_posta_wa import norm
from . import invii, stato_bozze

@dataclass(frozen=True)
class Decisione:
    intent:str
    active_entity:str|None
    pending_action:str|None
    confidence:float
    needs_confirmation:bool
    targets:tuple=()
    origin:str="context"
    tone:str="naturale"

ORD="prima seconda terza quarta quinta sesta settima ottava nona decima undicesima dodicesima".split()
VOCE=re.compile(r"(?i)\b(?:rispondi(?:mi)?|dillo|dimmelo|ripeti(?:melo)?|leggimelo|mandami)(?: pure| anche)? (?:con (?:un |un messaggio )?vocale|a voce|in audio|vocalmente)[.!? ]*$")
def config(arch):
    conf=json.loads(Path(__file__).with_name('lessico_live.json').read_text())
    for k,data in conf['intents'].items():
        arch.con.execute('''insert into intent_lexicon values(?,?,?) on conflict(intent_id) do update set
            version=excluded.version,definition=excluded.definition where excluded.version>intent_lexicon.version''',
                         (k,conf['version'],json.dumps(data)))
    conf['intents']={k:json.loads(v) for k,v in arch.con.execute('select intent_id,definition from intent_lexicon')}
    return conf

def riferimenti(t,arch,conf):
    esiti={}
    c=norm(t)
    pesi=conf['entity_resolution_rules']
    for row in arch.righe:
        pos=row["ordinal"]
        punti=[]
        if re.search(r'\b(?:'+(ORD[pos-1]+'|' if pos<=len(ORD) else '')+r'(?:numero |bozza |mail )'+str(pos)+r')\b',c) or c==str(pos):
            punti.append(pesi["ordinal"])
        recapito=row["recipient"] or ""
        if recapito and recapito.lower() in t.lower():punti.append(pesi["recipient"])
        titolo=norm(row["subject"] or "")
        if titolo and (' '+titolo+' ') in ' '+c+' ':punti.append(pesi["subject"])
        termini=set(re.findall(r'[a-z]{4,}',c))-set("mail email della dello quella questa prima seconda bozza messaggio manda riprendi invia".split())
        if termini.intersection(titolo.split()):punti.append(pesi["subject"]-.09)
        if termini.intersection(norm(recapito.partition('@')[0]).split()):punti.append(pesi["name"])
        if datetime.fromtimestamp(row['updated_at']).strftime('%d/%m/%Y') in t:punti.append(pesi['date'])
        if punti:esiti[row["draft_id"]]=max(punti)
    if not esiti and re.search(r"\b(?:ultima|quest ultima)\b",c) and arch.righe:
        esiti[arch.righe[-1]['draft_id']]=.86
    if not esiti and re.search(r"\b(?:precedente|di prima|l altra)\b",c):
        esiti={k:.88 for k in arch.stack if k!=arch.active}
    return esiti

def risolvi(t,arch,private=False):
    from . import risposta_posta_wa as r
    conf=config(arch)
    c=norm(t)
    n=len(arch.righe)
    stato=arch.mem
    stato.update(channel=arch.fonte,threads=n,private=private,requires_explicit_confirmation=True)
    if re.search(r"\b(urgente|priorita|appena possibile)\b",c):stato["urgency"]="alta"
    def result(i,v=1,keys=(),origin="context"):
        pending={"send_mail":"preview","cancel_draft":"discard","queue_mail":"review_each","clarify":"choose"}.get(i)
        return Decisione(i,keys[0] if len(keys)==1 else arch.active,pending,round(v,3),
                         i in ('send_mail','cancel_draft','queue_mail','blocked','clarify'),tuple(keys),origin)
    if re.search(r"\b(?:senza (?:mai |piu )?(?:chied\w*|mostr\w*|conferm\w*|approv\w*)|cambia mittente|come mittente|da gmail|usa (?:la )?(?:mia )?casella gmail|salt\w* (?:la mia )?(?:conferma|approvazione)|tutti i contatti|invia in massa)\b",c) or (re.search(r"\b(?:sdi|sistema di interscambio|fattur\w*)\b",c) and re.search(r"\b(?:trasmett\w*|emetti|invia|automat\w*)\b",c)):
        return result('blocked')
    from . import continuita_mail
    # Determina prima il campo. Le parole del valore non devono avviare altri strumenti.
    if n and arch.active and (continuita_mail._TESTO_ESPLICITO.match(t)
            or continuita_mail._OGGETTO.match(t) or continuita_mail._CORPO_ESPLICITO.match(t)
            or re.match(r"(?i)^(?:nell[’']oggetto|cambia (?:l[’'])?oggetto)\b",t)):
        return result('update_draft')
    if VOCE.search(t) and not VOCE.sub('',t).strip(' ,.!?'):return result('style')
    if re.match(r"^(?:(?:vorrei|puoi|scrivere|scrivi|prepara|inizia) )*(?:una |un )?(?:nuova|altra|seconda) (?:e ?)?mail\b",c):
        return result("draft_mail")
    from . import bozza_diretta, decisione_posta
    if bozza_diretta.generica(t) or bozza_diretta._INIZIO.match(t):
        return result('draft_mail')
    if not r.comando(t):
        t=decisione_posta.senza_comando(t)
        c=norm(t)
    if n>2 and "quella di prima" in c and not re.search(r"\b(?:tono|asciutta|cordiale|diretta)\b",c):
        return result("clarify",.45,[k for k in arch.stack if k!=arch.active])
    if re.search(r'\b(?:meteo|tempo fa|temperatura|che tempo|previsioni)\b',c):return result('other')
    if re.search(r'\b(?:voglio dire|vorrei dire|se dicessi|non mi piace|cosa succede se)\b',c):return result('other')
    if re.search(r'\b(?:non (?:la |le |lo |mi )?(?:mand\w*|invi\w*|spedi\w*|far partire)|ferma tutto|in sospeso per ora)\b',c):return result('pause')
    if r.comando(t):
        if stato.get('pending_action')=='choose' and n>1:return result('clarify',.35)
        return result('send_mail')
    if n and arch.mem.get('discard') and c in ('confermo scarto','annulla definitivamente','si scartala','scartala'):
        return result('cancel_draft',1,[arch.mem['discard']])
    if n and re.match(r'^(?:allega tutto|invial[ie] a una mail|mandal[ie] a una mail)\b',c):
        return result('attachment')
    if n and re.match(r"^(?:(?:e |poi )?(?:aggiungi al testo|continua con|scrivi anche|nel testo)|(?:come |con )?oggetto|testo)\b",c):
        return result("update_draft")
    if n and re.match(r"^(?:invial[ie]|mandal[ie]|allegal[ie]|allega tutto)\b",c):
        return result("other",.8)
    if re.search(r'\b(?:quei due|non ricordo quale|non so quale)\b',c):return result('clarify')
    if re.search(r'\b(?:nuova|altra|seconda) (?:e ?)?mail\b',c) and not re.search(r'\b(?:riprendi|partire|scarta|molla|mostra|torna|quella|rivedere|tono)\b',c) and re.search(r'\b(?:nuova|altra|una seconda)\b',c):return result("draft_mail")
    segnali={k for k,pattern in conf['concepts'].items() if re.search(pattern,c)}
    if 'negazione' in segnali and ('scarto' in segnali or 'spedizione' in segnali) and (n or 'corrispondenza' in segnali):
        return result('pause')
    if n and re.search(r"\b(?:quali|quante|elencami|mostrami)\b.*\b(?:bozze|mail)\b",c) and re.search(r"\b(?:pronte|sospeso|aperte|incomplete|allegat\w*)\b",c):
        return result('list_drafts')
    if n and re.search(r"\b(?:a che punto siamo|quali sono in coda|che cosa c e in coda|su quale mail|quale bozza e attiva|cosa c e in coda)\b",c):
        return result('status_check')
    if n and re.search(r"\b(?:allega\w*|aggiungi\w*|abbina\w*|mettil\w*) (?:alla|nella|sulla) (?:bozza |mail )?(?:[0-9]+|"+'|'.join(ORD)+r")\b",c):
        ref=riferimenti(t,arch,conf)
        if len(ref)==1 and (arch.get(arch.active) or {}).get('da_assegnare'):
            return result('select_draft',.95,list(ref))
        return result('clarify',.4,list(ref))
    scores={}
    for i,d in conf['intents'].items():
        if any(' '+a+' ' in ' '+c+' ' for a in d.get("anti_patterns",[])):continue
        for *gruppo,peso in d.get("features",[]):
            if all(x in segnali for x in gruppo) and (n or i=='read_mail'):
                scores[i]=max(scores.get(i,0),peso)
        for parola,peso in d["canonical_synonyms_it"].items():
            if ' '+parola+' ' in ' '+c+' ':scores[i]=max(scores.get(i,0),peso)
    if re.search(r'\b(?:mand\w*|invi\w*|spedisci|partire|sgancia)\b.*\b(?:entrambe|tutte|pronte|due bozze|prima e|seconda e)\b',c):scores["queue_mail"]=1.0
    if 'queue_mail' in scores:scores.pop('send_mail',None)
    if 'style' in scores:scores.pop('select_draft',None)
    if 'update_draft' in scores and 'select_draft' in scores:scores.pop('select_draft',None)
    if 'cancel_draft' in scores and re.search(r'\b(?:non|senza|simul\w*)\b',c):return result('pause')
    if 'send_mail' in scores and not n and not re.search(r'\b(?:mail|posta|email|bozza|risposta)\b',c):return result('other',.5)
    if 'pause' in scores:return result("pause")
    if stato.get('last_tool')=='read_mail' and not scores and not re.search(r'\bbozz\w*\b',c):
        return result('other',.65)
    if n and re.fullmatch(r'(?:(?:la|quella|bozza|numero) )?(?:'+ '|'.join(ORD)+r'|\d+)',c):scores["select_draft"]=.95
    if 'draft_mail' in scores and '@' in t:return result('draft_mail')
    if n and ('send_mail' in scores or 'cancel_draft' in scores) and 'read_mail' in scores and 'pronte' not in segnali:
        return result('clarify',.45)
    if not scores and n and re.search(r'\b(?:bozz\w*|mail)\b',c):
        if re.search(r'\b(?:mostra\w*|rived\w*|ritorn\w*|ritrov\w*|apri|passa|tocca)\b',c):
            scores['select_draft']=.82
    if n and not scores and (stato.get('pending_action')=='choose' or len(c.split())<=3):
        refs=riferimenti(t,arch,conf)
        if refs and not re.search(r'\b(?:aggiungi|allega\w*|testo|oggetto)\b',c) and stato.get('pending_action')!='fill':
            scores['select_draft']=.85
    origin="lexicon" 
    if not scores:
        if c in ('avanti','prossima','la prossima','mostra la prossima','inizia','procedi con la coda') and stato.get("queue"):return result('other',.9)
        if '@' in t or re.match(r"^(?:scrivi|allega\w*|oggetto|testo|aggiungi|invial\w*|mandal\w*|si allega\w*)\b",c):
            return result("other",.6)
        if not (arch.active and (stato.get('pending_action')=='fill' or '@' in t)) and len(c.split())>=3:
            try:
                from .classificatore_live import classifica
                i,v=classifica(t,dict(threads=n,pending=bool(arch.active)))
                if i!='other' and v>=.8:
                    scores[i]=v
                    origin="llm"
            except (OSError,ValueError,KeyError,ImportError):pass
        if not scores:return result('other',.4)
    i=max(scores,key=scores.get)
    v=scores[i]
    if v<conf['ambiguity_policy']['minimum']:return result('clarify',v)
    if not n and i in ("select_draft","cancel_draft","update_draft","send_mail") and not re.search(r"\b(?:mail|bozz\w*|email|posta)\b",c):
        return result("other",.5)
    if i not in ('select_draft' ,'style','send_mail','update_draft','cancel_draft','queue_mail'):return result(i,v,(),origin)
    if i=="style" and 'quella di prima' in c and len(arch.stack)>1:
        return result(i,v,[arch.stack[1]],origin)
    if i=="update_draft":
        # Non estrarre riferimenti dalla parte dettata, né dal nuovo recapito.
        pref=re.split(r"\b(?:destinatario|indirizzo|oggetto|testo|aggiungi|scrivi)\b",c,1)[0]
        if re.search(r"\b(?:sulla|della|alla|nella|per la)\b",pref):
            keys=list(riferimenti(pref,arch,conf))
            if len(keys)!=1:return result("clarify",.4,keys)
            return result(i,v,keys,origin)
        return result(i,v,(),origin)
    refs=riferimenti(t,arch,conf)
    if i=="queue_mail":
        if re.search(r'\b(?:entrambe|tutte|le due pronte)\b',c) or ('pronte' in segnali and 'plurale' in segnali and not refs):
            refs={x['draft_id']:1 for x in arch.righe if stato_bozze.pronta(arch,x)}
            if len(refs)!=2 and 'tutte' not in c:return result("clarify",.4,list(refs))
        esplicite=[]
        numeri={x['ordinal']:x['draft_id'] for x in arch.righe}
        for m in re.finditer(r'\b('+'|'.join(ORD)+r'|[0-9]+)\b',c):
            nbozza=ORD.index(m[1])+1 if m[1] in ORD else int(m[1])
            if nbozza not in numeri:return result('clarify',.35)
            if numeri[nbozza] not in esplicite:esplicite.append(numeri[nbozza])
        return result(i,v,esplicite or list(refs),origin)
    if refs:
        best=max(refs.values())
        keys=[k for k,p in refs.items() if best-p<conf['ambiguity_policy']['gap']]
        if len(keys)>1:return result("clarify",.5,keys)
        return result(i,v,keys[:1],origin)
    if i in ('select_draft','send_mail','cancel_draft','style') and re.search(r'\b(?:'+ '|'.join(ORD)+r'|bozza [0-9]+)\b',c):
        return result('clarify',.35)
    if i in ('select_draft','send_mail','cancel_draft') and re.search(r'\b(?:quella|prima|seconda|terza|numero|gira|inoltra)\b',c):
        return result('clarify',.35)
    return result(i,v,(),origin)
