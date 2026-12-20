"""Selezione locale temporanea di originali per la lettura vocale nella chat personale."""
import argparse
import json
import os
from pathlib import Path
import tempfile
import time

import posta_mac
import vi_ripresa
from configura_servizi import leggi
from impostazioni import env
from . import letture_integrali as lib


def messaggio(oggetto):
    with posta_mac._apri(posta_mac._archivi()[1]) as con:
        righe = con.execute("""
            SELECT m.rowid, a.address, s.subject, m.date_received
            FROM messages m JOIN addresses a ON a.rowid=m.sender
            JOIN subjects s ON s.rowid=m.subject
            WHERE s.subject=? AND m.deleted=0 AND m.date_received IS NOT NULL
              AND EXISTS (SELECT 1 FROM mailboxes b WHERE lower(b.url) LIKE '%/inbox'
                  AND (b.rowid=m.mailbox OR EXISTS (SELECT 1 FROM labels l
                       WHERE l.message_id=m.rowid AND l.mailbox_id=b.rowid)))
            LIMIT 2
        """, (oggetto,)).fetchall()
    if len(righe) != 1:
        raise ValueError
    i, mittente, titolo, ora = righe[0]
    m = lib.bollettino.Mail(i, mittente, titolo, "", ora, 3)
    if lib.mail.riservato(m):
        raise ValueError
    corpo, tipo = lib.mail.fonte(m, completa=True)
    if tipo != "testo":
        raise ValueError
    return dict(tipo="mail", id=i, mittente=mittente, oggetto=titolo, ora=ora,
                titoli=[titolo], firma=lib.firma(corpo))


def documento(nome):
    if Path(nome).suffix.lower() not in (".txt", ".md"):
        raise ValueError
    candidati = lib.indice_documenti.cerca(env, nome, limite=500)
    esatti = [c for c in candidati if c["nome"] == nome]
    if len(esatti) != 1 or len(candidati) >= 500:
        raise ValueError
    x = esatti[0]
    corpo = lib.lettura_documenti._carica(env, x)[2]
    return dict(tipo="documento", nome=nome, area=x["area"], relativo=str(x["relativo"]),
                titoli=[nome], firma=lib.firma(corpo))


def seleziona():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--mail", action="append", default=[], help="oggetto esatto in arrivo")
    cli.add_argument("--documento", action="append", default=[], help="nome esatto con estensione")
    cli.add_argument("--nome-proprio", action="append", default=[], help="nome verificato nella fonte")
    cli.add_argument("--attiva", action="store_true", help="sostituisci la selezione per 90 minuti")
    a = cli.parse_args()
    fonti = [messaggio(t) for t in a.mail] + [documento(n) for n in a.documento]
    if not fonti or len(fonti)>20:
        raise ValueError
    for f in fonti:
        testo = lib.originale(env, f)
        f["nomi"] = [n for n in a.nome_proprio if n.casefold() in testo.casefold()]
        parti = lib.dividi(lib.prepara(testo, f))
        print(f["tipo"], len(testo.split()), "parole,", len(parti), "parti")
    if not a.attiva:
        print("Verifica locale. Selezione invariata.")
        return
    cfg = leggi("whatsapp")
    profilo = vi_ripresa.impronta(cfg["mittente"], cfg["numero"])
    payload = json.dumps(dict(profilo=profilo, scadenza=time.time()+5400, fonti=fonti)).encode()
    if len(payload)>65536:
        raise ValueError
    fd, dest = tempfile.mkstemp(dir=lib.CATALOGO.parent)
    try:
        with os.fdopen(fd,"wb") as out:
            out.write(payload)
        os.replace(dest, lib.CATALOGO)
    finally:
        Path(dest).unlink(missing_ok=True)
    print("Selezione locale valida per 90 minuti. Nessun messaggio inviato.")


if __name__ == "__main__":
    try:
        seleziona()
    except (ValueError, KeyError, OSError, RuntimeError):
        raise SystemExit("Controlla il titolo, l’accesso agli originali e i requisiti della lettura.")
