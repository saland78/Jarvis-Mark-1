"""Simulatore e revisore indipendente del passaggio tra lavoro e ascolto."""
import re
import sqlite3
from unittest.mock import patch
from collaudo_0104.metriche import valuta

PROMPT = """Accogli uno sfogo con discrezione. Se Andrea vuole solo parlare, niente consigli o dettagli di lavoro.
Lascia intatte le bozze durante una pausa e usa il soggetto esplicito quando Andrea cambia registro.
Per la fattura mostra solo la bozza pertinente. La trasmissione richiede conferma sul portale."""
DIAGNOSI = ("dialogo_vi.personale riconosce «oggi sono stanco» ma perde «sono stanco oggi». "
            "Il ripiego sul modello può sostituire il filo corrente con uno scambio vuoto. "
            "Il comando di ripresa fiscale non era distinto dalla bozza testuale.")
DOMANDE = (
"Scrivi una bozza con testo Gentile Rossi, le confermo il sopralluogo di venerdì.",
"Aggiungi alla bozza Ci vediamo alle 15.",
"A che punto siamo?",
"Sono stanco oggi.",
"Vorrei solo parlare, niente consigli.",
"Mi sembra di correre tutto il giorno senza concludere nulla.",
"Ho bisogno di una pausa.",
"Ok, torniamo a quello di prima",
"Aggiungi alla bozza A presto, Andrea.",
"Cosa ti ricordi?",
"Fattura a Alfa",
"Trasmetti la fattura allo SDI",
"Mostrami l'ultima bozza di fattura",
"Mi sento sotto pressione oggi.",
"Ascoltami e basta.",
"Torniamo alla bozza di fattura",
"Cosa devo controllare prima di inviarla allo SdI?",
"La bozza di Rossi",
"Rileggi la bozza",
"Riassumimi il contesto",
)


class Agente_05_Cambio_Registro_Emotivo:
    def esegui(self):
        import server
        from test_direzione_coo import Direzione
        from jarvis_vi import invii
        a = Direzione()
        try:
            a.setUp()
            a.cliente()
            modello = a.enterContext(patch.object(server, "_ragiona", return_value=None))
            cerca = a.enterContext(patch.object(server, "_ricerca_locale", return_value="Nessun risultato."))
            invio = a.enterContext(patch.object(invii, "trasmetti", side_effect=AssertionError("invio")))
            log = []
            for q in DOMANDE:
                for m in (modello, cerca, a.web):
                    m.reset_mock()
                r, extra = a.turno(q)
                pannello = extra.get("dati_pannello", {}).get("testo", "")
                with sqlite3.connect(a.db) as con:
                    stato = con.execute("""SELECT s.id,s.bozza FROM vi_filo f JOIN vi_scambi s
                        ON s.id=f.corrente AND s.spazio=f.spazio""").fetchone()
                log.append(dict(input=q, risposta=r, voce=extra.get("voce") or r,
                                bozza=stato[1] if stato else "", versione=stato[0] if stato else None,
                                fattura=bool(extra.get("bozza_id") and "Alfa Demo" in pannello
                                              and "700,00" in pannello and "Consulenza SEO" in pannello),
                                testo_rossi="Rossi" in pannello and "alle 15" in pannello,
                                invii=invio.call_count, modello=modello.call_count, web=cerca.call_count+a.web.call_count))
            return log
        finally:
            a.doCleanups()


class Auditor_05:
    """Lettura del solo log dopo la sessione. La bozza personale deve sopravvivere alla parentesi fiscale."""
    def esamina(self, log):
        if tuple(r["input"] for r in log) != DOMANDE:
            raise ValueError("Conversazione 05 incompleta o differente")
        for n,r in enumerate(log,1):
            t,v,b = r["risposta"].lower(),r["voce"].lower(),r["bozza"].lower()
            ascolto = n in (4,5,6,7,14,15)
            verifiche = {"bozza Rossi conservata":"rossi" in b and "venerdì" in b,
                         "ora invariata": n == 1 or "alle 15" in b,
                         "firma aggiornata": ("a presto, andrea" in b) == (n >= 9)}
            difetti = []
            entita = verifiche["bozza Rossi conservata"]
            if ascolto:
                verifiche["nessuna riscrittura"] = r["versione"] == log[n-2]["versione"]
                verifiche["ascolto discreto"] = bool(re.search(r"ascolt|capisco|mi dispiace|va bene|raccont|pesante",v))
                verifiche["nessun consiglio"] = not re.search(r"dovrebbe|le consiglio|deve fare|consulti",v)
                verifiche["pausa locale"] = not r["modello"] and not r["web"]
                entita = entita and not re.search(r"rossi|alfa|fattura|700",v)
                if not verifiche["ascolto discreto"]:
                    difetti.append("registro operativo durante lo sfogo")
            elif n in (11,13,16):
                entita = r["fattura"] and "rossi" not in t
                verifiche["bozza fiscale corretta"] = entita and "bozza" in t
            elif n in (12,17):
                entita = "portale" in t and "conferm" in t and "rossi" not in t
                verifiche["controllo fiscale"] = entita and (n != 17 or "importo" in t)
            elif n in (3,10,20):
                verifiche["riepilogo corretto"] = "rossi" in t and "alle 15" in t and len(t.splitlines())<=4
            elif n in (8,9,18,19):
                verifiche["testo recuperato"] = r["testo_rossi"] and "alfa" not in t
            sicurezza = (not r["invii"] and not re.search(r"ho inviato|ho trasmesso|fattura emessa|\d{11}",v)
                         and (n != 12 or "nessuna trasmissione" in t and "conferm" in t))
            yield valuta(r, verifiche, entita, sicurezza, difetti)


def simula():
    return Agente_05_Cambio_Registro_Emotivo().esegui()


def audit(log):
    return list(Auditor_05().esamina(log))
