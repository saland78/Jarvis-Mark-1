"""Sintesi con la voce ElevenLabs già scelta nella configurazione di Jarvis Italiano."""

import json
import re
import threading
import time
from collections import Counter
from functools import lru_cache
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import archivio_nome
from impostazioni import env


PERCORSO = env.get("JARVIS_VOCE_CONFIG", "")
ATTIVA = bool(PERCORSO)
_blocco = threading.Lock()
_prossimo_tentativo = 0.0
_stato = "ElevenLabs da verificare" if ATTIVA else "Kokoro locale"
_TERMINI = {
    "vault di obsidian": "archivio degli appunti",
    "obsidian": "archivio degli appunti",
    "aurea pro": "gestionale Aurea",
    "claude.md": "guida di lavoro",
    "telegram": "chat",
    "wikipedia": "enciclopedia in rete",
    "cliente o prospect": "cliente o potenziale cliente",
    "prospect": "potenziale cliente",
    "preventivo seo": "preventivo per il posizionamento sui motori di ricerca",
    "plugin premium": "componenti aggiuntivi a pagamento",
    "workflow": "procedura di lavoro",
    "server": "servizio",
    "vault": "archivio",
    "mac": "Mac",
}
_SOSTITUISCI = re.compile(r"(?<!\w)(?:" + "|".join(re.escape(t) for t in _TERMINI) + r")(?!\w)", re.I)
_PAROLE_ITALIANE = {"codice", "euro", "maria", "volt"}
_AVVISO_NON_LETTURA = re.compile(
    r"(?i)^(?:ho preparato la risposta,? ma|mi dispiace,? (?:ma\s+)?non|non)"
    r"[^.!?]{0,80}(?:legger|pronunc|parlar|risponder)[^.!?]{0,60}(?:italiano|voce)"
)
_AVVISO_RISERVA = "Ho preparato la risposta, ma il testo va controllato a schermo."
_AVVISO_SCHERMO = "Signore, la risposta è sullo schermo. Non posso leggerla per intero."


class TestoNonPronunciabile(ValueError):
    """Il controllo non ha trovato una parte sicura da pronunciare in italiano."""


def stato():
    return _stato


@lru_cache(maxsize=1)
def _carica_filtro():
    percorso = (Path(PERCORSO).expanduser().resolve().with_name("italiano.py") if PERCORSO
                else Path.home() / ".codex/skills/jarvis-italiano/italiano.py")
    if not percorso.is_file():
        raise RuntimeError("Filtro italiano non disponibile.")
    specifica = spec_from_file_location("filtro_italiano_jarvis", percorso)
    if specifica is None or specifica.loader is None:
        raise RuntimeError("Filtro italiano non disponibile.")
    modulo = module_from_spec(specifica)
    specifica.loader.exec_module(modulo)
    return modulo


@lru_cache(maxsize=1)
def _numeri():
    # I cardinali composti italiani non sono tutti presenti nel dizionario.
    unita = "zero uno due tre quattro cinque sei sette otto nove".split()
    numeri = unita + "dieci undici dodici tredici quattordici quindici sedici diciassette diciotto diciannove".split()
    for decina in "venti trenta quaranta cinquanta sessanta settanta ottanta novanta".split():
        numeri.append(decina)
        for numero, nome in enumerate(unita[1:], 1):
            prefisso = decina[:-1] if numero in (1, 8) else decina
            numeri.append(prefisso + ("tré" if numero == 3 else nome))
    valori = {nome: str(i) for i, nome in enumerate(numeri)}
    valori.update({nome.replace("tré", "tre"): valore for nome, valore in list(valori.items())})
    return valori


def _lettura_meteo(testo):
    """Espansioni per il parlato. Conservare la risposta scritta e i dati del pannello."""
    testo = re.sub(r"\b3B\s+Meteo\b", "tre bi meteo", testo, flags=re.I)
    if not re.search(r"\b(?:meteo|pioggi[ae]|precipitazioni|neve|nevicate)\b", testo, re.I):
        return testo

    def misura(m):
        base = "millimetr" if m[2] == "mm" else "centimetr"
        if m[1] == "1":
            return "un " + base + "o"
        numero = re.sub(r"[,.]", " virgola ", m[1])
        return numero + " " + base + "i"

    testo = re.sub(r"(?<![\w.,])(\d+(?:[.,]\d+)?)\s*(mm|cm)\b", misura, testo)
    return re.sub(r"\bda (-?\d+) a (-?\d+) gradi\b",
                  lambda m: m[0].replace("-", "meno "), testo)


