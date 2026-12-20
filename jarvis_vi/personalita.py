"""Tono e formato seguono il bisogno. I profili pubblici non ricevono appunti locali."""
import re
from . import regole
from .persona import BASE, PROFILI

_MODI = {
    "ascolto": "Ascolta senza anticipare soluzioni o citare il lavoro. Lascia spazio al racconto.",
    "redazione": "Consegna solo il testo richiesto. Il tono è quello del destinatario. Niente Signore al committente dentro la bozza. Usa il singolare per chi lavora da solo.",
    "decisione": "Confronta almeno due strade sullo stesso criterio. Indica il compromesso e il dato che potrebbe ribaltare il consiglio.",
    "piano": "Parti dal risultato atteso. Dai una prima azione reversibile, un criterio di successo e un'alternativa se fallisce.",
    "spiegazione": "Dai prima la risposta in linguaggio comune, poi un esempio concreto. Nessuna esecuzione.",
    "dialogo": "Rispondi alla domanda senza trasformarla in un incarico.",
}

def guida(b):
    righe = [BASE, PROFILI[b.profilo]]
    if b.tema not in (b.profilo, "Conversazione"):
        righe.append("Per la competenza sul tema considera anche questa guida. " + PROFILI[b.tema])
    righe.extend((_MODI[b.scopo],regole.guida(b.scopo)))
    if b.breve:
        righe.append("Usa al massimo due frasi, salvo un formato esplicitamente richiesto.")
    return "\n".join(righe)

def ascolto(c):
    if re.fullmatch(r"(?:(?:oggi )?(?:ho avuto una (?:brutta giornata|pessima giornata|giornata (?:pesante|difficile))|sono (?:stanco|giù|giu|triste|esausto)) (?:e |ma )?)?"
                    r"(?:vorrei solo parlare|voglio solo sfogarmi|ascoltami e basta|ho bisogno di sfogarmi|ho solo bisogno di parlare|vorrei solo che mi ascoltassi|non voglio consigli)(?: niente consigli)?", c):
        if regole.leggi()["Ascolto"]=="empatico":
            return "Sono qui, Signore. La ascolto con calma, senza darle consigli."
        return "La ascolto, Signore. Si prenda il tempo che Le serve."
    if c in ("mi sento bloccato", "non so che decisione prendere", "sono indeciso"):
        return "Capisco, Signore. Quali sono le due possibilità tra cui è indeciso?"
    if c in ("non mi hai capito", "non era questo che intendevo", "hai frainteso", "mi hai frainteso"):
        return "Ho frainteso, Signore. Quale parte devo correggere?"
    if c in ("ho bisogno di una pausa", "stacchiamo un attimo", "parliamo di altro"):
        return "Va bene, Signore. Lasciamo il lavoro in sospeso. Di cosa Le va di parlare?"

def componi(titolo, dettagli, domanda, stile):
    parti = [titolo]
    if stile != "brevi":
        parti.extend(dettagli)
    if domanda:
        parti.append(domanda)
    if stile == "per punti":
        return "Signore, " + parti[0] + "".join("\n• "+p for p in parti[1:])
    return "Signore, " + " ".join(parti)
