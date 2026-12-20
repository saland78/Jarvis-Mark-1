"""Unica fonte delle cartelle che Jarvis può leggere, con i nomi con cui Andrea le chiama.

Le radici autorizzate sono due: JARVIS_AREA_LETTURA e JARVIS_VAULT_LETTURA (o, in sua
assenza, JARVIS_OBSIDIAN_VAULT). JARVIS_ALIAS_LETTURA dà soltanto nomi parlati a
cartelle che stanno già dentro una radice: un alias fuori dalle radici resta negato.
La scrittura ha variabili sue (JARVIS_AREA_LAVORO, JARVIS_SCRITTURA_VAULT) e qui non entra.
"""

import errno
import os
import re
from dataclasses import dataclass
from pathlib import Path

from azioni_file import _directory
from lettura_progetti import _ESCLUDI

_RAMI_PESANTI = re.compile(r"^(?:node_modules|vendor|dist|build|__pycache__|wp-content|wp-includes|wp-admin)$", re.I)
_SISTEMA = {"scrivania": "Desktop", "download": "Downloads", "immagini": "Pictures", "musica": "Music",
            "filmati": "Movies", "libreria": "Library", "home": "", "cartella home": ""}
_APPLICAZIONI = {"applicazioni": "/Applications"}
# Come Andrea chiama le stesse cartelle: vale per il router e per lo stato.
SINONIMI = {"obsidian": "second brain", "vault": "second brain", "il mio archivio": "second brain",
            "archivio": "second brain", "i miei progetti": "progetti", "miei progetti": "progetti",
            "i documenti": "documenti", "i miei documenti": "documenti", "miei documenti": "documenti",
            "desktop": "scrivania", "downloads": "download"}
_MESSAGGI = {
    "ok": "La cartella {nome} è accessibile in sola lettura.",
    "vuota": "La cartella {nome} esiste ed è autorizzata, ma è vuota.",
    "inesistente": "La cartella {nome} non esiste su questo Mac.",
    "non_autorizzata": "La cartella {nome} esiste, ma non è tra le cartelle autorizzate alla lettura.",
    "permesso_negato": "La cartella {nome} è autorizzata, ma macOS nega il permesso di leggerla.",
    "non_configurata": "La cartella {nome} non è configurata.",
    "sconosciuta": "Non conosco una cartella chiamata {nome}.",
}


@dataclass(frozen=True)
class Esito:
    codice: str
    nome: str
    percorso: Path | None = None
    radice: Path | None = None

    @property
    def messaggio(self):
        return _MESSAGGI[self.codice].format(nome=self.nome)


def vault(env):
    return env.get("JARVIS_VAULT_LETTURA") or env.get("JARVIS_OBSIDIAN_VAULT") or None


def radici(env):
    """Le due aree storiche, nel formato atteso da fascicoli, lettura_progetti e Mark III."""
    return (
        ("Progetti clienti", env.get("JARVIS_AREA_LETTURA") or env.get("JARVIS_AREA_LAVORO")),
        ("Second Brain", vault(env)),
    )


def _risolvi(percorso):
    try:
        return Path(percorso).expanduser().resolve()
    except (OSError, RuntimeError):
        return None


def aree(env):
    """Nome parlato → percorso configurato. I nomi sono in minuscolo."""
    voci = {}
    if env.get("JARVIS_AREA_LETTURA"):
        voci["documenti"] = env["JARVIS_AREA_LETTURA"]
    if vault(env):
        voci["second brain"] = vault(env)
    for coppia in (env.get("JARVIS_ALIAS_LETTURA") or "").split(";"):
        nome, _, percorso = coppia.partition("=")
        nome = " ".join(nome.split()).casefold()
        if nome and percorso.strip():
            voci[nome] = percorso.strip()
    return voci


def nomi(env):
    return tuple(aree(env))


def _radici_autorizzate(env):
    return [r for r in (_risolvi(p) for _, p in radici(env) if p) if r is not None]


def _dentro(percorso, radice):
    return percorso == radice or radice in percorso.parents


def stato(nome, env):
    nome = " ".join(str(nome).split()).casefold()
    nome = SINONIMI.get(nome, nome)
    etichetta = nome.title() if nome != "second brain" else "Second Brain"
    configurate = aree(env)
    if nome in configurate:
        percorso = _risolvi(configurate[nome])
    elif nome in _SISTEMA:
        percorso = _risolvi(Path(os.environ.get("HOME", "~")) / _SISTEMA[nome])
    elif nome in _APPLICAZIONI:
        percorso = _risolvi(_APPLICAZIONI[nome])
    else:
        return Esito("sconosciuta", etichetta)
    if percorso is None:
        return Esito("non_configurata", etichetta)
    radice = next((r for r in _radici_autorizzate(env) if _dentro(percorso, r)), None)
    if not percorso.exists():
        return Esito("inesistente", etichetta, percorso)
    if radice is None:
        return Esito("non_autorizzata", etichetta, percorso)
    try:
        with _directory(radice, percorso.relative_to(radice).parts) as fd, os.scandir(fd) as entrate:
            visibile = any(not _ESCLUDI.search(e.name) and not e.is_symlink() for e in entrate)
    except PermissionError:
        return Esito("permesso_negato", etichetta, percorso, radice)
    except OSError as errore:
        codice = "permesso_negato" if errore.errno in (errno.EACCES, errno.EPERM) else "inesistente"
        return Esito(codice, etichetta, percorso, radice)
    return Esito("ok" if visibile else "vuota", etichetta, percorso, radice)


