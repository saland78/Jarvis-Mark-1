"""Ripresa di soli riferimenti descrittivi dopo il riavvio del servizio."""

import hashlib
import json
import re
import time

from archivio_locale import connessione

_SCHEMA = (
    """CREATE TABLE IF NOT EXISTS vi_ripresa (
    canale TEXT, riferimento TEXT, istante REAL, tema TEXT,
    PRIMARY KEY (canale,riferimento))""",
)
_TEMI = (
    ("hotel", r"\b(?:hotel|albergo|agriturismo|struttura ricettiva)\b"),
    ("ristorante", r"\b(?:ristorante|ristoratori)\b"),
    ("sito", r"\b(?:sito|web|seo|landing)\b"),
)


def categoria(comando):
    return next((nome for nome, pat in _TEMI if re.search(pat, comando)), "")


def automazione(comando):
    return bool(re.search(r"\b(?:automazione|automazioni|automatico|automatizzare)\b", comando))


def impronta(*parti):
    return hashlib.sha256(json.dumps(parti, ensure_ascii=False).encode()).hexdigest()


def bozza(comando, progetto):
    # Nessun testo libero, nome, recapito o autorizzazione della richiesta iniziale.
    return dict(
        tipo="bozza",
        ambito=impronta(progetto),
        categoria=categoria(comando),
        automazione=automazione(comando),
    )


def comando(tema, progetto):
    if (
        tema.get("tipo") == "bozza"
        and tema.get("ambito") == impronta(progetto)
        and tema.get("categoria") in dict(_TEMI)
    ):
        return tema["categoria"] + (" automazione" if tema.get("automazione") is True else "")
    return ""


def _riduci(t):
    if not isinstance(t, dict):
        return {}
    if (
        t.get("tipo") == "bozza"
        and t.get("categoria") in dict(_TEMI)
        and re.fullmatch(r"[a-f0-9]{64}", str(t.get("ambito")))
    ):
        return dict(
            tipo="bozza",
            ambito=t["ambito"],
            categoria=t["categoria"],
            automazione=t.get("automazione") is True,
        )
    if t.get("tipo") == "agenda":
        return {"tipo": "agenda"}
    if (
        t.get("tipo") == "meteo"
        and t.get("giorno") in ("oggi", "domani", "dopodomani")
        and isinstance(t.get("citta"), str)
        and re.fullmatch(r"[^\W\d_][\w .,'’()-]{0,89}", t["citta"])
    ):
        return dict(tipo="meteo", citta=t["citta"], giorno=t["giorno"])
    return {}


def salva(db, canale, riferimento, tema):
    t = _riduci(tema)
    with connessione(db, _SCHEMA) as c:
        c.execute("DELETE FROM vi_ripresa WHERE canale=? AND riferimento=?", (canale, riferimento))
        if t:
            c.execute("INSERT INTO vi_ripresa VALUES (?,?,?,?)", (canale, riferimento, time.time(), json.dumps(t)))


def consuma(db, canale, riferimento):
    """Compatibilità con i vecchi riferimenti privi del testo della bozza."""
    with connessione(db, _SCHEMA) as c:
        c.execute("BEGIN IMMEDIATE")
        r = c.execute(
            "SELECT tema FROM vi_ripresa WHERE canale=? AND riferimento=?", (canale, riferimento)
        ).fetchone()
        c.execute("DELETE FROM vi_ripresa WHERE canale=? AND riferimento=?", (canale, riferimento))
    if r:
        try:
            t = _riduci(json.loads(r[0]))
            if t:
                return dict(t, ora=time.monotonic())
        except (TypeError, ValueError):
            pass
    return {}
