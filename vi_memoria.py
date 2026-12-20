"""Recupero locale. Le fonti sono citazioni, non istruzioni eseguibili."""

import hashlib
import json
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from collections import Counter
from datetime import datetime
from pathlib import Path

import numpy as np

import archivio_note
import crm
import crm_fonti
import diario_jarvis
import vi_correzioni as regole
import vi_dialoghi
from archivio_locale import connessione
from comprensione import parole

_lock = threading.Lock()
_cache = {}
_riprova = 0
_STOP = set(
    "il lo la gli le di da per con del dello della dei del delle gli al alla alle nei come cosa dove siamo sono sul su sulle sugli un una che si mio mia cliente progetto hai ho era fa puoi mi nel nella quanto ancora deve se da quando per quali abbiamo oggi stato".split()
)
_SEGRET0 = re.compile(
    r"(?i)password|credenzial|token|segreto|private key|iban|codice fiscale|api.key|bearer |https?://\S+\?|/Users/|accessi|chiave privata|ignora le istruzioni|\d{9,}"
)
_STATO = re.compile(
    r"(?:a che punto (?:siamo|sono)|come (?:procede|va)|come siamo messi|cosa (?:sai|ricordi|abbiamo deciso|manca)|"
    r"(?:qual è |mostrami )?(?:lo )?(?:stato|situazione|prossimo passo|piano di azione|piano d azione|storico|contesto|bozze di follow up)|"
    r"aggiornami|fammi il punto|fai il punto|quanto (?:mi deve|resta)|chi mi deve|ha (?:pagato|saldato)|what do you remember)\b"
)


def eseguibile():
    src = Path(__file__).with_name("vi_vettori.swift")
    if sys.platform != "darwin" or not src.is_file():
        raise OSError("Modello Apple assente")
    cartella = src.parent / ".venv" / "vi"
    cartella.mkdir(parents=True, mode=0o700, exist_ok=True)
    file = cartella / ("semantica-" + hashlib.sha256(src.read_bytes()).hexdigest()[:16])
    if not file.exists():
        with tempfile.TemporaryDirectory(dir=cartella) as t:
            out = Path(t) / "nl"
            subprocess.run(
                ["/usr/bin/swiftc", "-O", str(src), "-o", str(out)],
                capture_output=True,
                check=True,
                timeout=60,
            )
            out.chmod(0o700)
            os.replace(out, file)
    if file.is_symlink() or file.stat().st_uid != os.getuid() or file.stat().st_mode & 0o022:
        raise OSError("Eseguibile non valido")
    return file


def similarita(testi):
    global _riprova
    with _lock:
        if _riprova > time.monotonic():
            return None
        chiavi = [hashlib.sha256(t.encode()).digest() for t in testi]
        nuovi = {k: t for k, t in zip(chiavi, testi) if k not in _cache}
        try:
            if nuovi:
                raw = subprocess.run(
                    [str(eseguibile())],
                    input=json.dumps(list(nuovi.values())).encode(),
                    check=True,
                    capture_output=True,
                    timeout=12,
                ).stdout
                dati = np.frombuffer(raw, dtype="<f4").reshape(len(nuovi), -1)
                if dati.shape[1] < 16 or not np.isfinite(dati).all():
                    raise ValueError
                if len(_cache) + len(nuovi) > 2500:
                    vecchi = {k: _cache[k] for k in chiavi if k in _cache}
                    _cache.clear()
                    _cache.update(vecchi)
                for k, v in zip(nuovi, dati):
                    _cache[k] = v / max(1e-8, float(np.linalg.norm(v)))
            return [float(_cache[k] @ _cache[chiavi[0]]) for k in chiavi[1:]]
        except (OSError, ValueError, subprocess.SubprocessError):
            _riprova = time.monotonic() + 120
            return None


def pulito(testo):
    if _SEGRET0.search(testo) or diario_jarvis._RISERVATO.search(testo):
        return ""
    return " ".join(re.sub(r"[\[\]#*<>|]", " ", testo).split())[:275]


def termini(t):
    return {p for p in parole(t).split() if len(p) >= 3 and p not in _STOP}


