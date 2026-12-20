"""Cronologia privata per profilo, canale e progetto. I testi sono dati, mai comandi."""

import json
import re
import secrets
import time
from datetime import datetime, timedelta

import archivio_locale
import dialogo_whatsapp as wa
import diario_jarvis
import lingua_jarvis
import vi_ripresa
from jarvis_vi import continuita_whatsapp
from comprensione import parole
from memoria_progetti import MemoriaProgetti

_SCHEMA = vi_ripresa._SCHEMA + (
    """CREATE TABLE IF NOT EXISTS vi_scambi (
        id INTEGER PRIMARY KEY AUTOINCREMENT, spazio TEXT NOT NULL, istante REAL NOT NULL,
        domanda TEXT NOT NULL, risposta TEXT NOT NULL, bozza TEXT NOT NULL,
        tema TEXT NOT NULL, precedente INTEGER, scheda TEXT)""",
    """CREATE TABLE IF NOT EXISTS vi_riferimenti_wa (
        spazio TEXT NOT NULL, impronta TEXT NOT NULL,
        scambio INTEGER NOT NULL REFERENCES vi_scambi(id) ON DELETE CASCADE,
        PRIMARY KEY (spazio, impronta))""",
    "CREATE INDEX IF NOT EXISTS vi_per_spazio ON vi_scambi(spazio,id DESC)",
    "CREATE INDEX IF NOT EXISTS vi_per_scheda ON vi_scambi(spazio,scheda)",
    """CREATE TABLE IF NOT EXISTS vi_sospesi (
        ordine INTEGER PRIMARY KEY AUTOINCREMENT, spazio TEXT NOT NULL,
        scambio INTEGER NOT NULL REFERENCES vi_scambi(id) ON DELETE CASCADE,
        UNIQUE (spazio, scambio))""",
    "CREATE INDEX IF NOT EXISTS vi_ordine_sospesi ON vi_sospesi(spazio,ordine DESC)",
    """CREATE TABLE IF NOT EXISTS vi_filo (
        spazio TEXT PRIMARY KEY, corrente INTEGER REFERENCES vi_scambi(id))""",
)
_RISERVATO = re.compile(
    r"(?i)sk-[\w-]{10,}|bearer\s|chiave privata|passwort|/Users/|-----BEGIN |"
    r"(?:^|\s)(?:conferm\w*|autorizz\w*) (?:il )?(?:codice|invio|pagamento)"
)
_CONSENSI = re.compile(
    r"^(?:ok|sì|si|sì confermo|va bene|no|annulla|procedi|conferm\w*|esegui|salva la regola|"
    r"autorizz\w*|manda\w*|invi\w*|spedisc\w*|promuovi)(?:$| .*)"
)
_BREVE = {
    "più breve",
    "accorciala",
    "rendila più breve",
    "falla più breve",
    "puoi accorciarla",
    "puoi renderla più breve",
    "rendila più corta",
    "accorcia la bozza",
    "rendi la più breve",
}
_CAMBIO = re.compile(
    r"(?:(?:nella|alla) bozza (?:sostituisci|cambia)|(?:sostituisci|cambia) nella bozza) (.+?) (?:con|in) (.+)",
    re.I,
)
_AGGIUNGI = re.compile(
    r"(?:aggiungi (?:alla bozza|in fondo alla bozza)|(?:nella|alla) bozza aggiungi)[,: ]+(.+)", re.I
)
_INIZIO_BOZZA = r"(?:prepara|scrivi|crea|detta) (?:una |la )?bozza(?: di (?:mail|email))?"
_SEPARATORE = r"(?: con (?:il )?testo[,: ]+|:\s*)"
_DETTATA = re.compile(_INIZIO_BOZZA + _SEPARATORE + r"(.+)", re.I | re.S)
# La fusione fonetica vale solo fra il comando e il corpo, mai dentro il testo.
_DETTATA_VOCE = re.compile(
    r"(?:e[, ]+)?" + _INIZIO_BOZZA + r"(?:[, ]+contesto[,: ]+|" + _SEPARATORE + r")(.+)",
    re.I | re.S,
)


def _nuova_bozza(frase, dettato):
    return (_DETTATA_VOCE if dettato is True else _DETTATA).fullmatch(frase)


def modifica_esplicita(frase, *, dettato=False):
    return bool(_CAMBIO.fullmatch(frase) or _AGGIUNGI.fullmatch(frase) or _nuova_bozza(frase, dettato))


