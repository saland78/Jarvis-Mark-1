"""Collaudo live su 8774 con copie locali e sole letture o bozze. Nessun servizio in ascolto esterno."""

import os
import sys
import time
from pathlib import Path
from unittest.mock import patch

import dettatura_locale
import intenti_stt
import server
from banco_voce.misura import tipo
from banco_voce.registratore import avvia
from banco_voce.riproduci import esegui


def vietato(*_a, **_k):
    raise AssertionError("Servizio escluso dal banco")


def prova(audio):
    start = time.monotonic()
    try:
        testo = dettatura_locale.trascrivi(audio, tipo(audio))
    except dettatura_locale.ErroreDettatura:
        return dict(trascritto="", intento="nessuno", azione="Voce non riconosciuta")
    ms = round((time.monotonic() - start) * 1000)
    d = intenti_stt.interpreta(testo)
    rilevato = esegui(testo, lambda _: d)
    esito = rilevato["capito"]
    azione = "Nessuna operazione"
    if esito in (
        "bozza",
        "ripresa",
        "breve",
        "aggiunta",
        "elenco",
        "saluto",
        "archivio",
        "ricerca",
        "blocco",
        "dubbio",
    ):
        with patch.object(intenti_stt, "interpreta", return_value=d):
            try:
                risposta, extra = server.risposta_pannello(testo, dict(dettato=True))
                azione = extra.get("dati_pannello", {}).get("testo") or risposta
            except Exception as errore:
                azione = "Operazione interrotta · " + type(errore).__name__
                esito = "errore"
    return dict(
        trascritto=testo,
        intento=esito,
        azione=azione,
        ms=ms,
        totale_ms=round((time.monotonic() - start) * 1000),
    )


def main():
    os.umask(0o077)
    root = Path(sys.argv[1]).resolve()
    root.mkdir(exist_ok=True, parents=True, mode=0o700)
    vault = root / "Vault"
    vault.mkdir(exist_ok=True)
    (vault / "scheda-prova.md").write_text("Scheda dimostrativa locale. Nessuna comunicazione.")
    server.env = dict(
        JARVIS_MARK_III_CRONOLOGIA=str(root / "memoria.sqlite3"),
        JARVIS_PERSONALE="1",
        JARVIS_VAULT_LETTURA=str(vault),
        JARVIS_OBSIDIAN_VAULT=str(vault),
        JARVIS_AREA_LETTURA=str(root),
    )
    server.PERSONALE = True
    server.MARK_V = True
    server.PORTA = 8774
    server._ragiona = server.chiedi = server._ricerca_locale = server.canale_whatsapp.invia = vietato
    server.operazioni_mac.gestisci = lambda *_a, **_k: None
    avvia(root, Path(sys.argv[2]), prova)


if __name__ == "__main__":
    main()
