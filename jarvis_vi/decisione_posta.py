"""Decisioni locali sulla composizione. Non autorizza né effettua spedizioni."""
import re

_CODA = re.compile(
    r"(?:\s+(?:e\s+)?poi\s+|(?<=[.!?;])\s+|,\s*(?:e\s+)?poi\s+)"
    r"(?:invia|manda|spedisci)(?:la|\s+(?:la (?:mail|bozza|risposta)|l['’]e-?mail))?"
    r"(?:\s+(?:pure|adesso|ora|per favore))?[.! ]*$",re.I)
_TESTO = re.compile(
    r"\b(?:(?:e\s+)?(?:poi\s+)?scrivi(?:gli|le)?(?:\s+(?:nella|come testo della)\s+e-?mail|\s+nella mail)?"
    r"|(?:il |come )?(?:testo|corpo)(?: della mail)?(?: è|(?=[:]))?)\b[\s:,.–-]*",re.I)


def senza_comando(frase):
    """Solo una coda operativa isolata. I testi tra virgolette restano letterali."""
    frase=frase.strip()
    m=_CODA.search(frase)
    if not m or not frase[:m.start()].strip():
        return frase
    return frase[:m.start()].rstrip(" ,")


def estrai_testo(frase):
    m=_TESTO.search(frase)
    if not m or ("scrivi" not in m[0].lower() and ":" not in m[0] and " è" not in m[0]):
        return ""
    return senza_comando(frase[m.end():])


def domanda(s, incerto=False):
    """Decide la domanda sulla base dei dati ancora assenti, non del numero del turno."""
    files=s.get("files",[])
    n=len(files)
    pronti=("Ho già "+("un allegato" if n==1 else f"{n} allegati")) if n else ""
    if s.get("corpo"):
        pronti=(pronti+" e il testo") if pronti else "Ho già il testo"
    if s.get("oggetto"):
        pronti=(pronti+" e l’oggetto") if pronti else "Ho già l’oggetto"
    if not s.get("a"):
        richiesta="Non ho capito l’indirizzo. Scrivilo qui." if incerto else "A quale indirizzo scrivo?"
        if not incerto and not s.get("corpo") and not s.get("oggetto"):
            richiesta+=" Puoi dirmi anche oggetto e testo insieme."
        return (pronti+". " if pronti else "")+richiesta
    if not s.get("oggetto") and not s.get("oggetto_proposto"):
        return ("Quale oggetto vuoi mettere nella mail?" +
                (" Ho già il testo per "+s["a"]+"." if s.get("corpo") else " Puoi dirmi anche il testo."))
    if not s.get("corpo"):
        return "Che cosa vuoi scrivere a "+s["a"]+"?"
    if s.get("attende_file"):
        return "Aspetto il file da aggiungere alla mail per "+s["a"]+"."
    return ""


def chiarisci(profilo):
    from . import composizione_wa as c, risposta_posta_wa as r
    with r._lock:
        d=r._attese.get(profilo)
    if d:
        return "La bozza è pronta. Non ho capito il vocale. Nessun invio. Per confermare usa «Rispondi» sull’anteprima e scrivi «invia»."
    s=c._apri(profilo)
    if not s:
        return ""
    if s.get("attende_scelta_allegati"):
        return f"Ho {len(s['files'])} file. Vuoi allegarli tutti alla stessa mail?"
    if not s.get("richiesta") and not s.get("a") and s["files"]:
        return "Vuoi che legga il file ricevuto o lo alleghi a una mail?"
    return domanda(s) or "Ho i dati della mail, ma non ho potuto preparare l’anteprima. Nessun invio."
