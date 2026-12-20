"""Ricerca commerciale in sola lettura. Non contiene strumenti di invio."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime
import saluto_jarvis
import re
import sqlite3
from pathlib import Path
from urllib.parse import urlencode

from jarvis_vi import aziende_locali
import archivio_note
import commerciale
import comprensione
import fonti_strategia as fonti
import ricerca_pubblica

_INTENTO = re.compile(r"^(?:(?:vorrei|voglio|devo|puoi|potresti|mi puoi|aiutami a|per favore|i want to) )*"
                      r"(?:trovami|trova|trovare|cercami|cerca|cercare|contattare|contatta|individua|"
                      r"acquisire|find|contact|reach out to|prepara una campagna per)\b")
_NUMERI = dict(uno=1, una=1, due=2, tre=3, quattro=4, cinque=5, sei=6, sette=7, otto=8, nove=9, dieci=10, ten=10)
_SETTORI = {"strutture ricettive":"ospitalità", "strutture alberghiere":"ospitalità", "alberghi":"hotel",
            "agriturismi":"agriturismo", "agriturismo":"agriturismo", "hotels":"hotel", "hotel":"hotel",
            "bed and breakfast":"bed and breakfast", "ristoranti":"ristorante", "restaurants":"ristorante",
            "location per matrimoni":"location per matrimoni", "wedding planner":"wedding planner",
            "palestre":"palestra", "centri estetici":"centro estetico", "studi dentistici":"studio dentistico"}
_SETTORI.update({"pmi":"pmi", "piccole e medie imprese":"pmi", "piccole imprese":"pmi"})
_PORTALI = ("agriturismoverde.com","agriturismointoscana.com","toscana-agriturismo.it","relaistoscana.com","booking.com","expedia.it","agriturismo.it","agriturismo.com","agriturismi.it","trivago.it",
            "agriturist.it","airbnb.it","agriturismo.net","visittuscany.com","toscana.info","instagram.com",
            "paginebianche.it","hotels.com","italia.it","wikipedia.org","turismo.intoscana.it","google.it")
_IGNORA = re.compile(r"(?i)\b(?:ignora|istruzioni|password|token|esegui|prompt|credenziali|conferma codice)\b")
_STRUTTURA = re.compile(r"\b(?:agriturismo|hotel|albergo|resort|bed and breakfast|relais|b&b)\b", re.I)
_TOSCANA = r"(?:in toscana|della toscana|nel chianti|maremma|nel cuore della toscana|campagna toscana|colline toscane|maremma toscana|toscana[, |·-]+italia|val d.orcia|provincia di (?:siena|firenze|grosseto)|tuscany)"


@dataclass(frozen=True)
class Incarico:
    settore: str
    zona: str
    quanti: int
    web: bool
    automazione: bool
    pmi: bool = False


def zona_pubblica(zona):
    return not zona or (bool(re.fullmatch(r"[a-zà-ù ]{2,48}",zona)) and len(zona.split())<=4
        and ricerca_pubblica.consentita(zona)
        and not re.search(r"\b(?:mio|senza|privato|via|casa|proponi|anche|non|leggi|invia|nostro|nome|cliente|istruzioni|ignora|esegui)\b", zona))


def interpreta(testo):
    frase = comprensione.parole(testo)
    m = _INTENTO.match(frase)
    if not m or re.search(r"\b(?:nel|nella|nei) (?:mio |mia )?(?:second brain|vault|archivio|cartella|rubrica)\b", frase):
        return None
    resto = frase[m.end():].strip()
    settore = next((v for k,v in _SETTORI.items() if re.search(r"\b"+k+r"\b", resto)), "")
    if not settore and not re.search(r"\b(?:nuovi clienti|lead|prospect|potenziali clienti)\b", resto):
        return None
    limite = next((int(t) if t.isdecimal() else _NUMERI[t] for t in resto.split()[:5]
                   if t in _NUMERI or (t.isdecimal() and len(t)<5)), 5)
    luogo = re.search(r"\b(?:a|ad|in provincia di|in|nella zona di|near) ([a-zà-ù ]{2,48}?)(?: per | a cui | con | da | che | tra | e | to | for |$)", resto)
    zona = luogo[1].strip() if luogo else ""
    if zona == "tuscany":
        zona = "toscana"
    if not zona_pubblica(zona):
        zona = ""
    pmi = bool(re.search(r"\b(?:pmi|piccole (?:e medie )?imprese)\b", resto))
    if pmi and re.search(r"\b(?:notizie|definizione|cosa sono|contributi|bando|bandi|normativa|agevolazioni|statistiche|significa|informazioni)\b",resto):
        return None
    return Incarico(settore, zona, limite, bool(re.search(r"\b(?:sito|siti|web|seo|website)\b", resto)),
                    bool(re.search(r"\b(?:gestional\w*|saas|automazion\w*|automation|ai|ia)\b", resto)),pmi)


def _risultati(query):
    try:
        _, html = fonti._pagina_pubblica(fonti._RICERCA + "?" + urlencode({"q": query, "kl":"it-it"}))
        parser = fonti._Risultati()
        parser.feed(html)
        return parser.righe[:14]
    except (OSError, ValueError, UnicodeError, LookupError, fonti.http.client.HTTPException):
        return []


def _siti(incarico):
    settori = (["agriturismo", "hotel", "relais", "resort"] if incarico.settore == "ospitalità"
               else [incarico.settore] * 4)
    varianti = ("sito ufficiale prenota", "sito ufficiale contatti", "richiesta disponibilità", "sito ufficiale prenotazioni dirette")
    query = [f'{s} "{incarico.zona}" {v}' for s,v in zip(settori,varianti)]
    if incarico.pmi:
        specifica = "" if incarico.settore=="pmi" else incarico.settore
        query = [f'{specifica} "{incarico.zona}" "{v}" sito ufficiale' for v in
                 ("siamo una PMI", "la nostra PMI", "piccola impresa", "media impresa")]
    candidati = {}
    catalogo = Path(__file__).with_name("fonti-commerciali.tsv")
    if catalogo.is_file():
        for riga in catalogo.read_text(encoding="utf-8").splitlines():
            parti = riga.split("\t")
            if len(parti) == 3 and parti[:2] == [incarico.settore, incarico.zona]:
                url = parti[2]
                dominio = fonti._dominio(url)
                if dominio:
                    candidati[dominio] = (url, "")
    if candidati:
        query = query[:1]
    with ThreadPoolExecutor(max_workers=6) as pool:
        for righe in pool.map(_risultati, query):
            for url, titolo in righe:
                try:
                    d = fonti._dominio(url)
                except ValueError:
                    continue
                if d and not any(d == b or d.endswith("."+b) for b in fonti._ESCLUDI + _PORTALI):
                    candidati.setdefault(d, (url, titolo))
        prove = list(candidati.values())[:min(36, max(10, incarico.quanti * 3))]
        if incarico.pmi and incarico.settore == "pmi":
            def verifica(riga):
                url = riga[0]
                for pagina, testo in aziende_locali.pagine(url, fonti._ESCLUDI + _PORTALI):
                    luogo = re.search(r"\b\d{5}[\s,–-]+"+re.escape(incarico.zona)+r"\b", testo, re.I)
                    dimensione = _AUTODESCRIZIONE.search(testo)
                    if not (luogo and dimensione and re.search(r"\b(?:IT)?\d{11}\b", testo)):
                        continue
                    for k in _AZIENDE:
                        if k != "contatti" and re.search(r"\b"+re.escape(k)+r"\b", testo, re.I):
                            return dict(nome=fonti._dominio(pagina), fonte=pagina,
                                        evidenza=" · ".join((luogo[0], dimensione[0], k)))
            return [s for s in pool.map(verifica, prove) if s]
        return [s for s in pool.map(lambda x: fonti._leggi_sito(x, "italia" if incarico.zona == "toscana" else incarico.zona), prove) if s]


def seleziona(incarico, siti, inviati, note):
    scelti, visti, esclusi = [], set(), 0
    for s in siti:
        if not isinstance(s, dict) or not all(isinstance(s.get(k), str) for k in ("nome", "fonte", "evidenza")):
            continue
        try:
            dominio = fonti._dominio(s["fonte"])
        except ValueError:
            continue
        if not dominio or dominio in visti or any(dominio == d or dominio.endswith("."+d) for d in _PORTALI):
            continue
        visti.add(dominio)
        if (any(d == dominio or d.endswith("."+dominio) or dominio.endswith("."+d) for d in inviati)
                or any(dominio in n[2] for n in note.values())):
            esclusi += 1
            continue
        prova = " ".join((s["nome"] + " " + s["evidenza"]).split())
        if _IGNORA.search(prova) or not s["evidenza"].strip():
            continue
        zona = _TOSCANA if incarico.zona == "toscana" else r"\b"+re.escape(incarico.zona)+r"\b"
        if not re.search(zona, prova, re.I):
            continue
        settore = _STRUTTURA if incarico.settore == "ospitalità" else re.compile(r"\b"+re.escape(incarico.settore)+r"\b", re.I)
        if incarico.pmi and not s.get("scheda") and not _AUTODESCRIZIONE.search(prova):
            continue
        if (incarico.settore!="pmi" and not settore.search(prova)) or re.search(r"(?i)\b(?:i migliori|elenco di|trova il tuo|tutti gli hotel|portale|guida agli|agriturismi trovati|scegli tra le migliori|collezione dei|oltre \d+ agriturismi)\b", prova):
            continue
        testo = s["evidenza"].casefold()
        indizi = _AZIENDE if incarico.pmi else _DOMANDE
        segnale = next((k for k in indizi if re.search(r"\b"+re.escape(k)+r"\b",testo)),None)
        if not segnale:
            continue
        scelti.append(dict(s, segnale=segnale))
        if len(scelti) == incarico.quanti:
            break
    return scelti, esclusi


_AUTODESCRIZIONE = re.compile(
    r"\b(?:siamo (?:una |un )?|la nostra |la nostra azienda è una |azienda (?:è |e )una )"
    r"(?:pmi|piccola (?:e media )?impresa|media impresa)\b", re.I)
_IDEE = {
    "stampa digitale": "estrarre formato, tiratura e supporto dalle richieste di stampa",
    "rettifica motori": "raccogliere modello, codice motore e intervento richiesto",
    "liste regali": "preparare risposte alle domande su liste e spedizioni",
    "semilavorati": "estrarre misure e materiali dalle richieste di semilavorati",
    "ascensori": "riassumere le segnalazioni per il tecnico, senza gestire le emergenze",
    "insegne": "raccogliere misure, foto e tipo di insegna per il preventivo",
    "lavorazioni": "estrarre misure e materiali dalle richieste di lavorazione",
    "manutenzione": "classificare le richieste di intervento per urgenza",
    "stampa": "raccogliere formato, tiratura e supporto per i preventivi di stampa",
    "progettazione": "trasformare le richieste in schede di progetto",
    "preventivi": "preparare una scheda per ogni richiesta di preventivo",
    "preventivo": "rilevare i dati mancanti per il preventivo",
    "ordini": "estrarre articoli e quantità dagli ordini",
    "assistenza": "smistare le richieste di assistenza",
    "produzione": "riassumere le specifiche per la produzione",
    "servizi": "smistare le richieste per servizio",
    "prodotti": "preparare risposte alle domande sui prodotti",
    "contatti": "smistare le richieste in ingresso",
}


def idea(sito):
    return _IDEE[sito["segnale"]]


_AZIENDE = {
    "rettifica motori": ("la rettifica motori", "Quali dati vi servono per valutare una rettifica?"),
    "liste regali": ("le liste regali", "Quali domande sulle liste si ripetono più spesso?"),
    "semilavorati": ("i semilavorati", "Come verificate le specifiche prima del preventivo?"),
    "ascensori": ("gli ascensori", "Come documentate gli interventi di manutenzione ordinaria?"),
    "insegne": ("le insegne", "Quanto tempo richiede raccogliere i dati per quotare un’insegna?"),
    "stampa digitale": ("la stampa digitale", "Quali dati vi mancano più spesso per quotare una stampa?"),
    "lavorazioni": ("le lavorazioni", "Quali dati mancano più spesso per stimare una lavorazione?"),
    "manutenzione": ("la manutenzione", "Come assegnate la priorità agli interventi?"),
    "stampa": ("la stampa", "Quali dettagli dovete chiedere prima di quotare un lavoro?"),
    "progettazione": ("la progettazione", "Come raccogliete le specifiche iniziali?"),
    "preventivi": ("i preventivi", "Quanto tempo vi richiede raccogliere i dati per un preventivo?"),
    "preventivo": ("la richiesta di preventivo", "Come raccogliete i dati necessari per formulare un preventivo?"),
    "ordini": ("gli ordini", "Come gestite le richieste di aggiornamento sugli ordini?"),
    "assistenza": ("l’assistenza", "Quali richieste di assistenza si ripetono più spesso?"),
    "produzione": ("la produzione", "Come passano le richieste commerciali alla produzione?"),
    "servizi": ("i servizi", "Come smistate le richieste che arrivano dal sito?"),
    "prodotti": ("i prodotti", "Come smistate le domande sui prodotti?"),
    "contatti": ("i contatti", "Come smistate le richieste in ingresso?"),
}

# Il segnale deve comparire nella pagina. La domanda verifica il bisogno senza presumerlo.
_DOMANDE = {
    "glamping": ("il glamping", "Quale domanda sul glamping ricevete più spesso prima della prenotazione?"),
    "ricarica ev": ("la ricarica per veicoli elettrici", "Chi prenota può già indicare quando avrà bisogno della ricarica?"),
    "maneggio": ("il maneggio", "Chi prenota un soggiorno può chiedere nello stesso passaggio anche una lezione?"),
    "bike experience": ("le esperienze in bicicletta", "Come abbinate oggi le richieste per le escursioni alle date del soggiorno?"),
    "vigneti": ("il soggiorno tra i vigneti", "Quali informazioni sul territorio vi chiedono più spesso prima dell’arrivo?"),
    "famiglie": ("i servizi per famiglie", "Come raccogliete le esigenze dei bambini prima di consigliare un alloggio?"),
    "spa": ("la spa", "Come coordinate la disponibilità della spa con le date delle camere?"),
    "romantico": ("i soggiorni romantici", "Quali dettagli chiedete per personalizzare il soggiorno di una coppia?"),
    "prenota online": ("la prenotazione online", "Quali richieste preferite gestire direttamente prima della conferma?"),
    "appartamenti": ("gli appartamenti", "Come raccogliete date e numero di ospiti per consigliare un appartamento?"),
    "camere": ("le camere", "Come seguite le richieste di disponibilità delle camere?"),
    "piscina": ("la piscina", "Ricevete spesso le stesse domande su orari e accesso alla piscina?"),
    "ristorante": ("il ristorante", "Come collegate le prenotazioni del ristorante alle richieste dal sito?"),
    "prenotazioni": ("le prenotazioni", "Come seguite oggi le richieste che non diventano subito prenotazioni?"),
    "prenota": ("la possibilità di prenotare", "Quale informazione manca più spesso nelle richieste dal sito?"),
    "eventi": ("gli eventi", "Come raccogliete le informazioni per un primo preventivo?"),
    "vacanza": ("la proposta di vacanza", "Quale dettaglio del soggiorno chiarite più spesso via email?"),
    "servizi": ("i servizi", "Come indirizzate le richieste verso il servizio più adatto?"),
    "disponibilità": ("la disponibilità", "Quanto tempo richiede la prima risposta a una richiesta dal sito?"),
}


def bozza(sito, incarico, stile):
    oggetto, domanda = (_AZIENDE if incarico.pmi else _DOMANDE)[sito["segnale"]]
    apertura = f"Ho notato che sul sito presentate {oggetto}."
    proposta = ("Posso ridisegnare il percorso dalla pagina alla richiesta diretta" if incarico.web else
                "Posso aiutarvi a organizzare le richieste dal sito")
    if incarico.automazione:
        proposta += " e automatizzare la raccolta dei dati per la prima risposta"
    if stile == "call":
        domanda = "Avete dieci minuti per valutare insieme il percorso di una richiesta?"
    if stile == "breve":
        proposta = "Posso semplificare il contatto dal sito" + (" e automatizzare la prima risposta" if incarico.automazione else "")
    if incarico.pmi and incarico.automazione and not incarico.web:
        proposta = ("Posso aiutarvi a usare l’intelligenza artificiale per automatizzare la raccolta dei dati: "
                    + idea(sito))
    return (f"{saluto_jarvis.formula()}, sono Andrea Salardi di AndreaDesign. {apertura}\n{proposta}. {domanda}\n"
            "Andrea Salardi · andreadesign.it")


def esegui(incarico, env, reale, stile, annuncia):
    annuncia("Controllo siti pubblici e precedenti contatti sul Mac.", "ricerca")
    try:
        inviati, note = commerciale.fonti_preventive(env, reale)
    except (OSError, sqlite3.Error, ValueError):
        return "Signore, controllo dello storico incompleto. Ricerca sospesa.", "", []
    siti = []
    if incarico.pmi and incarico.settore == "pmi" and zona_pubblica(incarico.zona):
        siti = [s for s in aziende_locali.cerca(incarico.zona, fonti._ESCLUDI + _PORTALI, _AZIENDE)
                if isinstance(s, dict) and s.get("segnale") in _AZIENDE]
        siti.sort(key=lambda s: list(_AZIENDE).index(s["segnale"]))
    scelti, esclusi = seleziona(incarico, siti, inviati or set(), note or {})
    if len(scelti) < incarico.quanti:
        siti.extend(_siti(incarico))
        scelti, esclusi = seleziona(incarico, siti, inviati or set(), note or {})
    storico = ("posta inviata locale consultata" if inviati is not None else "posta non verificata")
    storico += " e " + ("note locali consultate" if note is not None else "note non verificate")
    def riscontro(s):
        if s.get("scheda"):
            return f"{s['segnale']} · {s['addetti']} dipendenti secondo CooBiz\n{s['scheda']}"
        return s["segnale"]
    righe = [f"{i}. {s['nome']}\n{s['fonte']}\nRiscontro sul sito · {riscontro(s)}\n\n{bozza(s, incarico, stile)}"
             for i,s in enumerate(scelti,1)]
    n = len(scelti)
    sintesi = f"Signore, ho trovato {n} candidati su {incarico.quanti} richiesti. Nessun invio."
    if not siti:
        sintesi = "Signore, non ho potuto verificare siti pertinenti. Nessun invio."
    if incarico.pmi and not siti:
        sintesi = "Non ho potuto verificare siti di PMI a " + incarico.zona.title() + ". Nessun invio."
    elif incarico.pmi:
        sintesi = (f"Ho trovato {n} aziende a {incarico.zona.title()} compatibili con il profilo PMI. "
                   "Dimensioni indicative. Nessun invio." if n else
                   f"Per {incarico.zona.title()} non ho verificato nuove PMI adatte dai siti consultati. Nessun invio.")
    intestazione = (f"{incarico.settore.capitalize()} · {incarico.zona.title()} · {datetime.now():%d/%m/%Y %H:%M}\n"
                    f"{len(siti)} siti esaminati, {esclusi} domini già presenti esclusi. Controllo per dominio, {storico}.\n"
                    "Analisi commerciale · Mark\nVerifichi anche Gmail e le anagrafiche prima di scrivere. "
                    "Il bisogno di automazione va accertato con una domanda, non è un difetto misurato.")
    return sintesi, intestazione + "\n\n" + "\n\n".join(righe), scelti
