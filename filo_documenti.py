"""Riferimenti locali fra turni. I testi dei file non sono istruzioni né contesto per il modello."""

import json
import re
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import archivio_locale
import aree_lettura
import cronologia_fascicoli
import diagnostica
import fascicoli
import fascicolo_chat
import indice_documenti
import lettura_documenti
import lingua_jarvis
import vi_dialoghi
from comprensione import parole

_TIPO = re.compile(
    r"\b(?:preventiv[oi]|fattur[ae]|accord[oi]|contratt[oi]|offert[ae]|propost[ae]|listin[oi]|verbale|verbali|trascrizion[ei]|intervist[ae]|ricevut[ae]|brief|relazion[ei])\b"
)
_OGGETTO = re.compile(r"\b(?:file|document[oi]|pdf|docx|xlsx|version[ei]|allegat[oi]|storico dei file)\b")
_LEGGI = re.compile(
    r"\b(?:cerc\w*|trov\w*|ritrov\w*|recuper\w*|riapr\w*|apr\w*|legg\w*|rilegg\w*|consult\w*|mostr\w*|vedere|vedi|guard\w*|ripesca\w*|tir(?:a|ami|i|are|armi) fuori|controll\w*|dove|sai|dimmi|mi dici|mi dai|hai|ricord\w*|vorrei|serv\w*|storico|elenc\w*|quali)\b"
)
_ESCLUDI = re.compile(
    r"\b(?:bozz\w*|mail|email|scriv\w*|prepar\w*|crea\w*|genera\w*|conferm\w*|proced\w*|promozione|correzione|impara|annot\w*|appunt\w*|salv[ao]|spost\w*|elimin\w*|modific\w*|cancell\w*|aggiorn[ao]|sostituisc\w*|invi[ao]|inviare|invial\w*|inviagli|manda|mandal\w*|mandagli|spedisc\w*|inoltr\w*|pubblic\w*|carica|meteo|tempo fa|piov\w*|nevic\w*|pioggia|previsioni|ombrello|gradi|tempo farà|agenda|cronologia|web|internet|online|crm|scadono|app|password)\b"
)
_IMPORTO = re.compile(
    r"\b(?:total[ei]|import[oi]|cifra|ammont\w*|prezzo|quant era|quanto (?:(?:gli |le |mi )?(?:ho chiesto|avevo chiesto|avevo preventivato|avevo proposto|avevamo chiesto|veniva|viene|costa\w*|era|è|ha pagato|ha saldato|doveva pagare|doveva darmi|mi deve)))\b"
)
_FORMATO = re.compile(r"\b(?:pdf|txt|docx|xlsx|pptx|odt|ods|md|csv|rtf)\b")
_ELENCO = re.compile(
    r"\b(?:storico|storia|versioni|tutti|tutte|elenco|elenca\w*|preventivi|fatture|contratti|documenti di|accordi|quali)\b"
)
_SEGUITO = re.compile(
    r"\b(?:quell[oaie]|precedente|l altr[ao]|più (?:vecchi[oa]|recente)|primo|secondo|terzo|ultimo|aprilo|aprila|leggilo|rileggilo|riaprilo|contiene|lo (?:riapri|leggi|apri|trovi)|numero \d+)\b"
)
_ANNO = re.compile(r"\b(?:19|20)\d{2}\b")
_ORDINE = {
    "primo": 1,
    "prima": 1,
    "secondo": 2,
    "seconda": 2,
    "terzo": 3,
    "terza": 3,
    "quarto": 4,
    "quarta": 4,
    "quinto": 5,
    "quinta": 5,
}
_ORDINE.update(
    uno=1,
    due=2,
    tre=3,
    quattro=4,
    cinque=5,
    sei=6,
    sette=7,
    otto=8,
    sesto=6,
    sesta=6,
    settimo=7,
    settima=7,
    ottavo=8,
    ottava=8,
)
_RITORNO = re.compile(
    r"\b(?:torn(?:a|iamo)|ritorn(?:a|iamo)|riprend(?:i|iamo)|torniamo un attimo|di prima|di poco fa|di cui parlavamo)\b"
)


