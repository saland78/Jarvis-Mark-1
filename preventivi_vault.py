"""Bozze locali basate sul fascicolo. Non importa client di rete né strumenti di invio."""

import re
from pathlib import Path

import aree_lettura
import diario_jarvis
import dialogo_vi
import fonti_vault as f
import lingua_jarvis
import numeri_parlati
import pacchetti_seo as seo
import preventivo_chat
import proposta_agenda
import vi_dialoghi

_SERVIZI = (
    (r"seo|posizionamento organico|ottimizzazione per i motori di ricerca", "SEO"),
    (r"sito(?: web| vetrina)?|siti web", "sito web"),
    (r"ecommerce|e commerce", "ecommerce"),
    (r"gestionale|gestionali", "gestionale"),
)
_STORICO = re.compile(
    r"\b(?:vecchio|precedente|storico|avev\w*|gia|fatt[oa]|inviat[oa]|mostrami|quanto|trova|cerca|leggi|apri|ultimo|totale|importo|costa|mail|ricevuto|prezzo|dove)\b"
)
_VIETATO = re.compile(
    r"\b(?:non|invi\w*|mand\w*|paga|elimina|spedisci|annulla|cancella|salva|pubblica|scrivi su)\b"
)
_REPLICA = re.compile(
    r"^(?:(?:te l ho detto|ti ho detto|il cliente|l azienda|si chiama|si tratta di|il nome e|e|per|a|dal nome|intendo) )+(.+)$"
)
_STRUTTURA = "docs/struttura-preventivo.md"
_FORMATO = "docs/formato-preventivo-ufficiale.md"
_LISTINO = "data/dati-listino-2026.md"


_CIFRA = r"(?:\d{1,2}\.\d{3}|\d{1,5})(?:,\d{1,2})?"
_EURO = re.compile(
    rf"(?<![\w.,+-])(?P<simbolo>€\s*)?(?P<cifra>{_CIFRA})(?!\d|[.,]\d)"
    r"(?:\s*(?P<valuta>euro\b|eur\b|€))?"
    r"(?:\s*(?P<ritmo>al mese|/\s*mese|mensil[ei]|una tantum)\b)?", re.I
)
_CORREZIONE = re.compile(
    r"(?:(?:il |l )?(?:preventivo|prezzo|canone|importo)(?: e| di| a| mensile e)?|"
    r"metti(?:amo)?|facciamo|fissa|imposta|portalo a|anzi|meglio|correggi a)?"
)


def _importo(testo):
    """Una cifra senza unità non è un prezzo. Anni, quantità e durata restano separati."""
    quote = [m for m in _EURO.finditer(testo) if m["simbolo"] or m["valuta"] or m["ritmo"]]
    if not quote:
        return
    if len(quote) != 1:
        return False
    m = quote[0]
    valore = preventivo_chat.numero(m["cifra"])
    if valore <= 0 or re.search(r"\d\s*(?:o|oppure|e|[-–])\s*€?\s*\d", testo, re.I):
        return False
    ritmo = (m["ritmo"] or "").lower()
    mensile = bool(ritmo and ritmo != "una tantum")
    durate = preventivo_chat._DURATA.findall(f.norm(testo))
    mesi = None
    if mensile and durate:
        mesi = proposta_agenda.numero(durate[0])
        if len(durate) != 1 or not 1 <= mesi <= 99:
            return False
    return dict(prezzo=preventivo_chat.euro(valore), mensile=mensile,
                una_tantum=ritmo == "una tantum", mesi=mesi)


def _economia(quota):
    cifra = quota["prezzo"] + " euro"
    if not quota["mensile"]:
        return "Importo della proposta · " + cifra + (" una tantum" if quota["una_tantum"] else "")
    prefisso = "da " if quota.get("partenza") else ""
    testo = "Canone · " + prefisso + cifra + " al mese"
    mesi = quota["mesi"]
    if mesi:
        totale, _ = preventivo_chat.piano(quota["prezzo"], mesi, None)
        testo += f"\nDurata · {mesi} " + ("mese" if mesi == 1 else "mesi") + "\nTotale · " + prefisso + totale
    return testo


def _nome_parlato(nome):
    return "Commercio elettronico" if f.norm(nome) in ("e commerce", "ecommerce") else nome


