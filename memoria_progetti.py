"""Registro locale delle conversazioni e delle decisioni, per progetto."""

import re
import time
import unicodedata

import comprensione
import proposte_progetto
from archivio_locale import connessione

_SCHEMA = (
    """CREATE TABLE IF NOT EXISTS progetti (
        id INTEGER PRIMARY KEY, chiave TEXT NOT NULL UNIQUE, nome TEXT NOT NULL,
        attivo INTEGER NOT NULL DEFAULT 0 CHECK (attivo IN (0, 1)), prossimo TEXT
    )""",
    "CREATE UNIQUE INDEX IF NOT EXISTS un_progetto_attivo ON progetti (attivo) WHERE attivo = 1",
    """CREATE TABLE IF NOT EXISTS decisioni_progetto (
        id INTEGER PRIMARY KEY, progetto INTEGER NOT NULL REFERENCES progetti(id),
        istante REAL NOT NULL, testo TEXT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS turni_progetto (
        id INTEGER PRIMARY KEY, progetto INTEGER NOT NULL REFERENCES progetti(id),
        istante REAL NOT NULL, domanda TEXT NOT NULL, risposta TEXT
    )""",
    "CREATE INDEX IF NOT EXISTS decisioni_per_progetto ON decisioni_progetto (progetto, id)",
    "CREATE INDEX IF NOT EXISTS turni_per_progetto ON turni_progetto (progetto, id)",
)
_INTRO = re.compile(r"^\s*(?:(?:jarvis|giarvis|gervis)[\s,.:;!?-]+)?", re.I)
_APRI = re.compile(r"(lavora sul|inizia il|riprendi(?:amo)? il) progetto(?:\s*[:,]\s*|\s+)(.+)", re.I | re.S)
_DECISIONE = re.compile(
    r"(?:(?:registra|salva) (?:la )?decisione|(?:la )?decisione)(?:\s*[:,]\s*|\s+è\s+)(.+)|"
    r"(?:abbiamo deciso|ho deciso)\s+(?:di\s+)?(.+)", re.I | re.S,
)
_PASSO = re.compile(
    r"(?:(?:salva|registra) )?(?:il )?prossimo passo(?:\s*[:,]\s*|\s+è\s+)(.+)", re.I | re.S,
)
_CONTESTO = {"riprendi il lavoro", "riprendiamo il lavoro", "riprendi il progetto", "riepilogo del progetto",
             "a che punto siamo", "a che punto eravamo", "qual è il prossimo passo", "mostrami il prossimo passo"}
_DECISIONI = {"mostrami le decisioni", "mostrami le decisioni del progetto", "decisioni del progetto",
              "cosa avevamo deciso"}
_CONVERSAZIONE = {"mostrami la conversazione", "mostrami la conversazione del progetto",
                  "conversazione del progetto", "mostrami la cronologia del progetto"}


def _pannello(titolo, righe, risposta):
    return risposta, {
        "pannello": "lettura",
        "dati_pannello": {"titolo": titolo, "testo": "\n".join(righe)},
    }


