"""Archivia la copia SMTP su SiteGround senza ripetere una spedizione."""
import imaplib
import re
import ssl
from email.parser import BytesHeaderParser
from email.policy import SMTP
from threading import Lock

from .posta_testo import MITTENTE, SERVER

_CARTELLA = "INBOX.Sent"
_lock = Lock()


def _presente(client, ident):
    # EXAMINE aggiorna la vista anche subito dopo APPEND e non marca nulla come letto.
    if client.select(_CARTELLA, readonly=True)[0] != "OK":
        raise RuntimeError("Posta inviata non disponibile")
    stato, righe = client.uid("SEARCH", None, "HEADER", "Message-ID", f'"{ident}"')
    if stato != "OK" or not righe or not isinstance(righe[0], bytes):
        raise RuntimeError("Ricerca non verificabile")
    return bool(righe[0].strip())


def salva(dati: bytes, segreto: bytes) -> bool:
    """False indica copia non verificata. Non deve provocare un nuovo invio SMTP."""
    try:
        intestazioni = BytesHeaderParser(policy=SMTP).parsebytes(dati)
        ident = str(intestazioni["Message-ID"])
        if (str(intestazioni["From"]) != MITTENTE or
                len(intestazioni.get_all("Message-ID", [])) != 1 or
                not re.fullmatch(r"<[a-zA-Z0-9._+-]+@andreadesign\.it>", ident)):
            return False
        with _lock, imaplib.IMAP4_SSL(SERVER, 993, ssl_context=ssl.create_default_context(),
                                      timeout=12) as client:
            client.login(MITTENTE, segreto.decode("utf-8"))
            if _presente(client, ident):
                return True
            stato, _ = client.append(_CARTELLA, r"(\Seen)", None, dati)
            return stato == "OK" and _presente(client, ident)
    except Exception:
        # Lo stato dell'archiviazione resta separato dall'accettazione SMTP.
        return False
