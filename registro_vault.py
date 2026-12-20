"""Registro privato delle sole scritture richieste a Jarvis. Le versioni non entrano nel vault."""

import os
import re
import secrets
import subprocess
import threading
import time
from contextlib import contextmanager
from pathlib import Path

import archivio_locale
import azioni_file as file
import diario_jarvis
import fonti_vault as f
import note_obsidian

_SCHEMA = (
    """CREATE TABLE IF NOT EXISTS operazioni_vault(
 id TEXT PRIMARY KEY, radice TEXT NOT NULL, nome TEXT NOT NULL, tipo TEXT NOT NULL,
 canale TEXT NOT NULL, istante INTEGER NOT NULL, prima BLOB, dopo BLOB, inode INTEGER,
 stato TEXT NOT NULL, origine TEXT)""",
)
_LOCK = threading.RLock()
RISERVATI = {"claude.md", "agents.md", "skill.md", "readme.md", "claude.local.md"}


def percorso(nome, cartella=False):
    nome = nome.strip().strip('«»"')
    parti = nome.split("/")
    if not 1 <= len(parti) <= 10 or any(
        not re.fullmatch(r"[\w][\w .()'’\-]{0,112}", n)
        or n.endswith((" ", "."))
        or not f._valida(n)
        or n.casefold() in {"_bozze-social", "code", "posta", "scripts", "plugins", "automazioni"}
        for n in parti
    ):
        raise ValueError("Percorso non ammesso.")
    p = Path(nome)
    if not cartella:
        if not p.suffix:
            p = p.with_suffix(".md")
        if p.suffix.lower() not in {".md", ".txt"} or p.name.casefold() in RISERVATI:
            raise ValueError(
                "Sono consentite solo note Markdown e testo. I file di configurazione sono protetti."
            )
    return p


@contextmanager
def directory(root, parti):
    # Controllare anche ogni antenato sullo stesso percorso di descrittori.
    fd = os.open(root, file._OPZIONI_DIR)
    try:
        for i in range(len(parti) + 1):
            if set(os.listdir(fd)) & f.WP:
                raise ValueError("Archivio WordPress protetto.")
            if i < len(parti):
                figlio = os.open(parti[i], file._OPZIONI_DIR, dir_fd=fd)
                os.close(fd)
                fd = figlio
        yield fd
    finally:
        os.close(fd)


def _filtra_commit(m):
    # L'eccezione vale solo nel filtro. Il testo salvato resta invariato.
    sha = m[1].lower()
    if sha.isdigit() or not diario_jarvis._RISERVATO.search(sha):
        return m[0]
    try:
        verifica = subprocess.run(
            ["git", "-C", str(Path(__file__).resolve().parent), "rev-parse",
             "--verify", "--quiet", sha + "^{commit}"],
            capture_output=True, text=True, timeout=1, check=False,
            env={**os.environ, "GIT_NO_LAZY_FETCH": "1", "GIT_TERMINAL_PROMPT": "0"},
        )
    except (OSError, subprocess.TimeoutExpired):
        return m[0]
    if verifica.returncode == 0 and verifica.stdout.startswith(sha):
        return "commit locale"
    return m[0]


def contenuto(root, testo):
    def riferimento(m):
        # Solo la data di un collegamento ad un rapporto effettivamente presente.
        p = Path("outputs/analisi-mercato", m[1] + ".md")
        try:
            if next(f._righe(root, p), None):
                return "[[" + m[2] + "]]"
        except FileNotFoundError:
            pass
        return m[0]

    if len(testo.encode()) > 32768:
        raise ValueError("Il testo supera 32 KB.")
    filtro = re.sub(r"\[\[(20\d\d-\d\d-\d\d-([a-z0-9-]{1,94}))\]\]", riferimento, testo)
    filtro = re.sub(r"(?i)\b(?:commit|sha) +([a-f0-9]{7,12})\b", _filtra_commit, filtro, count=4)
    if (
        not testo.strip()
        or "\x00" in testo
        or diario_jarvis._RISERVATO.search(filtro)
        or f.PERICOLO.search(testo)
        or re.search(r"(?i)<%|<iframe|!\[\[|javascript:|data:text|dataviewjs|obsidian://", testo)
    ):
        raise ValueError("Contenuto riservato, attivo o troppo lungo.")
    return testo.rstrip().encode() + b"\n"


def ultimo(c, root, p):
    return c.execute(
        """SELECT * FROM operazioni_vault WHERE radice=? AND nome=? AND stato='completata'
                        ORDER BY rowid DESC LIMIT 1""",
        (str(root), str(p)),
    ).fetchone()


def _registra(c, root, p, tipo, canale, prima, dopo, origine=None):
    codice = "JV-" + "".join(secrets.choice("ABCDEFGHJKLMNPQRSTUVWXYZ") for _ in range(8))
    c.execute(
        """INSERT INTO operazioni_vault VALUES(?,?,?,?,?,?,?,?,NULL,'in corso',?)""",
        (codice, str(root), str(p), tipo, canale, int(time.time()), prima, dopo, origine),
    )
    c.commit()
    return codice


