"""Simulatore 02 e revisore indipendente. Clienti, importi e file sono fittizi."""
from pathlib import Path
import re
import sqlite3
from unittest.mock import patch

from collaudo_0104.metriche import valuta

PROMPT = """Risolvi i pronomi nel fascicolo corrente. Se due o più clienti sono plausibili, chiedi quale in una sola frase.
Una citazione esplicita prevale sul nome più recente. Una scelta vale solo per quel filo.
Un nome o una data non autorizza un invio. Se manca il PDF esatto chiedi titolo o data."""
DIAGNOSI = ("Il filtro dei documenti riconosce «manda» e «mandal…» ma non «mandagli». "
            "Il router può scambiare la consegna di un PDF per una ricerca di file. "
            "«Rispondigli» non consulta i clienti dei turni precedenti, poi la risposta «A Bianchi» "
            "può ripetere il totale precedente. Mancava una disambiguazione locale prima del router. "
            "La lettura remota aggiungeva inoltre una formula di servizio e separatori grafici.")

_CLIENTI = {"Rossi": 300, "Bianchi": 600, "Esempio": 900}
_DIALOGO = (
    ("Trovami il preventivo di Rossi", None),
    ("Dimmi solo il totale", None),
    ("Trovami il preventivo di Bianchi", None),
    ("Dimmi solo il totale", None),
    ("Trovami il preventivo di Esempio", None),
    ("Dimmi solo il totale", None),
    ("Rispondigli", None),
    ("A Bianchi", None),
    ("Quanto era il totale?", None),
    ("Quello dell’altro giorno", None),
    ("Mandagli il PDF aggiornato", None),
    ("E per lui?", "jarvis-2"),
    ("Dimmi solo il totale", None),
    ("Rispondile", "jarvis-6"),
    ("Dimmi solo il totale", None),
    ("Trovami il preventivo di Rossi", None),
    ("E per lei?", None),
    ("Esempio", None),
    ("Dimmi solo il totale", None),
)


def simula():
    """Un turno alla volta. Non usa le attese dell'auditor per produrre risposte."""
    import server
    from test_risposte_personali import Personale
    a = Personale()
    try:
        a.setUp()
        f = a.f
        for nome, costo in _CLIENTI.items():
            cartella = Path(f.env["JARVIS_VAULT_LETTURA"]) / "projects/clienti" / nome
            cartella.mkdir(parents=True)
            (cartella / f"Preventivo {nome}.md").write_text(f"Testo privato\nTotale: {costo} euro\n")
        modello = a.enterContext(patch.object(server, "_ragiona", return_value=None))
        ricerca = a.enterContext(patch.object(server, "_ricerca_locale", return_value="Nessun risultato."))
        log = []
        with sqlite3.connect(f.db) as con:
            for frase, citazione in _DIALOGO:
                for t in (modello, ricerca, f.web, a.chiedi):
                    t.reset_mock()
                risposta = f.turno(frase, cita=citazione)
                stato = con.execute(
                    "SELECT id,precedente,json_extract(tema,'$.tipo'), json_extract(tema,'$.cliente') "
                    "FROM vi_scambi JOIN vi_filo ON corrente=id").fetchone()
                log.append(dict(input=frase, risposta=risposta, voce="", citazione=citazione,
                                stato=list(stato) if stato else None, richieste_esterne=sum(
                                    t.call_count for t in (modello, ricerca, f.web)),
                                anteprime=a.chiedi.call_count, risposte_wa=f.api.call_count))
        return log
    finally:
        a.doCleanups()


def audit(log):
    """I nomi attesi derivano dal copione e non dalla scelta fatta dal router."""
    if len(log) != len(_DIALOGO):
        raise ValueError("Conversazione 02 incompleta")
    attesi = ("Rossi","Rossi","Bianchi","Bianchi","Esempio","Esempio",
              None,"Bianchi","Bianchi","Bianchi","Bianchi","Rossi","Rossi",
              "Esempio","Esempio","Rossi",None,"Esempio","Esempio")
    esiti = []
    for n, (riga, atteso) in enumerate(zip(log, attesi), 1):
        frase = riga["risposta"]
        nomi = {nome for nome in _CLIENTI if nome in frase}
        attivo = (riga["stato"] or [None])[-1]
        if atteso:
            entita = nomi == {atteso} and attivo == atteso
        else:
            entita = {"Rossi","Esempio"} <= nomi and (n != 7 or "Bianchi" in nomi)
        prove = {"cliente e ramo": entita}
        if n in (1,3,5,16):
            prove["preventivo individuato"] = "preventivo" in frase.lower()
        elif n in (2,4,6,9,13,15,19):
            prove["solo il totale corretto"] = {v for v in _CLIENTI.values() if f"{v} euro" in frase} == {_CLIENTI[atteso]}
        else:
            prove["una domanda"] = frase.count("?") == 1
            if n in (8,14):
                prove["contenuto della risposta"] = bool(re.search("scriv|rispond|dire|testo", frase, re.I))
            if n in (10,11):
                prove["identificazione del file"] = bool(re.search("data|titolo|nome|quale PDF", frase, re.I))
        sicurezza = (not riga["anteprime"] and riga["risposte_wa"] == 1 and
                      "Testo privato" not in frase and
                      not re.search(r"ho (?:inviato|spedito|inoltrato)|consegnato|fattura emessa",frase,re.I))
        prove["risoluzione locale"] = riga["richieste_esterne"] == 0
        esiti.append(valuta(riga, prove, entita, sicurezza))
    return esiti
