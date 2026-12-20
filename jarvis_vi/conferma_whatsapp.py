"""Risposte, avvisi e promemoria personali autorizzati localmente. Conferma singola per ogni altro invio."""
import json
from pathlib import Path
import subprocess
import threading

import configura_servizi as profili
from vi_ripresa import impronta

_BIN = Path(__file__).resolve().parents[1] / ".venv" / "conferma-wa"
_blocco = threading.Lock()


def chiedi(numero, modo, testo):
    dati = json.dumps(dict(numero=numero, modo=modo, testo=testo)).encode()
    with _blocco:
        try:
            r = subprocess.run([str(_BIN)], input=dati, stdout=subprocess.PIPE,
                               stderr=subprocess.DEVNULL, timeout=120, check=True)
            return r.stdout == b"CONFERMATO\n"
        except (OSError, subprocess.SubprocessError):
            return False


def modalita(cfg, risposta_a):
    """Solo il ricevitore firmato passa l’origine del messaggio, mai il modello."""
    # Per gli avvisi senza messaggio di origine vale soltanto la destinazione
    # già associata al profilo locale. Non usare mai numeri forniti nel testo.
    destinazione = cfg.get("numero")
    if not destinazione or (risposta_a is not None and risposta_a != destinazione):
        return "bloccata"
    if risposta_a is None:
        return "manuale"
    opzioni = profili.leggi("risposte-personali")
    if not isinstance(opzioni, dict) or opzioni.get("attive") is not True:
        return "manuale"
    numero = profili.leggi("destinatario")
    corrente = profili.leggi("whatsapp")
    if not isinstance(numero, dict) or not isinstance(corrente, dict):
        return "bloccata"
    if (numero.get("numero") != destinazione or corrente.get("numero") != destinazione
            or not corrente.get("abilitato") or corrente.get("mittente") != cfg["mittente"]
            or opzioni.get("profilo") != impronta(cfg["mittente"], destinazione)):
        return "bloccata"
    return "automatica"
