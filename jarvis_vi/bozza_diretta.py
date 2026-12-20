"""Richieste di composizione. Nessuna ricerca in rubrica, nessun invio."""
import re

from .invii import _EMAIL
from .decisione_posta import senza_comando


_INIZIO = re.compile(
    r"^(?:(?:ciao|jarvis|senti|allora|per favore|mi|puoi|potresti|vorrei che|"
    r"vorrei|voglio|devo|per cortesia|mi piacerebbe)[,\s]+){0,6}"
    r"(?:scrivi(?:mi)?|scrivere|scrivessi|prepara(?:mi)?|preparare|preparassi|"
    r"componi(?:mi)?|comporre|crea(?:mi)?|creare|manda(?:mi)?|mandare|invia(?:mi)?|inviare)\s+"
    r"(?P<mail>(?:(?:una|la|un['’]?|l['’])\s*)?(?:nuova\s+)?(?:e[ -]?)?mail\s+)?"
    r"(?:(?:a|ad|alla|al|per|sulla|sul)\s+|all['’])(?:l['’])?(?:indirizzo(?:\s+e-?mail)?\s+)?"
    r"(?P<a>(?:la\s+)?mia\s+(?:(?:casella|posta|e-?mail|mail)\s+)?g\s?mail|"
    + _EMAIL.pattern + r")(?=$|[\s,;:!?]|\.(?:\s|$))", re.I)
_OGGETTO = re.compile(r"^(?:(?:con|come)\s+)?(?:l['’])?(?:oggetto|titolo)\b[\s:,-]*", re.I)
_TESTO = re.compile(
    r"^(?:e\s+)?(?:(?:con\s+)?(?:(?:il|questo|il seguente)\s+)?"
    r"(?:testo|messaggio|corpo(?: della mail)?)|scrivi(?:gli|le)?(?:\s+nella (?:e-?)?mail)?|dicendo(?:\s+che)?|"
    r"digli(?:\s+che)?|dille(?:\s+che)?|cos[iì])\b[\s:.,-]*", re.I)
_STOP = re.compile(
    r"^(?:per favore|grazie|ti (?:detto|mando|invio) (?:il )?(?:testo|contenuto|vocale)"
    r"(?: (?:a voce|in un vocale))?)[.!?]*$", re.I)


def _senza_virgolette(s):
    if len(s) >= 2 and s[0] + s[-1] in ('""', '«»', '“”'):
        return s[1:-1].strip()
    return s


def nuova(env, frase):
    """Restituisce solo i dati espressamente indicati per una nuova bozza."""
    if not isinstance(frase, str):
        return None
    frase = senza_comando(frase)
    m = _INIZIO.match(frase)
    if not m or frase.count("@") > 1:
        return None
    a = m["a"]
    if "@" not in a:
        a = (env.get("JARVIS_CRM_GMAIL") or "").strip().lower()
        if not a.endswith("@gmail.com") or "@" in frase:
            return None
    if not _EMAIL.fullmatch(a) or len(a) > 254 or len(a.split("@")[0]) > 64:
        return None
    rest = frase[m.end():]
    s = rest.lstrip(" \r\n\t.,;:!?–-")
    if re.match(r"^(?:e (?:a|ad|alla|anche)|in copia|ccn?|bcc|rispond\w*|"
                r"in risposta|allega\w*|con (?:il |un |l['’])?(?:documento|file|pdf|allegato))\b", s, re.I):
        return None
    oggetto = ""
    if _OGGETTO.match(s):
        s = _OGGETTO.sub("", s, count=1)
        citato = re.match(r'^(?:"([^"]*)"|«([^»]*)»|“([^”]*)”)', s)
        if citato:
            oggetto = next(v for v in citato.groups() if v is not None).strip()
            s = s[citato.end():].lstrip(" \r\n\t.,;:–-")
        else:
            for taglio in re.finditer(r"[,.;:!?]?\s+|[;:]", s):
                if ("\n" in taglio[0] or ";" in taglio[0] or _TESTO.match(s[taglio.end():])
                        or re.match(r"(?:buongiorno|buonasera|ciao|gentile)\b", s[taglio.end():], re.I)):
                    oggetto, s = s[:taglio.start()].strip(), s[taglio.end():].strip()
                    break
            else:
                oggetto, s = s.strip(), ""
    elif s and not (_TESTO.match(s) or _STOP.fullmatch(s) or rest.startswith((":", ",", ". ", "\n"))
                    or re.match(r"(?:buongiorno|buonasera|ciao|gentile)\b", s, re.I)):
        return None
    corpo = "" if _STOP.fullmatch(s) else _senza_virgolette(_TESTO.sub("", s, count=1).strip())
    return {"a": a, "oggetto": oggetto, "corpo": corpo}


