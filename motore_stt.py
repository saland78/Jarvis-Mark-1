"""Parakeet multilingue su CPU, solo file locali. Un modello per processo."""

import os
import threading
from functools import lru_cache
from pathlib import Path

import numpy as np

import assensi_voce
import lessico_stt
import pause_vocali

_lock = threading.Lock()


def attivo():
    return bool(os.environ.get("JARVIS_STT_PARAKEET"))


@lru_cache(maxsize=1)
def _rete(cartella, guidato):
    import sherpa_onnx

    file = {k: str(cartella / (k + ".int8.onnx")) for k in ("encoder", "decoder", "joiner")}
    file["tokens"] = str(cartella / "tokens.txt")
    if not all(Path(f).is_file() for f in file.values()):
        raise FileNotFoundError("Modello Parakeet incompleto")
    return sherpa_onnx.OfflineRecognizer.from_transducer(
        **file,
        model_type="nemo_transducer",
        num_threads=min(4, os.cpu_count() or 1),
        provider="cpu",
        decoding_method="modified_beam_search" if guidato else "greedy_search",
        max_active_paths=2,
        hotwords_score=2.5,
    )


def precarica():
    """Caricamento una sola volta prima dei vocali. Nessun segnale dal microfono."""
    if not attivo():
        return
    try:
        cartella = Path(os.environ["JARVIS_STT_PARAKEET"]).expanduser()
        with _lock:
            voci = lessico_stt.vocabolario_vocale()
            guidato = bool(voci and lessico_stt.suggerimenti(voci, lessico_stt.token_disponibili(cartella / "tokens.txt")))
            _rete(cartella, guidato)
        import dettatura_locale
        dettatura_locale._modello()
    except (ImportError, OSError, RuntimeError, ValueError):
        print("Precaricamento voce non disponibile. Riprovo al primo vocale.", flush=True)


def riconosci(pcm):
    x = np.frombuffer(pcm, dtype="<i2").astype(np.float32)
    if not 4800 <= x.size <= 180 * 16000 or np.mean(x * x) < 130**2:
        raise ValueError("Durata o livello audio non sufficienti")
    cartella = Path(os.environ["JARVIS_STT_PARAKEET"]).expanduser()
    with _lock:
        voci = lessico_stt.vocabolario_vocale()
        hot = (
            lessico_stt.suggerimenti(voci, lessico_stt.token_disponibili(cartella / "tokens.txt"))
            if voci
            else ""
        )
        rete = _rete(cartella, bool(hot))
        stream = rete.create_stream(hot or None)
        stream.accept_waveform(16000, x / 32768.0)
        rete.decode_stream(stream)
        testo = " ".join(stream.result.text.split())
    if not testo:
        raise ValueError("Nessuna parola")
    return testo


def _senza_silenzio_digitale(pcm):
    """Riduce solo bordi di almeno 100 ms a zero esatto, mai audio a basso volume."""
    x = np.frombuffer(pcm, dtype="<i2")
    if len(x) < 1600:
        return pcm
    inizio, fine = 0, len(x)
    if not x[:1600].any():
        inizio = int(np.argmax(x != 0))
    if not x[-1600:].any():
        # Mantieni 30 ms dopo l'ultimo campione per la consonante finale.
        fine -= max(0, int(np.argmax(x[::-1] != 0)) - 480)
    return pcm[2*inizio:2*fine]


def trascrivi(pcm, riserva):
    pause_vocali.verifica_pcm(pcm)
    pcm = _senza_silenzio_digitale(pcm)
    # Sotto il vecchio limite di 300 ms recuperiamo solo uno stop o un rifiuto.
    corto = len(pcm) < 9600
    campione = pcm.ljust(16000, b"\0") if corto else pcm
    doppia = False
    if attivo():
        try:
            testo = riconosci(campione)
            doppia = True
        except (ImportError, OSError, RuntimeError, ValueError) as e:
            print("Parakeet non disponibile, uso Vosk locale", type(e).__name__, flush=True)
            testo = riserva(campione)
    else:
        testo = riserva(campione)
    if corto and pause_vocali.assenso_breve(testo):
        raise pause_vocali.AssensoIncerto
    if not testo.strip() or (corto and testo.casefold().strip(" .!?") not in {"no", "stop", "basta"}):
        raise pause_vocali.Pausa
    return assensi_voce.verifica(testo, pcm, riserva, doppia=doppia)
