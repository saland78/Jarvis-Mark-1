"""Coda effimera per la pagina aperta. Nessuna modifica alle caselle o alle bandierine."""
import email
from email import policy
from email.utils import parseaddr, parsedate_to_datetime
import re
import secrets
import sqlite3
import time
from threading import Lock
import posta_mac
import fonti_vault as f
import protocollo_azienda
import diario_jarvis
from . import sintesi, bollettino

_LOCK=Lock()
_SESSIONI={}
_ORDINALI=("prima","seconda","terza","quarta","quinta","sesta","settima","ottava","nona","decima")
_LEGGI=re.compile(r"(?:(?:mi )?(?:leggi(?:mi)?|controlla(?:mi)?|mostra(?:mi)?|elenca(?:mi)?|riassumi(?:mi)?|filtra) )?"
                   r"(?:(?:le|la|mie|mia|ultime|nuove|eventuali) )*(?:mail|email|e mail|posta)(?: in arrivo| non lette| urgenti| importanti)?")
_RISPOSTA=re.compile(r"(?:(?:prepara(?:mi)?|scrivi(?:mi)?|crea) (?:una |la )?(?:bozza di )?risposta|rispondi|rispondiamo)(?: a| alla| al)?(?: .+)?")
_SCELTA=re.compile(r"(?:(?:la|il|numero|leggi|leggimi|mostrami|riassumi|mail|email) )*(\d{1,2}|"
                   +"|".join(_ORDINALI)+r")(?: mail| email)?(?: parola per parola| per intero)?")

def scarta(token):
    with _LOCK:
        _SESSIONI.pop(token,None)

def _ricorda(chiave,elenco,indice=None):
    token="posta-"+secrets.token_urlsafe(24)
    ora=time.monotonic()
    with _LOCK:
        for k,(_,scade,_,_) in list(_SESSIONI.items()):
            if scade<ora or len(_SESSIONI)>=40:
                _SESSIONI.pop(k)
        _SESSIONI[token]=(chiave,ora+300,elenco,indice)
    return token

def _elenco(chiave,c):
    try:
        tutti=bollettino.non_lette()
    except (OSError,sqlite3.Error):
        return "Posta non verificata. La copia locale di Mail non è disponibile.",{}
    from .regole import piano
    if piano().solo_urgenti:
        c="urgenti"
    if c.endswith("urgenti"):
        tutti=[m for m in tutti if m.livello==0]
    if not tutti:
        from .regole import parlato
        if parlato():
            cosa="urgenti" if c.endswith("urgenti") else "da segnalare"
            return "Tra le mail non lette degli ultimi sette giorni sul Mac non ci sono messaggi "+cosa+".",{}
        return "Nessuna mail rilevante tra le non lette sincronizzate negli ultimi sette giorni.",{}
    elenco=tutti[:10]
    righe=[]
    voce=[]
    for livello,titolo in enumerate(("Urgenti","Da valutare")):
        voci=[f"{n}. {sintesi.breve(m.mittente,64)} · {sintesi.breve(m.oggetto,80)}"
              for n,m in enumerate(elenco,1) if m.livello==livello]
        if voci:
            righe.extend([titolo,*voci])
            voce.append(titolo+". "+". ".join(voci[:3])+".")
    if len(tutti)>10:
        righe.append(f"Mostrate 10 su {len(tutti)}. Verifichi le altre in Mail.")
    from .risposte import messaggio
    domanda=messaggio("Per quale vuole preparare una risposta?","posta")
    lettura=[]
    for n,m in enumerate(elenco,1):
        titolo=sintesi.per_voce(sintesi.breve(m.oggetto,80),"Oggetto sullo schermo")
        lettura.append(f"{n}. "+("Urgente. " if m.livello==0 else "Da valutare. ")+titolo+".")
    return " ".join(voce)+" "+domanda,{"voce":" ".join(lettura+[domanda]),"direzione_id":_ricorda(chiave,elenco),"pannello":"lettura",
            "dati_pannello":{"titolo":"Mail non lette · ultimi 7 giorni","testo":"\n".join([*righe,domanda])}}

