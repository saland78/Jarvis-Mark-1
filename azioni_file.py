"""Lettura e scrittura con anteprima nelle cartelle abilitate."""

import formati_documento as formati
import os
import re
import secrets
import stat
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path


_INIZIO = r"^(?:(?:jarvis|giarvis|gervis)[,\s]+)?(?:per favore )?"
_DOVE = (r"(?P<dove>in obsidian|su obsidian|nel secondo cervello|nel (?:mio )?(?:secondo? brain|vault)|negli appunti|"
         r"nel progetto|nella cartella di lavoro|nei documenti|in documenti|nella cartella documenti)")
_COMANDO = re.compile(
    _INIZIO + r"(?P<azione>crea|aggiorna|modifica|sostituisci|aggiungi alla|aggiungi al|aggiungi a)\s+"
    r"(?:(?:una |un |la |il )?(?P<tipo>nota|file|documento)\s+)?(?P<nome>[^\r\n]+?)\s+" + _DOVE +
    r"\s*[,.:]?\s*(?P<modo>seguendo queste istruzioni|con queste istruzioni|con(?:(?: il)? testo)?|testo)"
    r"\b\s*:?\s*(?P<testo>.+)$", re.I | re.S,
)
_CARTELLA = re.compile(_INIZIO + r"crea (?:una |la )?cartella (?P<nome>.+?) " + _DOVE + r"[.!]?", re.I)
_LETTURA = re.compile(_INIZIO + r"(?:leggi|apri|mostrami) (?:il )?(?:file |documento |nota )?(?P<nome>.+?) "
                      + _DOVE + r"[.!?]?", re.I)
_APERTURA = re.compile(_INIZIO + r"(?:crea|aggiorna|modifica|sostituisci|aggiungi alla|aggiungi al|aggiungi a)\s+"
                      r"(?:(?:una |un |la |il )?(?:nota|file|documento|cartella))\b", re.I)
_TESTI = {".md", ".txt", ".json", ".csv", ".yaml", ".yml", ".py", ".js", ".ts", ".html", ".css"}
_TESTI |= {".xml", ".tsv", ".tex", ".rst", ".log", ".toml", ".sql", ".swift", ".java"}
_SUFFISSI = _TESTI | formati.BINARI
_RISERVATO = re.compile(r"password|secret|credenzial|token|keychain|api[ _-]?key|^copie-file$|^node_modules$", re.I)
_LIMITE = 32768                 # scrittura e modifica
_LIMITE_LETTURA = 1024 * 1024   # sola lettura: note lunghe come i preventivi (41 KB)
_OPZIONI_DIR = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
_IN_ATTESA = {}
_SERIALIZZA = threading.Lock()


class AzioneFile(ValueError):
    pass


@dataclass(frozen=True)
class Modifica:
    scadenza: float
    radice: Path
    relativo: Path
    prima: bytes | None
    dopo: bytes | None


@contextmanager
def _directory(radice, parti):
    fd = os.open(radice, _OPZIONI_DIR)
    try:
        for nome in parti:
            prossimo = os.open(nome, _OPZIONI_DIR, dir_fd=fd)
            os.close(fd)
            fd = prossimo
        yield fd
    finally:
        os.close(fd)


