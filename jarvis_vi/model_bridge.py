"""Generazione pubblica autorizzata. Nessun accesso al database conversazionale."""
import diagnostica
import azienda
import fornitori

def pubblico(env, messaggio):
    if azienda.riservata(env, messaggio):
        return "Signore, non trovo il dato nelle fonti locali. Quale nota o documento devo consultare?"
    token = fornitori.chiave("groq", env)
    if not token:
        return None
    diagnostica.segna(strumento="Groq", fallback="")
    try:
        with diagnostica.cronometra("inferenza"):
            return fornitori.groq(messaggio, token)
    except (OSError, KeyError, ValueError, IndexError, TypeError) as errore:
        diagnostica.segna(esito_strumento="non disponibile")
        if getattr(errore, "code", None) == 429:
            return "Ho raggiunto il limite di Groq. Riprovi più tardi."
        return "Groq non ha risposto. I comandi locali restano disponibili."
