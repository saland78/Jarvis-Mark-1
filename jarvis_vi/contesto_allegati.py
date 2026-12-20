"""Interpreta i riferimenti ai file della chat prima di cercare sul Mac."""
import re
from . import bozza_diretta as bozza
from .invii import _EMAIL
from . import decisione_posta as decisione

_VERBO = re.compile(
    r"^(?:(?:s[iì]|ok|va bene|jarvis|per favore|puoi|potresti|vorrei|mi|allora)[ ,]+)*"
    r"(?:allega|aggiungi|metti|inserisci|invia|manda|spedisci)(?:mi|me(?:li|le|lo|la)|li|le|lo|la)?\b", re.I)
_MAIL = re.compile(r"\b(?:in|ad?|via|per|alla|nella|con)\s+(?:(?:una|la|un['’]?|una nuova)\s*)?e?[ -]?mail\b",re.I)
_CHAT = re.compile(r"\b(?:tutt[ioea]|quest[ioea]|che (?:ti )?ho|appena (?:ricevut|inviat|mandat)[aeio]|in chat|su whatsapp|entramb[ie])\b",re.I)
_MAC = re.compile(r"\b(?:sul mac|dal mac|sul computer|in archivio|nella cartella|cerca|trova)\b",re.I)
_INDIRIZZO = re.compile(
    r"(?P<utente>[a-z0-9_+-]+(?:[ .]+[a-z0-9_+-]+)*)[ ,]*(?:chiocciola|@)[ ,]*"
    r"(?P<dominio>[a-z0-9-]+(?:\s*(?:\.|\bpunto\b)\s*[a-z0-9-]+)+)"
    r"(?=$|[ ,;:!?.])",re.I|re.ASCII)
_DEST = re.compile(r"^(?:(?:di|a|ad|per|alla|all['’]indirizzo|indirizzo|il destinatario è|scrivi a)[ ,:]+)+",re.I)
_CAMPI = re.compile(r"\b(?:con oggetto|oggetto|e scrivi|scrivi|testo|corpo|messaggio)\b",re.I)


def parlato(frase):
    # Solo nel campo destinatario. Nessuna correzione approssimativa del dominio.
    raw=_DEST.sub("",frase.strip(" ,:"))
    if _EMAIL.match(raw):
        return raw
    m=_INDIRIZZO.match(raw)
    if not m or re.search(r"\b(?:non|oppure|anzi|anche|invia|manda|copia|scrivi|e|o|zero|uno|due|tre|quattro|cinque|sei|sette|otto|nove|punto|trattino|meno|basso|mail|al|alla|indirizzo)\b",m['utente'],re.I):
        return frase
    dominio=re.sub(r"\s*(?:\.|\bpunto\b)\s*",".",m["dominio"],flags=re.I)
    indirizzo=m["utente"].replace(" ","").lower()+"@"+dominio.lower()
    if not _EMAIL.fullmatch(indirizzo):
        return frase
    return indirizzo+raw[m.end():]


def richiesta(env, frase, vocale, files):
    m=_VERBO.match(frase)
    if not m:
        return
    resto=frase[m.end():].strip(" ,.")
    mail=_MAIL.search(resto)
    prefisso=resto[:mail.start()].strip(" ,.") if mail else resto
    if _MAC.search(prefisso):
        return
    if not mail and re.match(r"(?i)^(?:(?:una|la|un['’]) *)?e?[ -]?mail\b",resto):
        return
    pronome=bool(re.search(r"(?:li|le)$",m[0],re.I))
    riferimento=pronome or _CHAT.search(prefisso) or re.match(r"(?i)^(?:i file|gli allegati|i documenti) (?:ad?|per) ",resto)
    if not riferimento and not (mail and re.fullmatch(
            r"(?:(?:il|i|la|le|gli) )?(?:file|document[oi]|foto|immagin[ei]|pdf|allegat[oi])?",prefisso,re.I)):
        return
    if not mail and not pronome and not re.search(r"\b(?:file|foto|immagin[ei]|document[oi]|pdf|allegat[oi]|tutt[ioea]|entramb[ie])\b",prefisso,re.I):
        return
    if not files:
        return "Non ho file attivi in questa chat. Rimandami gli allegati."
    if re.search(r"\b(?:solo|tranne|escludi|eccetto|senza|primo|secondo|ultimo)\b",prefisso,re.I):
        return "Per evitare errori, indica quali file togliere con «togli» e il numero."
    plurale=pronome or re.search(r"\b(?:tutt[ioea]|entramb[ie]|i file|allegati|documenti|immagini)\b",prefisso,re.I)
    tipi={f["mime"] for f in files}
    parziale=(re.search(r"\b(?:foto|immagin[ei])\b",prefisso,re.I) and not all(x.startswith("image/") for x in tipi)
              or re.search(r"\bpdf\b",prefisso,re.I) and tipi!={"application/pdf"})
    if (re.search(r"\b(?:foto|immagin[ei])\b",prefisso,re.I) and re.search(r"\b(?:pdf|documento)\b",prefisso,re.I)
            and all(x.startswith("image/") or x=="application/pdf" for x in tipi) and "application/pdf" in tipi and len(tipi)>1):
        plurale,parziale=True,False
    if len(files)>1 and (not plurale or parziale):
        return "Ho più allegati. Vuoi includerli tutti? Dimmi «allega tutto» oppure «togli» e il numero."
    seguito=resto[mail.end():].strip(" ,.:") if mail else ""
    if not mail:
        indirizzo=re.search(r"\b(?:ad?|per)\s+(?=.*(?:@|chiocciola))",resto,re.I)
        if indirizzo:
            seguito=resto[indirizzo.start():]
        elif re.search(r"@|chiocciola|\b(?:oggetto|scrivi)\b",resto,re.I):
            return "Ho i file. Scrivi l’indirizzo del destinatario per continuare."
    return campi_mail(env,seguito,vocale)


def campi_mail(env,frase,vocale):
    frase=decisione.senza_comando(frase)
    if vocale:
        frase=parlato(frase)
    dati=bozza.seguito(env,frase)
    if dati:
        return dati
    testo=decisione.estrai_testo(frase)
    return dict(corpo=testo) if testo else {}
