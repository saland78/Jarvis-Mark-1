"""Filtro locale per registrazioni. Non si applica al testo scritto dall'utente."""
import re

import numpy as np

from numeri_parlati import numero


class Pausa(Exception):
    """Audio valido senza un turno di dialogo. Non richiede una seconda lettura."""


class AssensoIncerto(Pausa):
    """Nessun comando. Lascia aperta la domanda e chiedi un riscontro scritto."""
    avviso = "Signore, non ho capito con certezza. Me lo scriva per confermare."


def verifica_pcm(pcm):
    """PCM mono a 16 kHz. Scarta solo segnali senza indizi di parlato."""
    campioni = np.frombuffer(pcm, dtype="<i2")
    if not campioni.size:
        return  # il chiamante distingue un contenitore illeggibile dal silenzio
    # Finestre di 40 ms. Non usare l'energia media di tutto il messaggio:
    # le pause lunghe non devono far sparire un «no» breve.
    n = 640
    x = np.pad(campioni, (0, -campioni.size % n)).reshape(-1, n).astype(np.float32)
    energia = np.mean(x*x, axis=1)
    attivi = x[energia >= 130**2]
    if len(attivi) < 2:
        raise Pausa
    # Basta una finestra con struttura vocale per conservare tutto l'audio.
    # Spettro quasi piatto (fruscio) o energia raccolta su un tono puro.
    finestra = np.hanning(n)
    for i in range(0, len(attivi), 32):
        blocco = attivi[i:i+32]
        spettro = np.abs(np.fft.rfft(blocco * finestra, axis=1))**2
        piatto = np.exp(np.log(spettro + 1).mean(axis=1)) / (spettro.mean(axis=1) + 1)
        picco = spettro.argmax(axis=1)
        banda = np.abs(np.arange(spettro.shape[1]) - picco[:, None]) <= 2
        tono = (picco > 0) & ((spettro*banda).sum(axis=1) > .99*spettro.sum(axis=1))
        if np.any((piatto < .40) & ~tono):
            return
    raise Pausa


# Le interiezioni ambigue («eh», «ah») contano come pause solo se isolate.
_SUONO = re.compile(
    r"(?:^|(?<=,))\s*m(?=,)|\bmm+-h+mm*\b|"
    r"(?<![\w/@.'’«“\"-])(?:m{2,}h*m*|m+h+m*|h+m+h*|[eu]+h*m+h*|uh+)"
    r"(?![\w/@'’»”\"-]|\.\w)|[\[(](?:rumore(?: di fondo)?|musica|sospiro|silenzio|noise)[\])]", re.I)
_SOLO = re.compile(r"(?:[eau]+h+|h+a+|[ea]{3,}|m)", re.I)
_LETTERALE = re.compile(
    r'["«“]|(?:^|\s)[~/]\S*|\b(?:con\s*testo|testo|appunta|annota|prendi nota|'
    r'aggiungi|sostituisci|modifica|aggiorna|scrivi|detta|trascrivi|ho deciso|'
    r'decisione|prossimo passo|crea|ricordami|chiama(?:to|ta)|si scrive|parola|letteralmente)\b', re.I)
_RISCHIO = re.compile(
    r"\b(?:conferm\w*|codice|autorizz\w*|approv\w*|proced\w*|esegu\w*|invia\w*|"
    r"mand\w*|spedisci\w*|salv\w*|paga\w*|elimina\w*|cancella\w*|s[iì]|ok|va bene|fallo|vai)\b", re.I)


def filtra(testo):
    """Restituisce (frase, modificata). Non promuove un dubbio a conferma."""
    limite = _LETTERALE.search(testo)
    fine = limite.start() if limite else len(testo)
    inizio, coda = testo[:fine], testo[fine:]
    # «mm» all'interno di una frase può essere un'unità di misura.
    resto = _SUONO.sub(" ", inizio)
    if not coda and all(_SOLO.fullmatch(p) for p in re.findall(r"\w+", resto)):
        raise Pausa
    if resto == inizio:
        return testo, False
    if _RISCHIO.search(inizio) and not re.search(r"\bnon\b", inizio, re.I):
        return testo, True
    parti = []
    pos = 0
    for m in _SUONO.finditer(inizio):
        if m[0].lower() == "mm":
            prima = re.search(r"(\w+)\s*$", inizio[:m.start()])
            if prima and (prima[1].casefold() in {"in", "quanti", "pochi", "molti", "alcuni", "mezzo"}
                          or numero(prima[1]) is not None):
                continue
        parti.append(inizio[pos:m.start()].rstrip(" ,…"))
        pos = m.end()
        while pos < len(inizio) and inizio[pos] in " \t.,…:;!?":
            pos += 1
    parti.append(inizio[pos:] + coda)
    frase = " ".join(p for p in parti if p).strip()
    if frase and not coda and testo.rstrip().endswith(("?", "!")) and not frase.endswith(("?", "!")):
        frase += testo.rstrip()[-1]
    return frase, frase != testo


def in_sospeso(testo):
    """Indizio locale per il solo ascolto continuo, senza invocare il router."""
    pulito = testo.rstrip(" .,;:!?…")
    fine = pulito.split()[-1] if pulito else ""
    return bool(_SUONO.fullmatch(fine) or re.search(
        r"\b(?:per|con|su|di|da|e|oppure|perché|che|vorrei|prepara|aggiungi|"
        r"un|una|il|lo|la|al|alla|del|della|nel|nella|sul|sulla)$", pulito, re.I))


def assenso_breve(testo):
    parole = " ".join(re.findall(r"\w+", testo.casefold()))
    if parole in {"ok", "okay", "o k"}:
        return "ok"
    if parole in {"si", "sì"}:
        return "sì"
    return parole if parole in {"confermo", "va bene", "procedi", "esegui"} else None