def _leggi(fd, nome, limite=_LIMITE, *, binario=False):
    try:
        riferimento = os.open(nome, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
    except FileNotFoundError:
        return None, None
    with os.fdopen(riferimento, "rb") as file:
        info = os.fstat(file.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > limite:
            raise AzioneFile("Posso lavorare solo su un singolo file di testo di dimensioni contenute.")
        dati = file.read(limite + 1)
        if len(dati) > limite or (not binario and b"\0" in dati):
            raise AzioneFile("Il file supera il limite previsto per i documenti di testo.")
        if not binario:
            dati.decode("utf-8")
        return dati, stat.S_IMODE(info.st_mode) & 0o777


# La dettatura spesso fonde "con testo" e perde la barra tra cartella e nome.
# Si corregge solo l'intestazione di un comando di creazione, mai il contenuto.
_DETTA_FILE = re.compile(
    _INIZIO + r"crea(?:mi)? (?:(?:il|un) )?(?:(?:file|film|documento) )?"
    r"(?P<nome>[^\r\n]{1,250}?) (?:nei documenti|in documenti|nella cartella (?P<dir>[^\r\n]{1,150}?))"
    r"\s*[,.:]?\s*(?:contesto|con (?:il )?testo|testo)\b\s*:?\s*(?P<corpo>.+)", re.I | re.S)
_ESTENSIONI = {"doxa": "docx", "docs": "docx", "dox": "docx", "doc x": "docx", "docx": "docx",
               "doc ics": "docx", "emme di": "md", "ti ics ti": "txt",
               "pi di effe": "pdf", "word": "docx"}
_PUNTO = re.compile(r"\s+punto\s+([\w ]+)$", re.I)


def _nome_dettato(nome, radice, *, deduci=False):
    est = _PUNTO.search(nome)
    if not est:
        return nome
    sigla = est[1].casefold()
    suffisso = "." + _ESTENSIONI.get(sigla, sigla)
    if suffisso not in _SUFFISSI:
        raise AzioneFile("Non riconosco l’estensione. Dica «documento Word» oppure scriva il nome completo.")
    base = re.sub(r"\s+(?:barra|slash)\s+", "/", nome[:est.start()], flags=re.I)
    if deduci and "/" not in base and " " in base:
        # Una cartella esistente è solo un suggerimento per l'anteprima.
        with _directory(radice, ()) as fd, os.scandir(fd) as entrate:
            cartelle = [e.name for e in entrate if not e.name.startswith(".") and
                        base.casefold().startswith(e.name.casefold() + " ") and e.is_dir(follow_symlinks=False)]
        if len(cartelle) > 1:
            raise AzioneFile("Più cartelle corrispondono. Dica «barra» tra la cartella e il nome del file.")
        if cartelle:
            cartella = cartelle[0]
            base = cartella + "/" + base[len(cartella):].strip()
    return base + suffisso


def _creazione_dettata(testo):
    detto = _DETTA_FILE.fullmatch(testo)
    if not detto:
        return testo
    nome = detto["nome"]
    if nome.casefold().startswith("word ") and not Path(nome).suffix and not _PUNTO.search(nome):
        nome = nome[5:].strip() + ".docx"
    elif not _PUNTO.search(nome):
        return testo
    cartella = detto["dir"]
    if cartella and cartella.casefold() not in ("documenti", "di lavoro"):
        nome = cartella + "/" + nome
    return f'crea il file {nome} nei documenti con testo {detto["corpo"]}'


def _percorso(comando, lavoro, archivio, protette=()):
    privato = comando["dove"].lower() in {"nel secondo cervello", "negli appunti"} or bool(
        re.search(r"brain|vault|obsidian", comando["dove"], re.I))
    radice = archivio if privato else lavoro
    if not radice:
        raise AzioneFile("Questa cartella non è abilitata per l’operazione richiesta.")
    radice = Path(radice).expanduser().resolve(strict=True)
    nome = comando["nome"].strip(' "“”«»')
    if comando.re is not _CARTELLA:
        nome = _nome_dettato(nome, radice, deduci=comando.re is _COMANDO and
                             comando["azione"].lower() == "crea" and not privato)
    parti = nome.split("/")
    if len(parti) > 10 or any(not re.fullmatch(r"[\w][\w .()'’-]{0,150}", p) or p.endswith((" ", "."))
                              or _RISERVATO.search(p) for p in parti):
        raise AzioneFile("Mi serve un nome relativo, senza percorsi di sistema o file riservati.")
    relativo = Path(nome)
    percorso = radice / relativo
    for area in protette:
        if not area:
            continue
        riservata = Path(area).resolve()
        if any(str(x).casefold() == str(riservata).casefold()
               or (x.exists() and riservata.exists() and x.samefile(riservata)) for x in percorso.parents):
            raise AzioneFile("Questa area è protetta. Per gli appunti usi il comando dedicato al Second Brain.")
    return radice, relativo, privato


def _estrai(tipo, dati):
    try:
        return formati.leggi(tipo, dati)
    except ValueError as e:
        if type(e) is ValueError:
            raise AzioneFile(str(e)) from e
        raise AzioneFile("Il documento non è leggibile in questo formato.") from e
    except Exception as e:
        raise AzioneFile("Impossibile leggere il documento. Verifichi il formato e la protezione.") from e


def _leggi_documento(fd, nome):
    tipo = Path(nome).suffix.lower()
    if tipo not in _SUFFISSI:
        raise AzioneFile("Formato non supportato. Non ho aperto o modificato il documento.")
    return _leggi(fd, nome, formati.MAX_FILE if tipo in formati.BINARI else _LIMITE_LETTURA,
                  binario=tipo in formati.BINARI)


def consulta(testo, lavoro, archivio):
    comando = _LETTURA.fullmatch(testo.strip())
    if not comando or not re.search(r"(?:\.[\w]{1,8}| punto \w+)[»”\"]?$", comando["nome"], re.I):
        return None
    radice, relativo, privato = _percorso(comando, lavoro, archivio)
    with _directory(radice, relativo.parts[:-1]) as fd:
        dati, _ = _leggi_documento(fd, relativo.name)
    if dati is None:
        raise AzioneFile("Non trovo il file nella cartella indicata.")
    contenuto = _estrai(relativo.suffix.lower(), dati)
    return "Ho aperto il documento nel pannello.", {"pannello": "lettura", "dati_pannello": {
        "area": "Second Brain" if privato else "Progetti clienti", "percorso": str(relativo),
        "_consultazione": ("documento", str(radice)),
        "titolo": relativo.name, "testo": contenuto[:formati.MAX_TESTO], "estratto": len(contenuto) > formati.MAX_TESTO}}


def proponi(testo, lavoro, archivio, genera=None, *, protette=(), vault_lettura=None):
    testo = _creazione_dettata(testo.strip())
    if re.match(_INIZIO + r"(?:modifica|aggiorna) ", testo, re.I):
        testo = re.sub(_DOVE + r"[,.:]?\s+sostituisci\s+", r"\g<dove> con testo sostituisci ", testo, count=1, flags=re.I)
    comando = _COMANDO.fullmatch(testo) or _CARTELLA.fullmatch(testo)
    if comando is None:
        if _APERTURA.match(testo.strip()) or (
                re.match(_INIZIO + r"crea(?:mi)? ", testo, re.I) and re.search(r"\bpunto \w+ (?:nei|in) documenti\b", testo, re.I)):
            raise AzioneFile("Dica per esempio «Crea il file Piano.txt nei Documenti con testo Prova».")
        return None
    radice, relativo, privato = _percorso(comando, lavoro, archivio, protette)
    if not privato and vault_lettura:
        vault = Path(vault_lettura).expanduser().resolve()
        if vault == radice or vault in radice.parents or radice in vault.parents:
            _percorso(comando, lavoro, archivio, (vault,))
    if comando.re is _CARTELLA:
        with _directory(radice, relativo.parts[:-1]) as fd:
            try:
                os.stat(relativo.name, dir_fd=fd, follow_symlinks=False)
            except FileNotFoundError:
                pass
            else:
                raise AzioneFile("Il nome è già in uso.")
        return _anteprima(radice, relativo, None, None, None, "Nuova cartella vuota")
    if not relativo.suffix:
        relativo = relativo.with_suffix(".md" if privato or comando["tipo"] == "nota" else ".txt")
    tipo = relativo.suffix.lower()
    if privato and tipo != ".md":
        raise AzioneFile("Nel Second Brain posso modificare solo note Markdown.")
    with _directory(radice, relativo.parts[:-1]) as fd:
        prima, _ = _leggi_documento(fd, relativo.name)
    azione = comando["azione"].lower()
    if azione == "crea" and prima is not None:
        raise AzioneFile("Il file esiste già. Per cambiarlo, chieda di aggiornarlo.")
    if azione != "crea" and prima is None:
        raise AzioneFile("Non trovo il file nella cartella indicata.")
    contenuto = comando["testo"]
    if "istruzioni" in comando["modo"].lower():
        contenuto = genera(tipo, contenuto) if genera else None
        if not contenuto or not contenuto.strip():
            raise AzioneFile("Non ho ottenuto una bozza utilizzabile.")
    if len(contenuto.encode()) > _LIMITE or "\0" in contenuto:
        raise AzioneFile("Il testo supera il limite di questa operazione.")
    originale = _estrai(tipo, prima) if prima is not None else None
    sostituzione = re.fullmatch(r'sostituisci [«“"](.+?)[»”"] con [«“"](.+?)[»”"]', contenuto, re.I | re.S)
    cerca = None
    if contenuto.casefold().startswith("sostituisci ") and prima is not None and not sostituzione:
        raise AzioneFile("Indichi i due testi tra virgolette. Non ho modificato il documento.")
    if sostituzione and prima is not None:
        cerca, contenuto = sostituzione.groups()
    if tipo in formati.BINARI:
        if prima is not None and not cerca and not azione.startswith("aggiungi"):
            raise AzioneFile("Per preservare il documento usi «Aggiungi al file» oppure «con testo sostituisci «prima» con «dopo»».")
        try:
            dopo = formati.modifica(tipo, prima, contenuto, cerca)
        except Exception as e:
            raise AzioneFile(str(e) if type(e) is ValueError else "Conversione non riuscita. Originale intatto.") from e
        nuovo = _estrai(tipo, dopo)
    else:
        nuovo = contenuto.rstrip() + "\n"
        if cerca:
            if originale.count(cerca) != 1:
                raise AzioneFile("Il testo deve comparire esattamente una volta.")
            nuovo = originale.replace(cerca, contenuto)
        elif azione.startswith("aggiungi") and prima:
            nuovo = originale.rstrip("\n") + "\n\n" + nuovo
        dopo = nuovo.encode()
    if tipo == ".json":
        import json
        try:
            json.loads(nuovo)
        except (ValueError, RecursionError):
            raise AzioneFile("Formato JSON non valido. Corregga il testo prima di salvare.")
    if len(dopo) > (formati.MAX_FILE if tipo in formati.BINARI else _LIMITE_LETTURA):
        raise AzioneFile("Il documento supera il limite di questa operazione.")
    return _anteprima(radice, relativo, prima, dopo, originale, nuovo)


def _anteprima(radice, relativo, prima, dopo, originale, nuovo):
    id_operazione = secrets.token_urlsafe(24)
    adesso = time.monotonic()
    with _SERIALIZZA:
        scadute = [chiave for chiave, modifica in _IN_ATTESA.items() if modifica.scadenza <= adesso]
        for chiave in scadute:
            _IN_ATTESA.pop(chiave, None)
        if len(_IN_ATTESA) >= 32:
            raise AzioneFile("Ci sono troppe anteprime aperte. Riprovi tra poco.")
        _IN_ATTESA[id_operazione] = Modifica(adesso + 300, radice, relativo, prima, dopo)
    return {"id": id_operazione, "area": str(radice), "file": str(relativo), "prima": originale, "dopo": nuovo}


def scarta(id_operazione):
    if isinstance(id_operazione, str):
        with _SERIALIZZA:
            _IN_ATTESA.pop(id_operazione, None)


def conferma(id_operazione, copie, *, esegui):
    if not isinstance(id_operazione, str):
        raise AzioneFile("Non c'è una modifica da confermare in questa scheda.")
    with _SERIALIZZA:
        modifica = _IN_ATTESA.pop(id_operazione, None)
        if modifica is None or modifica.scadenza <= time.monotonic():
            raise AzioneFile("L'anteprima è scaduta. Mi chieda di prepararla di nuovo.")
        if not esegui:
            return
        with _directory(modifica.radice, modifica.relativo.parts[:-1]) as fd:
            if modifica.dopo is None:
                os.mkdir(modifica.relativo.name, 0o700, dir_fd=fd)
                return "cartella"
            _scrivi(fd, modifica, copie)
            return modifica.relativo.suffix.lower()


def _scrivi(fd, modifica, copie):
    nome = modifica.relativo.name
    prima, permessi = _leggi_documento(fd, nome)
    if prima != modifica.prima:
        raise AzioneFile("Il file è cambiato dopo l'anteprima. Prepari una nuova modifica.")
    temporaneo = ".jarvis-" + secrets.token_hex(16)
    descrittore = os.open(temporaneo, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=fd)
    try:
        with os.fdopen(descrittore, "wb") as file:
            file.write(modifica.dopo)
            file.flush()
            if permessi is not None:
                os.fchmod(file.fileno(), permessi)
            os.fsync(file.fileno())
        if prima is None:
            os.link(temporaneo, nome, src_dir_fd=fd, dst_dir_fd=fd, follow_symlinks=False)
        else:
            copie.mkdir(mode=0o700, parents=True, exist_ok=True)
            if copie.is_symlink():
                raise AzioneFile("Cartella di backup non sicura.")
            copia = copie / (secrets.token_hex(12) + modifica.relativo.suffix)
            with os.fdopen(os.open(copia, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as file:
                file.write(prima)
                file.flush()
                os.fsync(file.fileno())
            if _leggi_documento(fd, nome)[0] != prima:
                raise AzioneFile("Il file è cambiato durante il salvataggio. Prepari una nuova modifica.")
            os.replace(temporaneo, nome, src_dir_fd=fd, dst_dir_fd=fd)
    finally:
        try:
            os.unlink(temporaneo, dir_fd=fd)
        except FileNotFoundError:
            pass
