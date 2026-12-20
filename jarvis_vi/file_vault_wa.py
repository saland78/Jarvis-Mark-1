"""Accesso in sola lettura al Second Brain configurato per la chat personale."""
import base64
import os
from pathlib import Path
import time

import aree_lettura
from impostazioni import env
from . import ricerca_allegati as r

_TIPI = {**r._TIPI, ".md": "text/plain"}
_STOP = r._IGNORA | r._CONNETTIVI | set(
    "second brain secondo cervello banca dati mio mia vault obsidian nota inviarmelo "
    "girami passami spediscimi qui qua chat inviamelo mandamelo mandamela inoltrami".split())


def radice() -> Path:
    valore = aree_lettura.vault(env)
    p = Path(valore or "").expanduser()
    if not p.is_absolute() or p in (Path("/"), Path.home()) or ".." in p.parts:
        raise PermissionError("Second Brain non configurato")
    return p


def cerca(frase: str) -> list[Path]:
    parole = set(r._parole(frase))
    formati = parole & {e[1:] for e in _TIPI}
    chiavi = parole - _STOP - formati
    if not chiavi:
        return []
    root = radice()
    os.close(r._directory(root))
    fine = time.monotonic() + 8
    esatti, altri = [], []
    def errore(exc):
        raise exc
    for base, dirs, files in os.walk(root, onerror=errore, followlinks=False):
        if time.monotonic() >= fine:
            raise TimeoutError("Ricerca nel Second Brain incompleta")
        dirs[:] = [d for d in dirs if r._ammesso(d) and
                   r._locale(os.lstat(os.path.join(base, d)))]
        for nome in files:
            ext = os.path.splitext(nome)[1].lower()
            if ext not in _TIPI or (formati and ext[1:] not in formati):
                continue
            termini = set(r._parole(nome[:-len(ext)])) - _STOP
            if not chiavi <= termini or not r._ammesso(nome):
                continue
            p = Path(base) / nome
            if r._regolare(p.lstat()):
                (esatti if chiavi == termini else altri).append(p)
    return sorted(esatti or altri)


def carica(path) -> dict:
    p = Path(path)
    root = radice()
    if p == root or not p.is_relative_to(root) or not all(map(r._ammesso, p.relative_to(root).parts)):
        raise PermissionError("Percorso non autorizzato")
    ext = p.suffix.lower()
    if ext not in _TIPI:
        raise ValueError("Formato non supportato")
    mime = _TIPI[ext]
    r.allegati._nome(p.name, mime)
    fd = r._directory(p.parent)
    try:
        prima = os.stat(p.name, dir_fd=fd, follow_symlinks=False)
        if not r._regolare(prima):
            raise PermissionError("File non disponibile")
        with os.fdopen(os.open(p.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd), "rb") as f:
            if not os.path.samestat(prima, os.fstat(f.fileno())):
                raise PermissionError("File sostituito")
            raw = f.read(r.allegati.LIMITE + 1)
            dopo = os.fstat(f.fileno())
            if not r._regolare(dopo) or len(raw) != prima.st_size or dopo.st_mtime_ns != prima.st_mtime_ns:
                raise ValueError("File modificato durante la lettura")
    finally:
        os.close(fd)
    r.allegati._valida(raw, mime)
    if ext in (".pdf", ".docx", ".txt", ".md"):
        r._testo(p.with_suffix(".txt") if ext == ".md" else p, raw)
    return dict(nome=p.name, mime=mime, base64=base64.b64encode(raw).decode("ascii"))
