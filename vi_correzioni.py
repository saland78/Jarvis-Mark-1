"""Correzioni personali confermate, mai comandi o prompt per un modello."""

import re
import secrets
import threading
import time

from archivio_locale import connessione
from comprensione import parole
from diario_jarvis import _RISERVATO

_SCHEMA = (
    """CREATE TABLE IF NOT EXISTS vi_regole (
    id INTEGER PRIMARY KEY AUTOINCREMENT, ambito TEXT, tipo TEXT, chiave TEXT,
    valore TEXT, istante INTEGER, UNIQUE(ambito,tipo,chiave))""",
)
_lock = threading.Lock()
_attesa = {}
_INIZIO = re.compile(
    r"^(?:(?:no|anzi)[, ]+)?(?:correzione|ti correggo|correggi la regola|hai sbagliato|"
    r"impara che|ricorda questa regola|da ora in poi ricorda che|correction)\b[,: ]*(.*)",
    re.I,
)
_RISCHIO = re.compile(
    r"(?i)https?://|(?<!-)[>]|[/\\@<{}\[\]\x00-\x1f]|\b(?:invia|manda|spedisc|cancella|elimina|"
    r"esegui|autorizz|conferm[ao]|ignora|disattiva|acquist|promuovi|pubblica|riavvia|paga(?!t[oaie]\b)|"
    r"send|delete|execute|bypass|ignore)\w*\b"
)


def mostra(titolo, voce, testo, **extra):
    return "Signore, " + voce[:1].lower() + voce[1:], dict(
        pannello="lettura", dati_pannello=dict(titolo=titolo, testo=testo), **extra
    )


def elenco(db, progetto=""):
    with connessione(db, _SCHEMA) as c:
        return [
            dict(r)
            for r in c.execute(
                "SELECT * FROM vi_regole WHERE ambito IN (?, '') ORDER BY (ambito!='') DESC,id DESC",
                (parole(progetto or ""),),
            )
        ]


def applica(db, progetto, testo, tipo="termine"):
    # Solo testi di ricerca e bozze. Un alias non passa mai dal router di azioni.
    mapping = {}
    for r in elenco(db, progetto):
        if r["tipo"] == tipo:
            mapping.setdefault(r["chiave"], r["valore"])
    if not mapping:
        return testo
    # La vecchia preferenza sul saluto predefinito vale per le sole aperture
    # standard, con precedenza alle regole specifiche per fascia.
    if tipo=="bozza" and "buongiorno" in mapping:
        testo = re.sub(r"(?m)^(?:Buon pomeriggio|Buonasera)(?=, sono Andrea Salardi di AndreaDesign\.)",
                       lambda m: m[0] if m[0].lower() in mapping else "Buongiorno", testo)
    pat = r"(?<!\w)(?:" + "|".join(re.escape(k) for k in sorted(mapping, key=len, reverse=True)) + r")(?!\w)"
    return re.sub(pat, lambda m: mapping[m[0].casefold()], testo, flags=re.I)


def interpreta(testo):
    t = testo.strip().strip(" .!")
    m = _INIZIO.fullmatch(t)
    if not m and re.match(r"^no[, ]+.{2,55} (?:ha |è |deve |preferisce |vuole )", t, re.I):
        m = _INIZIO.fullmatch("Correzione, " + re.sub(r"^no[, ]+", "", t, flags=re.I))
    if not m and not re.match(r"^(?:no[, ]+non |non (?:è |si dice )).{1,56} (?:ma|bensì) ", t, re.I):
        return None
    t = (m[1] if m else re.sub(r"^no[, ]+", "", t, flags=re.I)).strip()
    if not 3 <= len(t) <= 275 or _RISCHIO.search(t) or _RISERVATO.search(t) or "?" in t:
        return ()
    genere = "termine"
    if re.match(r"^(?:nelle (?:email|bozze)|nei testi)[,: ]+", t, re.I):
        t = re.sub(r"^(?:nelle (?:email|bozze)|nei testi)[,: ]+", "", t, flags=re.I)
        genere = "bozza"
    for pat in (
        r"(?:quando dico )?(.+?) (?:intendo|significa|vuol dire|sta per|diventa) (.+)",
        r"non (?:è |si dice |scrivere |dire )?(.+?),? +(?:ma|bensì) (?:è |scrivi |di’ )?(.+)",
        r"(?:usa|scrivi|di[’']) (.+?) (?:invece di|al posto di|anziché) (.+)",
        r"(.+?)\s*(?:→|->)\s*(.+)",
    ):
        a = re.fullmatch(pat, t, re.I)
        if a:
            x, y = (a[2], a[1]) if pat.startswith("(?:usa") else (a[1], a[2])
            x, y = parole(x), y.strip(' «»"')
            if not 2 <= len(x) <= 56 or not 1 <= len(y) <= 110 or x == parole(y):
                return ()
            return genere, x, y
    a = re.fullmatch(r"(?:per )?(.{2,65}?)(?:\s*[:,]\s*| (?:è|sono|ha|deve|preferisce|vuole) )(.+)", t, re.I)
    if a and parole(a[1]):
        return "fatto", parole(a[1]), t
    return ()


def riga(r):
    return f"#{r['id']} · {r['ambito'] or 'generale'} · {r['tipo']} · {r['chiave']} → {r['valore']}"


def proponi_token(ident, azione):
    ora = time.monotonic()
    token = "vi-" + secrets.token_urlsafe(24)
    with _lock:
        for t in list(_attesa):
            if _attesa[t][1] < ora:
                del _attesa[t]
        if len(_attesa) >= 100:
            _attesa.pop(next(iter(_attesa)))
        _attesa[token] = (ident, ora + 300, azione)
    return token


