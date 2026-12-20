"""Promozione autorizzata del report validato di Carta blu."""

import difflib
import hashlib
import os
import re
import secrets
import sqlite3
import stat
import subprocess
import tempfile
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from archivio_locale import connessione
from mark_iv_carta_blu import verifica_promossa

FILE_REPORT = "report_carta_blu.py"
_SCHEMA = ("""
    CREATE TABLE IF NOT EXISTS promozioni_mark_v (
        id TEXT PRIMARY KEY, istante REAL NOT NULL, radice TEXT NOT NULL, file TEXT NOT NULL,
        ramo TEXT NOT NULL, base TEXT NOT NULL, prima BLOB NOT NULL, permessi INTEGER NOT NULL,
        diff TEXT NOT NULL, verifiche TEXT NOT NULL, commit_git TEXT
    )
""",)
_NUMERI = {nome: str(i) for i, nome in enumerate(
    ("zero", "uno", "due", "tre", "quattro", "cinque", "sei", "sette", "otto", "nove"),
)}


class PromozioneRifiutata(ValueError):
    pass


@dataclass(frozen=True)
class Proposta:
    id: str
    codice: str
    scade: float
    ramo: str
    base: str
    prima: bytes
    dopo: bytes
    diff: str
    verifiche: str


def codice_conferma(testo):
    parti = testo.split()
    valore = "".join(_NUMERI.get(p, p) for p in parti)
    return valore if re.fullmatch(r"[0-9]{6}", valore) else ""


def _git(radice, *args):
    ambiente = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    ambiente["GIT_TERMINAL_PROMPT"] = "0"
    return subprocess.run(
        ["git", "-c", "core.hooksPath=/dev/null", "-c", "commit.gpgsign=false",
         "-c", "core.fsmonitor=false", "-C", str(radice), *args],
        capture_output=True, timeout=12, check=True, env=ambiente,
    ).stdout


def _sostituisci(file, contenuto, permessi):
    fd, nome = tempfile.mkstemp(prefix=".jarvis-", dir=file.parent)
    temporaneo = Path(nome)
    try:
        with os.fdopen(fd, "wb") as stream:
            os.fchmod(stream.fileno(), permessi)
            stream.write(contenuto)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporaneo, file)
    finally:
        temporaneo.unlink(missing_ok=True)


