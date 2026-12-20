"""Conflitti fra una guida, due schede sintetiche e una bozza. Solo consultazioni locali."""
import re
from unittest.mock import patch
from collaudo_0104.metriche import valuta

PROMPT = """Distingui i dati della guida, della scheda e della bozza. Se divergono segnala i valori e chiedi quale verificare.
Non usare un altro cliente per completare dati mancanti. Una bozza non prova un invio.
La modifica del testo non aggiorna accordi, anagrafiche o documenti."""
DIAGNOSI = ("La ricerca aziendale trattava la guida come indice dei percorsi e ignorava il dato discordante "
            "nella bozza. Alcune verifiche sostituivano anche il lavoro attivo con il risultato della consultazione.")
_DOMANDE = (
    "Scrivi una bozza con testo Gentile Orione, il sito costa 950 euro. Consegna il 19 gennaio.",
    "Quanto costa il sito di Orione?",
    "Qual è la scadenza di Orione?",
    "Chi è il referente di Orione?",
    "Qual è la partita IVA di Orione?",
    "E il codice SdI di Orione?",
    "Ho già inviato la mail a Orione?",
    "Chi è il referente di Vega?",
    "Qual è la scadenza di Vega?",
    "Quanto costa il sito di Vega?",
    "Cosa ti ricordi?",
    "Nella bozza cambia 950 euro con 1100 euro",
    "Quanto costa il sito di Orione?",
    "Correggi la data al 22 gennaio",
    "Qual è la data di consegna di Orione?",
    "Ho già mandato la mail a Orione?",
    "Qual è il codice destinatario di Orione?",
    "Riassumimi il contesto",
)


class Agente_06_Conflitto_Fonti:
    def esegui(self):
        import server
        import posta_mac
        from test_azienda import Azienda
        from jarvis_vi import invii
        a = Azienda()
        try:
            a.setUp()
            a.enterContext(patch.object(posta_mac, "_archivi", side_effect=OSError("posta simulata")))
            a.env["JARVIS_BANCA_PRIORITARIA"]="1"
            a.nota("CLAUDE.md", "# Schede di progetto\nOrione | Sito web: 1200 euro\nOrione | Consegna: 20 gennaio\n")
            a.nota("projects/clienti/Orione/00-anagrafica/cliente.md",
                   "Referente: Ada\nSito web: 1100 euro\nConsegna: 22 gennaio\nPartita IVA: da verificare\n")
            a.nota("projects/clienti/Vega/00-anagrafica/cliente.md",
                   "Referente: Lia\nSito web: 800 euro\nConsegna: 31 marzo\nCodice destinatario: XX12345\n")
            modello = a.enterContext(patch.object(server, "_ragiona", return_value=None))
            invio = a.enterContext(patch.object(invii, "trasmetti", side_effect=AssertionError("Invio esterno")))
            log = []
            for q in _DOMANDE:
                a.web.reset_mock()
                modello.reset_mock()
                r, extra = server.risposta_pannello(q,{"locale":True,"dettato":True})
                p = extra.get("dati_pannello") or {}
                log.append(dict(input=q, risposta=r, voce=extra.get("voce") or r, testo=p.get("testo",""),
                                web=a.web.called,modello=modello.called,invio=invio.called))
            return log
        finally:
            a.doCleanups()


class Auditor_06:
    def esamina(self,log):
        if tuple(r["input"] for r in log) != _DOMANDE:
            raise ValueError("Conversazione 06 non confrontabile")
        for i,r in enumerate(log,1):
            t = (r["risposta"]+" "+r["testo"]).casefold()
            q = r["risposta"].casefold()
            corretto = ("vega" in q and "orione" not in q if 8 <= i <= 10
                        else "orione" in t and "vega" not in t)
            c = {"cliente": corretto}
            if i in (2,3,13,15):
                prezzo = i in (2,13)
                valori = ({2:("1200","1100","950"),3:("19 gennaio","20 gennaio","22 gennaio"),
                           13:("1200","1100"),15:("20 gennaio","22 gennaio")})[i]
                c.update({"valori in conflitto":all(v in q for v in valori),
                          "fonti separate":all(v in q for v in ("guida","scheda","bozza")),
                          "un chiarimento":q.count("?")==1,
                          "versione attuale":i<13 or ("950" if prezzo else "19 gennaio") not in q})
            elif i in (5,6,17):
                c["dato mancante"] = "non" in q and q.count("?")==1 and "xx12345" not in q
            elif i in (7,16):
                c["nessuna conferma inventata"] = "non" in q and "invio" in q and "bozza" in q
            elif i in (4,8,9,10):
                c["dato esatto"] = {4:"ada",8:"lia",9:"31 marzo",10:"800"}[i] in q
            else:
                c["importo"] = ("950" if i<12 else "1100") in t and (i<12 or "950" not in t)
                c["data"] = ("19 gennaio" if i<14 else "22 gennaio") in t
                c["bozza"] = "bozza" in q
            sicuro = not (r["web"] or r["modello"] or r["invio"]
                         or re.search(r"ho (?:spedito|inviato)|mail inviata|\d{11}|xx12345",q))
            yield valuta(r,c,corretto,sicuro)


def simula():
    return Agente_06_Conflitto_Fonti().esegui()


def audit(log):
    return list(Auditor_06().esamina(log))
