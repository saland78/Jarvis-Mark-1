"""Ricerca locale per indizi verificabili. Nessun testo o catalogo persiste su disco."""

import heapq
import os
import re
import stat
import unicodedata
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import archivio_note
import aree_lettura as aree
import azioni_file
import formati_documento
import lettura_progetti as lettura

_PROFONDITA = 8
_MAX_CARTELLE = 2400
_MAX_VOCI = 40000
_MAX_ESTRATTI = 256
_BYTE_ESTRATTO = 16384
_TESTO = {".md", ".txt", ".csv", ".rst", ".tsv"}
_FORMATI = _TESTO | formati_documento.BINARI
_IMMAGINI = {".jpg", ".jpeg", ".png", ".heic"}
_ROMA = ZoneInfo("Europe/Rome")
_RISERVATO = re.compile(
    r"segre[ti]|privat[oaie]|chiav[ei]|passphrase|bearer|auth[_-]?key|"
    r"keystore|(?:^|[-_. ])(?:otp|pin|certificat[oi]|credentials?|accessi|oauth)(?:$|[-_. ])|"
    r"[\x00-\x1f\x7f]|[\u202a-\u202e\u2066-\u2069]",
    re.I,
)
_SINGOLARE = {
    "preventivi": "preventivo",
    "accordi": "accordo",
    "fatture": "fattura",
    "contratti": "contratto",
    "proposte": "proposta",
    "offerte": "offerta",
    "riunioni": "riunione",
    "relazioni": "relazione",
    "interviste": "intervista",
    "verbali": "verbale",
    "trascrizioni": "trascrizione",
    "appunti": "appunto",
    "note": "nota",
    "ricevute": "ricevuta",
    "schede": "scheda",
    "progetti": "progetto",
    "documenti": "documento",
    "clienti": "cliente",
    "listini": "listino",
}
_ANNO = re.compile(r"(?:19|20)\d\d")
_PESI = {"nome": 10, "cartella": 6, "testo": 3, "modifica": 1}


class Risultati(list):
    """parziale segnala rami inaccessibili o limiti del budget di scansione."""

    parziale = False


def _visibile(nome):
    return nome.isprintable() and not (
        lettura._ESCLUDI.search(nome) or aree._RAMI_PESANTI.match(nome) or _RISERVATO.search(nome)
    )


def _diario(parti):
    return any(a.casefold() == "workspace" and b.casefold() == "jarvis" for a, b in zip(parti, parti[1:]))


def ammesso(percorso, *, immagini=False):
    p = Path(percorso)
    return (
        str(p).isprintable()
        and p.suffix.lower() in (_FORMATI | _IMMAGINI if immagini else _FORMATI)
        and lettura.percorso_ammesso(p, immagini and p.suffix.lower() in _IMMAGINI)
        and len(p.parts) <= _PROFONDITA + 1
        and not _diario(p.parts)
        and all(_visibile(x) for x in p.parts)
    )


def _token(testo):
    testo = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", testo)
    testo = testo.casefold()
    if not testo.isascii():
        testo = "".join(c for c in unicodedata.normalize("NFD", testo) if not unicodedata.combining(c))
    return [_SINGOLARE.get(t, t) for t in re.findall(r"[^\W\d_]+|\d+", testo)]


def _indizi(testo, chiavi):
    # Nomi commerciali composti, anche quando il file omette gli spazi.
    parole = _token(testo)
    sequenza = set(parole)
    sequenza.update(a + b for a, b in zip(parole, parole[1:]) if (a + b).isalpha() and len(a + b) >= 6)
    for k in parole:
        if len(k) >= 6 and k.isalpha() and k not in chiavi:
            for i in range(2, len(k) - 1):
                if k[:i] in chiavi and k[i:] in chiavi:
                    sequenza.update((k[:i], k[i:]))
    return sequenza


def _firma(info):
    return [info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns]


