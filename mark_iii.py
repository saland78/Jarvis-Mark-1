"""Comandi sperimentali Mark III. I modelli scelgono strumenti, il Mac li esegue."""

import os
import re
import threading
import time
from pathlib import Path

import comprensione
import fascicoli
import lettura_progetti
import ollama_locale

_COMANDO = re.compile(
    r"^(?:(?:jarvis|giarvis)[\s,.:;!?-]+)?"
    r"(?:(?:modalit[àa]\s+)?(?P<modo>diagnostica|workshop|briefing)|mark[\s-]+(?:iii|tre|3))"
    r"\b[\s,.:;!?-]*(?P<domanda>.*)$",
    re.IGNORECASE | re.DOTALL,
)
_ARCHIVIO = re.compile(r"\b(?:archivio|banca dati|obsidian|second brain|vault)\b")
_OLLAMA = re.compile(r"\b(?:ollama|modello locale|motore locale)\b")
_CERCA = re.compile(r"\b(?:cerc\w*|trov\w*|mostr\w*|legg\w*|apr\w*|consult\w*|dimm\w*|ved\w*)\b")
_FASCICOLO = re.compile(r"\b(?:fascicol[oi]|preventiv[oi]|anagrafica|scheda cliente)\b")
_STATO = re.compile(r"\b(?:stat[oi]|diagnosi|telemetria|servizi|raggiungibile|attivo|funziona)\b")
_VERIFICA = re.compile(r"\b(?:controll\w*|verific\w*)\b")
_ISTRUZIONI = (
    "Sei Jarvis Mark III. Scegli un solo strumento in base alla richiesta. "
    "Usa stato_servizi per verificare la disponibilità, cerca_fascicolo per leggere o trovare "
    "un fascicolo. Il Mac usa la richiesta originale e legge solo nelle aree abilitate. "
    "Chiama lo strumento senza argomenti e senza testo aggiuntivo."
)
_REGISTRO = {
    "diagnostica": "Verifica lo stato richiesto.",
    "workshop": "Individua il materiale di lavoro richiesto.",
    "briefing": "Individua la fonte del riepilogo richiesto.",
}
_STRUMENTI = (
    {
        "name": "stato_servizi",
        "description": "Verifica lo stato di un servizio locale indicato nella richiesta.",
        "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "cerca_fascicolo",
        "description": "Cerca o consulta in sola lettura un fascicolo locale indicato nella richiesta.",
        "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
    },
)
_ATTESA_OLLAMA = 5.0
_PAUSA_OLLAMA = 45.0
_turno_ollama = threading.Lock()
_prossimo_tentativo = 0.0


def _seleziona(modo, domanda, strumento, richiesta_neutra, modello, haiku):
    global _prossimo_tentativo
    if not modello:
        return "Comandi locali"
    sistema = _ISTRUZIONI + " " + _REGISTRO[modo]
    if (haiku is not None or ollama_locale.modello_installato(modello)) and _turno_ollama.acquire(blocking=False):
        try:
            if time.monotonic() >= _prossimo_tentativo:
                try:
                    scelta = ollama_locale.scegli_strumento(modello, sistema, domanda, _STRUMENTI, _ATTESA_OLLAMA)
                except OSError:
                    _prossimo_tentativo = time.monotonic() + _PAUSA_OLLAMA
                else:
                    if scelta == strumento:
                        return "Ollama"
        finally:
            _turno_ollama.release()
    # Il ripiego riceve esclusivamente una descrizione predefinita. Il nome chiesto,
    # i percorsi e l'esito della lettura restano fuori dalle chiamate ai modelli cloud.
    if haiku and haiku(sistema, richiesta_neutra, _STRUMENTI) == strumento:
        return "Claude Haiku"
    return "Comandi locali"


def _richiesta(modo, testo):
    if fascicoli.richiesta_locale(testo) or (_FASCICOLO.search(testo) and _CERCA.search(testo)):
        return "cerca_fascicolo", None
    if modo != "workshop" and (modo == "diagnostica" or _STATO.search(testo) or _VERIFICA.search(testo)):
        if _ARCHIVIO.search(testo):
            return "stato_servizi", "archivio"
        if _OLLAMA.search(testo):
            return "stato_servizi", "ollama"
        if _STATO.search(testo):
            return "stato_servizi", "tutti"
    return None, None


def _archivio_leggibile(radici):
    archivio = next((radice for area, radice in radici if area == "Second Brain"), None)
    if archivio:
        try:
            with os.scandir(Path(archivio).expanduser()):
                return True
        except OSError:
            return False
    return False


def _stato(radici, modello, servizio):
    esiti = []
    if servizio in ("archivio", "tutti"):
        if _archivio_leggibile(radici):
            esiti.append("La Banca dati è raggiungibile in sola lettura.")
            if servizio == "archivio":
                esiti.append("Vuole che cerchi un fascicolo?")
        else:
            esiti.append("La Banca dati non è raggiungibile con la configurazione attuale.")
    if servizio in ("ollama", "tutti"):
        esiti.append("Ollama risponde e il modello locale è disponibile." if ollama_locale.disponibile(modello)
                     else "Il modello locale non risulta disponibile su Ollama.")
    risposta = " ".join(esiti)
    return risposta, {
        "pannello": "lettura",
        "dati_pannello": {"titolo": "Diagnostica Mark III", "testo": risposta + "\n\nFonte: verifica diretta sul Mac."},
    }


def _cerca(domanda, radici, token):
    esito = fascicoli.consulta(domanda, radici, token)
    if esito is not None:
        return esito
    lettura = lettura_progetti.rispondi(domanda, radici)
    if lettura is not None:
        risposta, dettagli = lettura
        return risposta, {"pannello": "lettura", "dati_pannello": dettagli}
    return "Non ho individuato un fascicolo nelle cartelle abilitate. Mi dica il nome esatto.", {}


def rispondi(testo, radici, token, *, modello, haiku, solo_strumenti=False):
    comando = _COMANDO.fullmatch(testo.strip())
    if comando is None:
        return None
    modo = (comando["modo"] or "briefing").lower()
    domanda = comando["domanda"]
    strumento, servizio = _richiesta(modo, comprensione.parole(domanda))
    if not strumento or len(domanda) > 600:
        if solo_strumenti:
            return None
        return "Mark III può verificare lo stato locale e consultare i fascicoli. Mi dica il servizio o il nome.", {}

    richiesta_neutra = ("Verifica la disponibilità di un servizio locale." if servizio
                        else "Cerca in sola lettura un fascicolo locale il cui nome è riservato.")
    motore = _seleziona(modo, domanda, strumento, richiesta_neutra, modello, haiku)
    if servizio:
        risposta, extra = _stato(radici, modello, servizio)
    else:
        risposta, extra = _cerca(domanda, radici, token)
    return risposta, {**extra, "mark_iii": {"modalita": modo, "strumento": strumento, "motore": motore}}