_GENERICA = re.compile(
    r"(?:(?:ciao|jarvis|senti|allora|per favore|mi|puoi|potresti|vorrei che|"
    r"vorrei|voglio|devo|per cortesia|mi piacerebbe|ho bisogno di|dobbiamo)[,\s]+){0,6}"
    r"(?:scrivi(?:mi)?|scrivere|scrivessi|prepara(?:mi)?|preparare|preparassi|"
    r"componi(?:mi)?|comporre|crea(?:mi)?|creare|manda(?:mi)?|mandare|invia(?:mi)?|inviare|"
    r"spedisci|spedire|facciamo|prepariamo|scriviamo|mandiamo|inviamo)\s+"
    r"(?:(?:una|la|un['’]?|l['’])\s*)?(?:nuova\s+)?(?:e[ -]?)?mail"
    r"(?:[,\s]+(?:per favore|per cortesia|grazie|con (?:questi |gli |degli )?allegati|"
    r"con (?:queste |le |delle )?foto))?[.!?]*", re.I)
_SEGUITO = re.compile(
    r"^(?:(?:jarvis|allora|ok|s[iì]|per favore)[,\s]+){0,3}"
    r"(?:(?:il destinatario|l['’]indirizzo(?: e-?mail)?|la mail)\s*(?:[èe]|:|sarà)\s*|"
    r"(?:mandala|inviala|scrivi|spediscila|mandiamola|la mando|devi mandarla|"
    r"la devi mandare|va inviata|va mandata)\s+)?"
    r"(?:(?:a|ad|alla|al|per|sulla|sul)\s+|all['’])?"
    r"(?:(?:l['’])?indirizzo(?:\s+e-?mail)?[\s:]+)?"
    r"(?P<a>(?:la\s+)?mia\s+(?:(?:casella|posta|e-?mail|mail)\s+)?g\s?mail|"
    + _EMAIL.pattern + r")(?=$|[\s,;:!?]|\.(?:\s|$))", re.I)


def generica(frase):
    """Solo apertura di una composizione senza destinatario o autorizzazione."""
    return isinstance(frase, str) and bool(_GENERICA.fullmatch(frase.strip()))


def seguito(env, frase):
    """Solo dopo una domanda sul destinatario. Non dedurre indirizzi da nomi."""
    if not isinstance(frase, str):
        return None
    frase = senza_comando(frase)
    m = _SEGUITO.match(frase)
    if not m:
        return None
    rest = frase[m.end():]
    inizio = "Scrivi una mail a " + m["a"]
    dati = nuova(env, inizio + rest)
    if dati is not None or not rest.strip():
        return dati
    # Ammette testo libero subito dopo il recapito. nuova mantiene i controlli
    # su indirizzi multipli, destinatari in copia, allegati e risposte.
    if re.match(r"^[\s.,;:!?-]*(?:non|invece|oppure|anzi|o|e|ma|senza|con|da|a|ad|alla|per|"
                r"manda\w*|invia\w*|conferm\w*|annulla\w*|modifica\w*|cambia\w*)\b", rest, re.I):
        return None
    return nuova(env, inizio + ": " + rest.lstrip(" \t\r\n.,;:!?–-"))
