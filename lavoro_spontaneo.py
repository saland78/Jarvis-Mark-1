"""Richieste di lavoro composte. Le uniche uscite sono letture e bozze locali."""

import re
import secrets
from datetime import datetime

import comprensione
import diagnostica
import domande_lavoro
import fascicolo_chat
import filo_documenti
import lingua_jarvis
import proposta_agenda
import promemoria_chat
import numeri_parlati
import preventivo_chat
import resoconto
import vi_dialoghi

_PERICOLO = re.compile(
    r"\b(?:invi\w*|mand\w*|spedisc\w*|pubblic\w*|inoltr\w*|condivid\w*|elimin\w*|cancell\w*|file|codice|password|upload|send|postare|telegram|whatsapp)\b"
)
_CREAZIONE = re.compile(
    r"\b(?:crea\w*|fai|fammi|facess\w*|prepar\w*|progetta\w*|realizz\w*|monta\w*|vorrei|redigi\w*|mi fai)\b"
)
_FORMATO = re.compile(r"\b(?:reels?|real video|video|carosell[oi])\b")
_IG = re.compile(r"\b(?:instagram|ig)\b")
_PREVENTIVO = re.compile(r"\b(?:un |il |nuovo )?preventivo (?:ad? |per |di |al )")
_NUOVA_OFFERTA = re.compile(
    r"(?:vorrei|fammi|mi fai|prepara|crea|predisponi|puoi preparare|fai) (?:un |il |una bozza di )?(?:nuovo )?preventivo"
)
_SERVIZIO = re.compile(
    r"(?:un |una |per )?(?:sito|sviluppo|servizio|progetto|app|applicazione|restyling|gestionale|grafica|automazione|consulenza|seo|posizionamento|ottimizzazione|campagna|logo|assistenza|manutenzione|pagina|ecommerce|e commerce|landing page)(?: [\w ]{1,100})?"
)
_PRIORITA = re.compile(
    r"\b(?:priorit[aà]|prima cosa|cosa (?:ho|devo) (?:da )?fare|da dove (?:parto|inizio)|cosa (?:mi )?aspetta)\b"
)
_POSTA = re.compile(r"\b(?:mail|email|posta|e mail|messaggi di posta)\b")
_COSTO = re.compile(
    r"(?<![\d.,])(\d{1,2}(?:\.\d{3})|\d{1,5})([.,]\d{1,2})?\s*(?:euro\b|€)", re.IGNORECASE
)
_CONSEGNA = re.compile(
    r"(?:consegna |consegna prevista )?(?:in |tra |entro |fra )?(?:\d{1,3}|un|uno|una|due|tre|quattro|cinque|sei|sette|otto|nove|dieci|quindici|venti|trenta) (?:giorn[oi]|settiman[ae]|mes[ei])(?: lavorativ[oi])?"
)
_NUOVO_TEMA = re.compile(
    r"\b(?:appuntamento|call|incontro|mail|meteo|tempo|oggi|domani|file|preventivo|appuntamenti|documenti|carosello|riunione|bozza|agenda|second brain)\b"
)


def _social(c):
    return bool(_IG.search(c) and _FORMATO.search(c) and _CREAZIONE.search(c))


def _offerta(c):
    return bool(
        _PREVENTIVO.search(c)
        and _CREAZIONE.search(c)
        and not re.search(
            r"\b(?:vecchio|precedente|avev\w*|inviato|storico|trova\w*|recuper\w*|mostra\w*|legg\w*|fatt[oa]|mail|pdf|ricevuto)\b",
            c,
        )
    )


def solo_anteprima(c):
    """L'eccezione al blocco di 'crea' non può mai passare agli strumenti operativi."""
    return bool(
        c.startswith("crea ")
        and not _PERICOLO.search(c)
        and (
            _social(c)
            or _offerta(c)
            or _NUOVA_OFFERTA.fullmatch(c)
            or re.match(r"^crea (?:un |il |una )?(?:reel|video|carosello)\b", c)
        )
    )


