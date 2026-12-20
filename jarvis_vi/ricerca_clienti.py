"""Incarico commerciale locale. Solo criteri di ricerca, nessun destinatario o consenso."""
from dataclasses import asdict, replace
import re

import comprensione
import lingua_jarvis
import ricerca_pubblica
import sviluppo_clienti as sviluppo
from . import turni

TIPO = "ricerca_clienti"
_RIPRESA = re.compile(r"(?:torniamo alla|torna alla|riprendi|riprendiamo|continuiamo) (?:la )?ricerca (?:di )?(?:nuovi )?clienti")
_BLOCCO = re.compile(r"\b(?:invi\w*|mand\w*|scriv\w*|pubblica|bozza|cancella|elimina|preventivo|appuntamento|agenda|meteo|tempo fa|fattura|mail|posta|second brain|vault|archivio|analisi di mercato|fascicolo|promemoria|documenti|allegato|rispondi|leggi|prepara|confermo|autorizzo)\b")
_LUOGHI = set(("agrigento alessandria ancona aosta arezzo ascoli asti avellino bari barletta belluno benevento "
               "bergamo biella bologna bolzano brescia brindisi cagliari caltanissetta campobasso caserta catania "
               "catanzaro chieti como cosenza cremona crotone cuneo enna fermo ferrara firenze foggia forlì forli "
               "frosinone genova gorizia grosseto imperia isernia latina lecce lecco livorno lodi lucca macerata "
               "mantova massa matera messina milano modena monza napoli novara nuoro oristano padova palermo "
               "parma pavia perugia pesaro pescara piacenza pisa pistoia pordenone potenza prato ragusa ravenna "
               "rieti rimini roma rovigo salerno sassari savona siena siracusa sondrio taranto teramo terni torino "
               "trapani trento treviso trieste udine varese venezia verbania vercelli verona vibo vicenza viterbo "
               "abruzzo basilicata calabria campania lazio liguria lombardia marche molise piemonte puglia sardegna "
               "sicilia toscana umbria veneto").split())
_LUOGHI.update(("emilia romagna","reggio emilia","reggio calabria","la spezia","ascoli piceno",
                "l aquila","friuli venezia giulia","valle d aosta","trentino alto adige","vibo valentia"))
_AREA = re.compile(r"\b(?:" + "|".join(sorted(_LUOGHI, key=lambda x: (-len(x), x))) + r")\b")
_STOP = re.compile(r"\b(?:senza|offline|non|escludi|esclusi|tranne|soltanto|evita|solo in locale)\b")
_TARGET = re.compile(r"\b(?:nuovi clienti|potenziali clienti|lead|prospect|pmi|piccole e medie imprese)\b")


def tema(i):
    attesa = "settore" if not i.settore else "zona" if not i.zona else "quantita"
    return dict(tipo=TIPO, attesa=attesa, **asdict(i))


def leggi(t):
    if t.get("tipo") != TIPO or t.get("attesa") not in ("settore","zona","quantita"):
        return
    if (t.get("settore") not in {"", *sviluppo._SETTORI.values()} or
            not isinstance(t.get("zona"), str) or not sviluppo.zona_pubblica(t["zona"]) or
            type(t.get("quanti")) is not int or any(type(t.get(k)) is not bool for k in ("web","automazione"))):
        return
    return sviluppo.Incarico(t["settore"],t["zona"],t["quanti"],t["web"],t["automazione"],t.get("pmi") is True)


def riepilogo(i):
    criteri = []
    if i.settore:
        criteri.append("PMI" if i.settore=="pmi" else ("PMI del settore " if i.pmi else "") + i.settore)
    if i.zona:
        criteri.append(i.zona.title())
    if i.automazione:
        criteri.append("automazioni")
    if i.web:
        criteri.append("siti web o SEO")
    base = "Ricerca di potenziali clienti"
    if criteri:
        base += " per " + ", ".join(criteri)
    if not i.settore:
        return base + ". Quale settore o tipo di impresa le interessa?"
    if not i.zona:
        return base + ". In quale capoluogo o regione devo cercare?"
    return base + ". Posso esaminare da uno a venti candidati per lotto. Da quanti partiamo?"


