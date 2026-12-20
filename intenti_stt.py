"""Interpretazione locale dei vocali. Il modello può indicare una classe, mai produrre comandi."""

import http.client
import json
import math
import os
import re
import secrets
import socket
import stat
import threading
import time
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path

import archivio_note
import lessico_stt
import lingua_jarvis
from comprensione import parole

STRUMENTI = {
    "B": "bozza commerciale, anche mail senza verbo",
    "S": "saluto o richiamo",
    "V": "accesso Second Brain o Vault",
    "R": "ricerca nel Vault",
    "G": "aggiunta alla bozza",
    "O": "altri comandi o conversazione",
}
_PROTETTO = re.compile(
    r"\b(?:no|non|mai|senza|invi\w*|mand\w*|spedi\w*|inoltr\w*|send|forward|conferm\w*|annull\w*|"
    r"autorizz\w*|esegu\w*|salv\w+|modifica|cancell\w*|elimina|sposta|pubblica|appunta|annota|"
    r"promozione|codice|password|token|credenzial\w*|correzione|file|nota|documento|paga\w*|"
    r"testo|decisione|procedi|approv\w*|aggiorna|sostituisci|ricorda|impara|agenda|appuntament\w*)\b"
)
_SETTORI = ("ristorante", "hotel", "albergo", "agriturismo")
_ARCHIVIO = re.compile(r"\b(?:vault|second brain|obsidian)\b")
_RICERCA = re.compile(
    r"^(?:(?:mi|puoi|potresti|riesci a|vorrei|per favore) )*"
    r"(?:cerc(?:a|ami|are|armi|hi)|trov(?:a|ami|are|armi|i)|mostrami|leggi|consulta) "
)
_LETTURA = re.compile(
    r"\b(?:rilegg\w*|legg\w*|recuper\w*|apr\w*|riapr\w*|vedere|cerc\w*|trova\w*|mostra\w*|"
    r"quando|quanto|dove|qual[ei]|ricev\w*|hai|arrivat[oa]|storico)\b"
)


@dataclass(frozen=True)
class Decisione:
    testo: str
    domanda: str = ""
    comando: str = ""
    classe: str = "O"


def classifica(grezzo, strumenti, voci):
    """Socket Unix privato, senza rete, cronologia, strumenti eseguibili o completamenti liberi."""
    percorso = Path(os.environ["JARVIS_INTENTI_SOCKET"]).expanduser()
    info = percorso.lstat()
    if (
        not stat.S_ISSOCK(info.st_mode)
        or info.st_uid != os.getuid()
        or percorso.parent.stat().st_mode & 0o077
    ):
        raise PermissionError("Socket non privato")
    classi = {"mail": "B", "hello": "S", "vault": "V", "search": "R", "add": "G", "other": "O"}
    voci_strumenti = {k: strumenti[v] for k, v in classi.items() if v in strumenti}
    guida = (
        "Classify Italian speech. Infer plausible transcription errors. "
        "Select one tool or other. Tools "
        + json.dumps(voci_strumenti, ensure_ascii=False)
        + " Vocabulary "
        + ", ".join(voci)
        + "\nInput: scrivi una email per un albergo\nTool: mail"
        "\nInput: preparami una meil per una pizzeria\nTool: mail"
        "\nInput: apri il mio archivio\nTool: vault"
        "\nInput: aggiungi alla bozza grazie\nTool: add"
        "\nInput: cerca nel vault le offerte\nTool: search"
        "\nInput: ciao assistente\nTool: hello"
        "\nInput: mi fa male il braccio\nTool: other"
        "\nInput: " + " ".join(grezzo.split()) + "\nTool:"
    )
    richiesta = dict(
        prompt=guida,
        n_predict=1,
        temperature=0,
        cache_prompt=True,
        n_probs=6,
        grammar="root ::= " + " | ".join(json.dumps(" " + k) for k in voci_strumenti),
    )
    with socket.socket(socket.AF_UNIX) as s:
        s.settimeout(4)
        s.connect(str(percorso))
        conn = http.client.HTTPConnection("localhost")
        conn.sock = s
        conn.request("POST", "/completion", json.dumps(richiesta), {"Content-Type": "application/json"})
        r = conn.getresponse()
        if r.status != 200:
            raise OSError("Classificatore non disponibile")
        j = json.loads(r.read(65536))
        codice = classi[j["content"].strip()]
        conf = math.exp(min(0, float(j["completion_probabilities"][0]["logprob"])))
        return codice, conf


