"""Preventivi. Il modello editoriale viene selezionato dal Second Brain."""
from pathlib import Path
import re
import fonti_vault as fonti
from .assist import PREVENTIVI

def preventivo(env, testo, turno):
    import preventivi_vault
    if env.get("JARVIS_BANCA_PRIORITARIA")=="1" and (
        (turno.get("dialogo") or {}).get("tipo") in PREVENTIVI.tipi or
        re.search(r"\b(?:preventivo|progetto seo)\b",fonti.norm(testo))):
        try:
            root=fonti.radice(env)
            indici=fonti.guida(root,fonti.termini(testo)|{"preventivi","preventivo"})
        except (OSError,ValueError):
            return "Signore, non riesco a verificare la guida del Second Brain per il preventivo.",{}
        # I percorsi selezionati restano locali. Il catalogo applica i controlli sui prezzi.
        turno["_guide_preventivo"]=tuple(indici)
    return preventivi_vault.gestisci(env,testo,turno)
