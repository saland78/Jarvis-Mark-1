"""Ricerca locale per nome e contenuto. Nessun accesso alla rete."""
from collections import OrderedDict
from concurrent.futures import Future, TimeoutError as Scaduto
from hashlib import sha256
import time
import base64
from threading import Lock, Thread
import io
import os
from pathlib import Path
import re
import stat
import subprocess
import unicodedata
import xml.etree.ElementTree as ET
import zipfile

from . import allegati_wa as allegati

_HOME = Path.home()
_RADICI = (Path(__file__).absolute().parents[1] / "Allegati",
           _HOME / "Desktop/Documenti", _HOME / "Documents", _HOME / "Downloads")
_TIPI = {"." + ext: tipo for tipo, est in allegati.TIPI.items() for ext in est}
_ESCLUSI = re.compile(
    r"jarvis|j[.]a[.]r[.]v[.]i[.]s|back[ _-]?up|copia di sicurezza|password|passphrase|"
    r"credenzial|credential|segre[ti]|secret|token|keychain|chiav[ei]|api[ _-]?key|"
    r"private[ _-]?key|recovery|mnemonic|seed phrase|riservat|confidential|"
    r"(?:^|\W)(?:otp|pin|2fa|vault|auth|passwd|accessi|login|icloud|dropbox|onedrive|google drive)(?:\W|$)", re.I)
_IGNORA = set(("jarvis per favore puoi potresti mi cerca cercami trova trovami leggi leggimi apri "
               "mostra mostrami invia inviami manda mandami allega vorrei voglio sul nel dal del della "
               "dello di da con il lo la gli le un una uno al a che si chiama chiamato nome "
               "mac computer file documento documenti allegato allegati cartella desktop download downloads "
               "testo contenuto whatsapp su in").split())
_DATI = re.compile(r"password|passphrase|\b(?:credenzial\w*|token|otp|bearer|secret|segreto|"
                   r"api[ _-]?key|chiave privata|codice di accesso)\b|BEGIN .*PRIVATE KEY", re.I)


def _parole(s):
    return re.findall("[a-z0-9]+", unicodedata.normalize("NFKD", s.casefold()).encode("ascii","ignore").decode())


def _ammesso(nome):
    return (not nome.startswith((".", "~")) and not _ESCLUSI.search(nome)
            and nome.casefold() not in {"node_modules","venv","vendor","__pycache__","build","dist"}
            and not nome.casefold().endswith((".app",".bundle",".photoslibrary",".framework",".pkg")))


def _locale(st):
    # UF_HIDDEN e SF_DATALESS su macOS. Non materializzare file remoti.
    return not getattr(st, "st_flags", 0) & (0x8000 | 0x40000000)


def _regolare(st):
    return stat.S_ISREG(st.st_mode) and _locale(st) and st.st_nlink == 1 and 0 < st.st_size <= allegati.LIMITE


def _directory(p):
    fd = os.open("/", os.O_DIRECTORY | os.O_RDONLY)
    try:
        for nome in p.parts[1:]:
            figlio = os.open(nome, os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd)
            fd = figlio
            if not _locale(os.fstat(fd)):
                raise PermissionError("Cartella non disponibile localmente")
        return fd
    except BaseException:
        os.close(fd)
        raise


_CONNETTIVI = set(("anche dentro contiene contenente parla parlano relativo relativa riguarda riguardante "
                   "scritto scritto nel cui dove riguarda riguardo sul sulla sulle sui dei degli e ed "
                   "per quale quali qual quello quella quello della riferimento relativo sul tema").split())
_CHIAVI_NON_TESTUALI = {"jpg", "jpeg", "png", "foto", "immagine", "scansionato", "scansionata", "scansione"}
_ricerca_lock = Lock()
_ricerca_in_corso = None


def _nomi(radice, scadenza, formati, tipi=None):
    tipi = tipi or _TIPI
    fd = _directory(radice)
    os.close(fd)
    for base, cartelle, files in os.walk(radice, followlinks=False):
        if time.monotonic() >= scadenza:
            return
        buone = []
        for n in cartelle:
            if _ammesso(n):
                try:
                    st = os.lstat(os.path.join(base,n))
                    if stat.S_ISDIR(st.st_mode) and _locale(st):
                        buone.append(n)
                except OSError:
                    continue
        cartelle[:] = sorted(buone)
        for n in files:
            if time.monotonic() >= scadenza:
                return
            ext = os.path.splitext(n)[1].lower()
            if ext not in tipi or (formati and ext[1:] not in formati) or not _ammesso(n):
                continue
            p = Path(base) / n
            try:
                allegati._nome(n, tipi[ext])
                st = p.lstat()
                if _regolare(st):
                    yield p, st
            except (OSError,ValueError):
                continue


