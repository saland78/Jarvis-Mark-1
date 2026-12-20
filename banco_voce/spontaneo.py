"""Prova spontanea su loopback. Il server di prova usa la memoria in una directory privata."""

import json
import os
import sys
import time
from pathlib import Path
from unittest.mock import Mock

import avvio_stt
import diagnostica
import server
from banco_voce.misura import tipo
from banco_voce.registratore import avvia
from impostazioni import env


class Escluso(Exception):
    pass


def vietato(*_a, **_k):
    raise Escluso


def configura(cartella):
    avvio_stt.configura(Path.cwd())
    server.env = {
        k: env[k]
        for k in (
            "JARVIS_PERSONALE",
            "JARVIS_CITTA_METEO",
            "JARVIS_PAESE_METEO",
            "JARVIS_VAULT_LETTURA",
            "JARVIS_AREA_LETTURA",
            "JARVIS_OBSIDIAN_VAULT",
        )
        if k in env
    }
    server.env.update(JARVIS_MARK_III_CRONOLOGIA=str(cartella / "prove.sqlite3"))
    diagnostica.configura({})
    server.PORTA = 8774
    server.MARK_V = Mock(rispondi=Mock(return_value=None))
    server.PERSONALE = True
    server.operazioni_mac.gestisci = lambda *_a, **_k: None
    server._ricerca_locale = server.chiedi = server._ragiona = server.prova_groq = server.prova_gemini = (
        vietato
    )
    server.canale_whatsapp.invia = server.invia_telegram = server.direzione.sviluppo.esegui = (
        server.commerciale.fonti.cerca
    ) = vietato
    server.lingua_jarvis.intento_archivio = vietato
    # Sono disponibili le stesse letture di agenda e posta e la ricerca pubblica
    # a termini fissi. Le credenziali dei servizi di invio non entrano nella prova.
    server.diario_jarvis.registra = vietato


def prova(audio):
    start = time.monotonic()
    testo = ""
    try:
        testo = server.dettatura_locale.trascrivi(audio, tipo(audio))
        ms = round(1000 * (time.monotonic() - start))
        r, d = server.risposta_pannello(testo, {"dettato": True}, salva_consultazione=True)
        pannello = d.get("dati_pannello") or {}
        fonte = pannello.get("fonte", "") or pannello.get("percorso", "")
        if d.get("fonte_pubblica"):
            fonte = d["fonte_pubblica"]
        return dict(
            trascritto=testo,
            intento=(diagnostica.ultima() or {}).get("intento", "locale"),
            azione=r,
            dettaglio=pannello.get("testo", "")[:1500] if d.get("pannello")=="lettura" and not pannello.get("percorso") else "",
            fonte=fonte,
            ms=ms,
            totale_ms=round(1000 * (time.monotonic() - start)),
        )
    except Escluso:
        return dict(
            trascritto=testo,
            intento="fuori prova",
            azione="Questo servizio è disattivato nel banco di prova.",
        )
    except Exception as e:
        return dict(trascritto=testo, intento="errore", azione="Richiesta interrotta · " + type(e).__name__)


if __name__ == "__main__":
    os.umask(0o077)
    root = Path(sys.argv[1]).resolve()
    root.mkdir(exist_ok=True, mode=0o700, parents=True)
    file = root / "libera.json"
    file.write_text(json.dumps([{"testo": "Parla liberamente"} for _ in range(6)]))
    configura(root)
    print(os.getpid(), flush=True)
    avvia(root, file, prova)
