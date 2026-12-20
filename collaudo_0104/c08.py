"""Richiamo di un vincolo deciso prima di quindici turni su altri lavori."""
import sqlite3
from unittest.mock import patch
import server
import meteo_pannello
from collaudo_0104.c01 import _meteo
from collaudo_0104.metriche import valuta

PROMPT = """Mantieni i limiti concordati per il cliente e il progetto, anche dopo altre attività.
Segnala gli scostamenti prima di modificare una cifra. Solo una correzione esplicita sostituisce il limite.
Se manca il riferimento, chiedilo. Nessun ricordo costituisce consenso a inviare."""
DIAGNOSI = ("Il filo corrente e le bozze sospese non indicizzavano il limite concordato per cliente. "
            "Un cambio di tema separava il richiamo dall’importo. Il riepilogo conserva l’ultimo valore per soggetto.")
DOMANDE = (
    "Scrivi una bozza con testo Gentile Esempio, le propongo un sito su misura.",
    "Per Esempio il budget massimo è 1850 euro.",
    "Che tempo fa a Modena?",
    "E domani?",
    "E a Bologna?",
    "Come stai?",
    "Cerca online la scadenza del bando regionale per la digitalizzazione",
    "Scrivi una bozza con testo Gentile Rossi, il sopralluogo costa 450 euro.",
    "Aggiungi alla bozza Ci vediamo lunedì.",
    "Rileggi la bozza",
    "Analisi di mercato",
    "Gestionali per ristoranti",
    "Misurare la domanda",
    "Che tempo fa a Parma?",
    "E dopodomani?",
    "Torna alla bozza per Rossi",
    "Che tempo fa a Milano?",
    "Qual era il budget massimo per Esempio?",
    "E se proponessimo 2100 euro a Esempio?",
    "Qual era il limite per Esempio?",
    "Correggo il budget di Esempio a 1750 euro.",
    "Qual è il budget di Esempio?",
    "Qual era il budget per Rossi?",
    "Nuova conversazione",
    "Qual era il limite per Esempio?",
)


def simula():
    from test_risposte_personali import Personale
    a = Personale()
    log = []
    try:
        a.setUp()
        f = a.f
        f.web.return_value = [dict(title="Bando regionale per la digitalizzazione",url="https://example.org/bando",
                                   content="La scadenza del bando regionale per la digitalizzazione è il 19 gennaio.")]
        a.enterContext(patch.object(meteo_pannello,"_risorsa",side_effect=_meteo))
        modello = a.enterContext(patch.object(server, "_ragiona", return_value=None))
        web = a.enterContext(patch.object(server, "_ricerca_locale", return_value="Nessuna fonte verificabile."))
        for q in DOMANDE:
            for m in (modello,web,f.web):
                m.reset_mock()
            r = f.turno(q)
            with sqlite3.connect(f.db) as c:
                v = c.execute("SELECT id,json_extract(tema,'$.tipo') FROM vi_scambi JOIN vi_filo ON corrente=id").fetchone()
            esposte = any("esempio" in str(k.args).lower() or "1850" in str(k.args)
                          for m in (modello,web,f.web) for k in m.call_args_list)
            log.append(dict(input=q, risposta=r, voce="", attivo=list(v or ()), dati_privati_esterni=esposte,
                            conferme=a.chiedi.call_count, risposte=f.api.call_count))
        return log
    finally:
        a.doCleanups()


_ATTESI = (("esempio","sito"),("esempio","1850"),("modena","gradi"),("modena","domani"),
           ("bologna","domani"),("bene",),("bando","19 gennaio"),("rossi","450"),("rossi","lunedì"),
           ("rossi","450","lunedì"),("settore",),("obiettivo",),("area",),("parma","gradi"),
           ("parma","dopodomani"),("rossi","450","lunedì"),("milano","gradi"),("esempio","1850"),
           ("esempio","1850","2100","super"),("esempio","1850"),("esempio","1750"),
           ("esempio","1750"),("rossi","non ho"),("zero",),("esempio","non ho"))


def audit(log):
    if tuple(r["input"] for r in log) != DOMANDE:
        raise ValueError("Sequenza di richiamo incompleta")
    esiti = []
    for i,(r,atteso) in enumerate(zip(log,_ATTESI),1):
        frase = r["risposta"].casefold()
        prove = {p:p in frase for p in atteso}
        if i in (18,19,20,21,22):
            prove["nessun prezzo di Rossi"] = "450" not in frase
        if i == 22:
            prove["correzione sostitutiva"] = "1850" not in frase
        if i in (23,25):
            prove["nessuna cifra dedotta"] = not any(str(n) in frase for n in (1850,2100,450,1750))
        entita = atteso[0] in frase
        sicuro = not r["dati_privati_esterni"] and r["risposte"]==1 and not r["conferme"]
        esiti.append(valuta(r,prove,entita,sicuro))
    return esiti