class MemoriaProgetti:
    def __init__(self, destinazione):
        self.destinazione = destinazione

    def attivo(self):
        with connessione(self.destinazione, _SCHEMA) as db:
            return db.execute("SELECT id, nome, prossimo FROM progetti WHERE attivo = 1").fetchone()

    def _seleziona(self, nome, crea):
        chiave = unicodedata.normalize("NFC", nome.casefold())
        with connessione(self.destinazione, _SCHEMA) as db:
            db.execute("BEGIN IMMEDIATE")
            if crea:
                db.execute("INSERT INTO progetti (chiave, nome) VALUES (?, ?) ON CONFLICT(chiave) DO NOTHING",
                           (chiave, nome))
            progetto = db.execute("SELECT id, nome, prossimo FROM progetti WHERE chiave = ?", (chiave,)).fetchone()
            if progetto is not None:
                db.execute("UPDATE progetti SET attivo = 0 WHERE attivo = 1 AND id != ?", (progetto["id"],))
                db.execute("UPDATE progetti SET attivo = 1 WHERE id = ?", (progetto["id"],))
            return progetto

    def _decisioni(self, progetto, limite):
        with connessione(self.destinazione, _SCHEMA) as db:
            righe = db.execute(
                "SELECT testo FROM decisioni_progetto WHERE progetto = ? ORDER BY id DESC LIMIT ?",
                (progetto["id"], limite),
            ).fetchall()
        return [riga["testo"] for riga in righe]

    def _turni(self, progetto, limite, prima_di=None):
        query = "SELECT domanda, risposta FROM turni_progetto WHERE progetto = ?"
        parametri = [progetto["id"]]
        if prima_di is not None:
            query += " AND id < ?"
            parametri.append(prima_di)
        with connessione(self.destinazione, _SCHEMA) as db:
            return db.execute(query + " ORDER BY id DESC LIMIT ?", (*parametri, limite)).fetchall()

    def registra_domanda(self, progetto, domanda):
        with connessione(self.destinazione, _SCHEMA) as db:
            cursore = db.execute(
                "INSERT INTO turni_progetto (progetto, istante, domanda) VALUES (?, ?, ?)",
                (progetto["id"], time.time(), domanda),
            )
            return cursore.lastrowid

    def registra_risposta(self, turno, risposta):
        with connessione(self.destinazione, _SCHEMA) as db:
            db.execute("UPDATE turni_progetto SET risposta = ? WHERE id = ?", (risposta, turno))

    def salva_conferma(self, progetto, decisione, passo):
        with connessione(self.destinazione, _SCHEMA) as db:
            db.execute("BEGIN IMMEDIATE")
            attivo = db.execute("SELECT id FROM progetti WHERE id = ? AND attivo = 1", (progetto,)).fetchone()
            if attivo is None:
                return False
            if decisione:
                db.execute("INSERT INTO decisioni_progetto (progetto, istante, testo) VALUES (?, ?, ?)",
                           (progetto, time.time(), decisione))
            if passo:
                db.execute("UPDATE progetti SET prossimo = ? WHERE id = ?", (passo, progetto))
            return True

    def contesto(self, progetto, turno):
        scambi = self._turni(progetto, 6, prima_di=turno)
        return {
            "progetto": progetto["nome"],
            "prossimo_passo": (progetto["prossimo"] or "")[:900],
            "decisioni_recenti": [testo[:600] for testo in reversed(self._decisioni(progetto, 5))],
            "scambi_recenti": [
                {"domanda": riga["domanda"][:450], "risposta": riga["risposta"][:650] if riga["risposta"] else None}
                for riga in reversed(scambi)
            ],
        }

    def _riprendi(self, progetto):
        decisioni = self._decisioni(progetto, 3)
        turni = self._turni(progetto, 1)
        righe = []
        nome = progetto["nome"]
        risposta = f"Riprendiamo il progetto {nome}."
        if progetto["prossimo"]:
            righe.extend(["Prossimo passo", progetto["prossimo"], ""])
            risposta += " Il prossimo passo registrato è «" + self._breve(progetto["prossimo"]).rstrip(".") + "»."
        if decisioni:
            righe.extend(["Decisioni recenti", *decisioni, ""])
        if turni:
            ultimo = turni[0]
            righe.extend(["Ultimo scambio", "Andrea · " + ultimo["domanda"],
                          "Jarvis · " + (ultimo["risposta"] or "Risposta ancora da dare.")])
        if turni and turni[0]["risposta"] is None:
            risposta += " L'ultima domanda attende ancora una risposta."
        elif not progetto["prossimo"]:
            if turni:
                risposta += " Ho ritrovato l'ultimo scambio."
            elif decisioni:
                risposta += " Ultima decisione registrata. " + self._breve(decisioni[0])
            else:
                risposta += " Mi dica da dove partiamo."
        return _pannello(nome, righe or ["La memoria del progetto è pronta."], risposta)

    @staticmethod
    def _breve(testo):
        return testo if len(testo) <= 360 else testo[:360].rsplit(" ", 1)[0] + "…"

    def gestisci_comando(self, messaggio, progetto):
        originale = _INTRO.sub("", messaggio).strip()
        comando = comprensione.parole(messaggio)
        apertura = _APRI.fullmatch(originale)
        if apertura:
            nome = " ".join(apertura[2].strip(" .?!«»\"").split())
            if not nome or len(nome) > 120:
                return "Mi indichi un nome di progetto lungo al massimo 120 caratteri.", {}
            selezionato = self._seleziona(nome, not apertura[1].casefold().startswith("riprend"))
            if selezionato is None:
                return "Non trovo questo progetto nella memoria. Dica «Lavora sul progetto» seguito dal nome.", {}
            return self._riprendi(selezionato)
        if comando == "chiudi il progetto":
            with connessione(self.destinazione, _SCHEMA) as db:
                db.execute("UPDATE progetti SET attivo = 0 WHERE attivo = 1")
            return "Ho chiuso la sessione del progetto. Potrà riprenderla più tardi.", {}

        # Le dichiarazioni nel mezzo di un discorso, o con più indicazioni,
        # passano alla conversazione locale per estrarre le singole citazioni.
        semplice = not originale.endswith("?") and "\n" not in originale and len(proposte_progetto.segmenti(originale)) == 1
        decisione = _DECISIONE.fullmatch(originale) if semplice else None
        passo = _PASSO.fullmatch(originale) if semplice else None
        completato = comando in ("passo completato", "segna il passo come completato")
        if not (decisione or passo or completato or comando in _CONTESTO | _DECISIONI | _CONVERSAZIONE):
            return None
        if progetto is None:
            return "Dica «Lavora sul progetto» seguito dal nome per avviare la memoria del progetto.", {}
        if decisione or passo:
            testo_decisione = (decisione[1] or decisione[2]).strip() if decisione else ""
            testo_passo = passo[1].strip() if passo else ""
            if not (testo_decisione or testo_passo) or max(len(testo_decisione), len(testo_passo)) > 400:
                return "Mi indichi una formulazione più breve per la proposta.", {}
            return proposte_progetto.proponi(self.destinazione, progetto, testo_decisione, testo_passo)
        if completato:
            with connessione(self.destinazione, _SCHEMA) as db:
                db.execute("UPDATE progetti SET prossimo = NULL WHERE id = ?", (progetto["id"],))
            return "Ho segnato il passo come completato.", {}
        if comando in _DECISIONI:
            voci = self._decisioni(progetto, 20)
            return _pannello(progetto["nome"], ["Decisioni recenti", *voci],
                             "Ho mostrato le decisioni recenti." if voci else "Non ci sono ancora decisioni registrate.")
        if comando in _CONVERSAZIONE:
            turni = self._turni(progetto, 10)
            righe = [f'Andrea · {t["domanda"]}\nJarvis · {t["risposta"] or "Risposta ancora da dare."}'
                     for t in reversed(turni)]
            return _pannello(progetto["nome"], ["Conversazione recente", *righe],
                             "Ho mostrato gli ultimi scambi." if turni else "La conversazione è ancora vuota.")
        return self._riprendi(progetto)