def _voce_preventivo(dati, extra):
    """Il pannello conserva le sigle. Alla sintesi italiana passano servizio e importi."""
    tema = dati["_tema_lavoro"]
    if dati.get("canale") == "whatsapp" or tema.get("servizio") != "SEO":
        return
    frasi = ["Signore, la bozza per il posizionamento organico è pronta"]
    if tema.get("pacchetto"):
        frasi.append("Pacchetto " + _nome_parlato(tema["pacchetto"]))
    for riga in dati["_bozza"].splitlines():
        tipo, _, cifra = riga.partition(" · ")
        if tipo in ("Canone", "Importo della proposta", "Durata", "Totale"):
            frasi.append(tipo + " " + cifra)
    extra["voce"] = ". ".join(frasi) + ". Nessun invio."


def _rettifica(testo, dati, prima):
    # Solo una bozza del fascicolo corrente, mai un importo letto da una vecchia nota.
    corpo = (dati.get("_filo") or {}).get("bozza", "")
    if prima.get("tipo") != "offerta" or not corpo.startswith("Preventivo per ") or "?" in testo:
        return
    sola_durata = preventivo_chat._DURATA.fullmatch(f.norm(testo))
    if prima.get("mensile") and prima.get("prezzo") and sola_durata:
        testo = prima["prezzo"] + " euro al mese " + testo
    m = _EURO.search(testo)
    if not m or not _CORREZIONE.fullmatch(f.norm(testo[:m.start()])):
        return
    quota = _importo(testo)
    if quota is False:
        return _dubbio(dati)
    if not quota or preventivo_chat._DURATA.sub("", f.norm(testo[m.end():])).strip():
        return
    if prima.get("sconto"):
        return _dubbio(dati)
    if prima.get("pacchetto"):
        quota["partenza"] = bool(sola_durata and prima.get("partenza"))
        # Una rettifica del canone eredita la cadenza, mai una cifra una tantum.
        if prima.get("mensile") and not quota["una_tantum"]:
            quota["mensile"] = True
    if quota["mensile"] and not quota["mesi"] and prima.get("mensile"):
        quota["mesi"] = prima.get("mesi")
    if quota.get("mesi") and quota["mesi"] < (prima.get("minimo_mesi") or 0):
        dati["_chiarimento"] = True
        return dialogo_vi.limite(prima["minimo_mesi"]), {}
    if not sola_durata:
        quota["fonte_quota"] = "dettato"
    nuovo, n = re.subn(
        r"(?m)^(?:Riferimento di listino|Base di listino|Importo della proposta|Canone) · [^\n]*"
        r"(?:\n(?:Importo della proposta|Durata(?: minima)?|Totale) · [^\n]*)*(?=\nConsegna · )",
        lambda _: _economia(quota), corpo, count=1,
    )
    if not n:
        return
    dati["_bozza"] = nuovo
    dati["_seguito_lavoro"] = True
    dati["_tema_lavoro"] = dict(prima, **quota, attesa="durata" if quota["mensile"] and not quota["mesi"] else None)
    r, e = vi_dialoghi.pannello(dati, "Preventivo", "ho aggiornato solo la bozza. Nessun invio.", nuovo)
    _voce_preventivo(dati, e)
    return r, e


def _dubbio(dati):
    dati["_chiarimento"] = True
    return "Signore, mi indica un solo importo e la sua periodicità? La bozza resta invariata.", {}


def _servizio(s):
    return next((nome for pattern, nome in _SERVIZI if re.search(r"\b(?:" + pattern + r")\b", s)), "")


def _pertinente(riga, servizio):
    """Una citazione accessoria non cambia il servizio principale della riga."""
    s = f.norm(riga)
    ambiti = {nome for pattern, nome in _SERVIZI if re.search(r"\b(?:" + pattern + r")\b", s)}
    if ambiti != {servizio}:
        return False
    if servizio == "SEO":
        if re.search(r"\b(?:grafic\w*|layout|sviluppo|realizzazione|configurazione|design|hosting|moodboard)\b", s):
            return False
        return bool(re.match(r"(?:(?:servizio|prodotto|attivita|preventivo) )?(?:seo|posizionamento organico|ottimizzazione per i motori di ricerca)\b", s))
    return True


