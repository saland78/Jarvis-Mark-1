"""Le attese sono condivise dai lavoratori dello stesso processo."""

from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from math import ceil, isfinite
from threading import Lock
from time import monotonic
from urllib.parse import urlsplit

_lock = Lock()
_ripresa = {}


def servizio(url):
    p = urlsplit(url)
    if p.hostname == "api.tavily.com":
        return "Tavily " + ("usage" if p.path == "/usage" else "search")
    if p.hostname == "api.groq.com":
        return "Groq"
    return "Servizio esterno"


def intervallo(errore, predefinito):
    valore = (errore.headers or {}).get("Retry-After")
    if not valore:
        return predefinito
    try:
        n = float(valore)
        if not isfinite(n):
            return predefinito
    except ValueError:
        try:
            n = (parsedate_to_datetime(valore) - datetime.now(timezone.utc)).total_seconds()
        except (ValueError, TypeError, OverflowError):
            return predefinito
    return max(1, ceil(n))


def annota(errore, modello=None):
    errore.solo_modello = bool(modello)
    nome = (servizio(errore.url), modello) if modello else servizio(errore.url)
    with _lock:
        _ripresa[nome] = max(_ripresa.get(nome, 0), monotonic() + intervallo(errore, 2))


def verifica(url, modello=None):
    from urllib.error import HTTPError

    with _lock:
        nome = servizio(url)
        residuo = ceil(_ripresa.get(nome, 0) - monotonic())
        specifico = residuo <= 0 and bool(modello)
        if specifico:
            residuo = ceil(_ripresa.get((nome, modello), 0) - monotonic())
    if residuo > 0:
        errore = HTTPError(url, 429, "Too Many Requests", {"Retry-After": str(residuo)}, None)
        errore.solo_modello = specifico
        raise errore