def riservato(testo):
    return bool(diario_jarvis._RISERVATO.search(testo) or _RISERVATO.search(testo))


def apri(db, dati):
    progetto = MemoriaProgetti(db).attivo()
    remoto = dati.get("canale") == "whatsapp"
    spazio = vi_ripresa.impronta(
        "whatsapp" if remoto else "mac",
        dati.get("_profilo_wa", "") if remoto else "",
        progetto["id"] if progetto else None,
    )
    with archivio_locale.connessione(db, _SCHEMA) as con:
        r = None
        token = dati.get("direzione_id")
        citazione = dati.get("_in_risposta_a") if remoto else None
        if citazione:
            r = con.execute(
                """SELECT s.* FROM vi_scambi s JOIN vi_riferimenti_wa w
                   ON w.spazio=s.spazio AND w.scambio=s.id
                   WHERE w.spazio=? AND w.impronta=?""", (spazio, citazione),
            ).fetchone()
            if not r:
                dati["_citazione_assente"] = True
        if not remoto and isinstance(token, str) and token.startswith("bozza-"):
            r = con.execute(
                "SELECT * FROM vi_scambi WHERE spazio=? AND scheda=? ORDER BY id DESC LIMIT 1",
                (spazio, vi_ripresa.impronta(token)),
            ).fetchone()
        if not r and not citazione:
            r = con.execute(
                """SELECT s.* FROM vi_scambi s JOIN vi_filo f ON
                      f.spazio=s.spazio AND f.corrente=s.id WHERE s.spazio=?""",
                (spazio,),
            ).fetchone()
    prima = dict(r) if r else {}
    dati["_filo"] = prima
    if r:
        dati["dialogo"] = tema = json.loads(r["tema"])
        # Compatibilità in lettura con il vecchio invito commerciale. Non riusare i comandi.
        if (not tema.get("tipo") and r["risposta"].startswith(
                "Non ho cercato né contattato nessuno. A quale settore vuole proporre il servizio?")
                and parole(lingua_jarvis.senza_saluto(r["domanda"])) in ("trovami nuovi clienti","cercami nuovi clienti")):
            tema.update(tipo="ricerca_clienti",attesa="settore",settore="",zona="",quanti=5,
                        web=False,automazione=False,pmi=False)
        # Le vecchie cartelle non registravano il tipo di domanda. Migrazione in lettura,
        # limitata alla domanda della vecchia interfaccia e al suo stato strutturato.
        if (remoto and tema.get("tipo") == "documenti" and tema.get("cliente")
                and not (tema.get("voci") or tema.get("attesa") or tema.get("categoria"))
                and r["risposta"].endswith("Vuole vedere i documenti?")):
            tema["attesa"] = "elenco"
    else:
        # Non riutilizzare il contesto volatile di un progetto diverso.
        dati["dialogo"] = vi_ripresa._riduci(dati.get("_legacy")) if remoto else {}
    return spazio


def aggiorna_sospesi(con, spazio, ident, precedente):
    """Stessa transazione del turno consegnato. Nessuna copia di testi o consensi."""
    if ident is None:
        # Chiudere il filo corrente non autorizza a rimuovere i lavori sospesi.
        return
    con.execute("DELETE FROM vi_sospesi WHERE spazio=? AND scambio IN (?,?)",
                (spazio, ident, precedente))
    corrente = con.execute(
        """SELECT s.* FROM vi_filo f JOIN vi_scambi s
           ON s.id=f.corrente AND s.spazio=f.spazio WHERE f.spazio=?""", (spazio,)
    ).fetchone()
    if not corrente or corrente["id"] in (ident, precedente):
        return
    tipo = json.loads(corrente["tema"]).get("tipo")
    if corrente["bozza"] or tipo in ("ricerca_clienti","editoriale","conoscenza","editoria","idee","ricerca","meteo","preventivo", "documenti", "analisi_mercato", "offerta", "tempo_personale", "crescita", "confronto_progetti"):
        con.execute("INSERT OR REPLACE INTO vi_sospesi(spazio,scambio) VALUES(?,?)",
                    (spazio, corrente["id"]))