def _risposta(dati, tipo, dominio, breve, corpo="", *, seguito=False, **campi):
    breve = breve[:1].lower() + breve[1:]
    diagnostica.segna(intento=dominio, strumento=tipo, fallback="")
    dati["_tema_lavoro"] = dict(tipo=tipo, **campi)
    if breve.endswith("?") and not dati["_tema_lavoro"].get("attesa"):
        dati["_tema_lavoro"]["attesa"] = {
            "offerta": "servizio"
            if not campi.get("servizio")
            else "prezzo"
            if not campi.get("prezzo")
            else "consegna",
            "preventivo": "cliente",
            "proposta_agenda": "bozza",
        }.get(tipo)
    if seguito:
        dati["_seguito_lavoro"] = True
    if corpo:
        return vi_dialoghi.pannello(dati, dominio, breve, corpo)
    return "Signore, " + breve, {}


def _priorita(dati):
    ora = datetime.now(resoconto.agenda.ROMA)
    appuntamenti, agenda = resoconto.appuntamenti(ora)
    posta, mail = resoconto.messaggi(ora.timestamp())
    sintesi = f"{appuntamenti} {posta}"
    if len(mail) > 2:
        sintesi += " Dare precedenza alle richieste dei clienti prima della posta generica."
    elif any(re.match(r"^\d\d:\d\d · ", r) for r in agenda):
        sintesi += " Dare precedenza alla preparazione dell’impegno più vicino."
    elif len(mail) > 1 and not any(" · " in r for r in agenda[2:]):
        sintesi += " Da queste fonti non emergono priorità certe."
    # Nessun mittente, oggetto o titolo di evento nella memoria o nel messaggio.
    locale = dati.get("canale") != "whatsapp"
    return _risposta(
        dati,
        "priorita_oggi",
        "Priorità di oggi",
        sintesi,
        "\n".join(agenda + [""] + mail) if locale else "",
    )


def _dopo_cliente(frase, cliente):
    # L'articolo può essere parte della ragione sociale o un'aggiunta del parlato.
    nome = r"[\s-]*".join(re.escape(s) for s in cliente.split())
    m = re.match(
        r"^(?:(?:il |la |l[ ’']|lo |al )?(?:cliente )?)?(?:(?:il |la |l[ ’']|lo ))?" + nome + r"\b",
        frase,
        re.IGNORECASE,
    )
    return frase[m.end() :].strip() if m else None


def _dettagli(testo):
    # Le richieste sulla destinazione non sono voci da stampare nel preventivo.
    return re.split(
        r"(?:,?\s+(?:e poi |e |quindi |poi )?)(?:inserisc\w*|mettil\w*|salv\w*|archivi\w*)\b",
        testo,
        maxsplit=1,
        flags=re.IGNORECASE,
    )[0].strip(" ,.!?")


def _risposta_cliente(env, dati, c, prima):
    """Mantiene il servizio quando la risposta completa o corregge il cliente."""
    attesa = prima.get("attesa")
    if prima.get("tipo") != "preventivo" or attesa not in ("cliente", "verifica_nome"):
        return
    if attesa == "verifica_nome":
        if re.fullmatch(
            r"(?:s[iì]|confermo|esatto|è lei|è lui|va bene)(?: esatto| grazie| confermo| è lei| è lui)?",
            c,
        ):
            nome = prima["destinatario"]
            if len(fascicolo_chat.cartelle(env, nome)) != 1:
                return
            c = comprensione.parole(nome)
        elif c in ("no", "no grazie", "non è lei", "non è lui"):
            return ""
    parte = re.sub(r"^(?:(?:no|invece|intendo|intendevo|si tratta di|è|per|a|ad) )+", "", c)
    _, nome = filo_documenti._cliente(env, parte)
    if not nome:
        if not re.search(r"\b(?:non|preventivo|cerca|leggi|trova|quanto costa|mostra)\b", parte):
            ipotesi = preventivo_chat.possibile_cliente(env, parte, _SERVIZIO)
            if ipotesi:
                dati["_seguito_lavoro"] = True
                return (
                    "Prepara un preventivo per "
                    + parte
                    + (" per " + prima["servizio"] if prima.get("servizio") and not ipotesi[1] else "")
                )
        return
    resto = _dopo_cliente(parte, nome.replace("-", " "))
    if resto is None:
        return
    lavoro = preventivo_chat.descrizione(resto) if resto else prima.get("servizio", "")
    if resto and not _SERVIZIO.fullmatch(lavoro.lower()):
        return
    dati["_seguito_lavoro"] = True
    if attesa == "verifica_nome":
        dati["_cambio_cliente"] = True
    return "Prepara un preventivo per " + nome.replace("-", " ") + (" per " + lavoro if lavoro else "")


