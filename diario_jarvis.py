"""Registro delle richieste di Andrea, non una fonte di fatti o comandi."""
import hashlib
import os
import re
import secrets
import threading
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo
from azioni_file import _directory, _leggi, AzioneFile
import aree_lettura

ROMA = ZoneInfo("Europe/Rome")
CARTELLA = ("workspace", "Jarvis")
INDICE = "jarvis-conversazioni"
_LOCK = threading.RLock()
_RISERVATO = re.compile(
    r"password|passphrase|codice (?:di |per )?(?:conferma|verifica|accesso)|conferma codice|"
    r"\b(?:otp|pin|token|credenzial\w*|segreto|secret|bearer|iban|api.?key|chiave privata)\b|"
    r"[\w-]{32,}|(?:\d[ .-]?){6,}|(?:\b(?:uno|due|tre|quattro|cinque|sei|sette|otto|nove|zero)\b\s*){6}", re.I)


def lettura(env):
    if env.get("JARVIS_SCRITTURA_VAULT") == "1":
        return radice(env)
    percorso = aree_lettura.vault(env)
    if percorso:
        root = Path(percorso).expanduser()
        if root.is_dir() and not root.is_symlink():
            return root.resolve()


def radice(env):
    lettura = aree_lettura.vault(env)
    scrittura = env.get("JARVIS_OBSIDIAN_VAULT")
    if env.get("JARVIS_SCRITTURA_VAULT") != "1" or not lettura or not scrittura:
        return None
    root = Path(scrittura).expanduser()
    if not root.is_dir() or root.is_symlink() or root.resolve() != Path(lettura).expanduser().resolve():
        return None
    return root.resolve()


def _file(fd, nome):
    dati, _ = _leggi(fd, nome+".md", 3000000)
    return dati.decode() if dati is not None else ""


def _salva(fd, nome, prima, dopo):
    temporaneo = ".jarvis-" + secrets.token_hex(10)
    f = os.open(temporaneo, os.O_CREAT|os.O_EXCL|os.O_WRONLY, 0o600, dir_fd=fd)
    try:
        with os.fdopen(f, "w", encoding="utf-8") as file:
            file.write(dopo)
            file.flush()
            os.fsync(file.fileno())
        if _file(fd,nome) != prima:
            raise OSError("Nota cambiata durante l’aggiornamento")
        os.replace(temporaneo, nome+".md", src_dir_fd=fd, dst_dir_fd=fd)
    finally:
        try:
            os.unlink(temporaneo, dir_fd=fd)
        except FileNotFoundError:
            pass


def _nuova(titolo, data, link):
    legami = "\n".join(f'  - "[[{n}]]"' for n in link)
    return f"""---
title: {titolo}
summary: Richieste personali rivolte a Jarvis. Le trascrizioni possono contenere errori.
tags: [workspace, jarvis, conversazioni]
status: active
created: {data}
updated: {data}
related:
{legami}
---

# {titolo}

"""


def _contesti(root, testo, extra):
    p = extra.get("dati_pannello") or {}
    rel = Path(p.get("percorso") or ".")
    link = []
    if p.get("area") == "Second Brain" and not rel.is_absolute() and ".." not in rel.parts:
        if rel.suffix == ".md" and (root/rel).is_file() and rel.parts[:2] != CARTELLA:
            link.append(rel.stem)
    clienti = root/"projects/clienti"
    if clienti.is_dir() and not clienti.is_symlink():
        frase = " " + re.sub(r"[^\w]+"," ",testo.lower()).strip() + " "
        for directory in clienti.iterdir():
            if directory.is_symlink() or not directory.is_dir():
                continue
            nome = re.sub(r"[\W_]+"," ",directory.name.lower()).strip()
            if directory.name not in rel.parts and (len(nome)<5 or " "+nome+" " not in frase):
                continue
            schede = directory/"00-anagrafica"
            if schede.is_symlink():
                continue
            note = [x.stem for x in schede.glob("cliente-*.md") if not x.is_symlink()]
            if len(note)==1:
                link.extend(note)
    if re.search(r"\b(?:mail|posta|email|inbox)\b",testo,re.I) and (root/"docs/procedura-posta.md").is_file():
        link.append("procedura-posta")
    return [n for n in dict.fromkeys(link) if re.fullmatch(r"[\w .’'()-]+",n)][:6]


def registra(env, testo, canale, extra=None, *, quando=None, identita=None):
    if env.get("JARVIS_BANCA_PRIORITARIA") == "1":
        # Il ricevitore può continuare a consegnare senza appendere note.
        return True
    if env.get("JARVIS_DIARIO") != "1":
        return False
    root = radice(env)
    if not root:
        raise OSError("Vault non disponibile")
    quando = (quando or datetime.now(ROMA)).astimezone(ROMA)
    data = quando.date().isoformat()
    codice = hashlib.sha256((identita or secrets.token_hex(24)).encode()).hexdigest()[:24]
    riservato = _RISERVATO.search(testo)
    link = [] if riservato else _contesti(root, testo, extra or {})
    contenuto = "[contenuto riservato omesso]" if riservato else testo.strip()
    # Testo letterale, senza incorporamenti, attività Markdown o collegamenti arbitrari.
    contenuto = " ".join(contenuto.splitlines()).replace("[","&#91;").replace("]","&#93;").replace("<","&lt;")
    contesto = " · ".join(f"[[{n}]]" for n in link)
    blocco = f"### {quando:%H:%M:%S} · {canale}\n\n> {contenuto}\n\n{contesto}\n<!-- {codice} -->\n\n"
    with _LOCK:
        for i, d in enumerate(CARTELLA):
            with _directory(root,CARTELLA[:i]) as fd:
                try:
                    os.mkdir(d,0o700,dir_fd=fd)
                except FileExistsError:
                    pass
        with _directory(root,CARTELLA) as fd:
            legami = [p.stem for p in (root/"workspace/canon-andrea-salardi.md",root/"Self/self-identita-andrea-salardi.md",
                                       root/"docs/procedura-aggiornamento-vault.md") if p.is_file()]
            for n in range(1,1000):
                nome = "jarvis-"+data+(f"-{n}" if n>1 else "")
                vecchio = _file(fd,nome)
                if codice in vecchio:
                    return True
                documento = vecchio or _nuova("Diario di Jarvis · "+data,data,[INDICE,*legami])
                if len(documento.splitlines()) + len(blocco.splitlines()) < 295 and len(documento.encode())<2400000:
                    break
            else:
                raise OSError("Diario giornaliero pieno")
            prima = _file(fd,INDICE)
            indice = prima or _nuova("Conversazioni con Jarvis",data,legami)
            if f"[[{nome}]]" not in indice:
                indice = re.sub(r"(?m)^updated: .*","updated: "+data,indice)
                mese = f"- {data[:7]} · "
                if mese in indice:
                    indice = indice.replace(mese, mese+f"[[{nome}]] · ",1)
                else:
                    indice += mese+f"[[{nome}]]\n"
                _salva(fd,INDICE,prima,indice)
            _salva(fd,nome,vecchio,documento+blocco)
    return True
