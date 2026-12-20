"""Le poche cose che cambiano tra Mac, Windows e Linux, tutte in un posto.

- suona(percorso, velocita, ritardo): riproduce un file WAV e restituisce un oggetto con wait(), poll() e kill()
  (Mac: afplay; Linux: ffplay o aplay; Windows: ffplay se c'è, altrimenti direttamente da Python con sounddevice,
  a velocità normale).
- voce_di_riserva(testo): la voce del sistema quando il server non ha la voce Kokoro.
- batteria(): carica della batteria del portatile, None se non c'è.
- app_in_primo_piano(): il nome dell'app che stai usando (per far sparire le finestre dell'HUD).
- prepara_caratteri(): sostituisce il carattere Menlo del Mac con Consolas su Windows.
"""
import ctypes
import os
import shutil
import subprocess
import sys
import threading
import wave

MAC = sys.platform == "darwin"
WINDOWS = sys.platform == "win32"
LINUX = sys.platform.startswith("linux")

# app che contano come "scrivania libera": lì le finestre dell'HUD restano visibili
APP_SCRIVANIA = {"Finder", "Python", "python", "Python3", "pythonw", "Jarvis", "explorer"}


# ------------------------------------------------------------------ audio ---
class _VoceDiretta:
    """Riproduzione con sounddevice (Windows senza ffplay). Si comporta come un processo: wait, poll, kill."""

    def __init__(self, percorso):
        # velocità normale: accelerare senza ffplay cambierebbe il tono della voce (Kokoro parla già un po' svelto)
        import numpy as np
        import sounddevice as sd
        with wave.open(percorso) as w:
            canali, frequenza = w.getnchannels(), w.getframerate()
            dati = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)
        if canali > 1:
            dati = dati.reshape(-1, canali)
        self._sd = sd
        self._finito = threading.Event()
        sd.play(dati, frequenza)

    def wait(self):
        try:
            self._sd.wait()
        finally:
            self._finito.set()

    def poll(self):
        return 0 if self._finito.is_set() else None

    def kill(self):
        try:
            self._sd.stop()
        finally:
            self._finito.set()


def suona(percorso, velocita=1.0, ritardo=0.0):
    """Avvia la riproduzione di un WAV. Restituisce l'oggetto da aspettare (wait) o fermare (kill), None se non si può."""
    if MAC:
        return subprocess.Popen(["/usr/bin/afplay", "-r", str(velocita), percorso])
    if shutil.which("ffplay"):
        filtro = "atempo=%s" % velocita
        if ritardo:
            filtro = "adelay=%d:all=1,%s" % (int(ritardo * 1000), filtro)
        opzioni = {"creationflags": subprocess.CREATE_NO_WINDOW} if WINDOWS else {}
        return subprocess.Popen(["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet", "-af", filtro, percorso], **opzioni)
    if WINDOWS:
        return _VoceDiretta(percorso)
    if shutil.which("aplay"):
        return subprocess.Popen(["aplay", "-q", percorso])
    return None


def voce_di_riserva(testo):
    """Legge il testo con la voce del sistema (se il server non ha la voce). False se non c'è nessuna voce."""
    if MAC:
        subprocess.run(["/usr/bin/say", "-v", "Alice", testo])
        return True
    if WINDOWS:
        # il testo passa da una variabile d'ambiente: niente problemi con virgolette e lettere accentate
        comando = ("Add-Type -AssemblyName System.Speech; "
                   "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
                   "$v = $s.GetInstalledVoices() | Where-Object { $_.VoiceInfo.Culture.Name -like 'it*' } | Select-Object -First 1; "
                   "if ($v) { $s.SelectVoice($v.VoiceInfo.Name) }; $s.Speak($env:JARVIS_TESTO)")
        try:
            subprocess.run(["powershell", "-NoProfile", "-Command", comando], env=dict(os.environ, JARVIS_TESTO=testo),
                           creationflags=subprocess.CREATE_NO_WINDOW, timeout=120)
            return True
        except Exception:
            return False
    if shutil.which("espeak-ng"):
        subprocess.run(["espeak-ng", "-v", "it", testo])
        return True
    return False


# --------------------------------------------------------------- batteria ---
class _StatoAlimentazione(ctypes.Structure):
    _fields_ = [("ACLineStatus", ctypes.c_ubyte), ("BatteryFlag", ctypes.c_ubyte),
                ("BatteryLifePercent", ctypes.c_ubyte), ("SystemStatusFlag", ctypes.c_ubyte),
                ("BatteryLifeTime", ctypes.c_ulong), ("BatteryFullLifeTime", ctypes.c_ulong)]


def batteria():
    """{"pct", "carica", "completa", "rete", "resto"} oppure None se il computer non ha batteria."""
    if MAC:
        import re
        try:
            out = subprocess.run(["pmset", "-g", "batt"], capture_output=True, text=True, timeout=5).stdout
        except Exception:
            return None
        m = re.search(r"(\d+)%;\s*([^;]+);?\s*(\d+:\d+)?", out)
        if "InternalBattery" not in out or not m:
            return None
        stato = m.group(2).strip().lower()
        return {"pct": int(m.group(1)), "carica": stato in ("charging", "finishing charge"),
                "completa": stato == "charged", "rete": "AC Power" in out, "resto": m.group(3)}
    if WINDOWS:
        s = _StatoAlimentazione()
        if not ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(s)):
            return None
        if s.BatteryFlag & 128 or s.BatteryFlag == 255 or s.BatteryLifePercent == 255:   # 128 = nessuna batteria
            return None
        rete = s.ACLineStatus == 1
        secondi = s.BatteryLifeTime
        resto = None if rete or secondi in (0xFFFFFFFF, -1) else "%d:%02d" % (secondi // 3600, secondi % 3600 // 60)
        return {"pct": int(s.BatteryLifePercent), "carica": bool(s.BatteryFlag & 8),
                "completa": rete and s.BatteryLifePercent >= 100, "rete": rete, "resto": resto}
    return None


# --------------------------------------------------------- app in primo piano ---
def app_in_primo_piano():
    """Il nome dell'app in primo piano, None se non si può sapere (allora le finestre restano sempre visibili)."""
    if MAC:
        try:
            from AppKit import NSWorkspace
            return str(NSWorkspace.sharedWorkspace().frontmostApplication().localizedName())
        except Exception:
            return None
    if WINDOWS:
        try:
            user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
            finestra = user32.GetForegroundWindow()
            if not finestra:
                return None
            pid = ctypes.c_ulong()
            user32.GetWindowThreadProcessId(finestra, ctypes.byref(pid))
            processo = kernel32.OpenProcess(0x1000, False, pid.value)       # PROCESS_QUERY_LIMITED_INFORMATION
            if not processo:
                return None
            try:
                buffer = ctypes.create_unicode_buffer(512)
                lunghezza = ctypes.c_ulong(512)
                if not kernel32.QueryFullProcessImageNameW(processo, 0, buffer, ctypes.byref(lunghezza)):
                    return None
            finally:
                kernel32.CloseHandle(processo)
            return os.path.splitext(os.path.basename(buffer.value))[0]     # es. "chrome", "explorer", "python"
        except Exception:
            return None
    return None


# --------------------------------------------------------------- caratteri ---
def prepara_caratteri():
    """Da chiamare dopo aver creato la QApplication: su Windows il Menlo del Mac diventa Consolas."""
    if WINDOWS:
        from PyQt6.QtGui import QFont
        QFont.insertSubstitution("Menlo", "Consolas")
