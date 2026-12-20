"""Composizione privata. Il ponte salva una copia persistente senza credenziali."""
import base64
import re
import time
from threading import Timer
import diario_jarvis
from . import invii, regole, decisione_posta as decisione
from .allegati_wa import nome_visibile

from contextvars import ContextVar
_gestita=ContextVar("bozza_persistente",default=False)
_sessioni={}


def _apri(profilo):
    s=_sessioni.get(profilo)
    if s and s["fine"]>time.monotonic():
        return s


def chiudi(profilo):
    return _sessioni.pop(profilo,None)


def _salva(profilo,s):
    t=time.monotonic()+600
    s["fine"]=t
    _sessioni[profilo]=s
    if _gestita.get():return
    def scadi():
        if _sessioni.get(profilo,{}).get("fine")==t:
            chiudi(profilo)
    timer=Timer(600,scadi)
    timer.daemon=True
    timer.start()


def _da_bozza(d):
    dati=d["dati"]
    return dict(ordine=d.get("ordine",1),a=dati["a"],oggetto=dati["oggetto"],corpo=dati["corpo"],
                files=list(d.get("file_originali",dati.get("allegati",[]))),stato=d["stato"],
                versioni=(d.get("versioni",[])+[d["uscita"]])[-8:])


def _aggiungi(s,file):
    files=s["files"]
    if file in files:
        return "File già presente. "
    if len(files)>=8 or sum(len(base64.b64decode(f["base64"])) for f in files+[file])>16*1024**2:
        raise ValueError("Limite di otto file o 16 MiB superato.")
    files.append(file)
    return ""


def _oggetto(corpo):
    frase=re.split(r"[\n.!?]",corpo.strip(),maxsplit=1)[0].strip(" ,:–-")
    parole=frase.split()
    if not parole or parole[0].casefold().rstrip(",") in {"ciao","gentile","buongiorno","buonasera","salve"}:
        return "Messaggio"
    inizio=" ".join(parole[:8])
    return inizio if len(inizio)<=65 else "Messaggio"


def _passo(env,profilo,s,nota=""):
    from . import risposta_posta_wa as r
    _salva(profilo,s)
    if s.get("frammento"):
        return r._esito("Aggiungo il testo alla stessa mail o a una nuova? Puoi anche dire «ignora».")
    if s.get("da_assegnare"):
        return r._esito("Questi file sono per la stessa mail o per una nuova?")
    if not s.get("oggetto") and s.get("oggetto_proposto") and s.get("corpo"):
        s["oggetto"]=_oggetto(s["corpo"])
    domanda=decisione.domanda(s)
    if domanda:
        # Se arriva un altro pezzo mentre manca lo stesso dato, conferma solo la modifica.
        campo=("a" if not s.get("a") else "oggetto" if not s.get("oggetto") and not s.get("oggetto_proposto")
               else "corpo" if not s.get("corpo") else "files")
        prima=s.get("ultimo_passo")
        adesso=(campo,s.get("oggetto"),s.get("corpo"),len(s["files"]))
        s["ultimo_passo"]=adesso
        if not nota and prima and prima[0]==campo and prima!=adesso:
            if prima[3]!=adesso[3]:
                return r._esito(f"Allegati aggiornati. Ora sono {adesso[3]}.")
            if prima[2]!=adesso[2]:
                if prima[2] and (adesso[2] or "").startswith(prima[2]):
                    return r._esito("Ho aggiunto la frase alla stessa mail.")
                if campo=="oggetto":
                    return r._esito("Testo aggiornato. Manca solo l’oggetto.")
                return r._esito("Testo ricevuto. Mi manca solo l’indirizzo." if campo=="a" and adesso[1] else "Ho aggiornato il testo.")
            return r._esito("Ho aggiornato l’oggetto.")
        return r._esito((nota+domanda).strip())
    stato=s.get("stato") or dict(diretta=True,a=s["a"],oggetto=s["oggetto"],lista=[],scelta=None)
    esito=r._prepara(env,stato,s["corpo"],s["files"])
    if "_anteprima_wa" in esito[1]:
        esito[1]["_anteprima_wa"]["ordine"]=s.get("ordine",1)
        esito[1]["_anteprima_wa"]["versioni"]=s.get("versioni",[])
        chiudi(profilo)
    return esito


