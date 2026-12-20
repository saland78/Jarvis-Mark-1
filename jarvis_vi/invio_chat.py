"""Richiesta personale di copia originale. Nessun destinatario deciso dal testo."""
import re
import time
from pathlib import Path
from . import ricerca_allegati as mac

_AZIONE = re.compile(r"^(?:(?:e |ora |adesso |jarvis |ok |grazie |allora |per favore |puoi |potresti |mi |riesci a |vorrei che |ti va di )*)(?:manda(?:mi|rm[ei](?:l[oa])?|re|mel[oa])?|invia(?:mi|rm[ei](?:l[oa])?|re|mel[oa])?|giri|mandi|invii|passi|gira(?:mi|rm[ei](?:l[oa])?|re|mel[oa])?|passa(?:mi|rmi|re|mel[oa])?|inoltra(?:mi|rmi|re|mel[oa])?)\b")
_VAULT = re.compile(r"\b(second[oa]? (?:brain|cervello)|vault|obsidian|banca dati)\b")
_FILE = re.compile(r"\b(file|pdf|documento|foto|fotografia|scatto|immagine|nota|preventivo|contratto|fattura|rapporto|scansione|docx|xlsx|jpg|jpeg|png|txt|md|originale|mac|download|documents)\b")
_CHAT = re.compile(r"\b(qui|qua|in chat|su whatsapp|su whats app)\b")
_ALTRO = re.compile(r"\b(web|internet|online|google|mail|email|e mail|posta|bozza|cliente via|allega|non|annulla|invece|aspetta|ferma|tranne|senza|oppure|anche a|a lui|a lei|a loro)\b")

def _ref(env,mem):
    import aree_lettura, lettura_documenti
    stato=mem.get("lettura_attiva",{})
    ultimo=mem.get("ultimo_file_chat",{})
    if ultimo.get("ora",0)>stato.get("ora",0):
        path=Path(ultimo["path"])
        if lettura_documenti._firma(path.lstat())==ultimo["firma"]:return path
        return None
    c=stato.get("fonte",{}).get("candidato")
    if c:
        root=next((p for nome,p in aree_lettura.radici(env) if nome==c["area"]),None)
        if root:
            path=Path(root)/c["relativo"]
            if path.name==c["nome"] and lettura_documenti._firma(path.lstat())==c.get("firma"):
                return path

_CERCA=re.compile(r"^(?:(?:jarvis|ok|ora|adesso|mi|per favore|puoi|potresti|riesci a|vorrei|mi puoi) )*(?:cerca(?:mi|re|rmi)?|cerchi|trova(?:mi|re|rmi)?|trovi|recupera(?:mi|re|rmi)?|recuperi|rintraccia(?:mi|re|rmi)?)\b")
_CODA=re.compile(r"\b(?:e |poi |me |la |lo |me lo |me la )*(?:manda|invia|gira|passa)(?:mi|mel[oa]|rmel[oa]|rl[ao])?(?: qui| qua| in chat| su whatsapp| per favore)*$")
_ORDINE="prim second terz quart quint".split()

def _scegli(s,opzioni):
    for i,(nome,_) in enumerate(opzioni):
        if re.fullmatch(r"(?:(?:manda(?:mi)?|invia(?:mi)?|la|il|quell[oa]|numero|voglio) )*(?:"+_ORDINE[i]+r"[ao]|"+str(i+1)+r")(?: grazie)?",s):
            return i
        if s==" ".join(mac._parole(Path(nome).name)):return i
    if re.fullmatch(r"(?:quell[oa] |la |il )?(?:scansionat[oa]|scansione)",s):
        risultati=[i for i,(p,_) in enumerate(opzioni) if 'scansion' in Path(p).name.lower()]
        if len(risultati)==1:return risultati[0]

def _prepara(p):
    from . import indice_chat as indice
    firma=indice.firma(p)
    dati=indice.carica(p)
    if indice.firma(p)!=firma:raise ValueError("File aggiornato durante la selezione")
    dati["_riferimento"]={"path":str(p),"firma":firma,"ora":time.time()}
    return dati