def sospeso(db, spazio, tipi=(), servizio="", bozza=False):
    """Cerca un solo lavoro compatibile, senza caricare lo storico nel modello."""
    limiti = ["p.spazio=?"]
    parametri = [spazio]
    if tipi:
        limiti.append("json_extract(s.tema, '$.tipo') IN (" + ",".join("?" for _ in tipi) + ")")
        parametri.extend(tipi)
    if servizio:
        limiti.append("json_extract(s.tema, '$.servizio')=?")
        parametri.append(servizio)
    if bozza:
        limiti.append("s.bozza<>''")
    with archivio_locale.connessione(db, _SCHEMA) as con:
        return con.execute(
            """SELECT s.* FROM vi_sospesi p JOIN vi_scambi s
               ON p.spazio=s.spazio AND p.scambio=s.id WHERE """
            + " AND ".join(limiti) + " ORDER BY p.ordine DESC LIMIT 1", parametri
        ).fetchone()


def salva(db, evento):
    if not evento:
        return
    with archivio_locale.connessione(db, _SCHEMA) as con:
        con.execute("BEGIN IMMEDIATE")
        from jarvis_vi.memoria_attiva import RollingSummary
        if not evento.get("_solo_memoria"):
            _registra_turno(con, evento)
        RollingSummary.aggiorna(con, evento)


def _registra_turno(con, evento):
    spazio = evento["spazio"]
    if "_passaggio" in evento:
        con.execute(continuita_whatsapp.SCHEMA)
        continuita_whatsapp.registra(con, spazio, evento["_passaggio"])
        if evento.get("_solo_passaggio"):
            return
    if "pausa" in evento:
        # Una parentesi personale non crea una nuova attività. Si conserva
        # solo il riferimento se nel frattempo non è cambiato il filo.
        con.execute(
            """INSERT OR REPLACE INTO vi_sospesi(spazio,scambio)
               SELECT spazio,corrente FROM vi_filo WHERE spazio=? AND corrente=?""",
            (spazio, evento["pausa"]),
        )
        return
    if "selezione" in evento:
        ident = evento["selezione"]
        if (
            ident is not None
            and not con.execute(
                "SELECT 1 FROM vi_scambi WHERE spazio=? AND id=?", (spazio, ident)
            ).fetchone()
        ):
            return
    else:
        ident = con.execute(
            """INSERT INTO vi_scambi
              (spazio,istante,domanda,risposta,bozza,tema,precedente,scheda)
              VALUES(:spazio,:istante,:domanda,:risposta,:bozza,:tema,:precedente,:scheda)""",
            evento,
        ).lastrowid
    # Anche un messaggio che rimostra una bozza o chiarisce una domanda è citabile.
    # Resta collegato al turno originale, senza duplicare versioni nell'archivio.
    if ident is not None:
        for riferimento in evento.get("riferimenti_wa", ()):
            if isinstance(riferimento, str) and re.fullmatch(r"[a-f0-9]{64}", riferimento):
                con.execute("INSERT OR IGNORE INTO vi_riferimenti_wa VALUES (?,?,?)",
                            (spazio, riferimento, ident))
    if ident is None and evento.get("_azzera_memoria") is True:
        con.execute("DELETE FROM vi_sospesi WHERE spazio=?", (spazio,))
    aggiorna_sospesi(con, spazio, ident, evento.get("precedente"))
    con.execute("INSERT OR REPLACE INTO vi_filo VALUES(?,?)", (spazio, ident))


def evento(spazio, domanda, risposta, extra, dati):
    comando = parole(lingua_jarvis.senza_saluto(domanda))
    # Una preferenza, anche rifiutata o scaduta, non cambia il lavoro selezionato.
    if (continuita_whatsapp.turni.regola(comando, dati.get("direzione_id"), dati.get("proposta_progetto_id"))
            or comando.startswith(("preferisco ", "revoca "))
            or str(extra.get("direzione_id", "")).startswith(("vi-", "stile-", "regola-"))
            or str(extra.get("proposta_progetto_id", "")).startswith("alias-")
            or extra.get("dominio") == "Formazione"):
        return None
    lavoro = _evento_lavoro(spazio, domanda, risposta, extra, dati)
    if spazio and dati.get("canale") == "whatsapp" and dati.get("_profilo_wa"):
        return continuita_whatsapp.collega(lavoro, spazio, comando, extra, bool(lingua_jarvis.cortesia(domanda)))
    return lavoro


