"""Sintesi remota soltanto per messaggi non riservati prodotti da Jarvis."""
import hashlib
import io
import json
import re
import threading
import time
import wave
from collections import OrderedDict
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from configura_servizi import leggi
import voce_scelta

_PROVA = "Buongiorno, signore. Sono pronto."
_cache = OrderedDict()
_permessi = OrderedDict()
_lock = threading.Lock()
_stato = "Fish Audio da verificare"
_ritenta = 0


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def attiva():
    return bool(leggi("fish").get("chiave"))


def stato():
    return _stato if attiva() else voce_scelta.stato()


def _id(testo):
    return hashlib.sha256(testo.encode()).digest()


def abilita(risposta, extra, comando):
    # Il pannello e le richieste originali non vengono mai inoltrati.
    if not attiva() or len(risposta) > 480 or re.search(
            r"@|/|https?:|\d{6}|(?:chiave|codice|password|token|credenzial|segreto)\b", risposta, re.I):
        return
    sicura = extra.get("pannello") == "meteo" or comando in {
        "ciao", "buongiorno", "buonasera", "grazie", "ci sei", "prova la voce", "prova la nuova voce",
        "che ore sono", "che giorno è oggi", "mostrami i vocabolari", "stato sentinella"}
    if sicura or extra.get("voce_pubblica") is True or risposta in {
            "Ho salvato il file sul Mac.", "Ho creato la cartella.", "Ho annullato la scrittura."}:
        with _lock:
            _permessi[_id(risposta)] = time.monotonic() + 120
            if len(_permessi) > 50:
                _permessi.popitem(last=False)


def autorizzata(testo):
    return attiva() and (testo == _PROVA or _permessi.get(_id(testo), 0) > time.monotonic())


def genera(testo):
    """WAV mono a 24 kHz. Cache limitata in RAM. Mai credenziali nei log."""
    global _stato, _ritenta
    cfg = leggi("fish")
    if not cfg.get("chiave") or not testo or len(testo) > 650:
        return None
    try:
        pulito = voce_scelta.prepara_testo(testo)
        if not pulito or not voce_scelta._mantiene_dati(voce_scelta._prepara(testo), pulito):
            return None
    except (OSError, RuntimeError, ValueError, ImportError):
        return None
    impronta = _id(pulito + str(cfg.get("voce", "")) + cfg["chiave"])
    with _lock:
        if impronta in _cache:
            return _cache[impronta]
        if time.monotonic() < _ritenta:
            return None
    corpo = dict(text=pulito, format="wav", sample_rate=24000, latency="balanced")
    if cfg.get("voce"):
        corpo["reference_id"] = cfg["voce"]
    try:
        req = Request("https://api.fish.audio/v1/tts", json.dumps(corpo).encode(),
                      {"Authorization": "Bearer " + cfg["chiave"], "Content-Type": "application/json",
                       "model": "s3-pro-free"})
        with build_opener(NoRedirect()).open(req, timeout=7) as r:
            audio = r.read(5_000_001)
        with wave.open(io.BytesIO(audio)) as w:
            if (w.getframerate(), w.getnchannels(), w.getsampwidth()) != (24000, 1, 2):
                raise ValueError
            pcm = w.readframes(w.getnframes())
            if not 4800 < len(pcm) < 5_000_000 or not any(pcm):
                raise ValueError
        with _lock:
            _cache[impronta] = audio
            if len(_cache) > 20:
                _cache.popitem(last=False)
            _stato = "Fish Audio · riserva locale"
        return audio
    except (OSError, ValueError, EOFError, wave.Error) as err:
        _stato = "Voce locale · Fish " + (str(err.code) if isinstance(err, HTTPError) else "indisponibile")
        _ritenta = time.monotonic() + 45
        return None
