"""Promemoria personali di WhatsApp. Le azioni non rientrano mai nel router dei comandi."""

import sqlite3
import time
from dataclasses import dataclass
from datetime import datetime

import canale_whatsapp as wa
import diario_jarvis
import vi_ripresa
from archivio_locale import connessione
from configura_servizi import leggi

_SCHEMA = (
    """CREATE TABLE IF NOT EXISTS promemoria_wa(
         id INTEGER PRIMARY KEY AUTOINCREMENT, profilo TEXT NOT NULL, ora INTEGER NOT NULL,
         titolo TEXT NOT NULL, versione INTEGER NOT NULL DEFAULT 1,
         esito TEXT NOT NULL DEFAULT 'attivo', ricevuta TEXT)""",
    "CREATE INDEX IF NOT EXISTS promemoria_in_attesa ON promemoria_wa(esito,ora)",
    """CREATE TABLE IF NOT EXISTS comandi_memo_wa(
         richiesta TEXT PRIMARY KEY, memo INTEGER NOT NULL REFERENCES promemoria_wa(id) ON DELETE CASCADE,
         versione INTEGER NOT NULL)""",
)


@dataclass(frozen=True)
class Ingresso:
    # Costruito soltanto dal ricevitore dopo la verifica della firma e del mittente.
    db: str
    profilo: str
    richiesta: str
    ora: int
    fine: int


def data(ts):
    return datetime.fromtimestamp(ts, diario_jarvis.ROMA).strftime(
        "%d/%m alle %H:%M:%S" if ts % 60 else "%d/%m alle %H:%M"
    )


def _aperto(c, ctx, id_memo):
    return c.execute(
        "SELECT * FROM promemoria_wa WHERE id=? AND profilo=?", (id_memo, ctx.profilo)
    ).fetchone()


def elenco(ctx):
    with connessione(ctx.db, _SCHEMA) as c:
        voci = c.execute(
            "SELECT * FROM promemoria_wa WHERE profilo=? AND esito='attivo' ORDER BY ora LIMIT 11",
            (ctx.profilo,),
        ).fetchall()
    if not voci:
        return "non ci sono promemoria WhatsApp attivi."
    righe = [f"{data(v['ora'])} · {v['titolo']}" for v in voci[:10]]
    return (
        ("primi dieci promemoria attivi." if len(voci) > 10 else "promemoria attivi.")
        + "\n"
        + "\n".join(righe)
    )