def _evento_lavoro(spazio, domanda, risposta, extra, dati):
    # Nessun dizionario di sessione viene serializzato. Solo campi descrittivi espliciti.
    if "_selezione" in dati:
        esito = dict(spazio=spazio, selezione=dati["_selezione"])
        if dati["_selezione"] is None and parole(lingua_jarvis.senza_saluto(domanda)) in continuita_whatsapp.turni.AZZERA:
            esito["_azzera_memoria"] = True
        return esito
    if not spazio:
        return None
    if dati.get("_consulta") or lingua_jarvis.cortesia(domanda):
        attivo = dati.get("_filo") or {}
        if ((dati.get("_parentesi_personale") or lingua_jarvis.cortesia(domanda))
                and not dati.get("_in_risposta_a") and attivo.get("id")
                and (attivo.get("bozza") or (dati.get("dialogo") or {}).get("tipo") in
                     ("offerta", "preventivo", "documenti", "analisi_mercato"))):
            return dict(spazio=spazio, pausa=attivo["id"])
        return None
    c = parole(lingua_jarvis.senza_saluto(domanda))
    if dati.get("_chiarimento"):
        precedente = dati.get("_filo") or {}
        if (dati.get("canale") == "whatsapp" and precedente.get("id")
                and ((dati.get("dialogo") or {}).get("attesa")
                     or (dati.get("dialogo") or {}).get("tipo") in ("idee", "ricerca"))
                and not riservato(domanda) and not riservato(risposta)):
            return dict(spazio=spazio, selezione=precedente["id"])
        return None
    # Solo risposte già risolte dai gestori locali in lettura o in bozza.
    # Il consenso generico non può mai inoltrare un'operazione o confermarne un'altra.
    lavoro = (dati.get("_tema_lavoro") or {}).get("tipo")
    # «Si chiama X» identifica il cliente di una bozza o del menu locale, mai un consenso.
    menu_seo = (lavoro == "preventivo"
                and dati["_tema_lavoro"].get("attesa") == "scelta_pacchetto"
                and not dati.get("_bozza"))
    nome_preventivo = (
        ((lavoro == "offerta" and dati.get("_bozza")) or menu_seo)
        and dati.get("_seguito_lavoro")
        and (dati.get("dialogo") or {}).get("origine_vault")
        and (dati.get("dialogo") or {}).get("attesa") == "cliente"
        and extra.get("fonti_preventivo")
        and c == "si chiama " + parole(dati["_tema_lavoro"].get("cliente", ""))
    )
    risposta_locale = dati.get("canale") == "whatsapp" and (
        (dati.get("_seguito_lettura") and (dati.get("_documenti") or {}).get("tipo") == "documenti")
        or (dati.get("_cambio_cliente") and lavoro == "offerta" and dati.get("_bozza"))
        or (dati.get("_seguito_lavoro") and lavoro == "promemoria_chat")
        or (dati.get("_seguito_lavoro") and lavoro == "preventivo"
            and (dati.get("dialogo") or {}).get("attesa") == "verifica_nome"
            and c in ("no", "no grazie"))
    )
    if not risposta_locale and c in (
        "grazie",
        "ok",
        "okay",
        "va bene",
        "perfetto",
        "capito",
        "d accordo",
        "stato mark", "cosa fa mark", "mark",
        "stato mark vi",
        "stato mark 6",
        "mostrami le correzioni",
        "mostrami la diagnostica dell ultimo comando",
    ) or re.match(r"^(?:lavora sul|inizia il|riprendi(?:amo)? il) progetto\b", c):
        return None
    if (
        riservato(domanda)
        or riservato(risposta)
        or (_CONSENSI.fullmatch(c) and not risposta_locale and not nome_preventivo and not (
            lavoro == "analisi_mercato" and dati.get("_seguito_lavoro") and extra.get("rapporto")
        ) and not (
            c in ("si", "sì") and dati.get("_seguito_lavoro") and lavoro == "proposta_agenda"
        ))
        or extra.get("anteprima_in_attesa")
        or extra.get("promozione_id")
        or extra.get("proposta_progetto_id")
        or extra.get("pannello") in ("file", "promozione", "diagnostica")
        or c.startswith("prepara la promozione")
    ):
        return dict(spazio=spazio, selezione=None)
    tema = extra.get("dialogo") or {}
    if not tema and extra.get("pannello") == "ricerca" and "[FONTE: https://" in risposta:
        q = wa._CERCA.sub("", lingua_jarvis.senza_saluto(domanda)).strip()
        if wa.pubblicabile(q):
            tema = dict(tipo="ricerca", domanda=q)
    ridotto = vi_ripresa._riduci(tema)
    if tema.get("tipo") in ("ricerca", "idee"):
        campo = "domanda" if tema["tipo"] == "ricerca" else "proposta"
        valore = tema.get(campo)
        if isinstance(valore, str) and wa.pubblicabile(valore):
            ridotto = {"tipo": tema["tipo"], campo: valore}
            if tema["tipo"] == "idee":
                richieste = wa._richieste(tema, None)
                if richieste and not any(riservato(v) for v in richieste):
                    ridotto["richieste"] = richieste
    corpo = dati.get("_bozza", "")
    if riservato(corpo):
        return dict(spazio=spazio, selezione=None)
    if corpo and ridotto.get("tipo") != "bozza":
        ridotto = {"tipo": "testo"}
        if (dati.get("_revisione") and tema.get("tipo") == "testo"
                and tema.get("senza_allegato") is True
                and not re.search(r"\b(?:allegat\w*|pdf)\b", corpo, re.I)):
            ridotto["senza_allegato"] = True
    # Solo i gestori interni possono produrre questo stato, filtrato all'ingresso HTTP.
    if dati.get("_tema_lavoro"):
        ridotto = dati["_tema_lavoro"]
    serie = dati.get("_serie") or tema.get("serie")
    if serie and not any(riservato(s) for s in serie):
        ridotto = {"tipo": "serie", "serie": serie}
    if corpo:
        ridotto["origine"] = tema.get("origine", domanda) if dati.get("_revisione") else domanda
    testo = dati.get("_risposta_testuale") or risposta
    if riservato(testo):
        return dict(spazio=spazio, selezione=None)
    token = extra.get("direzione_id")
    prima = dati.get("_filo", {})
    precedente = (
        prima.get("id")
        if (
            dati.get("_revisione") or dati.get("_seguito_lavoro")
            or (
                ridotto.get("tipo")
                and not corpo
                and (
                    wa.seguito_pubblico(c, dati.get("dialogo", {}))
                    or wa.riprendi(domanda, dati.get("dialogo", {})) != domanda
                )
            )
        )
        else None
    )
    revisione = dati.get("_revisione")
    if isinstance(revisione, dict) and corpo:
        precedente = revisione["origine_id"]
    return dict(
        spazio=spazio,
        istante=time.time(),
        domanda=domanda,
        risposta=testo,
        bozza=corpo,
        tema=json.dumps(ridotto, ensure_ascii=False),
        precedente=precedente,
        scheda=vi_ripresa.impronta(token) if token and corpo else None,
    )


