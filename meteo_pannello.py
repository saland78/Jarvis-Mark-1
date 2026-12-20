"""Meteo in tempo reale con data locale e fonte verificabili."""
import json
import re
import unicodedata
import time
from functools import lru_cache
from datetime import datetime, timedelta
from math import isfinite
from urllib.parse import urlencode
from urllib.request import urlopen
from zoneinfo import ZoneInfo

import ricerca_pubblica
import meteo_treb

_GIORNI = ("oggi", "domani", "dopodomani")
_QUANDO = r"oggi|domani|dopodomani"
_METEO = re.compile(
    r"^(?:(?:jarvis|giarvis)[,\s]+)?(?:(?:mostrami|dimmi|mi dici|mi sai dire|(?:sai|puoi|potresti) dirmi|mi puoi dire|mi controlli|controlla|sai|vorrei sapere)\s+(?:se )?)?"
    rf"(?:(?P<prima>{_QUANDO})[, ]+)?(?:(?:il|le)\s+)?"
    r"(?:meteo|previsioni(?: del tempo| meteo|(?= (?:per )?(?:oggi|domani|dopodomani)\b))|che tempo (?:fa|farà|fara|ci sarà|è previsto)|"
    r"(?:mi )?(?:serve|servirà|ci vuole|devo (?:portare|prendere)) (?:l[’' ]|un )ombrello|"
    r"come (?:sarà|è) il tempo|com[’']è il tempo|quanti gradi (?:ci sono|ci saranno|farà)|piove|piover[àa]|nevica|nevicher[àa])"
    rf"(?:\s+(?:per |di )?(?P<giorno>{_QUANDO}))?"
    r"(?:\s+(?:(?:a|ad|di|per|in|e|è)\s+)?(?P<citta>[^?.!]+))?[?.!]*$", re.I,
)
FONTE = "https://api.open-meteo.com/v1/forecast"


@lru_cache(maxsize=48)
def _scarica(indirizzo, intervallo):
    with urlopen(indirizzo, timeout=4) as risposta:
        dati = json.load(risposta)
    if not isinstance(dati, dict) or not (dati.get("results") or (dati.get("daily") and dati.get("current"))):
        raise ValueError("Risposta meteo incompleta")
    return dati