def _chiedi_file(file):
    if file["mime"].startswith("image/"):
        return "Cosa ci devo fare con questa foto?"
    if file["mime"]=="application/pdf" or file["mime"].startswith(("text/","application/vnd.")):
        return "Cosa ci devo fare con questo documento?"
    return "Cosa ci devo fare con questo file?"


def _leggi_file(file):
    from . import ricerca_allegati as ricerca
    try:
        testo=ricerca.testo_allegato(file)
    except (ValueError,OSError,RuntimeError):
        return ""
    if not testo or diario_jarvis._RISERVATO.search(testo) or regole.piano().riservata:
        return ""
    return testo[:1300]


def documento(env,db,profilo,m,cfg,ora):
    from . import risposta_posta_wa as r, allegati_wa, bozza_diretta
    if m.get("inoltrato"):
        return r._esito("Non allego inoltri. Scelga il file originale.")
    with r._lock:
        d=r._attese.get(profilo)
    if m.get("in_risposta_a") and d and m["in_risposta_a"] not in [d["uscita"],*d.get("versioni",[])]:
        return r._esito("Il file non è collegato alla bozza attiva. Nessun invio.")
    s=_apri(profilo)
    sospesa=_apri(("sospesa",profilo))
    if m.get("in_risposta_a") and not d and (s or sospesa):
        if not s or m["in_risposta_a"] not in s.get("versioni",[]):
            return r._esito("Il file si riferisce a un’altra bozza. Riprendi la mail giusta e rimandalo.")
    if d:
        if r._ritira(profilo,d["codice"]) is not d:
            return r._esito("Bozza scaduta. Nessun invio.")
        s=_da_bozza(d)
    if not s or not s.get("a"):
        stato,attiva=r.posta.precedente(db,profilo,None)
        if attiva and stato.get("dettatura_fino",0)>time.time():
            mail=r._valida(stato)
            if mail:
                s=dict(a=mail.mittente,oggetto=mail.oggetto,corpo="",stato=stato,files=list(s["files"]) if s else [])
    if not s:
        s=dict(files=[])
    _salva(profilo,s)
    try:
        file=allegati_wa.ricevi(cfg,m["document"])
        didascalia=m["document"].get("caption") or ""
        if not isinstance(didascalia,str):
            raise ValueError
        from . import continuita_mail as multi
        separata=multi._NUOVA.match(didascalia)
        esplicita=multi._STESSA.fullmatch(r.lettura.norm(didascalia))
        incerta=(d or sospesa or (_gestita.get() and s.get("corpo"))) and not m.get("in_risposta_a") and not esplicita and not s.get("attende_file")
        if s.get("da_assegnare") or separata or (incerta and (s.get("a") or sospesa)):

            prova=dict(files=s["files"]+s.get("da_assegnare",[]))
            if _aggiungi(prova,file):
                return _passo(env,profilo,s,"File già presente. ")
            s.setdefault("da_assegnare",[]).append(file)
            if separata:
                return multi.gestisci(env,profilo,didascalia,False,s,None,r.lettura.norm(didascalia))
            if sospesa:
                return r._esito(multi.domanda_file(s,sospesa))
            return r._esito(f"Per la stessa mail a {s['a']} o per una nuova?")
        nota=_aggiungi(s,file)
        s.pop("attende_file",None)
        didascalia=m["document"].get("caption","")
        if not s.get("a") and isinstance(didascalia,str) and 0<len(didascalia)<=2800:
            dati=bozza_diretta.nuova(env,didascalia) or bozza_diretta.seguito(env,didascalia)
            if dati:
                s.update(dati,richiesta=True)
    except (ValueError,KeyError,OSError,TypeError):
        return r._esito("Non ho aggiunto il file. Verifichi formato, nome e dimensioni. Nessun invio.")
    if not s.get("richiesta") and not s.get("a"):
        if len(s["files"])>1:
            s["attende_scelta_allegati"]=True
            return r._esito(f"Ho ricevuto {len(s['files'])} file. Vuole allegarli tutti a una mail?")
        return r._esito(_chiedi_file(file))
    return _passo(env,profilo,s,nota)


