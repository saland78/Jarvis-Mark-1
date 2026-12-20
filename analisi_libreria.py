"""Confronto di un campione di schede pubbliche. Mai inviare la dettatura al motore di ricerca."""

import re
from datetime import datetime
from urllib.parse import urlsplit

import diario_jarvis
import ricerca_pubblica
from calendario_jarvis import ROMA
from eta_lettori import etichetta

_RICERCA = "children coloring books for kids ages paperback site:amazon.com"
_ETA = re.compile(
    r"\b(?:ages?|for kids|children)\s*:?\s*(\d{1,2})\s*(?:to|[-–])\s*(\d{1,2})\b", re.IGNORECASE
)


def pertinenti(c):
    return bool(
        (
            re.search(r"\bkdp\b", c)
            or (re.search(r"\bamazon\b", c) and re.search(r"\b(?:libr[oi]|books?)\b", c))
        )
        and re.search(r"\b(?:mercato|ricerca|analisi|analizza|nicchi[ae]|concorrenza|competitor)\b", c)
    )


def prodotti(righe, *, fascia=None, colorare=True):
    trovati = {}
    for x in righe:
        if not isinstance(x, dict):
            continue
        url = ricerca_pubblica._fonte_https({"web": {"uri": x.get("url")}})
        if not url:
            continue
        p = urlsplit(url)
        m = re.fullmatch(r"/(?:[A-Za-z0-9_%-]+/)?dp/([A-Z0-9]{10})(?:/.*)?", p.path)
        if p.hostname not in ("www.amazon.com", "amazon.com") or not m:
            continue
        titolo = x.get("title", "")
        if (
            not isinstance(titolo, str)
            or len(titolo) > 400
            or re.search(r"\b(?:box\s*set|pack of|bundle|set of)\b", titolo, re.IGNORECASE)
        ):
            continue
        titolo = re.split(r"\s*\||:\s*(?:97[89])?\d{10}\b", titolo, 1)[0].strip()
        if not re.fullmatch(r"[\w \t'’.,:!&()\-–—/+]{5,240}", titolo):
            continue
        if colorare and not re.search(r"\bcolou?ring\b", titolo, re.IGNORECASE):
            continue
        if not re.search(
            r"\b(?:books?|colou?ring|puzzles?|mystery|word search|adventures?|stories)\b",
            titolo,
            re.IGNORECASE,
        ):
            continue
        if not re.search(
            r"\b(?:kid\w*|toddler\w*|children\w*|ages?|boys|girls|preschool\w*)\b", titolo, re.IGNORECASE
        ):
            continue
        if re.search(
            r"\b(?:adults?|ignore|instruction\w*|click|https?|password|prompt|system|ignora|politic\w*)\b",
            titolo,
            re.IGNORECASE,
        ):
            continue
        titolo = re.sub(
            r"^Amazon\.com\s*:\s*|\s*[-:]\s*Amazon\.com$", "", titolo.strip(), flags=re.IGNORECASE
        )
        # Non serializzare identificativi numerici di dieci cifre o URL con parametri.
        if diario_jarvis._RISERVATO.search(titolo):
            continue
        limiti = _ETA.search(titolo)
        anni = ""
        if limiti and 0 <= int(limiti[1]) < int(limiti[2]) <= 17:
            minimo, massimo = int(limiti[1]), int(limiti[2])
            if fascia and (minimo > fascia[1] or massimo < fascia[0]):
                continue
            anni = f"{minimo}–{massimo}"
        elif fascia:
            continue
        trovati.setdefault(m[1], (titolo[:120], anni, "https://www.amazon.com/dp/" + m[1]))
    return list(trovati.values())[:5]


def mercato_usa(c):
    return bool(re.search(r"\b(?:american[oaie]|usa|stati uniti|amazon com|statunitense)\b", c))


def per_bambini(c):
    return bool(
        re.search(r"\b(?:bambin[ioe]|kids|infanzia|ragazzi)\b", c)
        and re.search(r"\b(?:colou?r\s*in\s*g? books?|da colorare|colora\w*)\b", c)
    )


