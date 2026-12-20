"""Trascrizione sul Mac dei messaggi più lunghi e dei comandi in inglese."""
import re
import subprocess
from pathlib import Path
import dettatura_locale as it
import motore_stt
import pause_vocali

MODELLO = Path(__file__).parent / ".venv/ggml-tiny.bin"


def _lettura_singola(testo):
    if pause_vocali.assenso_breve(testo):
        raise pause_vocali.AssensoIncerto
    return testo


def trascrivi(audio, tipo, lingua="auto", durata=180):
    if lingua not in ("auto","it","en") or tipo not in it.FORMATI:
        raise it.ErroreDettatura("Formato o lingua non supportata.")
    try:
        pcm = subprocess.run(["ffmpeg","-nostdin","-loglevel","error","-protocol_whitelist","pipe",
            "-f",it.FORMATI[tipo],"-i","pipe:0","-map","0:a:0","-t",str(durata+1),
            "-ac","1","-ar","16000","-f","s16le","pipe:1"],input=audio,capture_output=True,timeout=18,check=True).stdout
        if not 0 < len(pcm) <= durata * 32000:
            raise it.ErroreDettatura("Durata del vocale non supportata.")
        if lingua=="auto" and motore_stt.attivo():
            return motore_stt.trascrivi(pcm,it._riconosci)
        if len(pcm) < 9600:
            raise pause_vocali.Pausa
        pause_vocali.verifica_pcm(pcm)
        if lingua=="it":
            return _lettura_singola(it._riconosci(pcm))
        import io, wave, tempfile
        buf=io.BytesIO()
        with wave.open(buf,"wb") as w:
            w.setparams((1,2,16000,0,"NONE","NONE"))
            w.writeframes(pcm)
        with tempfile.NamedTemporaryFile(suffix=".wav") as wav:
            wav.write(buf.getvalue())
            wav.flush()
            r=subprocess.run(["whisper-cli","-m",str(MODELLO),"-l",lingua,"-np","-nt","-t","4","-f",wav.name],
                             capture_output=True,check=True,timeout=90)
        testo=" ".join(r.stdout.decode().split())
        if not testo or re.fullmatch(r"[\[(].*[\])]",testo):
            raise it.ErroreDettatura("Non ho riconosciuto parole.")
        return _lettura_singola(testo)
    except (OSError,subprocess.SubprocessError) as e:
        raise it.ErroreDettatura("Trascrizione locale non disponibile.") from e


def alternative_brevi(audio):
    """Confronto locale limitato ai vocali brevi, senza file temporanei."""
    try:
        pcm = subprocess.run(
            ["ffmpeg", "-nostdin", "-loglevel", "error", "-protocol_whitelist", "pipe",
             "-f", "ogg", "-i", "pipe:0", "-map", "0:a:0", "-t", "13", "-ac", "1",
             "-ar", "16000", "-f", "s16le", "pipe:1"],
            input=audio, capture_output=True, timeout=5, check=True,
        ).stdout
    except subprocess.SubprocessError:
        return []
    return it._alternative(pcm) if 9600 <= len(pcm) <= 12 * 32000 else []