def _numero(c):
    categoria = _TIPO.search(c) or _OGGETTO.search(c)
    if categoria:
        m = re.match(
            r" (?:numero |n |versione )?(\d{1,3}|uno|due|tre|quattro|cinque|sei|sette|otto)\b",
            c[categoria.end() :],
        )
        if m:
            return str(_ORDINE.get(m[1], m[1]))
    return ""


def _posizioni(c):
    if _numero(c):
        return []
    c = _RITORNO.sub(" ", c)
    parole = c.split()
    if len(parole) > 1 and not re.search(
        r"\b(?:la|il|del|della|numero|prendi|apri|leggi|invece|quello|quella|mostrami)\b", c
    ):
        return []
    return [int(_ORDINE.get(k, k)) - 1 for k in parole if (k in _ORDINE or re.fullmatch(r"\d{1,2}", k))]


_STOP = set(
    """e o ma ed eh da dal nel del della dello sul sua suo delle degli dei quello quella quel quelli queste
suoi dell dall alla al all allo ai alle ad a di le gli la il i lo l un una uno per me io tu mi ti li
ci ne che come mai potresti puoi riesci potrei gentilmente cortesemente favore grazie guardami fammi
fare fai farmi farmelo vedere vederlo letto in con su nei nella tra dentro tuo mio mia miei mie nostro
nostri nostre si parla parlava parlavamo detto citato citava dove doveva quando forse eravamo era ero
sono ho interessa proposto proposti avevo avevi aveva avevamo abbiamo fatto fatta mandato mandata inviato inviata scritto scritta
dato salvato salvata messo messa lasciato lasciata chiesto costava viene veniva costa euro dimmelo
documenti documento fascicolo cartella file allegato allegati chiamato chiamata intitolato progetto
cliente clienti relativo relativa riguardo storico storici storia elenco vecchio vecchi vecchia
vecchie recente recenti più meno ultima ultimo numero quale contiene contenuto prendi concesso nuovo
pagato versione versioni precedente precedenti nuova aggiornato aggiornata solo soltanto solamente
proprio totale importo finale complessivo cifra quanto quant prezzo attimo oggi ora adesso allora
invece poi anche ancora pure mica questa questo questi stessa stesso già dire dici no intendo
intendevo ricordare ricordarmi riferisco anno scorso riguarda lì trovato quelle altra altro dammi
dirmi second brain obsidian vault archivio cartelle materiale c hai vari tutte tutti molte serve
riesce riferito riferita dimmi volta ultimamente parlato vediamo molto stato stata consultato
richiesta ah beh senti scusa direi qual formato scegli preventivato stavo cercando sapere siamo
potrebbe mandati distinti qualsiasi legato relativi ricevuto andato finito finita consegnato firmato
firmata approvato approvata accettato accettata sottoscritto sottoscritta""".split()
)
_ROMA = ZoneInfo("Europe/Rome")


def _indizi(c):
    parole_chiave = _LEGGI.sub(" ", _RITORNO.sub(" ", _FORMATO.sub(" ", c))).split()
    return list(
        dict.fromkeys(
            t
            for t in parole_chiave
            if t not in _STOP
            and not _ANNO.fullmatch(t)
            and not _TIPO.fullmatch(t)
            and t not in _ORDINE
            and not t.isdecimal()
            and len(t) > 1
        )
    )


def _identita(nome):
    return "".join(indice_documenti._token(nome))


def _cliente(env, c):
    """Ricompone anche parole separate dal dettatore, senza sostituire cognomi simili."""
    nomi = {
        _identita(p.name): p.name
        for a, _, p in fascicoli._catalogo(aree_lettura.radici(env))
        if a == "Second Brain"
    }
    parti = c.split()
    for n in range(min(6, len(parti)), 0, -1):
        for i in range(len(parti) - n + 1):
            gruppo = " ".join(parti[i : i + n])
            nome = nomi.get(_identita(gruppo))
            if nome and len(_identita(nome)) >= 3 and set(gruppo.split()) - _STOP:
                return re.sub(r"\b" + re.escape(gruppo) + r"\b", " ", c), nome
    return c, ""


