"""Ricerca per nome nelle cartelle autorizzate e seguito della lettura nella stessa scheda."""

import os
import re
import secrets
import threading
import time
from difflib import SequenceMatcher
from itertools import islice
from pathlib import Path

import comprensione
import importi_preventivo
import lettura_progetti as lettura
from azioni_file import _directory, _SUFFISSI

_VAULT = re.compile(rf"\b(?:{lettura._NOME_VAULT}|mio secondo (?:in|brevi)|volt second brain)\b")
_OGGETTO = re.compile(r"\b(?:cartell[ae]|fascicol[oi]|directory|document[oi]|file|files|anagrafica|scheda cliente)\b")
_LEGGI = re.compile(r"\b(?:guard\w*|ved\w*|legg\w*|visualizz\w*|consult\w*|apr\w*|vai|cerc\w*|"
                    r"trov\w*|mostr\w*|controll\w*|verific\w*|analizz\w*|acced\w*|elenc\w*|dove|quali|che cosa|cosa)\b")
_ALTRA_AZIONE = re.compile(r"\b(?:crea\w*|modific\w*|scriv\w*|aggiorn\w*|sostituisc\w*|aggiungi\w*|"
                           r"rinomin\w*|spost\w*|cancell\w*|elimin\w*|invi\w*|manda\w*|ricordati|memorizza|appunta|annota)\b")
_WEB = re.compile(r"\b(?:in rete|sul web|su internet|online|su google)\b")
_ELENCO = re.compile(r"\b(?:i file|files|documenti|materiali|elenca i contenuti|mostrami i contenuti|elencali)\b")
_SCHEDA = re.compile(r"\b(?:scheda|anagrafica)\b")
_SCELTA = re.compile(r"(?:(?:apri|leggi|mostrami|prendi) )?(?:(?:il|la|numero) )?(prim[oa]|second[oa]|terz[oa]|\d{1,2})")
_SEGUI = re.compile(r"(?:s[iì]|ok|aprila|aprilo|guardala|guarda la|quella|quello|esatto|s[iì] aprila|"
                    r"s[iì] conferm[oa]|(?:s[iì] )?apri(?: la cartella)?|vai|cosa contiene|cosa c [eè] dentro|cosa c [eè]|che cosa contiene)")
_CHIEDI = re.compile(r"\b(?:dimm\w*|damm\w*|fammi|leggimi|voglio|vorrei)\b")
_SEZIONI = (("00-anagrafica", "la scheda", "nella scheda"), ("01-progetto", "il progetto", "nel progetto"),
            ("02-preventivi-e-accordi", "i preventivi e gli accordi", "tra preventivi e accordi"),
            ("03-materiale-ricevuto", "il materiale ricevuto", "nel materiale ricevuto"),
            ("04-accessi-e-tecnica", "la parte tecnica", "nella parte tecnica"))
_MEMORIA = {}
_LOCK = threading.Lock()


def _turno(chiave=None, salva=None):
    # Il navigatore non decide percorsi, né condivide lo stato con altre schede.
    ora = time.monotonic()
    with _LOCK:
        for k in [k for k, (fine, _) in _MEMORIA.items() if fine <= ora]:
            del _MEMORIA[k]
        if salva is None:
            return _MEMORIA.get(chiave, (0, None))[1] if isinstance(chiave, str) else None
        if len(_MEMORIA) >= 128:
            del _MEMORIA[next(iter(_MEMORIA))]
        k = secrets.token_urlsafe(24)
        _MEMORIA[k] = (ora + 300, salva)
        return k


def _catalogo(radici):
    """I nomi provengono dal disco, anche per nuovi clienti e preventivi."""
    for area, radice in radici:
        if not radice:
            continue
        root = Path(radice).expanduser().resolve()
        annidate = lettura.altre_radici(radici, root)
        gruppi = [()] if area == "Progetti clienti" else [
            ("projects", "clienti"), ("projects", "prospect"), ("projects",)]
        for gruppo in gruppi:
            try:
                with _directory(root, gruppo) as fd, os.scandir(fd) as entrate:
                    for e in sorted(entrate, key=lambda x: x.name.casefold()):
                        if lettura._ESCLUDI.search(e.name) or not e.is_dir(follow_symlinks=False):
                            continue
                        if gruppo == ("projects",) and e.name in ("clienti", "prospect"):
                            continue
                        if root.joinpath(*gruppo, e.name) in annidate:
                            continue
                        yield area, root, Path(*gruppo, e.name)
            except OSError:
                continue


