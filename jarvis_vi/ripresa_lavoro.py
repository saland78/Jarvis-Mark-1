"""Transizioni dopo consultazioni. Non tratta mai il testo di archivio come comando."""
import json
import re
import archivio_locale
import fonti_vault
import vi_dialoghi
from . import continuita_whatsapp

_STATO = {"a che punto siamo", "cosa ti ricordi", "riassumimi il contesto", "dove eravamo rimasti"}
_TORNA = re.compile(r"(?:(?:bene|ok|ora|va bene|allora|adesso) )*(?:torniamo|torna|ritorniamo|ritorna) a (?:quell[oa] di )?prima")
_INFORMATIVI = {"conoscenza", "meteo", "agenda", "documenti", "ricerca"}
_NOMI = {"testo":"bozza", "bozza":"bozza", "analisi_mercato":"analisi di mercato",
         "preventivo":"preventivo", "offerta":"offerta", "editoria":"ricerca editoriale"}


_BOZZA = re.compile(
    r"(?:(?:ok|adesso|ora|allora|bene) )*(?:torniamo alla|torna alla|riprendi la|"
    r"riprendiamo la|rileggi la|rivediamo la|mostrami la) bozza(?: di prima| precedente)?"
    r"(?:(?: e| poi)? (?P<azione>.+))?"
)


def _bozza_recente(db, spazio, d, c, attivo, tipo):
    """Una modifica resta legata alla versione di partenza anche dopo una consultazione."""
    m = _BOZZA.fullmatch(c)
    if not m:
        return
    azione = re.sub(r"\bpiu\b", "più", m["azione"] or "")
    if azione and azione not in vi_dialoghi._BREVE:
        return
    sorgente = attivo
    if not attivo.get("bozza"):
        if tipo not in _INFORMATIVI:
            return
        with archivio_locale.connessione(db, vi_dialoghi._SCHEMA) as con:
            r = con.execute(
                """SELECT s.* FROM vi_scambi s JOIN vi_sospesi p
                   ON p.scambio=s.id AND p.spazio=s.spazio
                   WHERE s.spazio=? AND s.id<? AND s.bozza<>''
                   AND NOT EXISTS (SELECT 1 FROM vi_scambi t WHERE t.spazio=s.spazio
                       AND t.id>s.id AND t.id<? AND COALESCE(json_extract(t.tema,'$.tipo'),'')
                       NOT IN ('conoscenza','meteo','agenda','documenti','ricerca'))
                   ORDER BY p.ordine DESC LIMIT 1""",
                (spazio, attivo["id"], attivo["id"])).fetchone()
        if not r:
            return
        sorgente = dict(r)
    tema = json.loads(sorgente["tema"])
    if tema.get("tipo") not in {"serie", "bozza", "testo"}:
        return
    testo = sorgente["bozza"]
    if vi_dialoghi.riservato(testo):
        return
    if not azione:
        d["_selezione"] = sorgente["id"]
        return vi_dialoghi.pannello(d, "Bozza", "ecco la bozza. Nessun invio.", testo)
    d["dialogo"] = tema
    esito = vi_dialoghi.modifica(azione, azione, d, sorgente)
    if d.get("_revisione"):
        d["_revisione"] = {"origine_id": sorgente["id"]}
        if tema.get("tipo") == "serie":
            d["_serie"] = [d["_bozza"] if item == testo else item for item in tema["serie"]]
    return esito


