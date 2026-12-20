"""Ricerca locale di fonti da leggere nella chat personale."""
from datetime import datetime
from itertools import chain
import sqlite3
import re
import time

import crm_fonti
import indice_documenti
import posta_mac
from . import bollettino, lettura_posta_wa as mail, sintesi

_INBOX = """WITH cartelle AS (SELECT rowid FROM mailboxes WHERE lower(url) LIKE '%/inbox'),
 entrate AS (SELECT rowid AS id FROM messages WHERE mailbox IN cartelle
 UNION SELECT message_id FROM labels WHERE mailbox_id IN cartelle)
 SELECT m.rowid,a.address,s.subject,r.summary,m.date_received FROM entrate i
 JOIN messages m ON m.rowid=i.id LEFT JOIN addresses a ON a.rowid=m.sender
 LEFT JOIN subjects s ON s.rowid=m.subject LEFT JOIN summaries r ON r.rowid=m.summary
 WHERE m.deleted=0 AND m.read=0 AND m.date_received BETWEEN ? AND ? ORDER BY m.date_received DESC, m.rowid DESC"""
_STOP = set("il lo la le i gli l a di da in su per che cui del della dello sul sulla sulle sull con e un una mi una ogni fai trova cerca parla parlava riguardo riguarda oggetto conteneva contiene ricevuta ricevuto parla scritta scritto intitolata dal dalla c era".split())
_ULTIMA = re.compile(r"(?:l )?(?:ultima|piu recente)(?: ricevuta)?$")
_MAGGIORE = 5
_MESI = "gennaio febbraio marzo aprile maggio giugno luglio agosto settembre ottobre novembre dicembre".split()


def posta_in_arrivo():
    _, indice = posta_mac._archivi()
    with posta_mac._apri(indice) as con:
        for i, da, oggetto, anteprima, ora in con.execute(_INBOX, (0, time.time()+60)):
            if da and oggetto:
                yield bollettino.Mail(i, da, oggetto, anteprima or "", ora, 3)



def posta_archiviata():
    archivi = posta_mac._archivi()
    with posta_mac._apri(archivi[0]) as con:
        account = con.execute("""
            SELECT lower(coalesce(a.ZUSERNAME, p.ZUSERNAME)), a.ZIDENTIFIER
            FROM ZACCOUNT a JOIN ZACCOUNTTYPE t ON a.ZACCOUNTTYPE = t.Z_PK
            LEFT JOIN ZACCOUNT p ON a.ZPARENTACCOUNT = p.Z_PK
            WHERE a.ZACTIVE = 1 AND t.ZIDENTIFIER = 'com.apple.account.IMAP'
        """).fetchall()
    for utente, _ in dict.fromkeys(account):
        if not utente or not crm_fonti.EMAIL.fullmatch(utente):
            continue
        try:
            for r in crm_fonti.corrispondenza(utente,archivi,originali=True):
                if r.mittente and r.oggetto:
                    yield bollettino.Mail(r.id,r.mittente,r.oggetto,
                                          r.anteprima or "",r.ora,3), r.inviata
        except (ValueError,OSError,sqlite3.Error):
            continue

def _mail(righe, query, ultima):
    q = mail.norm(query)
    chiavi = set(q.split()) - _STOP
    esatti, nomi, contenuto = {}, {}, {}
    for m in righe:
        soggetto = mail.norm(m.oggetto)
        if ultima or q == soggetto:
            esatti[m.ident] = m
            if ultima:
                break
        elif chiavi and chiavi <= set((soggetto+" "+mail.norm(m.mittente)).split()):
            nomi[m.ident] = m
        elif chiavi and chiavi <= set(mail.norm(m.anteprima).split()):
            contenuto[m.ident] = m
    scelte = esatti or nomi or contenuto
    return [dict(tipo="mail", id=m.ident, mittente=m.mittente, oggetto=m.oggetto, ora=m.ora)
            for m in list(scelte.values())[:_MAGGIORE+1]]


def cerca(env, tipo, query):
    ultima = bool(_ULTIMA.fullmatch(mail.norm(query)))
    if tipo == "mail":
        verso = re.search(r"\b(inviat[ae]|archiviat[ae])\b",mail.norm(query))
        if verso:
            query = re.sub(r"\b(?:inviat[ae]|archiviat[ae])\b"," ",query,flags=re.I).strip()
            inviata = verso[1].startswith("inviat")
            righe = (m for m, inv in posta_archiviata() if inv==inviata)
            return _mail(righe, query, bool(_ULTIMA.fullmatch(mail.norm(query))))
        aggiuntive = (m for m, _ in posta_archiviata())
        return _mail(sorted(chain(posta_in_arrivo(), aggiuntive), key=lambda m: m.ora, reverse=True), query, ultima)
    chiavi = [x for x in mail.norm(query).split() if x not in _STOP]
    if not chiavi:
        return []
    candidati = indice_documenti.cerca(env, " ".join(chiavi), limite=_MAGGIORE+1, immagini=True)
    esatti = [x for x in candidati if mail.norm(x["nome"]) == mail.norm(query)]
    esatti = esatti or [x for x in candidati if mail.norm(x["nome"].rsplit(".",1)[0]) == mail.norm(query)]
    return [dict(tipo="documento", candidato=x)
            for x in (esatti or candidati)
            if sintesi.sicura(x["nome"]) or (
                # Solo il titolo esatto, composto da parole alfabetiche brevi.
                # La protezione generale per stringhe opache resta invariata.
                x["nome"].casefold()==query.casefold()
                and re.fullmatch(r"[a-z]{2,18}(?:-[a-z]{2,18}){2,}\.(?:pdf|jpg|jpeg|png|docx|txt|md)", x["nome"])
                and sintesi.sicura(x["nome"].replace("-", " "))
            )]


def etichetta(fonte):
    if fonte["tipo"] == "mail":
        m = fonte
        ora = datetime.fromtimestamp(m["ora"])
        data = f"{ora.day} {_MESI[ora.month-1]} {ora.year} alle {ora:%H:%M}"
        mittente = m["mittente"].split("@")[0]
        if sintesi.sicura(mittente):
            return f"{mail.oggetto(bollettino.Mail(m['id'],m['mittente'],m['oggetto'],'',m['ora'],3))} · {mittente} · {data}"
        return f"{data}"
    c = fonte["candidato"]
    nome = c["nome"]
    cartella = c["relativo"].rsplit("/", 2)[-2] if "/" in c["relativo"] else ""
    return f"{nome} · {cartella}" if cartella and sintesi.sicura(cartella) else nome
