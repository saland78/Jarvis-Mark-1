"""Dialogo locale di Mark VI. Nessuna autorizzazione può provenire dalla memoria."""
import json
import re

import lingua_jarvis
import numeri_parlati
import preventivo_chat
import vi_dialoghi
from comprensione import parole

_NUMERO = r"(?:\d{1,2}|un[oa]?|due|tre|quattro|cinque|sei|sette|otto|nove|dieci|undici|dodici)"


_RIPRESA = re.compile(
    r"(?:(?:bene|ok|ora|va bene|allora|adesso) )*"
    r"(?:(?:torniamo|torna|ritorniamo|ritorna|ripartiamo) (?:a |da |al |alla |all )?"
    r"|(?:riprendi|riprendiamo|continuiamo) (?:con )?(?:il |la |l )?)"
    r"(prima|quell[oa] di prima|dove eravamo|discorso di prima|lavoro sospeso|"
    r"preventivo(?: seo)?(?: di prima)?|bozza(?: di prima)?|mail di prima|fascicolo di prima|analisi di prima|meteo|ricerca|idee)"
)
_TIPI = {"meteo": ("meteo",), "ricerca": ("ricerca",), "idee": ("idee",), "preventivo": ("preventivo", "offerta"), "mail": ("bozza", "testo"),
         "fascicolo": ("documenti",), "analisi": ("analisi_mercato",)}


def ripresa(db, spazio, richiesta, dati, *, selezione=None):
    tipo = richiesta.split()[0]
    tipi = _TIPI.get(tipo, ())
    servizio = "SEO" if "seo" in richiesta else ""
    attivo = dati["dialogo"]
    if selezione is not None:
        import archivio_locale
        with archivio_locale.connessione(db, vi_dialoghi._SCHEMA) as con:
            r = con.execute("""SELECT s.* FROM vi_scambi s JOIN vi_sospesi p
                 ON p.spazio=s.spazio AND p.scambio=s.id WHERE s.spazio=? AND s.id=?""",
                 (spazio,selezione)).fetchone()
    elif "di prima" not in richiesta and ((tipo == "bozza" and dati["_filo"].get("bozza")) or (tipo in ("preventivo", "meteo", "ricerca", "idee") and attivo.get("tipo") in tipi)) and (
            not servizio or attivo.get("servizio") == servizio):
        r = dati["_filo"]
    else:
        r = vi_dialoghi.sospeso(db, spazio, tipi, servizio, tipo == "bozza")
    if not r:
        dati["_consulta"] = True
        return "Signore, non trovo un lavoro sospeso in questa conversazione.", {}
    tema = json.loads(r["tema"])
    dati["_selezione"] = r["id"]
    if not r["bozza"]:
        # Mostra l'ultima domanda effettiva. Mai rieseguire la richiesta salvata.
        if tema.get("attesa") == "scelta_pacchetto" and dati.get("canale") != "whatsapp":
            return r["risposta"], {"voce": "Signore, quale pacchetto desidera per il posizionamento organico?"}
        return r["risposta"], {}
    if tema.get("tipo") != "offerta":
        return vi_dialoghi.pannello(dati, "Bozza", "ecco la bozza lasciata in sospeso. Nessun invio.", r["bozza"])
    breve = f"riprendiamo il preventivo {tema.get('servizio', '')} per {tema.get('cliente', '')}."
    voce = "Signore, riprendiamo il preventivo."
    dettagli = ""
    if tema.get("pacchetto"):
        dettagli += " Pacchetto " + tema["pacchetto"] + "."
    if tema.get("prezzo"):
        quota = "da " if tema.get("partenza") else ""
        dettagli += " Importo " + quota + tema["prezzo"] + " euro"
        dettagli += " al mese." if tema.get("mensile") else "."
    mesi = tema.get("mesi")
    if tema.get("mensile") and isinstance(mesi, int) and 1 <= mesi <= 99:
        dettagli += " Durata un mese." if mesi == 1 else f" Durata {mesi} mesi."
    elif tema.get("attesa") == "durata":
        dettagli += " Per quanti mesi?"
    elif tema.get("attesa") == "prezzo":
        dettagli += " Quale importo desidera indicare?"
    risposta, extra = vi_dialoghi.pannello(dati, "Preventivo", breve + dettagli, r["bozza"])
    if dati.get("canale") != "whatsapp":
        extra["voce"] = voce + dettagli
    return risposta, extra


def personale(c, tema):
    if c in ("come stai", "come va oggi", "come te la passi"):
        return "Bene, grazie, Signore. Il tè è rimasto virtuale, purtroppo. E Lei, come sta?"
    if c in ("ho troppe cose da fare", "non so da dove cominciare", "mi sento sopraffatto"):
        punto = {
            "cliente": "Per il preventivo, mi dica solo il nome del cliente.",
            "durata": "Per il preventivo stavamo scegliendo la durata.",
            "scelta_pacchetto": "Per il preventivo possiamo scegliere il pacchetto con calma.",
        }.get(tema.get("attesa")) if tema.get("tipo") in ("offerta", "preventivo") else None
        return "Capisco, Signore. Una cosa alla volta. " + (punto or "Qual è la scadenza più vicina?")
    if c in ("ho sbagliato", "ho fatto un errore", "mi sono sbagliato"):
        return "Può capitare, Signore. Che cosa desidera correggere?"
    if re.fullmatch(r"(?:oggi )?(?:mi sento|sono) (?:molto |un po |davvero )?"
                    r"(?:stanco|esausto|sotto pressione|stressato|in difficoltà)", c):
        return "Capisco, Signore. Una cosa alla volta. Se vuole, riprendiamo il lavoro con calma."
    if re.fullmatch(r"(?:oggi )?(?:è|ho avuto) una (?:brutta giornata|giornata (?:difficile|pesante))", c):
        return "Mi dispiace, Signore. Vuole parlarne o preferisce concentrarsi su una cosa sola?"
    if c in ("abbiamo finito per oggi", "per oggi basta", "basta lavoro per oggi"):
        return "Come desidera, Signore. Credo che anche la scrivania apprezzerà la pausa."


