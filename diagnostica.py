"""Traccia locale del routing: cosa ho capito, quale strumento ho usato, quanto ho impiegato.

In memoria restano le ultime venti richieste. Su file (JSONL, permessi 600) solo con
JARVIS_DIAGNOSTICA=1. Non si registrano audio, codici di conferma, numeri lunghi né il
contenuto dei documenti; la trascrizione originale solo con JARVIS_DIAGNOSTICA_TESTO=1.
"""

import contextvars
import json
import os
import re
import threading
import time
from collections import deque
from contextlib import contextmanager
from pathlib import Path

_ULTIME = deque(maxlen=20)
_BLOCCO = threading.Lock()
_CORRENTE = contextvars.ContextVar("traccia_jarvis", default=None)
_CONFIG = {}
_TRASCRIZIONE = {"ms": None, "fino": 0.0}
_CODICE = re.compile(r"(conferm\w*\s+(?:la\s+)?(?:patch|codice|il\s+codice))\s+.*", re.I)
_NUMERI = re.compile(r"\d(?:[\d\s.,-]*\d)?")


def configura(env):
    _CONFIG.clear()
    _CONFIG.update({k: v for k, v in env.items() if k.startswith("JARVIS_DIAGNOSTICA")})


def maschera(testo):
    if re.search(r"\b(?:quando dico|ricordami|second brain|obsidian|archivio|vault|crea|aggiungi|aggiorna|modifica|scrivi|appunta|sostituisci|file|documento|nota|password|token|segreto|credenziali|chiave|e-?mail|client[ei]|fascicol[oi]|cartell[ae]|preventiv[oi]|fattur[ae]|progett[oi])\b|[/@]|\S+\.\w{1,8}\b", testo or "", re.I):
        return "[richiesta privata]"
    testo = _CODICE.sub(r"\1 [codice]", testo or "")
    return _NUMERI.sub(lambda m: "[numero]" if len(re.sub(r"\D", "", m.group())) >= 3 else m.group(), testo)[:300]


def trascrizione(ms):
    """La pagina trascrive con una richiesta separata: il tempo vale per il comando successivo."""
    _TRASCRIZIONE.update(ms=round(ms), fino=time.monotonic() + 30)


def inizia(testo):
    traccia = {
        "ora": time.strftime("%Y-%m-%d %H:%M:%S"),
        "normalizzato": maschera(testo.normalizzato),
        "correzioni": list(testo.correzioni),
        "intento": "conversazione", "strumento": None, "esito": None, "fallback": None,
        "tempi_ms": {}, "_inizio": time.perf_counter(),
    }
    if _CONFIG.get("JARVIS_DIAGNOSTICA_TESTO") == "1":
        traccia["originale"] = maschera(testo.originale)
    if _TRASCRIZIONE["ms"] is not None and time.monotonic() <= _TRASCRIZIONE["fino"]:
        traccia["tempi_ms"]["trascrizione"] = _TRASCRIZIONE["ms"]
        _TRASCRIZIONE.update(ms=None, fino=0.0)
    _CORRENTE.set(traccia)
    return traccia


def segna(**campi):
    traccia = _CORRENTE.get()
    if traccia is not None:
        for chiave, valore in campi.items():
            if valore is not None and (chiave not in ("intento", "strumento") or traccia.get(chiave) in (None, "conversazione")):
                traccia[chiave] = valore


@contextmanager
def cronometra(fase):
    inizio = time.perf_counter()
    try:
        yield
    finally:
        traccia = _CORRENTE.get()
        if traccia is not None:
            tempi = traccia["tempi_ms"]
            tempi[fase] = round(tempi.get(fase, 0) + (time.perf_counter() - inizio) * 1000)


def avvolgi(funzione, fase):
    def avvolta(*args, **kwargs):
        with cronometra(fase):
            return funzione(*args, **kwargs)
    avvolta.__wrapped__ = funzione
    return avvolta


def chiudi(esito):
    traccia = _CORRENTE.get()
    if traccia is None:
        return None
    _CORRENTE.set(None)
    traccia["tempi_ms"]["totale"] = round((time.perf_counter() - traccia.pop("_inizio")) * 1000)
    traccia["esito"] = traccia.get("esito_strumento") or esito
    with _BLOCCO:
        _ULTIME.append(traccia)
        if _CONFIG.get("JARVIS_DIAGNOSTICA") == "1":
            _scrivi(traccia)
    return traccia


def _scrivi(traccia):
    file = Path(_CONFIG.get("JARVIS_DIAGNOSTICA_FILE") or Path.home() / ".jarvis-mark-v" / "diagnostica.jsonl")
    try:
        file.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        fd = os.open(file, os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "a", encoding="utf-8") as f:
            dati = dict(traccia)
            if _CONFIG.get("JARVIS_DIAGNOSTICA_TESTO") != "1":
                dati.pop("normalizzato", None)
                dati.pop("originale", None)
            f.write(json.dumps(dati, ensure_ascii=False) + "\n")
    except OSError as errore:
        print("Diagnostica routing:", type(errore).__name__, flush=True)


def ultima():
    with _BLOCCO:
        return dict(_ULTIME[-1]) if _ULTIME else None


def descrivi(traccia):
    if traccia is None:
        return "Non ho ancora registrato comandi in questa sessione.", {"titolo": "Diagnostica", "voci": []}
    tempi = traccia["tempi_ms"]
    parti = [f"Ho capito «{traccia['normalizzato']}»", f"intento {traccia['intento']}"]
    if traccia.get("strumento"):
        parti.append(f"strumento {traccia['strumento']}")
    if traccia.get("fallback"):
        parti.append(f"ripiego: {traccia['fallback']}")
    parti.append(f"risposta in {tempi.get('totale', 0)} millisecondi")
    if "inferenza" in tempi:
        parti.append(f"di cui {tempi['inferenza']} di modello")
    if "trascrizione" in tempi:
        parti.append(f"più {tempi['trascrizione']} di trascrizione")
    voci = [{"nome": k, "valore": str(v)} for k, v in traccia.items() if k != "tempi_ms"]
    voci += [{"nome": "tempo " + k, "valore": f"{v} ms"} for k, v in tempi.items()]
    return ", ".join(parti) + ".", {"titolo": "Diagnostica dell'ultimo comando", "voci": voci}
