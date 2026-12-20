"""Domande lasciate aperte da Jarvis. Lo stato è limitato allo scambio selezionato."""

import re

import analisi_libreria as libri
import comprensione
import eta_lettori as eta

_CHIARISCI = re.compile(
    r"\b(?:a (?:che )?cosa ti riferis\w*|a che ti riferis\w*|cosa intendi|in che senso|"
    r"di che (?:cosa )?parli|di cosa (?:stai parlando|parli)|non (?:sto capendo|capisco|ho capito)|"
    r"(?:spiegati|spiega|spiegamelo|spiegami) meglio|più (?:esplicito|chiaro|preciso))\b"
)
_CAMBIO = re.compile(
    r"\b(?:cambi\w* (?:argomento|discorso)|altra cosa|lascia (?:stare|perdere)|invece (?:voglio|vorrei)|"
    r"mail|posta|agenda|meteo|tempo|preventiv\w*|appuntament\w*|fattur\w*|document\w*|"
    r"archivio|calendario|second brain|computer|mac|client[ei])\b"
)
_USA = re.compile(
    r"(?:(?:per|il|quello|mercato|in|gli|su) )*(?:american[oaie]|usa|stati uniti|amazon com|statunitense)"
)
_SOCIAL = re.compile(r"\b(?:instagram|ig|profilo|follower|seguaci|reels?|video|carosell\w*)\b")
_SCELTA = re.compile(
    r"(?:(?:no|meglio|facciamolo|va bene|preferisco|un|una|il|in|allora|solo|sì|vorrei|la|voglio|"
    r"intendo|proprio|facciamo|piuttosto) )*(?:carosello|statico|statica|reel|video|prima|seconda|"
    r"prima opzione|seconda opzione)(?: per favore| grazie)?"
)


def chiarisci(c):
    return bool(_CHIARISCI.search(c) and not _CAMBIO.search(c))


def social(c, prima):
    """Una spiegazione della proposta non autorizza mai a pubblicare."""
    if (
        prima.get("tipo") != "social"
        or _CAMBIO.search(c)
        or re.search(r"\b(?:libro|kdp|amazon|youtube|tiktok)\b", c)
    ):
        return None
    if prima.get("attesa") == "formato" and c in ("si", "sì", "va bene", "ok", "come vuoi", "non lo so"):
        return "spiega"
    if _SCELTA.fullmatch(c):
        return "carosello" if re.search(r"\b(?:carosello|static[ao]|prima)\b", c) else "reel"
    if _SOCIAL.search(c) and re.search(
        r"\b(?:crea\w*|intendevo|dicevo|dicendo|acquisir\w*|aument\w*|attir\w*|cresc\w*|guadagn\w*|voglio)\b",
        c,
    ):
        if re.search(r"\b(?:carosello|static[oa])\b", c):
            return "carosello"
        return "reel" if re.search(r"\b(?:reels?|video)\b", c) else prima.get("formato", "reel")
    if chiarisci(c):
        return "spiega"
    return None


def stato_libri(prima, filo):
    if prima.get("tipo") != "editoria":
        return {}
    # Anche gli scambi precedenti all'aggiornamento restano utilizzabili.
    if "attesa" in prima or prima.get("fonti"):
        return prima
    c = comprensione.parole(filo.get("domanda", ""))
    if prima.get("manca_mercato"):
        return dict(prima, attesa="mercato", colorare=True)
    if (
        libri.mercato_usa(c)
        and "età" in filo.get("risposta", "").lower()
        and "?" in filo.get("risposta", "")
    ):
        return dict(prima, attesa="eta", usa=True, colorare=libri.per_bambini(c))
    return prima


def _domanda(attesa):
    if attesa == "pubblico":
        return "Per quale pubblico vuole confrontare i titoli su Amazon.com?"
    if attesa == "mercato":
        return "Per il libro per bambini, quale mercato vuole esaminare?"
    return "Per cercare una nicchia di libri per bambini sul mercato americano, a quale età vuole rivolgersi?"


