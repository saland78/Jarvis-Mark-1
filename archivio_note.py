"""Indice volatile del vault, estratti letterali e attività con scadenza esplicita."""
import os
import re
import stat
import threading
from pathlib import Path

import aree_lettura as aree
from azioni_file import _directory

_RICHIESTA = re.compile(
    r"^(?:(?:mi |puoi |puoi anche |potresti )?)(?:cerca(?:mi|re)?|trova(?:mi|re)?|controlla(?:re)?|"
    r"consulta(?:re)?|leggi|leggere|mostrami|cosa (?:ho scritto|trovi|sai)|guarda(?:re)?) "
    r"(?:(?:ne[li]|su[l]?|in|da[l]?|il) )?(?:mio )?(?:second brain|obsidian|vault|archivio|banca dati)"
    r"(?: (?:le note|gli appunti|qualcosa))?(?: (?:su|di|per|che riguardano|riguardo a))? (.+)$")
_INVERSA = re.compile(r"^(?:cerca|trova|mostrami|leggi|cosa ho scritto su) (.+?) (?:nel|su|in|dal) "
                       r"(?:mio )?(?:second brain|obsidian|vault|archivio|banca dati)$")
_PRIVATO = re.compile(r"password|secret|\btoken\b|credenzial|api[_ -]?key|bearer |sk-[\w-]{10,}|BEGIN .*PRIVATE KEY", re.I)
_TASK = re.compile(r"^\s*[-+*]\s+\[ \]\s+(.+)")
_DATA = re.compile(r"(?:📅|\b(?:scade|scadenza|due)\s*[:=]{0,2})\s*(\d{4}-\d\d-\d\d)\b", re.I)
_blocco = threading.Lock()
_indice = {}


def argomento(comando):
    m = _RICHIESTA.fullmatch(comando) or _INVERSA.fullmatch(comando)
    return m[1].strip() if m else None


def _leggi(radice, parti):
    with _directory(radice, parti[:-1]) as cartella:
        fd = os.open(parti[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=cartella)
        with os.fdopen(fd, "rb") as f:
            s = os.fstat(fd)
            if not stat.S_ISREG(s.st_mode) or s.st_nlink != 1 or s.st_size > 2_000_000:
                return None
            dati = f.read(2_000_001)
            if len(dati) > 2_000_000:
                return None
            return dati.decode("utf-8-sig", "replace")


def note(env):
    esito = aree.stato("second brain", env)
    if esito.codice != "ok":
        with _blocco:
            _indice.clear()
        if esito.codice == "vuota":
            return {}
        raise OSError(esito.messaggio)
    root = Path(esito.percorso)
    with _blocco:
        vecchio = _indice.get(root, {})
        nuovo = {}
        for base, cartelle, files in os.walk(root, followlinks=False):
            cartelle[:] = [n for n in cartelle if not aree._ESCLUDI.search(n) and not aree._RAMI_PESANTI.match(n)
                           and not os.path.islink(os.path.join(base, n))]
            for nome in files:
                if not nome.lower().endswith(".md") or aree._ESCLUDI.search(nome):
                    continue
                p = Path(base, nome)
                rel = p.relative_to(root)
                try:
                    st = p.lstat()
                    if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1:
                        continue
                    firma = st.st_ino, st.st_mtime_ns, st.st_ctime_ns, st.st_size
                    if rel in vecchio and vecchio[rel][0] == firma:
                        nuovo[rel] = vecchio[rel]
                        continue
                    testo = _leggi(root, rel.parts)
                    if testo is not None:
                        nuovo[rel] = firma, testo, testo.casefold()
                except OSError:
                    continue
        _indice.clear()
        _indice[root] = nuovo
        return nuovo


def cerca(env, query):
    parole = list(dict.fromkeys(t for t in re.findall(r"\w+", query.casefold()) if len(t) >= 2
                               and t not in {"del", "della", "di", "per", "sul", "la", "il", "le", "su"}))
    if not parole or len(parole) > 12:
        return "Mi indichi poche parole da cercare nelle note.", {}
    try:
        archivio = note(env)
    except OSError:
        return "Non riesco ad accedere alle note. La ricerca è rimasta sul Mac.", {}
    risultati = []
    for p, (firma, testo, minuscolo) in archivio.items():
        if p.parts[:2] == ("workspace","Jarvis") and not any(t in parole for t in ("jarvis","diario","whatsapp","conversazioni")):
            continue
        nome = p.stem.casefold()
        if not all(t in nome or t in minuscolo for t in parole):
            continue
        blocchi = []
        for n, riga in enumerate(testo.splitlines(), 1):
            if not riga.strip() or _PRIVATO.search(riga):
                continue
            r = riga.casefold()
            punti = sum(1 for t in parole if t in r)
            if not punti and not all(t in nome for t in parole):
                continue
            inizio = max(0, min((r.find(t) for t in parole if t in r), default=0) - 65)
            estratto = riga[inizio:inizio+280].strip()
            blocchi.append((punti, -n, estratto))
        if blocchi:
            punti, neg, estratto = max(blocchi)
            risultati.append((sum(t in nome for t in parole) * 2 + punti, firma[1], str(p), -neg, estratto))
    righe = [f"{p} · riga {n}\n{r}" for _, _, p, n, r in sorted(risultati, reverse=True)[:6]]
    voce = (f"Ho trovato {len(risultati)} note. Gli estratti sono nel pannello." if len(risultati) > 1
            else "Ho trovato una nota. L’estratto è nel pannello." if righe else "Non ho trovato corrispondenze nelle note consultate.")
    return voce, {"voce_pubblica": True, "pannello": "lettura", "dati_pannello": {"titolo": "Second Brain · " + query,
            "testo": "\n\n".join(righe) or voce, "consultate": len(archivio), "corrispondenze": len(risultati)}}


def scadenze(archivio, giorno):
    for p, (_, testo, _) in archivio.items():
        codice = False
        for n, riga in enumerate(testo.splitlines(), 1):
            if riga.lstrip().startswith(("```", "~~~")):
                codice = not codice
            if codice or _PRIVATO.search(riga):
                continue
            voce, quando = _TASK.match(riga), _DATA.search(riga)
            if voce and quando and quando[1] == giorno.isoformat():
                yield f"{p} · riga {n} · {voce[1][:155]}"


def riepilogo(env):
    try:
        archivio = note(env)
    except OSError:
        return "Non riesco ad accedere alle note sul Mac.", {}
    recenti = sorted(archivio, key=lambda p: archivio[p][0][1], reverse=True)[:8]
    righe = [f"Note consultabili · {len(archivio)}", "Ultime modifiche"]
    for p in recenti:
        estratto = next((r.strip()[:165] for r in archivio[p][1].splitlines()
                         if len(r.strip()) >= 12 and not _PRIVATO.search(r)), "")
        righe.append(f"{p}\n{estratto}")
    return f"Ho trovato {len(archivio)} note consultabili. Ho mostrato le più recenti.", {
        "voce_pubblica": True, "pannello": "lettura",
        "dati_pannello": {"titolo":"Second Brain · Obsidian", "testo":"\n\n".join(righe), "consultate":len(archivio)}}
