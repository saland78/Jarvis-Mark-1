"""Prova automatica di Jarvis Base su Windows (la lancia GitHub Actions dopo installa.bat).

Controlla: voce Kokoro, modello Vosk, piattaforma.py, avvio con avvia.py (server, pagina, voce dal server, chat),
e che le quattro finestre dell'HUD partano senza errori. Il PC di GitHub non ha microfono né altoparlanti:
quelle parti si segnalano ma non fanno fallire la prova.
"""
import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

CARTELLA = Path(__file__).resolve().parent.parent
os.chdir(CARTELLA)
sys.path.insert(0, str(CARTELLA))
AMBIENTE = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
errori, avvisi = [], []


def prova(nome, funzione, obbligatoria=True):
    try:
        esito = funzione()
        print(f"OK   {nome}: {esito}", flush=True)
    except Exception as e:
        (errori if obbligatoria else avvisi).append(f"{nome}: {e!r}")
        print(f"{'ERRORE' if obbligatoria else 'AVVISO'} {nome}: {e!r}", flush=True)


def chiama(percorso, dati=None, timeout=60):
    rich = urllib.request.Request("http://localhost:8765" + percorso,
                                  data=json.dumps(dati).encode() if dati is not None else None,
                                  headers={"Content-Type": "application/json"} if dati is not None else {})
    with urllib.request.urlopen(rich, timeout=timeout) as r:
        return r.status, r.read()


def chiudi_albero(proc):
    subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True)


# ---------- pezzi singoli ----------
import piattaforma  # noqa: E402

prova("piattaforma: è Windows", lambda: piattaforma.WINDOWS or (_ for _ in ()).throw(AssertionError("non è Windows")))
prova("piattaforma: batteria", lambda: piattaforma.batteria())
prova("piattaforma: app in primo piano", lambda: piattaforma.app_in_primo_piano())


def voce_kokoro():
    import voce_locale
    pcm = voce_locale.pcm_locale("Buonasera, signore. Città, perché, più: tutto a posto.")
    assert pcm and len(pcm) > 20000, "audio troppo corto"
    return f"{len(pcm) / 2 / voce_locale.FREQUENZA:.1f} secondi di voce"


prova("voce Kokoro", voce_kokoro)


def vosk():
    from vosk import KaldiRecognizer, Model, SetLogLevel
    SetLogLevel(-1)
    rec = KaldiRecognizer(Model(str(CARTELLA / "modelli" / "vosk-it")), 16000)
    rec.AcceptWaveform(b"\0" * 32000)
    return "modello italiano caricato"


prova("orecchio Vosk", vosk)
prova("voce di riserva di Windows", lambda: piattaforma.voce_di_riserva("Prova"), obbligatoria=False)


def audio_diretto():
    import wave
    f = CARTELLA / "prova_audio.wav"
    with wave.open(str(f), "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(24000), w.writeframes(b"\0" * 9600)
    p = piattaforma._VoceDiretta(str(f))
    p.wait()
    return "riprodotto"


prova("riproduzione diretta (senza altoparlante può fallire)", audio_diretto, obbligatoria=False)

# ---------- Jarvis intero con avvia.py ----------
jarvis = subprocess.Popen([sys.executable, "avvia.py", "--senza-browser"], env=AMBIENTE,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8")
try:
    pronto = False
    for _ in range(90):
        try:
            chiama("/interazione", timeout=2)
            pronto = True
            break
        except Exception:
            time.sleep(1)
    prova("server acceso da avvia.py", lambda: pronto or (_ for _ in ()).throw(AssertionError("non risponde")))
    if pronto:
        prova("pagina web", lambda: (lambda s, b: (s, f"{len(b)} byte") if b"J.A.R.V.I.S" in b or b"JARVIS" in b.upper()
                                     else (_ for _ in ()).throw(AssertionError("pagina strana")))(*chiama("/")))
        prova("stato", lambda: list(json.loads(chiama("/stato")[1]))[:6])

        def tts():
            s, wav = chiama("/tts", {"text": "Buonasera, signore. È tutto pronto."})
            assert wav[:4] == b"RIFF", "non è un WAV"
            return f"WAV di {len(wav)} byte"
        prova("voce dal server (/tts)", tts)

        def chat():   # con una chiave finta il cervello non risponde: conta che il server non si rompa
            s, b = chiama("/chat", {"message": "Ciao Jarvis, che ore sono?"}, timeout=90)
            return f"{s} {json.loads(b).get('reply', '')[:80]!r}"
        prova("chat (chiave finta: basta che risponda)", chat)
        time.sleep(15)
        prova("server ancora acceso dopo le prove", lambda: chiama("/interazione")[0])
finally:
    chiudi_albero(jarvis)
    try:
        uscita = jarvis.communicate(timeout=10)[0]
    except Exception:
        uscita = ""
    print("---- finestra di avvia.py ----\n" + (uscita or "").strip())

# ---------- HUD (senza schermo: piattaforma Qt "offscreen") ----------
server = subprocess.Popen([sys.executable, "server.py"], env=AMBIENTE, stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
try:
    for _ in range(60):
        try:
            chiama("/interazione", timeout=2)
            break
        except Exception:
            time.sleep(1)
    for script in ("jarvis_hud.py", "jarvis_nucleo.py", "jarvis_finestre.py", "jarvis_note.py"):
        def finestra(script=script):
            p = subprocess.Popen([sys.executable, script, "--senza-avvio"], env=dict(AMBIENTE, QT_QPA_PLATFORM="offscreen"),
                                 stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8")
            time.sleep(10)
            if p.poll() is not None:
                raise AssertionError("si è chiuso: " + (p.communicate()[0] or "")[-800:])
            chiudi_albero(p)
            return "aperto da 10 secondi senza errori"
        prova("HUD " + script, finestra)
finally:
    chiudi_albero(server)

# ---------- registri: niente errori Python ----------
for registro in ("server.log", "telegram.log", "posta.log", "ascolto.log", "hud.log"):
    f = CARTELLA / registro
    if f.exists():
        testo = f.read_text(encoding="utf-8", errors="replace")
        if "Traceback" in testo and registro in ("server.log",):
            errori.append(f"{registro} contiene un errore Python")
        print(f"---- {registro} (ultime righe) ----\n" + "\n".join(testo.splitlines()[-15:]))

print("\n==== RISULTATO ====")
for a in avvisi:
    print("avviso:", a)
for e in errori:
    print("ERRORE:", e)
print("TUTTO OK" if not errori else f"{len(errori)} errori")
sys.exit(1 if errori else 0)