def _righe(root, p, pattern, fonti):
    selezione = []
    try:
        for i, s in f._righe(root, Path(p)):
            if i < 80 and re.match(r"(?i)^(status|stato):.*(?:superseded|sostituit)", s):
                return []
            if (
                not s
                or len(s) > 750
                or f.PERICOLO.search(s)
                or diario_jarvis._RISERVATO.search(s)
                or "@" in s
            ):
                continue
            if re.search(pattern, s, re.I):
                selezione.append(s)
                if len(selezione) >= 12:
                    break
    except FileNotFoundError:
        return []
    if selezione:
        fonti.append(str(p))
    return selezione


def _attesa(dati, servizio, quota=None):
    dati["_tema_lavoro"] = {
        "tipo": "preventivo",
        "attesa": "cliente",
        "quota": quota,
        "servizio": servizio,
        "origine_vault": True,
    }
    # Stessa domanda pronunciabile su entrambi i canali. La sigla resta nel tema.
    oggetto = {
        "SEO": " per il posizionamento sui motori di ricerca",
        "sito web": " per il sito",
        "gestionale": " per il gestionale",
        "ecommerce": " per il commercio elettronico",
    }.get(servizio, "")
    return f"Signore, a quale cliente è destinato il preventivo{oggetto}?", {}


def _cliente(root, s, *, dettato=False):
    nomi = [(p, f.norm(p.name)) for p in f.clienti(root)]
    esatti = [p for p, nome in nomi if nome and f" {nome} " in f" {s} "]
    if esatti or not dettato:
        return esatti
    # Solo al posto del destinatario, senza confronti approssimativi.
    # Il chiamante richiede una sola corrispondenza tra clienti e prospect.
    unito = re.search(r"(?:^|\bpreventivo )(p[ae]r)([a-z][a-z0-9]{3,})$", s)
    if not unito:
        return []
    intero = unito[1] + unito[2]
    completi = [p for p, nome in nomi if nome.replace(" ", "") == intero]
    return completi or [p for p, nome in nomi if nome.replace(" ", "") == unito[2]]


def _scelta(dati, cartella, quota=None):
    dati["_tema_lavoro"] = {
        "tipo": "preventivo",
        "origine_vault": True,
        "attesa": "scelta_servizio",
        "quota": quota,
        "cartella": str(cartella),
    }
    nome = cartella.name.replace("-", " ").title()
    extra = {}
    if dati.get("canale") != "whatsapp":
        # Un nome proprio sconosciuto al filtro non deve eliminare la prima domanda.
        extra["voce"] = ("Signore, vuole rivedere il preventivo esistente o preparare "
                         "una nuova proposta? Per quale servizio?")
    return (
        f"Signore, per {nome} vuole rivedere il preventivo esistente o prepararne uno nuovo? Per quale servizio?",
        extra,
    )


def _mostra(root, cartella, dati):
    cartella_offerte = cartella / "02-preventivi-e-accordi"
    percorsi = [
        p
        for p, d in f._figli(root, cartella_offerte)
        if not d and p.suffix == ".md" and p.stem.startswith("preventivo-")
    ]
    if len(percorsi) != 1:
        return (
            "Signore, non trovo un preventivo."
            if not percorsi
            else "Signore, ci sono più preventivi. Quale intende?"
        ), {}
    p = percorsi[0]
    righe = _righe(root, p, r"^# |^(?:status|stato|title|servizio):|\b(?:seo|sito|gestionale)\b", [])
    if not righe:
        return "Signore, non trovo dati consultabili in questo preventivo.", {}
    dati["_consulta"] = True
    return vi_dialoghi.pannello(
        dati,
        "Preventivo esistente",
        "ecco i riferimenti del preventivo esistente.",
        str(p) + "\n" + "\n".join(righe[:5]),
    )


def _menu(dati, cartella, catalogo, introduzione=""):
    dati["_tema_lavoro"] = dict(
        tipo="preventivo", origine_vault=True, servizio="SEO", attesa="scelta_pacchetto",
        cartella=str(cartella), versione=seo.versione(catalogo), cliente=cartella.name.replace("-", " "),
    )
    nome = cartella.name.replace("-", " ").title()
    voci = [f"{i}. {p.nome} · {p.canone} · {p.destinatari}" for i, p in enumerate(catalogo[0], 1)]
    domanda = f"{introduzione}quale pacchetto SEO desidera per {nome}?"
    breve = domanda
    if dati.get("canale") != "whatsapp":
        breve += " " + ". ".join(p.nome + ", " + p.canone for p in catalogo[0]) + "."
    r, e = vi_dialoghi.pannello(dati, "Pacchetti SEO", breve, "\n".join(voci))
    if dati.get("canale") != "whatsapp":
        nomi = ". ".join(_nome_parlato(p.nome) + ", " + p.canone for p in catalogo[0])
        e["voce"] = (f"Signore, {introduzione}quale pacchetto desidera per il posizionamento "
                     f"sui motori di ricerca? {nomi}.")
    e["fonti_preventivo"] = [seo.FONTE]
    e["dati_pannello"]["testo"] += "\n\nFonte locale · " + seo.FONTE
    return r, e