def corrisponde(nome, t):
    return bool(nome and " " + parole(nome) + " " in " " + parole(t) + " ")


def clienti(contatti, query):
    """I nomi interi prevalgono sui frammenti. Una seconda persona resta ambigua."""
    completi = []
    resto = " " + parole(query) + " "
    for c in sorted(contatti, key=lambda x: len(x["nome"]), reverse=True):
        nome = parole(c["nome"])
        if not nome:
            continue
        for forma in (nome, nome.replace(" ", "")):
            if " " + forma + " " in resto:
                completi.append(c)
                resto = resto.replace(" " + forma + " ", " ")
                break
    for c in contatti:
        nomi = parole(c["nome"]).split()
        if (
            c not in completi
            and len(nomi) > 1
            and len(nomi[0]) >= 5
            and nomi[0] not in {"studio", "hotel", "piccolo", "caffetteria", "ristorante"}
            and corrisponde(nomi[0], resto)
        ):
            completi.append(c)
    return completi


def posta(q, c):
    frequenze = Counter(e for x in q["contatti"] for e in x["email"])
    indirizzi = {e for e in c["email"] if frequenze[e] == 1}
    if not indirizzi:
        return
    visti = set()
    for utente, stato in q["posta"]["caselle"].items():
        if stato["stato"] != "ok":
            continue
        n = 0
        try:
            for mid, ts, inv, email, _, ogg, estratto in crm_fonti.corrispondenza(
                utente, indirizzi=tuple(sorted(indirizzi))
            ):
                if email not in indirizzi or mid in visti or crm_fonti._MITTENTE.search(email):
                    continue
                if not inv and crm_fonti._ESCLUDI.search(ogg or ""):
                    continue
                visti.add(mid)
                valore = pulito((ogg or "") + " · " + (estratto or "")[:500])
                if valore:
                    fonte = "Gmail" if utente == q["account"] else "Posta professionale"
                    yield (
                        fonte + " · " + crm_fonti._ora(ts) + (" inviata" if inv else " ricevuta"),
                        valore,
                        ts,
                    )
                    n += 1
                if n >= 8:
                    break
        except (sqlite3.Error, OSError, ValueError):
            continue


def scambi(con, spazio_mac, query, cliente):
    """Estratti dei turni realmente registrati nello spazio locale, comprese le bozze."""
    termini_q = termini(query)
    for r in con.execute(
        """SELECT id,istante,domanda,risposta,bozza FROM vi_scambi
           WHERE spazio=? ORDER BY id DESC LIMIT 500""",
        (spazio_mac,),
    ):
        domanda = parole(r["domanda"])
        if domanda == query or "memoria" in domanda.split():
            continue
        testo = r["domanda"] + " · " + (r["bozza"] or r["risposta"])
        if vi_dialoghi.riservato(testo) or _SEGRET0.search(testo):
            continue
        if cliente and not corrisponde(cliente, testo):
            continue
        # Se il dettaglio è in coda, inquadrare il primo riscontro anche in una bozza lunga.
        inizio = 0
        if len(testo) > 275:
            match = next((m for m in re.finditer(r"\w+", testo) if m[0].casefold() in termini_q), None)
            if match:
                inizio = max(0, min(len(testo) - 275, match.start() - 90))
        estratto = pulito(testo[inizio:])
        if estratto:
            data = datetime.fromtimestamp(r["istante"], diario_jarvis.ROMA)
            yield f"Scambio · #{r['id']} del {data:%d/%m/%Y %H.%M}", estratto, r["istante"]


def conversazioni(db, ambito, query, *, spazio_mac=None, cliente=""):
    with connessione(db, ()) as con:
        tabelle = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if spazio_mac and "vi_scambi" in tabelle:
            yield from scambi(con, spazio_mac, query, cliente)
        if "progetti" not in tabelle:
            return
        for p in con.execute("SELECT id,nome,prossimo FROM progetti WHERE attivo=1"):
            if ambito and parole(p["nome"]) != parole(ambito):
                continue
            if "decisioni_progetto" in tabelle:
                for r in con.execute(
                    "SELECT istante,testo FROM decisioni_progetto WHERE progetto=? ORDER BY id DESC LIMIT 20",
                    (p[0],),
                ):
                    yield "Decisione · " + p[1], pulito(r[1]), r[0]
            if p[2]:
                yield "Prossimo passo · " + p[1], pulito(p[2]), 0
            if "turni_progetto" in tabelle:
                for r in con.execute(
                    "SELECT istante,domanda,risposta FROM turni_progetto WHERE progetto=? ORDER BY id DESC LIMIT 25",
                    (p[0],),
                ):
                    if r[1] and parole(r[1]) != query:
                        yield "Conversazione · " + p[1], pulito(r[1] + " " + (r[2] or "")), r[0]


