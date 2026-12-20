"""Legge la posta già sincronizzata da Mail, senza usare le sue credenziali."""

import re
import os
from contextlib import nullcontext
from jarvis_vi import posta_app
import sqlite3
import time
from contextlib import closing
from datetime import datetime
from pathlib import Path

from impostazioni import env

LIBRERIA = Path.home() / "Library"
INDIRIZZI = tuple(dict.fromkeys(
    indirizzo.strip().lower()
    for indirizzo in env.get("JARVIS_POSTA_MAC", "").split(",")
    if indirizzo.strip()
))


def _apri(archivio):
    if archivio in (posta_app.ACCOUNT, posta_app.INDICE):
        return nullcontext(posta_app.Lettore())
    return closing(sqlite3.connect(archivio.as_uri() + "?mode=ro", uri=True, timeout=2))


def _archivi():
    if os.getenv("JARVIS_POSTA_APP") == "1":
        return posta_app.archivi()
    dati_account = LIBRERIA / "Accounts"
    dati_mail = LIBRERIA / "Mail"
    account = max(dati_account.glob("Accounts*.sqlite"), key=lambda p: p.stat().st_mtime, default=None)
    indici = (p for p in dati_mail.glob("V*/MailData/Envelope Index") if p.parents[1].name[1:].isdigit())
    indice = max(indici, key=lambda p: int(p.parents[1].name[1:]), default=None)
    if account is None or indice is None:
        raise OSError("Archivio di Mail non disponibile")
    return account, indice


def _caselle(indice, account):
    with _apri(account) as conn:
        righe = conn.execute("""
            SELECT lower(coalesce(a.ZUSERNAME, p.ZUSERNAME)), a.ZIDENTIFIER
            FROM ZACCOUNT a
            JOIN ZACCOUNTTYPE t ON a.ZACCOUNTTYPE = t.Z_PK
            LEFT JOIN ZACCOUNT p ON a.ZPARENTACCOUNT = p.Z_PK
            WHERE a.ZACTIVE = 1 AND t.ZIDENTIFIER = 'com.apple.account.IMAP'
        """).fetchall()
    caselle = {}
    with _apri(indice) as conn:
        for indirizzo, identificativo in righe:
            if indirizzo not in INDIRIZZI or not identificativo:
                continue
            riga = conn.execute("SELECT ROWID FROM mailboxes WHERE url = ? COLLATE NOCASE",
                                (f"imap://{identificativo}/INBOX",)).fetchone()
            if riga:
                caselle[indirizzo] = riga[0]
    return caselle


def disponibili():
    if not INDIRIZZI:
        return ()
    try:
        account, indice = _archivi()
        return tuple(_caselle(indice, account))
    except (OSError, sqlite3.Error):
        return ()


def leggi(messaggio, massimo=10, giorni=3):
    account, indice = _archivi()
    caselle = _caselle(indice, account)
    domanda = messaggio.lower()
    richiesti = [indirizzo for indirizzo in INDIRIZZI if indirizzo in domanda]
    if not richiesti:
        if "andreadesign" in domanda or "siteground" in domanda or "aziendale" in domanda:
            richiesti = [i for i in INDIRIZZI if not i.endswith("@gmail.com")]
        elif "gmail" in domanda or "personale" in domanda:
            richiesti = [i for i in INDIRIZZI if i.endswith("@gmail.com")]
    risultati = []
    with _apri(indice) as conn:
        for indirizzo in richiesti or INDIRIZZI:
            casella = caselle.get(indirizzo)
            if casella is None:
                risultati.append(f"Casella {indirizzo}: non disponibile in Mail sul Mac.")
                continue
            # Gmail può associare Inbox come etichetta invece che come cartella del messaggio.
            righe = conn.execute("""
                WITH inbox AS (
                    SELECT ROWID FROM messages WHERE mailbox = ?
                    UNION
                    SELECT message_id FROM labels WHERE mailbox_id = ?
                )
                SELECT m.date_received, a.address, s.subject, r.summary
                FROM inbox JOIN messages m ON m.ROWID = inbox.ROWID
                LEFT JOIN addresses a ON a.ROWID = m.sender
                LEFT JOIN subjects s ON s.ROWID = m.subject
                LEFT JOIN summaries r ON r.ROWID = m.summary
                WHERE m.deleted = 0 AND m.date_received IS NOT NULL
                ORDER BY m.date_received DESC, m.ROWID DESC LIMIT ?
            """, (casella, casella, massimo)).fetchall()
            soglia = time.time() - giorni * 86400
            recenti = [r for r in righe if r[0] >= soglia]
            titolo = f"Casella {indirizzo} (copia sincronizzata da Mail sul Mac)"
            if righe and not recenti:
                titolo += "\nNessun messaggio recente nella copia locale. Ultimo messaggio disponibile:"
                recenti = righe[:1]
            dettagli = [
                f"{datetime.fromtimestamp(istante):%d/%m/%Y %H:%M}. Da {mittente or 'sconosciuto'}."
                f" Oggetto: {oggetto or 'senza oggetto'}. {re.sub(r'\s+', ' ', anteprima or '')[:300]}"
                for istante, mittente, oggetto, anteprima in recenti
            ]
            risultati.append(titolo + "\n" + ("\n".join(dettagli) or "Nessun messaggio disponibile."))
    return "\n\n".join(risultati)
