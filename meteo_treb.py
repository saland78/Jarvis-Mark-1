"""Previsioni giornaliere dalle pagine pubbliche di 3B Meteo.

Il contenuto remoto è letto come dati. Non viene passato al modello né
interpretato come istruzioni. Le richieste restano sul dominio del bollettino.
"""

import html
import re
from datetime import datetime, timedelta
from email.utils import parsedate_to_datetime
from http.client import HTTPException
from urllib.parse import quote_plus, unquote_plus
from urllib.request import HTTPRedirectHandler, Request, build_opener
from zoneinfo import ZoneInfo

ROMA = ZoneInfo("Europe/Rome")
_MESI = (
    "gennaio febbraio marzo aprile maggio giugno luglio agosto settembre ottobre novembre dicembre".split()
)
_GIORNI = "lunedì martedì mercoledì giovedì venerdì sabato domenica".split()
_SCARTI = {"oggi": 0, "domani": 1, "dopodomani": 2}
_LIMITE = 1_000_000


class _SenzaRinvii(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def _pagina(indirizzo):
    richiesta = Request(
        indirizzo,
        headers={
            "User-Agent": "Jarvis/1.0 (assistente meteo locale)",
            "Accept-Language": "it",
            "Accept": "text/html",
        },
    )
    try:
        with build_opener(_SenzaRinvii).open(richiesta, timeout=4) as risposta:
            data_http = parsedate_to_datetime(risposta.headers.get("Date", ""))
            if (
                risposta.status != 200
                or risposta.headers.get_content_type() != "text/html"
                or data_http.tzinfo is None
                or risposta.geturl() != indirizzo
            ):
                raise ValueError("Origine meteo inattesa")
            dati = risposta.read(_LIMITE + 1)
            if len(dati) > _LIMITE:
                raise ValueError("Pagina troppo grande")
            return dati.decode("utf-8"), data_http
    except HTTPException as e:
        raise OSError("Risposta meteo interrotta") from e


def _analizza(pagina, data_http, citta, giorno, ora):
    if abs(ora - data_http) > timedelta(hours=2):
        raise ValueError("Risposta scaduta")
    scarto = _SCARTI[giorno]
    data = ora.date() + timedelta(days=scarto)
    h1 = re.search(r"<h1\b([^>]{1,900})>", pagina, re.I)
    attributi = dict(re.findall(r'data-location-([\w-]+)="([^"]+)"', h1[1])) if h1 else {}
    if (
        attributi.get("day") != str(scarto)
        or attributi.get("stato") != "Italia"
        or unquote_plus(attributi.get("canonical", "")).casefold() != citta.casefold()
    ):
        raise ValueError("Località o giorno non confermati")
    # Il bollettino riporta giorno della settimana, giorno e mese ma non l'anno.
    # Verificare anche la data HTTP e l'istante di redazione, incluso il 1 gennaio.
    data_attesa = rf"{_GIORNI[data.weekday()]}, 0?{data.day} {_MESI[data.month - 1]}"
    pagina = " ".join(pagina.split())
    sezione = re.search(rf"<h3\b[^>]*>\s*La previsione per {data_attesa}\s*</h3>", pagina, re.I)
    if not sezione:
        raise ValueError("Data del bollettino non confermata")
    blocco = html.unescape(pagina[sezione.end() : sezione.end() + 2600])
    aggiornamento = re.search(
        r"Redazione 3BMeteo\s*</div>\s*<div[^>]*>\s*(\d{1,2}) (\w+) ore (\d\d):(\d\d)", blocco
    )
    if not aggiornamento:
        raise ValueError("Ora di aggiornamento assente")
    giorno_redazione, mese, hh, mm = aggiornamento.groups()
    istanti = [
        datetime(anno, _MESI.index(mese.lower()) + 1, int(giorno_redazione), int(hh), int(mm), tzinfo=ROMA)
        for anno in ((ora.year - 1, ora.year) if ora.month == 1 and mese == "dicembre" else (ora.year,))
    ]
    if not any(timedelta(minutes=-5) <= ora - t <= timedelta(hours=24) for t in istanti):
        raise ValueError("Previsione scaduta")
    bollettino = re.search(
        rf"<div\b[^>]*>([^<>]{{1,320}}?)Durante la giornata di {giorno} la temperatura massima registrata sarà di "
        r"(-?\d{1,2})°C, la minima di (-?\d{1,2})°C",
        blocco,
        re.I,
    )
    if not bollettino:
        raise ValueError("Sintesi incompleta")
    sintesi = bollettino[1].strip(" .")
    massima, minima = int(bollettino[2]), int(bollettino[3])
    if not (
        -70 <= minima <= massima <= 60
        and re.fullmatch(r"[\w ,.’'-]+", sintesi)
        and len(sintesi.split()) <= 36
    ):
        raise ValueError("Sintesi non valida")
    return data, minima, massima, sintesi


def previsione(luogo, localita, giorno):
    citta = luogo["name"]
    if not re.fullmatch(r"[^\W\d_][\w ’'-]{1,64}", citta):
        raise ValueError("Località non valida")
    url = "https://www.3bmeteo.com/meteo/" + quote_plus(citta.lower())
    if giorno != "oggi":
        url += f"/{_SCARTI[giorno]}"
    pagina, data_http = _pagina(url)
    ora = datetime.now(ROMA)
    data, minima, massima, sintesi = _analizza(pagina, data_http, citta, giorno, ora)
    voce = f"A {citta}, {giorno} {data.day} {_MESI[data.month - 1]}, 3B Meteo prevede da {minima} a {massima} gradi. {sintesi}."
    dettagli = dict(
        fornitore="3B Meteo",
        fonte=url,
        consultato=ora.isoformat(timespec="minutes"),
        citta=citta,
        zona=", ".join(filter(None, (luogo.get("admin1"), "Italia"))),
        localita=localita,
        giorno=data.isoformat(),
        quando=giorno,
        condizioni=sintesi,
        discordanti=False,
        temperatura=None,
        minima=minima,
        massima=massima,
        pioggia=None,
        umidita=None,
        vento=None,
        rilevazione=None,
    )
    return voce, dettagli
