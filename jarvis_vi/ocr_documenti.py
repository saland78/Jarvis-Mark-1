"""Estrazione di testo da foto e prime otto pagine PDF usando Apple Vision."""
from collections import OrderedDict
from functools import lru_cache
import hashlib
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from threading import Lock
from time import monotonic


_lock = Lock()
_FORMATI = frozenset({".pdf", ".jpg", ".jpeg", ".png", ".heic"})
_LIMITE = 8 * 1024 * 1024
_CACHE_INTEGRALE_MAX = 8
_CACHE_INTEGRALE_TTL = 120
_cache_integrale = OrderedDict()
_cache_integrale_lock = Lock()


def _formato(raw: bytes, estensione: str) -> str:
    estensione = "." + estensione.casefold().lstrip(".")
    if estensione not in _FORMATI or not 0 < len(raw) <= _LIMITE:
        raise ValueError("Formato o dimensione inadatti alla lettura OCR")
    return estensione


@lru_cache(maxsize=1)
def _strumento():
    """Compila una volta per processo in una directory privata e temporanea."""
    cartella = TemporaryDirectory(prefix="jarvis-ocr-")
    sorgente = Path(__file__).with_name("OcrDocumenti.swift")
    binario = Path(cartella.name) / "ocr"
    try:
        subprocess.run(
            ["/usr/bin/swiftc", str(sorgente), "-o", str(binario)],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=16,
        )
    except (OSError, subprocess.SubprocessError) as errore:
        cartella.cleanup()
        raise ValueError("Vision non disponibile sul Mac") from errore
    return cartella, binario


def _elabora(raw: bytes, estensione: str, opzioni=()) -> str:
    estensione = _formato(raw, estensione)
    with _lock:
        _, binario = _strumento()
    try:
        risultato = subprocess.run(
            [str(binario), estensione, *opzioni], input=raw, check=True,
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=100 if estensione==".pdf" else 24,
        )
    except (OSError, subprocess.SubprocessError) as errore:
        raise ValueError("Impossibile leggere il documento con Vision") from errore
    return risultato.stdout.decode("utf-8").strip()


def estrai(raw: bytes, estensione: str) -> str:
    """Legge in locale fino a 8 MiB e restituisce testo, anche vuoto."""
    return _elabora(raw, estensione)


def visivo(raw: bytes, estensione: str) -> str:
    """Restituisce una categoria italiana generica o una stringa vuota."""
    if estensione.casefold().lstrip(".") == "pdf":
        return ""
    return _elabora(raw, estensione, ("--visivo",))


def integrale(raw: bytes, estensione: str) -> str:
    """OCR locale. Rifiuta il documento se una pagina supera i limiti o è illeggibile."""
    estensione = _formato(raw, estensione)
    # La cache non riapre file. Il chiamante ha già letto e verificato tutti
    # i byte, e un solo byte cambiato forza una nuova lettura Vision.
    chiave = (estensione, hashlib.sha256(raw).digest())
    with _cache_integrale_lock:
        ora = monotonic()
        for scaduta, (scadenza, _) in list(_cache_integrale.items()):
            if scadenza <= ora:
                del _cache_integrale[scaduta]
        if chiave in _cache_integrale:
            _cache_integrale.move_to_end(chiave)
            return _cache_integrale[chiave][1]

    testo = _elabora(raw, estensione, ("--integrale",))
    if not testo:
        raise ValueError("Non ho trovato testo leggibile")
    with _cache_integrale_lock:
        _cache_integrale[chiave] = (monotonic() + _CACHE_INTEGRALE_TTL, testo)
        _cache_integrale.move_to_end(chiave)
        while len(_cache_integrale) > _CACHE_INTEGRALE_MAX:
            _cache_integrale.popitem(last=False)
    return testo
