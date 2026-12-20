"""Collega le domande di Jarvis al calendario letto tramite EventKit sul Mac."""

import json
import re
import subprocess
import time
import uuid
from datetime import datetime, time as ora, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from impostazioni import CARTELLA

APP = CARTELLA / "Jarvis Calendario.app"
# L'app compilata (calendario_mac/Calendario.swift) scrive qui, in un percorso fisso fuori dalla
# Scrivania: così non le serve anche il permesso per le cartelle protette. La cartella la crea l'app.
RISPOSTE = Path.home() / "Library/Application Support/AndreaDesign/Jarvis Base/calendario-risposte"
ROMA = ZoneInfo("Europe/Rome")
TEMI = re.compile(r"\b(?:calendario|agenda|appuntament[oi]|impegn[oi]|riunion[ei])\b")
AZIONI = re.compile(r"\b(?:aggiungi|crea|sposta|cancella|modifica|elimina|prenota|annulla|fissa)\b")
GIORNI = ("lunedì", "martedì", "mercoledì", "giovedì", "venerdì", "sabato", "domenica")
MESI = ("gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio", "agosto", "settembre",
        "ottobre", "novembre", "dicembre")
_MESE = re.compile(r"\b(" + "|".join(MESI) + r")\b")
_DATA = re.compile(r"\b(\d{1,2})\s+(" + "|".join(MESI) + r")(?:\s+(\d{4}))?\b")
_PERSONALE = re.compile(
    r"\b(?:mio|mia|miei|mie|ho|abbiamo|oggi|domani|dopodomani|ieri|settimana|prossim[oi]|"
    r"nel calendario|in agenda|in calendario|google|principale)\b"
)


def richiesta_personale(domanda):
    return bool(TEMI.search(domanda) and (_PERSONALE.search(domanda) or _MESE.search(domanda)))


def intervallo(domanda, adesso=None):
    adesso = adesso or datetime.now(ROMA)
    oggi = adesso.date()
    giorni = 1
    inizio = oggi
    data = _DATA.search(domanda)
    if data:
        giorno, mese, anno = data.groups()
        try:
            inizio = oggi.replace(year=int(anno) if anno else oggi.year,
                                  month=MESI.index(mese) + 1, day=int(giorno))
        except ValueError:
            return None
    elif _MESE.search(domanda) or re.search(r"\b\d{1,2}[/-]\d{1,2}\b", domanda):
        return None
    elif "settimana prossima" in domanda or "prossima settimana" in domanda:
        inizio += timedelta(days=7 - oggi.weekday())
        giorni = 7
    elif "settimana" in domanda:
        giorni = 7 - oggi.weekday()
    elif "dopodomani" in domanda:
        inizio += timedelta(days=2)
    elif "domani" in domanda:
        inizio += timedelta(days=1)
    elif "ieri" in domanda:
        inizio -= timedelta(days=1)
    else:
        for numero, giorno in enumerate(GIORNI):
            if re.search(rf"\b{re.escape(giorno)}\b", domanda):
                inizio += timedelta(days=(numero - oggi.weekday()) % 7)
                break
        else:
            if "prossim" in domanda and "oggi" not in domanda:
                giorni = 7
    return (datetime.combine(inizio, ora.min, ROMA),
            datetime.combine(inizio + timedelta(days=giorni), ora.min, ROMA))


def consulta(da, a):
    identificatore = str(uuid.uuid4())
    uscita = RISPOSTE / f"{identificatore}.json"
    try:
        subprocess.run(["/usr/bin/open", "-gjn", "-a", str(APP), "--args", "--leggi", identificatore,
                        str(da.timestamp()), str(a.timestamp())], check=True, capture_output=True, timeout=4)
        limite = time.monotonic() + 8
        while time.monotonic() < limite:
            try:
                return json.loads(uscita.read_text(encoding="utf-8"))
            except FileNotFoundError:
                time.sleep(0.15)
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    finally:
        uscita.unlink(missing_ok=True)
    return {"stato": "indisponibile"}


def rispondi(domanda):
    domanda = domanda.lower()
    if not richiesta_personale(domanda):
        return None
    if AZIONI.search(domanda):
        return "Posso leggere gli impegni. Per modificarli, usi Calendario."
    if not APP.is_dir():
        return "Il calendario sul Mac non è disponibile."
    periodo = intervallo(domanda)
    if periodo is None:
        return "Quale giorno e mese devo controllare sul calendario?"
    da, a = periodo
    esito = consulta(da, a)
    if esito["stato"] == "permesso":
        return "Serve il permesso del Mac. Apra Jarvis Calendario sulla scrivania e consenta la lettura."
    if esito["stato"] == "account":
        return "Non trovo il calendario di Andrea in Calendario sul Mac. Controlli che l'account Google sia sincronizzato."
    if esito["stato"] != "ok":
        return "Non riesco a leggere il calendario sul Mac in questo momento."
    eventi = esito["eventi"]
    if re.search(r"\b(?:google|principale)\b",domanda):
        if not esito.get("principale"):
            return "Signore, il calendario principale di Google non è verificato sul Mac."
        eventi = [e for e in eventi if e.get("principale")]
        if not eventi:
            return "Signore, nel calendario principale di Google non risultano impegni per il periodo richiesto."
    avviso = " Il calendario principale non è verificato." if esito.get("principale") is False else ""
    if not eventi:
        from jarvis_vi.regole import parlato
        if parlato():
            return "Per il periodo richiesto l’agenda sul Mac è libera." + avviso
        return "Non risultano appuntamenti nei calendari consultati." + avviso
    righe = []
    for evento in eventi[:8]:
        data = datetime.fromtimestamp(evento["inizio"], ROMA)
        quando = "tutto il giorno" if evento["tuttoIlGiorno"] else f"alle {data:%H:%M}"
        righe.append(f"Il {data:%d/%m}, {quando}: {evento['titolo']}.")
    if len(eventi) > len(righe):
        righe.append("Ci sono anche altri appuntamenti. Può chiedermi quelli di un giorno preciso.")
    return " ".join(righe) + avviso