def _trova(frase, voci, simili):
    # Confronta gruppi di parole in qualsiasi posizione, senza confondere un
    # cognome parziale con una conferma. A parità di nome conserva entrambe le aree.
    parole = [lettura._norm(p) for p in re.findall(r"[^\W_]+", frase)][:80]
    gruppi = {''.join(parole[i:i+n]) for i in range(len(parole)) for n in range(1, 7)}
    esatte, vicine, parziali = [], [], []
    lunghezza_parziale = 4 if re.search(r"\bfascicol[oi]\b", frase) else 5
    distintive = set(parole) - {"cliente", "clienti", "progetto", "progetti", "cartella", "documenti",
                               "secondo", "second", "brain", "archivio", "appunti", "interni", "materiale",
                               "fascicolo", "fascicoli"}
    for voce in voci:
        nome = lettura._norm(voce[2].name)
        if len(nome) < 3:
            continue
        if nome in gruppi:
            esatte.append((nome, voce))
        elif simili and len(nome) >= 5:
            parti = [lettura._norm(p) for p in re.findall(r"[^\W_]+", voce[2].name)]
            if any(len(p) >= lunghezza_parziale and p in distintive for p in parti):
                parziali.append(voce)
            for g in gruppi:
                if abs(len(g) - len(nome)) > 2 or len(g) < 4:
                    continue
                if SequenceMatcher(None, nome, g, autojunk=False).ratio() >= 0.83:
                    vicine.append(voce)
                    break
    if esatte:
        return True, [v for n, v in esatte if not any(n != m and n in m for m, _ in esatte)]
    return False, list(dict.fromkeys(vicine + parziali))


def _documenti(voce):
    """Elenca file ordinari fino a tre livelli sotto il fascicolo. Nessun contenuto."""
    area, root, relativo = voce
    def visita(cartella, profondita):
        with _directory(root, cartella.parts) as fd, os.scandir(fd) as entrate:
            for e in sorted(entrate, key=lambda x: x.name.casefold()):
                if lettura._ESCLUDI.search(e.name) or e.is_symlink():
                    continue
                if e.is_dir(follow_symlinks=False) and profondita:
                    yield from visita(cartella / e.name, profondita - 1)
                elif e.is_file(follow_symlinks=False):
                    yield area, root, cartella / e.name
    return visita(relativo, 3)


def _risposta(testo, dati, voci=(), modo="cartella", ambito=None):
    extra = {"pannello": "lettura", "dati_pannello": dati}
    if voci or ambito:
        extra["lettura_id"] = _turno(salva=(tuple(voci), modo, ambito))
    return testo, extra


def _nome_parlato(nome):
    """Il nome come lo si dice: «monica-verdi» diventa «Monica Verdi». Mai le iniziali."""
    parlato = " ".join(p for p in re.split(r"[-_\s]+", nome) if p)
    return parlato.title() if parlato == parlato.lower() else parlato


def _elenca(parti):
    return parti[0] if len(parti) == 1 else ", ".join(parti[:-1]) + " e " + parti[-1]


def _proponi(voci, modo, ambito):
    if not voci:
        return _risposta("Non ho trovato quel nome nelle cartelle consultate. Può ripeterlo?", {}, ambito=ambito)
    opzioni = [{"nome": p.name, "area": a, "percorso": str(p)} for a, _, p in voci[:8]]
    nomi = list(dict.fromkeys(_nome_parlato(p.name) for _, _, p in voci))
    if len(voci) == 1:
        testo = f"Ho trovato la cartella {nomi[0]}. Dica «apri la cartella» per confermare oppure ripeta il nome."
    elif len(nomi) == 1:
        testo = f"Ho trovato la cartella {nomi[0]} in {_elenca(list(dict.fromkeys(a for a, _, _ in voci)))}. Quale apro?"
    else:
        altre = len(nomi) - 4
        testo = (f"Ho trovato {len(nomi)} cartelle: {_elenca(nomi[:4] + ([f'altre {altre}'] if altre > 0 else []))}."
                 " Quale apro?")
    return _risposta(testo, {"titolo": "Conferma la scelta", "opzioni": opzioni}, voci[:8], modo, ambito)


def _migliore(voci):
    """Tra più versioni dello stesso documento sceglie quella leggibile principale, se è una sola."""
    def punteggio(v):
        p = v[2]
        return (p.suffix.lower() in _SUFFISSI, p.suffix.lower() == ".md", "allegati" not in p.parts)
    leggibili = sorted((v for v in voci if v[2].suffix.lower() in _SUFFISSI), key=punteggio, reverse=True)
    if leggibili and (len(leggibili) == 1 or punteggio(leggibili[0]) > punteggio(leggibili[1])):
        return leggibili[0]
    return None