def preventivo_autonomo(env, dati, testo):
    """Una citazione persa non fornisce né cliente, né prezzo, né autorizzazioni."""
    frase = lingua_jarvis.senza_saluto(testo)
    c = comprensione.parole(frase)
    if (
        dati.get("canale") != "whatsapp"
        or len(frase) > 500
        or vi_dialoghi.riservato(frase)
        or _PERICOLO.search(c)
        or not re.search(r"\bnuovo preventivo (?:per|ad?|al) ", c)
    ):
        return
    nuova = preventivo_chat.richiesta(frase)
    if not nuova:
        return
    dati["dialogo"] = {}
    risultato = _proposta(env, dati, nuova, comprensione.parole(nuova), {})
    stato = dati.get("_tema_lavoro") or {}
    if stato.get("cliente") or stato.get("attesa") == "verifica_nome":
        return risultato


def _proposta(env, dati, frase, c, prima):
    remoto = dati.get("canale") == "whatsapp"
    if remoto:
        if prima.get("tipo") == "preventivo" and prima.get("attesa") == "cambio_cliente":
            if re.fullmatch(r"(?:no|lascia stare|non ora)(?: grazie)?", c):
                dati["_selezione"] = dati["_filo"]["precedente"]
                return "Signore, la bozza precedente resta invariata.", {}
            if re.fullmatch(r"(?:s[iì]|ok|va bene|certo)(?: grazie| per favore)?", c):
                # Si ricostruisce la richiesta senza ereditare dati economici dalla vecchia offerta.
                nome = prima["destinatario"]
                if len(fascicolo_chat.cartelle(env, nome)) != 1:
                    return "Signore, il fascicolo non è più univoco. Quale cliente intende?", {}
                dati["_cambio_cliente"] = True
                dati["_seguito_lavoro"] = True
                frase = "Prepara un preventivo per " + nome.replace("-", " ")
                c = comprensione.parole(frase)
                prima = {}
        ripresa = preventivo_chat.riprendi(env, dati, c)
        if ripresa is False:
            dati["_chiarimento"] = True
            return (
                "Signore, non trovo quella bozza in questa chat e progetto. Quale preventivo intende?",
                {},
            )
        if ripresa:
            prima, c = ripresa
            # Il comando normalizzato ha perso la virgola dei centesimi.
            if c:
                inizio = re.search(r"\b" + re.escape(c.split()[0]) + r"\b", frase, re.I)
                if not inizio:
                    return "Signore, mi ripete la modifica alla bozza?", {}
                frase = frase[inizio.start() :]
            if not c:
                dati["_selezione"] = dati["_filo"]["id"]
                return vi_dialoghi.pannello(
                    dati, "Preventivo", "ecco la bozza. Nessun invio.", dati["_filo"]["bozza"]
                )
        apertura = preventivo_chat.inizia(env, c, _SERVIZIO)
        if apertura == "":
            return "Signore, per quale singolo cliente preparo il preventivo?", {}
        if apertura:
            frase, c = apertura, comprensione.parole(apertura)
        if prima.get("tipo") == "offerta":
            nome = prima["cliente"]
            if c == comprensione.parole(nome):
                dati["_documenti"] = dict(
                    tipo="documenti", cliente=nome, chiavi=[], voci=[], attesa="elenco"
                )
                dati["_seguito_lavoro"] = True
                return f"Signore, la bozza è per {nome}. Vuole vedere i documenti del fascicolo?", {}
            if (
                c.startswith(("è nuovo", "è un nuovo", "lo dobbiamo fare"))
                and comprensione.parole(nome) in c
            ):
                dati["_chiarimento"] = True
                return (
                    f"Signore, sto preparando un nuovo preventivo per {nome} "
                    f"per {prima.get('servizio') or 'il servizio da definire'}. Qual è l’importo?"
                ), {}
    if _NUOVA_OFFERTA.fullmatch(c):
        return _risposta(
            dati,
            "preventivo",
            "Nuovo preventivo",
            "Per quale cliente e per quale servizio preparo il preventivo?",
        )
    sconto = preventivo_chat.sconto(frase, prima) if remoto and prima.get("tipo") == "offerta" else None
    scadenza = prima.get("tipo") == "offerta" and _CONSEGNA.fullmatch(c)
    seguito = bool(sconto) or (
        prima.get("tipo") == "offerta"
        and not _NUOVO_TEMA.search(c)
        and (
            scadenza
            or remoto
            and re.match(r"^(?:(?:anzi|meglio|facciamo|mettiamo|portiamo) )+(?:a )?\d", c)
            or _SERVIZIO.fullmatch(c)
            or re.match(r"^(?:per |un |una |il servizio |il prezzo |il sito |a \d|\d)", c)
        )
    )
    if not seguito and not _offerta(c):
        return
    if seguito:
        cliente = prima["cliente"]
        dettagli = "" if scadenza and not prima.get("mensile") else frase
        if dettagli:
            _, altro = filo_documenti._cliente(env, c)
            if altro and altro.replace("-", " ").title() != cliente:
                return _risposta(
                    dati,
                    "preventivo",
                    "Nuovo preventivo",
                    "Il cliente è diverso. Vuole iniziare un nuovo preventivo per "
                    + altro.replace("-", " ").title()
                    + "?",
                    **(dict(destinatario=altro, attesa="cambio_cliente", seguito=True) if remoto else {}),
                )
    else:
        destinatario = c[_PREVENTIVO.search(c).end() :]
        _, nome = filo_documenti._cliente(env, destinatario)
        if not nome:
            ipotesi = preventivo_chat.possibile_cliente(env, destinatario, _SERVIZIO) if remoto else None
            if ipotesi:
                candidato, lavoro = ipotesi
                oggetto = " per «" + lavoro + "»" if lavoro else ""
                return _risposta(
                    dati,
                    "preventivo",
                    "Nuovo preventivo",
                    f"Il preventivo{oggetto} è per {candidato.replace('-', ' ').title()}?",
                    destinatario=candidato,
                    servizio=lavoro,
                    attesa="verifica_nome",
                    seguito=prima.get("tipo") == "preventivo",
                )
            ambito = re.sub(r"^(?:il |lo |la |un |una )?", "", _dettagli(destinatario))
            servizio = (
                ambito
                if len(ambito) < 120 and _SERVIZIO.fullmatch(ambito) and not re.search(r"\d", ambito)
                else ""
            )
            return _risposta(
                dati,
                "preventivo",
                "Nuovo preventivo",
                ("Ho tenuto a mente il servizio richiesto. " if servizio else "")
                + "A quale cliente del Second Brain devo intestare il preventivo?",
                servizio=servizio,
            )
        cliente = nome.replace("-", " ").title()
        parti = re.split(r"\bpreventivo\s+(?:ad?|per|di|al)\s+", frase, maxsplit=1, flags=re.IGNORECASE)
        dettagli = _dopo_cliente(_dettagli(parti[-1]), cliente)
        if remoto and dettagli:
            descrizione = preventivo_chat.descrizione(dettagli)
            if descrizione != dettagli and _SERVIZIO.fullmatch(descrizione.lower()):
                dettagli = "per " + descrizione
        if (
            dettagli is None
            or dettagli
            and not re.match(
                r"^(?:per|da|di|sul|a|del|con|su|sito|\d)\b|^[.,!?]", dettagli, re.IGNORECASE
            )
        ):
            return _risposta(
                dati,
                "preventivo",
                "Nuovo preventivo",
                "Mi indichi un solo cliente e il servizio richiesto.",
            )
    if "|" in dettagli or len(dettagli) > 280:
        return
    if remoto:
        canone = sconto or preventivo_chat.canone(dettagli, prima if seguito else {})
        if isinstance(canone, str):
            dati["_chiarimento"] = True
            return "Signore, " + canone, {}
        if canone:
            servizio, prezzo, mesi, riduzione = canone
            tariffa = f"{prezzo} euro al mese"
            durata = f"{mesi} " + ("mese" if mesi == 1 else "mesi") if mesi else "da definire"
            totale, rate = preventivo_chat.piano(prezzo, mesi, riduzione)
            dettaglio = (
                f"{tariffa} per {durata}, in tutto {totale}." if mesi else f"{tariffa}. Per quanti mesi?"
            )
            if riduzione:
                mese = "primo mese" if riduzione[0] == 1 else f"mese {riduzione[0]}"
                dettaglio = (
                    f"Sconto del {riduzione[1]}% sul {mese}. Totale {totale}. "
                    "Ho modificato solo la bozza in chat. Il preventivo originale è intatto."
                )
            corpo = (
                f"Preventivo per {cliente}\n\nServizio · {servizio}\nCanone · {tariffa}\n"
                f"Durata · {durata}{rate}\nTotale · {totale}\n\nAndrea Salardi · andreadesign.it"
            )
            dati["_bozza"] = corpo
            r, s = _risposta(
                dati,
                "offerta",
                "Nuovo preventivo",
                f"bozza per {cliente}, senza invio. {dettaglio}",
                corpo,
                seguito=bool(seguito),
                cliente=cliente,
                servizio=servizio,
                prezzo=prezzo,
                mesi=mesi,
                mensile=True,
                sconto=riduzione,
                attesa=None if mesi else "durata",
            )
            s["direzione_id"] = "bozza-" + secrets.token_urlsafe(24)
            return r, s
        if seguito and prima.get("mensile"):
            dati["_chiarimento"] = True
            return "Signore, intende cambiare il canone mensile o la durata?", {}
    costo = _COSTO.search(dettagli)
    servizio = re.sub(
        r"\s+(?:a |da |per |di |al prezzo di |con importo )?$",
        " ",
        dettagli[: costo.start()] if costo else dettagli,
        flags=re.IGNORECASE,
    )
    servizio = re.sub(
        r"^(?:(?:per|a|da|di|un|una|il servizio|il prezzo) )+",
        "",
        servizio.strip(" ,.!?"),
        flags=re.IGNORECASE,
    )
    if comprensione.parole(servizio) in ("per", "a", "da", "di", "il prezzo", "un", "una"):
        servizio = ""
    if seguito and not servizio:
        servizio = prima.get("servizio", "")
    prezzo = costo[1] + (costo[2] or "") if costo and len(_COSTO.findall(dettagli)) == 1 else ""
    if prezzo and remoto and costo:
        base = f"{int(costo[1].replace('.', '')):,}".replace(",", ".")
        prezzo = base + (costo[2] or "").replace(".", ",")
    consegna = prima.get("consegna", "") if seguito else ""
    if scadenza:
        consegna = re.sub(r"^consegna (?:prevista )?", "", c)
    if not prezzo and seguito and not re.search(r"\d", dettagli):
        prezzo = prima.get("prezzo", "")
    manca = (
        "Quale lavoro devo includere?"
        if not servizio
        else "Qual è l’importo?"
        if not prezzo
        else "Quali tempi di consegna vuole indicare?"
        if not consegna
        else "Ho aggiornato anche i tempi di consegna."
    )
    if remoto and not prezzo and re.search(r"\b(?:posizionamento organico|seo)\b", servizio, re.I):
        manca = "Quale importo vuole indicare? È un canone mensile o un costo una tantum?"
    corpo = (
        f"Preventivo per {cliente}\n\nServizio · {servizio or 'da definire'}\nImporto · "
        + (prezzo + " euro" if prezzo else "da definire")
        + f"\nConsegna · {consegna or 'da concordare'}\n\nAndrea Salardi · andreadesign.it"
    )
    if re.search(r"\b(?:voci|dettagliato|dettaglio)\b", c) and "sito web" in servizio.casefold():
        corpo = corpo.replace(
            "\nImporto ·",
            "\nVoci proposte da confermare · analisi e struttura, grafica, sviluppo, collaudo.\nImporto ·",
        )
    dati["_bozza"] = corpo
    r, s = _risposta(
        dati,
        "offerta",
        "Nuovo preventivo",
        f"bozza per {cliente}, senza invio. {manca}",
        corpo,
        seguito=bool(seguito),
        cliente=cliente,
        servizio=servizio,
        prezzo=prezzo,
        consegna=consegna,
    )
    s["direzione_id"] = "bozza-" + secrets.token_urlsafe(24)
    return r, s


