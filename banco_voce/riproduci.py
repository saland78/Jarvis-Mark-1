"""Riproduzione senza effetti esterni. Mai eseguire un comando libero del corpus."""

import re
import tempfile
import time
from pathlib import Path
from unittest.mock import patch


def esegui(grezzo, correttore=None):
    import archivio_note
    import direzione
    import lingua_jarvis
    import normalizzazione_voce
    import server
    import vi_dialoghi
    from comprensione import parole

    t = time.perf_counter()

    def fine(intento, azione):
        return dict(capito=intento, azione=azione, router_ms=round((time.perf_counter() - t) * 1000))

    testo = grezzo
    if correttore:
        decisione = correttore(grezzo)
        if decisione.domanda:
            return fine("dubbio", decisione.domanda)
        testo = decisione.testo
    if not testo:
        return fine("nessuno", "Nessun testo")
    normalizzato = normalizzazione_voce.normalizza(testo, voce=True).normalizzato
    frase = lingua_jarvis.interpreta(normalizzato)
    c = parole(lingua_jarvis.senza_saluto(frase))
    if re.search(r"\b(?:invia\w*|mand[ai]\w*|spedisc\w*|cancella|elimina|esegui|conferma|confermo)\b", c):
        return fine("blocco", "Nessun invio o esecuzione")
    if lingua_jarvis.cortesia(frase):
        return fine("saluto", "Saluto")
    if c == "accesso al second brain":
        return fine("archivio", "Verifica accesso locale")
    q = archivio_note.argomento(c)
    if q:
        return fine("ricerca", "Ricerca locale · " + q)
    if re.fullmatch(r"(?:analizza|controlla) (?:il )?(?:mio )?mac", c):
        return fine("mac", "Diagnostica simulata")
    if server.calendario_jarvis.richiesta_personale(c):
        return fine("agenda", "Agenda simulata")
    if re.search(r"\b(?:meteo|che tempo fa)\b", c):
        return fine("meteo", "Meteo simulato")
    with tempfile.TemporaryDirectory() as d:
        db = str(Path(d) / "db")

        def vietato(*_a, **_k):
            raise AssertionError("Uscita disabilitata")

        def risposta(s):
            dati = dict(dettato=True, canale="whatsapp")
            spazio = vi_dialoghi.apri(db, dati)
            r = vi_dialoghi.gestisci(db, spazio, s, dati)
            if r is None and direzione._RICHIESTA_MAIL.match(parole(lingua_jarvis.senza_saluto(s))):
                r = direzione.gestisci(s, dati, db, None, {}, False, vietato, vietato)
            if r:
                vi_dialoghi.salva(db, vi_dialoghi.evento(spazio, s, r[0], r[1], dati))
            return dati, r

        with (
            patch.object(direzione, "_SESSIONI", {}),
            patch.object(direzione.sviluppo, "esegui", side_effect=vietato),
        ):
            if direzione._RICHIESTA_MAIL.match(c):
                dati, r = risposta(frase)
                if dati.get("_bozza"):
                    return fine("bozza", dati["_bozza"])
            else:
                risposta("Prepara una mail per un ristorante")
                dati, r = risposta(frase)
                if dati.get("_revisione"):
                    return fine("breve" if c in vi_dialoghi._BREVE else "aggiunta", dati["_bozza"])
                if dati.get("_selezione"):
                    return fine("ripresa", r[1]["dati_pannello"]["testo"])
                if r and r[1].get("dati_pannello", {}).get("titolo") == "Archivio locale":
                    return fine("elenco", "Elenco locale")
    return fine("altro", "Nessuna azione nel banco")