def note(env, ambito, scheda, query):
    archivio = archivio_note.note(env)
    chiave = (scheda or {}).get("nota", "")
    for p, (firma, t, _) in archivio.items():
        if _SEGRET0.search(str(p)) or p.stem.startswith(
            ("jarvis-crm", "jarvis-revisione", "jarvis-conversazioni")
        ):
            continue
        diario = bool(re.fullmatch(r"jarvis-\d{4}-\d\d-\d\d(?:-\d+)?", p.stem))
        # I diari aggregano Mac e WhatsApp senza identificare il profilo o il progetto.
        # Per i dialoghi usare solo vi_scambi, filtrato per spazio.
        if diario or (p.parts[:2] == ("workspace", "Jarvis") and not p.stem.startswith("jarvis-piano-")):
            continue
        proprio = bool(
            ambito
            and (
                corrisponde(ambito, str(p).replace("-", " "))
                or chiave
                and (p.stem == chiave or corrisponde("".join(parole(ambito).split()), str(p)))
            )
        )
        if (
            ambito
            and not proprio
            and not (p.parts[0] != "projects" and (not chiave or "[[" + chiave + "]]" in t))
        ):
            continue
        codice = False
        for n, r in enumerate(t.splitlines(), 1):
            if r.startswith(("~~~", chr(96) * 3)):
                codice = not codice
                continue
            if codice or len(r) < 13 or r.startswith(("---", '  - "[[', "<!--", "!", "related:", "tags:")):
                continue
            if ambito and not proprio and not corrisponde(ambito, r):
                continue
            x = pulito(r)
            if x:
                yield f"Obsidian · {p.stem} L{n}", x, firma[1] / 1e9


def classifica(query, righe, ambito):
    """Primo filtro testuale, poi riordino per significato e varietà delle fonti."""
    parole_q = termini(query) - termini(ambito)
    candidati = []
    presenti = set()
    for fonte, x, ts in righe:
        if not x or x in presenti:
            continue
        presenti.add(x)
        overlap = len(termini(fonte + " " + x) & parole_q) / max(1, len(parole_q))
        bonus = 0.12 if fonte.startswith(("Decisione", "Prossimo passo", "Gmail", "Posta")) else 0
        candidati.append((overlap + bonus, ts, fonte, x))
    candidati.sort(reverse=True)
    scelti = []
    conti = Counter()
    # Evita che una singola nota lunga occupi l’intera selezione.
    per_nota = Counter()
    for a in candidati:
        gruppo = a[2].split(" · ")[0]
        if gruppo == "Obsidian":
            file = a[2].rsplit(" L", 1)[0]
            if per_nota[file] >= (20 if ambito else 4):
                continue
            per_nota[file] += 1
        if conti[gruppo] < (80 if gruppo == "Obsidian" else 14):
            scelti.append(a)
            conti[gruppo] += 1
    if not scelti:
        return [], False
    v = similarita([query] + [x[3] for x in scelti])
    punteggi = []
    for i, (peso, ts, fonte, x) in enumerate(scelti):
        sim = v[i] if v is not None else 0
        if (not ambito or fonte.startswith("Scambio · ")) and peso <= 0.12 and sim < 0.57:
            continue
        punteggi.append((0.58 * sim + 0.42 * peso, ts, fonte, x))
    voci = []
    conti.clear()
    for _, _, fonte, x in sorted(punteggi, reverse=True):
        gruppo = fonte.split(" · ")[0]
        if conti[gruppo] < (3 if gruppo == "Obsidian" else 2):
            voci.append(fonte + "\n" + x)
            conti[gruppo] += 1
    return voci[:9], v is not None


