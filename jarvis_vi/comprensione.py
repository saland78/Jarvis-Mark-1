"""Classifica lo scopo e l'argomento separatamente. Nessuna facoltà di esecuzione."""
from dataclasses import dataclass
import re
from fonti_vault import norm

@dataclass(frozen=True)
class Bisogno:
    scopo: str
    tema: str
    profilo: str
    breve: bool = False

_TEMI = (
    ("Musica", r"musica|musicale|canzone|brano|ritornello|melodia|testo musicale"),
    ("Editoria", r"libro|libri|romanzo|kdp|editoria|manoscritto"),
    ("SEO", r"seo|geo|core web vitals|indicizzazione|posizionamento organico"),
    ("Sviluppo", r"codice|python|fastapi|react|javascript|php|debug|plugin|database|architettura|api|wordpress|gestionale|saas|automazion[ei]|full stack"),
    ("Commerciale", r"lead|prospect|acquisi(?:re|zione) clienti|nuovi clienti|outreach|strutture ricettive"),
    ("Strategia", r"margine|redditivita|conviene|pricing|preventivo|ore fatturabili|priorita|fatturato|ricavi"),
    ("Testi", r"copy|landing page|slogan|newsletter|email commerciale|copywriting"),
)
_ASCOLTO = re.compile(r"\b(?:vorrei solo parlare|ascoltami e basta|ho bisogno di sfogarmi|voglio solo sfogarmi|ho solo bisogno di parlare|senza darmi consigli)\b")
_FORMATO = re.compile(r"\b(?:scriv\w*|prepar\w*|cre\w*|redigi|propon\w*|voglio|vorrei|fammi|mi serve|dammi)\b.{0,50}\b(?:slogan|newsletter|landing page|e mail|mail|email|articolo|post|didascalia|testo per|copy|messaggio|lettera)\b")

def analizza(testo):
    frase = norm(testo)
    # "non X, ma Y" e correzioni esplicite. Non riscrivere il comando utente.
    c = re.split(r"\b(?:anzi|intendevo|volevo dire)\b", frase)[-1].strip()
    if c.startswith("non "):
        c = re.split(r"\b(?:ma|invece|(?=spiegami|scrivi|voglio sapere|dimmi))\b", c, maxsplit=1)[-1].strip()
    breve = bool(re.search(r"\b(?:in breve|sintetico|in due parole|risposta breve)\b", c))
    if _ASCOLTO.search(c) and not _FORMATO.search(c):
        return Bisogno("ascolto", "Conversazione", "Conversazione", breve)
    tema = next((nome for nome, parole in _TEMI if re.search(r"\b(?:"+parole+r")\b", c)), "Conversazione")
    if _FORMATO.search(c) and not c.startswith(("non ", "come ", "perche ", "spiegami ")):
        return Bisogno("redazione", tema, "Testi", breve)
    if re.search(r"\b(?:scegliere|conviene|meglio|confronta|alternative|pro e contro|dovrei|cosa consigli)\b", c):
        return Bisogno("decisione", tema, "Strategia", breve)
    if re.search(r"\b(?:organizza|pianifica|piano di lavoro|strategia|piano per|come faccio a)\b", c):
        return Bisogno("piano", tema, tema, breve)
    if re.search(r"\b(?:spiega\w*|cosa significa|che cos e|come funziona|perche)\b", c):
        return Bisogno("spiegazione", tema, tema, breve)
    return Bisogno("dialogo", tema, tema, breve)
