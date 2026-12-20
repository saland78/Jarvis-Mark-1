"""Voce locale di Jarvis: Kokoro, Nicola in italiano.

Nessuna quota e nessuna rete: il modello gira sul computer.
Restituisce audio PCM a 16 bit, 24 kHz, mono, lo stesso formato della voce Gemini.
"""
import hashlib
import os
import re
import time
from collections import OrderedDict
import sys
import threading
from concurrent.futures import ThreadPoolExecutor, wait
from pathlib import Path

import numpy as np

CARTELLA = Path(__file__).resolve().parent / "modelli"
MODELLO = str(CARTELLA / "kokoro-v1.0.onnx")
VOCI_FILE = str(CARTELLA / "voices-v1.0.bin")

MISCELA = [("im_nicola", 1.0)]
VELOCITA = 1.0          # 1.0 normale, 1.2 più svelta, 0.9 più calma
FREQUENZA = 24000

_kokoro = None
_stile = None
_blocco = threading.Lock()
# Tutta la sintesi gira in un solo thread sempre acceso: phonemizer tiene il suo motore
# espeak per thread, e il server apre un thread nuovo a ogni richiesta. Senza questo
# ogni frase ricostruiva il motore da zero (circa 1,5 s in più, misurato il 10/12/2026).
_esecutore = ThreadPoolExecutor(max_workers=1, thread_name_prefix="kokoro")


# Accesso soltanto dal singolo esecutore di sintesi, dopo il filtro di lingua.
# Al massimo 32 frammenti e 8 MiB complessivi. Nessun testo o file audio su disco.
_AUDIO = OrderedDict()
_IDENTITA = (None, None)
_DURATA_RAM = 180
_LIMITE_PEZZO = 2 * 1024**2
_LIMITE_RAM = 8 * 1024**2
_FORMULE = (
    "Nessun invio.", "Signore, bozza pronta.", "Signore, ho preparato la bozza.",
    "Signore, ecco una versione più breve.", "Signore, ecco cosa ho trovato.",
    "Signore, ecco la mia proposta.",
)


def _priorita_voce():
    if sys.platform == "darwin":
        try:
            import ctypes
            ctypes.CDLL(None).pthread_set_qos_class_self_np(0x19, 0)  # USER_INITIATED
        except (AttributeError, OSError):
            pass


# Solo inferenza numerica. eSpeak e cache restano sul singolo coordinatore.
_inferenza = ThreadPoolExecutor(max_workers=3, thread_name_prefix="kokoro-onnx",
                                initializer=_priorita_voce)


def _motore():
    from kokoro_onnx import Kokoro
    if sys.platform == "darwin":
        _priorita_voce()
        try:
            from kokoro_onnx.session import resolve_providers
            import onnxruntime as rt
            if resolve_providers() == ["CPUExecutionProvider"] and hasattr(Kokoro, "from_session"):
                opzioni = rt.SessionOptions()
                # Pool fisico predefinito. Evita attese attive fra gli operatori.
                opzioni.add_session_config_entry("session.intra_op.allow_spinning", "0")
                sessione = rt.InferenceSession(MODELLO, sess_options=opzioni, providers=["CPUExecutionProvider"])
                return Kokoro.from_session(sessione, VOCI_FILE)
        except (ImportError, AttributeError, RuntimeError, ValueError):
            pass
    return Kokoro(MODELLO, VOCI_FILE)


def _carica():
    global _kokoro, _stile
    if not (Path(MODELLO).exists() and Path(VOCI_FILE).exists()):
        raise RuntimeError("modello Kokoro non scaricato in modelli/ (vedi README): uso la voce di riserva")
    with _blocco:
        if _kokoro is None:
            k = _motore()
            stile = None
            for voce, peso in MISCELA:
                v = k.get_voice_style(voce) * peso
                stile = v if stile is None else stile + v
            _kokoro, _stile = k, stile
    return _kokoro, _stile


def precarica():
    """Carica il modello e il motore dei fonemi in anticipo, così la prima frase non aspetta."""
    try:
        pcm_locale("Pronto.")
        # Un pezzo per volta: una richiesta interattiva può passare fra due frasi.
        for formula in _FORMULE:
            pcm_locale(formula)
    except Exception as e:
        print("Voce locale:", e, flush=True)