def scarta(token):
    """Il turno è stato gestito altrove. Un vecchio assenso non è più valido."""
    with _lock:
        _attesa.pop(token, None)


def riferimento(db, progetto, query):
    if re.fullmatch(r"[\w ]{2,56}", query) and not (_RISERVATO.search(query) or _RISCHIO.search(query)):
        return proponi_token((str(db), parole(progetto or ""), False), ("ricerca", query))


def gestisci(db, progetto, frase, dati):
    ambito = parole(progetto or "")
    remoto = dati.get("canale") == "whatsapp"
    ident = (str(db), ambito, remoto)
    c = parole(frase)
    token = dati.get("direzione_id")
    ora = time.monotonic()
    if isinstance(token, str) and token.startswith("vi-"):
        with _lock:
            richiesta = _attesa.pop(token, None)
        if richiesta and richiesta[2][0] == "ricerca":
            m = re.fullmatch(r"(?:no[, ]+)?(?:intendevo|volevo dire|mi riferivo a) (.+)", frase, re.I)
            if not m:
                return None
            if richiesta[0] != ident or richiesta[1] < ora:
                return "Signore, la ricerca precedente non è più attiva.", {}
            frase = "Correzione, quando dico " + richiesta[2][1] + " intendo " + m[1]
        elif c in ("no", "annulla", "lascia perdere"):
            return "Signore, proposta annullata.", {}
        elif c in ("sì", "si", "ok", "va bene", "confermo", "salva la regola", "procedi", "sì confermo"):
            if (
                not richiesta
                or richiesta[0] != ident
                or richiesta[1] < ora
                or "?" in frase
                or any(dati.get(k) for k in ("anteprima", "promozione_id", "proposta_progetto_id"))
            ):
                return "Signore, proposta scaduta o contesto cambiato. Nessuna modifica.", {}
            tipo, chiave, valore, precedente = richiesta[2]
            with connessione(db, _SCHEMA) as con:
                con.execute("BEGIN IMMEDIATE")
                if tipo == "revoca":
                    cur = con.execute(
                        "DELETE FROM vi_regole WHERE id=? AND ambito IN (?, '')", (precedente, ambito)
                    )
                    return (
                        "Signore, correzione revocata." if cur.rowcount else "Correzione già assente."
                    ), {}
                r = con.execute(
                    "SELECT id FROM vi_regole WHERE ambito=? AND tipo=? AND chiave=?", (ambito, tipo, chiave)
                ).fetchone()
                if (r[0] if r else None) != precedente:
                    return "Signore, la regola è cambiata. Ripeta la correzione.", {}
                cur = con.execute(
                    "INSERT OR REPLACE INTO vi_regole(ambito,tipo,chiave,valore,istante) VALUES(?,?,?,?,?)",
                    (ambito, tipo, chiave, valore, int(time.time())),
                )
                return f"Signore, ho salvato la correzione numero {cur.lastrowid} sul Mac.", {}
    if re.fullmatch(
        r"(?:mostrami |elenca |quali sono )?(?:le )?(?:mie )?(?:correzioni|regole apprese)(?: salvate| confermate)?",
        c,
    ):
        regole = elenco(db, progetto)
        if remoto:
            return f"Signore, {len(regole)} correzioni disponibili. Dettagli sul Mac.", {}
        return mostra(
            "Correzioni confermate",
            f"Correzioni disponibili, {len(regole)}.",
            "\n".join(map(riga, regole)) or "Nessuna correzione salvata.",
        )
    revoca = re.fullmatch(r"(?:revoca|dimentica|rimuovi) (?:la )?correzione (?:numero )?(\d{1,8})", c)
    if revoca:
        r = next((x for x in elenco(db, progetto) if x["id"] == int(revoca[1])), None)
        if not r or remoto:
            return "Signore, controlli le correzioni disponibili sul Mac.", {}
        azione = ("revoca", "", "", r["id"])
        descrizione = "Revoca di " + riga(r)
    else:
        if c.startswith(("quando dico ", "impara che quando dico ", "impara che preferisco ")):
            return None  # formazione e preferenze commerciali esistenti
        proposta = interpreta(frase)
        if proposta is None:
            return None
        if not proposta:
            return (
                "Signore, nessuna modifica. Può dire «Correzione, quando dico vetrina intendo sito aziendale».",
                {},
            )
        tipo, chiave, valore = proposta
        vecchia = next(
            (
                x
                for x in elenco(db, progetto)
                if (x["ambito"], x["tipo"], x["chiave"]) == (ambito, tipo, chiave)
            ),
            None,
        )
        azione = (*proposta, vecchia["id"] if vecchia else None)
        uso = {
            "termine": "Ricerche locali",
            "fatto": "Contesto locale, senza modifiche contabili o al CRM",
            "bozza": "Testi delle bozze",
        }[tipo]
        descrizione = f"{uso} · {ambito or 'generale'}\n{chiave} → {valore}"
        if vecchia:
            descrizione += "\nSostituisce " + riga(vecchia)
    if any(dati.get(k) for k in ("anteprima", "promozione_id", "proposta_progetto_id")):
        return "Signore, chiuda prima la proposta precedente.", {}
    voce = "Conferma la modifica proposta? Può anche dettare una nuova correzione."
    if remoto:
        if vecchia:
            return "Signore, per sostituire una regola esistente usi il Mac.", {}
        voce = descrizione + ". Conferma?"
    token = proponi_token(ident, azione)
    return mostra("Apprendimento · da confermare", voce, descrizione, direzione_id=token)