def _messaggi_locali(m):
    _,indice=posta_mac._archivi()
    if indice == posta_mac.posta_app.INDICE:
        raw = posta_mac.posta_app.originale(m.ident)
        if raw:
            yield raw
        return
    if indice.name!="Envelope Index" or indice.parent.name!="MailData" or not re.fullmatch("V[0-9]+",indice.parents[1].name):
        return ""
    radice=indice.parents[1].resolve()
    from itertools import chain
    for file in chain(radice.glob(f"*/**/Messages/{m.ident}.emlx"),
                      radice.glob(f"*/**/Messages/{m.ident}.partial.emlx")):
        if file.resolve()!=file or not file.is_relative_to(radice) or not file.is_file():
            continue
        with file.open("rb") as stream:
            n=int(stream.readline(25))
            if not 0<n<=5_000_000:
                continue
            raw=stream.read(n)
        if len(raw)!=n:
            continue
        yield raw


def _originale(m):
    """Verifica intestazioni e data, senza allegati o HTML, anche per il lettore nativo."""
    for raw in _messaggi_locali(m):
        msg=email.message_from_bytes(raw,policy=policy.default)
        if (parseaddr(str(msg.get("From","")))[1].casefold()!=m.mittente.casefold()
            or str(msg.get("Subject",""))!=m.oggetto or not msg.get("Date")):
            continue
        data=parsedate_to_datetime(msg["Date"])
        if not data or abs(data.timestamp()-m.ora)>86400:
            continue
        parte=msg.get_body(preferencelist=("plain",))
        corpo=parte.get_content().strip() if parte else ""
        if corpo and not diario_jarvis._RISERVATO.search(corpo):
            return corpo
    return ""

def _bozza(env,m):
    if m.livello==0 and sintesi._CRITICO.search(m.oggetto+" "+m.anteprima):
        return "Prima verifichi l’avviso dal servizio originale. Nessuna risposta automatica.",{}
    try:
        root=f.radice(env)
        f.guida(root,{"email","clienti","testi"})
        tu,fonti=protocollo_azienda.stile(root,m.mittente.split("@")[0])
    except (OSError,ValueError):
        return "Second Brain non accessibile. Non posso verificare il registro da usare nella bozza.",{}
    s=(m.oggetto+" "+m.anteprima).lower()
    domanda=("Può indicarmi le scadenze e il risultato desiderato per il preventivo?" if "preventivo" in s else
             "Può propormi due orari per sentirci?" if re.search(r"incontro|appuntamento|riunione",s) else
             "Può descrivermi i passaggi in cui si verifica il problema?" if re.search(r"errore|problema|non funziona",s)
             else "Può indicarmi quale risultato ha la priorità e per quando Le serve?")
    if tu:
        domanda=domanda.replace("Può","Puoi").replace("Le serve","ti serve")
    oggetto=sintesi.breve(m.oggetto,100,"oggetto da verificare")
    corpo="Buongiorno,\n\ngrazie per il messaggio. "+domanda+"\n\nAndrea Salardi"
    from .regole import leggi
    if leggi()["Scrittura"]=="cordiale":
        corpo=corpo.replace("grazie per il messaggio.","grazie per avermi scritto.").replace("\n\nAndrea Salardi","\n\nUn cordiale saluto,\nAndrea Salardi")
    from .invii import mittente
    attiva=bool(mittente(env))
    istruzioni="Verifichi la bozza e confermi sul Mac." if attiva else "Invio email non collegato."
    from .risposte import profilo
    from .regole import piano
    tu=profilo("posta").get("tu")
    if attiva and tu:
        istruzioni="Verifica la bozza e conferma sul Mac."
    if "invio email" in piano().blocchi:
        istruzioni="Invio sospeso dalle regole locali."
    return f"Ho preparato la bozza per {sintesi.breve(m.mittente)} con oggetto «{oggetto}». {istruzioni}",{
        "_risposta_mail":{"a":m.mittente,"oggetto":"Re "+oggetto,"corpo":corpo},
        "voce":"Ho preparato la bozza di risposta. "+("Controlla" if tu else "Controlli")+" il destinatario sullo schermo. Nessun invio eseguito.",
        "pannello":"lettura","dati_pannello":{"titolo":"Bozza di risposta · nessun invio",
        "testo":f"Destinatario · {sintesi.breve(m.mittente)}\nOggetto · Re {oggetto}\n\n{corpo}"},
        "riferimenti":fonti}