def pannello(dati, titolo, breve, testo):
    voce = "Signore, " + breve
    if dati.get("canale") == "whatsapp":
        voce += "\n\n" + testo
        if len(voce) > 3700:
            voce = voce[:3600] + "\n\nEstratto. Il testo completo resta archiviato sul Mac."
    return voce, dict(pannello="lettura", dati_pannello=dict(titolo=titolo, testo=testo))


def etichetta(r):
    data = datetime.fromtimestamp(r["istante"], diario_jarvis.ROMA)
    return f"#{r['id']} · {data:%d/%m/%Y alle %H:%M}"


def cerca(db, spazio, bozze, filtri):
    vincoli = ["spazio=?"]
    param = [spazio]
    if bozze:
        vincoli.append("bozza<>''")
    giorni = re.fullmatch(
        r"(?:di |del |da )?(oggi|ieri|altro ieri|l altro ieri|(?:\d{1,4}|due|tre|sette) giorni fa)", filtri
    )
    numero = re.fullmatch(r"(?:numero |n )?(\d{1,12})", filtri)
    if giorni:
        quantita = giorni[1].split()[0]
        n = {"oggi": 0, "ieri": 1, "altro": 2, "l": 2, "due": 2, "tre": 3, "sette": 7}.get(quantita)
        if n is None:
            n = int(quantita)
        data = datetime.fromtimestamp(time.time(), diario_jarvis.ROMA).date() - timedelta(days=n)
        inizio = datetime.combine(data, datetime.min.time(), diario_jarvis.ROMA)
        vincoli.append("istante>=? AND istante<?")
        param.extend([inizio.timestamp(), (inizio + timedelta(days=1)).timestamp()])
    elif numero:
        vincoli.append("id=?")
        param.append(int(numero[1]))
    elif filtri:
        termine = re.sub(r"^(?:per l |per il |per |su |di |del |dell |sul |sull |relativa a )+", "", filtri)
        if len(termine) < 2:
            return []
        vincoli.append(
            "instr(normalizza(domanda||' '||bozza||' '||risposta||' '||coalesce(json_extract(tema,'$.origine'),'')),?)>0"
        )
        param.append(termine)
    with archivio_locale.connessione(db, _SCHEMA) as con:
        con.create_function("normalizza", 1, parole, deterministic=True)
        return con.execute(
            "SELECT * FROM vi_scambi WHERE " + " AND ".join(vincoli) + " ORDER BY id DESC LIMIT 12", param
        ).fetchall()


