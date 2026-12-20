"""Alias personali solo per termini cercati nel vault. Nessuna riscrittura di comandi."""
import re
import secrets
import threading
import time
from archivio_locale import connessione

_SCHEMA = ("CREATE TABLE IF NOT EXISTS lessico_personale (ambito TEXT, parola TEXT, termine TEXT, data INTEGER, PRIMARY KEY(ambito,parola))",)
_IMPARA = re.compile(r"(?:impara che |ricorda che )?quando dico ([\w ]{1,60}?) (?:intendo|voglio dire) ([\w ]{1,80})")
_attesa = {}
_lock = threading.Lock()


def espandi(db, ambito, query):
    with connessione(db, _SCHEMA) as c:
        v = c.execute("SELECT termine FROM lessico_personale WHERE ambito=? AND parola=?",
                      (ambito, query.casefold())).fetchone()
        return v[0] if v else query


def gestisci(db, ambito, messaggio, comando, dati):
    token = dati.get("proposta_progetto_id")
    ora = time.monotonic()
    if isinstance(token, str) and token.startswith("alias-"):
        with _lock:
            voce = _attesa.pop(token, None)
        if comando in ("sì","si","confermo","va bene","procedi","ok","no","annulla"):
            if not voce or voce[:2] != (str(db), ambito) or voce[2] <= ora:
                return "Proposta scaduta o progetto cambiato.", {}
            if ("?" in messaggio or comando in ("no", "annulla")
                    or any(dati.get(k) for k in ("anteprima","promozione_id","lettura_id"))):
                return "Nessuna modifica al vocabolario personale.", {}
            _, _, _, parola, termine = voce
            with connessione(db, _SCHEMA) as c:
                if termine:
                    c.execute("INSERT OR REPLACE INTO lessico_personale VALUES (?,?,?,?)",
                              (ambito, parola, termine, int(time.time())))
                else:
                    c.execute("DELETE FROM lessico_personale WHERE ambito=? AND parola=?", (ambito, parola))
            return "Ho aggiornato il vocabolario personale per la ricerca nelle note.", {}
    if comando in ("mostrami gli alias", "mostrami la formazione", "cosa ti ho insegnato"):
        with connessione(db, _SCHEMA) as c:
            righe = [f"{r[0]} → {r[1]}" for r in c.execute(
                "SELECT parola,termine FROM lessico_personale WHERE ambito=? ORDER BY parola", (ambito,))]
        return f"Ho trovato {len(righe)} regole per le ricerche nelle note.", {
            "pannello":"lettura","dati_pannello":{"titolo":"Formazione · "+(ambito or "generale"),"testo":"\n".join(righe)}}
    m = _IMPARA.fullmatch(comando)
    elimina = re.fullmatch(r"dimentica (?:l )?alias ([\w ]{1,60})", comando)
    if not (m or elimina):
        return None
    parola, termine = m.groups() if m else (elimina[1], "")
    if re.search(r"\d{6}|password|chiave|token|credenzial|codice", comando):
        return "Non memorizzo codici o credenziali come alias.", {}
    with _lock:
        for t in list(_attesa):
            if _attesa[t][2] <= ora or len(_attesa) >= 30:
                del _attesa[t]
        token = "alias-" + secrets.token_urlsafe(24)
        _attesa[token] = str(db), ambito, ora + 300, parola, termine
    azione = f"{parola} → {termine}" if termine else "Eliminazione di " + parola
    return "Conferma la modifica per le sole ricerche nelle note?", {
        "proposta_progetto_id":token, "pannello":"lettura",
        "dati_pannello":{"titolo":"Formazione · "+(ambito or "generale"),"testo":azione}}
