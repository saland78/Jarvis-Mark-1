"""Continuità fra più vocali, messaggi e allegati nella chat personale."""
import re
from . import bozza_diretta as bozza, contesto_allegati as contesto
from .decisione_posta import senza_comando

_NUOVA = re.compile(
    r"^(?:(?:ora|adesso|invece|poi|jarvis)[, ]+)*(?:(?:scrivi|prepara|inizia|crea|manda|fai|facciamo) )?"
    r"(?:(?:un['’ ]?altra|una nuova|nuova|altra|una seconda) (?:e-?)?mail|(?:una )?mail (?:nuova|separata|diversa))\b[ ,.:]*",re.I)
_AGGIUNGI = re.compile(
    r"^(?:(?:e |poi )?(?:aggiungi(?: anche)?(?: al testo| alla mail| in fondo| alla fine)?|"
    r"continua(?: il testo)?(?: con)?|scrivi anche|poi scrivi|e scrivi anche|inoltre scrivi|"
    r"metti in fondo|aggiungi un paragrafo))\b[ ,:.-]+(.+)$",re.I|re.S)
# La frase dopo un indicatore esplicito di dettatura è contenuto letterale.
_TESTO_ESPLICITO = re.compile(
    r"^(?:(?:e |poi )?(?:aggiungi(?: anche)? (?:al|nel) (?:testo|corpo)|"
    r"continua(?: il testo)? con|scrivi anche|nel (?:testo|corpo) (?:scrivi|metti)|"
    r"aggiungi un paragrafo))\b[ ,:.-]+(.+)$",re.I|re.S)

def aggiungi_testo(s,testo):
    vecchio=s.get("corpo") or ""
    if not vecchio.endswith(testo):
        s["corpo"]=(vecchio+"\n"+testo).strip()
    s.pop("risultati",None)
    s["richiesta"]=True

_CORPO_ESPLICITO = re.compile(
    r"^(?:(?:il |come )?(?:testo|corpo)(?: della mail)?(?: è| metti| scrivi)?|"
    r"cambia (?:il )?(?:testo|corpo) (?:in|con))[: ,]+(.+)$",re.I|re.S)
_OGGETTO = re.compile(r"^(?:(?:come|con) |(?:l['’]))?oggetto(?: è| metti)?[ :,-]+(.+)$",re.I|re.S)
_STESSA = re.compile(r"(?:(?:si|ok) )?(?:(?:alla|nella|per la|la) )?(?:stessa(?: mail)?|questa mail|quella di prima|aggiungil[ioea]|allegal[ioea]|allega tutto|continua|unisci|tutti insieme)$")


def destinazione(env,frase,vocale):
    if vocale:
        frase=re.sub(r"(?i)^(?:(?:jarvis|per favore)[, ]+)*(?:scrivi|manda|invia|prepara|spedisci)(?:mi)? (?:una |la )?(?:e-?)?mail (?:a|ad|per) ","",frase)
        frase=contesto.parlato(frase)
    return bozza.nuova(env,frase) or bozza.seguito(env,frase)


def _chiave(profilo):
    return ("sospesa",profilo)


def descrivi(s):
    campo=s.get("dati",s)
    return ("prima" if s.get("ordine",1)==1 else "seconda")+" per "+(campo.get("a") or "indirizzo da indicare")


def domanda_file(s,altra):
    return "A quale mail aggiungo il file? Alla "+descrivi(s)+" o alla "+descrivi(altra)+"?"


def scegli(c,attiva,altra):
    from .lettura_posta_wa import norm
    m=re.fullmatch(r"(?:(?:torna|torniamo|passa|passiamo|riprendi|mostra|apri|ritorna|aggiungil[oaie]|allegal[oaie]) )?"
                   r"(?:(?:alla|la|a|l|all|quella|quella della|per la|per) )?"
                   r"(?:(?:mail|email|bozza) (?:di |per |con oggetto )?)?(.+?)(?: mail| email| bozza)?",c)
    if not m:
        return
    chiave=m[1]
    if chiave in ("precedente","altra","di prima"):
        return "altra" if altra else None
    scelte=[]
    for nome,s in (("attiva",attiva),("altra",altra)):
        if not s:
            continue
        campo=s.get("dati",s)
        valori={"prima" if s.get("ordine",1)==1 else "seconda"}
        valori.update(norm(campo.get(k) or "") for k in ("a","oggetto"))
        if chiave in valori and chiave and (chiave in ("prima","seconda") or c!=chiave):
            scelte.append(nome)
    return scelte[0] if len(scelte)==1 else None


