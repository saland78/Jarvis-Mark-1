"""Verifica italiana di una risposta isolata, senza accesso al contesto o ai permessi."""
import io
import os
import shutil
from pathlib import Path
import re
import subprocess
import wave

import numpy as np

from pause_vocali import AssensoIncerto, Pausa, assenso_breve


_MODELLO = Path(__file__).parent / ".venv" / "ggml-tiny.bin"


def _campione(pcm):
    """Elimina solo il silenzio esterno delle registrazioni lunghe, mai parole interne."""
    if len(pcm) <= 32000:
        return pcm
    x = np.frombuffer(pcm, dtype="<i2")
    attivi = np.flatnonzero((x > 130) | (x < -130))
    if not attivi.size:
        raise Pausa
    return pcm[2*max(0, int(attivi[0])-800):2*(int(attivi[-1])+801)]


def _riscontro(pcm):
    """Terza lettura solo nei casi ambigui. Nessun suggerimento di parole o file audio."""
    if not _MODELLO.is_file() or len(pcm) > 3*32000:
        return None
    cli = shutil.which("whisper-cli")
    if not cli:
        cli = next((p for p in ("/usr/local/bin/whisper-cli", "/opt/homebrew/bin/whisper-cli")
                    if Path(p).is_file() and os.access(p, os.X_OK)), None)
    if not cli:
        return None
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setparams((1, 2, 16000, 0, "NONE", "NONE"))
        w.writeframes(bytes(4800) + pcm + bytes(8000))
    try:
        r = subprocess.run(
            [cli, "-m", str(_MODELLO), "-ng", "-l", "it", "-np", "-nt", "-t", "4",
             "-otxt", "-of", "-", "-f", "-"],
            input=buf.getvalue(), capture_output=True, timeout=5, check=True,
        )
        testo = r.stdout.decode("utf-8").strip()
    except (OSError, UnicodeError, subprocess.SubprocessError):
        return None
    if re.fullmatch(r"ci[.!]?", testo, re.I):
        return "ci"
    if not re.fullmatch(r"(?:s[iì]|ok(?:ay)?)[.!]?", testo, re.I):
        return None
    return assenso_breve(testo)


def verifica(testo, pcm, riserva, *, doppia):
    """Conserva i comandi completi. Una lettera isolata non equivale a un sì."""
    proposta = assenso_breve(testo)
    # Il decodificatore multilingue a volte cambia alfabeto su una sillaba.
    # Sono indizi per il riscontro, mai sostituzioni automatiche nel router.
    parola = testo.strip().casefold().removesuffix(".")
    lettera = parola in {"c", "s", "с"}  # ultima lettera cirillica U+0441
    # Una singola sillaba resa come nome inglese di lettera può recuperare
    # soltanto «ci» se entrambi i modelli italiani lo riconoscono.
    possibile_ci = lettera or bool(re.fullmatch(r"[a-z]{1,2}ee", parola))
    altra_lingua = {"окей": "ok", "sí": "sì"}.get(parola)
    if not proposta and not possibile_ci and not altra_lingua:
        return testo
    if not doppia:
        if proposta or altra_lingua:
            raise AssensoIncerto
        return testo
    breve = _campione(pcm)
    try:
        seconda = riserva(breve).strip()
    except (OSError, RuntimeError, ValueError) as errore:
        if proposta or altra_lingua:
            raise AssensoIncerto from errore
        return testo
    alternativa = assenso_breve(seconda)
    if altra_lingua:
        if alternativa == altra_lingua and "?" not in seconda and _riscontro(breve) == altra_lingua:
            return "Okay." if altra_lingua == "ok" else "Sì."
        raise AssensoIncerto
    if possibile_ci:
        if seconda.casefold() in {"ci", "c"} and _riscontro(breve) == "ci":
            return "Ci."
        if lettera and alternativa == "sì" and "?" not in seconda and _riscontro(breve) == "sì":
            return "Sì."
        return testo
    if "?" not in testo and "?" not in seconda:
        if alternativa == proposta:
            return "Sì." if proposta == "sì" else testo
        if not seconda and proposta == "ok" and _riscontro(breve) == "ok":
            return testo
    raise AssensoIncerto
