"""Bilancio privato delle attività osservate, senza invii o modifiche ai clienti."""

import re
from datetime import datetime, time, timedelta

import crm
import vi_commercio
from archivio_locale import connessione
from calendario_jarvis import ROMA
from esperienza_locale import _EVENTI, _RIMEDI
from vi_correzioni import mostra

_SCHEMA = _EVENTI + (
    """CREATE TABLE IF NOT EXISTS vi_revisioni (
    giorno TEXT PRIMARY KEY, testo TEXT, creato INTEGER)""",
)
_ERRORI = {"conflitto", "esistente", "scaduta", "mancante", "formato", "permessi", "senza fonti", "fallita"}


def leggi(db, giorno):
    with connessione(db, _SCHEMA) as con:
        r = con.execute("SELECT testo FROM vi_revisioni WHERE giorno=?", (giorno.isoformat(),)).fetchone()
        return r[0] if r else None


def componi(db, q, giorno, ora):
    data = giorno.isoformat()
    inizio = datetime.combine(giorno, time.min, ROMA)
    fine = inizio + timedelta(days=1)
    fatti, problemi, rischi, domani = [], [], [], []
    suggerimenti = []
    with connessione(db, _SCHEMA) as con:
        for op, esito, n in con.execute(
            """SELECT operazione,esito,count(*) FROM vi_eventi
                WHERE istante>=? AND istante<? GROUP BY operazione,esito ORDER BY count(*) DESC""",
            (inizio.timestamp(), fine.timestamp()),
        ):
            riga = f"{op} · {esito} × {n}"
            if esito in _ERRORI:
                problemi.append(riga)
                suggerimenti.append(_RIMEDI[esito])
            else:
                fatti.append(riga)
        if con.execute("SELECT 1 FROM sqlite_master WHERE name='vi_regole'").fetchone():
            n = con.execute(
                "SELECT count(*) FROM vi_regole WHERE istante>=? AND istante<?",
                (inizio.timestamp(), fine.timestamp()),
            ).fetchone()[0]
            if n:
                fatti.append(f"Correzioni confermate ancora attive · {n}")
    for c in q["contatti"]:
        for e in c["attivita"]:
            if e["data"] == data:
                fatti.append(c["nome"] + " · " + e["esito"])
        if c["fase"] in crm.registro.CHIUSE:
            continue
        for a in c["avvisi"]:
            riga = f"{a['data']} · {c['nome']} · {a['testo']}"
            if a["data"] <= data:
                rischi.append(riga)
            elif a["data"] <= fine.date().isoformat():
                domani.append(riga)
        if c["fase"] in ("opportunità", "in trattativa", "preventivo inviato") and not c["data"]:
            rischi.append(c["nome"] + " · Nessuna data per il prossimo controllo.")
        for j in c["lavori"]:
            if j["stato"] == "in corso" and j["allarmi"]:
                rischi.append(c["nome"] + " · " + ", ".join(j["allarmi"]))
    if q["posta"]["stato"] != "ok":
        problemi.append("Copertura incompleta della posta.")
    elif q["posta"].get("richieste"):
        rischi.append(f"Possibili richieste non associate al CRM · {len(q['posta']['richieste'])}")
    if q.get("problemi"):
        problemi.append("Alcune schede non sono leggibili.")
    rischi.extend(q["carico"]["rischi"])
    if rischi:
        suggerimenti.append(
            "Controllare prima le risposte ricevute e le azioni scadute. Aggiornare le date nel CRM."
        )
    if q["carico"].get("incompleti"):
        suggerimenti.append("Completare scadenze e ore residue delle commesse.")
    if domani:
        suggerimenti.append("Riservare tempo per la prima voce di domani.")
    righe = [
        f"Revisione del {giorno:%d/%m/%Y} · elaborata il {ora:%d/%m alle %H.%M}",
        "Solo eventi registrati. Priorità e scadenze riflettono il CRM al momento del controllo.",
    ]
    for titolo, elenco in (
        ("Attività registrate", fatti),
        ("Errori e limiti", problemi),
        ("Opportunità e scadenze da verificare", sorted(rischi)),
        ("Domani", sorted(domani)),
        ("Suggerimenti", suggerimenti),
    ):
        righe.extend(["\n" + titolo, *(dict.fromkeys(elenco) or ["Nessuna voce registrata."])])
    return "\n".join(righe)


def automatica(db, q, ora):
    ora = ora.astimezone(ROMA)
    giorno = ora.date()
    if ora.hour < 18:
        giorno -= timedelta(days=1)
        # Nessuna ricostruzione arbitraria di giornate precedenti all’attivazione.
        with connessione(db, _SCHEMA) as con:
            if not con.execute(
                "SELECT 1 FROM vi_revisioni UNION ALL SELECT 1 FROM vi_eventi LIMIT 1"
            ).fetchone():
                return False
    if leggi(db, giorno):
        return False
    testo = componi(db, q, giorno, ora)
    if "giorno" in q and q["giorno"] == giorno.isoformat():
        testo += "\n\n" + vi_commercio.andamento(db, q, salva=True)
    with connessione(db, _SCHEMA) as con:
        return bool(
            con.execute(
                "INSERT OR IGNORE INTO vi_revisioni VALUES(?,?,?)",
                (giorno.isoformat(), testo, int(ora.timestamp())),
            ).rowcount
        )


def gestisci(c, env, db, reale, remoto):
    if not re.fullmatch(
        r"(?:fammi |mostrami |fai |leggi |aggiorna )?(?:la |il )?(?:revisione|bilancio|riepilogo)"
        r" (?:giornalier[oa]|di fine giornata|di oggi|di ieri|serale)(?: di ieri| di oggi)?",
        c,
    ):
        return None
    if remoto:
        return "Signore, la revisione privata è consultabile sul Mac.", {}
    ora = datetime.now(ROMA)
    giorno = ora.date()
    if c.endswith("ieri"):
        testo = leggi(db, giorno - timedelta(days=1))
        if not testo:
            return "Signore, non trovo una revisione salvata per ieri.", {}
    else:
        q = crm.quadro(env, reale=reale)
        testo = componi(db, q, giorno, ora)
        testo += "\n\n" + vi_commercio.andamento(db, q, salva=c.startswith("aggiorna "))
        if c.startswith("aggiorna "):
            with connessione(db, _SCHEMA) as con:
                con.execute(
                    "INSERT OR REPLACE INTO vi_revisioni VALUES(?,?,?)",
                    (giorno.isoformat(), testo, int(ora.timestamp())),
                )
    return mostra(
        "Revisione giornaliera", "Ho raccolto le attività, le criticità e le prossime verifiche.", testo
    )
