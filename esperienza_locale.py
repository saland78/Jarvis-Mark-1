"""Memoria operativa locale. Le regole sono codice, mai istruzioni lette dalla rete."""
import hashlib
import re
import time

from archivio_locale import connessione, ERRORI

_EVENTI = (
    "CREATE TABLE IF NOT EXISTS vi_eventi (istante INTEGER, operazione TEXT, esito TEXT)",
    "CREATE INDEX IF NOT EXISTS vi_per_data ON vi_eventi(istante)",
)
_SCHEMA = _EVENTI + (
    """CREATE TABLE IF NOT EXISTS esperienza (
        operazione TEXT, esito TEXT, volte INTEGER, ultimo INTEGER,
        PRIMARY KEY (operazione, esito))""",
    """CREATE TABLE IF NOT EXISTS fonti_pubbliche (
        chiave TEXT PRIMARY KEY, risposta TEXT, data INTEGER)""",
)
_RIMEDI = {
    "fallita": "Verificare il formato e la disponibilità della fonte prima di riprovare.",
    "collaudata": "Correzione del report verificata in sandbox e salvata con la versione dei test.",
    "riutilizzata": "Soluzione locale riutilizzata e verificata di nuovo nella sandbox.",
    "conflitto": "Rileggere l'originale e preparare una nuova anteprima.",
    "esistente": "Usare «aggiorna» solo dopo aver verificato il documento.",
    "scaduta": "Serve una nuova anteprima. I codici precedenti sono inutilizzabili.",
    "mancante": "Verificare il nome esatto e la cartella di destinazione.",
    "formato": "Controllare il formato e la protezione del documento.",
    "permessi": "Verificare la cartella abilitata e i permessi di macOS.",
    "senza fonti": "Ripetere la ricerca con un argomento pubblico più preciso.",
    "creato": "Nuovo documento salvato su richiesta diretta, senza sovrascrivere file esistenti.",
    "salvato": "Anteprima, conferma esplicita, controllo dell'originale e salvataggio.",
    "verificata": "Consultare la risposta con la fonte pubblica allegata.",
    "corretta": "Applicare la normalizzazione prima di scegliere lo strumento.",
    "riuscita": "Operazione locale completata.",
}


def registra(db, operazione, esito):
    if esito not in _RIMEDI:
        return 0
    try:
        with connessione(db, _SCHEMA) as c:
            c.execute("""INSERT INTO esperienza VALUES (?, ?, 1, ?)
                         ON CONFLICT(operazione, esito) DO UPDATE SET
                         volte=volte+1, ultimo=excluded.ultimo""", (operazione, esito, int(time.time())))
            c.execute("INSERT INTO vi_eventi VALUES (?,?,?)",(int(time.time()),operazione,esito))
            c.execute("DELETE FROM vi_eventi WHERE istante<?",(int(time.time())-90*86400,))
            return c.execute("SELECT volte FROM esperienza WHERE operazione=? AND esito=?",
                             (operazione, esito)).fetchone()[0]
    except ERRORI:
        print("Memoria operativa indisponibile", flush=True)
        return 0


def errore(db, operazione, messaggio):
    regole = (("cambiato", "conflitto"), ("già", "esistente"), ("scadut", "scaduta"),
              ("non trovo", "mancante"), ("formato", "formato"), ("abilitat", "permessi"),
              ("permess", "permessi"), ("protett", "permessi"))
    for parola, tipo in regole:
        if parola in messaggio.casefold():
            ripetuto = registra(db, operazione, tipo) > 1
            if ripetuto:
                return messaggio + " " + _RIMEDI[tipo]
            break
    return messaggio


def elenco(db):
    with connessione(db, _SCHEMA) as c:
        righe = c.execute("SELECT * FROM esperienza ORDER BY ultimo DESC LIMIT 25").fetchall()
    testo = "\n\n".join(f"{r['operazione']} · {r['esito']} ({r['volte']})\n{_RIMEDI[r['esito']]}" for r in righe)
    risposta = "Nessuna procedura registrata."
    if righe:
        esempio = next((r for r in righe if r["esito"] in ("collaudata", "riutilizzata")), righe[0])
        risposta = f"Un esempio dalla memoria locale riguarda {esempio['operazione']}. {_RIMEDI[esempio['esito']]}"
    return (risposta,
            {"pannello": "lettura", "dati_pannello": {"titolo": "Esperienza locale", "testo": testo}})


def consulta(db, domanda, ricerca, *, aggiorna=False):
    """Solo domande pubbliche già filtrate. Nessun recupero automatico di istruzioni."""
    chiave = hashlib.sha256(" ".join(domanda.casefold().split()).encode()).hexdigest()
    ora = int(time.time())
    volatile = re.search(r"\b(oggi|ora|ieri|domani|prezzo|ultim\w*|aggiornat\w*|news|attuale|meteo)\b", domanda, re.I)
    if not aggiorna and not volatile:
        try:
            with connessione(db, _SCHEMA) as c:
                r = c.execute("SELECT risposta FROM fonti_pubbliche WHERE chiave=? AND data>?",
                              (chiave, ora - 86400)).fetchone()
            if r:
                return "Dalla ricerca salvata sul Mac. " + r[0]
        except ERRORI:
            pass
    risposta = ricerca(domanda)
    verificata = bool(re.search(r"\[FONTE: https://[^\s\]]+\]$", risposta))
    registra(db, "Ricerca pubblica", "verificata" if verificata else "senza fonti")
    if verificata and not volatile and len(risposta) <= 6000:
        try:
            with connessione(db, _SCHEMA) as c:
                c.execute("DELETE FROM fonti_pubbliche WHERE data<=?", (ora - 86400,))
                c.execute("INSERT OR REPLACE INTO fonti_pubbliche VALUES (?, ?, ?)", (chiave, risposta, ora))
                c.execute("DELETE FROM fonti_pubbliche WHERE chiave NOT IN "
                          "(SELECT chiave FROM fonti_pubbliche ORDER BY data DESC LIMIT 100)")
        except ERRORI:
            pass
    return risposta