def gestisci(env,db,spazio,c,turno,locale):
    token=turno.get("direzione_id")
    chiave=(str(db),spazio)
    attiva=isinstance(token,str) and token.startswith("posta-")
    if _LEGGI.fullmatch(c):
        return _elenco(chiave,c) if locale else ("Qui non posso aprire le mail. Le trova in Jarvis per Mac.",{"_limite_wa":"mail"})
    if not attiva:
        return
    with _LOCK:
        sessione=_SESSIONI.pop(token,None)
    if not locale or not sessione or sessione[0]!=chiave or sessione[1]<time.monotonic():
        return "Selezione scaduta. Riapra le mail sul Mac.",{}
    _,_,elenco,pos=sessione
    bozza=_RISPOSTA.fullmatch(c)
    intera=c.endswith(("parola per parola","per intero"))
    scelta=_SCELTA.fullmatch(c)
    if bozza and not re.fullmatch(
            r"(?:(?:prepara(?:mi)?|scrivi(?:mi)?|crea) (?:una |la )?(?:bozza di )?risposta|rispondi|rispondiamo)"
            r"(?: (?:a |alla |al )?(?:mail |email |numero )?(?:\d{1,2}|"+"|".join(_ORDINALI)+r")(?: mail| email)?)?",c):
        return "Il destinatario o le istruzioni sono cambiati. Quale mail dell’elenco intende?",{"direzione_id":_ricorda(chiave,elenco)}
    if bozza:
        scelta=re.fullmatch(r".* (?:alla |numero )?(\d{1,2}|"+"|".join(_ORDINALI)+r")(?: mail)?",c)
    if scelta:
        pos=int(scelta[1])-1 if scelta[1].isdigit() else _ORDINALI.index(scelta[1])
    elif not (bozza or re.fullmatch(r"(?:leggimela|leggila|leggi la mail|rileggila)(?: parola per parola| per intero)?",c)):
        return
    if pos is None and len(elenco)==1:
        pos=0
    if pos is None or not 0<=pos<len(elenco):
        return "Quale mail? Mi dica il numero nell’elenco.",{"direzione_id":_ricorda(chiave,elenco)}
    m=elenco[pos]
    if bozza:
        return _bozza(env,m)
    if intera:
        try:
            corpo=_originale(m)
        except (ValueError,TypeError,OSError,LookupError,sqlite3.Error):
            corpo=""
        if not corpo:
            return "Testo integrale non verificabile in locale. Apra l’originale in Mail.",{}
        r=corpo[:3500]+("\nIl resto è nel pannello." if len(corpo)>3500 else "")
    else:
        corpo=r=sintesi.tre_punti(m.mittente,m.oggetto,m.anteprima)
    alternativa=("Lettura integrale non disponibile a voce. Consulti il testo sullo schermo." if intera
                 else "Verifichi la richiesta del mittente sullo schermo. "+sintesi.azione(m.oggetto+" "+m.anteprima))
    return r,{"voce":sintesi.per_voce(r,alternativa),"direzione_id":_ricorda(chiave,elenco,pos),"pannello":"lettura",
              "dati_pannello":{"titolo":sintesi.breve(m.oggetto),"testo":corpo}}