_FOTO=re.compile(r"\b(foto|fotografia|immagine|scatto)\b")
_PREFISSO=re.compile(r"^(?:(?:jarvis|senti|allora|per cortesia|per favore|mi|me|puoi|potresti|riesci a|ti va di|vorrei che|quando puoi|per caso) )*(?:ritrovi|ritrovami|ritrovare|ritrovarmi|recuperarmi|girarmi|mandarmi|inviarmi|mi passeresti|mi manderesti|manderesti|passeresti|avrei bisogno di|vorrei|mi servirebbe|servirebbe|sto cercando|cerco|mi fai avere|fai avere|fammi avere|fammi vedere|mostrami|mi mostri|mostri|puoi trovare|mi serve|serve)\b")
def richiesta(env,t,mem,ora,citazione):
    import sqlite3
    from . import indice_chat as indice, file_vault_wa as vault
    s=" ".join(mac._parole(t.replace("’", " ").replace("‘"," ")))
    if (not citazione and re.search(r"\b(?:foto|immagini|immagine|scatti|fotografie|file)\b",s)
            and re.search(r"\b(?:da dove|provenienza|provengono|origine|mac o|web o|le hai prese|hai scaricato|li hai presi|le hai trovate)\b",s)
            and not re.search(r"\b(?:invia|manda|mandami|cerca|cercami|allega|elimina|trovi|mail|email)\b",s)):
        return "Per le foto che ti invio in questa chat cerco nei file del Mac, compreso il Second Brain. Non le scarico dal web. Non posso stabilire come siano arrivate in origine sul Mac."
    vincolo=r"\b(?:solo (?:dal |per |il |in base al )?(?:soggetto|contenuto visivo)|senza (?:usare |leggere )?(?:le |i |il |la )?(?:scritte|nome|nomi|testo)(?: dei file| del file)?)\b"
    solo_visivo=bool(re.search(vincolo,s))
    if solo_visivo:s=" ".join(re.sub(vincolo," ",s).split())
    scelta=mem.pop("opzioni_file",{})
    if "@" in t or _ALTRO.search(s):return
    try:
        # La scelta dura fino al cambio argomento. La freschezza riguarda
        # il messaggio entrante e non l'età della proposta conservata.
        assenso=s in ("ok","okay","si","va bene","ok grazie","si grazie","mandamela","si mandamela")
        if scelta and assenso and (citazione or time.time()-ora>=300 or ora+1<scelta["ora"]):
            mem["opzioni_file"]=scelta
            return "Non riesco ad associare questa conferma alla proposta. Quale file intendi?"
        if scelta and not citazione and time.time()-ora<300 and ora+1>=scelta["ora"]:
            opzioni=scelta["file"]
            if assenso and "dubbi" in scelta:
                if len(opzioni)>1 or scelta.get("dubbi"):
                    mem["opzioni_file"]=scelta
                    return _chiarisci(scelta)
                if scelta.get("semantica"):
                    s="si"
            if "dubbi" in scelta:
                risultato=_risolvi(s,scelta,mem,indice)
                if risultato is not None:return risultato
            n=_scegli(s,opzioni) if "dubbi" not in scelta else None
            if n is not None:
                nome,firma=opzioni[n]
                p=Path(nome)
                if indice.firma(p)!=firma:return "Il file è cambiato. Me lo indichi di nuovo?"
                return _prepara(p)
        if _FOTO.search(s):
            s=re.sub(r"\b(?:a vista|a fianco|a lato)\b"," ",s)
            s=" ".join(s.split())
            s=re.sub(r"\b(davanti|dietro) a (?=un |una |uno )",r"\1 ",s)
            s=re.sub(r"\bscala a libro\b","scala pieghevole",s)
            prefisso=_PREFISSO.match(s)
            if prefisso and re.match(r"^(?:(?:la|una|un|quella|quell|lo|l|questa|di|della|dell|quello|uno|quel) )*(?:foto|fotografia|immagine|scatto)\b",s[prefisso.end():].strip()):
                s="cercami "+s[prefisso.end():].strip()
        cerca=_CERCA.match(s)
        m=cerca or _AZIONE.match(s)
        if not m:return
        personale="mi" in m[0].split() or m[0].endswith(("mi","mela","melo"))
        if cerca and not personale and not _CHAT.search(s) and not _CODA.search(s) and not _FILE.search(s):return
        if not cerca and not personale and not _CHAT.search(s):return
        if not (_FILE.search(s) or _VAULT.search(s) or (not cerca and (_CHAT.search(s) or m[0].endswith(("mela","melo"))))):return
        if re.search(r"\b(?:leggi\w*|descrivi\w*|riassumi\w*|sintetizza\w*|ascoltare|analizza\w*|elimina\w*|cancella\w*)\b",s):return
        if citazione or time.time()-ora>300 or re.search(r"\b(?:a|ad) (?!favore\b|me\b|destra\b|sinistra\b)",s[m.end():]):
            return "Quale file vuoi ricevere qui? Dimmi il nome."
        if len(re.findall(r'[«“"]([^»”"]+)[»”"]',t))>1 or re.search(r"\b(o|anzi|no|ma|e anche)\b",s):
            return "Quale singolo file vuoi ricevere qui?"
        limitato=bool(_VAULT.search(s))
        foto=bool(re.search(r"\b(foto|fotografia|immagine|scatto)\b",s))
        chiave=_CHAT.sub(" ",_VAULT.sub(" ",_CODA.sub("",s[m.end():])))
        chiave=" ".join(chiave.split())
        try:precedente=_ref(env,mem)
        except OSError:precedente=None
        if not solo_visivo and re.fullmatch(r"(?:(?:l|la|il|lo|quel|quella|quello|file|documento|pdf|foto|originale|immagine|di prima|appena letto|che (?:mi )?hai (?:appena )?(?:lett|mandat|inviat)[oa]) ?)*",chiave):
            if not precedente or (limitato and not precedente.is_relative_to(vault.radice())):
                return "Quale file vuoi ricevere? Dimmi il nome o di cosa parla."
            if ('pdf' in s.split() and precedente.suffix.lower()!='.pdf') or (foto and precedente.suffix.lower() not in indice.FOTO):
                return "Quale file intendi? L’ultima lettura era di un altro tipo."
            return _prepara(precedente)
        nome=re.search(r'[«“"]([^»”"]+)[»”"]',t)
        query=nome[1] if nome else chiave
        if re.search(r"\b(?:stesso progetto|stesso cliente|stessa cartella|quel cliente)\b",query):
            if not precedente:return "Di quale cliente o progetto parli?"
            query=re.sub(r"\b(?:stesso progetto|stesso cliente|stessa cartella|quel cliente)\b", " ",query)
            query=" ".join(query.split())
            progetto=precedente.parent
            for padre in precedente.parents:
                if padre.parent.name.lower() in ("clienti","progetti clienti"):
                    progetto=padre
                    break
            if progetto in (*mac._RADICI,vault.radice()):return "Mi dici il nome del cliente o del progetto?"
            query+=" "+progetto.name
        if not indice.parole(query) or len(query)>500:return "Mi dai un dettaglio del file da mandarti?"
        from . import soggetti
        concetti=soggetti.concetti(query) if foto and (not nome or solo_visivo) else set()
        from . import spazio
        relazione=spazio.interpreta(query,soggetti.concetti) if foto and not nome else None
        descrizione=foto and not nome and not re.search(r"\b(?:nome|file|titolo|cartella|chiamata|denominata|progetto|cliente|testo|scritta|codice)\b",query)
        if descrizione and not concetti:
            from . import dettagli_foto
            if relazione is not None:return "Non riesco a verificare la posizione rispetto agli altri soggetti. Quali sono i due elementi da confrontare?"
            possibili=dettagli_foto.cerca(query,limitato)
            if not possibili:return "Non vedo una corrispondenza sicura tra le foto già analizzate. Che altro si vede?"
            scelta={"ora":time.time(),"file":[(str(p),indice.firma(p)) for p in possibili],
                    "dubbi":{},"semantica":True,"solo_visivo":solo_visivo}
            mem["opzioni_file"]=scelta
            return _chiarisci(scelta)
        if relazione is not None and not relazione:return "Quali elementi della foto devo confrontare?"
        mirato=descrizione
        if (solo_visivo or mirato) and not concetti:return "Che cosa si vede nella foto? Prova a descrivermi un altro dettaglio."
        dubbi={}
        paths=soggetti.cerca(concetti,limitato,solo_foto="immagine" not in s.split(),relazione=relazione,dubbi=dubbi,solo_visivo=solo_visivo) if concetti else indice.cerca(query,limitato,foto,precedente)
        if paths and descrizione:
            from . import dettagli_foto
            paths=dettagli_foto.verifica(query,paths,relazione)
        if not paths and descrizione and concetti and not relazione and not concetti.intersection({"mobili","tavolo","pilates","reformer","aceto","vino","balsamico"}):
            from . import semantica
            from . import dettagli_foto
            simili=dettagli_foto.cerca(query,limitato)
            if simili:
                scelta={"ora":time.time(),"file":[(str(p),indice.firma(p)) for p in simili],"dubbi":{},"semantica":True,"solo_visivo":solo_visivo}
                mem["opzioni_file"]=scelta
                return _chiarisci(scelta)
        if relazione and not paths:return "Non distinguo con sicurezza la posizione dei soggetti. Cos’altro si vede nella foto?"
        if concetti and not paths:return "Non ho riconosciuto quel soggetto con certezza. Cos’altro si vede nella foto?"
        if not paths:return "Non ho trovato una corrispondenza sicura. Mi dai il nome del progetto o un’altra parola?"
        dubbi={str(p):dubbi[str(p)] for p in paths if str(p) in dubbi}
        if foto and (descrizione or len(paths)>1 or str(paths[0]) in dubbi):
            mem["opzioni_file"]={"ora":time.time(),"file":[(str(p),indice.firma(p)) for p in paths],"dubbi":dubbi,"semantica":bool(descrizione and not dubbi),"solo_visivo":solo_visivo}
            return _chiarisci(mem["opzioni_file"])
        if len(paths)>1:
            mem["opzioni_file"]={"ora":time.time(),"file":[(str(p),indice.firma(p)) for p in paths]}
            return "Quale ti mando?\n"+"\n".join(f"{i}. {p.name} ({p.parent.name})" for i,p in enumerate(paths,1))
        return _prepara(paths[0])
    except RuntimeError:return "Non riesco a confrontare le posizioni in questa foto. Non ho inviato nulla."
    except TimeoutError:return "Ci sono molte immagini da confrontare. Mi dai un altro dettaglio?"
    except (ValueError,OSError,LookupError,TypeError,sqlite3.Error):
        return "Non riesco ad aprire l’originale in sicurezza. Non ho inviato il file."

