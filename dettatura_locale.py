"""Decodifica l’audio del browser e lo trascrive sul Mac senza tagliare il comando."""

import json
import shutil
import subprocess
from functools import lru_cache

import pause_vocali
from vosk import KaldiRecognizer, Model, SetLogLevel

import archivio_nome
import motore_stt
import lessico_comandi
from impostazioni import CARTELLA
import sveglia_jarvis


MODELLO = CARTELLA / "modelli" / "vosk-it"
LIMITE_AUDIO = 2 * 1024 * 1024
LIMITE_SECONDI = 60
FORMATI = {"audio/webm": "matroska", "audio/ogg": "ogg", "audio/mp4": "mov"}


class ErroreDettatura(ValueError):
    pass


@lru_cache(maxsize=1)
def _modello():
    SetLogLevel(-1)
    return Model(str(MODELLO))


def trascrivi(audio, tipo, *, dettagli=False):
    convertitore = shutil.which("ffmpeg")
    if not convertitore or not MODELLO.is_dir():
        raise ErroreDettatura("Il riconoscimento locale richiede ffmpeg e il modello italiano Vosk.")
    formato = FORMATI.get(tipo)
    if not formato:
        raise ErroreDettatura("Il formato audio del navigatore non è supportato.")
    try:
        pcm = subprocess.run(
            [convertitore, "-nostdin", "-loglevel", "error", "-protocol_whitelist", "pipe",
             "-f", formato, "-i", "pipe:0", "-map", "0:a:0", "-t", str(LIMITE_SECONDI + 1),
             "-ac", "1", "-ar", "16000", "-f", "s16le", "pipe:1"],
            input=audio, capture_output=True, timeout=12, check=True,
        ).stdout
    except (OSError, subprocess.SubprocessError) as errore:
        raise ErroreDettatura("La registrazione non è leggibile. Riprova.") from errore
    if len(pcm) > LIMITE_SECONDI * 32000:
        raise ErroreDettatura("Il vocale supera un minuto. Nessun comando eseguito. Lo divida in due parti.")
    if not pcm:
        raise ErroreDettatura("La registrazione non contiene audio.")
    try:
        testo = motore_stt.trascrivi(pcm, _riconosci)
        if sveglia_jarvis.possibile(testo):
            mirato = _riconosci(pcm, sveglia_jarvis.GRAMMATICA)
            testo = sveglia_jarvis.conferma(testo, mirato)
        elif archivio_nome.dubbio_accesso(testo):
            testo = archivio_nome.intesa_alternativa(_alternative(pcm)) or testo
    except (OSError, ValueError, RuntimeError) as errore:
        raise ErroreDettatura("Il riconoscimento locale non risponde. Riprova.") from errore
    if not testo:
        raise ErroreDettatura("Non ho riconosciuto parole. Riprova più vicino al microfono.")
    if dettagli:
        concorde = False
        if testo.startswith("salva "):
            try:
                concorde = lessico_comandi.salvataggio_concorde(testo, _alternative(pcm))
            except (OSError, ValueError, RuntimeError):
                pass  # Si lascia il controllo all’anteprima.
        return testo, concorde
    return testo


def _riconosci(pcm, grammatica=None):
    riconoscitore = (
        KaldiRecognizer(_modello(), 16000, json.dumps(grammatica))
        if grammatica else KaldiRecognizer(_modello(), 16000)
    )
    frasi = []
    for inizio in range(0, len(pcm), 8000):
        if riconoscitore.AcceptWaveform(pcm[inizio:inizio + 8000]):
            frasi.append(json.loads(riconoscitore.Result())["text"])
    frasi.append(json.loads(riconoscitore.FinalResult())["text"])
    return " ".join(f for f in frasi if f).strip()


def _alternative(pcm):
    riconoscitore = KaldiRecognizer(_modello(), 16000)
    riconoscitore.SetMaxAlternatives(3)
    risultato = riconoscitore.Result if riconoscitore.AcceptWaveform(pcm) else riconoscitore.FinalResult
    varianti = json.loads(risultato()).get("alternatives", [])
    return [voce["text"] for voce in varianti if voce.get("text")]