def _instagram(dati, c, scelta):
    spiegazione = scelta == "spiega"
    prima = dati.get("dialogo") or {}
    formato = prima.get("formato", "reel") if spiegazione else scelta
    statico = formato == "carosello" or (
        not formato and bool(re.search(r"\b(?:static\w*|carosell\w*)\b", c))
    )
    sequenza = (
        "1. Il tuo sito riceve visite, ma il telefono resta muto?\n"
        "2. Apri la pagina da telefono. Si capisce in cinque secondi che cosa offri?\n"
        "3. Mostra un lavoro reale vicino al pulsante di contatto.\n"
        "4. Togli dal modulo i campi che puoi chiedere dopo.\n"
        "5. Seguimi per altri controlli pratici da fare sul tuo sito."
    )
    if statico:
        voce = "per Instagram le propongo un carosello di cinque slide. Nessuna pubblicazione."
    else:
        if scelta == "reel" and re.search(r"\b(?:montalo|montala|spot|montaggio)\b", c):
            voce = (
                "per lo spot Instagram posso preparare la sequenza e i testi. "
                "Il montaggio del video non è disponibile da qui. "
                "Propongo di mostrare prima il problema sullo schermo e poi come risolverlo."
            )
        elif scelta == "reel":
            voce = (
                "si riferiva a un Reel per far crescere i follower del suo profilo Instagram. "
                "Le propongo di mostrare in 22 secondi tre controlli che un imprenditore può fare sul proprio sito. "
                "La frase finale invita a seguirla per altri consigli. Ecco la traccia di montaggio."
            )
        elif spiegazione:
            voce = (
                "parlavo del suo profilo Instagram. Il Reel è un breve video, il carosello è una serie di immagini statiche. "
                "Per attirare follower propongo tre controlli pratici sul sito. Preferisce il carosello o il Reel?"
            )
        else:
            voce = (
                "per il suo profilo Instagram ho preparato una traccia di montaggio per un Reel. "
                "Aveva scelto contenuti statici. Preferisce il carosello o vuole fare un’eccezione per questo Reel?"
            )
        sequenza = "Proposta per il Reel · nessun video montato o pubblicato.\n" + "\n".join(
            f"{tempo} s · {r[3:]}"
            for tempo, r in zip(("0–3", "3–8", "8–13", "13–18", "18–22"), sequenza.splitlines())
        )
    return _risposta(
        dati,
        "social",
        "Instagram",
        voce,
        sequenza,
        seguito=bool(scelta),
        formato="carosello" if statico else "reel",
        attesa="formato" if voce.endswith("?") else None,
    )


