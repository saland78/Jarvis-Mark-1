"""Memoria locale delle aperture effettive dal pannello di lettura."""

import hashlib
import os
import re
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import lettura_progetti as lettura
from archivio_locale import ERRORI, connessione

LIMITE = 10
_FUSO = ZoneInfo("Europe/Rome")
_PREFISSO = re.compile(r"^(?:(?:modalità )?(?:workshop|briefing|diagnostica)|mark (?:iii|tre|3)) ")
_ELENCO = re.compile(
    r"(?:(?:mostra(?:mi)?|elenca(?:mi)?|leggi(?:mi)?|fammi vedere) )?"
    r"(?:(?:la )?cronologia(?: (?:dei fascicoli|delle consultazioni))?|"
    r"(?:gli )?ultimi(?: 10| dieci)? fascicoli(?: consultati)?|(?:le )?ultime(?: 10| dieci)? consultazioni|"
    r"(?:gli )?ultimi(?: 10| dieci)? documenti consultati)"
)
_RIAPRI_ID = re.compile(r"(?:apri|riapri) (?:la )?consultazione (?:numero )?([1-9][0-9]{0,17})")
_RIAPRI_ULTIMO = re.compile(r"(?:apri|riapri) (?:l ultimo|ultimo) (documento|file|fascicolo)")
_TIPI = {"cartella": "Cartella", "documento": "Documento"}
_SCHEMA = ("""
    CREATE TABLE IF NOT EXISTS consultazioni (
        id INTEGER PRIMARY KEY AUTOINCREMENT, istante REAL NOT NULL,
        area TEXT NOT NULL, radice TEXT NOT NULL, percorso TEXT NOT NULL,
        tipo TEXT NOT NULL CHECK (tipo IN ('cartella', 'documento'))
    )
""",)


def _identita(radice):
    return hashlib.sha256(os.fsencode(radice)).hexdigest()


def registra(destinazione, dettagli, consultazione):
    tipo, radice = consultazione
    with connessione(destinazione, _SCHEMA) as db:
        db.execute(
            "INSERT INTO consultazioni (istante, area, radice, percorso, tipo) VALUES (?, ?, ?, ?, ?)",
            (time.time(), dettagli["area"], _identita(radice), dettagli["percorso"], tipo),
        )
        db.execute(
            "DELETE FROM consultazioni WHERE id NOT IN (SELECT id FROM consultazioni ORDER BY id DESC LIMIT ?)",
            (LIMITE,),
        )


def _elenco(destinazione):
    with connessione(destinazione, _SCHEMA) as db:
        righe = db.execute(
            "SELECT id, istante, percorso, tipo FROM consultazioni ORDER BY id DESC LIMIT ?", (LIMITE,),
        ).fetchall()
    if not righe:
        return "La cronologia locale è vuota. Apra un fascicolo o un documento per iniziare.", {}
    voci = []
    for riga in righe:
        data = datetime.fromtimestamp(riga["istante"], _FUSO).strftime("%d/%m/%Y alle %H:%M")
        nome = Path(riga["percorso"]).name
        voci.append(f'{riga["id"]}. {_TIPI[riga["tipo"]]} · {nome} · {data}')
    risposta = ("Ho trovato una consultazione." if len(righe) == 1
                else f"Ho trovato {len(righe)} consultazioni.")
    risposta += f' Per aprire la più recente, dica «Riapri la consultazione {righe[0]["id"]}».'
    return risposta, {
        "pannello": "lettura",
        "dati_pannello": {"titolo": "Cronologia dei fascicoli", "testo": "\n".join(voci)},
    }


def _riapri(destinazione, radici, *, id_consultazione=None, tipo=None):
    with connessione(destinazione, _SCHEMA) as db:
        if id_consultazione is not None:
            voce = db.execute("SELECT * FROM consultazioni WHERE id = ?", (id_consultazione,)).fetchone()
        else:
            voce = db.execute("SELECT * FROM consultazioni WHERE tipo = ? ORDER BY id DESC LIMIT 1", (tipo,)).fetchone()
    if voce is None:
        return "Non trovo questa voce tra le ultime consultazioni.", {}
    radice = next((Path(p).expanduser().resolve() for area, p in radici if p and area == voce["area"]), None)
    if radice is None or _identita(radice) != voce["radice"]:
        return "L'area di questa consultazione non è più abilitata sul Mac.", {}
    percorso = Path(voce["percorso"])
    cartella = voce["tipo"] == "cartella"
    if not lettura.percorso_ammesso(percorso, cartella):
        return "Il percorso salvato non è più ammesso per la lettura.", {}
    risposta, dettagli = lettura.apri((voce["area"], radice, percorso), cartella)
    return risposta, {"pannello": "lettura", "dati_pannello": dettagli}


def rispondi(comando, radici, destinazione):
    comando = _PREFISSO.sub("", comando)
    per_id = _RIAPRI_ID.fullmatch(comando)
    per_tipo = _RIAPRI_ULTIMO.fullmatch(comando)
    try:
        if _ELENCO.fullmatch(comando):
            return _elenco(destinazione)
        if per_id:
            return _riapri(destinazione, radici, id_consultazione=int(per_id[1]))
        if per_tipo:
            tipo = "cartella" if per_tipo[1] == "fascicolo" else "documento"
            return _riapri(destinazione, radici, tipo=tipo)
    except ERRORI as errore:
        print("Cronologia fascicoli:", type(errore).__name__, flush=True)
        return "La cronologia locale non è accessibile in questo momento.", {}
    return None