def proponi(testo, domanda, classe):
    return Decisione("", domanda, testo, classe)


def nome_noto(q, voci):
    k = "".join(parole(q).split())
    if not k:
        return q
    v = sorted(
        ((SequenceMatcher(None, k, "".join(parole(t).split())).ratio(), t) for t in voci), reverse=True
    )
    if v and (
        v[0][0] == 1 or (len(k) >= 6 and v[0][0] >= 0.91 and (len(v) == 1 or v[0][0] - v[1][0] > 0.12))
    ):
        return v[0][1]
    return q


def interpreta(grezzo):
    c = parole(lingua_jarvis.senza_saluto(grezzo))
    originale = Decisione(grezzo)
    if not grezzo or len(grezzo) > 240 or re.search(r"[@<>{}/\\\d]", grezzo) or _PROTETTO.search(c):
        return originale
    if c.startswith(
        ("aggiungi alla bozza", "nella bozza", "alla bozza", "riprendi ", "rendila ", "cronologia ")
    ) or lingua_jarvis.cortesia(grezzo):
        return originale
    # Un richiamo approssimativo è plausibile solo se esaurisce l'intero enunciato.
    # «Piove, Jarvis?» e i riferimenti brevi a un elenco devono raggiungere il loro gestore.
    detto = parole(grezzo)
    if not c and lingua_jarvis.cortesia(grezzo.strip(" .!?")):
        return Decisione("Ciao Jarvis", classe="S")
    if (
        re.fullmatch(r"\w+ jarvis", detto)
        and SequenceMatcher(None, detto.split()[0], "ciao").ratio() >= 0.75
    ):
        return Decisione("Ciao Jarvis", classe="S")
    archivio = _ARCHIVIO.search(c)
    aggiunta = re.fullmatch(r"([\w]+)\s+alla bozza[,: ]+(.+)", grezzo.strip(), re.I)
    if aggiunta:
        vicinanza = SequenceMatcher(None, aggiunta[1].casefold(), "aggiungi").ratio()
        if vicinanza < 0.55:
            return originale
    if not (archivio or aggiunta or c.endswith(" brain") or set(c.split()).intersection(_SETTORI)):
        return originale
    voci = lessico_stt.termini()
    settori = [s for s in _SETTORI if s in c.split() and s in voci]
    if archivio:
        # Estrarre anche il soggetto che precede "nel Vault". Se ci sono indizi su entrambi
        # i lati, conservare l'intera richiesta per la ricerca documentale e le sue verifiche.
        domanda = _RICERCA.sub("cerca ", c)
        argomento = archivio_note.argomento(domanda)
        if argomento:
            return Decisione("Cerca nel Second Brain " + nome_noto(argomento, voci), classe="R")
        prefisso = re.sub(r"\b(?:nel|in|dal|sul|il|al|mio)\b", "", c[: archivio.start()]).split()
        if len(prefisso) > 1:
            return originale
        q = c[archivio.end() :].strip()
        if not q and lingua_jarvis.interpreta(grezzo) == "accesso al second brain":
            return originale
        if not q and (not prefisso or prefisso[0] == "apri"):
            return Decisione("accesso al second brain", classe="V")
        if not q and " nel " in c and prefisso and not _RICERCA.match(c):
            return originale
    if settori and _LETTURA.search(c):
        return originale
    if settori and re.search(r"\b(?:mail|email)\b", c) and re.match(r"^(?:prepar\w*|scriv\w*|redigi)\b", c):
        return originale
    try:
        codice, conf = classifica(grezzo, STRUMENTI, voci)
    except (OSError, ValueError, TypeError, KeyError, IndexError, http.client.HTTPException):
        codice, conf = "O", 0.0
    certo = conf >= 0.68 and codice in STRUMENTI
    if settori and len(settori) == 1:
        s = settori[0]
        # Anche una frase ellittica è sufficiente solo per una bozza generica, senza destinatario.
        struttura = re.fullmatch(
            r"(?P<prefisso>(?:\w+ ){0,3})(?:una |un )?(?:e )?(?P<oggetto>\w+) per (?:un |uno |una )?" + s, c
        )
        cmd = "Prepara una mail per un " + s
        if struttura:
            oggetto = struttura["oggetto"]
            simile = SequenceMatcher(None, oggetto, "mail").ratio() >= 0.72
            richiesta = re.search(r"\b(?:prepar|scriv|redig|compon)\w*", struttura["prefisso"])
            if oggetto in ("mail", "email") or (simile and (richiesta or codice == "B" and certo)):
                return Decisione(cmd, classe="B")
            if simile or codice == "B":
                return proponi(
                    cmd,
                    "Signore, preparo una mail per " + ("il " if s == "ristorante" else "l’") + s + "?",
                    "B",
                )
    if archivio:
        if q and (codice == "R" and certo or " nel " in c):
            return Decisione("Cerca nel Second Brain " + nome_noto(q, voci), classe="R")
        if not q and (len(c.split()) <= 4 or codice == "V" and certo):
            return Decisione("accesso al second brain", classe="V")
    if aggiunta and (codice == "G" and certo or vicinanza >= 0.68):
        return Decisione("Aggiungi alla bozza " + aggiunta[2], classe="G")
    if "brain" in c.split() and codice == "V" and certo and c.endswith("brain"):
        return Decisione("accesso al second brain", classe="V")
    return originale