def _scegli(root, prima, dati, testo):
    cat = seo.leggi(root)
    scelta = seo.scelta(testo, cat[0])
    quota = None
    if scelta is None:
        m = _EURO.search(testo)
        if not m or not _CORREZIONE.fullmatch(f.norm(testo[:m.start()])):
            return
        quota = _importo(testo)
        if not quota or not quota["mensile"] or preventivo_chat._DURATA.sub("", f.norm(testo[m.end():])).strip():
            return _dubbio(dati)
        scelta = seo.scelta(quota["prezzo"], cat[0])
    cartella = next((p for p in f.clienti(root) if str(p) == prima.get("cartella")), None)
    if not cartella:
        return _attesa(dati, "SEO")
    dati["_seguito_lavoro"] = True
    if not cat[0]:
        return "Signore, il catalogo SEO non è più disponibile. La bozza resta invariata.", {}
    if prima.get("versione") != seo.versione(cat):
        return _menu(dati, cartella, cat, "Il catalogo è cambiato. ")
    if not scelta:
        return _menu(dati, cartella, cat, "Non trovo una corrispondenza univoca. ")
    return _bozza(root, cartella, "SEO", dati, quota=quota, scelta=scelta, catalogo=cat)


def _bozza(root, cartella, servizio, dati, dettagli=(), quota=None, richiesta="", scelta=None, catalogo=None):
    fonti = []
    nome = cartella.name
    cliente = nome.replace("-", " ").title()
    anagrafica = cartella / "00-anagrafica"
    if cartella.parts[1] == "prospect":
        schede = [
            p
            for base in (anagrafica, cartella)
            for p, d in f._figli(root, base)
            if not d and p.suffix == ".md" and p.stem.startswith(("cliente-", "lead-", "prospect-"))
        ]
    else:
        schede = [anagrafica / ("cliente-" + nome + ".md")]
    scheda = (
        _righe(
            root, schede[0], r"^# |^(?:title|settore|attività|ragione sociale|registro|cliente):", fonti
        )
        if len(schede) == 1
        else []
    )
    if not scheda:
        if quota:
            # Una proposta con cifra esplicita può essere gestita come bozza libera.
            return None
        return (
            "Signore, il fascicolo c’è ma manca una scheda cliente univoca e leggibile. Quale scheda devo usare?",
            {},
        )
    senza_catalogo = False
    if servizio == "SEO":
        catalogo = catalogo or seo.leggi(root)
        opzioni, esclusioni = catalogo
        if opzioni:
            fonti.append(seo.FONTE)
            if not scelta:
                nomi = seo.esplicito(richiesta, opzioni)
                if len(nomi) == 1:
                    scelta = nomi[0]
                elif not quota or nomi:
                    return _menu(dati, cartella, catalogo)
        else:
            senza_catalogo = True
    minimo = None
    if scelta and scelta.durata != "da concordare":
        minimo = int(scelta.durata.split()[0])
        if quota and quota.get("mesi") and quota["mesi"] < minimo:
            dati["_chiarimento"] = True
            return dialogo_vi.limite(minimo), {}
    accordi = cartella / "02-preventivi-e-accordi"
    offerte = [
        p
        for p, d in f._figli(root, accordi)
        if not d and p.suffix == ".md" and p.stem.startswith("preventivo-")
    ]
    storico = accordi / ("preventivo-" + nome + ".md")
    if storico not in offerte and len(offerte) > 1:
        return "Signore, ci sono più preventivi nel fascicolo. Quale devo aggiornare?", {}
    if len(offerte) == 1:
        storico = offerte[0]
    vecchio = _righe(
        root,
        storico,
        r"^#|^(?:title|summary|servizio|status|stato):|\b(?:seo|posizionamento|sito|sviluppo|gestionale|ecommerce)\b",
        fonti,
    )
    # L'indice locale sceglie il modello. Nessun percorso assoluto o fuori da docs.
    modelli = [p for p in dati.get("_guide_preventivo", ()) if isinstance(p, Path)
               and p.parent == Path("docs") and re.fullmatch(r"struttura-preventivo(?:-[a-z0-9-]+)?[.]md",p.name)]
    if len(modelli)>1:
        return "Signore, la guida indica più modelli di preventivo. Quale devo usare?", {}
    struttura = _righe(root, modelli[0] if modelli else _STRUTTURA, r"sezioni|^\|\s*\d", fonti)
    formato = _righe(root, _FORMATO, r"validità|moodboard|ogni preventivo", fonti)
    righe = _righe(root, _LISTINO, r"^\|.*(?:prodotto-|€|euro)", fonti)
    prezzi = set()
    for r in righe:
        campi = r.strip("|").split("|")
        if not _pertinente(campi[0], servizio):
            continue
        # La fascia alta e il numero clienti non sono importi da proporre.
        base = campi[1].strip().strip("*") if len(campi) > 1 else ""
        if re.fullmatch(rf"(?:€\s*{_CIFRA}|{_CIFRA}\s*(?:€|eur|euro))(?:\s*(?:/\s*mese|al mese|mensili|una tantum))?", base, re.I):
            prezzi.add(base)
    riferimento = next(iter(prezzi)) if len(prezzi) == 1 else ""
    scadenze = {
        m[1]
        for r in formato
        if (m := re.match(r"^validita (?:del preventivo )?(?:di )?(\d+) giorni\b", f.norm(r)))
    }
    titoli = [
        r.strip("|").split("|")[1].replace("*", "").strip()
        for r in struttura
        if re.match(r"^\|\s*\d", r) and r.count("|") >= 3
    ]
    titolo = titoli[0] if titoli else "Punto di partenza"
    chiuso = any(re.match(r"^(?:status|stato) (?:chiuso|archiviato|closed)\b", f.norm(r)) for r in vecchio)
    altro_servizio = any(
        _servizio(f.norm(r)) and not _pertinente(r, servizio)
        for r in vecchio if re.match(r"(?i)^(?:#|title:|servizio:)", r)
    )
    prima = "" if chiuso or altro_servizio else next((
        r for r in vecchio if _pertinente(r, servizio)
        and not r.lower().startswith(("summary:", "title:"))
    ), "")
    prima = re.split(r"[,;]|\d|€|https?://", prima, 1)[0].strip("# *|-:")[:115]
    settore = next(
        (r.split(":", 1)[1].strip()[:75] for r in scheda if r.lower().startswith("settore:")), ""
    )
    linee = [
        f"Preventivo per {cliente}",
        "Bozza di aggiornamento" if prima else "Nuova proposta · bozza da completare",
        "",
        titolo,
        "Servizio · " + servizio,
    ]
    if chiuso:
        linee.append("Il preventivo precedente è chiuso. Lo uso soltanto come riferimento storico.")
    if dettagli:
        linee.append("Indicazioni ricevute · " + ", ".join(dettagli))
    if settore:
        linee.append("Settore · " + settore)
    if prima and not scelta:
        linee.append("Dal preventivo precedente · " + prima)
    if scelta:
        linee.extend(["Pacchetto · " + scelta.nome, "Attività incluse"])
        linee.extend("- " + v for v in scelta.voci)
        if esclusioni:
            linee.append(esclusioni)
    elif servizio == "SEO":
        linee.extend(
            [
                "Obiettivo proposto · Migliorare la visibilità nelle ricerche pertinenti.",
                "Attività proposte · Analizzo le ricerche dei potenziali clienti, ottimizzo i contenuti esistenti e misuro clic e posizionamento organico.",
            ]
        )
    if quota:
        linee.append(_economia(quota))
    elif scelta:
        linee.append("Canone · " + scelta.canone)
        linee.append(("Durata · " if scelta.durata == "da concordare" else "Durata minima · ") + scelta.durata)
    else:
        linee.append("Base di listino · " + (riferimento or ("voci discordanti" if prezzi else "prezzo non disponibile")))
        linee.append("Importo della proposta · da definire")
    linee.append("Consegna · da concordare")
    if len(scadenze) == 1:
        linee.append("Validità · " + next(iter(scadenze)) + " giorni")
    if servizio != "SEO" and any("moodboard" in s.lower() for s in formato):
        linee.append("Impaginazione da completare · moodboard con i colori del cliente.")
    if not struttura or not formato:
        linee.append("Regole del preventivo incomplete. Verificare struttura e formato.")
    linee.append("\nAndrea Salardi · andreadesign.it")
    corpo = "\n".join(linee)
    dati["_bozza"] = corpo
    dati["_tema_lavoro"] = dict(
        tipo="offerta", cliente=cliente, servizio=servizio, attesa="prezzo", prezzo="", consegna=""
    )
    if quota:
        dati["_tema_lavoro"].update(quota, fonte_quota="dettato", attesa="durata" if quota["mensile"] and not quota["mesi"] else None)
    breve = f"bozza {servizio} per {cliente} pronta. " + (
        "Ho ripreso il preventivo esistente. " if prima else ""
    )
    if scelta:
        dati["_tema_lavoro"].update(pacchetto=scelta.nome, minimo_mesi=minimo)
        if not quota:
            dati["_tema_lavoro"].update(
                prezzo=scelta.prezzo, mensile=True, partenza=scelta.partenza, attesa="durata",
                fonte_quota=seo.FONTE,
            )
        prezzo = _economia(quota).splitlines()[0].split(" · ")[-1] if quota else scelta.canone
        breve = f"bozza SEO per {cliente}, pacchetto {scelta.nome}, {prezzo}. "
    elif senza_catalogo:
        breve += "Catalogo SEO non disponibile. "
    if not riferimento and not quota and not scelta:
        breve += (
            "Il listino contiene voci discordanti. "
            if prezzi
            else "Nel listino non trovo un prezzo per questo servizio. "
        )
    if quota or scelta:
        breve += "Nessun invio."
    else:
        breve += "Importo da definire. Nessun invio."
    r, e = vi_dialoghi.pannello(dati, "Preventivo", breve, corpo)
    _voce_preventivo(dati, e)
    if scelta and dati["_tema_lavoro"].get("attesa") == "durata":
        domanda = " Per quanti mesi desidera il servizio?"
        r = r.replace("Nessun invio.", "Nessun invio." + domanda, 1)
        if e.get("voce"):
            e["voce"] += domanda
    e["fonti_preventivo"] = fonti
    e["dati_pannello"]["testo"] += "\n\nFonti locali\n" + "\n".join(fonti)
    return r, e