def _risorsa(url, parametri):
    # La data del bollettino viene ricontrollata anche quando si riusano i dati.
    durata = 180 if url == FONTE else 3600
    return _scarica(url + "?" + urlencode(parametri), int(time.monotonic() // durata))


def _norm(testo):
    return "".join(c for c in unicodedata.normalize("NFD", testo.casefold()) if not unicodedata.combining(c)).strip()


def _localita(citta, paese):
    parti = re.split(r"\s*,\s*|\s+in\s+", citta, maxsplit=1, flags=re.I)
    luoghi = _risorsa("https://geocoding-api.open-meteo.com/v1/search",
                      {"name": parti[0], "language": "it", "count": 20}).get("results", [])
    precisi = [l for l in luoghi if _norm(l["name"]) == _norm(parti[0])]
    if len(parti) == 2:
        precisi = [l for l in precisi if _norm(parti[1]) in {
            _norm(l.get(k) or "") for k in ("admin1", "admin2", "country", "country_code")}]
    elif paese:
        precisi = [l for l in precisi if l.get("country_code") == paese.upper()] or precisi
    # Preferenza esplicita per la sola capitale omonima. Mostrare sempre il paese.
    capitali = [l for l in precisi if l.get("feature_code") == "PPLC"]
    if len(capitali) == 1:
        return capitali
    if len(precisi) > 1 and len(parti) == 1 and (paese or "").upper() == "IT":
        capoluoghi = [l for l in precisi if l.get("country_code") == "IT" and l.get("feature_code") == "PPLA"]
        if len(capoluoghi) == 1:
            return [dict(capoluoghi[0], specifica_regione=True)]
    return precisi


def _numero(valore, minimo, massimo):
    if type(valore) not in (int, float) or not isfinite(valore) or not minimo <= valore <= massimo:
        raise ValueError("Dato meteo non utilizzabile")
    return valore


def _ordina(testo):
    # Riconosci prima gli elementi del bollettino. Nessuna frase libera
    # viene inviata alla ricerca di località se manca la domanda sul tempo.
    inizio = re.sub(r"^per (?=(?:oggi|domani|dopodomani)\b)", "", testo, flags=re.I)
    parti = re.fullmatch(
        rf"(?:(?P<prima>{_QUANDO})[, ]+)?(?:a|ad|in) "
        rf"(?P<citta>[^\W\d_]+(?:[ '’-]+[^\W\d_]+){{0,5}}?)[, ]+"
        rf"(?:(?P<dopo>{_QUANDO})[, ]+)?(?:(?:sai|mi dici) se )?"
        r"(?P<meteo>(?:mi )?(?:serve|servirà) (?:un |l['’ ])ombrello|che tempo (?:fa|farà|fara)|"
        r"come (?:sarà|è) il tempo|piove|piover[àa]|nevica|nevicher[àa])[.!?]*",inizio,re.I)
    if not parti or (parti["prima"] and parti["dopo"]):
        return testo
    giorno = parti["prima"] or parti["dopo"] or "oggi"
    return f"{parti['meteo']} {giorno} a {parti['citta']}"


_OMBRELLO = re.compile(
    r"(?:[?.,!;:]\s*|\s+e\s+)(?:e\s+)?(?:mi conviene|devo|dovrei|serve|mi serve|porto|prendo|meglio|consigli|mi consigli)"
    r"(?:\s+di)?(?:\s+(?:portare|prendere|portarmi|prendere con me))?\s+(?:(?:l['’]|un |lo )\s*)?ombrello[?!. ]*$", re.I)


def rispondi(testo, citta_predefinita, paese_predefinito, condizioni, annuncia):
    # Il consiglio usa lo stesso bollettino della previsione, senza una seconda richiesta.
    seguito = _OMBRELLO.search(testo)
    domanda = testo[:seguito.start()].strip() if seguito else testo
    esito = _previsione(domanda, citta_predefinita, paese_predefinito, condizioni, annuncia)
    if not seguito or not esito or not esito[1]:
        return esito
    voce, dati = esito
    sintesi = (dati.get("condizioni") or "").casefold()
    rischio = dati.get("pioggia")
    asciutto = re.search(r"\b(?:senza (?:pioggia|precipitazioni)|non (?:sono )?previste (?:piogge|precipitazioni)|precipitazioni assenti)\b", sintesi)
    piove = re.search(r"\b(?:piogg\w*|piov\w*|acquazzon\w*|rovesci\w*|temporal[ei]|precipitazioni)\b", sintesi)
    if dati.get("discordanti"):
        consiglio = "Nel dubbio, porti un ombrello."
    elif (rischio is not None and rischio >= 30) or (piove and not asciutto):
        consiglio = "Sì, le consiglio di portare l’ombrello."
    elif asciutto or rischio is not None or re.search(r"\b(?:sereno|soleggiato)\b", sintesi):
        consiglio = "Probabilmente può lasciare l’ombrello a casa."
    else:
        consiglio = "Le precipitazioni sono incerte. Per prudenza porti l’ombrello."
    return voce + " " + consiglio, dict(dati, consiglio=consiglio)


def _previsione(testo, citta_predefinita, paese_predefinito, condizioni, annuncia):
    # Il saluto resta fuori dall'argomento geografico, anche dopo la dettatura.
    testo = " ".join(testo.split())
    # Saluti, incisi e congiunzioni possono precedere la domanda in qualsiasi ordine.
    # Si tolgono solo all'inizio e solo in questo lettore di bollettini.
    testo = re.sub(r"^(?:(?:e|ma|invece|allora|poi|quindi|dunque|ok|okay|oca i(?= che tempo)|vorrei(?= che tempo)|ciao|ehi|senti|scusa|casa(?= jarvis\b)|buon ?giorno|buona ?sera|salve|jarvis|giarvis|garvis|gervis|jervis|yarvis|jarvi|giarvi|per favore)"
                   r"[\s,.:;!?-]+){1,7}", "", testo.strip(), flags=re.I)
    testo = re.sub(r"[, ]+(?:per favore|per piacere|grazie)[.!?]*$", "", testo, flags=re.I)
    testo = re.sub(r"\s*,\s*(?=(?:oggi|domani|dopodomani|a|ad|in)\b)", " ", testo, flags=re.I)
    testo = re.sub(r"\bche tempo(?= (?:oggi|domani|dopodomani|a |ad |in )|[?.!]*$)", "meteo", testo, flags=re.I)
    tre_b = r"(?:3|tre)\s*bi?\s*meteo"
    testo = re.sub(r"^(?:mi guardi|guarda|mi controlli|controlla|mi dici|dimmi) (?:un attimo |un secondo )?(?:se )?", "", testo, flags=re.I)
    esplicito = bool(re.search(rf"\b{tre_b}\b", testo, re.I))
    if esplicito:
        testo = re.sub(rf"^(?:cosa dice|che dice|cosa prevede) {tre_b}\b", "meteo", testo, flags=re.I)
        testo = re.sub(rf"^(?:(?:controlla|guarda|verifica|cerca) )?(?:secondo |su ){tre_b}[\s,:]+", "", testo, flags=re.I)
        testo = re.sub(rf"[, ]+(?:secondo |su ){tre_b}[.?!]*$", "", testo, flags=re.I)
        testo = re.sub(rf"\b{tre_b}\b", "meteo", testo, flags=re.I)
    testo = re.sub(r"^che tempo fa a (?=domani\b|dopodomani\b|oggi\b)", "che tempo fa ", testo, flags=re.I)
    testo = re.sub(r"^((?:dopo)?domani|oggi)[, ]+(?:mi dici|sai) se ", r"\1 ", testo, flags=re.I)
    testo = _ordina(testo)
    trovato = _METEO.fullmatch(testo.strip())
    if trovato is None:
        if re.match(r"^(?:(?:jarvis|giarvis)[, ]+)?(?:(?:dimmi|controlla|mostrami) )?(?:(?:oggi|domani|dopodomani) )?"
                    r"(?:che tempo (?:fa|farà|fara)|(?:il )?meteo|pioverà|nevicherà|(?:le )?previsioni del tempo)\b",
                    testo.strip(), re.I):
            return "Posso verificare oggi, domani o dopodomani. Mi indichi il giorno e la città.", None
        return None
    citta = (trovato["citta"] or citta_predefinita or "").strip()
    giorni = [g.lower() for g in (trovato["prima"], trovato["giorno"]) if g]
    finale = re.search(rf"\s+({_QUANDO})$", citta, re.I)
    if finale:
        citta = citta[:finale.start()].strip()
        giorni.append(finale[1].lower())
    if len(set(giorni)) > 1:
        return "Per quale giorno vuole le previsioni?", None
    giorno = giorni[0] if giorni else "oggi"
    if len(citta) < 2 or citta.lower() in ("ad", "di", "per", "in"):
        return "Per quale città vuole le previsioni?", None
    if re.search(r"\b(?:luned[iì]|marted[iì]|mercoled[iì]|gioved[iì]|venerd[iì]|sabato|domenica|settimana|"
                 r"stasera|stamattina|sera|mattina|pomeriggio|oggi|domani|dopodomani|weekend|prossimo)\b", citta, re.I):
        return "Posso verificare la giornata di oggi, domani o dopodomani.", None
    if (not ricerca_pubblica.consentita(citta) or len(citta) > 85 or len(citta.split()) > 8
            or not re.fullmatch(r"[^\W\d_][^\d_]*", citta) or not re.fullmatch(r"[\w ,'’\-]+", citta)
            or re.search(r"\b(?:senza|poi|non|anche|cerca|leggi|invia|salva|scrivi|apri|chiama|incontro|appuntamento|azienda|contratto|archivio|diario)\b", citta, re.I)):
        return "Mi indichi solo la città e, se serve, la regione.", None
    import comprensione
    if comprensione.vieta_web(testo):
        return "Per il meteo mi serve una fonte aggiornata in rete.", None
    annuncia("Consulto il servizio meteorologico.", "meteo")
    try:
        precisi = _localita(citta, paese_predefinito)
        if not precisi:
            return "Non trovo una località con quel nome. Può indicare città e regione?", None
        if len(precisi) != 1:
            return "Ci sono più località con quel nome. Mi dica anche la regione o il paese.", None
        luogo = precisi[0]
        # Le pagine /meteo/... di 3B sono italiane. Per i bollettini relativi è
        # indispensabile conoscere il fuso, senza dedurlo dalla lingua della chat.
        italia = luogo.get("country_code") == "IT" and luogo.get("timezone") == "Europe/Rome"
        if italia and (giorno != "oggi" or esplicito):
            try:
                return meteo_treb.previsione(luogo, citta, giorno)
            except (OSError, ValueError, TypeError, KeyError, OverflowError):
                return "Non ho potuto verificare il bollettino di 3B Meteo per la data richiesta.", None
        if esplicito:
            return "Non ho potuto verificare la località su 3B Meteo.", None
        parametri = {
            "latitude": _numero(luogo["latitude"], -90, 90), "longitude": _numero(luogo["longitude"], -180, 180),
            "timezone": "auto", "forecast_days": len(_GIORNI),
            "current": "temperature_2m,weather_code,relative_humidity_2m,wind_speed_10m",
            "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max,weather_code",
        }
        dati = _risorsa(FONTE, parametri)
        ora = datetime.now(ZoneInfo(dati["timezone"]))
        data = (ora.date() + timedelta(days=_GIORNI.index(giorno))).isoformat()
        bollettino = dati["daily"]
        i = bollettino["time"].index(data)
        oggi = giorno == "oggi"
        attuale = dati["current"] if oggi else {}
        if oggi and abs(ora.replace(tzinfo=None) - datetime.fromisoformat(attuale["time"])) > timedelta(hours=2):
            raise ValueError("Dato attuale scaduto")
        codice = attuale["weather_code"] if oggi else bollettino["weather_code"][i]
        stato = condizioni.get(codice)
        minima = _numero(bollettino["temperature_2m_min"][i], -100, 70)
        massima = _numero(bollettino["temperature_2m_max"][i], minima, 70)
        pioggia = bollettino["precipitation_probability_max"][i]
        discordanti = not oggi and pioggia == 0 and codice in {
            51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 71, 73, 75, 77, 80, 81, 82, 85, 86, 95, 96, 99}
        if discordanti:
            stato = "Indicazioni discordanti sulle precipitazioni"
        dettagli = {
            "rilevazione": dati["current"].get("time") if oggi else None,
            "citta": luogo["name"], "zona": ", ".join(filter(None, (luogo.get("admin1"), luogo.get("country")))),
            "giorno": data, "quando": giorno, "localita": citta, "condizioni": stato, "discordanti": discordanti,
            "temperatura": round(_numero(attuale["temperature_2m"], -100, 70)) if oggi else None,
            "minima": round(minima), "massima": round(massima),
            "pioggia": _numero(pioggia, 0, 100) if pioggia is not None else None,
            "umidita": _numero(attuale["relative_humidity_2m"], 0, 100) if oggi else None,
            "vento": _numero(attuale["wind_speed_10m"], 0, 500) if oggi else None,
            "fornitore": "Open-Meteo", "fonte": FONTE + "?" + urlencode(parametri), "consultato": ora.isoformat(timespec="minutes"),
        }
    except (OSError, ValueError, KeyError, IndexError, TypeError, AttributeError, OverflowError):
        return "Non ho potuto verificare il meteo per la data richiesta. Riprovi tra poco.", None
    citta = dettagli["citta"]
    if luogo.get("specifica_regione") and luogo.get("admin1"):
        citta += f" ({luogo['admin1']})"
    if oggi:
        voce = f"A {citta} ci sono {dettagli['temperatura']} gradi."
    else:
        voce = f"A {citta}, {giorno}, sono previsti da {dettagli['minima']} a {dettagli['massima']} gradi."
    if discordanti:
        voce += " I dati sulle precipitazioni sono discordanti."
    elif stato:
        voce += f" Il bollettino indica {stato}."
    if pioggia is not None and not discordanti:
        voce += f" Probabilità massima di precipitazioni, {pioggia} per cento."
    return voce, dettagli