def _spotlight(radice, chiavi):
    # Le parole contengono solo caratteri ASCII alfanumerici. Nessun termine viene eseguito.
    filtro = " && ".join(f'kMDItemTextContent == "*{w}*"cd' for w in chiavi)
    try:
        esito = subprocess.run(["/usr/bin/mdfind", "-0", "-onlyin", str(radice), filtro],
                               capture_output=True, check=True, timeout=1.5)
    except (OSError, subprocess.SubprocessError):
        return []
    return [Path(os.fsdecode(f)) for f in esito.stdout.split(b"\0")[:100] if f]


def _coincide(chiavi, parole):
    return all(any(t in p for p in parole) for t in chiavi)


def _risultati_contenuto(candidati, chiavi, formati, scadenza, escludi):
    risultati = []
    visti = set(escludi)
    for p in candidati:
        if len(risultati) >= 10 or time.monotonic() >= scadenza:
            break
        if p in visti or (formati and p.suffix.lower()[1:] not in formati):
            continue
        visti.add(p)
        try:
            _, _, raw = _apri(p)
            testo = _testo(p, raw)
            if _coincide(chiavi, set(_parole(testo))):
                risultati.append(p)
        except (OSError, ValueError):
            continue
    return risultati


def _cerca(frase: str, scadenza: float) -> list[Path]:
    esplicito = frase.strip().strip('"«»')
    diretto = _RADICI[0]/esplicito
    if diretto.parent==_RADICI[0] and diretto.suffix.lower() in _TIPI and _ammesso(diretto.name):
        try:
            if _regolare(diretto.lstat()):
                return [diretto]
        except OSError:
            pass
    tokens = _parole(frase)
    estensioni = {s[1:] for s in _TIPI}
    chiavi = [w for w in tokens if w not in _IGNORA | _CONNETTIVI | estensioni | _CHIAVI_NON_TESTUALI]
    if not chiavi or _ESCLUSI.search(" ".join(chiavi)):
        return []
    formati = set(tokens) & estensioni
    radici = _RADICI[:2]
    if "downloads" in tokens or "download" in tokens:
        radici = (_RADICI[3],)
    elif "documents" in tokens:
        radici = (_RADICI[2],)
    corrispondenze = []
    candidati = []
    for radice in radici:
        try:
            scadenza_nomi = min(scadenza, time.monotonic() + 1.25)
            for p, st in _nomi(radice, scadenza_nomi, formati):
                parole = _parole(p.stem)
                if parole == chiavi:
                    # Un nome completo nella cartella Allegati è una richiesta di percorso.
                    if radice == _RADICI[0] and p.parent == radice:
                        return [p]
                    corrispondenze.append((-st.st_mtime, p))
                elif _coincide(chiavi, parole):
                    corrispondenze.append((-st.st_mtime, p))
                candidati.append((-st.st_mtime,p))
        except OSError:
            continue
        if radice==_RADICI[0] and not corrispondenze:
            esplicito = any(w in _CONNETTIVI for w in tokens) or len(chiavi)>1
            if esplicito:
                locali = [p for _,p in sorted(candidati)[:15]]
                noti = _risultati_contenuto(locali,chiavi,formati,scadenza,[])
                if noti:
                    return noti[:10]
    nomi = [p for _,p in sorted(corrispondenze)]
    if len(nomi)>=10 or any(_parole(p.stem)==chiavi for p in nomi):
        return nomi[:10]
    indicizzati = []
    for radice in radici:
        if time.monotonic() < scadenza:
            indicizzati.extend(_spotlight(radice,chiavi))
    percorsi = indicizzati + [p for _,p in sorted(candidati)[:90]]
    risultati = _risultati_contenuto(percorsi,chiavi,formati,scadenza,nomi)
    return (nomi+risultati)[:10]


def cerca(frase: str):
    global _ricerca_in_corso
    with _ricerca_lock:
        if _ricerca_in_corso and not _ricerca_in_corso.done():
            raise TimeoutError("La ricerca precedente è ancora in corso")
        _ricerca_in_corso = lavoro = Future()
        def esegui():
            try:
                lavoro.set_result(_cerca(frase, time.monotonic()+7.7))
            except Exception as errore:
                lavoro.set_exception(errore)
        Thread(target=esegui, daemon=True, name="documenti-locali").start()
    try:
        return lavoro.result(timeout=8)
    except Scaduto as errore:
        raise TimeoutError("Ricerca non conclusa entro il tempo disponibile") from errore