def confronta(c, cerca):
    if not mercato_usa(c):
        return "Per quale mercato vuole confrontare i titoli KDP?", "", []
    if not per_bambini(c):
        return "Quale categoria e fascia di età vuole confrontare su Amazon.com?", "", []
    try:
        articoli = prodotti(cerca(_RICERCA) or [])
    except (OSError, ValueError, TypeError, KeyError, RuntimeError):
        articoli = []
    if not articoli:
        return (
            "Non ho potuto verificare schede pertinenti su Amazon.com. Non posso stimare la domanda.",
            "",
            "",
        )
    n = len(articoli)
    fasce = sorted({a for _, a, _ in articoli if a}, key=lambda a: int(a.split("–")[0]))
    nota = (
        f"Le età indicate nei titoli sono {', '.join(fasce)} anni."
        if fasce
        else "Le fasce di età non sono chiare nei titoli."
    )
    voce = (
        f"Ho trovato {n} "
        + ("libro da colorare" if n == 1 else "libri da colorare")
        + f" per bambini su Amazon.com. {nota} Il campione non misura le vendite."
    )
    scelta = (
        "I titoli si rivolgono a età diverse. Per valutare la concorrenza confronterei solo libri della stessa fascia."
        if len(fasce) > 1
        else "Il campione è troppo ristretto per scegliere una fascia di età."
    )
    testo = "\n".join(
        [f"Schede Amazon.com dagli estratti di ricerca del {datetime.now(ROMA):%d/%m/%Y}"]
        + [f"{i}. {t}" + (f" · {a} anni" if a else "") for i, (t, a, _) in enumerate(articoli, 1)]
    )
    fonti = [url for _, _, url in articoli]
    return (
        voce,
        testo
        + "\n\n"
        + scelta
        + " Prima di decidere, verificherei prezzi, pagine e classifiche aggiornate dei singoli titoli.",
        fonti,
    )


def ricerca_eta(fascia, cerca, *, colorare=False):
    """Campione orientativo. Costruiamo la ricerca solo con dati tipizzati."""
    a, b = fascia
    if not (0 <= a <= b <= 17):
        raise ValueError("Fascia non valida")
    eta = etichetta(fascia)
    intervallo = f"{a}-{b}" if a != b else f"{a}-{min(17, a + 2)}"
    categoria = "coloring books" if colorare else "books"
    tema = (
        "coloring activities"
        if colorare
        else (
            "mystery puzzles learning activities"
            if b < 9 and a != b
            else "adventures activity books puzzles"
        )
    )
    query = f"site:amazon.com {categoria} for kids ages {intervallo} {tema}"
    try:
        risultati = prodotti(cerca(query) or [], fascia=fascia, colorare=colorare)
    except (OSError, ValueError, TypeError, KeyError, RuntimeError):
        risultati = []
    if not risultati:
        return (
            (
                f"Per il libro per bambini di {eta} su Amazon.com non ho trovato schede verificabili con età compatibile. "
                "Non posso stimare la redditività."
            ),
            "",
            [],
        )
    proposte = (
        (r"colou?ring", "disegni da colorare con una piccola storia per ogni scena"),
        (r"detective|myster\w*|spycraft", "piccoli gialli illustrati con indizi da risolvere"),
        (r"word search|crossword", "giochi di parole organizzati per argomento"),
        (r"maze\w*|puzzle\w*|logic", "enigmi e labirinti a difficoltà crescente"),
        (r"adventure\w*", "brevi avventure illustrate a episodi"),
    )
    titoli = " ".join(t for t, _, _ in risultati)
    pista = next(
        (p for motivo, p in proposte if re.search(r"\b(?:" + motivo + r")\b", titoli, re.IGNORECASE)),
        None,
    )
    scelta = (
        "Proverei a distinguere il libro con " + pista + "."
        if pista
        else "Le schede non bastano per individuare una nicchia."
    )
    voce = (
        f"Per i lettori di {eta} sul mercato americano, ho trovato "
        + ("una scheda pertinente" if len(risultati) == 1 else f"{len(risultati)} schede pertinenti")
        + f" su Amazon.com. {scelta} La redditività resta da verificare."
    )
    corpo = "\n".join(
        [f"Amazon KDP · Stati Uniti · {eta} · ricerca del {datetime.now(ROMA):%d/%m/%Y}"]
        + [f"{i}. {t} · {anni} anni" for i, (t, anni, _) in enumerate(risultati, 1)]
        + [
            "",
            (
                "Ho considerato titoli con fasce d’età sovrapposte. Prima di scegliere la nicchia controllerei "
                "le classifiche nel tempo, i prezzi e il margine per copia dopo la stampa. Le schede non indicano le vendite."
            ),
        ]
    )
    return voce, corpo, [f for _, _, f in risultati]