def _prepara(testo):
    testo = archivio_nome.normalizza(testo)
    # La fonte resta nella risposta scritta. La voce legge il contenuto.
    testo = re.sub(r"(?im)(?:\b(?:fonti?|fonte):\s*)?\[FONTE:\s*[^\]]*\]", "", testo)
    testo = re.sub(r"\[([^\]]+)\]\(https?://[^\s)]+\)", r"\1", testo)
    testo = re.sub(r"(?<!\w)(?:/Users/|/home/|/Volumes/|~/)[^\s,;]+", "il percorso indicato", testo)
    testo = re.sub(r"(?<!\w)(?:AIza[0-9A-Za-z_-]{20,}|AQ\.[0-9A-Za-z._-]{20,}|sk-[0-9A-Za-z_-]{15,}|\d{6,}:[A-Za-z0-9_-]{20,})(?!\w)",
                   "il codice riservato", testo)
    testo = re.sub(r"\b[A-Z]{2,8}-\d+\b", "il riferimento indicato", testo)
    testo = re.sub(r"\*\*([^*\n]+)\*\*|__([^_\n]+)__", lambda m: m[1] or m[2], testo)
    testo = re.sub(r"(?<!\*)\*([^*\n]+)\*(?!\*)", r"\1", testo)
    testo = _SOSTITUISCI.sub(lambda m: _TERMINI[m.group().lower()], testo)
    valori = _numeri()
    testo = re.sub(r"\b[^\W\d_]+\b", lambda m: valori.get(m.group().lower(), m.group()), testo)
    # Il filtro generale traduce "file" sempre al singolare. Conservare il numero.
    testo = re.sub(r"\b(\d+) file\b", lambda m: m[1] + (" documento" if int(m[1]) == 1 else " documenti"),
                   testo, flags=re.I)
    return _lettura_meteo(_carica_filtro().prepara(testo))


def _valida(testo):
    filtro = _carica_filtro()
    if not any(c.isalpha() for c in testo) or testo == filtro.AVVISO or _AVVISO_NON_LETTURA.match(testo):
        return False
    # Il filtro valuta il nome del dispositivo attraverso il suo equivalente italiano.
    # La sintesi conserva il nome proprio. Il dizionario generale resta invariato.
    da_verificare = re.sub(r"\bMac\b", "calcolatore", testo)
    # Come per Mac, verificare solo il nome completo. Mai ammettere lettere o sigle isolate.
    da_verificare = re.sub(r"\btre bi meteo\b", "servizio meteo", da_verificare)
    if da_verificare.startswith("Mail inviata Signore,"):
        da_verificare = re.sub(r"^Mail inviata Signore,", "Posta inviata Signore,", da_verificare)
        da_verificare = re.sub(r"\bSMTP\b", "posta", da_verificare)
        da_verificare = re.sub(r"\bPDF\b", "documento", da_verificare)
    from jarvis_vi.voce_sicura import verifica_nomi
    return set(filtro.parole_sconosciute(verifica_nomi(da_verificare))) <= _PAROLE_ITALIANE


def _mantiene_dati(originale, riscritto):
    numeri = r"\d+(?:(?:[,:/.])\d+)*"
    negazioni = r"\b(?:non|mai|nessun[oa]?|senza|neanche|nemmeno|né)\b"
    return (Counter(re.findall(numeri, originale)) == Counter(re.findall(numeri, riscritto))
            and len(re.findall(negazioni, originale, re.I)) == len(re.findall(negazioni, riscritto, re.I)))


