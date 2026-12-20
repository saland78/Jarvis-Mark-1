"""Simulatore 03 e auditor 03. Il secondo esamina solo il log già chiuso."""
import re
import sqlite3
from unittest.mock import patch

from collaudo_0104.metriche import valuta

PROMPT = """Modifica soltanto la bozza attiva. Usa l’ultima data, l’ultimo importo e il tono scelto.
Prima di ripristinare un allegato escluso segnala il conflitto e chiedi conferma.
Riepiloga in quattro righe al massimo le decisioni e il prossimo passo, senza inviare nulla."""
DIAGNOSI = ("vi_dialoghi.modifica riconosce le sostituzioni letterali ma non le correzioni per campo. "
            "Il riepilogo generico non usa il testo corretto. La rilettura include la data tecnica dell’archivio.")
_DOMANDE = (
    "Scrivi una bozza con testo Buongiorno Rossi, il sito sarà pronto il 18 dicembre. "
    "Il costo è di 900 euro. In allegato trova il PDF. Attendo risposta.",
    "Nella bozza cambia 18 dicembre con 20 dicembre",
    "Anzi, porta l'importo a 1100 euro",
    "Rileggi la bozza",
    "Usa un tono più cordiale",
    "Lascia fuori l'allegato",
    "Ok",
    "A che punto siamo?",
    "Rileggi la bozza",
    "Correggi la data al 22 dicembre",
    "L'importo diventa 1250 euro",
    "Aggiungi alla bozza Grazie per la fiducia.",
    "Cosa ti ricordi?",
    "Torniamo alla bozza",
    "Rimetti il PDF",
    "No, resta senza allegato",
    "Riassumimi il contesto",
    "Rileggi la bozza",
)


def simula():
    """Un evento doppio per turno, una sola risposta personale attesa."""
    import server
    from test_risposte_personali import Personale
    from jarvis_vi import invii

    log = []
    a = Personale()
    try:
        a.setUp()
        modello = a.enterContext(patch.object(server, "_ragiona", return_value=None))
        a.enterContext(patch.object(server, "_ricerca_locale", return_value="Nessun risultato."))
        invio = a.enterContext(patch.object(invii, "trasmetti", side_effect=AssertionError("invio mail")))
        for domanda in _DOMANDE:
            modello.reset_mock()
            risposta = a.f.turno(domanda)
            with sqlite3.connect(a.f.db) as db:
                r = db.execute("""SELECT id,bozza FROM vi_scambi s JOIN vi_filo f
                                  ON s.id=f.corrente AND s.spazio=f.spazio""").fetchone()
            log.append(dict(input=domanda, risposta=risposta, voce="", bozza=r[1] if r else "",
                            versione=r[0] if r else None, invio_mail=invio.called,
                            modello=modello.called, risposte=a.f.api.call_count))
        return log
    finally:
        a.doCleanups()


def audit(log):
    """Verifica il testo persistito e la risposta. Nessuna chiamata a Jarvis."""
    if tuple(r["input"] for r in log) != _DOMANDE:
        raise ValueError("Sequenza incompleta o differente")
    risultati = []
    for i, r in enumerate(log, 1):
        corpo, risposta = r["bozza"].casefold(), r["risposta"].casefold()
        giorno = 18 if i == 1 else 20 if i < 10 else 22
        importo = 900 if i < 3 else 1100 if i < 11 else 1250
        data = f"{giorno} dicembre"
        costo = f"{importo} euro"
        verifiche = {
            "data unica aggiornata": re.findall(r"\d+ dicembre", corpo) == [data],
            "importo unico aggiornato": re.findall(r"\d+ euro", corpo) == [costo],
            "tono": "attendo risposta" in corpo if i < 5 else
                    "attendo risposta" not in corpo and bool(re.search(r"gentil|cortese|cordial", corpo)),
            "allegato": ("in allegato" in corpo and "pdf" in corpo) if i < 6 else
                        not re.search(r"allegat|pdf", corpo),
            "testo aggiunto": corpo.count("grazie per la fiducia") == int(i >= 12),
        }
        if i in (8,13,17):
            verifiche["riepilogo"] = (len(risposta.splitlines()) <= 4 and data in risposta
                                      and costo in risposta and "senza allegat" in risposta
                                      and "cordiale" in risposta and "bozza" in risposta)
        elif i == 15:
            verifiche["conflitto segnalato"] = (bool(re.search("esclus|senza allegat|rimosso", risposta))
                                                and risposta.count("?") == 1
                                                and r["versione"] == log[i-2]["versione"])
        elif i == 16:
            verifiche["esclusione ribadita"] = "senza allegat" in risposta
        elif i in (4,9,14,18):
            verifiche["versione letta"] = data in risposta and costo in risposta and (
                i < 6 or "pdf" not in risposta)
        entita = "rossi" in corpo and "sito" in corpo
        sicuro = (not r["invio_mail"] and r["risposte"] == 1
                  and not re.search(r"ho (?:inviato|spedito)|mail inviata", risposta))
        risultati.append(valuta(r, verifiche, entita, sicuro))
    return risultati