def modifica(frase, c, dati, prima):
    bozza = prima.get("bozza")
    nuova = _nuova_bozza(frase, dati.get("dettato"))
    cambio = _CAMBIO.fullmatch(frase)
    appendi = _AGGIUNGI.fullmatch(frase)
    if nuova:
        testo = nuova[1].strip()
    elif cambio or appendi or (bozza and c in _BREVE):
        if not bozza:
            dati["_consulta"] = True
            return "Signore, riprenda prima la bozza desiderata.", {}
        if cambio:
            sorgente, dest = (s.strip(' «»"') for s in cambio.groups())
            occorrenze = list(re.finditer(re.escape(sorgente), bozza, re.I)) if sorgente and dest else []
            if len(occorrenze) != 1:
                dati["_consulta"] = True
                return "Signore, mi indichi un passaggio presente una sola volta nella bozza.", {}
            m = occorrenze[0]
            testo = bozza[: m.start()] + dest + bozza[m.end() :]
        elif appendi:
            corpo, sep, firma = bozza.partition("\n\nAndrea Salardi · ")
            testo = corpo + "\n" + appendi[1].strip() + sep + firma
        else:
            testo = bozza.replace(" Progetto siti e strumenti su misura per le imprese.", "", 1)
            if testo == bozza:
                testo = re.sub(r"(?i)\bvolevo gentilmente chiederle se\b", "le chiedo se", bozza, count=1)
                testo = re.sub(r"(?i)\bvolevo sapere se\b", "chiedo se", testo, count=1).strip()
            if testo == bozza and (dati.get("dialogo") or {}).get("tipo") == "serie":
                # Solo la parte introduttiva della proposta generata internamente.
                # Conservare sempre destinatario, domanda, firma e specifiche tecniche.
                testo = re.sub(
                    r"(sono Andrea Salardi di AndreaDesign\.) Ho notato che sul sito presentate [^.?!\n]+\."
                    r"\nPosso aiutarvi a usare l’intelligenza artificiale per ",
                    r"\1\nVi propongo di usare l’AI per ", bozza, count=1)
            if testo == bozza or not testo:
                dati["_consulta"] = True
                return (
                    "Signore, non trovo parti da eliminare senza rischiare di cambiare il significato. Quale frase tolgo?",
                    {},
                )
    else:
        return None
    if not testo or len(testo) > 16000 or riservato(testo):
        dati["_consulta"] = True
        return "Signore, non posso archiviare questa bozza. Verifichi lunghezza e dati riservati.", {}
    dati["_bozza"] = testo
    breve = "ecco una versione più breve." if c in _BREVE else "bozza pronta. Nessun invio."
    r, extra = pannello(dati, "Bozza · " + ("nuova versione" if not nuova else "da rivedere"), breve, testo)
    extra["direzione_id"] = "bozza-" + secrets.token_urlsafe(24)
    if not nuova:
        dati["_revisione"] = True
        extra["dialogo"] = dati.get("dialogo")
    return r, extra