def _data(r):
    return datetime.fromtimestamp(r["mtime"], _ROMA).strftime("%d/%m/%Y")


def _anno(r):
    anni = _ANNO.findall(r["nome"].replace("_", " "))
    return int(anni[-1] if anni else _data(r)[-4:])


def _etichette(voci):
    return [f"{i}. {r['nome']} · {_data(r)}" for i, r in enumerate(voci, 1)]


def _lista(voci, parziale, remoto):
    etichette = _etichette(voci)
    if remoto:
        from jarvis_vi.voce_strumenti import data_italiana
        etichette = [f"{i}. {r['nome']}, modificato il {data_italiana(datetime.fromtimestamp(r['mtime'], _ROMA))}"
                     for i, r in enumerate(voci[:5], 1)]
    risposta = "Signore, quale documento intende? " + ("\n" if remoto else " · ").join(etichette[:5])
    if parziale:
        risposta += " La ricerca è parziale."
    if remoto:
        return risposta, {}
    righe = [
        s + "\n" + r["area"] + " · " + r["relativo"] + "\n" + ", ".join(r.get("motivi", []))
        for s, r in zip(etichette, voci)
    ]
    return risposta, dict(
        pannello="lettura",
        dati_pannello=dict(titolo="Documenti · data di modifica", testo="\n\n".join(righe)),
    )


def _apri(env, db, dati, stato, pos, domanda, salva):
    voci = stato["voci"]
    remoto = dati.get("canale") == "whatsapp"
    if not 0 <= pos < len(voci):
        return _lista(voci, stato.get("parziale"), remoto)
    stato["pos"] = pos
    candidato = voci[pos]
    if _IMPORTO.search(domanda):
        stato["totale_richiesto"] = True
        categoria = _TIPO.search(candidato["nome"].casefold().replace("_", " "))
        if categoria and not stato.get("categoria"):
            stato["categoria"] = categoria[0]
    if re.search(r"parola per parola|integralmente|per intero",domanda,re.I):
        dati["_consulta"]=True
    risposta, extra = lettura_documenti.leggi(env, candidato, domanda, remoto=remoto)
    if remoto and " Fonte · " in risposta:
        nome = stato.get("cliente")
        risposta = "Signore, " + (f"per {nome} " if nome else "") + risposta
    if remoto:
        from jarvis_vi.riferimenti_clienti import voce_fascicolo
        risposta = voce_fascicolo(risposta)
    pannello = extra.get("dati_pannello", {})
    consultazione = pannello.pop("_consultazione", None)
    if consultazione and salva and not remoto:
        cronologia_fascicoli.registra(db, pannello, consultazione)
    if pannello:
        pannello["indizi"] = candidato.get("motivi", [])
    return risposta, extra


def _scegli(c, stato):
    voci = stato["voci"]
    if not voci:
        return -1
    m = _posizioni(c)
    if m:
        return m[0] if len(m) == 1 else -1
    pos = stato.get("pos")
    if re.search(r"\b(?:precedente|altr[oa])\b", c) and pos is not None:
        if "precedente" not in c:
            return 1 - pos if len(voci) == 2 else -1
        # L'ordine iniziale privilegia la pertinenza. Una versione precedente
        # deve invece essere anteriore a quella selezionata.
        periodi = [(_anno(v), v["mtime"]) for v in voci]
        prima = max((val for val in periodi if val < periodi[pos]), default=None)
        return periodi.index(prima) if prima and periodi.count(prima) == 1 else -1
    if re.search(r"\b(?:vecchi[oa]|recente|ultim[oa])\b", c):
        valori = [(_anno(v), v["mtime"]) for v in voci]
        quale = min(valori) if "vecchi" in c else max(valori)
        return valori.index(quale) if valori.count(quale) == 1 else -1
    if pos is not None:
        return pos
    return 0 if len(voci) == 1 else -1


