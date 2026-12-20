"""Impostazioni di Jarvis: legge il file .env (vedi .env.example) e dà valori di partenza sensati.

Ogni programma di Jarvis fa:  from impostazioni import env, nome_utente
"""
import os
from pathlib import Path

CARTELLA = Path(__file__).resolve().parent
FILE_ENV = Path(os.environ.get("JARVIS_ENV_FILE", str(CARTELLA / ".env")))


def _leggi_env():
    valori = {}
    if not FILE_ENV.exists():
        raise SystemExit("Manca il file .env: copia .env.example in .env e inserisci le tue chiavi (vedi README).")
    for riga in FILE_ENV.read_text(encoding="utf-8-sig").splitlines():
        riga = riga.strip()
        if "=" in riga and not riga.startswith("#"):
            chiave, valore = riga.split("=", 1)
            valore = valore.split(" #", 1)[0].split("\t#", 1)[0]      # commenti in fondo alla riga
            valori[chiave.strip()] = valore.strip().strip('"').strip("'")
    # La politica del processo prevale sulle precedenti autorizzazioni nel .env.
    if valori.get("JARVIS_VAULT_LETTURA") or valori.get("JARVIS_OBSIDIAN_VAULT"):
        valori.update(JARVIS_SCRITTURA_VAULT="0", JARVIS_DIARIO="0", JARVIS_BANCA_PRIORITARIA="1")
    return valori


env = _leggi_env()

OLLAMA_MODELLO = env.get("OLLAMA_MODEL", "")
OLLAMA_URL = env.get("OLLAMA_URL") or "http://127.0.0.1:11434"
CERVELLO_CLOUD = not OLLAMA_MODELLO and bool(env.get("GROQ_API_KEY") or env.get("GEMINI_API_KEY"))
CERVELLO_CONFIGURATO = bool(OLLAMA_MODELLO) or CERVELLO_CLOUD


def nome_utente():
    """Come Jarvis chiama chi lo usa (NOME nel .env)."""
    return env.get("NOME", "").strip()


def titolo():
    """Come Jarvis si rivolge all'utente: di base "signore" (TITOLO nel .env, per esempio "signora")."""
    return env.get("TITOLO", "signore").strip() or "signore"


PORTA = int(env.get("JARVIS_PORTA", "8765"))
HOST = env.get("JARVIS_HOST", "127.0.0.1")   # 127.0.0.1 = solo questo computer; 0.0.0.0 = anche la rete di casa