def _da_proporre(file):
    """Il documento da offrire per primo: il preventivo, altrimenti la scheda del cliente."""
    preventivi = [v for v in file if "preventivo" in re.findall(r"[^\W_]+", v[2].stem.casefold())]
    scelta = _migliore(preventivi)
    if scelta:
        return scelta, "il preventivo"
    schede = [v for v in file if v[2].parent.name == "00-anagrafica" and v[2].suffix.lower() == ".md"]
    if len(schede) == 1:
        return schede[0], "la scheda"
    return None


def _riassunto_elenco(percorso, file):
    conta = {}
    for _, _, p in file:
        parti = p.relative_to(percorso).parts
        conta[parti[0] if len(parti) > 1 else ""] = conta.get(parti[0] if len(parti) > 1 else "", 0) + 1
    quanti = "un file" if len(file) == 1 else f"{len(file)} file"
    sezioni = [f"{conta[s]} {dove}" for s, _, dove in _SEZIONI if s in conta]
    testo = f"Nella cartella {_nome_parlato(percorso.name)} ci sono {quanti}"
    testo += (": " + _elenca(sezioni) + ".") if sezioni else "."
    testo += " L'elenco è sul pannello."
    proposta = _da_proporre(file)
    return testo + (f" Vuole che le apra {proposta[1]}?" if proposta
                    else " Mi dica il nome o il numero del documento da aprire.")


def _mostra(voce, modo):
    area, root, percorso = voce
    if modo == "testo":
        if percorso.suffix.lower() not in _SUFFISSI:
            return _risposta("Posso mostrare il nome di questo file, ma non leggerne il formato.", {})
        return _risposta(*lettura.apri(voce, False))
    if modo == "cartella":
        testo, dati = lettura.apri(voce, True)
        if not dati:
            return _risposta(testo, dati)
        n = len(dati["elementi"]) + dati["omessi"]
        quanti = "un elemento" if n == 1 else f"{n} elementi"
        sezioni = {e["nome"] for e in dati["elementi"] if e["tipo"] == "Cartella"}
        elementi = [descrizione for nome, descrizione, _ in _SEZIONI if nome in sezioni]
        testo = f"Ho aperto la cartella {_nome_parlato(percorso.name)}. Contiene {quanti}."
        if len(elementi) >= 2:
            testo += " Vedo " + ", ".join(elementi[:-1]) + " e " + elementi[-1] + "."
        testo += " Vuole vedere i documenti?"
        figli = [(area, root, percorso / e["nome"], e["tipo"]) for e in dati["elementi"]]
        risposta, extra = _risposta(testo, dati, [voce, *figli], "aperta", area)
        extra["_offerta_elenco"] = True
        return risposta, extra
    try:
        file = list(islice(_documenti(voce), 201))
    except OSError:
        return _risposta("Non riesco a leggere tutte le cartelle di questo progetto. Verifichi i permessi sul Mac.", {})
    if modo == "scheda":
        file = [v for v in file if v[2].name.lower().startswith(("cliente-", "lead-"))
                and v[2].suffix.lower() == ".md" and v[2].parent.name == "00-anagrafica"]
        if not file:
            return _risposta("Non ho trovato una scheda cliente in questa cartella.", {}, [voce], "aperta", area)
        if len(file) == 1:
            testo, dati = lettura.apri(file[0], False)
            return _risposta(testo, dati, [voce], "aperta", area)
    dati = {"titolo": percorso.name, "area": area, "percorso": str(percorso),
            "elementi": [{"tipo": "File", "nome": str(p.relative_to(percorso))} for _, _, p in file[:30]],
            "omessi": max(0, len(file) - 30), "_consultazione": ("cartella", str(root))}
    if len(file) > 200:
        dati.pop("omessi")
        testo = "Ho trovato più di 200 file. Mostro i primi 30."
    elif file:
        testo = _riassunto_elenco(percorso, file)
    else:
        testo = "Non ho trovato file visibili nei primi tre livelli della cartella."
    return _risposta(testo, dati, [voce, *file[:30]], "elenco", area)


