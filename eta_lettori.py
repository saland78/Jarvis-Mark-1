"""Estrae l'età di lettura senza trattare altri numeri come risposte editoriali."""

import re

from comprensione import parole

_NOMI = [
    "zero",
    "uno",
    "due",
    "tre",
    "quattro",
    "cinque",
    "sei",
    "sette",
    "otto",
    "nove",
    "dieci",
    "undici",
    "dodici",
    "tredici",
    "quattordici",
    "quindici",
    "sedici",
    "diciassette",
]
_N = {s: i for i, s in enumerate(_NOMI)}
_N.update({str(i): i for i in range(18)})
_NUMERO = "(?:" + "|".join(_N) + ")"
_FASCIA = re.compile(
    rf"(?P<prima>{_NUMERO})(?: (?:e |a |ai |agli |alle |fino a |fino ai |fino agli )?(?P<ultima>{_NUMERO}))?"
)
_RISPOSTA = re.compile(
    r"(?:(?:e|ok|no|ma|dai|da|tra|fra|di|dell|del|delle|il|la|l|eta|età|anni|fascia|lettori|"
    r"ai|agli|dei|degli|per|direi|fai|sui|allora|intendevo|pensavo|a|è|sono|hanno|bambin[ieo]|ragazz[ie]|"
    r"indicativamente|circa|un|una|libro|pubblico|diamo|facciamo|piuttosto|invece|meglio) )*"
    + _FASCIA.pattern
    + r"(?: anni)?(?: circa| compiuti| grazie| per favore)?"
)


def estrai(frase, *, nella_domanda=False):
    c = parole(frase)
    if nella_domanda:
        m = re.search(r"\b" + _FASCIA.pattern + r" anni\b", c)
    else:
        m = _RISPOSTA.fullmatch(c)
    if not m:
        return None
    a = _N[m["prima"]]
    b = _N[m["ultima"]] if m["ultima"] else a
    return (a, b) if a <= b else None


def etichetta(fascia):
    a, b = fascia
    return f"{a}–{b} anni" if a != b else ("1 anno" if a == 1 else f"{a} anni")


def doppia_lettura(testo, alternative):
    """Solo età. Mai trasformare un numero isolato, un consenso, un ordine o un testo libero."""
    singola = estrai(testo)
    if (
        not singola
        or singola[0] != singola[1]
        or not re.search(r"\b(?:et[aà]|anni)\b", testo, re.IGNORECASE)
    ):
        return None
    # Per le ipotesi conta la coppia numerica davanti ad «anni», non l'articolo.
    fasce = [estrai(x, nella_domanda=True) for x in alternative]
    if len(fasce) >= 2 and fasce[0] and fasce[0] == fasce[1]:
        a, b = fasce[0]
        if a < b and singola[0] in (a, b):
            return a, b
    return None
