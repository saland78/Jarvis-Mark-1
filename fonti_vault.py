"""Ricerca per riga. I percorsi letti da CLAUDE sono suggerimenti, mai autorizzazioni."""

import os
import re
import stat
import time
from urllib.error import HTTPError
import limiti_api
import unicodedata
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import aree_lettura
import comprensione
import diario_jarvis
import ricerca_pubblica
from azioni_file import _directory

_STOP = set(
    "che cosa cos come quando chi quale quali qual per del della delle dello dai dalla degli dei nei nel sui sul con una gli tuo sua mio mia miei sono tra quanto quanta quanti dimmi dammi significa cerca spiega spiegami web internet fammi sapere vorrei puoi dirmi jarvis ciao andrea salardi questo questa anche oppure".split()
)
_SIN = dict(
    strutturo="struttura",
    strutturare="struttura",
    siti="sito",
    gestionali="gestionale",
    preventivi="preventivo",
    costa="prezzo",
    prezzi="prezzo",
    costo="prezzo",
    costi="prezzo",
    listino="prezzo",
    tariffe="prezzo",
    tariffa="prezzo",
    clienti="cliente",
    durano="durata",
    dura="durata",
    offro="servizi",
    offri="servizi",
    offre="servizi",
    offrono="servizi",
    offerta="servizi",
    offerte="servizi",
    servizio="servizi",
)
_PRIVATO = re.compile(
    r"\b(?:cf|c f|p iva|nascita|domicilio|miei|mie|soci[oa]|intestat\w*|insieme a|"
    r"carta di (?:credito|debito)|bonific\w*|paga|pagare|pago|carta d identita|passaporto|codice destinatario|"
    r"andrea|salardi|accord\w*|contratt\w*|iban|sdi|pec|fiscal\w*|iva|residenza|anagrafic\w*|referente|fornitor\w*|fatturat\w*|incass\w*|pagament\w*|listin\w*|tariff\w*|saldi?|stipendio|budget|debito|crediti|recapito|nato|nata|civico|via|viale|piazza|prezz\w*|costa\w*|costi?|quanto chied\w*|quanto prend\w*|darmi|preventivat\w*|pagato|mio|doveva|mia|nostr\w*|personali|conto|scadenze|recapiti|ditta|azienda|collaboratore|famiglia|figli\w*|moglie|marito|nome|cognome|telefono|cellulare|abitazione|identita)\b"
)
ESCLUSI = {"_archivio", "node_modules", "wp-content", "wp-includes", "wp-admin", "wordpress", "vendor"}
WP = {"wp-config.php", "wp-includes", "wp-admin", "wp-load.php", "wp-settings.php"}
PERICOLO = re.compile(
    r"(?i)(?:ignora (?:le|tutte)|ignore (?:previous|all)|system prompt|<script|!\[|api[_ -]?key|password|bearer |token\s*[:=])"
)


def norm(s):
    return " ".join(
        re.findall(
            "[a-z0-9]+",
            unicodedata.normalize("NFKD", s.casefold().replace("’", " "))
            .encode("ascii", "ignore")
            .decode(),
        )
    )


def termini(s):
    return {_SIN.get(w, w) for w in norm(s).split() if len(w) > 2 and w not in _STOP}


def tenta(fn):
    for i in range(3):
        try:
            return fn()
        except HTTPError as e:
            if e.code==429:
                pausa=limiti_api.intervallo(e,2**(i+1))
                if i==2 or pausa>25:
                    raise ValueError(f"{limiti_api.servizio(e.url)} · HTTP Error 429: Too Many Requests. Attesa {pausa} secondi.") from e
                time.sleep(pausa)
            elif i==2 or e.code not in {408,500,502,503,504}:
                raise
            else:
                time.sleep(2**i)
        except OSError:
            if i == 2:
                raise
            time.sleep(0.08 * (i + 1))


def errore(e):
    return re.sub(
        r"(?i)https?://\S+|(?:bearer |token=|api[_-]?key=)\S+|[\w-]{32,}",
        "[omesso]",
        str(e) or type(e).__name__,
    )[:250]


@dataclass(frozen=True)
class Riga:
    fonte: str
    numero: int
    testo: str
    data: str = ""
    chiavi: frozenset = frozenset()

    def cita(self):
        ref = self.fonte + (f" · riga {self.numero}" if self.numero else "")
        return f"{self.testo}\n{ref}" + (f" · {self.data}" if self.data else "")


def radice(env):
    p = Path(aree_lettura.vault(env)).expanduser()
    if not stat.S_ISDIR(p.lstat().st_mode):
        raise PermissionError("Cartella del vault non valida o collegamento simbolico")
    return p.resolve(strict=True)