def pcm_locale(testo):
    """Genera l'audio di un testo e lo restituisce come bytes PCM 16 bit."""
    testo = (testo or "").strip()
    if not testo:
        return b""
    return _esecutore.submit(_sintetizza, testo).result()


_anticipo = None


def anticipa_pubblico(testo, valido_fino):
    """Una previsione già filtrata per volta. Nessuna pubblicazione o I/O di rete."""
    global _anticipo
    if not testo or len(testo) > 540:
        return
    token = _anticipo = object()
    frasi = iter(_frasi(testo))
    scadenza = min(valido_fino, time.monotonic() + 30)

    def passo():
        if token is not _anticipo or time.monotonic() >= scadenza:
            return
        frase = next(frasi, None)
        if not frase or len(frase) > 240:
            return
        _pezzo(*_carica(), frase, pubblico_fino=valido_fino)
        # Non accodare il resto davanti a una richiesta interattiva.
        if token is _anticipo:
            _esecutore.submit(passo)

    _esecutore.submit(passo)


def _orario(ore, minuti):
    ora = "una" if ore == 1 else str(ore)
    if minuti == 0:
        return ora + " in punto"
    if minuti in (15, 30):
        return ora + (" e un quarto" if minuti == 15 else " e mezza")
    return f"{ora} e {minuti}"


def _euro(m):
    euro, cent = int(m[1].replace(".", "")), int(m[2] or 0)
    parte = "un euro" if euro == 1 else f"{euro} euro"
    if not cent:
        return parte
    resto = "un centesimo" if cent == 1 else f"{cent} centesimi"
    return parte + " e " + resto if euro else resto


def _dizione(testo):
    # La formula nominale viene scandita male. Solo la frase autonoma cambia.
    if testo == "Nessun invio.":
        return "Non ho inviato nulla."
    # Solo dopo il filtro italiano. Lascia intatti codici, rapporti e secondi.
    testo = re.sub(r"(?i)(\b(?:(?:alle|dalle|le|ore)\s+|(?:all|dall|l)['’]))"
                   r"([01]?\d|2[0-3]):([0-5]\d)(?![\d:])",
                   lambda m: m[1]+_orario(int(m[2]), int(m[3])), testo)
    return re.sub(r"(?i)(?<![\w.,])((?:[1-9]\d{0,2}(?:\.\d{3})+|[1-9]\d{0,6}|0))"
                  r"(?:,(\d{2}))?\s*(?:€|euro\b)", _euro, testo)


def _frasi(testo):
    # I punti di titoli e abbreviazioni non sono fine frase.
    for frase in re.split(r"(?<!\bDott\.)(?<!\bSig\.)(?<!\bSig\.ra\.)(?<!\bIng\.)(?<!\bDr\.)"
                          r"(?<=[.!?…])\s+|\n+", testo.strip(), flags=re.I):
        if frase.strip():
            yield frase.strip()


def _tono(frase):
    """Velocità del modello, profilo melodico e pausa aggiuntiva in ms."""
    if re.search(r"\b(?:mi dispiace|capisco|temo|purtroppo|mi spiace)\b", frase, re.I):
        return .95, "calmo", 95
    if re.search(r"\b(?:attenzione|urgente|scade oggi)\b", frase, re.I):
        return .98, "avviso", 85
    if frase.endswith("?"):
        return 1.01, "domanda", 85
    if frase.endswith("!") or re.search(r"\b(?:ottimo|volentieri|perfetto|buongiorno|buone notizie)\b", frase, re.I):
        return 1.04, "cordiale", 55
    return (1.01 if re.search(r"\d", frase) else 1.035), "normale", 45


