"""Anteprime di memoria temporanee, confermabili dalla stessa conversazione."""

import re
import secrets
import threading
import time
from dataclasses import dataclass

import comprensione

_DURATA = 300
_MASSIMO = 128
_LUNGHEZZA = 400
_SI = {"sì", "si", "sì confermo", "si confermo", "confermo", "confermo la proposta"}
_NO = {"no", "no grazie", "annulla", "annulla la proposta", "non salvare"}
_VOCE = r"(?P<voce>(?:la )?decisione|(?:il )?(?:prossimo )?passo)"
_UNA_VOCE = re.compile(
    r"(?:s[iì] )?(?:(?:conferma|confermo|salva) (?:(?:solo|soltanto) )?|(?:solo|soltanto) )" + _VOCE,
)
_CORREZIONE = re.compile(
    r"^\s*(?:(?:jarvis|giarvis|gervis)[\s,.:;!?-]+)?(?:no[,\s]+)?"
    r"(?:correggi|modifica|cambia|sostituisci)\s+" + _VOCE + r"\b", re.I,
)
_INTRO_TESTO = re.compile(r"^(?:[,:]\s*|(?:in|con|così)\b\s*)", re.I)
_IPOTESI = re.compile(
    r"\b(?:forse|potremmo|potrei|valutiamo se|non (?:ho|abbiamo) (?:deciso|scelto|concordato))\b|^se\b", re.I,
)
_SCELTA = re.compile(
    r"\b(?:teniamo|manteniamo|scegliamo|confermiamo|abbiamo (?:deciso|scelto|concordato))\b", re.I,
)
_PASSAGGIO = r"(?:come (?:prima|prossima) cosa|per prima cosa|il prossimo passo (?:è|sarà))"
_SEPARA = re.compile(r"(?<=[.!?;])\s+|\s+(?:e\s+)?(?=" + _PASSAGGIO + r"\b)", re.I)
_AZIONE_SUCCESSIVA = re.compile(r"^" + _PASSAGGIO + r"[\s,:]+(?!(?:ho|abbiamo|avevo|avevamo|sono|siamo)\b)", re.I)


@dataclass(frozen=True)
class Proposta:
    scade: float
    archivio: str
    progetto: int
    decisione: str
    passo: str


_attesa = {}
_blocco = threading.Lock()


def segmenti(testo):
    return _SEPARA.split(" ".join(testo.split()))


def citazione(frasi, estratto):
    """Accetta un estratto letterale del messaggio, ai confini delle parole."""
    valore = " ".join(estratto.split()).strip("«»\"")
    if not valore or len(valore) > _LUNGHEZZA:
        return ""
    for frase in frasi:
        trovato = re.search(r"(?<!\w)" + re.escape(valore) + r"(?!\w)", frase, re.I)
        if trovato and not re.search(r"\bnon\s+$", frase[:trovato.start()], re.I):
            return trovato[0]
    return ""


def ricava(testo, analisi):
    frasi = [f for f in segmenti(testo) if f and not f.endswith("?") and not _IPOTESI.search(f)]
    decisione = citazione(frasi, analisi.get("decisione", ""))
    passo = citazione(frasi, analisi.get("passo", ""))
    if not decisione:
        decisione = next((f for f in frasi if len(f) <= _LUNGHEZZA and _SCELTA.search(f)), "")
    if not passo:
        passo = next((f for f in frasi if len(f) <= _LUNGHEZZA and _AZIONE_SUCCESSIVA.search(f)), "")
    return decisione, passo


