"""Consulta cartelle e file testuali nelle posizioni abilitate sul Mac."""

import os
import re
import unicodedata
from pathlib import Path

from azioni_file import AzioneFile, _directory, _leggi_documento, _estrai, _SUFFISSI


_INIZIO = r"^(?:(?:ciao|buongiorno|buonasera)[,\s]+)?(?:(?:jarvis|giarvis)(?:\s+ragiona)?[,:\s]+)?"
_NOME_VAULT = r"(?:secondo?\s*(?:brain|brein|bren)|sei\s+con\s+brain|secondo\s+(?:cervello|britney)|vault|obsidian|banca dati)"
_OGGETTO = r"(?:(?:la|una|il|un|i)\s+)?(?P<tipo>cartella|file|documento|nota)\s+(?P<nome>[^?!\n]+?)[.?!]*$"
_COMANDO = re.compile(
    _INIZIO +
    r"(?:(?:mi )?(?:puoi|può|vuoi|vuole|potresti|riesci a|riesce a)\s+)?(?:leggi|leggere|consulta|consultare|apri|aprire|"
    r"mostrami|mostrare|elenca|elencare|cerca|cercare|trova|trovare)\s+" + _OGGETTO, re.I,
)
_CONSULTA = r"(?:(?:puoi|vuoi|potresti)\s+)?(?:verifica(?:re)?|controlla(?:re)?|consulta(?:re)?|apri(?:re)?|leggi|leggere|mostrami|accedi|accedere)"
_VAULT = re.compile(
    _INIZIO + _CONSULTA + r"\s+(?:(?:al|nel|il)\s+)?(?:mio\s+)?"
    + _NOME_VAULT + r"[.!?]*$", re.I,
)
_CERCA_NEL_VAULT = re.compile(
    _INIZIO + rf"(?:{_CONSULTA}\s+(?:(?:il|nel)\s+)?(?:mio\s+)?{_NOME_VAULT}"
    rf"\s*[,;]?\s+(?:(?:e\s+|poi\s+|e poi\s+))?(?:cerca|trova|apri|leggi)"
    rf"|(?:cerca|trova|apri|leggi)\s+(?:nel|in)\s+(?:mio\s+)?{_NOME_VAULT})\s+" + _OGGETTO, re.I,
)
_SCOPE_VAULT = re.compile(
    rf"\b(?:nel|in|il)\s+(?:mio\s+)?{_NOME_VAULT}\b", re.I,
)
_AREE = re.compile(
    _INIZIO + rf"(?:{_CONSULTA}|voglio che (?:tu )?acceda)\s+"
    r"(?:(?:al|alle|il|le)\s+)?(?:(?:mio|mie)\s+)?"
    r"(?:(?:database|archivio)\s+(?:di\s+)?)?(?:cartelle e progetti|progetti e cartelle|cartelle|progetti)[.!?]*$", re.I,
)
_ESCLUDI = re.compile(r"^(?:\.|node_modules$|vendor$|dist$|build$)|(?:password|secret|credenzial|token|keychain|api[ _-]?key|^copie-file$)", re.I)
_AREA = re.compile(rf"\s+(nei progetti|nel progetto|(?:nel|in)\s+(?:mio\s+)?{_NOME_VAULT})$", re.I)
_COMUNI = {"cartella", "documento", "prova", "dati", "progetto", "testo", "quella", "questo", "leggere"}


def _norm(testo):
    testo = unicodedata.normalize("NFD", testo.casefold())
    return re.sub(r"[^a-z0-9]", "", testo)


def altre_radici(radici, root):
    """Un'area annidata in un'altra (il vault dentro Documenti) si visita una volta sola, dalla sua radice."""
    return {Path(a).expanduser().resolve() for _, a in radici if a} - {root}


def _piste(radici, *, cartella):
    for etichetta, area in radici:
        if not area:
            continue
        root = Path(area).expanduser().resolve()
        annidate = altre_radici(radici, root)
        girate = 0
        for base, directories, file in os.walk(root, followlinks=False):
            girate += 1
            if girate > 2400:
                break
            percorso = Path(base)
            directories[:] = sorted(n for n in directories if not _ESCLUDI.search(n)
                                    and not (percorso / n).is_symlink() and percorso / n not in annidate)
            if len(percorso.relative_to(root).parts) >= 5:
                directories.clear()
            nomi = directories if cartella else sorted(file)
            for nome in nomi:
                destinazione = percorso / nome
                if (_ESCLUDI.search(nome) or destinazione.is_symlink()
                        or (not cartella and destinazione.suffix.lower() not in _SUFFISSI)):
                    continue
                yield etichetta, root, destinazione.relative_to(root)


