"""Accende Jarvis (pensato per Windows, funziona anche su Mac e Linux): server, bot Telegram, controllo della posta
e orecchio col microfono. Con --hud accende invece l'HUD (pannello, globo, finestre, note), con Jarvis già acceso.

Uso:  avvia.bat            (Windows: doppio clic)        oppure   python avvia.py
      avvia_hud.bat        (Windows: doppio clic)        oppure   python avvia.py --hud
Con Ollama o senza un modello, --microfono avvia anche Vosk per il riconoscimento locale.
Per spegnere tutto: chiudi la finestra nera, oppure Ctrl+C.

Le parti senza impostazioni nel .env (Telegram, posta) si spengono da sole con un messaggio nel loro registro.
Se una parte si ferma dopo aver funzionato (per esempio il microfono staccato), viene riaccesa da sola.
"""
import os
import signal
import subprocess
import sys
import time
import urllib.request
import webbrowser
from pathlib import Path

CARTELLA = Path(__file__).resolve().parent
os.chdir(CARTELLA)
sys.stdout.reconfigure(line_buffering=True)   # i messaggi compaiono subito nella finestra
AMBIENTE = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8")   # su Windows le lettere accentate restano giuste
HUD = "--hud" in sys.argv
SENZA_BROWSER = "--senza-browser" in sys.argv
RIACCENDI_SE_DURATO = 30          # secondi: se una parte si ferma prima, è spenta apposta (manca un'impostazione)

try:
    from impostazioni import CERVELLO_CLOUD, OLLAMA_MODELLO, PORTA
except SystemExit as e:           # .env mancante: lo spiego e mi fermo
    print(e)
    sys.exit(1)

if HUD:
    PARTI = [("HUD", "jarvis_hud.py", "hud.log"), ("Globo", "jarvis_nucleo.py", "hud.log"),
             ("Note", "jarvis_note.py", "hud.log"), ("Finestre", "jarvis_finestre.py", "hud.log")]
else:
    PARTI = [("Server", "server.py", "server.log")]
    if CERVELLO_CLOUD:
        PARTI += [("Telegram", "telegram_bot.py", "telegram.log"), ("Posta", "controlla_posta.py", "posta.log")]
    if CERVELLO_CLOUD or "--microfono" in sys.argv:
        if (CARTELLA / "modelli" / "vosk-it").exists():
            PARTI.append(("Orecchio", "ascolta_sveglia.py", "ascolto.log"))
        else:
            print("Modello Vosk non trovato: niente \"Svegliati Jarvis\" (esegui scarica_modelli.py per averlo).")


def server_acceso():
    try:
        urllib.request.urlopen(f"http://localhost:{PORTA}/interazione", timeout=2).read()
        return True
    except Exception:
        return False


def accendi(script, registro):
    with open(CARTELLA / registro, "a", encoding="utf-8", buffering=1) as file_registro:
        processo = subprocess.Popen([sys.executable, script], stdout=file_registro, stderr=subprocess.STDOUT,
                                    env=AMBIENTE, cwd=CARTELLA)
    return processo, time.time()


def arresta(_segnale, _frame):
    raise KeyboardInterrupt


def main():
    if HUD and not server_acceso():
        print(f"Jarvis non risponde su http://localhost:{PORTA}: prima accendilo (avvia.bat), poi l'HUD.")
        sys.exit(1)
    if not HUD and server_acceso():
        print(f"Jarvis è già acceso su http://localhost:{PORTA} (c'è un'altra finestra aperta?).")
        sys.exit(1)
    processi = {}
    spenti = set()
    signal.signal(signal.SIGTERM, arresta)
    try:
        for nome, script, registro in PARTI:
            processi[nome] = accendi(script, registro)
            if nome == "Server":                # gli altri parlano col server: aspetto che sia pronto
                for _ in range(60):
                    if server_acceso() or processi[nome][0].poll() is not None:
                        break
                    time.sleep(0.5)
        if HUD:
            print("HUD di Jarvis acceso (registro: hud.log). Per spegnerlo chiudi questa finestra o premi Ctrl+C.")
        else:
            indirizzo = f"http://localhost:{PORTA}"
            if server_acceso():
                print(f"Jarvis acceso: {indirizzo}")
                if not CERVELLO_CLOUD:
                    motore = f"Ollama locale ({OLLAMA_MODELLO})" if OLLAMA_MODELLO else "Comandi locali"
                    print(f"{motore}. Per il risveglio a voce con Vosk, avvia con --microfono.")
                if not SENZA_BROWSER:
                    webbrowser.open(indirizzo)
            else:
                print("Il server di Jarvis non è partito: guarda gli ultimi messaggi in server.log.")
            print("Per spegnere Jarvis chiudi questa finestra o premi Ctrl+C.")
        while True:
            time.sleep(2)
            for nome, script, registro in PARTI:
                proc, partito = processi[nome]
                if nome in spenti or proc.poll() is None:
                    continue
                if time.time() - partito < RIACCENDI_SE_DURATO:
                    spenti.add(nome)
                    print(f"{nome}: spento (guarda {registro} per il motivo).")
                else:
                    print(time.strftime("%H:%M:%S"), f"{nome} si è fermato: lo riaccendo.")
                    processi[nome] = accendi(script, registro)
    except KeyboardInterrupt:
        pass
    finally:
        for proc, _ in processi.values():
            if proc.poll() is None:
                proc.terminate()
        print("\nJarvis spento.")


if __name__ == "__main__":
    main()
