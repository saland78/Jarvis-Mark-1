"""Suggeritore locale, senza strumenti. Un'etichetta non autorizza alcuna azione."""

import http.client
import json
import math
import os
from pathlib import Path
import socket
import stat
from threading import Lock


_CLASSI = {
    "draft": ("draft_mail", "prepara un messaggio di posta"),
    "read": ("read_mail", "ci sono novità nella posta in arrivo"),
    "send": ("send_mail", "spedisci il messaggio già pronto"),
    "summary": ("briefing", "mi fai il punto della giornata"),
    "list": ("list_drafts", "quali bozze abbiamo in sospeso"),
    "edit": ("update_draft", "cambia l'oggetto della mail"),
    "select": ("select_draft", "riprendi quella di prima"),
    "pause": ("pause", "ferma tutto aspetta ancora"),
    "style": ("style", "più breve e a voce"),
    "cancel": ("cancel_draft", "annulla la bozza"),
    "other": ("other", "che temperatura farà"),
}
_GRAMMATICA = "root ::= " + " | ".join(json.dumps(" " + k) for k in _CLASSI)
_GUIDA = (
    "Classify Italian speech by intent. Choose one answer. Examples:\n"
    + "".join(f"Input: {v[1]}\nIntent: {k}\n" for k,v in _CLASSI.items())
    + "Input: leggi la posta in arrivo\nIntent: read\n"
    + "Input: spediscila pure\nIntent: send\n"
    + "Input: scrivi una mail\nIntent: draft\n"
    + "Input: come stai\nIntent: other\n"
)
_NULLO = ("other", 0.0)
_OCCUPATO = Lock()


def _inferisci(percorso, prompt):
    # Il controllore in avvio_stt crea un socket Unix in una directory 0700.
    info = percorso.lstat()
    base = percorso.parent.lstat()
    if (not percorso.is_absolute() or not stat.S_ISSOCK(info.st_mode)
            or not stat.S_ISDIR(base.st_mode) or base.st_mode & 0o077
            or info.st_uid != os.getuid() or base.st_uid != os.getuid()):
        return _NULLO
    payload = dict(prompt=prompt, n_predict=1, grammar=_GRAMMATICA,
                   temperature=0, n_probs=3, cache_prompt=True, stream=False)
    with socket.socket(socket.AF_UNIX) as sock:
        sock.settimeout(4.0)
        sock.connect(str(percorso))
        conn = http.client.HTTPConnection("localhost")
        conn.sock = sock
        try:
            conn.request("POST", "/completion", json.dumps(payload),
                         {"Content-Type": "application/json"})
            with conn.getresponse() as risposta:
                if risposta.status != 200:
                    return _NULLO
                dati = json.loads(risposta.read(65536))
        finally:
            conn.close()

    token = dati["content"]
    p, = dati["completion_probabilities"]
    if token != p["token"] or token not in {" " + k for k in _CLASSI}:
        return _NULLO
    logprob = float(p["logprob"])
    if not math.isfinite(logprob) or logprob > 0:
        return _NULLO
    # Probabilità grezza del token, non una misura calibrata di affidabilità.
    return _CLASSI[token.strip()][0], math.exp(logprob)


def classifica(testo, contesto):
    """Fornisce un suggerimento al resolver, o si astiene se il modello non è disponibile."""
    percorso = os.environ.get("JARVIS_INTENTI_SOCKET")
    if not percorso or not isinstance(testo, str) or not testo.strip() or len(testo) > 400:
        return _NULLO
    if not _OCCUPATO.acquire(blocking=False):
        return _NULLO
    try:
        # Non serializzare mai oggetti, contenuti, bozze o cronologia dal contesto.
        stato = contesto if isinstance(contesto, dict) else {}
        aperte = max(0, min(999, int(stato.get("threads", 0))))
        attesa = "yes" if stato.get("pending") is True else "no"
        frase = " ".join(testo.replace("<|", " ").replace("|>", " ").split())
        prompt = (_GUIDA + f"Open drafts: {aperte}. Pending: {attesa}.\n"
                  + "Input: " + frase + "\nIntent:")
        return _inferisci(Path(percorso), prompt)
    except (OSError, ValueError, TypeError, KeyError, OverflowError, http.client.HTTPException):
        return _NULLO
    finally:
        _OCCUPATO.release()