def gestisci(env, testo, dati):
    if env.get("JARVIS_BANCA_PRIORITARIA") != "1" or not aree_lettura.vault(env):
        return
    if any(
        dati.get(k)
        for k in (
            "anteprima",
            "promozione_id",
            "proposta_progetto_id",
            "_solo_bozza",
            "_citazione_assente",
        )
    ):
        return
    testo, risposta = dialogo_vi.seguito(testo, dati)
    if risposta:
        return risposta
    s = f.norm(lingua_jarvis.senza_saluto(testo))
    if re.match(r"^(?:(?:devo|vorrei|voglio|fare|prepara|fammi|un|il) )*progetto seo\b", s):
        s = re.sub(r"^.*?\bprogetto seo\b", "preventivo seo", s, count=1)
    prima = dati.get("dialogo") or {}
    if prima.get("attesa") == "scelta_pacchetto" and prima.get("origine_vault") and not (
        _VIETATO.search(s) or vi_dialoghi.riservato(testo) or "?" in testo
    ):
        try:
            seguito_seo = f.tenta(lambda: _scegli(
                f.radice(env), prima, dati, numeri_parlati.offerta(lingua_jarvis.senza_saluto(testo))
            ))
            if seguito_seo:
                return seguito_seo
        except (OSError, ValueError) as err:
            return "Signore, non posso consultare il catalogo. " + f.errore(err), {}
    offerta = prima.get("tipo") == "offerta" and prima.get("servizio")
    if offerta or "preventivo" in s:
        testo = numeri_parlati.offerta(testo)
    if not _VIETATO.search(s) and not vi_dialoghi.riservato(testo):
        aggiornamento = _rettifica(testo, dati, prima)
        if aggiornamento:
            return aggiornamento
    quota = _importo(testo)
    if quota is not None and ("preventivo" in s or offerta) and not _VIETATO.search(s):
        ambiti = {nome for pattern, nome in _SERVIZI if re.search(r"\b(?:" + pattern + r")\b", s)}
        if offerta and "preventivo" not in s and ambiti and offerta not in ambiti:
            dati["_chiarimento"] = True
            return (
                f"Signore, la bozza {offerta} resta invariata. "
                f"Per una proposta separata mi dica «Preventivo {sorted(ambiti)[0]}» e il cliente.",
                {},
            )
        if len(ambiti) > 1:
            dati["_chiarimento"] = True
            return "Signore, a quale singolo servizio si riferisce l’importo? Non ho cambiato la bozza.", {}
    dettagli = re.findall(r"\b(?:il 20\d\d|20\d\d|\d{1,3} (?:pagin[ae]|mes[ei]|giorni|settimane))\b", s)
    if prima.get("origine_vault") and prima.get("attesa") == "scelta_servizio" and "preventivo" not in s:
        if _VIETATO.search(s) or vi_dialoghi.riservato(testo):
            return
        leggi = re.fullmatch(
            r"(?:rivedere|rivedi|mostrami|apri|leggi|rivediamo)(?: (?:quello|il))?(?: (?:esistente|precedente|vecchio))?|quello esistente",
            s,
        )
        lavoro = _servizio(s)
        if lavoro and quota is False:
            return _dubbio(dati)
        if not leggi and not (
            lavoro
            and not _STORICO.search(s)
            and not re.search(r"\b(?:mail|meteo|oggi|agenda|appuntamento)\b", s)
        ):
            return
        try:
            root = f.radice(env)
            cartella = next((p for p in f.clienti(root) if str(p) == prima.get("cartella")), None)
            if not cartella:
                return _attesa(dati, lavoro)
            dati["_seguito_lavoro"] = True
            if leggi:
                return f.tenta(lambda: _mostra(root, cartella, dati))
            altri = _cliente(root, s)
            if any(p != cartella for p in altri):
                return _attesa(dati, lavoro)
            return f.tenta(lambda: _bozza(root, cartella, lavoro, dati, dettagli, quota or prima.get("quota"), s))
        except (OSError, ValueError) as err:
            return "Signore, non posso consultare il preventivo. " + f.errore(err), {}
    seguito = prima.get("origine_vault") and prima.get("attesa") == "cliente" and "preventivo" not in s
    if seguito:
        if _VIETATO.search(s) or _STORICO.search(s) or "?" in testo:
            return
        servizio = prima.get("servizio", "")
        if servizio == "SEO" and re.fullmatch(
            r"(?:il |la )?(?:prim[oa]|second[oa]|terz[oa]|quart[oa]|quint[oa]|sest[oa]|[1-6])", s
        ):
            dati["_seguito_lavoro"] = True
            return _attesa(dati, servizio, prima.get("quota"))
        nome = _REPLICA.match(s)
        if not nome and len(s.split()) > 5:
            return
        s = nome[1] if nome else s
    else:
        if not re.search(r"\bpreventivo\b", s) or _STORICO.search(s) or _VIETATO.search(s):
            return
        servizio = _servizio(s)
        breve = re.match(r"^(?:un )?preventivo\b", s)
        if not breve and not (
            servizio and re.search(r"\b(?:facc\w*|prepar\w*|vorrei|fammi|crea\w*|fai|aggiorna\w*)\b", s)
        ):
            return
        if quota is None and re.search(r"€\s*\d|\d\s*(?:€|euro\b|mila\b|mensili\b|al mese\b)", testo, re.I):
            return _dubbio(dati)
    if quota is False:
        return _dubbio(dati)
    if seguito and not quota:
        quota = prima.get("quota")
    try:
        root = f.radice(env)
        ricerca = s
        if not seguito:
            # Una categoria commerciale isolata non identifica un cliente omonimo.
            for pattern, _ in _SERVIZI:
                ricerca = re.sub(r"\b(?:" + pattern + r")\b", " ", ricerca)
            ricerca = f.norm(ricerca)
        nomi = f.tenta(lambda: _cliente(root, ricerca, dettato=dati.get("dettato") is True))
        if seguito and not nome and not nomi:
            return
        if len(nomi) != 1:
            return _attesa(dati, servizio, quota)
        if not servizio:
            return _scelta(dati, nomi[0], quota)
        if seguito:
            dati["_seguito_lavoro"] = True
        return f.tenta(lambda: _bozza(root, nomi[0], servizio, dati, dettagli, quota, s))
    except (OSError, ValueError) as err:
        return "Signore, non posso completare il preventivo. " + f.errore(err), {}
