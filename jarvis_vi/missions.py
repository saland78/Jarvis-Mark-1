"""Raccolta dei vincoli prima del lavoro dei quattro specialisti."""
import re
import azienda
import brief_mercato

def continua(env, testo, c, turno, cerca, annuncia):
    # Una nuova attività esplicita non compila una risposta attesa dal mercato.
    nuova=re.match(r"^(?:(?:mi|puoi|potresti|vorrei|voglio|un|una|il|la|fai|fammi|fare|prepara|preparare) )*"
                   r"(?:preventivo|bozza|fascicolo|promemoria|analisi di mercato|appuntamento)\b",c)
    if not nuova and brief_mercato.attivo(turno):
        risultato=azienda.continua_analisi(env,testo,turno,cerca,annuncia)
        if risultato is not None:
            return risultato