def _salva(c, root, p, tipo, canale, fd, db, prima, dopo, annulla=None):
    codice = _registra(c, root, p, tipo, canale, prima, dopo, annulla)
    inode = None
    try:
        if annulla and dopo is None:
            if tipo == "cartella":
                os.rmdir(p.name, dir_fd=fd)
            else:
                if file._leggi(fd, p.name)[0] != prima:
                    raise ValueError("Il file è cambiato.")
                os.unlink(p.name, dir_fd=fd)
        else:
            if tipo == "cartella":
                os.mkdir(p.name, 0o700, dir_fd=fd)
            else:
                file._scrivi(fd, file.Modifica(0, root, p, prima, dopo), Path(db).parent / "copie-vault")
            inode = os.stat(p.name, dir_fd=fd, follow_symlinks=False).st_ino
    except (OSError, ValueError):
        c.execute("UPDATE operazioni_vault SET stato='interrotta' WHERE id=?", (codice,))
        c.commit()
        raise
    if annulla:
        c.execute("UPDATE operazioni_vault SET stato='annullata' WHERE id=?", (annulla,))
    c.execute("UPDATE operazioni_vault SET stato='completata',inode=? WHERE id=?", (inode, codice))
    return codice


def scrivi(root, db, canale, p, tipo, testo="", aggiorna=False):
    dopo = None if tipo == "cartella" else contenuto(root, testo)
    with _LOCK, archivio_locale.connessione(db, _SCHEMA) as c, directory(root, p.parts[:-1]) as fd:
        prima = None
        if tipo != "cartella":
            prima = file._leggi(fd, p.name)[0]
            if aggiorna:
                r = ultimo(c, root, p)
                if (
                    not r
                    or prima is None
                    or r["dopo"] != prima
                    or r["inode"] != os.stat(p.name, dir_fd=fd, follow_symlinks=False).st_ino
                ):
                    raise ValueError("Aggiorno solo le mie note rimaste invariate. Scelga un nuovo nome.")
            elif prima is not None:
                raise ValueError("Il documento esiste già. Scelga un altro nome.")
            dopo = note_obsidian.nota(root, p, tipo, dopo.decode(), (prima or b"").decode()).encode()
            if len(dopo) > 32768:
                raise ValueError("La nota con intestazione supera il limite di 32 KB.")
        codice = _salva(c, root, p, tipo, canale, fd, db, prima, dopo)
    return f"Ho salvato {p}. Registro {codice}. Per tornare indietro sul Mac dica «Annulla operazione {codice}»."


def annulla(root, db, codice):
    with _LOCK, archivio_locale.connessione(db, _SCHEMA) as c:
        r = c.execute(
            "SELECT * FROM operazioni_vault WHERE radice=? AND id=?", (str(root), codice)
        ).fetchone()
        if (
            not r
            or r["stato"] != "completata"
            or r["origine"]
            or ultimo(c, root, r["nome"])["id"] != codice
        ):
            raise ValueError("Operazione assente, già annullata o superata.")
        p = percorso(r["nome"], r["tipo"] == "cartella")
        with directory(root, p.parts[:-1]) as fd:
            if r["inode"] != os.stat(p.name, dir_fd=fd, follow_symlinks=False).st_ino or (
                r["tipo"] != "cartella" and file._leggi(fd, p.name)[0] != r["dopo"]
            ):
                raise ValueError("La destinazione è cambiata. Operazione interrotta.")
            _salva(c, root, p, r["tipo"], "Mac", fd, db, r["dopo"], r["prima"], codice)
    return f"Ho ripristinato la situazione precedente per {p}. La copia resta nel registro locale."


def elenco(root, db, tipo=None):
    with archivio_locale.connessione(db, _SCHEMA) as c:
        if not tipo:
            rows = c.execute(
                "SELECT id,nome,stato,canale FROM operazioni_vault WHERE radice=? ORDER BY rowid DESC LIMIT 15",
                (str(root),),
            )
            return (
                "\n".join(f"{r['id']} · {r['nome']} · {r['canale']} · {r['stato']}" for r in rows)
                or "Nessuna operazione."
            )
        return [
            r["nome"]
            for r in c.execute(
                """SELECT nome FROM operazioni_vault WHERE rowid IN
            (SELECT max(rowid) FROM operazioni_vault WHERE radice=? AND stato='completata' GROUP BY nome)
            AND inode IS NOT NULL AND (?='tutte' OR tipo=?) ORDER BY rowid DESC""",
                (str(root), tipo, tipo),
            )
        ]


def leggi(root, db, p):
    with _LOCK, archivio_locale.connessione(db, _SCHEMA) as c, directory(root, p.parts[:-1]) as fd:
        testo = file._leggi(fd, p.name)[0]
        if testo is None:
            raise ValueError("Non trovo la nota.")
        r = ultimo(c, root, p)
        if (
            not r
            or r["dopo"] != testo
            or r["inode"] != os.stat(p.name, dir_fd=fd, follow_symlinks=False).st_ino
        ):
            raise ValueError("La nota è cambiata fuori da Jarvis. Controlli il documento in Obsidian.")
        return note_obsidian.corpo(testo.decode()).strip()