def _intonazione(x, tono):
    """Piccole variazioni continue di ritmo e intensità senza cambiare modello."""
    if len(x) < FREQUENZA // 5:
        return x
    # Il riferimento è la parte parlata, esclusi i silenzi naturali di Kokoro.
    sonoro = np.flatnonzero(np.abs(x) > .012)
    if not len(sonoro):
        return x
    a, b = int(sonoro[0]), int(sonoro[-1])
    if b-a < FREQUENZA // 6:
        return x
    profilo, volume = {
        "domanda":  ([1.01, 1.025, .99, 1.015, 1.073], [1, 1.025, 1, 1.05, 1]),
        "cordiale": ([1.01, 1.05, 1.015, 1, .982], [1, 1.065, 1.02, 1, .97]),
        "calmo":    ([.988, 1, .986, .97, .963], [.95, .98, .97, .94, .9]),
        "avviso":   ([1.01, 1.025, 1, .995, .977], [1.035, 1.07, 1, 1, 1]),
        "normale":  ([1, 1.026, 1.004, .99, .966], [1, 1.035, 1, 1, .97]),
    }[tono]
    punti = a + np.array([0, .18, .60, .82, 1]) * (b-a)
    indici = np.arange(len(x))
    # Mappa temporale monotona, include sempre l'ultimo fonema.
    tempo = np.cumsum(1 / np.interp(indici, punti, profilo))
    tempo -= tempo[0]
    y = np.interp(np.arange(tempo[-1]+.5), tempo, x*np.interp(indici, punti, volume))
    # Raccordo sui soli bordi per evitare scatti fra una frase e l'altra.
    rampa = np.linspace(0, 1, FREQUENZA // 250)
    y[:len(rampa)] *= rampa
    y[-len(rampa):] *= rampa[::-1]
    return y / max(1., np.abs(y).max()/.97)


def _sintetizza(testo):
    k, stile = _carica()
    return b"".join(_pezzo(k, stile, frase) for frase in _frasi(testo))


def _cerca(k, stile, frase, pubblico_fino=0):
    velocita, tono, pausa = _tono(frase)
    global _IDENTITA
    if _IDENTITA[0] is not k or _IDENTITA[1] is not stile:
        _AUDIO.clear()
        _IDENTITA = (k, stile)
    chiave = (VELOCITA, velocita, tono, pausa,
              hashlib.sha256(frase.encode()).digest())
    ora = time.monotonic()
    for codice, (scadenza, _) in list(_AUDIO.items()):
        if scadenza <= ora:
            del _AUDIO[codice]
    if chiave in _AUDIO:
        _AUDIO.move_to_end(chiave)
        # Una nuova previsione identica rinnova solo le frasi pubbliche
        # già verificate, anche se la vecchia registrazione sta scadendo.
        termine, pcm = _AUDIO[chiave]
        if pubblico_fino > termine:
            _AUDIO[chiave] = (pubblico_fino, pcm)
        return chiave, pcm
    return chiave, None


def _genera(k, stile, frase, fonemi=None):
    velocita, tono, pausa = _tono(frase)
    opzioni = dict(voice=stile, speed=VELOCITA*velocita, lang="it")
    if fonemi is None:
        with _blocco:
            campioni, _ = k.create(_dizione(frase), **opzioni)
    else:
        campioni, _ = k.create(fonemi, is_phonemes=True, **opzioni)
    if not len(campioni) or not np.isfinite(campioni).all():
        raise ValueError('Sintesi incompleta')
    campioni = _intonazione(campioni, tono)
    pcm = (np.clip(campioni, -1.0, 1.0) * 32767).astype("<i2").tobytes()
    if len(campioni) >= FREQUENZA // 5:
        pcm += bytes(2 * FREQUENZA * pausa // 1000)
    return pcm


def _registra(chiave, frase, pcm, pubblico_fino=0):
    if 2 * (FREQUENZA // 5) <= len(pcm) <= _LIMITE_PEZZO:
        scadenza = float("inf") if frase in _FORMULE else time.monotonic() + _DURATA_RAM
        _AUDIO[chiave] = (max(scadenza, pubblico_fino), pcm)
        while len(_AUDIO) > 32 or sum(len(buf) for _, buf in _AUDIO.values()) > _LIMITE_RAM:
            _AUDIO.popitem(last=False)


def _pezzo(k, stile, frase, *, pubblico_fino=0):
    chiave, pcm = _cerca(k, stile, frase, pubblico_fino)
    if pcm is None:
        pcm = _genera(k, stile, frase)
        _registra(chiave, frase, pcm, pubblico_fino)
    return pcm


def _gruppo(k, stile, frasi):
    # Nessun dato di un altro turno entra in questo gruppo. Le frasi ripetute
    # vengono calcolate una volta e lette in tutte le posizioni originali.
    risultati = {f: _cerca(k, stile, f) for f in dict.fromkeys(frasi)}
    nuove = [f for f, (_, audio) in risultati.items() if audio is None]
    if len(nuove) < 2:
        return b"".join(_pezzo(k, stile, f) for f in frasi)
    lavori = {}
    try:
        # L'ordine della fonemizzazione rimane quello del testo.
        fonemi = {f: k.tokenizer.phonemize(_dizione(f), "it") for f in nuove}
        for f in sorted(nuove, key=lambda x: -len(fonemi[x])):
            lavori[f] = _inferenza.submit(_genera, k, stile, f, fonemi[f])
        pronti = {f: lavori[f].result() for f in nuove}
        if not all(pronti.values()):
            raise ValueError("Sintesi incompleta")
    except Exception:
        # Mai consegnare audio parziale. Ripristina la via sequenziale locale.
        for lavoro in lavori.values():
            lavoro.cancel()
        wait(lavori.values())
        return b"".join(_pezzo(k, stile, f) for f in frasi)
    for f, pcm in pronti.items():
        _registra(risultati[f][0], f, pcm)
    return b"".join(pronti[f] if f in pronti else risultati[f][1] for f in frasi)


def _messaggio(testo, lettura=False):
    k, stile = _carica()
    if (len(testo) < 95 or (os.cpu_count() or 1) < 8 or not hasattr(k, "tokenizer")
            or getattr(k, "sess", None) is None or k.sess.get_providers() != ["CPUExecutionProvider"]):
        return _sintetizza(testo)
    # Limiti di memoria per le risposte lunghe. Non spezzare mai una frase.
    # La lettura numerata è già suddivisa a monte. Lascia lavorare insieme
    # periodi lunghi e brevi, con lo stesso limite di tre inferenze simultanee.
    massimo, singola = (850, 360) if lettura else (520, 220)
    pezzi, gruppo, lunghezza = [], [], 0
    for frase in _frasi(testo):
        if gruppo and (lunghezza + len(frase) > massimo or len(gruppo) >= (9 if lettura else 6) or len(frase) > singola):
            pezzi.append(_gruppo(k, stile, gruppo))
            gruppo, lunghezza = [], 0
        if len(frase) > singola:
            pezzi.append(_pezzo(k, stile, frase))
        else:
            gruppo.append(frase)
            lunghezza += len(frase)
    if gruppo:
        pezzi.append(_gruppo(k, stile, gruppo))
    return b"".join(pezzi)


def pcm_whatsapp(testo, *, lettura=False):
    """Una risposta completa alla volta, dopo il filtro di lingua e riservatezza."""
    try:
        return _esecutore.submit(_messaggio, testo, lettura).result()
    except Exception as errore:
        # Anche gli errori nativi di ONNX passano dal ripiego su testo integrale,
        # prima della verifica del permesso e senza tentare alcun invio parziale.
        raise RuntimeError("Sintesi WhatsApp non disponibile") from errore


def pezzi_locali(testo):
    """Invia subito ogni frase, con lo stesso ritmo del vocale completo."""
    for frase in _frasi(testo or ""):
        audio = pcm_locale(frase)
        if audio:
            yield audio



if __name__ == "__main__":
    import subprocess
    import wave

    Path("prova_voci").mkdir(exist_ok=True)
    pcm = pcm_locale("Buonasera, signore. Sistemi operativi e voce locale attiva.")
    with wave.open("prova_voci/voce_locale.wav", "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(FREQUENZA)
        w.writeframes(pcm)
    if sys.platform == "darwin":
        subprocess.run(["afplay", "prova_voci/voce_locale.wav"])
    elif sys.platform == "win32":
        import winsound
        winsound.PlaySound("prova_voci/voce_locale.wav", winsound.SND_FILENAME)
    else:
        subprocess.run(["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet", "prova_voci/voce_locale.wav"])
