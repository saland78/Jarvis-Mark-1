"""Filtro italiano fittizio, caricato soltanto dalla suite di test."""
import re
from functools import lru_cache


AVVISO = "Per riservatezza, controlla il testo sullo schermo."

_NOMI = {
    "andrea", "autom", "alfa", "bianchi", "bottega", "davide", "dennis",
    "milano", "modena", "rosa", "salardi", "sole", "torino", "blu",
    "jarvis", "account",
}
_TERMINI = {
    "agenzia", "appunti", "archivio", "assistente", "bozza", "bozze",
    "cervello", "commessa", "commesse", "configurazione", "contatto",
    "corrispondenza", "dizionario", "documento", "documenti",
    "fattura", "fatture", "filtro", "gestionale", "gestionali", "indicato",
    "intelligenza", "artificiale", "lettera", "lessico", "mail", "meteo",
    "modello", "nome", "nomi", "parola", "parole", "percorso", "posta",
    "preventivo", "preventivi", "pronuncia", "pronunciabile", "prospect",
    "riservatezza", "servizio", "segnalazione", "sigla", "testo", "voce",
    "euro", "chat", "briefing", "esportazione", "riprenda", "automazioni", "saas",
    "buongiorno", "buonasera", "pomeriggio", "salve", "ciao",
}
_INGLESE = {
    "answer", "are", "brain", "could", "forecast", "has", "hello", "here",
    "is", "ready", "second", "sorry", "test", "this", "was", "were", "will",
    "with", "your",
}


@lru_cache(maxsize=1)
def _italiano():
    from spellchecker import SpellChecker
    return SpellChecker(language="it")


def _sconosciuta(parola, italiano):
    minuscola = parola.casefold()
    if minuscola in _NOMI or minuscola in _TERMINI:
        return False
    if minuscola in _INGLESE:
        return True
    return minuscola not in italiano


def parole_sconosciute(testo):
    italiano = _italiano()
    sconosciute = []
    testo = re.sub(r"(?i)\b(?:l|dell|nell|sull|dall|all|un|uno)['’]", "", testo)
    for parola in re.findall(r"[^\W\d_]+", testo, flags=re.UNICODE):
        if len(parola) < 2:
            continue
        if _sconosciuta(parola, italiano):
            sconosciute.append(parola)
    return sconosciute


def prepara(testo):
    testo = re.sub(r"https?://[^\s]+", "il collegamento indicato", testo, flags=re.I)
    testo = re.sub(r"\b[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}\b", "il contatto indicato", testo)
    for sigla, equivalente in {
        "AI": "intelligenza artificiale",
        "XML": "linguaggio di markup estensibile",
        "SDI": "sistema di interscambio",
        "SEO": "posizionamento sui motori di ricerca",
        "CRM": "gestione dei clienti",
        "SaaS": "software come servizio",
    }.items():
        testo = re.sub(r"\b" + sigla + r"\b", equivalente, testo)
    return testo
