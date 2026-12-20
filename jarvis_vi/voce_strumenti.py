"""Solo sintesi locali di briefing, posta e listino. Non rilegge mai il payload del pannello."""
from datetime import date
import re

_DATE = re.compile(r"(?<![\w/.-])(\d{4}-\d{2}-\d{2})(?![\w/-])")
_MESI = ("gennaio","febbraio","marzo","aprile","maggio","giugno",
         "luglio","agosto","settembre","ottobre","novembre","dicembre")
_TECNICO = re.compile(r'[{}]|\b(?:event_id|widget|call_id|payload|traceback|tool_call)\b',re.I)
_MAIL = re.compile(r"^\d+\. (Urgente|Da valutare)\. ",re.M)
_RINVIO = "I dettagli sono sullo schermo."


def _data(m):
    # Il formato numerico rimane intatto sul pannello. Non correggere date impossibili.
    try:
        giorno = date.fromisoformat(m[1])
    except ValueError:
        return m[1]
    return data_italiana(giorno)


def data_italiana(giorno):
    numero = "primo" if giorno.day == 1 else giorno.day
    return f"{numero} {_MESI[giorno.month-1]} {giorno.year}"


def _sezione(testo, limite):
    # Una sola frase completa quando una fonte invade il tempo delle altre.
    testo = _DATE.sub(_data, testo.strip()).replace(" · ", ", ")
    if _TECNICO.search(testo):
        return _RINVIO
    if len(testo) <= limite:
        return testo
    frase = re.split(r"(?<=[.!?])\s+",testo,maxsplit=1)[0]
    if len(frase) > limite or len(frase.split()) < 3 or not frase.endswith((".", "!", "?")):
        return _RINVIO
    return f"{frase} Il resto è sullo schermo."


def _posta(testo):
    # Non ricavare mai un nome da un indirizzo. Il dettaglio resta sul pannello.
    if testo.startswith("1. Mittente · ") and "\n2. Richiesta o problema · " in testo:
        _, corpo = testo.split("\n2. Richiesta o problema · ",1)
        return "Il mittente è sullo schermo. " + corpo.replace("\n3. Azione consigliata · ", " ")
    if _MAIL.match(testo) and (len(testo)>480 or "da verificare sul Mac" in testo):
        voci = re.findall(r"(?:^| )\d+\. (Urgente|Da valutare)\. ",testo)
        urgenti = voci.count("Urgente")
        domanda = testo.rsplit(". ",1)[-1]
        if voci and domanda.endswith("?") and "risposta" in domanda and len(domanda)<100:
            return f"Messaggi in elenco, {len(voci)}. Urgenti, {urgenti}. L’elenco è sullo schermo. {domanda}"
    return testo


def applica(extra, briefing, integrale):
    """Modifica esclusivamente la voce già selezionata e filtrata dal modulo sorgente."""
    from . import regole, sintesi
    voce = extra.get("voce")
    if not isinstance(voce,str) or not voce or regole.piano().riservata or integrale:
        return
    if briefing:
        # Le quattro sezioni già ordinate non si contendono lo stesso limite.
        nuova = "\n".join(_sezione(r,110) for r in voce.splitlines()[:4])
    elif str(extra.get("direzione_id","")).startswith("posta-") and extra.get("pannello")=="lettura":
        nuova = _sezione(_posta(voce),480)
    elif extra.get("fonti_azienda") and not extra.get("rapporto"):
        nuova = re.sub(r"\b([Ss]it[oi]) web\b",r"\1",voce)
    else:
        return
    if nuova and nuova != voce:
        extra["voce"] = sintesi.per_voce(nuova, _RINVIO)