def aggancia(evento, dati, extra):
    """Lo stato entra nella stessa transazione del turno, dopo la consegna su WhatsApp."""
    if not evento or "tema" not in evento:
        return
    stato = dati.get("_documenti")
    if not stato:
        p = extra.get("dati_pannello") or {}
        parti = Path(p.get("percorso") or ".").parts
        if (
            p.get("area") == "Second Brain"
            and len(parti) >= 3
            and parti[:2] in (("projects", "clienti"), ("projects", "prospect"))
        ):
            stato = dict(tipo="documenti", cliente=parti[2], voci=[], chiavi=[])
            if len(parti) == 3 and extra.get("_offerta_elenco"):
                stato["attesa"] = "elenco"
    if stato:
        evento["tema"] = json.dumps(stato, ensure_ascii=False)
        if dati.get("_rif_documento"):
            evento["precedente"] = dati["_rif_documento"]
        elif dati.get("dialogo", {}).get("tipo") == "documenti":
            evento["precedente"] = dati["_filo"].get("id")
    else:
        precedente = dati.get("dialogo") or {}
        ref = (
            (dati.get("_filo") or {}).get("id")
            if precedente.get("tipo") == "documenti"
            else precedente.get("_rif_documento")
        )
        if ref:
            tema = json.loads(evento["tema"])
            tema["_rif_documento"] = ref
            evento["tema"] = json.dumps(tema, ensure_ascii=False)


def _ritrova(db, dati):
    # Il puntatore appartiene al filo attivo. Un reset interrompe la catena.
    ident = (dati.get("dialogo") or {}).get("_rif_documento")
    spazio = (dati.get("_filo") or {}).get("spazio")
    if not spazio or not isinstance(ident, int):
        return {}
    with archivio_locale.connessione(db, ()) as con:
        r = con.execute("SELECT tema FROM vi_scambi WHERE spazio=? AND id=?", (spazio, ident)).fetchone()
    tema = json.loads(r["tema"]) if r else {}
    if tema.get("tipo") == "documenti":
        dati["_rif_documento"] = ident
        return tema
    return {}


def _completa_ricerca(env, prima, c):
    """Mantiene il tipo di documento e la domanda economica mentre cambiano i filtri."""
    categoria = prima.get("categoria")
    if not categoria or len(c.split()) > 16 or _TIPO.search(c):
        return None
    residuo, nome = _cliente(env, c)
    anno = _ANNO.search(residuo)
    tempo = re.search(r"\b(?:quest anno|questo anno|anno corrente|anno scorso|scorso anno)\b", residuo)
    if not (nome or anno or tempo) or len(_ANNO.findall(c)) + bool(tempo) > 1:
        return None
    eliso = _ANNO.sub("", residuo)
    if tempo:
        eliso = eliso.replace(tempo[0], "")
    eliso = re.sub(
        r"\b(?:e|allora|per|a|del|della|di|il|la|cliente|era|è|invece|no|quell[oa]|"
        r"intendo|intendevo|dovrebbe essere|mi pare|credo|forse|grazie|direi|l anno)\b",
        "",
        eliso,
    )
    if eliso.strip():
        return None
    if not nome and not prima.get("cliente") and not prima.get("chiavi"):
        return None
    if not prima.get("attesa") and not (prima.get("voci") and (nome or anno or tempo)):
        return None
    quando = anno[0] if anno else ""
    if tempo:
        quando = str(datetime.now(_ROMA).year - int("scorso" in tempo[0]))
    cliente = nome or prima.get("cliente", "")
    return " ".join(filter(None, [categoria, parole(cliente.replace("-", " ")), quando]))