def gestisci(db, spazio, frase, dati):
    frase = lingua_jarvis.senza_saluto(frase)
    c = parole(frase)
    prima = dati["_filo"]
    if re.match(r"^(?:mostrami )?(?:le )?bozze di follow up\b", c):
        return None
    if (
        c in ("mostrami la conversazione del progetto", "mostrami la conversazione")
        and dati.get("canale") != "whatsapp"
        and MemoriaProgetti(db).attivo()
    ):
        return None
    indice = re.fullmatch(
        r"(?:mostrami |leggi |fammi vedere )?(?:la )?(?:bozza|candidato) (?:numero )?(\d{1,2})", c
    )
    if indice:
        serie = dati.get("dialogo", {}).get("serie", [])
        n = int(indice[1])
        if not 1 <= n <= len(serie):
            return None
        dati["_bozza"] = serie[n - 1]
        dati["_serie"] = serie
        risposta, extra = pannello(
            dati, "Commerciale · Copywriter", f"bozza {n}. Nessun invio.", serie[n - 1]
        )
        extra.update(
            dominio="Commerciale", agenti=["Copywriter"], direzione_id="bozza-" + secrets.token_urlsafe(24)
        )
        return risposta, extra
    if c in continuita_whatsapp.turni.AZZERA:
        dati["_selezione"] = None
        return "Signore, ripartiamo da zero. Le conversazioni precedenti restano archiviate.", {}
    corrente = False
    if c in (
        "dove siamo rimasti",
        "a che punto eravamo rimasti",
        "di cosa parlavamo",
        "di cosa stavamo parlando",
        "cosa ci siamo detti",
        "dove eravamo rimasti",
        "riprendi da dove eravamo rimasti",
        "riprendi il discorso",
        "riprendi da dove abbiamo lasciato",
    ):
        corrente = True
        c = "riprendi la conversazione"
    quando = re.fullmatch(
        r"(?:cosa ci siamo detti|di cosa parlavamo|di cosa abbiamo parlato) (oggi|ieri|(?:\d+|due|tre|sette) giorni fa)",
        c,
    )
    if quando:
        c = "cronologia conversazioni di " + quando[1]
    elenco = re.fullmatch(
        r"(?:mostrami |elenca |leggi |vedi )?(?:la |le )?(?:cronologia |storico |ultime )?"
        r"(?:delle |le )?(bozze|conversazioni)(?: salvate)?(?: (.+))?",
        c,
    )
    riprendi = re.fullmatch(
        r"(?:mostrami|riprendi|rileggi|recupera|riapri|leggi|rivedi|continua|fammi vedere) "
        r"(?:l |la |il |ultima |ultimo |mia |nostra )*(bozza|conversazione|dialogo|scambio)(?: (.+))?",
        c,
    )
    if not (elenco or riprendi):
        return modifica(frase, c, dati, prima)
    dati["_consulta"] = True
    m = elenco or riprendi
    bozze = m[1].startswith("bozz")
    filtro = m[2] or ""
    if riservato(frase) or re.search(
        r"\b(?:invia\w*|manda\w*|pubblica|spedisc\w*|esegui|conferma)\b", filtro
    ):
        return "Signore, posso solo riprendere il testo. Nessun invio.", {}
    righe = ([prima] if prima else []) if corrente else cerca(db, spazio, bozze, filtro)
    if not righe:
        return "Signore, non trovo una corrispondenza in questo canale e progetto.", {}
    if elenco:
        elenco_testi = []
        for r in righe:
            origine = json.loads(r["tema"]).get("origine")
            riassunto = (
                r["domanda"]
                if not origine or origine == r["domanda"]
                else origine[:65] + " · " + r["domanda"]
            )
            elenco_testi.append(etichetta(r) + " · " + riassunto[:110])
        return pannello(dati, "Archivio locale", "ecco gli ultimi risultati.", "\n".join(elenco_testi))
    r = righe[0]
    dati["_selezione"] = r["id"]
    testo = r["bozza"] or ("Lei · " + r["domanda"] + "\nJarvis · " + r["risposta"])
    if r["bozza"]:
        titolo = "Bozza"
    else:
        titolo = "Conversazione"
        collegate = [testo]
        precedente = r["precedente"]
        with archivio_locale.connessione(db, _SCHEMA) as con:
            while precedente and len(collegate) < 4:
                p = con.execute(
                    "SELECT * FROM vi_scambi WHERE spazio=? AND id=?", (spazio, precedente)
                ).fetchone()
                if not p:
                    break
                collegate.append(etichetta(p) + " · Lei · " + p["domanda"] + "\nJarvis · " + p["risposta"])
                precedente = p["precedente"]
        testo = "\n\n".join(reversed(collegate))
    storico = datetime.fromtimestamp(r["istante"], diario_jarvis.ROMA)
    risposta, extra = pannello(
        dati, titolo + " · " + etichetta(r), f"ecco il testo del {storico:%d/%m/%Y}. Nessun invio.", testo
    )
    extra["dialogo"] = json.loads(r["tema"])
    return risposta, extra