def proponi(archivio, progetto, decisione="", passo="", risposta=""):
    if not (decisione or passo):
        return risposta, {}
    adesso = time.monotonic()
    token = secrets.token_urlsafe(24)
    proposta = Proposta(adesso + _DURATA, str(archivio), progetto["id"], decisione, passo)
    with _blocco:
        for scaduto in [k for k, voce in _attesa.items() if voce.scade <= adesso]:
            del _attesa[scaduto]
        if len(_attesa) >= _MASSIMO:
            del _attesa[next(iter(_attesa))]
        _attesa[token] = proposta
    righe = []
    lettura = []
    if decisione:
        righe.extend(["Decisione", decisione, ""])
        lettura.append("Decisione proposta. " + decisione.rstrip(".") + ".")
    if passo:
        righe.extend(["Prossimo passo", passo, ""])
        lettura.append("Prossimo passo proposto. " + passo.rstrip(".") + ".")
    if decisione and passo:
        righe.extend([
            "Dica «sì», «no», «conferma solo la decisione» o «conferma solo il prossimo passo».",
            "Per modificare una voce, dica «Correggi la decisione» o «Correggi il prossimo passo» e il nuovo testo.",
        ])
        istruzioni = "Dica sì oppure no, o confermi solo la decisione o il prossimo passo."
    else:
        nome = "la decisione" if decisione else "il prossimo passo"
        righe.append(f"Per modificare il testo, dica «Correggi {nome}» e il nuovo testo.")
        istruzioni = "Vuole salvare questa proposta? Dica sì oppure no."
    voce = " ".join(filter(None, [risposta, *lettura, istruzioni]))
    return voce, {
        "pannello": "lettura",
        "dati_pannello": {"titolo": f'Proposta per {progetto["nome"]}', "testo": "\n".join(righe).strip()},
        "proposta_progetto_id": token,
    }


def gestisci(token, messaggio, memoria, progetto):
    comando = comprensione.parole(messaggio)
    parziale = _UNA_VOCE.fullmatch(comando)
    correzione = _CORREZIONE.match(messaggio)
    if isinstance(token, str) and token:
        with _blocco:
            proposta = _attesa.pop(token, None)
    elif parziale or correzione or comando == "confermo la proposta":
        proposta = None
    else:
        return None
    if not (parziale or correzione or comando in _SI | _NO):
        return None
    if (
        proposta is None or proposta.scade <= time.monotonic() or progetto is None
        or proposta.archivio != str(memoria.destinazione) or proposta.progetto != progetto["id"]
    ):
        return "Non c'è una proposta da confermare in questa conversazione.", {}
    if comando in _NO:
        return "Ho scartato la proposta.", {}

    decisione, passo = proposta.decisione, proposta.passo
    singola = parziale or correzione
    if singola:
        scegli_decisione = singola["voce"].casefold().endswith("decisione")
        if not (decisione if scegli_decisione else passo):
            return proponi(memoria.destinazione, progetto, decisione, passo,
                           "Quella voce non è presente in questa anteprima.")
    if correzione:
        nuovo = _INTRO_TESTO.sub("", messaggio[correzione.end():].strip()).strip()
        if len(nuovo) > _LUNGHEZZA or not any(c.isalnum() for c in nuovo):
            return proponi(memoria.destinazione, progetto, decisione, passo,
                           "Mi dica il nuovo testo della voce, in un massimo di 400 caratteri.")
        if scegli_decisione:
            decisione = nuovo
        else:
            passo = nuovo
        return proponi(memoria.destinazione, progetto, decisione, passo,
                       "Ho aggiornato l'anteprima.")

    da_salvare = (decisione, passo)
    if parziale:
        da_salvare = (decisione, "") if scegli_decisione else ("", passo)
    if not memoria.salva_conferma(proposta.progetto, *da_salvare):
        return "Il progetto attivo è cambiato. Mi ripeta la proposta in quel progetto.", {}
    if all(da_salvare):
        return "Ho registrato la decisione e il prossimo passo.", {}
    ambito = "la decisione" if da_salvare[0] else "il prossimo passo"
    if parziale and decisione and passo:
        resto = ("", passo) if scegli_decisione else (decisione, "")
        return proponi(memoria.destinazione, progetto, *resto,
                       risposta=f"Ho registrato {ambito}. L'altra voce è ancora in anteprima.")
    return f"Ho registrato {ambito}.", {}
