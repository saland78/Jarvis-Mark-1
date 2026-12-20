"""Parentesi d'ascolto e ritorno alla sola consultazione di una bozza fiscale."""
import re

import archivio_locale
from . import assist, fatturazione, regole

_FATICA = re.compile(
    r"(?:(?:oggi|stasera|in questi giorni) )?(?:mi sento|sono) "
    r"(?:(?:molto|un po|davvero|piuttosto|proprio|troppo) )?"
    r"(?:stanc[oa]|esaust[oa]|sotto pressione|stressat[oa]|in difficolta)"
    r"(?: oggi| stasera| in questi giorni)(?: e vorrei solo parlare)?"
)
_AFFANNO = re.compile(
    r"(?:(?:mi sembra|mi pare|ho la sensazione) di )?"
    r"(?:correre|lavorare|fare di tutto|corro|lavoro) (?:tutto il giorno|senza sosta|in continuazione) "
    r"(?:senza (?:mai )?(?:concludere|finire|combinare) (?:nulla|niente)|"
    r"(?:ma|e) non (?:concludo|finisco) (?:nulla|niente))"
)
_RIPRESA = re.compile(
    r"(?:(?:ok|adesso|ora|va bene) )?(?:torniamo alla|riprendiamo la|riprendi la|rivediamo la) "
    r"bozza (?:di fattura|della fattura|fiscale)"
)
_CONTROLLO = re.compile(
    r"(?:(?:che )?cosa|che) (?:devo |dobbiamo |dovrei )?(?:controllare|verificare) "
    r"prima di (?:inviarla|trasmetterla|inviare la fattura|trasmettere la fattura) (?:allo|a) sdi"
)


def _fattura(db, spazio):
    # Non scegliere automaticamente fra più fatture, nemmeno nello stesso progetto.
    with archivio_locale.connessione(db, fatturazione._SCHEMA) as con:
        righe = con.execute("SELECT testo,id FROM vi_bozze_fattura WHERE spazio=? LIMIT 2", (spazio,)).fetchall()
    if not righe:
        return "Non trovo una bozza di fattura qui. Per quale cliente vuole prepararla?", {}
    if len(righe) != 1:
        return "Ci sono più bozze di fattura. Quale cliente intende?", {}
    testo, ident = righe[0]
    return ("Ecco la bozza di fattura. Verifichi i dati prima dell’invio. Nessuna trasmissione.",
            fatturazione._pannello(testo, ident))


def gestisci(env, db, spazio, c, turno):
    """Non esegue azioni e non trasforma gli sfoghi in istruzioni o decisioni."""
    if not spazio or any(turno.get(k) for k in (*assist.BLOCCHI, "_solo_promemoria")):
        return
    if _FATICA.fullmatch(c) or _AFFANNO.fullmatch(c):
        turno["_consulta"] = turno["_parentesi_personale"] = True
        if _AFFANNO.fullmatch(c):
            return "Dev’essere pesante sentirsi così. La ascolto.", {}
        if regole.leggi()["Ascolto"] == "empatico":
            return "Capisco. Se le va di parlarne, sono qui.", {}
        return "Capisco. La ascolto.", {}
    if turno.get("locale") is not True or turno.get("canale") == "whatsapp":
        return
    if _RIPRESA.fullmatch(c):
        turno["_consulta"] = True
        return _fattura(db, spazio)
    if _CONTROLLO.fullmatch(c):
        turno["_consulta"] = True
        return ("Verifichi destinatario, importo, causale e imposte. "
                "Per trasmettere la fattura serve la sua conferma sul portale dell’Agenzia. Nessun invio.", {})
