"""Etichette brevi ottenute dal testo effettivo, con elaborazione locale."""
import base64
import hashlib
from threading import Lock
import re
from .lettura_posta_wa import norm
from .allegati_wa import TIPI

_CATEGORIE = (
    (r"\bcollaudo\b", "Rapporto collaudo"),
    (r"\b(?:preventiv\w*|quotazione|offerta economica)\b", "Preventivo"),
    (r"\b(?:fattura|fatturazione)\b", "Fattura"),
    (r"\b(?:contratto|accordo sottoscritto)\b", "Contratto"),
    (r"\b(?:bolletta|consumi fatturati)\b", "Bolletta"),
    (r"\b(?:verbale|ordine del giorno)\b", "Verbale"),
    (r"\b(?:programma|calendario)\b", "Programma"),
)


_cache={}
_lock=Lock()

def etichetta(file):
    # Memorizza solo etichetta e impronta. I file sono sempre validati e spediti per intero.
    k=(file['mime'],hashlib.sha256(file['base64'].encode('ascii')).digest())
    with _lock:
        if k in _cache:return _cache[k]
    nome=_leggi_etichetta(file)
    if nome not in ('Contenuto illeggibile','Foto'):
        with _lock:
            if len(_cache)>=32:_cache.pop(next(iter(_cache)))
            _cache[k]=nome
    return nome

def _leggi_etichetta(file):
    from .ricerca_allegati import testo_allegato
    try:
        testo = norm(testo_allegato(file))
    except (ValueError, OSError, RuntimeError):
        testo = ""
    if testo:
        for pattern, nome in _CATEGORIE:
            if re.search(pattern, testo[:3500]):
                return nome
        # Identifica un nome leggibile a inizio foto, senza inferire il soggetto visivo.
        if file["mime"].startswith("image/"):
            if re.fullmatch(r"[a-z]{6,24}",testo) and testo not in {"password","passphrase","segreto","credenziali"}:
                return testo.capitalize()
            return "Testo fotografato"
        return "Documento testuale"
    if file["mime"].startswith("image/"):
        from .ocr_documenti import visivo
        try:
            categoria=visivo(base64.b64decode(file["base64"],validate=True),TIPI[file["mime"]][0])
        except (ValueError,OSError):
            categoria=""
        return categoria.capitalize() if categoria else "Foto"
    return "Contenuto illeggibile"


def _nome_generico(nome):
    if not nome:
        return True
    radice, separatore, estensione = nome.rpartition(".")
    base = radice if separatore and estensione else nome
    return bool(re.fullmatch(r"(?:[0-9]+|senza titolo(?: [0-9]+)?|untitled(?: [0-9]+)?)",norm(base)))


def nomi_per_invio(files, etichette):
    """Sceglie un nome solo per allegati generici, senza toccare i file sorgente."""
    occupati={f["nome"].casefold() for f in files if not _nome_generico(f.get("nome"))}
    risultato=[]
    for f, etichetta_file in zip(files,etichette,strict=True):
        nome=f.get("nome")
        if not _nome_generico(nome):
            risultato.append(f)
            continue
        tipo=f["mime"]
        estensione=(nome or "").rpartition(".")[2]
        if estensione.lower() not in TIPI[tipo]:
            estensione=TIPI[tipo][0]
        if etichetta_file in {"Contenuto illeggibile","Documento testuale"}:
            base="Documento"
        else:
            base=etichetta_file
        nuovo=f"{base}.{estensione}"
        numero=2
        while nuovo.casefold() in occupati:
            nuovo=f"{base} {numero}.{estensione}"
            numero+=1
        occupati.add(nuovo.casefold())
        risultato.append(dict(f,nome=nuovo))
    return risultato
