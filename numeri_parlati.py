"""Numeri italiani in contesti espliciti. Mai usato per codici, destinatari o consensi."""

import re
from functools import lru_cache

_BASE = "zero uno due tre quattro cinque sei sette otto nove dieci undici dodici tredici quattordici quindici sedici diciassette diciotto diciannove".split()
_DECINE = "venti trenta quaranta cinquanta sessanta settanta ottanta novanta".split()


def _nome(n):
    if n < 20:
        return _BASE[n]
    if n < 100:
        decina, resto = divmod(n, 10)
        t = _DECINE[decina - 2]
        return (t[:-1] if resto in (1, 8) else t) + (_nome(resto) if resto else "")
    centinaia, resto = divmod(n, 100)
    t = ("" if centinaia == 1 else _nome(centinaia)) + "cento"
    return (t[:-1] if 80 <= resto < 90 or resto == 8 else t) + (_nome(resto) if resto else "")


_VALORI = {_nome(i): i for i in range(1000)}
_VALORI.update({"un": 1, "una": 1})
_VALORI.update({s.replace("centott", "centoott"): n for s, n in _VALORI.items() if "centott" in s})


@lru_cache(maxsize=256)
def numero(s):
    s = s.lower().replace("é", "e").replace(" ", "")
    if s.isdecimal() and len(s) <= 6:
        return int(s)
    if s.startswith("mille"):
        migliaia, resto = 1, s[5:]
    elif "mila" in s:
        x, _, resto = s.partition("mila")
        migliaia = _VALORI.get(x, 0)
    else:
        return _VALORI.get(s)
    v = _VALORI.get(resto) if resto else 0
    if migliaia and v is not None:
        return migliaia * 1000 + v


_UNITA = re.compile(
    r"\b(?:euro|cent(?:esim[oi])?|per cento|al mese|mensili|minut[oi]|or[ae]|mes[ei]|giorn[oi]|settiman[ae])\b",
    re.I,
)


def con_unita(testo):
    """Sostituisce solo il numero davanti a un'unità, anche se il dettatore lo separa."""
    for unita in reversed(list(_UNITA.finditer(testo))):
        prefisso = testo[: unita.start()]
        parole = list(re.finditer(r"[a-zà-ù]+", prefisso, re.I))[-6:]
        for parola in parole:
            grezzo = prefisso[parola.start() :].strip()
            if not grezzo.isalpha() and not grezzo.replace(" ", "").isalpha():
                continue
            valore = numero(grezzo)
            if valore is not None:
                testo = prefisso[: parola.start()] + str(valore) + " " + testo[unita.start() :]
                break
    return testo


def offerta(frase):
    frase = con_unita(frase)

    def centesimi(m):
        return f"{m[1]},{int(m[2]):02d} euro"

    return re.sub(r"\b(\d{1,5}) euro e (\d\d?) (?:centesim[oi]|cent)\b", centesimi, frase, flags=re.I)