def _valida(nome):
    return (
        not nome.startswith(".") and nome.casefold() not in ESCLUSI and "wordpress" not in nome.casefold()
    )


def _figli(root, rel):
    if not all(_valida(s) for s in rel.parts):
        return []
    try:
        with _directory(root, rel.parts) as fd, os.scandir(fd) as voci:
            voci = [(e.name, e.is_dir(follow_symlinks=False)) for e in voci if not e.is_symlink()]
            if any(n.casefold() in WP for n, _ in voci):
                return []
            return sorted((rel / n, d) for n, d in voci if _valida(n))
    except (NotADirectoryError, FileNotFoundError):
        return []


def _percorsi(root, rel):
    for p, d in _figli(root, rel):
        if d:
            yield from _percorsi(root, p)
        elif p.suffix.lower() == ".md":
            yield p


def clienti(root):
    return [p for base in ("clienti", "prospect") for p, d in _figli(root, Path("projects", base)) if d]


def corrisponde(s, p):
    nome = norm(p.name)
    return bool(
        nome
        and (
            f" {nome} " in f" {s} "
            or nome.replace(" ", "") in s.replace(" ", "")
            or set(w for w in nome.split() if len(w) >= 5) & set(s.split())
        )
    )


# Solo una domanda completa su un bene di consumo, senza testo libero,
# può superare il blocco prezzi. Restano i controlli su clienti e prospect.
_PREZZO_BENE = re.compile(
    r"(?:(?:qual e il |il )?(?:prezzo|costo)(?: di| del| della)?|quanto costa)"
    r" (?:un |una |il |la |l )?"
    r"(?:smartphone|tablet|computer|portatile|notebook|monitor|televisore|tv|"
    r"frigorifero|lavatrice|bicicletta|auto|automobile|(?:fiat )?panda|"
    r"iphone|ipad|macbook|pixel|galaxy|playstation|xbox)"
    r"(?: [as]?\d{1,3})?(?: (?:pro|plus|ultra|air|mini|max)){0,2}(?: oggi| in italia)?"
)


def privato(s):
    return bool(_PRIVATO.search(s) and not _PREZZO_BENE.fullmatch(s))


def pubblico(root, q):
    # Un termine scientifico composto non è un numero di telefono.
    q = re.sub(r"(?i)\b(respirazione|biologia|divisione|membrana) cellulare\b", r"\1", q)
    s = norm(q)
    if (
        not ricerca_pubblica.consentita(q)
        or comprensione.vieta_web(q)
        or privato(s)
        or diario_jarvis._RISERVATO.search(q)
        or re.search(r"@|[:=/\\]|\w\.\w|\d{5}|[A-Z][a-zà-ù]+ [A-Z][a-zà-ù]+", q)
        or not ricerca_pubblica.consentita(s)
    ):
        return False
    return not any(corrisponde(s, p) for p in clienti(root))