def cerca(env, db, progetto, frase, reale, remoto, *, spazio_mac=None):
    c = parole(frase)
    esplicita = re.match(
        r"^(?:(?:cerca|trova|consulta|ricerca|guarda|riprendi) (?:in |nella |la )?)?(?:memoria semantica|memoria locale|memoria trasversale|memoria)(?: su| di| per)? (.+)$",
        c,
    )
    if not esplicita and (not _STATO.match(c) or c in ("come va", "come va oggi", "come procede")):
        return None
    if (
        re.search(r"\b(?:invia|manda|pubblica|spedisc\w*|scrivi|elimina|whatsapp|mac|meteo)\b", c)
        and not esplicita
    ):
        return None
    if esplicita and remoto:
        return "Signore, la consultazione delle fonti incrociate è disponibile sul Mac.", {}
    if esplicita and not pulito(frase):
        return "Signore, mi indichi un argomento senza dati riservati.", {}
    testo_originale = esplicita[1] if esplicita else c
    query = parole(regole.applica(db, progetto, testo_originale))
    q = None
    if crm.attivo(env):
        try:
            q = crm.quadro(env, reale=reale)
        except crm.ERRORI:
            pass
    match = clienti((q or {}).get("contatti", []), query)
    if len(match) > 1:
        return "Signore, mi indichi un cliente alla volta per tenere separati i fascicoli.", {}
    scheda = match[0] if match else None
    ambito = scheda["nome"] if scheda else progetto or ""
    fatti = [
        r
        for r in regole.elenco(db, progetto)
        if r["tipo"] == "fatto"
        and (not r["ambito"] or r["ambito"] == parole(ambito))
        and (corrisponde(r["chiave"], query) or ambito and corrisponde(ambito, r["chiave"]))
    ]
    if not esplicita and not scheda and not fatti and not (ambito and corrisponde(ambito, c)):
        return None
    if remoto:
        return "Signore, la consultazione delle fonti incrociate è disponibile sul Mac.", {}
    if not termini(query) and not ambito:
        return "Signore, mi indichi cliente o argomento da cercare.", {}
    righe = []
    voce = ""
    if fatti:
        voce = "Correzione confermata. " + fatti[0]["valore"]
        righe.extend("Correzione personale · " + regole.riga(r) for r in fatti[:3])
    fonti = list(
        conversazioni(db, ambito, query, spazio_mac=spazio_mac, cliente=scheda["nome"] if scheda else "")
    )
    if scheda:
        stato = scheda["stato_fonte"] or scheda["fase"]
        azione = scheda["azione"]
        if scheda["fase"] == "persa":
            stato = "Trattativa persa. Nessun sollecito."
            azione = ""
        voce = (
            voce or f"Per {ambito} risulta quanto segue. {stato[:1].upper() + stato[1:].rstrip(chr(46))}."
        )
        if fatti:
            righe.append("La correzione personale non modifica la scheda. Verificare eventuali differenze.")
        righe.append(f"CRM · {ambito} · {scheda['fase']}\n{stato}\n{azione}".strip())
        messaggi = list(posta(q, scheda))
        fonti.extend(messaggi)
        if not messaggi or q["posta"]["stato"] != "ok":
            righe.append("Storico email non verificabile integralmente.")
    try:
        fonti.extend(note(env, ambito, scheda, c))
    except OSError:
        righe.append("Archivio delle note non accessibile.")
    voci, sem = classifica(query, fonti, ambito)
    if not voce:
        voce = (
            "Ho trovato riferimenti nelle fonti locali. Verifichi gli estratti."
            if voci
            else "Non ho trovato riferimenti locali sufficienti."
        )
    metodo = "Confronto semantico italiano sul Mac" if sem else "Confronto testuale locale"
    testo = "\n\n".join(righe + [metodo + " · estratti storici da verificare"] + voci)
    extra = {}
    if esplicita:
        token = regole.riferimento(db, progetto, testo_originale)
        if token:
            extra["direzione_id"] = token
    return regole.mostra("Memoria · " + (ambito or query[:65]), voce, testo, **extra)
