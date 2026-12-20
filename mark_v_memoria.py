"""Indice episodico locale delle fonti confermate e delle note autorizzate."""

import hashlib
import os
import re
import unicodedata
from pathlib import Path

from archivio_locale import connessione
from azioni_file import AzioneFile, _directory, _leggi
from lettura_progetti import percorso_ammesso

_DIMENSIONI = 384
_SCHEMA = ("""
    CREATE TABLE IF NOT EXISTS episodi_mark_v (
        chiave TEXT PRIMARY KEY, tipo TEXT NOT NULL, istante REAL NOT NULL, titolo TEXT NOT NULL,
        testo TEXT NOT NULL, vettore BLOB NOT NULL
    )
""",)


def _vettore(testo):
    import sqlite_vec

    normale = unicodedata.normalize("NFKC", testo.casefold())
    valori = [0.0] * _DIMENSIONI
    for parola in re.findall(r"[^\W_]{2,}", normale):
        elementi = [(parola, 2.0)]
        if len(parola) >= 5:
            elementi.extend((parola[i:i + 3], 0.35) for i in range(len(parola) - 2))
        for elemento, peso in elementi:
            hash_ = int.from_bytes(hashlib.blake2s(elemento.encode(), digest_size=4).digest(), "big")
            valori[hash_ % _DIMENSIONI] += peso
    return sqlite_vec.serialize_float32(valori)


class MemoriaEpisodica:
    def __init__(self, archivio, cartella_note):
        self.archivio = archivio
        self.cartella = Path(cartella_note).expanduser().resolve() if cartella_note else None

    def _note(self):
        if self.cartella is None:
            return None
        if not self.cartella.is_dir():
            return None
        voci = []
        with _directory(self.cartella, ()) as fd:
            for file in sorted(self.cartella.glob("*.md")):
                relativo = Path(file.name)
                if not percorso_ammesso(relativo, False):
                    continue
                try:
                    contenuto, _ = _leggi(fd, file.name, 32768)
                    if contenuto is not None:
                        modifica = os.stat(file.name, dir_fd=fd, follow_symlinks=False).st_mtime
                        chiave = hashlib.sha256(os.fsencode(file)).hexdigest()
                        voci.append((f"nota:{chiave}", "nota", modifica, file.name, contenuto.decode("utf-8")))
                except (OSError, UnicodeError, AzioneFile):
                    continue
        return voci

    def _fonti(self, db):
        tabelle = {row["name"] for row in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        if {"decisioni_progetto", "progetti"} <= tabelle:
            for riga in db.execute("""
                SELECT d.id, d.istante, d.testo, p.nome
                FROM decisioni_progetto d JOIN progetti p ON p.id = d.progetto
            """):
                yield f"decisione:{riga['id']}", "decisione", riga["istante"], riga["nome"], riga["testo"]
        if "promozioni_mark_v" in tabelle:
            for riga in db.execute("SELECT * FROM promozioni_mark_v WHERE commit_git IS NOT NULL"):
                testo = f'{riga["verifiche"]}\nCommit {riga["commit_git"]}\n{riga["diff"]}'
                yield f"patch:{riga['id']}", "patch", riga["istante"], riga["file"], testo

    def cerca(self, domanda=""):
        import sqlite_vec

        note = self._note()
        with connessione(self.archivio, _SCHEMA) as db:
            db.enable_load_extension(True)
            try:
                sqlite_vec.load(db)
            finally:
                db.enable_load_extension(False)
            precedenti = {riga["chiave"]: (riga["istante"], riga["titolo"], riga["testo"])
                          for riga in db.execute("SELECT chiave, istante, titolo, testo FROM episodi_mark_v")}
            fonti = [*self._fonti(db), *(note or ())]
            for chiave, tipo, istante, titolo, testo in fonti:
                if precedenti.get(chiave) == (istante, titolo, testo):
                    continue
                db.execute("""
                    INSERT INTO episodi_mark_v VALUES (?, ?, ?, ?, ?, ?)
                    ON CONFLICT(chiave) DO UPDATE SET istante=excluded.istante, titolo=excluded.titolo,
                    testo=excluded.testo, vettore=excluded.vettore
                """, (chiave, tipo, istante, titolo, testo, _vettore(titolo + "\n" + testo)))
            if note is not None:
                correnti = {voce[0] for voce in note}
                db.executemany("DELETE FROM episodi_mark_v WHERE chiave = ?",
                               ((k,) for k in precedenti if k.startswith("nota:") and k not in correnti))
            if not domanda:
                return db.execute("SELECT tipo, titolo, testo FROM episodi_mark_v ORDER BY istante DESC LIMIT 8").fetchall()
            return db.execute("""
                SELECT tipo, titolo, testo, vec_distance_cosine(vettore, ?) AS distanza
                FROM episodi_mark_v WHERE distanza < 0.97 ORDER BY distanza, istante DESC LIMIT 8
            """, (_vettore(domanda),)).fetchall()