def _chiarisci(scelta):
    op=scelta["file"]
    if len(op)==1 and not scelta.get("semantica"):
        nome,lati=scelta["dubbi"][op[0][0]]
        pronome="quello" if nome in ("tavoli","bicchieri","cani","gatti","libri","uccelli") else "quella"
        alternative=[pronome+" "+l for l in lati]
        testo=alternative[0] if len(lati)==1 else ", ".join(alternative[:-1])+" o "+alternative[-1]
        return f"Vedo più {nome}. Intendi {testo}?"
    from . import indice_chat as idx
    from contextlib import closing
    parole={"truck":"camion","moto":"moto","wheel":"ruote","tire":"pneumatici","strada":"strada","veicolo":"veicolo","asparagus":"asparagi","gatto":"gatto","cup":"tazza","scissors":"forbici","yarn":"filo","computer":"computer","jeans":"jeans","reformer":"attrezzi","pilates":"Pilates","aceto":"aceto","balsamico":"balsamico","auto":"auto","finestra":"finestre","desk":"scrivania","cielo":"cielo","balcony":"balcone",
            "dome":"cupola","plate":"piatto","church":"chiesa","fence":"recinzione","door":"porta","brick":"mattoni","sedia":"sedie","pianta":"piante",
            "cloudy":"nuvole","blue":"azzurro","persona":"persone","bottle":"bottiglia","vino":"vino",
            "glass":"bicchiere","tavolo":"tavolo","albero":"albero","mobili":"mobili","arch":"archi"}
    dettagli=[]
    dimensioni=[]
    with closing(idx.apri()) as con:
        for path,firma in op:
            p=Path(path)
            from PIL import Image
            import io
            if idx.firma(p)!=firma:raise ValueError("File aggiornato")
            raw=idx.mac._apri(p)[2]
            with Image.open(io.BytesIO(raw)) as img:
                x,y=img.size
                if img.getexif().get(274) in (5,6,7,8):x,y=y,x
                dimensioni.append(f"{x}×{y}")
            row=con.execute("select tag from soggetti where k=?",(idx._id(p,p.lstat()),)).fetchone()
            verifica=con.execute("select visivo,finale from verifica_oggetti where k=?",(idx._id(p,p.lstat()),)).fetchone()
            tags=set(verifica[0 if scelta.get("solo_visivo") else 1].split()) if verifica else set(row[0].split()) if row else set()
            info=[v for k,v in parole.items() if idx.impronta(k) in tags]
            if scelta.get("semantica"):
                from .semantica import dettaglio,indizi
                if "ruote" in info and "pneumatici" in info:info.remove("pneumatici")
                if "veicolo" in info and ("moto" in info or "camion" in info):info.remove("veicolo")
                info=info[:1]+indizi(con,idx._id(p,p.lstat()))+[dettaglio(raw)]+info[1:]
                if "bottiglia" in info:
                    from .dettagli_foto import descrivi_prodotto
                    prodotto=descrivi_prodotto(raw)
                    if prodotto:info=prodotto
            dettagli.append(info)
    comuni=set.intersection(*map(set,dettagli))
    scelta["dettagli"]=dettagli
    def descrivi(i):
        extra=[v for v in dettagli[i] if v not in comuni]
        if "Pilates" in dettagli[i] and "attrezzi" in dettagli[i]:
            return "attrezzi da Pilates" + (", con persone" if "persone" in dettagli[i] else "") + (", con piante" if "piante" in dettagli[i] else "")
        return ", ".join((extra+[v for v in dettagli[i] if v in comuni])[:3]) or "foto"
    intestazione="Ho trovato più scatti compatibili. Quale vuoi?"
    if scelta.get("semantica"):
        intestazione="Ho una possibile corrispondenza. Te la mando?" if len(op)==1 else "Questi sono gli scatti più simili. Quale ti mando?"
    return intestazione+"\n"+"\n".join(
        f"{i}. {descrivi(i-1)} ({dimensioni[i-1]}, {firma[2]//1024} KB)" for i,(p,firma) in enumerate(op,1))