def editoria(testo, c, dati, cerca):
    prima = stato_libri(dati.get("dialogo") or {}, dati.get("_filo") or {})
    aperta = prima.get("attesa")
    nuova = libri.pertinenti(c)
    fascia = eta.estrai(c, nella_domanda=True) if nuova else eta.estrai(c)
    if aperta == "scelta_eta" and not nuova:
        opzioni = prima["opzioni_eta"]
        scelta = re.fullmatch(r"(?:(?:direi|la|intendevo|preferisco|meglio) )*(prima|seconda)(?: opzione| grazie)?",c)
        if scelta:
            fascia = tuple(opzioni[scelta[1] == "seconda"])
        elif chiarisci(c) or c in ("si", "sì", "ok", "va bene"):
            dati["_chiarimento"] = True
            return ("Per il libro intende " + eta.etichetta(opzioni[0]) + " o " + eta.etichetta(opzioni[1]) + "?", "", []), dict(seguito=True, **{k:v for k,v in prima.items() if k not in ("tipo","fonti","_rif_documento")})
    mercato = aperta == "mercato" and bool(_USA.fullmatch(c))
    bambini = aperta == "pubblico" and bool(
        re.fullmatch(
            r"(?:(?:per|un|una|dei|i|le|di|a|ai|direi|libro|pubblico) )*(?:bambin[ieo]|ragazz[ie]|kids|infanzia|piccoli)",
            c,
        )
    )
    replica_eta = bool(
        prima and (aperta in ("eta", "pubblico", "scelta_eta") or prima.get("fascia")) and fascia and not nuova
    )
    chiarimento = bool(aperta and chiarisci(c) and not _SOCIAL.search(c) and not nuova)
    if not (nuova or bambini or replica_eta or mercato or chiarimento):
        return
    if (
        comprensione.vieta_web(testo)
        or re.search(r"\b(?:offline|senza|locale)\b", c)
        or (nuova and "non" in c.split())
    ):
        return ("Per dati aggiornati servono fonti pubbliche. Non ho avviato ricerche.", "", []), {
            "attesa": None
        }
    stato = {"seguito": not nuova}
    if nuova:
        usa = libri.mercato_usa(c)
        colorare = libri.per_bambini(c)
    else:
        usa = bool(prima.get("usa") or mercato)
        colorare = bool(prima.get("colorare"))
        if not fascia:
            fascia = prima.get("fascia")
    stato.update(usa=usa, colorare=colorare, fascia=fascia)
    if chiarimento:
        stato["attesa"] = aperta
        return ("Mi riferivo al pubblico del libro. " + _domanda(aperta), "", []), stato
    if not usa:
        stato["attesa"] = "mercato"
        return (_domanda("mercato"), "", []), stato
    if replica_eta and dati.get("_fascia_audio") and fascia[0] == fascia[1]:
        a, b = dati["_fascia_audio"]
        if 0 <= a < b <= 17 and fascia[0] in (a, b):
            if aperta != "scelta_eta":
                stato.update(attesa="scelta_eta", opzioni_eta=[fascia, (a, b)], fascia=None)
                return (f"Per il libro intende {eta.etichetta(fascia)} o la fascia {eta.etichetta((a,b))}?", "", []), stato
    stato["attesa"] = None
    if fascia:
        return libri.ricerca_eta(fascia, cerca, colorare=colorare), stato
    if colorare:
        return libri.confronta("mercato americano libri da colorare per bambini", cerca), stato
    if nuova and not re.search(r"\b(?:bambin[ieo]|ragazz[ie]|kids|infanzia|piccoli)\b", c):
        stato["attesa"] = "pubblico"
        return (_domanda("pubblico"), "", []), stato
    stato["attesa"] = "eta"
    return (_domanda("eta"), "", []), stato