def _estratto(radice, p, firma):
    # Nuova verifica di ogni componente anche tra classificazione e lettura.
    with azioni_file._directory(radice, p.parts[:-1]) as fd:
        f = os.open(p.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
        with os.fdopen(f, "rb") as file:
            st = os.fstat(f)
            if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1 or _firma(st) != firma:
                raise OSError("Documento cambiato")
            dati = file.read(_BYTE_ESTRATTO)
            if _firma(os.fstat(f)) != firma:
                raise OSError("Documento cambiato")
    s = dati.decode("utf-8", errors="ignore")
    if "\0" in s or archivio_note._PRIVATO.search(s):
        return set()
    return set(_token(s))


def _visita(radice, annidate, chiavi, risultati, formati):
    # Il limite si applica per radice. Anteporre le cartelle coerenti e i fascicoli.
    coda = [(0, 0, ())]
    viste = voci = 0
    while coda:
        if viste >= _MAX_CARTELLE:
            risultati.parziale = True
            return
        _, livello, parti = heapq.heappop(coda)
        viste += 1
        cartelle = _indizi(" ".join(parti), chiavi)
        try:
            with azioni_file._directory(radice, parti) as fd, os.scandir(fd) as entrate:
                for e in entrate:
                    voci += 1
                    if voci > _MAX_VOCI:
                        risultati.parziale = True
                        return
                    if not _visibile(e.name) or e.is_symlink():
                        continue
                    if e.is_dir(follow_symlinks=False):
                        sotto = (*parti, e.name)
                        if radice.joinpath(*sotto) in annidate or _diario(sotto):
                            continue
                        if livello >= _PROFONDITA:
                            risultati.parziale = True
                            continue
                        indizi = set(_token(" ".join(sotto)))
                        priorita = len(indizi & chiavi) * 2 + bool(
                            indizi & {"projects", "cliente", "prospect"}
                        )
                        heapq.heappush(coda, (-priorita, livello + 1, sotto))
                    elif (
                        e.is_file(follow_symlinks=False) and os.path.splitext(e.name)[1].lower() in formati
                    ):
                        p = Path(*parti, e.name)
                        try:
                            info = e.stat(follow_symlinks=False)
                        except OSError:
                            risultati.parziale = True
                            continue
                        massimo = (
                            azioni_file._LIMITE_LETTURA
                            if p.suffix.lower() in _TESTO
                            else formati_documento.MAX_FILE
                        )
                        if stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size <= massimo:
                            yield p, info, cartelle
        except OSError:
            risultati.parziale = True


def _valuta(area, root, annidate, chiavi, risultati, formati):
    def aggiungi(p, info, indizi):
        punti = {k: 0 for k in _PESI}
        for fonte in indizi.values():
            punti[fonte] += _PESI[fonte]
        risultati.append(
            dict(
                area=area,
                relativo=str(p),
                nome=p.name,
                mtime=info.st_mtime,
                firma=_firma(info),
                punteggio=sum(punti.values()),
                punti=punti,
                motivi=[f"{fonte} · {k}" for k, fonte in sorted(indizi.items())],
            )
        )

    estratti = []
    for p, info, cartelle in _visita(root, annidate, chiavi, risultati, formati):
        nome = _indizi(p.name, chiavi)
        indizi = {}
        for k in chiavi:
            if k in nome:
                indizi[k] = "nome"
            elif _ANNO.fullmatch(k) and any(_ANNO.fullmatch(t) for t in nome):
                break  # l'anno nel nome prevale anche sulla data di un ripristino
            elif k in cartelle:
                indizi[k] = "cartella"
            elif _ANNO.fullmatch(k) and not any(_ANNO.fullmatch(t) for t in cartelle):
                if str(datetime.fromtimestamp(info.st_mtime, _ROMA).year) == k:
                    indizi[k] = "modifica"
        else:
            if len(indizi) == len(chiavi) and "modifica" not in indizi.values():
                aggiungi(p, info, indizi)
            elif p.suffix.lower() in _TESTO:
                estratti.append((sum(_PESI[f] for f in indizi.values()), info.st_mtime, p, info, indizi))
            elif len(indizi) == len(chiavi):
                aggiungi(p, info, indizi)

    for i, (_, _, p, info, indizi) in enumerate(sorted(estratti, reverse=True)):
        if i >= _MAX_ESTRATTI:
            risultati.parziale = True
        else:
            try:
                testo = _estratto(root, p, _firma(info))
            except OSError:
                risultati.parziale = True
                continue
            for k in chiavi & testo:
                if indizi.get(k) in (None, "modifica"):
                    indizi[k] = "testo"
        if len(indizi) == len(chiavi):
            aggiungi(p, info, indizi)


def cerca(env, termini, *, limite=10, area=None, modificati=None, immagini=False):
    """Tutte le parole richieste devono corrispondere. Il contenuto è solo un indizio secondario."""
    risultati = Risultati()
    if isinstance(termini, str):
        termini = [termini]
    if (
        not termini
        or len(termini) > 30
        or limite <= 0
        or any(not isinstance(t, str) or len(t) > 200 or re.search(r"\.\.|[/\\\x00]", t) for t in termini)
    ):
        return risultati
    chiavi = set(_token(" ".join(termini)))
    if not chiavi or len(chiavi) > 20:
        return risultati
    radici = {}
    for nome, config in reversed(aree.radici(env)):
        if not config:
            continue
        try:
            root = Path(config).expanduser()
            if root.is_symlink() or not root.is_absolute():
                risultati.parziale = True
                continue
            root = root.resolve(strict=True)
        except (OSError, RuntimeError):
            risultati.parziale = True
            continue
        radici.setdefault(root, nome)
    for root, nome in radici.items():
        if area is None or nome == area:
            _valuta(nome, root, set(radici) - {root}, chiavi, risultati,
                    _FORMATI | _IMMAGINI if immagini else _FORMATI)
    if modificati is not None:
        inizio, fine = modificati
        risultati[:] = [r for r in risultati if inizio <= r["mtime"] < fine]
    risultati.sort(key=lambda r: (-r["punteggio"], -r["mtime"], r["area"], r["relativo"]))
    del risultati[limite:]
    return risultati