def _scegli(piste, nome, cartella):
    preciso, parziale = [], []
    chiave = _norm(nome)
    if len(chiave) < 3:
        return False, []
    parole = [_norm(n) for n in re.findall(r"new\s*tech|[\w-]{5,}", nome, re.I) if _norm(n) not in _COMUNI]
    for voce in piste:
        percorso = voce[2]
        candidati = {_norm(percorso.name), _norm(str(percorso))}
        if not cartella:
            candidati.add(_norm(percorso.stem))
        if chiave in candidati:
            preciso.append(voce)
        elif any(len(p) >= 4 and p in _norm(percorso.name) for p in parole):
            parziale.append(voce)
    return bool(preciso), preciso or parziale[:8]


def rispondi(testo, radici):
    testo = testo.strip()
    comando_vault = _CERCA_NEL_VAULT.fullmatch(testo)
    comando = comando_vault or _COMANDO.fullmatch(testo)
    if comando and not comando_vault and not _SCOPE_VAULT.search(testo) and re.search(
        r"\b(?:in rete|sul web|su internet)\b", testo, re.I,
    ):
        return None
    if comando is None:
        if _VAULT.fullmatch(testo):
            singola = [voce for voce in radici if voce[0] == "Second Brain"]
            return _riepilogo_aree(singola, "Second Brain")
        if _AREE.fullmatch(testo):
            return _riepilogo_aree(radici, "Cartelle abilitate")
        if _SCOPE_VAULT.search(testo) and re.search(r"\b(?:cerca|trova|apri|leggi)\b.*\b(?:cartella|documento|file|nota)\b", testo, re.I):
            return "Ho capito che devo cercare nel Second Brain. Mi ripeta il nome della cartella o del documento.", {}
        return None
    nome = comando["nome"].strip(' "\u201c\u201d')
    vincolo = _AREA.search(nome)
    if vincolo:
        nome = nome[:vincolo.start()].strip(' "\u201c\u201d')
        progetti = vincolo[1].casefold() in {"nei progetti", "nel progetto"}
        radici = [voce for voce in radici if (voce[0] == "Progetti clienti") == progetti]
    if comando_vault:
        radici = [voce for voce in radici if voce[0] == "Second Brain"]
    cartella = comando["tipo"].casefold() == "cartella"
    if comando_vault and cartella and _norm(nome) in {"newte", "newtek"}:
        nome = "New Tech"
    nome = re.sub(r"\s+punto\s+emme\s+di$", ".md", nome, flags=re.I)
    if any(p == ".." for p in nome.split("/")) or nome.startswith(("/", "~")):
        return "Mi indichi il nome della cartella o del file nell'area di lavoro abilitata.", {}
    precisa, scelte = _scegli(_piste(radici, cartella=cartella), nome, cartella)
    if not scelte:
        if comando_vault or (vincolo and not progetti):
            return "Non trovo quel nome nel Second Brain. Può ripetere il nome esatto?", {}
        return "Non trovo quel nome nelle cartelle abilitate sul Mac. Può ripetere il nome esatto?", {}
    if not precisa or len(scelte) > 1:
        opzioni = [{"nome": p.name, "area": label, "percorso": str(p)} for label, _, p in scelte]
        return "Ho trovato corrispondenze sul Mac. Sul pannello può vedere i nomi esatti. Quale devo aprire?", {
            "titolo": "Scegli una corrispondenza", "opzioni": opzioni,
        }
    return apri(scelte[0], cartella)


_INTESTAZIONE = re.compile(r"\A---\r?\n(.*?)\r?\n---\r?\n", re.S)


