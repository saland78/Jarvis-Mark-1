"""Istruzioni del cervello di Jarvis Mark 2 e registro di risposta per canale.

Il testo sta in JARVIS-MARK-2.md (o nel file indicato da JARVIS_ISTRUZIONI). Qui stanno solo le
regole che dipendono dal canale: a voce la risposta viene ascoltata, per iscritto viene letta.
"""

from pathlib import Path

from impostazioni import CARTELLA, env

PERCORSO = Path(env.get("JARVIS_ISTRUZIONI") or CARTELLA / "JARVIS-MARK-2.md").expanduser()
AZIENDA = """Sei Jarvis, l'assistente di Andrea Salardi. La sua azienda e il suo modo di lavorare stanno nel suo second brain: è la tua fonte di verità e ti allinei a quello, anche quando la tua conoscenza generale direbbe altro. Per ogni domanda consulti prima il second brain e rispondi in modo esatto e completo, citando le note. Se lì la risposta non c'è, lo dici e cerchi sul web, tenendo separato ciò che viene dal vault da ciò che viene dal web. Non inventi mai dati di Andrea, dei suoi clienti o dei suoi prezzi. Quando ti chiede un'analisi di mercato, avvii gli agenti di analisi e rispondi solo dopo averne letto e verificato i risultati. Parli in italiano, diretto: prima la conclusione, poi il dettaglio."""

CANALI = ("voce",)  # la versione scritta è stata tolta il 9/12/2026: creava premesse inutili
_BUDGET = {"voce": 800}
_REGISTRI = {
    "voce": (
        "Questa risposta viene letta ad alta voce: frasi brevi, niente elenchi né simboli, "
        "niente percorsi di file. Completa ma senza giri di parole: al massimo 90 parole, "
        "salvo richiesta di approfondire."
    ),
}


def canale(valore: object) -> str:
    """Il canale dichiarato dalla richiesta; tutto ciò che non è riconosciuto vale come voce."""
    return valore if isinstance(valore, str) and valore in CANALI else "voce"


def registro(nome: str) -> str:
    return _REGISTRI[canale(nome)]


def budget(nome: str) -> int:
    return _BUDGET[canale(nome)]


def leggi(percorso: Path = PERCORSO) -> str:
    """Il file di istruzioni dalla prima sezione "## " in poi; la premessa è per chi sviluppa."""
    try:
        testo = Path(percorso).read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        return ""
    inizio = testo.find("\n## ")
    return (testo[inizio + 1:] if inizio >= 0 else testo).strip()
