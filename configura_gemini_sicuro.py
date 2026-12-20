"""Configura Gemini nella copia privata di Jarvis Base sul Mac.

La chiave viene acquisita senza eco, controllata con una richiesta di sola
lettura e salvata solo nella cartella Application Support dell'utente.
"""

import getpass
import json
import os
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from pathlib import Path


INSTALLAZIONE = Path.home() / "Library" / "Application Support" / "AndreaDesign" / "Jarvis Base"
ETICHETTA = "it.andreadesign.jarvis-base"
MODELLI_COMPATIBILI = ("gemini-3.5-flash-lite", "gemini-3.8-flash", "gemini-3.5-flash")


def leggi_env(percorso):
    valori = {}
    if percorso.exists():
        for riga in percorso.read_text(encoding="utf-8-sig").splitlines():
            riga = riga.strip()
            if "=" in riga and not riga.startswith("#"):
                chiave, valore = riga.split("=", 1)
                valori[chiave.strip()] = valore.split(" #", 1)[0].strip().strip('"').strip("'")
    return valori


def verifica_chiave(chiave):
    richiesta = urllib.request.Request(
        "https://generativelanguage.googleapis.com/v1beta/models?pageSize=1000",
        headers={"x-goog-api-key": chiave},
    )
    try:
        with urllib.request.urlopen(richiesta, timeout=20) as risposta:
            modelli = json.load(risposta).get("models", [])
    except urllib.error.HTTPError as errore:
        raise SystemExit(f"Google ha rifiutato la chiave (HTTP {errore.code}). Nessuna modifica salvata.")
    except (urllib.error.URLError, TimeoutError):
        raise SystemExit("Google AI Studio non è raggiungibile. Nessuna modifica salvata.")

    disponibili = {m.get("name", "").removeprefix("models/") for m in modelli}
    for modello in MODELLI_COMPATIBILI:
        if modello in disponibili:
            return modello
    raise SystemExit("La chiave funziona, ma non espone un modello Gemini compatibile con Jarvis. Nessuna modifica salvata.")


def salva_env(percorso, valori):
    righe = percorso.read_text(encoding="utf-8-sig").splitlines() if percorso.exists() else []
    aggiornati = {"GEMINI_API_KEY", "OLLAMA_MODEL", "MODELLO_GEMINI"}
    righe = [r for r in righe if not any(r.strip().startswith(nome + "=") for nome in aggiornati)]
    righe.extend((f"GEMINI_API_KEY={valori['GEMINI_API_KEY']}", "OLLAMA_MODEL=", f"MODELLO_GEMINI={valori['MODELLO_GEMINI']}"))
    contenuto = "\n".join(righe) + "\n"
    fd, temporaneo = tempfile.mkstemp(prefix=".env-", dir=percorso.parent)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            file.write(contenuto)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporaneo, percorso)
        os.chmod(percorso, 0o600)
    finally:
        if os.path.exists(temporaneo):
            os.unlink(temporaneo)


def main():
    env_file = INSTALLAZIONE / ".env"
    if not env_file.is_file():
        raise SystemExit("Non trovo l'installazione attiva di Jarvis Base in Application Support.")
    print("La chiave sarà salvata solo sul Mac. Le conversazioni passeranno a Gemini.")
    chiave = getpass.getpass("Incolla la NUOVA chiave Gemini (input nascosto): ").strip()
    if not chiave:
        raise SystemExit("Chiave vuota. Nessuna modifica salvata.")
    modello = verifica_chiave(chiave)
    valori = leggi_env(env_file)
    valori.update({"GEMINI_API_KEY": chiave, "OLLAMA_MODEL": "", "MODELLO_GEMINI": modello})
    salva_env(env_file, valori)
    servizio = f"gui/{os.getuid()}/{ETICHETTA}"
    risultato = subprocess.run(["/bin/launchctl", "kickstart", "-k", servizio], capture_output=True)
    if risultato.returncode:
        raise SystemExit("Gemini configurato in modo privato, ma Jarvis non si è riavviato. Apri Jarvis o riavvia il Mac.")
    print(f"Gemini configurato con {modello}. Ollama è disattivato per usare il provider cloud.")


if __name__ == "__main__":
    main()