def _voci(fd):
    with os.scandir(fd) as entrate:
        return sorted(
            ({"nome": e.name, "tipo": "Cartella" if e.is_dir(follow_symlinks=False) else "File"}
             for e in entrate if not _ESCLUDI.search(e.name) and not e.is_symlink()),
            key=lambda r: (r["tipo"], r["nome"].casefold()),
        )


def elenca(nome, env, sotto=None):
    """Elenca una cartella autorizzata o una sua sottocartella diretta, senza seguire collegamenti."""
    esito = stato(nome, env)
    if esito.codice not in ("ok", "vuota"):
        return esito.messaggio, {"titolo": esito.nome, "stato": esito.codice}
    parti = esito.percorso.relative_to(esito.radice).parts
    titolo = esito.nome
    try:
        if sotto:
            richiesta = " ".join(str(sotto).split())
            if "/" in richiesta or richiesta in (".", "..") or _ESCLUDI.search(richiesta):
                return "Posso aprire solo una sottocartella diretta, indicata per nome.", {"titolo": titolo}
            with _directory(esito.radice, parti) as fd:
                cartelle = [v["nome"] for v in _voci(fd) if v["tipo"] == "Cartella"]
            scelta = next((c for c in cartelle if c.casefold() == richiesta.casefold()), None)
            if scelta is None:
                return f"Nella cartella {titolo} non trovo una sottocartella chiamata {richiesta}.", {"titolo": titolo}
            parti, titolo = (*parti, scelta), scelta
        with _directory(esito.radice, parti) as fd:
            elementi = _voci(fd)
    except PermissionError:
        return _MESSAGGI["permesso_negato"].format(nome=titolo), {"titolo": titolo, "stato": "permesso_negato"}
    except OSError:
        return f"Non riesco ad aprire {titolo}: la cartella non è più disponibile o è un collegamento.", {"titolo": titolo}
    cartelle = sum(1 for e in elementi if e["tipo"] == "Cartella")
    if not elementi:
        testo = f"Vedo la cartella {titolo}, ma è vuota."
    else:
        primi = ", ".join(e["nome"] for e in elementi[:5])
        testo = (f"Sì, vedo la cartella {titolo} in sola lettura: contiene {len(elementi)} elementi, "
                 f"di cui {cartelle} cartelle. Tra i primi: {primi}. Mi dica quale aprire.")
    return testo, {"titolo": titolo, "area": esito.nome, "percorso": str(Path(*parti)) if parti else ".",
                   "elementi": elementi[:40], "omessi": max(0, len(elementi) - 40), "stato": "ok"}


def ultime_note(env, quante=8, limite_cartelle=4000):
    """Le note Markdown modificate più di recente nel Second Brain: solo nomi, mai il contenuto."""
    esito = stato("second brain", env)
    if esito.codice != "ok":
        return esito.messaggio, {"titolo": "Ultime note", "stato": esito.codice}
    note, girate = [], 0
    for base, cartelle, file in os.walk(esito.percorso, followlinks=False):
        girate += 1
        if girate > limite_cartelle:
            break
        cartelle[:] = [c for c in cartelle if not _ESCLUDI.search(c) and not _RAMI_PESANTI.match(c)
                       and not os.path.islink(os.path.join(base, c))]
        for nome in file:
            if not nome.endswith(".md") or _ESCLUDI.search(nome):
                continue
            percorso = os.path.join(base, nome)
            try:
                info = os.lstat(percorso)
            except OSError:
                continue
            if not os.path.islink(percorso):
                note.append((info.st_mtime, nome, os.path.relpath(base, esito.percorso)))
    note.sort(reverse=True)
    elementi = [{"nome": n, "tipo": "Nota", "cartella": c} for _, n, c in note[:quante]]
    if not elementi:
        return "Nel Second Brain non trovo note Markdown.", {"titolo": "Ultime note", "elementi": []}
    nomi_note = ", ".join(e["nome"].removesuffix(".md") for e in elementi[:5])
    return (f"Le note modificate più di recente nel Second Brain sono: {nomi_note}.",
            {"titolo": "Ultime note", "area": "Second Brain", "elementi": elementi})


_MOTIVI = {"inesistente": "non esiste", "non_autorizzata": "fuori dalle radici autorizzate",
           "permesso_negato": "permesso di macOS negato", "non_configurata": "non configurata",
           "sconosciuta": "sconosciuta"}


def scrittura_attiva(env):
    return bool(env.get("JARVIS_AREA_LAVORO")) or env.get("JARVIS_SCRITTURA_VAULT") == "1"


def riepilogo(env):
    """Stato di ogni area configurata, per la domanda «a quali cartelle hai accesso»."""
    righe = [stato(n, env) for n in aree(env)]
    if not righe:
        return "Non ho cartelle configurate per la lettura.", {"titolo": "Cartelle autorizzate", "elementi": []}
    leggibili = [r.nome for r in righe if r.codice in ("ok", "vuota")]
    altre = [f"{r.nome}, {_MOTIVI[r.codice]}" for r in righe if r.codice not in ("ok", "vuota")]
    testo = ("Posso consultare queste aree: " + ", ".join(leggibili) + "." if leggibili
             else "Nessuna cartella configurata è leggibile in questo momento.")
    if altre:
        testo += " Non disponibili: " + "; ".join(altre) + "."
    testo += (" Per scrivere preparo sempre un'anteprima da confermare." if scrittura_attiva(env)
              else " La scrittura è disattivata.")
    if env.get("JARVIS_AREA_LAVORO"):
        testo += " La cartella di lavoro è " + Path(env["JARVIS_AREA_LAVORO"]).name + "."
    return testo, {"titolo": "Cartelle autorizzate",
                   "elementi": [{"nome": r.nome, "tipo": r.codice} for r in righe]}
