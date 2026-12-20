"""Riconoscimento della voce in frame PCM locali a 16 kHz."""

import dettatura_locale
import motore_stt

FRAME = 640  # 20 ms, PCM mono 16 bit
LIMITE_VAD = FRAME * 12
LIMITE_DETTATURA = 32000 * dettatura_locale.LIMITE_SECONDI


def rileva(pcm):
    import webrtcvad

    if len(pcm) % FRAME or not FRAME * 3 <= len(pcm) <= LIMITE_VAD:
        raise ValueError("Il campione di voce non ha il formato atteso.")
    vad = webrtcvad.Vad(2)
    consecutivi = 0
    for inizio in range(0, len(pcm), FRAME):
        frame = pcm[inizio:inizio + FRAME]
        consecutivi = consecutivi + 1 if vad.is_speech(frame, 16000) else 0
        if consecutivi >= 3:
            return True
    return False


def trascrivi(pcm):
    if len(pcm) % FRAME or not FRAME * 10 <= len(pcm) <= LIMITE_DETTATURA:
        raise ValueError("Il comando vocale è troppo breve o troppo lungo.")
    testo = motore_stt.trascrivi(pcm, dettatura_locale._riconosci)
    if not testo:
        raise ValueError("Non ho riconosciuto il comando.")
    return testo
