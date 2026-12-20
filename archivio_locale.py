"""Apre il database privato di Mark III con una transazione per operazione."""

import os
import sqlite3
import stat
from contextlib import closing, contextmanager
from pathlib import Path

PERCORSO = Path.home() / "Library/Application Support/AndreaDesign/Jarvis Base/consultazioni.sqlite3"
ERRORI = (OSError, sqlite3.Error)


@contextmanager
def connessione(destinazione, schema):
    percorso = Path(destinazione).expanduser()
    percorso.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    fd = os.open(percorso, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_nlink != 1:
            raise PermissionError("Il database deve appartenere all'utente del Mac.")
        if stat.S_IMODE(info.st_mode) != 0o600:
            os.fchmod(fd, 0o600)
    finally:
        os.close(fd)
    with closing(sqlite3.connect(percorso, timeout=2)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA secure_delete = ON")
        db.execute("PRAGMA foreign_keys = ON")
        for istruzione in schema:
            db.execute(istruzione)
        yield db
