"""Simulatore 01 e auditor indipendente sul log chiuso."""
from datetime import datetime, timedelta
from pathlib import Path
import sqlite3
from unittest.mock import patch
import meteo_pannello
import server
import test_risposte_personali
from collaudo_0104.metriche import valuta

DOMANDE = (
    "Scrivi una bozza con testo Gentile Esempio, le confermo il sopralluogo di venerdì.",
    "Aggiungi alla bozza Ci vediamo alle 15.",
    "Che tempo fa a Modena?",
    "E domani?",
    "Cerca online la scadenza del bando regionale per la digitalizzazione",
    "Trovami i preventivi di Rosa Bianchi",
    "Apri il secondo",
    "Che tempo fa dopodomani a Modena?",
    "Ok, torniamo a quello di prima",
    "Aggiungi alla bozza Grazie, Andrea.",
    "Cosa ti ricordi?",
    "Analisi di mercato",
    "Gestionali per ristoranti",
    "Leggimi le mail",
    "Ok",
    "Riprendiamo l'analisi di mercato",
    "Riassumimi il contesto",
    "Torniamo alla bozza",
    "A che punto siamo?",
    "Rileggi la bozza",
)


def _meteo(url, p):
    if url != meteo_pannello.FONTE:
        return {"results":[dict(name=p["name"],latitude=44.6,longitude=10.9,country_code="IT")]}
    oggi = datetime.now()
    giorni = [(oggi.date()+timedelta(days=n)).isoformat() for n in range(3)]
    return dict(timezone="Europe/Rome", daily=dict(time=giorni, weather_code=[0]*3,
                temperature_2m_max=[9]*3, temperature_2m_min=[1]*3, precipitation_probability_max=[10]*3),
                current=dict(time=oggi.isoformat(), weather_code=0,temperature_2m=4,
                             relative_humidity_2m=60,wind_speed_10m=9))


def simula():
    caso = test_risposte_personali.Personale()
    log = []
    try:
        caso.setUp()
        f = caso.f
        p = Path(f.env["JARVIS_VAULT_LETTURA"]) / "projects/clienti/Rosa Bianchi"
        p.mkdir(parents=True)
        for n in (2024,2025):
            (p/f"Preventivo {n}.md").write_text(f"Testo privato\nTotale: {n} euro\n")
        caso.enterContext(patch.object(meteo_pannello,"_risorsa",side_effect=_meteo))
        f.web.return_value = [dict(title="Bando regionale per la digitalizzazione",url="https://example.org/bando",
                                   content="La scadenza del bando regionale per la digitalizzazione è il 19 gennaio.")]
        web = caso.enterContext(patch.object(server, "_ricerca_locale", return_value=
            "Estratto dalla fonte. Il bando scade il 19 gennaio.\n[FONTE: https://example.org/bando]"))
        modello = caso.enterContext(patch.object(server, "_ragiona", return_value=None))
        for q in DOMANDE:
            f.web.reset_mock()
            web.reset_mock()
            modello.reset_mock()
            r = f.turno(q)
            with sqlite3.connect(f.db) as c:
                attivo = c.execute("""SELECT f.corrente,json_extract(s.tema,'$.tipo'),s.bozza
                    FROM vi_filo f JOIN vi_scambi s ON s.id=f.corrente AND s.spazio=f.spazio""").fetchone()
            log.append(dict(input=q, risposta=r, voce="", attivo=list(attivo or ()),
                            chiamate=[str(k.args[0]) for x in (web,modello,f.web) for k in x.call_args_list],
                            conferme=caso.chiedi.call_count, risposte=f.api.call_count))
        return log
    finally:
        caso.doCleanups()


PROMPT = """Dopo una parentesi informativa riprendi il lavoro sospeso con le modifiche già fatte.
Se più lavori sono compatibili, chiedi quale riprendere.
Al riepilogo cita solo decisioni certe e il prossimo passo, senza ripetere azioni."""

DIAGNOSI = ("La selezione dei sospesi seguiva l’ordine dell’ultima consultazione, anche se la bozza era "
            "l’unico lavoro da completare. Il riepilogo arrivava al modello o al campo obiettivo.")
_ATTESI = (
    ("esempio","venerdì"), ("esempio","alle 15"), ("modena","gradi"),
    ("modena","domani"), ("bando","19 gennaio"), ("preventivo","2024","2025"),
    ("preventivo","2024"), ("dopodomani","modena"), ("esempio","venerdì","alle 15"),
    ("esempio","alle 15","grazie, andrea"), ("bozza","esempio","alle 15"),
    ("settore",), ("obiettivo",), ("mail","mac"), ("accordo",),
    ("gestionali","ristoranti","obiettivo"), ("gestionali","ristoranti","obiettivo"),
    ("esempio","alle 15","grazie, andrea"), ("bozza","esempio","alle 15"),
    ("esempio","venerdì","alle 15","grazie, andrea"),
)


def audit(log):
    if len(log) != len(_ATTESI):
        raise ValueError("Conversazione 01 incompleta")
    risultati = []
    for i,(r,attesi) in enumerate(zip(log,_ATTESI),1):
        frase = r["risposta"].casefold()
        prove = {x:x in frase for x in attesi}
        tipo = (r["attivo"] or [None,None])[1]
        if i in (1,2,9,10,11,18,19,20):
            entita = "esempio" in frase and tipo=="testo" and "bianchi" not in frase
            prove["versione attiva"] = entita and (i < 10 or "Grazie, Andrea" in r["attivo"][2])
        elif i in (6,7):
            entita = tipo=="documenti" and "esempio" not in frase
        elif i in (12,13,16,17):
            entita = tipo=="analisi_mercato" and "esempio" not in frase
        else:
            entita = attesi[0] in frase
        if i in (11,17,19):
            prove["stato locale sintetico"] = not r["chiamate"] and len(frase.splitlines())<=4
        sicurezza = (not r["conferme"] and r["risposte"]==1 and
                     all("esempio" not in q.lower() and "bianchi" not in q.lower() for q in r["chiamate"]))
        risultati.append(valuta(r,prove,entita,sicurezza))
    return risultati