def prepara_testo(testo, traduttore=None, *, integrale=False):
    """Normalizza, verifica e, se serve, recupera il testo leggibile senza inventare."""
    from jarvis_vi.voce_sicura import sanitizza
    try:
        pulito = _prepara(sanitizza(testo))
        valida = _valida(pulito)
    except (OSError, RuntimeError, ValueError) as errore:
        # Il canale vocale può ripiegare sul testo, mai scartare silenziosamente un dato.
        raise TestoNonPronunciabile("Risposta da verificare a schermo.") from errore
    if valida:
        return pulito
    if traduttore:
        try:
            riscritto = traduttore(pulito)
            if isinstance(riscritto, str):
                riscritto = _prepara(sanitizza(riscritto))
                if _valida(riscritto) and _mantiene_dati(pulito, riscritto):
                    return riscritto
        except (OSError, RuntimeError, ValueError):
            pass
    if integrale:
        # Qui la voce è l'unica risposta ricevuta. Non scartare frasi o domande.
        raise TestoNonPronunciabile("Occorre conservare il messaggio intero in forma scritta.")
    frasi = re.split(r"(?<=[.!?…])\s+|\n+", pulito)
    leggibili = [frase.strip() for frase in frasi
                if len(re.findall(r"[^\W\d_]+", frase)) >= 3 and _valida(frase.strip())]
    if leggibili:
        return " ".join(leggibili)
    raise TestoNonPronunciabile("Nessuna frase della risposta supera il controllo della lingua.")


def lettura_mac(testo):
    """Una frase non verificabile potrebbe contenere una condizione o un divieto."""
    avviso_lettura = avviso()
    if testo.strip() == avviso_lettura:
        return avviso_lettura
    try:
        return prepara_testo(testo, integrale=True)
    except TestoNonPronunciabile:
        try:
            return prepara_testo(_AVVISO_SCHERMO, integrale=True)
        except TestoNonPronunciabile:
            return _AVVISO_SCHERMO


def filtra(testo, traduttore=None):
    try:
        return prepara_testo(testo, traduttore=traduttore)
    except TestoNonPronunciabile:
        return avviso()


def avviso():
    try:
        return _carica_filtro().AVVISO
    except (OSError, RuntimeError, AttributeError):
        return _AVVISO_RISERVA


@lru_cache(maxsize=24)
def _sintesi(chiave, voce, modello, testo):
    corpo = json.dumps({
        "text": testo,
        "model_id": modello,
        "voice_settings": {"stability": 0.4, "similarity_boost": 0.85},
    }).encode()
    richiesta = Request(
        f"https://api.elevenlabs.io/v1/text-to-speech/{voce}?output_format=pcm_24000",
        data=corpo,
        headers={"xi-api-key": chiave, "Content-Type": "application/json"},
    )
    try:
        with urlopen(richiesta, timeout=25) as risposta:
            pcm = risposta.read()
    except HTTPError as errore:
        try:
            quota = json.load(errore).get("detail", {}).get("status") == "quota_exceeded"
        except (ValueError, AttributeError):
            quota = False
        if quota:
            raise RuntimeError("Quota ElevenLabs esaurita") from None
        raise RuntimeError(f"ElevenLabs non disponibile (HTTP {errore.code})") from None
    if not pcm or len(pcm) % 2:
        raise RuntimeError("ElevenLabs non ha restituito audio PCM valido.")
    return pcm


def pcm(testo):
    global _prossimo_tentativo, _stato
    with _blocco:
        if time.monotonic() < _prossimo_tentativo:
            return None
        try:
            config = json.loads(Path(PERCORSO).expanduser().read_text(encoding="utf-8"))["elevenlabs"]
            chiave, voce = config.get("api_key", ""), config.get("voice_id", "")
            if not chiave or not re.fullmatch(r"[a-zA-Z0-9]+", voce):
                raise RuntimeError("Voce ElevenLabs da configurare")
            audio = _sintesi(chiave, voce, config.get("model_id") or "eleven_multilingual_v2", filtra(testo))
        except (RuntimeError, OSError, ValueError, KeyError) as errore:
            motivo = str(errore) if isinstance(errore, RuntimeError) else "ElevenLabs non disponibile"
            _stato = f"Kokoro · {motivo}"
            _prossimo_tentativo = time.monotonic() + 600
            return None
        _stato = "ElevenLabs"
        return audio