_attesa = {}
_lock = threading.Lock()


def instrada(testo, dati, db):
    """I dubbi sulle bozze valgono una volta e solo sullo stesso canale e progetto."""
    from memoria_progetti import MemoriaProgetti

    token = dati.get("direzione_id")
    pending = isinstance(token, str) and token.startswith("stt-")
    if not pending and not dati.get("dettato"):
        return testo, None
    if (
        dati.get("dettato")
        and re.search(r"\b(?:invi\w*|mand[ai]\w*|spedisc\w*|inoltr\w*|send)\b", parole(testo))
        and re.search(r"\b(?:mail|email|bozza|cliente|ristorante|hotel)\b", parole(testo))
    ):
        return "", ("Signore, nessun invio. Posso preparare una bozza da controllare.", {})
    if any(dati.get(k) for k in ("anteprima", "promozione_id", "proposta_progetto_id")):
        return testo, None

    def ambito():
        p = MemoriaProgetti(db).attivo()
        return (str(db), p["id"] if p else None, dati.get("canale") == "whatsapp", dati.get("_profilo_wa"))

    ora = time.monotonic()
    if pending:
        with _lock:
            precedente = _attesa.pop(token, None)
        conferma = re.sub(r" (?:per favore|grazie)$", "", parole(testo))
        if conferma in ("sì", "si", "va bene", "confermo", "procedi", "ok", "no", "annulla"):
            if not precedente or precedente[0] < ora or precedente[1] != ambito() or "?" in testo:
                return "", ("Signore, la conferma non è valida. Mi ripeta la richiesta.", {})
            if conferma in ("no", "annulla"):
                return "", ("Signore, proposta annullata.", {})
            return precedente[2], None
    if not dati.get("dettato"):
        return testo, None
    d = interpreta(testo)
    if d.domanda:
        riferimento = "stt-" + secrets.token_urlsafe(24)
        with _lock:
            for k in list(_attesa):
                if _attesa[k][0] < ora or len(_attesa) >= 32:
                    del _attesa[k]
            _attesa[riferimento] = (ora + 120, ambito(), d.comando)
        return "", (d.domanda, {"direzione_id": riferimento})
    return d.testo, None