def _continua(env,profilo,s,campi):
    from . import risposta_posta_wa as r
    if s.get("a") and campi.get("a") and s["a"].casefold()!=campi["a"].casefold():
        return r._esito(
            "Il destinatario è diverso. Per cambiare mail, annulla prima la bozza. Nessun invio.")
    s.update({k:v for k,v in campi.items() if v},richiesta=True)
    s.pop("risultati",None)
    return _passo(env,profilo,s)


def gestisci(env,profilo,frase,vocale,citazione,inoltrato):
    from . import risposta_posta_wa as r, bozza_diretta, ricerca_allegati as ricerca
    s=_apri(profilo)
    c=r.lettura.norm(frase)
    scelta=s.pop("attende_scelta_allegati",False) if s else False
    if c in r._ANNULLA and s:
        if not inoltrato:
            chiudi(profilo)
            r._ritira(profilo)
        return r._esito("Nessun invio.")
    with r._lock:
        d=r._attese.get(profilo)
    if citazione and _apri(("sospesa",profilo)) and not r.comando(frase):
        if citazione!=(d or {}).get("uscita") and citazione not in (s or {}).get("versioni",[]):
            return r._esito("Questa risposta non riguarda la bozza attiva. Riprendi la mail giusta e ripeti la modifica.")
    if not inoltrato and not citazione:
        from . import continuita_mail
        decisione_multi=continuita_mail.gestisci(env,profilo,frase,vocale,s,d,c)
        if decisione_multi is not None:
            return decisione_multi
    if r.comando(frase):
        if not d and s:
            if s.get("corpo") and s.get("a") and not inoltrato:
                s.pop("attende_file",None)
                return _passo(env,profilo,s,"Ecco la bozza con i file già ricevuti. ")
            if not inoltrato:
                return _passo(env,profilo,s,"Nessun invio. ")
            return r._esito("Nessun invio.")
        return
    if inoltrato:
        return
    if citazione and d and citazione!=d["uscita"]:
        return
    from . import contesto_allegati as contesto
    frase=decisione.senza_comando(frase)
    if not frase:
        return
    if s and not d and s.get("files") and c in ("quali file","cosa hai allegato","quali sono gli allegati","quali allegati","quali file hai"):
        elenco=", ".join(nome_visibile(f) for f in s["files"])
        return r._esito("Ho "+elenco+". "+decisione.domanda(s))
    if d and d["stato"].get("diretta") and not citazione:
        # Una correzione esplicita riguarda l'ultima anteprima e ne invalida il permesso.
        modifica=re.match(r"(?i)^(?:cambia|modifica|correggi|sostituisci) (?:il |l[’'])?(testo|corpo|oggetto)(?: con| in)?[ :,]+(.+)$",frase,re.S)
        if modifica:
            if r._ritira(profilo,d["codice"]) is not d:
                return r._esito("Anteprima scaduta. Nessun invio.")
            s=_da_bozza(d)
            campo="oggetto" if modifica[1].lower()=="oggetto" else "corpo"
            s[campo]=modifica[2].strip()
            s.pop("stato",None)
            return _passo(env,profilo,s)
        if d["dati"].get("allegati") and re.fullmatch(r"(?:(?:si|ok) )?(?:allega tutto|allegali(?: tutti)?(?: ad? una mail)?)",c):
            msg,extra=r._esito(f"Ho già incluso {len(d['dati']['allegati'])} allegati. Per spedire di’ «invia».")
            extra["_mail_turno_compatibile"]=d["codice"]
            return msg,extra
    if not d:
        files=s["files"] if s else []
        if scelta and len(files)>1 and c in ("si","si tutti","tutti","entrambi"):
            return _continua(env,profilo,s,{})
        campi=contesto.richiesta(env,frase,vocale,files)
        if isinstance(campi,str):
            if files:
                campi+=" "+", ".join(f"{i}. {nome_visibile(f)}" for i,f in enumerate(files,1))
            return r._esito(campi)
        if campi is not None:
            if s.get("a") and not campi.get("a") and ("@" in frase or "chiocci" in c):
                return r._esito("Non ho riconosciuto il destinatario. Scriva l’indirizzo qui. Nessun invio.")
            return _continua(env,profilo,s,campi)
    if s and s["files"] and not s.get("richiesta") and not s.get("a"):
        if re.fullmatch(r"(?:(?:puoi|per favore) )?(?:leggilo|leggila|leggili|leggile|"
                        r"leggi(?:mi)? (?:la foto|il file|il documento|questa foto|questo file|il testo nella foto)|"
                        r"(?:cosa c e|che cosa c e|cosa ce|che cosa ce|cosa c e scritto|che cosa c e scritto)(?: scritto)? (?:qui|dentro|nella foto|nel file))",c):
            if len(s["files"])!=1:
                return r._esito("Quale file vuoi che legga? Dimmi il numero.")
            testo=_leggi_file(s["files"][0])
            return r._esito("Nel file leggo:\n"+testo if testo else "Nel file non trovo testo leggibile da riportare in chat.")
        if re.fullmatch(r"(?:(?:puoi|per favore) )?(?:riassumila|riassumilo|descrivila|descrivilo|"
                        r"cos e|cos e questo file|cosa contiene|di che cosa si tratta|che cosa contiene)",c):
            from .etichette_allegati import etichetta
            return r._esito("\n".join(f"{i}. {nome_visibile(f)} · {etichetta(f)}" for i,f in enumerate(s["files"],1)))
        if re.fullmatch(r"(?:scartala|scartalo|scartali|scartale|ignora i file|lascia perdere)",c):
            chiudi(profilo)
            return r._esito("Va bene, ho scartato i file.")
    aggiunta=re.fullmatch(
        r"(?:(?:puoi|per favore) )?(?:inserisci|aggiungi|allega(?:mi)?|metti)(?: anche)? "
        r"(questa|questo|una|un) (foto|immagine|documento|file)( che (?:ti )?(?:mando|invio)(?: ora| adesso)?)?",c)
    if (s or d) and aggiunta:
        files=d["dati"].get("allegati",[]) if d else s["files"]
        foto=aggiunta[2] in ("foto","immagine")
        presenti=[f for f in files if f["mime"].startswith("image/")==foto]
        if aggiunta[1] in ("questa","questo") and not aggiunta[3] and presenti:
            frase,extra=r._esito("Già incluso: "+nome_visibile(presenti[-1])+".")
            if d:
                extra["_mail_turno_compatibile"]=d["codice"]
            return frase,extra
        if d:
            if r._ritira(profilo,d["codice"]) is not d:
                return r._esito("Bozza scaduta.")
            s=_da_bozza(d)
        s["attende_file"]=True
        _salva(profilo,s)
        return r._esito("Mandi pure il file qui.")
    leggi_allegato=re.fullmatch(r"(?:leggi|leggimi)(?: il| la| l)?(?: allegato| file| foto| documento)(?: (?:numero )?([1-8]))?",c)
    if leggi_allegato and (s or d) and not inoltrato:
        files=d["dati"].get("allegati",[]) if d else s["files"]
        numero=int(leggi_allegato[1] or "1")
        if not files or numero>len(files) or (not leggi_allegato[1] and len(files)>1):
            return r._esito("Quale allegato vuole leggere? Mi dica il numero.")
        testo=_leggi_file(files[numero-1])
        if not testo:
            return r._esito("Il testo dell’allegato non è leggibile in chat.")
        risposta,extra=r._esito("Estratto dall’allegato\n"+testo[:1300])
        if d:
            extra["_mail_turno_compatibile"]=d["codice"]
        return risposta,extra
    if d and re.fullmatch(r"(?:qual[ei] (?:sono gli )?(?:file|allegati)(?: hai allegato)?|cosa hai allegato|(?:mostra|elenca) gli allegati|quali sono gli allegati)",c):
        parti=[f"{nome_visibile(f)} · {e}" for f,e in zip(d["dati"].get("allegati",[]),d["etichette"])]
        frase,extra=r._esito("\n".join(parti) or "Nessun allegato.")
        extra["_mail_turno_compatibile"]=d["codice"]
        return frase,extra
    if (s or d) and re.fullmatch(r"(?:(?:puoi|per favore) )?(?:inserisci|aggiungi|allega|metti)(?: anche)? (?:la |questa |una )?(?:foto|immagine)(?: che ti ho (?:mandato|inviato))?",c):
        files=d["dati"].get("allegati",[]) if d else s["files"]
        foto=[nome_visibile(f) for f in files if f["mime"].startswith("image/")]
        if not foto:
            return r._esito("Mandi la foto qui nella chat. Le mostrerò l’anteprima aggiornata.")
        risposta,extra=r._esito("Ho già incluso "+", ".join(foto)+". "+("Per inviare dica «invia» qui in chat." if d else "Può dettare il testo o aggiungere altri file."))
        if d:
            extra["_mail_turno_compatibile"]=d["codice"]
        return risposta,extra
    azione=re.match(r"(?i)^(?:(?:jarvis|per favore|puoi|mi|vorrei|anche)[, ]+)*(cerca(?:mi)?|trova(?:mi)?|leggi(?:mi|lo|la)?|allega(?:mi|lo|la)?|aggiungi|rimuovi|togli)\b",frase)
    archivio=bool(azione and (re.search(r"\b(?:pdf|foto|documento|file|immagine|allegato|docx|xlsx|sul mac)\b",c) or
        ((s or d) and (azione[1].lower().startswith(("allega","rimuovi","togli")) or s and s.get("risultati")))))
    if not archivio:
        if vocale and s and not s.get("a"):
            frase=contesto.parlato(frase)
        nuovo=bozza_diretta.nuova(env,frase)
        if nuovo or bozza_diretta.generica(frase):
            r._ritira(profilo)
            if s and not s.get("stato"):
                return _continua(env,profilo,s,nuovo or {})
            files=list(s["files"]) if s and not s.get("a") else []
            s=dict(nuovo or {},files=files,richiesta=True)
            return _passo(env,profilo,s)
        if not s:
            return
        if not s.get("a"):
            seguito=bozza_diretta.seguito(env,frase)
            if seguito:
                return _continua(env,profilo,s,seguito)
            if s.get("richiesta") or "@" in frase or "chiocci" in c:
                campi=contesto.campi_mail(env,frase,vocale)
                if campi.get("corpo"):
                    s.update(campi,richiesta=True)
                    _salva(profilo,s)
                return r._esito(decisione.domanda(s,incerto=True))
            if s.get("files") and re.search(r"\b(?:alleg\w*|mandal\w*|invial\w*|mail|email)\b",c):
                return r._esito(decisione.chiarisci(profilo))
            return
        if ("@" in frase or "chiocci" in c) and not re.match(r"(?i)^(testo|corpo|scrivi)[ :]+",frase):
            dati=bozza_diretta.seguito(env,contesto.parlato(frase) if vocale else frase)
            if dati and not s.get("stato"):
                return _continua(env,profilo,s,dati)
            return r._esito("Ho mantenuto "+s["a"]+". Non ho riconosciuto il nuovo indirizzo. Scrivilo qui per verificarlo.")
        if re.fullmatch(r"(?:scegli(?:lo)? tu|fai tu|decidi tu|proponi(?:lo)? tu|scegli tu l oggetto|scegli l oggetto tu)(?: l oggetto)?",c) and not s.get("oggetto"):
            s["oggetto_proposto"]=True
        elif not s.get("oggetto") and not s.get("oggetto_proposto"):
            if c in ("grazie","va bene","ok","si","aspetta"):
                return r._esito("Quale oggetto vuoi mettere nella mail?")
            if bozza_diretta._TESTO.match(frase):
                s["corpo"]=bozza_diretta._TESTO.sub("",frase,count=1).strip()
            else:
                valore=re.sub(r"(?i)^(?:cambia )?oggetto[ :]+","",frase).strip()
                campi=bozza_diretta.nuova(env,f"Scrivi una mail a {s['a']} con oggetto "+valore)
                if not campi or not campi["oggetto"] or len(campi["oggetto"])>160 or "\n" in campi["oggetto"]:
                    return r._esito("Mi dica un oggetto breve. Può anche dire «sceglilo tu».")
                s["oggetto"]=campi["oggetto"]
                if campi["corpo"]:
                    s["corpo"]=campi["corpo"]
        elif re.match(r"(?i)^(?:cambia )?oggetto[ :]+",frase):
            s["oggetto"]=re.sub(r"(?i)^(?:cambia )?oggetto[ :]+","",frase).strip()
        elif re.fullmatch(r"(?i)(?:grazie|va bene|ok|sì|si|aspetta)[.! ]*",frase):
            return _passo(env,profilo,s)
        elif not s.get("corpo") or re.match(r"(?i)^(testo|corpo|scrivi)[ :]+",frase):
            s["corpo"]=bozza_diretta._TESTO.sub("",frase,count=1).strip()
        else:
            return
        return _passo(env,profilo,s)
    if d:
        r._ritira(profilo,d["codice"])
        s=_da_bozza(d)
    if not s:
        s=dict(files=[])
    _salva(profilo,s)
    verbo=azione[1].lower()
    indice=re.search(r"\b([1-9]|10)\b",c)
    if verbo in ("rimuovi","togli"):
        if not indice or not 1<=int(indice[1])<=len(s["files"]):
            return r._esito("Quale numero di allegato devo togliere?")
        s["files"].pop(int(indice[1])-1)
        return _passo(env,profilo,s)
    allega=bool(re.search(r"\b(?:allega\w*|aggiungi\w*)\b",c))
    leggi=bool(re.search(r"\bleggi\w*\b",c))
    try:
        risultati=s.get("risultati",[])
        if risultati and re.fullmatch(r"(?:allega|leggi|leggimi|aggiungi)(?: il| la| numero| file| documento)* (?:[1-9]|10)",c):
            risultati=[risultati[int(indice[1])-1]]
        elif risultati and len(risultati)==1 and c in ("allegalo","allegala","leggilo","leggila","allegalo alla mail"):
            pass
        else:
            query=re.sub(r"(?i)\s+e\s+(?:allega|leggi)\w*.*$","",frase[azione.end():]).strip()
            risultati=ricerca.cerca(query)
        s["risultati"]=risultati
        if not risultati:
            return r._esito("Non ho trovato il documento. Può descrivermi qualche parola distintiva del contenuto?")
        if len(risultati)>1:
            return r._esito("Quale documento?\n"+"\n".join(f"{i}. {p.name}" for i,p in enumerate(risultati,1)))
        p=risultati[0]
        nota="Ho trovato "+p.name+". "
        if leggi:
            estratto=ricerca.leggi(p)
            limite=diario_jarvis._RISERVATO.search(estratto)
            if limite:
                estratto=estratto[:limite.start()].rsplit(". ",1)[0].strip() if ". " in estratto[:limite.start()] else ""
            if not estratto or regole.piano().riservata:
                return r._esito("Non posso leggere il contenuto in chat. Nessun invio.")
            nota+="Estratto dal documento\n"+estratto[:1300]+"\n"
        if not allega:
            return r._esito(nota+"Per includerlo nella bozza dica «allega il file 1».")
        if not s.get("a"):
            return r._esito(nota+"Mi dica prima a chi vuole scrivere.")
        nota+=_aggiungi(s,ricerca.carica(p))
        return _passo(env,profilo,s,nota)
    except (ValueError,IndexError,KeyError,OSError,RuntimeError) as e:
        return r._esito("Non sono riuscito a leggere o verificare quel file. Provi con una descrizione più precisa.")