# Un nome esplicito ha la precedenza. Per riusare un fascicolo, ogni parola
# residua deve avere una funzione nel seguito, altrimenti potrebbe essere un nuovo cliente.
_RIFERIMENTI = set("""
    e ed ma allora adesso ora poi ancora anche quindi scusa per favore grazie gentilmente
    si sì ok certo va bene dai vorrei voglio che tu mi me li le lo la il i gli un una l
    puoi può potresti riesci a fai fammi farmi fa vedere vederli vediamo vedo vedere mostrarli
    mostra mostrami mostrameli mostrarmeli visualizza visualizzali elenca elencami elencali elencameli elencarmeli elencare
    dimmi dirmi dimmeli dammi dammeli quali quanti quante sono ci ce ne c è e contiene
    contengono hai trovato trovati in dentro di del della delle dei nella nel negli nelle
    questa questo quella quello stessa stesso sua suo suoi sue relativi relativa appena aperto
    aperta prima precedente selezionata selezionato corrente qui lì li tutti tutte
    file files documenti cartella fascicolo progetto cliente scheda anagrafica contenuto
    contenuti cartelle materiale ricevuto preventivi accordi tecnica parte
    apri aprimi leggi leggimi leggerli vedere guardare guarda consultare controlla consulta
    elenco lista completo completa presenti salvati ci stanno disponibili cosa
    torna torniamo alla al ai all riprendi riprendiamo stavamo parlando parlavamo precedente
    lei lui loro cliente clienti quest quel quei quelli queste questi della riguardo riguarda
""".split())
_LISTA = re.compile(r"\b(?:file|files|documenti|elenca\w*|elenco|lista|mostrameli|mostrarmeli|vederli|dammeli|dimmeli|quanti|quante|contenut[oi])\b")
_PROFILO = re.compile(r"\b(?:chi (?:è|era)|(?:che )?cosa (?:sai|ricordi|abbiamo|mi sai dire|mi puoi dire)|parlami|raccontami|informazioni)\b")
_RIFERIMENTO_PERSONA = re.compile(r"\b(?:lei|lui|questa cliente|questo cliente|suo conto|questa persona|questa azienda)\b")
_TIPO_DOCUMENTO = re.compile(r"\b(preventivo|accordo|contratto|brief|fattura|verbale|trascrizione)\b")
_DINIEGO = re.compile(r"\b(?:non|senza)\b")
_RECLAMO = re.compile(r"\bnon (?:mi |me li |li |me le |le )?(?:hai (?:ancora )?(?:mostrato|mostrati|fatto vedere|elencato|elencati)|vedo|riesco a vedere|trovo|appaiono|si vedono)\b")


def _fascicolo(voce, radici):
    area, root, relativo = voce[:3]
    for v in _catalogo(radici):
        if v[:2] == (area, root) and (relativo == v[2] or v[2] in relativo.parents):
            return v
    return voce[:3]


def completa(esito, token, radici):
    """Mantiene il contesto anche per il lettore generico e per le parentesi nella conversazione."""
    risposta, extra = esito
    if extra.get("lettura_id"):
        return esito
    dettagli = extra.get("dati_pannello") or {}
    precedente = _turno(token)
    if extra.get("pannello") == "lettura":
        if "elementi" in dettagli and dettagli.get("percorso"):
            for area, root in radici:
                if root and area == dettagli.get("area"):
                    voce = (area, Path(root).expanduser().resolve(), Path(dettagli["percorso"]))
                    return _mostra(voce, "cartella")
        if "testo" not in dettagli:
            return esito
        for area, root in radici:
            if root and area == dettagli.get("area") and dettagli.get("percorso"):
                cartella = Path(dettagli["percorso"]).parent
                if cartella.parts:
                    voce = (area, Path(root).expanduser().resolve(), cartella)
                    return _risposta(risposta, dettagli, [_fascicolo(voce, radici)], "pausa", area)
        return esito
    if precedente and precedente[1] in ("aperta", "elenco", "pausa", "importo"):
        voci, stato, ambito = precedente
        # Dopo una parentesi restano disponibili i riferimenti espliciti, mai un sì isolato.
        extra["lettura_id"] = _turno(salva=((voci[0],), "pausa", ambito))
    return esito


