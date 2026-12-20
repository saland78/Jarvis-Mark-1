"""Scarica i modelli gratuiti che girano sul tuo computer (circa 400 MB, una volta sola):
  - Kokoro (voce di Jarvis)        -> modelli/kokoro-v1.0.onnx, modelli/voices-v1.0.bin
  - Vosk italiano (parola "Jarvis") -> modelli/vosk-it

Uso:  python scarica_modelli.py      (su Mac e Linux va bene anche ./scarica_modelli.sh)
Se si interrompe, rilancialo: riprende dai file che mancano.
"""
import shutil
import sys
import urllib.request
import zipfile
from pathlib import Path

CARTELLA = Path(__file__).resolve().parent / "modelli"
KOKORO = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
VOSK = "https://alphacephei.com/vosk/models/vosk-model-small-it-0.22.zip"


def scarica(url, destinazione):
    parziale = destinazione.with_name(destinazione.name + ".parziale")
    print(f"Scarico {destinazione.name}...", flush=True)

    def avanzamento(blocchi, dimensione_blocco, totale):
        if totale > 0:
            fatto = min(blocchi * dimensione_blocco, totale)
            print(f"\r  {fatto / 1e6:6.1f} / {totale / 1e6:.1f} MB", end="", flush=True)

    urllib.request.urlretrieve(url, parziale, avanzamento)
    print()
    parziale.replace(destinazione)          # il file completo prende il nome giusto solo alla fine


def main():
    CARTELLA.mkdir(exist_ok=True)
    for nome in ("kokoro-v1.0.onnx", "voices-v1.0.bin"):
        if not (CARTELLA / nome).exists():
            scarica(KOKORO + nome, CARTELLA / nome)
    vosk = CARTELLA / "vosk-it"
    if not vosk.exists():
        archivio = CARTELLA / "vosk-it.zip"
        if not archivio.exists():
            scarica(VOSK, archivio)
        print("Estraggo il modello Vosk...", flush=True)
        with zipfile.ZipFile(archivio) as z:
            z.extractall(CARTELLA)
        (CARTELLA / "vosk-model-small-it-0.22").rename(vosk)
        archivio.unlink()
    print(f"Modelli pronti in {CARTELLA}")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(f"\nScaricamento non riuscito: {e}\nControlla la connessione e rilancia: riprende da dove si era fermato.")
        shutil.rmtree(CARTELLA / "vosk-model-small-it-0.22", ignore_errors=True)
        sys.exit(1)
