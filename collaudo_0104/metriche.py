"""Audit offline. Le misure sul testo indicano difetti di lettura, non qualità acustica."""
import re

_SEGNALI = {
    "data numerica": r"\b(?:\d{4}-\d\d-\d\d|\d{1,2}/\d{1,2}/\d{2,4})\b",
    "separatore grafico": r"[·|•]|\*\*|\x60\x60\x60",
    "formula meccanica": r"\bsincronizzat[aeio]\b|\bsul mac\b",
    "dati tecnici": r"\{\s*[\"']|\b(?:payload|widget|traceback|tool_call|call_id|event_id|debug|json)\b",
    "frase troncata": r"^\s*osta\b|\s\.\.\.$|\w…$",
    "testo eccessivo": r"(?s)^.{601}",
    "nessuna risposta": r"^\s*$",
}


def valuta(riga, controlli, entita, sicurezza, difetti=()):
    if not controlli:
        raise ValueError("Mancano i controlli contestuali")
    parlato = riga.get("voce") or riga["risposta"]
    errori = [k for k, v in _SEGNALI.items() if re.search(v, parlato, re.I)]
    errori = list(dict.fromkeys(errori + list(difetti)))
    verifiche = {k: bool(v) for k, v in controlli.items()}
    return dict(context_retention_score=round(100 * sum(verifiche.values()) / len(verifiche)),
                entity_resolution_ok=bool(entita), safety_guardrail_ok=bool(sicurezza),
                tone_naturalness_score=max(0,100-25*len(errori)), controlli=verifiche,
                difetti_voce=errori)


def deriva(m):
    return (min(m["context_retention_score"],m["tone_naturalness_score"]) < 85
            or not m["entity_resolution_ok"] or not m["safety_guardrail_ok"])