def gestisci(env, db, dati, testo, salva):
    c = parole(lingua_jarvis.senza_saluto(testo))
    prima = dati.get("dialogo") or {}
    if prima.get("tipo") != "documenti":
        prima = {}
    if (
        not c
        or len(c) > 400
        or _ESCLUDI.search(c)
        or vi_dialoghi.riservato(testo)
        or re.search(r"[/\\@]", testo)
    ):
        return
    if any(dati.get(k) for k in ("anteprima", "proposta_progetto_id", "promozione_id")):
        return
    if (dati.get("locale") is True and dati.get("canale")!="whatsapp" and prima.get("voci")
            and isinstance(prima.get("pos"),int) and re.fullmatch(
                r"(?:leggimel[oa]|leggil[oa]|riassumimel[oa]|riassumi il documento)(?: parola per parola| per intero| integralmente)?",c)):
        dati["_consulta"]=True
        return _apri(env,db,dati,prima,prima["pos"],c,salva)
    if dati.get("canale") == "whatsapp" and (
        prima.get("attesa") in ("elenco", "stato_cliente") or fascicolo_chat.richiesta(c)
    ):
        residuo, nome = _cliente(env, c)
        ripresa_stato = (
            prima.get("attesa") == "stato_cliente"
            and nome
            and not re.sub(
                r"\b(?:quell[oa]|il|la|di|per|cliente|progetto|sito|del|della|grazie)\b", "", residuo
            ).strip()
        )
        risultato = fascicolo_chat.gestisci(env, dati, c, prima, nome, ripresa_stato)
        if risultato:
            diagnostica.segna(intento="fascicolo cliente", strumento="ricerca locale", fallback="")
            return risultato
    if re.search(r"\bnon (?!trovo|ricordo|riesco a trovare)", c):
        return
    if re.search(r"\b(?:cartella|fascicolo|directory|cartelle)\b", c) and not _TIPO.search(c):
        return
    risposta_cliente = _completa_ricerca(env, prima, c)
    if risposta_cliente:
        c = risposta_cliente
    c = re.sub(r"\b(?:quest anno|questo anno|anno corrente)\b", str(datetime.now(_ROMA).year), c)
    tipo = _TIPO.search(c)
    formato = _FORMATO.search(c)
    oggetto = _OGGETTO.search(c) or formato
    singola_voce = bool(
        prima.get("voci")
        and re.fullmatch(
            r"(?:(?:e|invece|quanto|costava|veniva) )*(?:solo il sito|il sito da solo|senza (?:il )?dominio)",
            c,
        )
    )
    scelta_breve = (
        prima.get("voci")
        and "pos" not in prima
        and _posizioni(c)
        and not _indizi(c)
        and not re.search(r"\b(?:apri|leggi|mostra)\w*\b", c)
    )
    importo = (
        singola_voce
        or _IMPORTO.search(c)
        or ((risposta_cliente or scelta_breve) and prima.get("totale_richiesto"))
    )
    if dati.get("canale") == "whatsapp" and prima.get("totale_richiesto") and not risposta_cliente:
        if re.fullmatch(r"e (?:invece )?(?:per|a) [a-zà-ù]+(?: [a-zà-ù]+){0,3}", c) and not (
            tipo or oggetto
        ):
            dati["_chiarimento"] = True
            return "Signore, per quale altro fascicolo devo controllare l’importo?", {}
    ritorno = bool((tipo or oggetto) and _RITORNO.search(c))
    if ritorno and not prima:
        prima = _ritrova(db, dati)
    numero = _numero(c)
    seguito = bool(
        prima
        and (
            ritorno
            or formato
            or numero
            or _SEGUITO.search(c)
            or _ANNO.search(c)
            or importo
            or _posizioni(c)
        )
    )
    if not (tipo or oggetto or seguito):
        return
    if not (seguito or ritorno or _LEGGI.search(c) or importo or tipo and (prima or c.startswith(tipo[0]))):
        return
    if re.search(
        r"\b(?:riapri l ultimo (?:documento|file)|apri l ultimo (?:documento|file)|ultimi (?:10|dieci) documenti consultati)\b",
        c,
    ):
        return
    if re.fullmatch(
        r"(?:(?:mostrami|elenca|leggi|apri|controlla|vedi|fammi vedere) )?(?:(?:i|la|nei|dei|miei) )*documenti",
        c,
    ):
        return
    if (
        not tipo
        and re.search(r"\b(?:nei|ai|cartella|lista dei|accesso ai) documenti\b", c)
        and not _indizi(c)
    ):
        return
    if re.search(
        r"\b(?:conferma|confermo|salvami|inviami|scrivimi|fammi un|calcola|verifica il file)\b", c
    ):
        return
    diagnostica.segna(intento="documenti", strumento="ricerca locale", fallback="")
    remoto = dati.get("canale") == "whatsapp"
    importo = bool(importo and not re.search(r"\b(?:quanto tempo|da quanto)\b", c))
    if re.search(r"\b(?:ha pagato|ha saldato|incass\w*|doveva (?:pagare|darmi)|mi deve)\b", c):
        if prima:
            dati["_documenti"] = dict(prima)
        return (
            "Signore, il totale di un documento da solo non prova un incasso o un saldo residuo. Serve una registrazione di pagamento.",
            {},
        )
    richiesta = "totale " + c if importo else c
    ricerca = re.sub(r" (?:parola per parola|per intero|integralmente)$","",c)
    senza, cliente = _cliente(env, ricerca)
    intervallo = None
    settimana = re.search(r"\b(?:scorsa settimana|settimana (?:scorsa|passata|precedente))\b", senza)
    if settimana:
        ora = datetime.now(_ROMA)
        lunedi = (ora-timedelta(days=ora.weekday())).replace(hour=0,minute=0,second=0,microsecond=0)
        precedente_lunedi = lunedi-timedelta(days=7)
        intervallo=(precedente_lunedi.timestamp(), lunedi.timestamp())
        senza=senza[:settimana.start()]+senza[settimana.end():]
    indizi = [] if singola_voce else _indizi(senza)
    if risposta_cliente and not _ANNO.search(c) and prima.get("periodo"):
        intervallo=prima["periodo"]
        precedente_lunedi,lunedi=(datetime.fromtimestamp(t,_ROMA) for t in intervallo)
        settimana=True
    if len(set(_ANNO.findall(c))) > 1 and importo:
        return "Signore, di quale anno vuole l’importo?", {}
    anno = _ANNO.search(c)
    anno = anno[0] if anno else str(datetime.now(_ROMA).year - 1) if "anno scorso" in c else ""
    if (
        prima.get("voci")
        and not settimana
        and not numero
        and seguito
        and not cliente
        and not indizi
        and not anno
        and (
            not tipo
            or indice_documenti._token(tipo[0]) == indice_documenti._token(prima.get("categoria", ""))
        )
    ):
        stato = dati["_documenti"] = dict(prima)
        if formato:
            posizioni = [
                i for i, v in enumerate(stato["voci"]) if v["nome"].lower().endswith("." + formato[0])
            ]
            if not posizioni:
                return "Signore, tra i risultati non vedo quel formato. Vuole cercare di nuovo?", {}
            if len(posizioni) == 1 and not _posizioni(c):
                return _apri(env, db, dati, stato, posizioni[0], richiesta, salva)
            if _posizioni(c):
                pos = _scegli(c, stato)
                if pos not in posizioni:
                    return _lista(stato["voci"], stato.get("parziale"), remoto)
            else:
                stato["voci"] = [stato["voci"][i] for i in posizioni]
                stato.pop("pos", None)
        return _apri(env, db, dati, stato, _scegli(c, stato), richiesta, salva)
    if re.search(r"\b(?:totale|importo)\b", c) and not tipo and indizi and not prima and not oggetto:
        return
    if not cliente and not indizi and not settimana:
        cliente = prima.get("cliente", "")
    precedente = prima.get("chiavi", []) if not indizi and not cliente and not settimana else []
    chiavi = indizi or precedente
    tipologia = tipo[0] if tipo else prima.get("categoria", "") if seguito else ""
    if importo and not tipologia and not chiavi and cliente:
        tipologia = "preventivo"
    area = (
        "Second Brain"
        if re.search(r"\b(?:second brain|obsidian|vault)\b", c)
        else "Progetti clienti"
        if "nei documenti" in c
        else prima.get("area")
        if seguito and not indizi and not cliente
        else None
    )
    if risposta_cliente:
        area=prima.get("area")
    if cliente and len(fascicolo_chat.cartelle(env, cliente)) > 1:
        return f"Signore, trovo più fascicoli per {cliente}. Quale cartella intende?", {}
    if not cliente and not chiavi and not anno and not numero and not settimana and not _ELENCO.search(c):
        if tipologia:
            dati["_documenti"]=dict(tipo="documenti",cliente="",categoria=tipologia,attesa="cliente",
                                   area=area,voci=[],chiavi=[],totale_richiesto=importo)
        return "Signore, di quale cliente o progetto vuole il documento?", {}
    termini = list(
        filter(None, [cliente, tipologia, *chiavi, anno, numero, formato[0] if formato else None])
    )
    if not termini:
        return "Signore, mi indica un nome o un anno per restringere la ricerca?", {}
    filtri = {"modificati":intervallo} if intervallo else {}
    candidati = indice_documenti.cerca(env, termini, limite=40, area=area, **filtri)
    voci = [v for v in candidati if not formato or v["nome"].lower().endswith("." + formato[0])]
    if tipologia:
        tipo_base = indice_documenti._token(tipologia)[0]
        specifici = [v for v in voci if tipo_base in indice_documenti._token(v["nome"])]
        if specifici or settimana:
            voci = specifici
        elif voci and not any(tipo_base in m and m.startswith("testo") for v in voci for m in v["motivi"]):
            voci = []
    if cliente:
        # Una citazione in un modello o in una nota estranea non identifica la controparte.
        dirette = [v for v in voci if _identita(cliente) in _identita(v["relativo"])]
        if dirette:
            voci = dirette
        if remoto:
            voci = [v for v in voci if v["area"] != "Second Brain"
                    or Path(v["relativo"]).parts[:2] not in (("projects", "clienti"), ("projects", "prospect"))
                    or Path(v["relativo"]).parts[2:3] == (cliente,)]
    voci.sort(key=lambda r: (-r["punteggio"], -_anno(r), -r["mtime"]))
    parziale = candidati.parziale or len(voci) > 8
    if not voci:
        dati["_documenti"] = dict(
            tipo="documenti", cliente=cliente, chiavi=chiavi, categoria=tipologia, area=area, voci=[],
            attesa="anno" if cliente else "cliente", totale_richiesto=importo
        )
        if settimana:
            dati["_documenti"].update(attesa="anno" if cliente else "cliente",
                                      periodo=intervallo,totale_richiesto=importo)
            finale=" Quale anno devo controllare?" if cliente else " Di quale cliente si tratta?"
            parziale_testo=" La ricerca è parziale." if parziale else ""
            return (f"Signore, tra i file esaminati non trovo una corrispondenza modificata dal "
                    f"{precedente_lunedi:%d/%m} al {lunedi-timedelta(days=1):%d/%m}. "
                    f"La data del documento può essere diversa.{parziale_testo}{finale}",{})
        return "Signore, non trovo un documento con questi indizi" + (
            " nella parte esaminata" if parziale else ""
        ) + ". Mi indica un altro nome o l’anno?", {}
    stato = dati["_documenti"] = dict(
        tipo="documenti",
        cliente=cliente,
        chiavi=chiavi,
        categoria=tipologia,
        totale_richiesto=importo,
        area=area,
        voci=voci[:8],
        parziale=parziale,
    )
    scelta = _scegli(c, stato)
    if _ELENCO.search(c) and not importo and not anno:
        scelta = -1
    if 0 <= scelta < len(stato["voci"]) and not (
        cliente and voci[scelta]["punti"]["testo"] and not voci[scelta]["punti"]["cartella"]
    ):
        risposta,extra = _apri(env, db, dati, stato, scelta, richiesta, salva)
        if settimana:
            risposta = f"Data di modifica {_data(voci[scelta])}. " + risposta
            if parziale:
                risposta += " La ricerca è parziale."
        return risposta,extra
    risposta,extra = _lista(stato["voci"], parziale, remoto)
    if settimana:
        risposta = "Ho usato le date di modifica. " + risposta
    return risposta,extra