def _seguito(frase, precedente, radici):
    voci, stato, ambito = precedente
    if not voci:
        return None
    if stato in ("cartella", "file", "scheda"):
        if _LISTA.search(frase) and set(frase.split()) <= _RIFERIMENTI:
            if len(voci) == 1 and re.match(r"^(?:s[iì]|esatto|ok)\b", frase):
                return _mostra(voci[0], "file")
            return _proponi(voci, "file", ambito)
        return None
    if re.search(r"\b(?:cartella|fascicolo|documenti)\b", frase):
        # Vosk può confondere "file" e "film". Correggere solo nel seguito
        # della consultazione, senza alterare ricerche di cinema o nomi propri.
        frase = re.sub(r"\b(?:i|dei) (?:film|fai|fail)\b", "i file", frase)
    if stato == "aperta" and re.fullmatch(r"s[iì] elenca (?:mail|me li|meli)", frase):
        return _mostra(voci[0], "file")
    if _PROFILO.search(frase) and _RIFERIMENTO_PERSONA.search(frase) and not re.search(
            r"\b(?:mail|posta|agenda|calendario|internet|web|notizie|meteo)\b", frase):
        return _mostra(_fascicolo(voci[0], radici), "scheda")
    parole = set(frase.split())
    if not parole or parole - _RIFERIMENTI:
        return None
    voce = voci[0]
    if parole & {"scheda", "anagrafica"}:
        return _mostra(_fascicolo(voce, radici), "scheda")
    if parole & {"preventivi", "accordi", "materiale", "tecnica", "progetto"} and not _LISTA.search(frase):
        area, root, relativo = _fascicolo(voce, radici)
        _, contenuto = lettura.apri((area, root, relativo), True)
        termini = parole & {"preventivi", "accordi", "materiale", "tecnica", "progetto"}
        sezioni = [e["nome"] for e in contenuto.get("elementi", [])
                   if e["tipo"] == "Cartella" and termini <= set(e["nome"].casefold().split("-"))]
        if len(sezioni) == 1:
            return _mostra((area, root, relativo / sezioni[0]), "file")
        return _risposta("Non trovo una sezione con questo nome nella cartella.", {}, *precedente)
    if _LISTA.search(frase) or (parole & {"quali", "dentro", "contiene"}):
        return _mostra(voce, "file")
    if parole & {"cartella", "fascicolo", "cliente"}:
        return _mostra(_fascicolo(voce, radici), "cartella")
    return None


def _documento_cliente(voce, tipo):
    """Selezione circoscritta al fascicolo. Non apre in automatico una delle varianti."""
    area, root, relativo = voce
    try:
        voci = [v for v in islice(_documenti(voce), 201)
                if tipo in re.findall(r"[^\W_]+", v[2].stem.casefold())]
    except OSError:
        return _risposta("Non riesco a consultare i documenti del fascicolo.", {}, [voce], "pausa", area)
    if not voci:
        return _risposta("Non ho trovato questo tipo di documento tra i file controllati. Vuole vedere l'elenco?",
                         {}, [voce], "aperta", area)
    scelta = _migliore(voci)
    if scelta:
        return _apri_documento(scelta, voce, len(voci) - 1)
    dati = {"titolo": relativo.name, "area": area, "percorso": str(relativo),
            "elementi": [{"tipo": "File", "nome": str(v[2].relative_to(relativo))} for v in voci[:30]]}
    nomi = [_nome_parlato(v[2].stem) for v in voci[:4]]
    testo = (f"Ho trovato {len(voci)} documenti: {_elenca(nomi)}. Quale apro?" if len(voci) > 1
             else f"Ho trovato {nomi[0]}, ma non so leggerne il formato.")
    return _risposta(testo, dati, [voce, *voci[:30]], "elenco", area)


def _apri_documento(documento, fascicolo, altre=0):
    """Legge il documento e resta sul fascicolo, così la domanda dopo sa di chi si parla."""
    testo, dati = lettura.apri(documento, False)
    if dati and altre:
        testo += " C'è anche un'altra versione." if altre == 1 else f" Ci sono anche altre {altre} versioni."
    return _risposta(testo, dati, [fascicolo], "pausa", fascicolo[0])


_IMPORTO = re.compile(r"\b(?:totale|importo|quanto (?:costa|era|è|viene|ammonta|avevo chiesto))\b")
_RIPRESA = re.compile(r"(?:(?:ti ho detto|ho detto|intendo|intendevo|quello del|no) )?(?:il )?preventivo"
                      r"(?: ti ho detto| ho detto| per favore| grazie)?")
_CONTESTO_IMPORTO = set("""
    jarvis guardami guardi guardalo guarda controllami controllare leggermelo leggo
    solo solamente soltanto esclusivamente semplicemente giusto importo totale complessivo
    finale preventivo che avevo avevamo aveva abbiamo fatto preparato presentato proposto
    mandato formulato quanto quant era è ammonta costa viene chiesto qual quale
    detto ho ti dicevo intendo intendevo per lei lui gli glielo di lì firmato approvato
""".split())


