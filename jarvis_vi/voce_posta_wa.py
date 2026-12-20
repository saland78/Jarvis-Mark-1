"""Richieste di lettura vocale, senza inviare testo ai sintetizzatori esterni."""
import re
from . import regole
from . import lettura_posta_wa as lettura

_AUDIO = re.compile(r"\b(?:a voce|ad alta voce|vocalmente|in (?:un )?(?:audio|vocale)|(?:con |come )?(?:un )?messaggio vocale|con (?:un )?vocale|in formato (?:audio|vocale)|in voce)\b")
_SCRITTO = re.compile(r"\b(?:per iscritto|in testo|solo testo|senza (?:audio|voce)|non a voce)\b")
def richiesta(c, dettato):
    c = lettura.norm(c)
    scritto = _SCRITTO.search(c)
    audio = not scritto and bool(dettato or _AUDIO.search(c))
    c = " ".join(_AUDIO.sub(" ",_SCRITTO.sub(" ",c)).split())
    c = re.sub(r"^(?:mandami|inviami|fammi sentire)(?: con| la lettura di)? ", "leggimi ",c) if audio else c
    return c, audio

def parlato(testo, stato):
    import voce_scelta
    if regole.piano().riservata or not stato:
        return None
    def ammissibile(s):
        try:
            voce_scelta.prepara_testo(s, integrale=True)
            return True
        except (ValueError,RuntimeError,OSError):
            return False
    testo = re.sub(r"\bmail\b", "email", testo, flags=re.I)
    if stato.get("scelta") is None and stato.get("lista"):
        # Niente lettura di un indirizzo o di un titolo troncato.
        voci = []
        for riga in testo.splitlines()[1:-1]:
            if " · " not in riga:
                return None
            titolo = riga.split(" · ",1)[1]
            if "…" in titolo or not ammissibile(titolo):
                return None
            voci.append(riga.split(".")[0]+". "+titolo+".")
        if not voci:
            return None
        testo = " ".join([testo.splitlines()[0],*voci,"Quale vuole approfondire?"])
    if "@" in testo or re.search(r"https?://|www\.|…",testo):
        return None
    t = re.sub(r"^email (\d+) · ",r"Messaggio numero \1. ",testo)
    t = t.replace("Dal testo · ","").replace("Dall’anteprima · ","Dall’anteprima. ")
    t = re.sub(r"[«»]", "", t).replace(" · ", ". ").replace("\n",". ")
    t = re.sub(r"\.{2,}",".",t)
    if len(t)<1250 and ammissibile(t):
        return t
    if ". Dall’anteprima. " in t:
        estratto = "Dall’anteprima. "+t.split(". Dall’anteprima. ",1)[1]
        if ammissibile(estratto):
            return estratto
    return None