def ripresa(db, spazio, c, turno):
    if turno.get("_in_risposta_a") or not _RIPRESA.fullmatch(c):
        return
    from . import assist
    import json
    r = assist.CLIENTI.ultimo(db, spazio)
    i = leggi(json.loads(r["tema"])) if r else None
    turno["_consulta"] = True
    if i is None:
        return "Non trovo una ricerca clienti aperta. Quale settore le interessa?", {}
    turno["_selezione"] = r["id"]
    return riepilogo(i), {}


def integra(frase, prima):
    """Una risposta può fornire più dati in qualsiasi ordine, senza ripetere il verbo."""
    c = comprensione.parole(frase)
    if not prima or not c or len(c)>180 or _BLOCCO.search(c) or turni.non_valore(c):
        return
    if _STOP.search(c) or not ricerca_pubblica.consentita(frase) or "?" in frase:
        return
    if re.search(r"\b(?:domani|oggi|ieri|riunione|notizie|eventi|contributi|bando|bandi|viaggio|ore|parlami|spiega|fermati|annulla|basta|stop)\b", c):
        return
    if re.match(r"^(?:trova\w*|cerca\w*|chi |come |perche |quanto |cos |voglio sapere|apri |mostra\w*|analizza |ricorda |impara |preferisco )", c):
        return
    p = sviluppo.interpreta("trova nuovi clienti " + c)
    if not p:
        return
    luoghi = set(_AREA.findall(c))
    zona = next(iter(luoghi)) if len(luoghi) == 1 else ""
    if luoghi and not (p.settore or p.web or p.automazione):
        # Non dedurre un luogo di ricerca da una frase che nomina una città di passaggio.
        residuo = _AREA.sub(" ", c)
        if re.sub(r"\b(?:correggo|anzi|rettifico|direi|facciamo|a|ad|in|su|zona|di|provincia|regione|o|e|solo|per|favore|grazie)\b", "", residuo).strip():
            return
    quantita = re.match(r"^(?:(?:ne voglio|me ne servono|facciamo) )?(\d{1,4}|uno|due|tre|quattro|cinque|sei|sette|otto|nove|dieci)\b", c)
    if not (p.settore or luoghi or p.web or p.automazione or (quantita and not 1 <= prima.quanti <= 20)):
        return
    n = prima.quanti
    if quantita:
        q = quantita[1]
        n = int(q) if q.isdecimal() else sviluppo._NUMERI[q]
    settore = p.settore or prima.settore
    if settore == "pmi" and prima.settore:
        settore = prima.settore
    return replace(prima, settore=settore, zona="" if len(luoghi)>1 else zona or prima.zona,
                   quanti=n, web=prima.web or p.web, automazione=prima.automazione or p.automazione,
                   pmi=prima.pmi or p.pmi)


def localizza(incarico, frase):
    """I dati ambigui e i nomi non identificati non entrano nelle query per le PMI."""
    luoghi = set(_AREA.findall(comprensione.parole(frase)))
    if len(luoghi) > 1:
        return replace(incarico,zona="")
    if incarico.pmi:
        return replace(incarico,zona=next(iter(luoghi),""))
    return incarico


def prioritaria(testo, dati):
    if any(dati.get(k) for k in ("anteprima","promozione_id","proposta_progetto_id","_solo_bozza",
                                  "_solo_anteprima","_solo_promemoria","_citazione_assente")):
        return False
    frase = lingua_jarvis.senza_saluto(testo)
    c = comprensione.parole(frase)
    if turni.regola(c,dati.get("direzione_id")) or turni.non_valore(c):
        return False
    if _TARGET.search(c) and not _BLOCCO.search(c) and sviluppo.interpreta(frase):
        return True
    return integra(frase, leggi(dati.get("dialogo") or {})) is not None
