"""Comandi vocali di attivazione, condivisi dalla pagina, dal Mac e da Telegram."""
import re
import unicodedata

FRASI = (
    "jarvis sveglia", "jarvis avvio", "buongiorno jarvis",
    "sveglia jarvis", "svegliati jarvis", "jarvis sei sveglio",
)
_NOMI = re.compile(r"\b(?:giarvis|jervis|gervis|garvis|yarvis|giarvi|jarvi)\b")


def _normalizza(testo):
    parole = unicodedata.normalize("NFD", testo.casefold())
    parole = "".join(c for c in parole if not unicodedata.combining(c))
    parole = " ".join(re.sub(r"[^a-z\s]", " ", parole).split())
    return _NOMI.sub("jarvis", parole).replace("buon giorno", "buongiorno")


def riconosci(testo):
    if _normalizza(testo) in FRASI:
        return True
    import lessico_stt
    richiamo = " ".join(re.findall(r"\w+", testo.casefold()))
    return richiamo in ("ciao jarvis", "jarvis") and any(
        richiamo == t.casefold() for t in lessico_stt.termini()
    )


# Il riconoscitore libero a volte scambia il nome o la parola «sveglia».
# Queste forme contano soltanto se il riconoscitore con grammatica le conferma.
_DUBBIE = {
    "jarvis villa": "jarvis sveglia",
    "disk villa": "jarvis sveglia",
    "buongiorno harris": "buongiorno jarvis",
    "buongiorno aris": "buongiorno jarvis",
}
GRAMMATICA = (*FRASI, "buongiorno harris", "[unk]")


def possibile(testo):
    return _normalizza(testo) in _DUBBIE


def conferma(testo, riconoscimento_mirato):
    previsto = _DUBBIE.get(_normalizza(testo))
    mirato = _normalizza(riconoscimento_mirato)
    if previsto and previsto == _DUBBIE.get(mirato, mirato):
        return previsto
    return testo
