"""Documentazione ufficiale e verifiche in sola lettura per servizi noti."""

import json
import re
from urllib.request import Request, urlopen


_SERVIZI = {
    "telegram": ("Telegram", "https://core.telegram.org/bots/tutorial", "TELEGRAM_BOT_TOKEN",
                 "BotFather genera il codice del bot. Per l'abbinamento serve anche la chat privata."),
    "gemini": ("Gemini", "https://aistudio.google.com/docs/api-key", "GEMINI_API_KEY",
               "La chiave si crea nel proprio progetto in Google AI Studio."),
    "google ads": ("Google Ads", "https://developers.google.com/google-ads/api/docs/get-started/introduction", None,
                   "Servono l'accesso all'account, l'autorizzazione Google e un codice sviluppatore."),
    "meta ads": ("Meta Ads", "https://developers.facebook.com/documentation/ads-commerce/marketing-api", None,
                 "Servono un'applicazione Meta e i permessi sull'account pubblicitario."),
}
_RICHIESTA = re.compile(r"^(?:(?:jarvis|giarvis)[,\s]+)?(?:collega|configura|verifica il collegamento (?:di|a))\s+(.+)$", re.I)


def servizio_richiesto(testo):
    richiesta = _RICHIESTA.fullmatch(testo.strip().rstrip(".!?"))
    if not richiesta:
        return None
    nome = richiesta[1].strip()
    if re.fullmatch(r"[A-Za-z][A-Za-z0-9 .+-]{1,38}", nome) and not re.search(
        r"\b(?:token|password|chiav[ei]|mio|mia|personale)\b", nome, re.I,
    ):
        return nome
    return None


def rispondi(testo, env, annuncia):
    servizio = servizio_richiesto(testo)
    if not servizio:
        return None
    configurazione = _SERVIZI.get(servizio.casefold())
    if not configurazione:
        return None
    nome, fonte, variabile, requisiti = configurazione
    chiave = env.get(variabile) if variabile else None
    if chiave:
        annuncia("Verifico il collegamento con il servizio.", "ricerca")
        try:
            if nome == "Telegram":
                if not re.fullmatch(r"\d+:[A-Za-z0-9_-]+", chiave):
                    raise ValueError
                richiesta = Request(f"https://api.telegram.org/bot{chiave}/getMe")
            else:
                richiesta = Request("https://generativelanguage.googleapis.com/v1beta/models?pageSize=1",
                                    headers={"x-goog-api-key": chiave})
            with urlopen(richiesta, timeout=8) as risposta:
                esito = json.load(risposta)
            valida = esito.get("ok") is True if nome == "Telegram" else bool(esito.get("models"))
            stato = "Credenziale verificata dal servizio." if valida else "Il servizio non ha confermato la credenziale."
            if valida and nome == "Telegram" and not env.get("TELEGRAM_CHAT_ID"):
                stato += " Manca l'abbinamento della chat privata."
        except (OSError, ValueError, AttributeError):
            stato = "Non sono riuscito a verificare la credenziale configurata."
    elif variabile:
        stato = "Serve una credenziale dell'account da configurare sul Mac."
    else:
        stato = "Questa integrazione richiede una configurazione dedicata."
    return "Ho aperto la scheda per il collegamento. " + stato, {
        "titolo": nome, "stato": stato, "requisiti": requisiti, "fonte": fonte,
    }