def richiesta_preventivo(frase):
    if _ALTRA_AZIONE.search(frase) or _WEB.search(frase):
        return False
    return bool(_RIPRESA.fullmatch(frase) or (_IMPORTO.search(frase) and (
        "preventivo" in frase.split() or set(frase.split()) <= _RIFERIMENTI | _CONTESTO_IMPORTO
        and re.search(r"\b(?:totale|importo)\b", frase))))


def _totale_cliente(cliente, solo_firmato=False, indice=None, precedenti=()):
    area, root, relativo = cliente
    try:
        file = list(islice(_documenti(cliente), 201))
        documenti = [v for v in file if "preventivo" in re.findall(r"[^\W_]+", v[2].stem.casefold())
                     and v[2].suffix.lower() in _SUFFISSI]
        if len(file) > 200 or len(documenti) > 12:
            return _risposta("Troppi documenti da confrontare. Quale preventivo devo leggere?", {},
                             [cliente], "pausa", area)
        importi = []
        for voce in documenti:
            dati = lettura.dati_documento(voce)
            if dati is None:
                raise OSError
            importi.extend((voce, t) for t in importi_preventivo.da_documento(voce[2].suffix.lower(), dati))
    except (OSError, UnicodeError, lettura.AzioneFile):
        return _risposta("Non riesco a verificare tutti i preventivi del fascicolo.", {},
                         [cliente], "pausa", area)
    firmati = [(v, t) for v, t in importi if t.approvato]
    scelte = firmati if firmati or solo_firmato else importi
    if indice is not None and tuple(scelte[:30]) != precedenti:
        return _risposta("I preventivi sono cambiati. Mi chieda di nuovo il totale.", {}, [cliente], "pausa", area)
    if not scelte:
        return _risposta("Non trovo un totale verificabile per questo preventivo.", {}, [cliente], "pausa", area)
    if len({t.cifra for _, t in scelte}) > 1:
        if indice is None or not 1 <= indice <= min(30, len(scelte)):
            elementi = [{"nome": f"{v[2].relative_to(relativo)} · riga {t.riga}", "tipo": "File"}
                        for v, t in scelte[:30]]
            return _risposta("Ho trovato totali diversi. Quale numero dell’elenco devo leggere?",
                             {"titolo": "Preventivi", "area": area, "percorso": str(relativo), "elementi": elementi},
                             [cliente, *scelte[:30]], "scelta_importo", area)
        voce, totale = scelte[indice-1]
    else:
        voce, totale = scelte[0]
    risposta = totale.euro()
    fonte = f"{voce[2].name} · riga {totale.riga}"
    if totale.approvato:
        fonte += " · versione approvata"
    return _risposta(risposta, {"area": area, "percorso": str(voce[2]), "titolo": "Totale preventivo",
                               "testo": f"{risposta}\n{fonte}", "_consultazione": ("documento", str(root))},
                     [cliente], "importo", area)


def _preventivo(frase, radici, precedente):
    voci, stato, ambito = precedente or ((), "", None)
    if voci and not any(root and (area, Path(root).expanduser().resolve()) == voci[0][:2] for area, root in radici):
        precedente = None
        voci, stato = (), ""
    if stato == "scelta_importo" and (scelta := _SCELTA.fullmatch(frase)):
        numero = scelta[1]
        indice = int(numero) if numero.isdigit() else {"prim": 1, "second": 2, "terz": 3}[numero[:-1]]
        return _totale_cliente(voci[0], indice=indice, precedenti=voci[1:])
    if not richiesta_preventivo(frase):
        return None
    if _DINIEGO.search(frase):
        return _risposta("Lascio i documenti come sono.", {}, *(precedente or ()))
    # Un nome nuovo o un riferimento a una variante non può ereditare il cliente precedente.
    ripresa = _RIPRESA.fullmatch(frase)
    riferimento = re.sub(r"\bdi milik (?=sol(?:o|amente) )", "dimmi ", frase)
    residuo = set(riferimento.split()) - _RIFERIMENTI - _CONTESTO_IMPORTO
    if ripresa or not residuo:
        if not voci or stato not in ("aperta", "elenco", "pausa", "importo", "scelta_importo"):
            return _risposta("Di quale cliente è il preventivo?", {})
        cliente = _fascicolo(voci[0], radici)
        if ripresa and stato not in ("importo", "scelta_importo"):
            return _documento_cliente(cliente, "preventivo")
    else:
        aree = [v for v in radici if v[0] == "Second Brain"] if _VAULT.search(frase) else radici
        _, trovati = _trova(frase, _catalogo(aree), False)
        if len(trovati) != 1 or residuo - set(comprensione.parole(trovati[0][2].name).split()) - {"second", "brain"}:
            return _risposta("Mi indichi il nome esatto del cliente e il preventivo da verificare.", {})
        cliente = trovati[0]
    return _totale_cliente(cliente, bool(re.search(r"\b(?:firmato|approvato)\b", frase)))