def _apri(path):
    p = Path(path)
    radice = next((r for r in _RADICI if p.is_relative_to(r)), None)
    if not radice or p == radice or not all(map(_ammesso,p.relative_to(radice).parts)):
        raise PermissionError("Percorso non autorizzato")
    mime = _TIPI.get(p.suffix.lower())
    if not mime:
        raise ValueError("Formato non supportato")
    allegati._nome(p.name, mime)
    fd = _directory(p.parent)
    try:
        if not _regolare(os.stat(p.name, dir_fd=fd, follow_symlinks=False)):
            raise PermissionError("File non disponibile")
        with os.fdopen(os.open(p.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd),"rb") as f:
            st = os.fstat(f.fileno())
            if not _regolare(st):
                raise PermissionError("File non disponibile")
            raw = f.read(allegati.LIMITE+1)
            if len(raw) != st.st_size or os.fstat(f.fileno()).st_mtime_ns != st.st_mtime_ns:
                raise ValueError("File modificato durante la lettura")
    finally:
        os.close(fd)
    allegati._valida(raw, mime)
    return p, mime, raw


def _estrai(p, raw):
    ext = p.suffix.lower()
    if ext == ".txt":
        return raw.decode("utf-8-sig")
    if ext in (".jpg", ".jpeg", ".png"):
        from .ocr_documenti import estrai
        return estrai(raw, ext)
    if ext == ".pdf":
        exe = next((f for f in ("/usr/local/bin/pdftotext","/opt/homebrew/bin/pdftotext","/usr/bin/pdftotext")
                    if os.path.isfile(f)),None)
        if exe:
            try:
                testo = subprocess.run([exe,"-enc","UTF-8","-nopgbrk","-","-"],input=raw,stdout=subprocess.PIPE,
                                       stderr=subprocess.DEVNULL,check=True,timeout=5).stdout.decode("utf8")
            except subprocess.SubprocessError:
                testo = ""
            if len(re.findall(r"\w", testo)) >= 15:
                return testo
        from .ocr_documenti import estrai
        return estrai(raw, ext)
    if ext == ".docx":
        try:
            with zipfile.ZipFile(io.BytesIO(raw)) as z:
                with z.open("word/document.xml") as f:
                    xml = f.read(allegati.LIMITE+1)
            if len(xml)>allegati.LIMITE or b"<!" in xml or b"\x00" in xml:
                raise ValueError("Testo Word non supportato")
            root = ET.fromstring(xml)
            return "\n".join("".join(t.text or "" for t in par.iterfind(".//{*}t"))
                             for par in root.iterfind(".//{*}p"))
        except (ET.ParseError,zipfile.BadZipFile,RuntimeError) as e:
            raise ValueError("Documento Word non leggibile") from e
    raise ValueError("Lettura disponibile per PDF, DOCX e TXT")


_TESTI = OrderedDict()
_testi_lock = Lock()
_TESTI_MAX = 24
_TESTI_DURATA = 120


def _testo(p, raw):
    chiave = (p.suffix.lower(), sha256(raw).digest())
    with _testi_lock:
        voce = _TESTI.pop(chiave, None)
        if voce and voce[0] > time.monotonic():
            _TESTI[chiave] = voce
            return voce[1]
    testo = _estrai(p,raw)
    if _DATI.search(testo):
        raise PermissionError("Il documento contiene dati potenzialmente riservati")
    testo=testo[:512*1024]
    with _testi_lock:
        for altro, (termine, _) in list(_TESTI.items()):
            if termine <= time.monotonic():
                _TESTI.pop(altro,None)
        _TESTI[chiave] = (time.monotonic()+_TESTI_DURATA, testo)
        while len(_TESTI)>_TESTI_MAX:
            _TESTI.popitem(last=False)
    return testo


def carica(path) -> dict:
    p, mime, raw = _apri(path)
    if p.suffix.lower() in (".pdf",".docx",".txt"):
        _testo(p,raw)
    return dict(nome=p.name,mime=mime,base64=base64.b64encode(raw).decode("ascii"))


def leggi(path) -> str:
    p, _, raw = _apri(path)
    testo = " ".join(_testo(p,raw).split())
    if not testo:
        raise ValueError("Nessun testo estraibile")
    return testo if len(testo)<=2800 else testo[:2799].rsplit(" ",1)[0]+"…"


def testo_allegato(file: dict) -> str:
    """Testo locale del file esatto, mai salvato né trasmesso dal modulo."""
    mime = allegati._mime(file["mime"])
    nome = allegati._nome(file["nome"],mime)
    if len(file["base64"])>4*((allegati.LIMITE+2)//3):
        raise ValueError("Allegato troppo grande")
    raw=base64.b64decode(file["base64"], validate=True)
    allegati._valida(raw,mime)
    # Il tipo verificato guida l'OCR. Il percorso qui serve solo a indicare
    # il formato e non modifica il nome dichiarato nell'allegato.
    estensione=allegati.TIPI[mime][0]
    return " ".join(_testo(Path("lettura."+estensione), raw).split())[:2800]
