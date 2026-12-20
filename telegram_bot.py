"""Riceve messaggi in una chat privata abbinata e usa gli stessi servizi dell'iPad."""
import json
import re
import shutil
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

from impostazioni import CARTELLA, PORTA, env

SERVER = f"http://127.0.0.1:{PORTA}"
MAX_AUDIO = 2 * 1024 * 1024
GET_UPDATES = '["message"]'


def chiamata(token, metodo, corpo=None, tipo="application/x-www-form-urlencoded", attesa=35, **dati):
    richiesta = urllib.request.Request(
        f"https://api.telegram.org/bot{token}/{metodo}",
        data=urllib.parse.urlencode(dati).encode() if corpo is None else corpo,
        headers={"Content-Type": tipo},
    )
    with urllib.request.urlopen(richiesta, timeout=attesa) as risposta:
        return json.load(risposta)["result"]


def chat_privata(messaggio):
    chat = messaggio.get("chat") or {}
    identificatore = chat.get("id")
    if chat.get("type") == "private" and type(identificatore) is int and identificatore > 0:
        return str(identificatore)
    return None


def jarvis(pagina, corpo, tipo="application/json", limite=None):
    if tipo == "application/json":
        corpo = json.dumps(corpo).encode()
    richiesta = urllib.request.Request(SERVER + pagina, corpo, {"Content-Type": tipo})
    with urllib.request.urlopen(richiesta, timeout=120) as risposta:
        return risposta.read(limite)


def trascrivi(token, vocale):
    if vocale.get("duration", 0) > 18 or vocale.get("file_size", 0) > MAX_AUDIO:
        return None
    percorso = chiamata(token, "getFile", file_id=vocale["file_id"])["file_path"]
    if not re.fullmatch(r"[a-zA-Z0-9_/-]+\.[a-zA-Z0-9]+", percorso):
        return None
    with urllib.request.urlopen(f"https://api.telegram.org/file/bot{token}/{percorso}", timeout=20) as risposta:
        audio = risposta.read(MAX_AUDIO + 1)
    if not 0 < len(audio) <= MAX_AUDIO:
        return None
    return json.loads(jarvis("/trascrivi", audio, "audio/ogg"))["testo"]


def invia_vocale(token, chat, testo):
    convertitore = shutil.which("ffmpeg")
    if not convertitore:
        raise RuntimeError("Convertitore audio mancante")
    wav = jarvis("/tts", {"text": testo})
    ogg = subprocess.run(
        [convertitore, "-nostdin", "-loglevel", "error", "-f", "wav", "-i", "pipe:0",
         "-c:a", "libopus", "-b:a", "32k", "-f", "ogg", "pipe:1"],
        input=wav, capture_output=True, check=True, timeout=25,
    ).stdout
    confine = uuid.uuid4().hex
    parti = f'--{confine}\r\nContent-Disposition: form-data; name="chat_id"\r\n\r\n{chat}\r\n'
    fonte = re.search(r"\[FONTE:\s*(https://[^\s<>\[\]]+)\]\s*$", testo)
    if fonte:
        parti += f'--{confine}\r\nContent-Disposition: form-data; name="caption"\r\n\r\nFonte: {fonte.group(1)[:900]}\r\n'
    corpo = (parti + f'--{confine}\r\nContent-Disposition: form-data; name="voice"; filename="jarvis.ogg"\r\n'
             "Content-Type: audio/ogg\r\n\r\n").encode() + ogg + f"\r\n--{confine}--\r\n".encode()
    chiamata(token, "sendVoice", corpo, f"multipart/form-data; boundary={confine}")


def gestisci(token, chat, messaggio):
    if chat_privata(messaggio) != chat or (messaggio.get("from") or {}).get("is_bot"):
        return
    testo, vocale = messaggio.get("text"), messaggio.get("voice")
    if not testo and not vocale:
        return
    if testo and testo.startswith("/"):
        if testo.split()[0].split("@")[0] in {"/start", "/aiuto"}:
            chiamata(token, "sendMessage", chat_id=chat, text="Sono Jarvis. Può mandarmi una domanda o un vocale breve.")
        return
    if vocale:
        try:
            testo = trascrivi(token, vocale)
        except (OSError, KeyError, ValueError):
            testo = None
        if not testo:
            chiamata(token, "sendMessage", chat_id=chat,
                     text="Non ho capito il vocale. Riprovi con un messaggio di meno di 18 secondi.")
            return
    try:
        risposta = json.loads(jarvis("/chat", {"message": testo[:3500]}))["reply"]
    except (OSError, KeyError, ValueError):
        risposta = "In questo momento non riesco a raggiungere Jarvis sul Mac."
    if vocale:
        try:
            invia_vocale(token, chat, risposta[:4000])
            return
        except (OSError, RuntimeError, subprocess.SubprocessError, KeyError, ValueError) as errore:
            print("Risposta vocale Telegram non riuscita:", type(errore).__name__, flush=True)
            chiamata(token, "sendMessage", chat_id=chat, text="La voce di Jarvis non è disponibile in questo momento.")
            return
    chiamata(token, "sendMessage", chat_id=chat, text=risposta[:4000])


def avvia():
    token = env.get("TELEGRAM_BOT_TOKEN", "")
    chat = env.get("TELEGRAM_CHAT_ID", "")
    if not token or not chat.isdecimal() or int(chat) < 1:
        raise SystemExit("Collega prima la tua chat privata.")
    stato = CARTELLA / ("telegram-offset-" + token.split(":", 1)[0])
    try:
        offset = int(stato.read_text())
    except (OSError, ValueError):
        offset = 0
    print("Bot Telegram in ascolto", flush=True)
    while True:
        try:
            aggiornamenti = chiamata(token, "getUpdates", offset=offset, attesa=40,
                                     allowed_updates=GET_UPDATES, timeout=25)
            for aggiornamento in aggiornamenti:
                # Conferma prima di eseguire il comando: un riavvio non ripete la richiesta.
                nuovo = aggiornamento["update_id"] + 1
                temporaneo = stato.with_suffix(".nuovo")
                temporaneo.write_text(str(nuovo), encoding="utf-8")
                temporaneo.replace(stato)
                offset = nuovo
                gestisci(token, chat, aggiornamento.get("message") or {})
        except (OSError, ValueError, KeyError) as errore:
            codice = errore.code if isinstance(errore, urllib.error.HTTPError) else type(errore).__name__
            print("Telegram: richiesta non riuscita", codice, flush=True)
            time.sleep(8)


if __name__ == "__main__":
    avvia()