def _risolvi(s,scelta,mem,indice):
    op=scelta["file"]
    if len(op)>1 or scelta.get("semantica"):
        n=_scegli(s,op)
        if len(op)==1 and s in ("si","si grazie","mandamela","si mandamela"):n=0
        if re.fullmatch(r"(?:la |quella |il |quello )?(?:piu |meno )?(?:grande|piccol[oa]|pesante|legger[oa])",s):
            if 'meno' in s:return None
            valori=[f[2] for _,f in op]
            v=(max if ('grande' in s or 'pesante' in s) else min)(valori)
            if valori.count(v)==1:n=valori.index(v)
        if n is None and scelta.get("dettagli"):
            from . import soggetti
            m=re.fullmatch(r"(?:quell[ao] |la foto |lo scatto )(?:con |dove si vede )(.*)",s)
            if m:
                richiesti=soggetti.concetti(m[1])
                indici=[j for j,v in enumerate(scelta["dettagli"]) if richiesti and richiesti<=set().union(*(soggetti.concetti(x) for x in v))]
                if scelta.get("semantica"):
                    indici=[]
                    from . import semantica
                    from . import dettagli_foto
                    ammessi=set(dettagli_foto.verifica(m[1],[Path(nome) for nome,_ in op]))
                    risultati=semantica.classifica("foto "+m[1])
                    corrispondenze=[(v,j) for v,p in risultati for j,(nome,_) in enumerate(op) if str(p)==nome]
                    if corrispondenze and corrispondenze[0][0]>=.25 and (len(corrispondenze)==len(op) and (len(op)==1 or corrispondenze[0][0]-corrispondenze[1][0]>.025)):
                        if Path(op[corrispondenze[0][1]][0]) in ammessi:indici=[corrispondenze[0][1]]
                if len(indici)==1:n=indici[0]
                else:
                    mem["opzioni_file"]=scelta
                    return _chiarisci(scelta)
        if n is None:return None
        scelta["file"]=[op[n]]
        if op[n][0] in scelta["dubbi"]:
            mem["opzioni_file"]=scelta
            return _chiarisci(scelta)
        nome,firma=op[n]
    else:
        nome,firma=op[0]
        _,lati=scelta["dubbi"][nome]
        if "sullo sfondo" in lati:
            if re.fullmatch(r"(?:(?:intendo|voglio|mandami|quella|quello|la|il) )*(?:in primo piano|sullo sfondo|davanti|dietro|piu vicin[oa]|piu lontan[oa])(?: grazie)?",s):
                if indice.firma(Path(nome))!=firma:return "La foto è cambiata. Puoi indicarmela di nuovo?"
                return _prepara(Path(nome))
        if len(lati)==1 and s in ("si","esatto","esattamente","si quella","si quello"):
            s=lati[0]
        m=re.fullmatch(r"(?:(?:intendo|voglio|mandami|quella|quello|la|il|sedia|auto|a|al|alla|sulla|di|piu) )*(sinistra|destra|centro|centrale)(?: grazie)?",s)
        if not m:
            if re.fullmatch(r"(?:la |il |quell[oa] |piu |in |a |al )*(?:destra|sinistra|vicina|vicino|fondo|dietro|davanti|prima|seconda|centro|centrale|primo piano)",s):
                mem["opzioni_file"]=scelta
                return _chiarisci(scelta)
            return None
        lato=m[1].replace('centrale','centro')
        if sum(lato in x for x in lati)!=1:
            mem["opzioni_file"]=scelta
            return _chiarisci(scelta)
    p=Path(nome)
    if indice.firma(p)!=firma:return "La foto è cambiata. Puoi indicarmela di nuovo?"
    return _prepara(p)
