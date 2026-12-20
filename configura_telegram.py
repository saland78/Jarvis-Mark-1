"""Abbina il bot Jarvis a una chat privata, con token inserito sul Mac."""
import getpass
import hmac
import os
import plistlib
import re
import secrets
import subprocess
import sys
import tempfile
import time
import urllib.error
from pathlib import Path

from impostazioni import CARTELLA, FILE_ENV
from telegram_bot import GET_UPDATES, chiamata, chat_privata

ETICHETTA = "it.andreadesign.jarvis-telegram"


def abbina(token, codice, scadenza):
    offset = 0
    inizio = int(time.time())
    while time.monotonic() < scadenza:
        aggiornamenti = chiamata(token, "getUpdates", offset=offset, timeout=10,
                                 allowed_updates=GET_UPDATES, attesa=15)
        for aggiornamento in aggiornamenti:
            offset = aggiornamento["update_id"] + 1
            messaggio = aggiornamento.get("message") or {}
            chat = chat_privata(messaggio)
            testo = messaggio.get("text", "").strip()
            if chat and messaggio.get("date", 0) >= inizio and testo.isascii():
                if hmac.compare_digest(testo, codice) or hmac.compare_digest(testo, "/start " + codice):
                    return chat, offset
    return None


def avvia_servizi():
    dominio = f"gui/{os.getuid()}"
    servizio = f"{dominio}/{ETICHETTA}"
    destinazione = Path.home() / "Library" / "LaunchAgents" / f"{ETICHETTA}.plist"
    destinazione.parent.mkdir(exist_ok=True)
    if not destinazione.exists():
        destinazione.write_bytes(plistlib.dumps({
            "Label": ETICHETTA, "RunAtLoad": True, "KeepAlive": True, "ThrottleInterval": 10, "Umask": 0o077,
            "ProgramArguments": [sys.executable, "-u", str(CARTELLA / "telegram_bot.py")],
            "WorkingDirectory": str(CARTELLA),
            "EnvironmentVariables": {"PATH": "/usr/local/bin:/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin"},
            "StandardOutPath": str(CARTELLA / "telegram.log"),
            "StandardErrorPath": str(CARTELLA / "telegram.log"),
        }))
    subprocess.run(["/bin/launchctl", "enable", servizio], check=True)
    gia_attivo = subprocess.run(["/bin/launchctl", "print", servizio], capture_output=True).returncode == 0
    if gia_attivo:
        subprocess.run(["/bin/launchctl", "kickstart", "-k", servizio], check=True)
    else:
        subprocess.run(["/bin/launchctl", "bootstrap", dominio, str(destinazione)], check=True)
    subprocess.run(["/bin/launchctl", "kickstart", "-k", f"{dominio}/it.andreadesign.jarvis-base"], check=True)


def salva(token, chat, offset):
    valori = {"TELEGRAM_BOT_TOKEN": token, "TELEGRAM_CHAT_ID": chat}
    righe = FILE_ENV.read_text(encoding="utf-8-sig").splitlines()
    righe = [r for r in righe if r.split("=", 1)[0].strip() not in valori]
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=CARTELLA, delete=False) as file:
        temporaneo = Path(file.name)
        file.write("\n".join(righe + [f"{k}={v}" for k, v in valori.items()]) + "\n")
    try:
        (CARTELLA / ("telegram-offset-" + token.split(":", 1)[0])).write_text(str(offset), encoding="utf-8")
        temporaneo.replace(FILE_ENV)
    finally:
        temporaneo.unlink(missing_ok=True)


def main():
    os.umask(0o077)
    print("Collega il tuo bot Telegram a Jarvis")
    print("In Telegram apri @BotFather e usa /newbot. Poi torna qui.")
    token = getpass.getpass("Incolla il token del bot (rimane nascosto): ").strip()
    if not re.fullmatch(r"[0-9]{5,}:[A-Za-z0-9_-]{20,}", token):
        raise SystemExit("Il codice non sembra un token di BotFather.")
    try:
        bot = chiamata(token, "getMe")
        if chiamata(token, "getWebhookInfo").get("url"):
            raise SystemExit("Questo bot è già collegato a un altro servizio. Creane uno dedicato a Jarvis.")
        codice = f"{secrets.randbelow(10**8):08d}"
        print(f"Apri https://t.me/{bot['username']} su Telegram, tocca Avvia e manda questo codice: {codice}", flush=True)
        abbinamento = abbina(token, codice, time.monotonic() + 180)
    except urllib.error.HTTPError as errore:
        if errore.code == 409:
            raise SystemExit("Un altro programma sta già usando questo bot. Creane uno dedicato a Jarvis.") from None
        raise SystemExit(f"Telegram ha rifiutato la richiesta (codice {errore.code}).") from None
    except (OSError, KeyError, ValueError):
        raise SystemExit("Non sono riuscito a completare il collegamento con Telegram.") from None
    if abbinamento is None:
        raise SystemExit("Il codice è scaduto. Riapri questo comando per generarne uno nuovo.")
    salva(token, *abbinamento)
    avvia_servizi()
    print(f"Jarvis collegato a @{bot['username']}. Puoi mandargli un vocale dalla chat privata.")


if __name__ == "__main__":
    main()
