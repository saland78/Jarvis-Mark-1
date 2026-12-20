"""Riferimenti ellittici ai fascicoli. Nessun recupero di recapiti e nessun invio."""
import json
import re

import archivio_locale
import fonti_vault
import vi_dialoghi

_RISPONDI = re.compile(r"(?:(?:ora|allora|ok|puoi) )?(?:rispondigli|rispondile|rispondi a (?:lui|lei)|scrivigli|scrivile)")
_FILE = re.compile(r"(?:manda(?:gli|le)|invia(?:gli|le)|inoltra(?:gli|le)|spedisci(?:gli|le)) (?:il |la |l )?(?:pdf|documento|file|allegato|preventivo|proposta)(?: aggiornat[oa]| di ieri| dell altro giorno)?")
_RIF = re.compile(r"(?:e )?(?:per |a |con )?(?:lui|lei)")
_DATA = re.compile(r"(?:(?:cerca|controlla|intendo) )?quell[oa] (?:di ieri|dell altro giorno|della settimana scorsa)")
_SCELTA = "scelta_fascicolo"


def voce_fascicolo(testo):
    """Tratta soltanto i marcatori di formato della risposta remota, mai la fonte."""
    if testo.endswith(" Il testo completo resta sul Mac."):
        return testo.removesuffix(" Il testo completo resta sul Mac.") + " Il testo integrale resta privato."
    prima, separatore, fonte = testo.partition(" Fonte · ")
    if separatore:
        return prima + " Fonte " + fonte.replace(" · riga ", ", riga ")
    return testo


def _nome(tema):
    nome = tema.get("cliente")
    if (tema.get("tipo") == "documenti" and isinstance(nome,str) and
            re.fullmatch(r"[\w À-ÿ'’&.-]{2,64}", nome) and not vi_dialoghi.riservato(nome)):
        return nome


def _ramo(db, spazio, ident):
    # Solo i documenti collegati al filo attivo. Un reset, un cambio di profilo
    # o una citazione non permettono di scorrere altre conversazioni.
    visti, elenco = set(), {}
    with archivio_locale.connessione(db, ()) as con:
        for _ in range(12):
            if not isinstance(ident, int) or ident in visti:
                break
            visti.add(ident)
            r = con.execute("SELECT tema, precedente FROM vi_scambi WHERE spazio=? AND id=?",
                            (spazio,ident)).fetchone()
            if not r:
                break
            t = json.loads(r["tema"])
            nome = _nome(t)
            if not nome:
                break
            elenco.setdefault(nome,ident)
            if t.get("cliente_scelto") or len(elenco) == 4:
                break
            ident = r["precedente"]
    return elenco


def _domanda(nome, operazione):
    if operazione == "risposta":
        return f"Che cosa vuole scrivere a {nome}?"
    if operazione in ("pdf","data"):
        prefisso = "Nessun invio. " if operazione == "pdf" else ""
        return prefisso + f"Mi indica il titolo o la data del documento per {nome}?"
    return f"Quale dato del fascicolo di {nome} vuole controllare?"


def gestisci(db, spazio, c, turno):
    """Decide soltanto cosa chiarire. Il normale gestore salva lo stato a esito positivo."""
    if (not spazio or turno.get("direzione_id") or turno.get("_citazione_assente")
            or turno.get("canale") != "whatsapp"):
        return
    tema = turno.get("dialogo") or {}
    filo = turno.get("_filo") or {}
    ident = filo.get("id")
    if not ident or filo.get("spazio") != spazio:
        return
    azione = ("risposta" if _RISPONDI.fullmatch(c) else "pdf" if _FILE.fullmatch(c)
              else "data" if _DATA.fullmatch(c) else "dato" if _RIF.fullmatch(c) else "")
    attesa = tema.get("tipo") == _SCELTA
    if not attesa and (not azione or not _nome(tema)):
        return
    citato = turno.get("_in_risposta_a")
    candidati = _ramo(db, spazio, tema.get("origine") if attesa else ident)
    if not candidati:
        return
    if attesa and not azione:
        # Accettare solo un nome intero e univoco della domanda in sospeso.
        scelta = re.sub(r"^(?:(?:intendo|per|a|di|il cliente) )+", "", c)
        nomi = [n for n in candidati if fonti_vault.norm(n) == scelta]
        if len(nomi) != 1:
            return
        nome = nomi[0]
        with archivio_locale.connessione(db, ()) as con:
            r = con.execute("SELECT tema FROM vi_scambi WHERE spazio=? AND id=?",
                            (spazio,candidati[nome])).fetchone()
        if not r:
            return
        documento = json.loads(r["tema"])
        if _nome(documento) != nome:
            return
        turno["_tema_lavoro"] = dict(documento, cliente_scelto=True)
        turno["_seguito_lavoro"] = True
        return _domanda(nome, tema.get("operazione")), {}
    if not attesa and (citato or len(candidati) == 1):
        turno["_selezione"] = ident
        return _domanda(_nome(tema), azione), {}
    nomi = list(candidati)
    if azione == "pdf" or attesa:
        # Un verbo di invio non deve mai creare uno stato di autorizzazione.
        turno["_selezione"] = ident
    else:
        turno["_tema_lavoro"] = dict(tipo=_SCELTA, origine=ident, operazione=azione)
        turno["_seguito_lavoro"] = True
    elenco = ", ".join(nomi[:-1]) + " o " + nomi[-1]
    return "Si riferisce a " + elenco + "?", {}