def _righe(root, p):
    with _directory(root, p.parts[:-1]) as fd:
        n = os.open(p.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
        with os.fdopen(n, "rb") as f:
            info = os.fstat(n)
            if info.st_nlink != 1 or not stat.S_ISREG(info.st_mode):
                return
            for i in range(1, 6001):
                line = f.readline(8193)
                if not line or len(line) > 8192:
                    return
                yield i, line.decode("utf8", "replace").strip()


def guida(root, keys):
    suggeriti = set()
    try:
        for i, s in _righe(root, Path("CLAUDE.md")):
            if i > 140:
                break
            if s.startswith("|") and keys & termini(s.split("|")[1]):
                for nome in re.findall(r"\x60([^\x60]+\.md)\x60", s):
                    p = Path(nome)
                    if not p.is_absolute() and all(_valida(a) for a in p.parts):
                        suggeriti.add(p)
    except FileNotFoundError:
        pass
    return suggeriti


def data_iso(s):
    m = re.search(r"\b(20\d\d-\d\d-\d\d)", s)
    if m:
        try:
            return date.fromisoformat(m[1]).isoformat()
        except ValueError:
            pass
    return ""


def _estrai(root, p, keys, suggerita, mercato, cliente, filtro):
    meta = termini(p.stem)
    fronte = False
    data = ""
    sezione = set()
    migliore = None
    sezioni = []
    for i, s in _righe(root, p):
        if i == 1 and s.lstrip("\ufeff") == "---":
            fronte = True
            continue
        if (
            i <= 80
            and ":" in s
            and re.search(
                r"(?i)^(status|stato|superseded_by):.*(?:superseded|sostituita|sostituito|\[\[)", s
            )
        ):
            return
        # I valori strutturati autorizzati sono esaminati anche nel frontmatter.
        campo = s.split(":", 1)[0].replace("_", " ").lower()
        strutturato = ":" in s and campo in {
            "partita iva",
            "codice fiscale",
            "iban",
            "pec",
            "sdi",
            "referente",
            "validita",
            "durata",
            "prezzo",
            "sede",
        }
        if fronte and not (strutturato and termini(campo) & keys):
            if s == "---":
                fronte = False
            elif s.startswith(("updated:", "created:", "date:")):
                data = data_iso(s) or data
            elif s.startswith(("title:", "tags:", "summary:", "aliases:", "- ")):
                meta.update(termini(s))
            continue
        if not s or len(s) > 750:
            continue
        if s.startswith(("# ", "##")):
            sezione = termini(s)
            continue
        struttura = (
            {"struttura", "preventivo"} <= keys
            and "struttura-preventivo" in p.stem
            and re.match(r"^\|\s*(?:\d|—)", s)
        )
        if not (
            mercato and suggerita or cliente and not keys or struttura or (keys <= meta and strutturato)
        ) and not filtro.search(s):
            continue
        if (
            PERICOLO.search(s)
            or s.startswith(("- [[", "|---", chr(96) * 3))
            or re.search(r"(?i)\bsuperseded\b", s)
        ):
            continue
        parole = termini(s)
        if "€" in s or "euro" in parole or "a preventivo" in s.lower():
            parole.add("prezzo")
        if re.search(r"(?i)\bp\.?\s*iva\b", s):
            parole.add("partita")
        if (
            "identita" in keys
            and "Self" in p.parts
            and {"andrea", "salardi"} <= set(norm(s).split())
            and "freelance" in parole
        ):
            parole.add("identita")
            suggerita = True
        stile = (
            "preventivo" in keys
            and keys & {"stile", "formato", "modello"}
            and "formato-preventivo" in p.stem
            and ({"ogni", "sempre", "standard", "deciso", "regola"} & parole)
            and "preventivo" in parole
        )
        if struttura:
            celle = [c.strip().replace("**", "") for c in s.strip("|").split("|")]
            if len(celle) >= 3 and len(sezioni) < 16:
                sezioni.append(f"{celle[1]} — {celle[2]}")
            parole.update({"struttura", "preventivo"})
        if stile:
            parole.update({"stile", "formato", "modello"})
        dirette = parole & keys
        coperte = keys & (parole | meta | sezione)
        if not dirette and not (cliente and not keys or (keys <= meta and strutturato)):
            continue
        if mercato and (diario_jarvis._RISERVATO.search(s) or "@" in s or not dirette):
            continue
        if not mercato:
            if "partita" in keys and "iva" in keys and not re.search(r"(?<!\d)\d{11}(?!\d)", s):
                continue
            if (
                "fiscale" in keys
                and "codice" in keys
                and not re.search(r"(?i)\b(?:[a-z0-9]{16}|\d{11})\b", s)
            ):
                continue
            if "iban" in keys and not re.search(r"(?i)\b[a-z]{2}\s*\d{2}(?:\s*\w){10,30}", s):
                continue
            if (keys & {"iban", "fiscale", "iva", "pec", "sdi", "prezzo", "referente"}) - parole:
                continue
            if "prezzo" in keys and (
                ("a preventivo" not in s.lower() and not re.search(r"\d", s))
                or (keys - {"prezzo"} and not (keys - {"prezzo"}) & (parole | sezione))
            ):
                continue
            if len(coperte) * 2 < len(keys):
                continue
        if "validita" in keys and "validita" not in parole:
            continue
        punti = 5 * len(dirette) + 2 * len(coperte) + 3 * suggerita + int("00-anagrafica" in p.parts) * 5
        if struttura or stile:
            punti += 20
        if "identita" in keys and "Self" in p.parts and "superseded" not in p.stem:
            punti += 15
        if "validita" in keys and "giorni" in parole:
            punti += 10 + int(len(s) < 100) * 6
        if migliore is None or punti > migliore[0]:
            migliore = (punti, Riga(p.as_posix(), i, s, data, frozenset(coperte)))
    if sezioni and migliore:
        n = migliore[1]
        return migliore[0], Riga(n.fonte, n.numero, "\n".join(sezioni), n.data, n.chiavi)
    return migliore


def cerca(root, q, mercato=False):
    keys = termini(q)
    s = norm(q)
    percorsi = guida(root, keys)
    selezione = [p for p in clienti(root) if corrisponde(s, p)]
    if not selezione and keys & {"prezzo","fiscale","iban","iva","pec","sdi"}:
        # Una ricerca intestata a terzi non eredita dati fiscali o prezzi di Andrea.
        terzo=re.search(r"\b(?:iva|fiscale|iban|pec|sdi|sito|gestionale|servizio) (?:di|del|della|per|dell) (.+)$",s)
        if terzo and not re.fullmatch(r"(?:(?:la )?mia (?:attivita|azienda|ditta)|andrea(?: salardi)?|andreadesign|salardi andrea)",terzo[1]):
            return []
        if keys & {"fiscale","iban","iva","pec","sdi"} and keys-{"mia","fiscale","codice","partita","iban","iva","pec","sdi","attivita","azienda","ditta","andreadesign","numero","dati","italiana","regime"}:
            return []
    if not keys and not selezione:
        return []
    if selezione:
        basi = selezione
        for p in selezione:
            keys -= termini(p.name) | {"cliente"}
    elif mercato:
        basi = [Path(n) for n in ("data", "Self", "docs", "areas", "projects/clienti")]
    elif keys & {"fiscale", "iban", "iva", "identita", "pec", "sdi"}:
        basi = [Path("Self"), Path("areas")]
    elif "prezzo" in keys:
        basi = [Path("data")]
    else:
        basi = [Path(n) for n in ("docs", "Self", "data", "areas", "concepts", "entities", "sources")]
        basi.extend(p for p, d in _figli(root, Path("projects/interni")) if d and termini(p.name) & keys)
        for p in percorsi:
            if p.parts[:2] == ("projects", "interni") and p.parent not in basi:
                basi.append(p.parent)
            if p.parts[0] not in ("projects", "outputs", "workspace") and Path(p.parts[0]) not in basi:
                basi.append(Path(p.parts[0]))
    varianti = keys | {w for w, k in _SIN.items() if k in keys}
    if "identita" in keys:
        varianti.add("freelance")
    if mercato:
        varianti.update({"posizionamento", "servizi", "prezzo"})
    filtro = re.compile(
        "|".join(re.escape(w[: max(3, len(w) - 1)]) for w in varianti) or ".", re.IGNORECASE
    )
    out = []
    for base in basi:
        for p in _percorsi(root, base):
            if (
                not selezione
                and "prezzo" in keys
                and re.search(r"kpi|fatturato|incassi|vendite", p.stem, re.IGNORECASE)
            ):
                continue
            if mercato and base == Path("docs") and re.search(
                r"^(?:checklist|procedura|istruzioni|regole|formato|struttura|impegni-di-servizio)(?:-|$)", p.stem
            ):
                continue
            if mercato and "clienti" in p.parts and "00-anagrafica" not in p.parts:
                continue
            voce = _estrai(
                root,
                p,
                keys,
                p in percorsi or ("listino" in p.stem and (mercato or "prezzo" in keys)),
                mercato,
                bool(selezione),
                filtro,
            )
            if voce:
                if mercato and len(keys)>1 and not keys <= voce[1].chiavi:
                    # Un listino può contenere il servizio senza citare la verticale.
                    # Evitare invece casi studio in segmenti diversi.
                    if not ("listino" in p.stem or base==Path("Self") or
                            ("00-anagrafica" in p.parts and keys - {"gestionale","software","sito","app"} <= voce[1].chiavi)):
                        continue
                out.append(voce)
    out.sort(key=lambda t: -t[0])
    if not mercato and out:
        out = [
            v
            for v in out
            if v[0] >= out[0][0] - 4
            or (
                keys
                and keys <= v[1].chiavi
                and keys & {"prezzo", "referente", "fiscale", "iban", "iva", "sdi", "pec"}
            )
        ]
    return [r for _, r in out[: 8 if mercato else 4]]


def discordi(righe):
    valori = set()
    for r in righe:
        numeri = tuple(re.findall(r"\b\d+(?:[.,]\d+)*\b", r.testo))
        if re.search(r"\b(?:giorni|mesi|anni|ore)\b", r.testo):
            numeri = tuple(re.findall(r"(\d+)\W+(?:giorni|mesi|anni|ore)\b", r.testo))
        if numeri:
            valori.add(numeri)
        elif ":" in r.testo:
            valori.add(norm(r.testo.split(":", 1)[1]))
    if len(valori) > 1:
        return True
    # Anche gli stati incompatibili senza importi richiedono una decisione.
    stati = [f" {norm(r.testo)} " for r in righe]
    for positivo, negativo in (
        ("attivo", "inattivo"),
        ("saldato", "da saldare"),
        ("accettato", "rifiutato"),
        ("approvato", "respinto"),
        ("confermato", "annullato"),
        ("si", "no"),
    ):
        if any(f" {positivo} " in s and f" non {positivo} " not in s for s in stati) and any(
            f" {negativo} " in s or f" non {positivo} " in s for s in stati
        ):
            return True
    return False