def _libri(dati, voce, corpo, fonti, seguito=False, **filtri):
    # Teniamo separati i collegamenti verificati dal testo privato e dalla sintesi vocale.
    r, s = _risposta(
        dati, "editoria", "Analisi KDP", voce, corpo, seguito=seguito, fonti=fonti or [], **filtri
    )
    if fonti:
        s["dati_pannello"]["fonti_libri"] = fonti
    return r, s


def promemoria_personale(frase, dati):
    c = comprensione.parole(lingua_jarvis.senza_saluto(frase))
    prima = dati.get("dialogo") or {}
    if dati.get("canale") == "whatsapp" and dati.get("_memo_wa") and not vi_dialoghi.riservato(frase):
        memo = promemoria_chat.personale(dati["_memo_wa"],c,prima)
        if memo:
            breve, stato, seguito = memo
            if stato is None:
                dati["_consulta"] = True
                return "Signore, " + breve, {"_ricevuta_memo": True}
            testo, extra = _risposta(
                dati, "promemoria_chat", "Promemoria personale", breve, seguito=seguito, **stato
            )
            # Data e ora devono rimanere leggibili anche per chi detta il promemoria.
            extra["_ricevuta_memo"] = True
            return testo, extra


def gestisci(env, testo, dati, cerca):
    if any(dati.get(k) for k in ("anteprima", "promozione_id", "proposta_progetto_id")):
        return
    frase = lingua_jarvis.senza_saluto(testo)
    if dati.get("canale") == "whatsapp":
        frase = preventivo_chat.solo_bozza(frase)
    c = comprensione.parole(frase)
    prima = dati.get("dialogo") or {}
    if (
        dati.get("canale") == "whatsapp"
        and len(frase) <= 500
        and not _PERICOLO.search(c)
        and not vi_dialoghi.riservato(frase)
    ):
        nuova = preventivo_chat.richiesta(frase)
        if nuova:
            frase, c = nuova, comprensione.parole(nuova)
        else:
            risposta = _risposta_cliente(env, dati, c, prima)
            if risposta == "":
                return _risposta(
                    dati,
                    "preventivo",
                    "Nuovo preventivo",
                    "A quale cliente lo intesto?",
                    servizio=prima.get("servizio", ""),
                    seguito=True,
                )
            if risposta:
                frase, c = risposta, comprensione.parole(risposta)
    if (
        dati.get("canale") == "whatsapp"
        and not vi_dialoghi.riservato(frase)
        and (prima.get("tipo") == "offerta" or _offerta(c) or "bozza" in c)
    ):
        normalizzata = numeri_parlati.offerta(frase)
        if re.search(r"\b(?:\w+|\d+) (?:o|oppure) \d+ (?:euro|al mese|per cento)\b", normalizzata, re.I):
            dati["_chiarimento"] = True
            return "Signore, quale dei due valori devo usare? La bozza resta invariata.", {}
        frase = normalizzata
        c = comprensione.parole(frase)
    memo = promemoria_personale(frase, dati)
    if memo:
        return memo
    # Si toglie una clausola negativa solo per la proposta social in lettura.
    social_senza_invio = re.sub(
        r"\s+(?:senza pubblicare|non pubblicare|senza inviare|non inviare)(?: nulla| niente)?$", "", c
    )
    if (
        social_senza_invio != c
        and prima.get("tipo") == "social"
        and not _PERICOLO.search(social_senza_invio)
    ):
        c = social_senza_invio
    # «Per pubblicare un libro» descrive lo scopo della ricerca, non un'azione.
    if "kdp" in c and "mercato" in c:
        c = re.sub(r"\bper pubblicare (?:un |il )?libro\b", "per un libro", c)
    if (
        not c
        or len(c) > 500
        or vi_dialoghi.riservato(frase)
        or _PERICOLO.search(c)
        or re.match(r"^(?:correzione |impara |annulla )", c)
        or c.startswith("non ")
        and not domande_lavoro.chiarisci(c)
    ):
        return
    if dati.get("canale") == "whatsapp":
        memo = promemoria_chat.interpreta(c, prima)
        if memo:
            breve, stato, seguito = memo
            return _risposta(dati, "promemoria_chat", "Promemoria in bozza", breve, seguito=seguito, **stato)
    scelta = domande_lavoro.social(c, prima)
    if scelta or _social(c):
        if scelta == "spiega" and c in ("si", "sì", "va bene", "ok"):
            # Il consenso ambiguo non è un'autorizzazione e non chiude la scelta.
            dati["_chiarimento"] = True
        return _instagram(dati, c, scelta)
    if dati.get("_solo_anteprima"):
        return _proposta(env, dati, frase, c, {})
    if (
        _POSTA.search(c)
        and _PRIORITA.search(c)
        and not re.search(r"\b(?:domani|ieri|settimana|scriv\w*|prepar\w*|bozza)\b", c)
    ):
        return _priorita(dati)
    confronto = domande_lavoro.editoria(testo, c, dati, cerca)
    if confronto:
        risultato, filtri = confronto
        return _libri(dati, *risultato, **filtri)
    if prima.get("tipo") == "editoria" and re.fullmatch(
        r"(?:(?:e|le|dammi|mostrami|quali sono|mi dai|i) )*(?:fonti|link)", c
    ):
        fonti = prima.get("fonti")
        filtri = {k: v for k, v in prima.items() if k not in ("tipo", "fonti", "_rif_documento")}
        return _libri(
            dati,
            "fonti Amazon.com della ricerca precedente.",
            "Schede in ordine di confronto." if fonti else "Nessuna scheda verificata.",
            fonti,
            seguito=True,
            **filtri,
        )
    if (
        prima.get("attesa")
        and domande_lavoro.chiarisci(c)
        and prima.get("tipo") in ("offerta", "preventivo", "proposta_agenda")
    ):
        if prima["tipo"] == "offerta":
            soggetto = "al preventivo per " + prima["cliente"]
        elif prima["tipo"] == "preventivo":
            soggetto = "al destinatario del nuovo preventivo"
        else:
            soggetto = "alla bozza per " + prima["titolo"]
        domande = {
            "cliente": "A quale cliente lo intesto?",
            "verifica_nome": "Intende " + prima.get("destinatario","").replace("-"," ").title() + "?",
            "cambio_cliente": "Vuole iniziare una bozza separata per " + prima.get("destinatario", "") + "?",
            "servizio": "Che lavoro devo includere?",
            "prezzo": "Qual è l’importo?",
            "consegna": "Quali tempi di consegna indico?",
            "durata": "Per quanti mesi calcolo il canone?",
            "bozza": "Vuole che prepari la bozza senza inviti?",
        }
        dati["_chiarimento"] = True
        return "Signore, mi riferivo " + soggetto + ". " + domande.get(prima["attesa"], ""), {}
    if dati.get("canale") != "whatsapp" and prima.get("tipo") == "preventivo" and prima.get("attesa") == "cliente" and len(c.split()) <= 6:
        _, nome = filo_documenti._cliente(env, c)
        if nome and _dopo_cliente(re.sub(r"^(?:per |a |ad )", "", c), nome.replace("-", " ")) == "":
            dati["_seguito_lavoro"] = True
            frase = "Prepara un preventivo per " + nome.replace("-", " ")
            if dati.get("canale") != "whatsapp" and prima.get("servizio"):
                frase += " per " + prima["servizio"]
            c = comprensione.parole(frase)
    r = _proposta(env, dati, frase, c, prima)
    if r:
        return r
    proposta = proposta_agenda.interpreta(c, prima, remoto=dati.get("canale") == "whatsapp")
    if proposta:
        breve, stato, inizio = proposta
        r, s = _risposta(
            dati,
            "proposta_agenda" if stato else "agenda",
            "Appuntamento",
            breve,
            "Controlli giorno e ora prima di importare la bozza. Può cambiare la durata in Calendario."
            if inizio and dati.get("canale") != "whatsapp"
            else "",
            seguito=prima.get("tipo") == "proposta_agenda",
            **{k: v for k, v in (stato or {}).items() if k != "tipo"},
        )
        if inizio and dati.get("canale") != "whatsapp":
            s["dati_pannello"]["evento_ics"] = proposta_agenda.file_locale(stato, inizio)
        return r, s