def gestisci(env,profilo,frase,vocale,s,d,c):
    from . import composizione_wa as comp, risposta_posta_wa as r
    sospesa=comp._apri(_chiave(profilo))
    if not s and not d and not sospesa:
        nuova=_NUOVA.match(frase)
        if nuova:
            dati=destinazione(env,frase[nuova.end():],vocale)
            return comp._passo(env,profilo,dict(dati or {},files=[],richiesta=True))
        return
    frase=senza_comando(frase)
    def riprendi():
        if not d:
            return s
        if r._ritira(profilo,d["codice"]) is not d:
            return None
        return comp._da_bozza(d)
    scelta=scegli(c,d or s,sospesa) if sospesa else None
    if s and s.get("da_assegnare") and sospesa:
        if _STESSA.fullmatch(c):
            scelta="attiva"
        if not scelta:
            return r._esito(domanda_file(s,sospesa))
        scelta_s=sospesa if scelta=="altra" else s
        copia=dict(scelta_s,files=list(scelta_s["files"]))
        for file in s["da_assegnare"]:
            comp._aggiungi(copia,file)
        copia.pop("da_assegnare",None)
        if scelta=="altra":
            s.pop("da_assegnare")
            comp._salva(_chiave(profilo),s)
        return comp._passo(env,profilo,copia)
    if scelta=="attiva":
        corrente=riprendi()
        if not corrente:
            return r._esito("Bozza scaduta. Nessun invio.")
        return comp._passo(env,profilo,corrente)
    if scelta=="altra" or c in ("riprendi la mail precedente","torna alla mail precedente","riprendi la prima mail","torniamo alla mail di prima"):
        if not sospesa:
            return r._esito("Non ho una seconda bozza attiva.")
        corrente=riprendi()
        if d and not corrente:
            return r._esito("Bozza scaduta.")
        comp.chiudi(_chiave(profilo))
        if corrente:
            comp._salva(_chiave(profilo),corrente)
        return comp._passo(env,profilo,sospesa)
    if not s and not d:
        return
    nuova=_NUOVA.match(frase)
    if nuova:
        corrente=riprendi()
        if not corrente:
            return r._esito("Bozza scaduta.")
        if sospesa:
            return comp._passo(env,profilo,corrente,"Ci sono già due bozze. Riprendi la precedente o annulla quella attiva. ")
        files=corrente.pop("da_assegnare",[])
        frammento=corrente.pop("frammento","")
        corrente.pop("versioni",None)
        comp._salva(_chiave(profilo),corrente)
        dati=destinazione(env,frase[nuova.end():],vocale)
        nuova_s=dict(files=files,richiesta=True,ordine=3-corrente.get("ordine",1))
        nuova_s.update(dati or {})
        if frammento and not nuova_s.get("corpo"):
            nuova_s["corpo"]=frammento
        return comp._passo(env,profilo,nuova_s,"Ho tenuto separata la mail precedente. ")
    if s and s.get("frammento"):
        if c in ("scarta aggiunta","scarta l aggiunta","ignora","non aggiungere","no"):
            s.pop("frammento")
        elif _STESSA.fullmatch(c) or c in ("aggiungi","si aggiungi","alla stessa mail","stessa email"):
            s["corpo"]=(s["corpo"]+"\n"+s.pop("frammento")).strip()
        else:
            return r._esito("Il testo in più va nella stessa mail o in una nuova? Puoi anche dire «ignora».")
        return comp._passo(env,profilo,s)
    if s and s.get("da_assegnare"):
        if not _STESSA.fullmatch(c) and c not in ("si","si aggiungi","aggiungi","stessa email"):
            return r._esito("Questi file sono per la stessa mail o per una nuova? Nessun invio.")
        copia=dict(s,files=list(s["files"]))
        for file in s["da_assegnare"]:
            comp._aggiungi(copia,file)
        copia.pop("da_assegnare")
        return comp._passo(env,profilo,copia)
    if s and s.get("a") and c in ("riprendi la mail","riprendi la bozza","torniamo alla mail","mostra anteprima"):
        return comp._passo(env,profilo,s)
    if r.comando(frase):
        return
    # Il cambio di destinatario non sposta mai i file della bozza esistente.
    a=d["dati"]["a"] if d else s.get("a")
    if a and ("@" in frase or "chiocciola" in c):
        dati=destinazione(env,frase,vocale)
        if dati and dati["a"].casefold()!=a.casefold():
            corrente=riprendi()
            if corrente:
                comp._salva(profilo,corrente)
            return r._esito("La mail aperta è per "+a+". Per scrivere separatamente di’ «nuova mail a "+dati["a"]+"». Nessun allegato spostato.")
    aggiunta=_AGGIUNGI.match(frase)
    if aggiunta and not re.match(r"(?i)^(?:(?:un|una|la|il|questa|questo|i|le) )?(?:foto|immagine|documento|file|pdf|allegato|in copia|come allegato)\b",aggiunta[1]):
        corrente=riprendi()
        if not corrente:
            return r._esito("Bozza scaduta.")
        aggiungi_testo(corrente,aggiunta[1].strip())
        return comp._passo(env,profilo,corrente)
    if s and not s.get("a"):
        titolo=_OGGETTO.match(frase)
        if titolo:
            s.update(oggetto=titolo[1].strip(),richiesta=True)
            return comp._passo(env,profilo,s)
        if vocale and ("chiocciola" in c or "@" in frase):
            dati=destinazione(env,frase,True)
            if dati:
                return comp._continua(env,profilo,s,dati)
        if not bozza.generica(frase) and not re.match(r"(?i)^scrivi (?:una |la )?(?:e-?)?mail",frase) and bozza._TESTO.match(frase) and "@" not in frase and "chiocci" not in c:
            s.update(corpo=bozza._TESTO.sub("",frase,count=1).strip(),richiesta=True)
            return comp._passo(env,profilo,s)