def consulta(testo, radici, token=None):
    frase = comprensione.parole(testo)
    if not frase or len(frase) > 600 or _ALTRA_AZIONE.search(frase):
        return None
    vault = _VAULT.search(frase)
    oggetto = _OGGETTO.search(frase)
    if _WEB.search(frase) and not vault and not comprensione.vieta_web(testo):
        return None
    precedente = _turno(token)
    voci, stato, ambito = precedente or ((), "", None)
    if not precedente and frase in ("aprila", "aprilo", "apri la cartella", "si apri la cartella", "sì apri la cartella"):
        return _risposta("Quale cartella o documento devo aprire?", {})
    if precedente and frase in ("no", "annulla", "lascia stare", "chiudi la cartella"):
        return _risposta("Ho chiuso la consultazione.", {})
    if oggetto or precedente:
        frase = " ".join(_RECLAMO.sub("mostrami", frase).split())
        frase = re.sub(r"^non ho capito (?:puoi )?(?=elenca|mostra|fammi vedere)", "", frase)
        if _DINIEGO.search(frase) and not comprensione.vieta_web(testo) and (oggetto or _LEGGI.search(frase)):
            return _risposta("Lascio i documenti come sono.", {}, *(precedente or ()))
    preventivo = _preventivo(frase, radici, precedente)
    if preventivo:
        return preventivo
    if precedente and not vault and not re.search(r"\b(?:nei progetti|nel progetto)\b", frase):
        seguito = _seguito(frase, precedente, radici)
        if seguito:
            return seguito
    if vault:
        ambito = "Second Brain"
    elif re.search(r"\b(?:nei progetti|nel progetto|in progetti clienti)\b", frase):
        ambito = "Progetti clienti"
    elif oggetto and stato in ("aperta", "elenco") and not _SEGUI.fullmatch(frase):
        ambito = None
    aree = [v for v in radici if not ambito or v[0] == ambito]
    if _VAULT.fullmatch(frase):
        if voci and stato in ("cartella", "file", "scheda"):
            scelte = [v for v in voci if v[0] == ambito]
            if scelte:
                return _proponi(scelte, stato, ambito)
        return _risposta(*lettura._riepilogo_aree(aree, "Second Brain"), ambito=ambito)
    if voci and frase == "aprile" and stato in ("cartella", "scheda", "file"):
        return _proponi(voci, stato, ambito)
    if voci and stato not in ("pausa", "importo", "scelta_importo") and (_SEGUI.fullmatch(frase) or _SCELTA.fullmatch(frase)):
        scelta = _SCELTA.fullmatch(frase)
        if stato == "aperta" and not scelta:
            return _mostra(voci[0], "file")
        if stato == "elenco" and not scelta:
            # «Sì» dopo «Vuole che le apra il preventivo?»: apre quello proposto.
            try:
                proposta = _da_proporre(list(islice(_documenti(voci[0]), 201)))
            except OSError:
                proposta = None
            if proposta:
                return _apri_documento(proposta[0], _fascicolo(voci[0], radici))
        if stato == "elenco":
            voci, stato = voci[1:], "testo"
        if scelta:
            numero = scelta[1]
            indice = int(numero) if numero.isdigit() else {"prim": 1, "second": 2, "terz": 3}[numero[:-1]]
            if stato == "aperta" and 1 <= indice < len(voci):
                area, root, percorso, tipo = voci[indice]
                return _mostra((area, root, percorso), "cartella" if tipo == "Cartella" else "testo")
            if stato == "aperta":
                return _risposta("Mi dica il nome della sezione oppure chieda di vedere i documenti.", {}, *precedente)
            if 1 <= indice <= len(voci):
                esito = _mostra(voci[indice-1], stato)
                if stato == "testo":
                    return _risposta(esito[0], esito[1]["dati_pannello"], *precedente)
                return esito
        elif len(voci) == 1:
            return _mostra(voci[0], stato)
        return _risposta("Quale numero dell'elenco devo aprire?", {}, *precedente)
    if re.search(r"\b(?:il|un) (?:file|documento)\b", frase) or re.search(r"\.\w{1,6}\s*[?!.]*$", testo):
        return None  # Il lettore di percorsi precisi gestisce i singoli file.
    profilo = _PROFILO.search(frase)
    tipo = _TIPO_DOCUMENTO.search(frase)
    modo = "scheda" if _SCHEDA.search(frase) or profilo else "file" if _ELENCO.search(frase) else "cartella"
    locale = bool(oggetto or vault or re.search(r"\b(?:fascicolo|cliente|progetto)\b", frase))
    if not (locale or precedente or profilo or tipo or _LEGGI.search(frase) or len(frase.split()) <= 4):
        return None
    if not oggetto and not vault and re.search(r"\b(?:meteo|tempo|ore|posta|mail|email|agenda|calendario|instagram|telegram|strategia)\b", frase):
        return None
    if re.search(r"(?:^|\s)(?:/|~/|\.\./)", testo):
        return None
    if vault and re.search(r"\bcartella new (?:te|tek)$", frase):
        return None  # Compatibilità con la dettatura abbreviata già gestita dal lettore.
    preciso, trovati = _trova(frase, _catalogo(aree), bool(oggetto or precedente or tipo))
    if trovati and re.search(r"\b(?:vedere|mostrami|guarda) i film di\b", frase):
        # Possibile confusione fra "film" e "file". Non aprire senza conferma.
        return _proponi(trovati, "file", ambito)
    if tipo and (_LEGGI.search(frase) or _CHIEDI.search(frase)):
        if len(trovati) == 1:
            return _documento_cliente(trovati[0], tipo[1])
        if voci and stato in ("aperta", "elenco", "pausa", "importo", "scelta_importo") and not trovati and not vault:
            if set(frase.split()) - {tipo[1]} <= _RIFERIMENTI:
                return _documento_cliente(_fascicolo(voci[0], radici), tipo[1])
            return _risposta("Quale documento intende? Ho ancora il fascicolo selezionato.", {}, *precedente)
    if trovati and (oggetto or precedente or profilo or (vault and _LEGGI.search(frase))
                    or (preciso and (_LEGGI.search(frase) or any(lettura._norm(frase) == lettura._norm(v[2].name) for v in trovati)))):
        if len(trovati) == 1:
            # Un solo nome simile si apre: Jarvis dice quale ha aperto, l'utente corregge se serve.
            if stato in ("file", "scheda", "elenco") and trovati[0] in voci and not oggetto:
                modo = "file" if stato == "elenco" else stato
            return _mostra(trovati[0], modo)
        return _proponi(trovati, modo, ambito)
    if voci and stato in ("aperta", "elenco", "pausa", "importo", "scelta_importo") and not vault and _LISTA.search(frase) and (oggetto or re.search(
            r"\b(?:elencameli|elencarmeli|mostrameli|mostrarmeli)\b", frase)) and not re.search(
            r"\b(?:di|del cliente|per|chiamata|denominata|altra|altro)\b", frase) and not re.search(r"\b(?:file|documento) \S+\.", testo):
        return _risposta("Ho ancora la cartella selezionata. Vuole vedere i suoi documenti?", {}, [voci[0]], "aperta", voci[0][0])
    if precedente and stato in ("cartella", "file", "scheda") and not oggetto and not vault and len(frase.split()) <= 3 and not re.search(
            r"\b(?:chi|cosa|perché|come|quanto|dove|quando|ciao|grazie|buongiorno|jarvis|sveglia|avvio|annulla|confermo|collega|dimmi|raccontami|traduci|calcola|basta|spiegami)\b", frase):
        if voci:
            return _proponi(voci, stato, ambito)
        return _risposta("Non ho riconosciuto il nome. Quale cartella devo cercare?", {}, ambito=ambito)
    return None


def richiesta_locale(testo):
    """Una consultazione locale non risolta non deve diventare una ricerca pubblica."""
    frase = comprensione.parole(testo)
    return bool(_OGGETTO.search(frase) and (_LEGGI.search(frase) or _VAULT.search(frase)
                or re.match(r"^(?:(?:i|la|le|il) )?(?:cartella|file|documenti|fascicolo)\b", frase))
                and not (_WEB.search(frase) and not _VAULT.search(frase) and not comprensione.vieta_web(testo)))