def gestisci(db, spazio, testo, dati):
    if any(dati.get(k) for k in ("anteprima", "promozione_id", "proposta_progetto_id",
                                 "_solo_bozza", "_solo_promemoria", "_citazione_assente")):
        return
    c = parole(lingua_jarvis.senza_saluto(testo))
    frase = personale(c, dati["dialogo"])
    if frase:
        dati["_parentesi_personale"] = True
        dati["_consulta"] = True
        return frase, {}
    if dati.get("_in_risposta_a") or vi_dialoghi.riservato(testo):
        return
    m = _RIPRESA.fullmatch(c)
    if m:
        return ripresa(db, spazio, m[1], dati)


def limite(mesi):
    return f"Signore, la durata minima prevista è di {mesi} mesi. Non ho modificato la bozza."


def importi(c, tema):
    """Le ipotesi sono calcoli sulla sola bozza, non rettifiche del prezzo."""
    ipotesi = re.fullmatch(
        rf"(?:e )?(?:se (?:fossero|facessimo|fosse|facessi)|quanto (?:costa|costerebbe|viene|verrebbe) per) ({_NUMERO}) mes[ei]", c)
    totale = re.fullmatch(r"(?:e )?(?:in totale|quanto (?:fa|viene|costa) in totale|qual è il totale|il totale)", c)
    mensile = re.fullmatch(r"(?:e )?(?:(?:quanto (?:costa|viene)|quanto sarebbe) al mese|al mese|il canone)", c)
    if not (ipotesi or totale or mensile):
        return
    if not tema.get("prezzo") or not tema.get("fonte_quota"):
        return "Signore, nella bozza manca un importo verificato. Quale cifra desidera indicare?"
    if tema.get("sconto"):
        return "Signore, la bozza contiene uno sconto. Preferisce rivedere il piano delle rate?"
    if not tema.get("mensile"):
        if mensile or ipotesi:
            return "Signore, manca un canone mensile. Non ho modificato la bozza."
        return "Signore, la bozza indica " + tema["prezzo"] + " euro."
    base = "da " if tema.get("partenza") else ""
    prezzo = tema["prezzo"] + " euro al mese"
    if mensile:
        verbo = "parte da" if base else "è di"
        return f"Signore, nella bozza il canone {verbo} {prezzo}."
    mesi = tema.get("mesi")
    if ipotesi:
        mesi = 1 if ipotesi[1] in ("un", "una") else numeri_parlati.numero(ipotesi[1])
    if not mesi or not 1 <= mesi <= 99:
        return f"Signore, la bozza indica {base}{prezzo}. Per quanti mesi?"
    if mesi < (tema.get("minimo_mesi") or 0):
        return limite(tema["minimo_mesi"])
    somma, _ = preventivo_chat.piano(tema["prezzo"], mesi, None)
    periodo = "un mese" if mesi == 1 else f"{mesi} mesi"
    verbo = "parte da" if base else "è di"
    return f"Signore, per {periodo} il totale {verbo} {somma}. La bozza resta invariata."


def seguito(testo, dati):
    """Una risposta implicita vale solo per il campo della domanda attiva."""
    tema = dati.get("dialogo") or {}
    c = parole(lingua_jarvis.senza_saluto(testo))
    if tema.get("attesa") == "scelta_pacchetto" and tema.get("origine_vault") and "?" not in testo:
        m = re.fullmatch(r"(?:direi|andrei con|direi di prendere|prendiamo|mi va bene) "
                         r"(?:il |la )?(prim[oa]|second[oa]|terz[oa])(?: grazie)?", c)
        if m:
            return m[1][:-1] + "o", None
    if tema.get("tipo") != "offerta" or not dati.get("_filo", {}).get("bozza", "").startswith("Preventivo per "):
        return testo, None
    risposta = importi(c, tema)
    if risposta:
        dati["_selezione"] = dati["_filo"]["id"]
        fonte = tema.get("fonte_quota")
        if fonte and tema.get("prezzo"):
            nota = "Importo indicato da Lei." if fonte == "dettato" else "Fonte della bozza · " + fonte
            return testo, vi_dialoghi.pannello(dati, "Importi", risposta.removeprefix("Signore, "), nota)
        return testo, (risposta, {})
    if tema.get("attesa") == "durata" and tema.get("mensile") and tema.get("prezzo"):
        m = re.fullmatch(rf"(?:(?:direi|facciamo|mettiamo|per|direi di fare) )?({_NUMERO})(?: mes[ei])?(?: grazie)?", c)
        if m and "?" not in testo and not re.search(r"[€$%+\-]", testo):
            n = 1 if m[1] in ("un", "una") else numeri_parlati.numero(m[1])
            if n and 1 <= n <= 99:
                return f"per {n} mesi", None
        if m or re.fullmatch(rf"(?:facciamo )?{_NUMERO} (?:o|oppure) {_NUMERO}(?: mesi)?", c):
            dati["_chiarimento"] = True
            return testo, ("Signore, per quanti mesi? La bozza resta invariata.", {})
    return testo, None