def registra(ctx, precedente, titolo, quando, azione):
    ident = precedente.get("memo_id")
    with connessione(ctx.db, _SCHEMA) as c:
        c.execute("BEGIN IMMEDIATE")
        ripetuto = c.execute(
            "SELECT * FROM comandi_memo_wa WHERE richiesta=?", (ctx.richiesta,)
        ).fetchone()
        v = _aperto(c, ctx, ripetuto["memo"] if ripetuto else ident)
        if ripetuto:
            if not v or v["versione"] != ripetuto["versione"]:
                return "il promemoria è cambiato. Nessun aggiornamento.", None
            stato = "già registrato" if v["esito"] == "attivo" else v["esito"]
        elif ident and (not v or v["versione"] != precedente.get("versione")):
            return "il promemoria è cambiato. Riprenda il messaggio più recente.", None
        elif v and v["esito"] != "attivo":
            return f"quel promemoria non è più attivo. Era previsto il {data(v['ora'])}.", None
        elif azione == "consulta":
            if not v:
                return "non trovo un promemoria attivo in questo scambio.", None
            stato = "attivo"
        elif azione == "annulla":
            if not v:
                return "non trovo un promemoria attivo in questo scambio.", None
            c.execute(
                "UPDATE promemoria_wa SET esito='annullato',versione=versione+1 WHERE id=?", (ident,)
            )
            stato = "annullato"
        else:
            if (
                not titolo
                or len(titolo) > 180
                or diario_jarvis._RISERVATO.search(titolo)
                or not quando
                or quando <= time.time()
            ):
                return (
                    "non posso registrarlo con questi dati. Mi indica un orario futuro e il testo?",
                    None,
                )
            coincide = c.execute(
                """SELECT * FROM promemoria_wa WHERE profilo=? AND titolo=? AND esito='attivo'
                                AND abs(ora-?)<5 ORDER BY ora LIMIT 1""",
                (ctx.profilo, titolo, quando),
            ).fetchone()
            if coincide and not v:
                v = coincide
                stato = "già registrato"
            elif coincide and coincide["id"] != ident:
                return "esiste già un altro promemoria uguale a quell’ora. Non ho cambiato nulla.", None
            elif v:
                c.execute(
                    "UPDATE promemoria_wa SET ora=?,titolo=?,versione=versione+1 WHERE id=?",
                    (quando, titolo, ident),
                )
                stato = "aggiornato"
            else:
                ident = c.execute(
                    "INSERT INTO promemoria_wa(profilo,ora,titolo) VALUES(?,?,?)",
                    (ctx.profilo, quando, titolo),
                ).lastrowid
                stato = "registrato"
        v = _aperto(c, ctx, v["id"] if v else ident)
        if not ripetuto and azione != "consulta":
            c.execute(
                "INSERT INTO comandi_memo_wa VALUES (?,?,?)", (ctx.richiesta, v["id"], v["versione"])
            )
        pausa = c.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='preferenze'"
        ).fetchone()
        pausa = (
            pausa and c.execute("SELECT 1 FROM preferenze WHERE nome='pausa' AND valore='1'").fetchone()
        )
    frase = f"promemoria {stato} per il {data(v['ora'])} · {v['titolo']}."
    if v["esito"] == "attivo":
        if pausa:
            frase += " La sentinella è in pausa."
        elif v["ora"] >= ctx.fine:
            frase += " L’avviso sul Mac resta attivo. Su WhatsApp servirà una nuova finestra gratuita."
    dt = datetime.fromtimestamp(v["ora"], diario_jarvis.ROMA)
    return frase, dict(
        memo_id=v["id"],
        versione=v["versione"],
        titolo=v["titolo"],
        ora=dt.strftime("%H:%M"),
        data=dt.date().isoformat(),
    )


def notifica(db, adesso, locale):
    """Prenotazione atomica. Un esito incerto non provoca un secondo invio dopo il riavvio."""
    with connessione(db, _SCHEMA) as c:
        c.execute("BEGIN IMMEDIATE")
        c.execute("DELETE FROM promemoria_wa WHERE ora<? AND esito!='attivo'", (adesso - 30 * 86400,))
        r = c.execute(
            "SELECT * FROM promemoria_wa WHERE esito='attivo' AND ora<=? ORDER BY ora LIMIT 1", (adesso,)
        ).fetchone()
        if not r:
            return
        c.execute("UPDATE promemoria_wa SET esito='in verifica' WHERE id=?", (r["id"],))
    esito = "solo Mac"
    ricevuta = {}
    try:
        locale(
            f"memo-wa-{r['id']}",
            "È il momento del suo promemoria personale. Trova i dettagli sul Mac.",
            True,
            solo_locale=True,
        )
        cfg = leggi("whatsapp")
        if (
            wa.pronto(cfg)
            and cfg["numero"] == leggi("destinatario").get("numero")
            and vi_ripresa.impronta(cfg["mittente"], cfg["numero"]) == r["profilo"]
            and adesso - r["ora"] < 86400
            and not diario_jarvis._RISERVATO.search(r["titolo"])
        ):
            esito = wa.invia("Signore, promemoria · " + r["titolo"] + ".", True, cfg, ricevuta=ricevuta)
    except (OSError, ValueError, TypeError, KeyError, sqlite3.Error):
        esito = "esito incerto"
    finally:
        with connessione(db, _SCHEMA) as c:
            c.execute(
                "UPDATE promemoria_wa SET esito=?, ricevuta=? WHERE id=?",
                (esito, ricevuta.get("impronta"), r["id"]),
            )
    return esito