def presenta(percorso, testo, parole_max=70):
    """Cosa dire a voce di un documento: titolo, stato e riassunto dall'intestazione della nota.
    Tutto in locale: il contenuto non esce dal Mac."""
    campi = {}
    intestazione = _INTESTAZIONE.match(testo)
    for riga in (intestazione[1].splitlines() if intestazione else ()):
        chiave, separatore, valore = riga.partition(":")
        if separatore and chiave in ("title", "status", "summary") and valore.strip():
            campi[chiave] = valore.strip().strip("\"'")
    nome = " ".join(p for p in re.split(r"[-_\s]+", percorso.stem) if p)
    frase = f"Ho aperto «{campi.get('title') or nome}»" + (f", stato {campi['status']}." if "status" in campi else ".")
    riassunto = campi.get("summary", "")
    if not riassunto:
        return frase + " Il testo è sul pannello."
    parole = riassunto.split()
    if len(parole) > parole_max:
        riassunto = " ".join(parole[:parole_max])
        riassunto = riassunto[:riassunto.rfind(".") + 1] or riassunto + "…"
    return frase + " " + riassunto


def percorso_ammesso(percorso, cartella):
    return (
        not percorso.is_absolute()
        and bool(percorso.parts)
        and not any(parte == ".." or _ESCLUDI.search(parte) for parte in percorso.parts)
        and (cartella or percorso.suffix.lower() in _SUFFISSI)
    )


def dati_documento(voce):
    """Documento completo per analisi locali, con gli stessi limiti e permessi del lettore."""
    _, root, percorso = voce
    if not percorso_ammesso(percorso, False):
        return None
    with _directory(root, percorso.parts[:-1]) as fd:
        dati, _ = _leggi_documento(fd, percorso.name)
    return dati


def apri(voce, cartella):
    """Apre solo una voce ricavata dalla scansione del Mac, senza seguire link."""
    etichetta, root, percorso = voce
    try:
        if cartella:
            with _directory(root, percorso.parts) as fd:
                with os.scandir(fd) as entrate:
                    contenuti = sorted(
                        ({"nome": e.name, "tipo": "Cartella" if e.is_dir(follow_symlinks=False) else "File"}
                         for e in entrate if not _ESCLUDI.search(e.name) and not e.is_symlink()),
                        key=lambda r: (r["tipo"], r["nome"].casefold()),
                    )
            return f"Ho aperto la cartella sul Mac. Contiene {len(contenuti)} elementi visibili. Mi dica quale documento leggere.", {
                "titolo": percorso.name, "area": etichetta, "percorso": str(percorso), "elementi": contenuti[:30],
                "omessi": max(0, len(contenuti) - 30),
                "_consultazione": ("cartella", str(root)),
            }
        dati = dati_documento(voce)
        if dati is None:
            return "Il documento non è più disponibile al percorso indicato.", {}
        testo = _estrai(percorso.suffix.lower(), dati)
        return presenta(percorso, testo), {
            "titolo": percorso.name, "area": etichetta, "percorso": str(percorso),
            "testo": testo[:5500], "estratto": len(testo) > 5500,
            "_consultazione": ("documento", str(root)),
        }
    except (OSError, UnicodeError, AzioneFile):
        return "Ho trovato il nome, ma il Mac non ha restituito un documento leggibile con i permessi attuali.", {}


def _riepilogo_aree(radici, titolo):
    voci, accessibili = [], []
    for etichetta, area in radici:
        if not area:
            continue
        try:
            root = Path(area).expanduser().resolve(strict=True)
            with _directory(root, ()) as fd:
                with os.scandir(fd) as entrate:
                    sottocartelle = sorted(
                        (e.name for e in entrate if not _ESCLUDI.search(e.name) and e.is_dir(follow_symlinks=False)),
                        key=str.casefold,
                    )
        except OSError:
            continue
        accessibili.append(etichetta)
        voci.extend({"nome": nome, "area": etichetta, "percorso": nome} for nome in sottocartelle[:8])
    if not accessibili:
        return "Non trovo una cartella abilitata e leggibile per questa richiesta sul Mac.", {"titolo": titolo}
    if titolo == "Second Brain":
        risposta = "Ho verificato l'accesso al suo archivio di appunti sul Mac. Quale argomento o cartella vuole consultare?"
    else:
        risposta = "Ho verificato le cartelle abilitate sul Mac. Ho aperto l'elenco sul pannello. Quale progetto vuole consultare?"
    return risposta, {"titolo": titolo, "opzioni": voci}