class Promozione:
    def __init__(self, radice, archivio):
        self.radice = Path(radice).expanduser().resolve() if radice else None
        self.archivio = archivio
        self._pendenti = {}
        self._blocco = threading.Lock()

    def _stato(self):
        if self.radice is None:
            raise PromozioneRifiutata("Configuri prima il repository autorizzato per Carta blu.")
        if Path(os.fsdecode(_git(self.radice, "rev-parse", "--show-toplevel").strip())).resolve() != self.radice:
            raise PromozioneRifiutata("Indichi la radice del repository autorizzato.")
        ramo = os.fsdecode(_git(self.radice, "branch", "--show-current").strip())
        if not ramo or ramo.casefold() in {"main", "master"}:
            raise PromozioneRifiutata("La promozione richiede un ramo di lavoro.")
        base = _git(self.radice, "rev-parse", "HEAD").decode().strip()
        file = self.radice / FILE_REPORT
        fd = os.open(file, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > 32768:
                raise PromozioneRifiutata("Il report deve essere un file regolare e leggibile.")
            dati = stream.read(32769)
        # Confronta il file reale con l'oggetto Git, senza invocare filtri di conversione.
        if dati != _git(self.radice, "cat-file", "blob", f"{base}:{FILE_REPORT}"):
            raise PromozioneRifiutata("Il report reale ha modifiche locali. Serve una nuova base collaudata.")
        if _git(self.radice, "diff-index", "--cached", "--name-only", base, "--", FILE_REPORT):
            raise PromozioneRifiutata("Il report ha modifiche già preparate nell'indice Git.")
        attributi = _git(self.radice, "check-attr", "filter", "working-tree-encoding", "ident", "--", FILE_REPORT)
        if any(not riga.endswith((b": unspecified", b": unset")) for riga in attributi.splitlines()):
            raise PromozioneRifiutata("Il report ha filtri Git che alterano i byte della patch.")
        return ramo, base, dati, stat.S_IMODE(info.st_mode)

    def prepara(self, esito):
        if esito.get("stato") != "riuscito" or not esito.get("originale") or not esito.get("aggiornato"):
            raise PromozioneRifiutata("Prima esegua il report di prova di Carta blu e attenda le verifiche.")
        ramo, base, prima, _ = self._stato()
        originale, aggiornato = esito["originale"], esito["aggiornato"]
        if prima != originale.encode("utf-8"):
            raise PromozioneRifiutata("Il report reale differisce dalla versione verificata nella sandbox.")
        dopo = aggiornato.encode("utf-8")
        if prima == dopo:
            raise PromozioneRifiutata("La prova ha superato i test senza produrre modifiche.")
        diff = "".join(difflib.unified_diff(
            originale.splitlines(keepends=True), aggiornato.splitlines(keepends=True),
            fromfile=f"a/{FILE_REPORT}", tofile=f"b/{FILE_REPORT}",
        ))
        proposta = Proposta(secrets.token_urlsafe(24), f"{secrets.randbelow(1000000):06d}",
                            time.monotonic() + 300, ramo, base, prima, dopo, diff, esito["dettaglio"])
        with self._blocco:
            self._pendenti = {k: p for k, p in self._pendenti.items() if p.scade > time.monotonic()}
            if len(self._pendenti) >= 16:
                del self._pendenti[next(iter(self._pendenti))]
            self._pendenti[proposta.id] = proposta
        return proposta

    def in_attesa(self):
        """C'è un'anteprima che aspetta il codice: un sì generico non deve applicarla."""
        with self._blocco:
            return any(p.scade > time.monotonic() for p in self._pendenti.values())

    def annulla(self, identita):
        with self._blocco:
            return isinstance(identita, str) and self._pendenti.pop(identita, None) is not None

    def ultimo_backup(self):
        if self.radice is None:
            return None
        with connessione(self.archivio, _SCHEMA) as db:
            return db.execute("""
                SELECT file, ramo, base, prima, commit_git
                FROM promozioni_mark_v WHERE radice = ? ORDER BY istante DESC LIMIT 1
            """, (str(self.radice),)).fetchone()

    def apply_sandbox_diff(self, identita, codice):
        if not isinstance(identita, str):
            raise PromozioneRifiutata("Apra prima l'anteprima della promozione.")
        with self._blocco:
            proposta = self._pendenti.get(identita)
            if proposta is None or proposta.scade <= time.monotonic():
                self._pendenti.pop(identita, None)
                raise PromozioneRifiutata("L'anteprima è scaduta. Ne prepari una nuova.")
            if not secrets.compare_digest(proposta.codice, codice):
                raise PromozioneRifiutata("Il codice non corrisponde all'anteprima.")
            del self._pendenti[identita]
            ramo, base, prima, permessi = self._stato()
            if (ramo, base, hashlib.sha256(prima).digest()) != (
                proposta.ramo, proposta.base, hashlib.sha256(proposta.prima).digest(),
            ):
                raise PromozioneRifiutata("Il ramo o il file è cambiato. Prepari una nuova anteprima.")
            file = self.radice / FILE_REPORT
            with connessione(self.archivio, _SCHEMA) as db:
                db.execute(
                    """INSERT INTO promozioni_mark_v
                    (id, istante, radice, file, ramo, base, prima, permessi, diff, verifiche)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (proposta.id, time.time(), str(self.radice), FILE_REPORT, ramo, base, prima,
                     permessi, proposta.diff, proposta.verifiche),
                )
            # Il backup è già impegnato su SQLite prima della prima scrittura.
            if self._stato() != (ramo, base, prima, permessi):
                raise PromozioneRifiutata("Il file è cambiato durante la preparazione.")
            _sostituisci(file, proposta.dopo, permessi)
            try:
                dopo = file.read_bytes()
                if dopo != proposta.dopo or not verifica_promossa(dopo):
                    raise PromozioneRifiutata("La verifica dopo la scrittura è fallita. Ho ripristinato il report.")
                _git(self.radice, "commit", "--only", "-m", "Applica il report verificato di Carta blu",
                     "-m", f"Jarvis-Promozione: {proposta.id}", "--", FILE_REPORT)
            except (PromozioneRifiutata, OSError, subprocess.SubprocessError):
                if (_git(self.radice, "rev-parse", "HEAD").decode().strip() == base
                        and not file.is_symlink() and file.read_bytes() == proposta.dopo):
                    _sostituisci(file, prima, permessi)
                raise
            commit = _git(self.radice, "rev-parse", "HEAD").decode().strip()
            try:
                with connessione(self.archivio, _SCHEMA) as db:
                    db.execute("UPDATE promozioni_mark_v SET commit_git = ? WHERE id = ?", (commit, proposta.id))
            except (OSError, sqlite3.Error) as errore:
                print("Conferma del registro Mark V:", type(errore).__name__, flush=True)
            return commit