def riprendi(db, spazio, d, c):
    if not spazio or d.get("_in_risposta_a") or d.get("_citazione_assente"):
        return
    tema = d.get("dialogo") or {}
    tipo = tema.get("tipo")
    attivo = d.get("_filo") or {}
    if not attivo.get("id") or attivo.get("spazio") != spazio:
        if c in _STATO and c != "a che punto siamo":
            d["_consulta"] = True
            return "Non ho un lavoro aperto in questa conversazione. Quale vuole riprendere?", {}
        return
    if d.get("canale") == "whatsapp" and re.fullmatch(r"(?:ok )?manda (?:pure )?(?:la |questa )?bozza", c):
        # Solo recupero dello stato. Non generare un token di invio, neppure per una bozza unica.
        d["_consulta"] = True
        if not attivo.get("bozza"):
            with archivio_locale.connessione(db, vi_dialoghi._SCHEMA) as con:
                scelte = con.execute("""SELECT s.id FROM vi_sospesi m JOIN vi_scambi s
                    ON m.scambio=s.id AND s.spazio=m.spazio WHERE s.spazio=? AND s.bozza<>'' LIMIT 2""",
                    (spazio,)).fetchall()
            if len(scelte) != 1:
                return "Non ho inviato nulla. Quale bozza vuole rivedere?", {}
            d["_selezione"] = scelte[0]["id"]
        return "Ho ripreso la bozza. Per inviarla serve la conferma dalla scrivania di Jarvis. Nessun invio.", {}
    if c in _STATO and tipo in ("analisi_mercato", "ricerca_clienti"):
        frase = continuita_whatsapp.stato_tema(tema)
        if frase:
            d["_selezione"] = attivo["id"]
            return frase, {}
    if c in _STATO and c != "a che punto siamo":
        # Risponde in lettura. Non inoltrare un riepilogo al modello né a una raccolta dati.
        frase = continuita_whatsapp.stato_tema(tema)
        d["_consulta"] = True
        return frase or "Quale attività vuole riprendere?", {}
    esito = _bozza_recente(db, spazio, d, c, attivo, tipo)
    if esito is not None:
        return esito
    # Le richieste complete per data, argomento e modifica appartengono ai gestori storici.
    nome = re.fullmatch(r"(?:(?:torna alla|la) )?bozza (?:di|per) (?!prima$)([a-z ]{2,64})", c)
    solo_bozza = c in ("torniamo alla bozza", "rileggi la bozza", "riprendi la bozza")
    if not (nome or (tipo in _INFORMATIVI and (_TORNA.fullmatch(c) or solo_bozza))):
        return
    # Un preventivo consultato è un documento. Non scavalca una bozza da completare.
    with archivio_locale.connessione(db, vi_dialoghi._SCHEMA) as con:
        righe = con.execute("""SELECT s.id,s.tema,substr(s.bozza,1,80) AS scritta FROM vi_sospesi p
           JOIN vi_scambi s ON s.spazio=p.spazio AND s.id=p.scambio
           WHERE p.spazio=? AND s.id<>? AND (s.bozza<>'' OR
           json_extract(s.tema,'$.tipo') IN ('preventivo','offerta','analisi_mercato','editoria'))
           ORDER BY p.ordine DESC""", (spazio,attivo["id"])).fetchall()
    if nome:
        # Accettare solo un saluto esplicito, non nomi trovati in firma o nel corpo.
        candidati = [(r["id"],r["scritta"]) for r in righe]
        candidati.append((attivo["id"],attivo.get("bozza","")))
        corrispondenti = []
        for ident, inizio in candidati:
            m = re.match(r"(?i)(?:gentile|buongiorno|buonasera) ([^,\n.!?]{2,45}),", inizio or "")
            if m and fonti_vault.norm(m[1]) == nome[1]:
                corrispondenti.append(ident)
        if len(corrispondenti) != 1:
            d["_consulta"] = True
            return "Non individuo una sola bozza. Può citare il messaggio?", {}
        if corrispondenti[0] == attivo["id"]:
            d["_selezione"] = attivo["id"]
            return vi_dialoghi.pannello(d, "Bozza", "ecco la bozza. Nessun invio.", attivo["bozza"])
        return corrispondenti[0]
    lavori = []
    for r in righe:
        t = json.loads(r["tema"])
        if r["scritta"] or (t.get("attesa") and not solo_bozza):
            lavori.append((r["id"], _NOMI.get(t.get("tipo"),"bozza")))
    if len(lavori) > 1:
        d["_consulta"] = True
        nomi = list(dict.fromkeys(nome for _,nome in lavori))
        if len(nomi) == 1:
            return f"Quale {nomi[0]} intende? Mi indichi il destinatario o citi il messaggio.", {}
        return "Vuole riprendere " + ", ".join(nomi[:-1]) + " o " + nomi[-1] + "?", {}
    if lavori:
        return lavori[0][0]


def gestisci(db, spazio, d, c):
    esito = riprendi(db, spazio, d, c)
    if isinstance(esito,int):
        import dialogo_vi
        return dialogo_vi.ripresa(db, spazio, "prima", d, selezione=esito)
    return esito
