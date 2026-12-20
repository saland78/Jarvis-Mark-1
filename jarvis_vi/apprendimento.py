"""Solo preferenze tipizzate, mai regole eseguibili. Anteprima effimera per la pagina Mac."""
from datetime import datetime
import re
import secrets
from threading import Lock
import time
import archivio_locale

_SCHEMA = ("""CREATE TABLE IF NOT EXISTS vi_preferenze (
 spazio TEXT PRIMARY KEY, stile TEXT NOT NULL CHECK(stile IN ('brevi','dettagliate','per punti')),
 origine TEXT NOT NULL, istante INTEGER NOT NULL)""",)
_LOCK = Lock()
_ATTESE = {}
_COMANDO = re.compile(r"(?:(?:da ora(?: in poi)?|d ora in poi|ricorda che|impara che|correzione) )?"
                      r"(?:preferisco|vorrei sempre|voglio sempre) (?:le )?(?:risposte|frasi) (brevi|concise|sintetiche|dettagliate|per punti)")
_LEGGI = {"mostrami le mie preferenze di risposta", "quali sono le mie preferenze di risposta",
          "mostrami le preferenze di risposta", "come preferisco le risposte"}
_REVOCA = {"revoca la preferenza di risposta", "dimentica la preferenza di risposta",
           "ripristina lo stile di risposta"}
_OK = "confermo la preferenza"

def scarta(token):
    with _LOCK:
        _ATTESE.pop(token,None)

def leggi(db, spazio):
    with archivio_locale.connessione(db, ()) as con:
        if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='vi_preferenze'").fetchone():
            return con.execute("SELECT * FROM vi_preferenze WHERE spazio=?", (spazio,)).fetchone()

def stile(db, spazio):
    r = leggi(db, spazio)
    from . import regole
    return r["stile"] if r else regole.leggi()["Formato"]

def _proponi(chiave, valore):
    with _LOCK:
        ora = time.monotonic()
        for k, (ambito, fine, _) in list(_ATTESE.items()):
            if fine <= ora or chiave == ambito or len(_ATTESE) >= 64:
                del _ATTESE[k]
        token = "stile-" + secrets.token_urlsafe(24)
        _ATTESE[token] = chiave, ora + 180, valore
        return token

def gestisci(db, spazio, testo, c, turno, vincoli):
    token = turno.get("direzione_id")
    proprio = isinstance(token,str) and token.startswith("stile-")
    richiesta = _COMANDO.fullmatch(c)
    riservato = re.match(r"^(?:(?:da ora(?: in poi)?|d ora in poi|ricorda che|impara che|correzione) )?"
                         r"(?:preferisco (?:le )?risposte\b|(?:da ora|d ora in poi|ricorda che) chiamami\b|confermo la preferenza\b)", c)
    if not (proprio or richiesta or riservato or c in _LEGGI | _REVOCA):
        return
    if turno.get("locale") is not True or turno.get("canale") == "whatsapp":
        return "Signore, gestisca le preferenze di risposta sulla scrivania del Mac.", {}
    chiave = (str(db), spazio)
    with _LOCK:
        proposta = _ATTESE.pop(token, None) if proprio else None
    if vincoli or (token and not proprio):
        return "Signore, chiuda prima la richiesta in corso. Nessuna preferenza modificata.", {}
    if c in _LEGGI:
        r = leggi(db, spazio)
        if not r:
            return "Signore, nessuna preferenza di risposta attiva in questo contesto.", {}
        data = datetime.fromtimestamp(r["istante"]).strftime("%d/%m/%Y alle %H:%M")
        return f"Signore, risposte {r['stile']} nei percorsi locali. Origine Mac, {data}. Per rimuoverla dica «revoca la preferenza di risposta».", {}
    if c == _OK:
        if not (proposta and proposta[0] == chiave and proposta[1] > time.monotonic()
                and re.fullmatch(r"confermo la preferenza[.!]?", testo.strip(), re.I)):
            return "Signore, serve un’anteprima valida e una conferma esplicita sul Mac.", {}
        valore = proposta[2]
        with archivio_locale.connessione(db, _SCHEMA) as con:
            if valore:
                con.execute("INSERT OR REPLACE INTO vi_preferenze VALUES(?,?,?,?)",
                            (spazio, valore, "Mac", int(time.time())))
            else:
                con.execute("DELETE FROM vi_preferenze WHERE spazio=?", (spazio,))
        return ("Signore, preferenza salvata sul Mac." if valore else "Signore, preferenza revocata."), {}
    if proprio and c in ("si", "ok", "procedi", "annulla", "no", "confermo", "salva la regola"):
        return "Signore, anteprima chiusa. Nessuna preferenza modificata.", {}
    if not richiesta and c not in _REVOCA and not riservato:
        return
    if re.search(r'[?«»“”"\n]', testo) or (not richiesta and c not in _REVOCA):
        return "Signore, la preferenza può indicare solo risposte brevi, dettagliate o per punti. Nessuna modifica.", {}
    valore = richiesta[1] if richiesta else None
    if valore in ("concise", "sintetiche"):
        valore = "brevi"
    azione = "usare risposte "+valore if valore else "rimuovere la preferenza di risposta"
    return (f"Anteprima sul Mac, Signore. Propongo di {azione} per i percorsi locali di questo contesto. "
            "Dica «confermo la preferenza» entro tre minuti oppure «annulla».",
            {"direzione_id": _proponi(chiave, valore)})
