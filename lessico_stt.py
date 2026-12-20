"""Lessico per azienda, senza espressioni regolari fornite dal file."""

import json
import os
import re
from functools import lru_cache
from pathlib import Path


def termini():
    file = os.environ.get("JARVIS_LESSICO_AZIENDA")
    if not file:
        return ()
    try:
        p = Path(file).expanduser()
        if p.stat().st_size > 32768:
            return ()
        dati = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ()
    v = dati.get("termini") if isinstance(dati, dict) else None
    if not isinstance(v, list):
        return ()
    return tuple(
        dict.fromkeys(
            t.strip() for t in v[:100] if isinstance(t, str) and re.fullmatch(r"[^\W_][\w ’'-]{0,62}", t)
        )
    )


@lru_cache(maxsize=2)
def token_disponibili(file):
    return frozenset(line.rsplit(" ", 1)[0] for line in file.read_text().splitlines() if line.strip())


def vocabolario_vocale():
    # Suggerimenti per la decodifica, mai sostituzioni nel testo o consensi.
    voci = termini()
    if not voci:
        return ()
    comandi = ("con testo", "con il testo", "Ciao Jarvis", "Apri", "Apri il",
               "Prepara", "Preparami", "Aggiungi", "Scrivi", "Cerca", "Analizza",
               "nel Vault", "nel Second Brain", "Riprendi", "Cerca nel Vault",
               "Apri il Vault", "vault", "Ciao")
    return tuple(dict.fromkeys(voci + comandi))


def segmenta(parola, tokens, *, inverso=False):
    # A pari numero di pezzi le due direzioni privilegiano estremi diversi.
    # Resta sempre la medesima parola completa, anche per nomi nuovi.
    s = "▁" + parola
    n = len(s)
    segmenti = {n if inverso else 0: ()}
    for i in (range(n, 0, -1) if inverso else range(n)):
        if i not in segmenti:
            continue
        for j in (range(i) if inverso else range(n, i, -1)):
            t = s[j:i] if inverso else s[i:j]
            if t in tokens and (j not in segmenti or len(segmenti[j]) > len(segmenti[i]) + 1):
                segmenti[j] = (t, *segmenti[i]) if inverso else (*segmenti[i], t)
    return segmenti.get(0 if inverso else n, ())


@lru_cache(maxsize=4)
def suggerimenti(voci, tokens):
    frasi = []
    for voce in voci:
        for inverso in (False, True):
            parti = [segmenta(p, tokens, inverso=inverso) for p in voce.split()]
            if parti and all(parti):
                frasi.append(" ".join(t for p in parti for t in p))
    return "/".join(dict.fromkeys(frasi))


# Un nome di lettera può anche essere una parola. Ricomporre le sigle
# soltanto nello spazio riservato al servizio di una richiesta dettata.
_LETTERE = dict(zip("ACEGIMOPRS", "a ci e gi i emme o pi erre esse".split()))
_SERVIZIO = re.compile(
    r"^(?:(?:ciao|jarvis|giarvis|per favore|mi|puoi|vorrei|devo|fare|fai|fammi|"
    r"prepara(?:mi|re)?|un|il|una|la)[, ]+){0,9}"
    r"(?:preventivo|progetto|servizio|integrazione|pacchetto|consulenza|analisi|strategia) +", re.I
)


def sigla_tecnica(testo):
    inizio = _SERVIZIO.match(testo)
    if not inizio or re.search(
        r'[@:/«»“”\\"]|\b(?:testo|codice|conferm\w*|non|invi\w*|mand\w*|spedisci|annulla|paga|salva)\b',
        testo, re.I,
    ):
        return testo
    seguito = testo[inizio.end():]
    for sigla in ("SEO", "GEO", "CRM", "API"):
        lettere = r"[ .-]+".join(f"(?:{c}|{_LETTERE[c]})" for c in sigla)
        forme = [lettere, sigla]
        if sigla == "SEO":
            forme.append(r"se +io")
        m = re.match(
            "(?:" + "|".join(forme) + r")(?=[.!?]*$|[, ]+"
            r"(?:per (?!(?:esempio|caso|primo|favore|lavoro|ora|oggi|domani|te|me|questo)\b)|da (?:\d|[a-z]+ euro)|tecnic[ao]\b|locale\b|e-commerce\b))",
            seguito, re.I,
        )
        if m:
            return testo[:inizio.end()] + sigla + seguito[m.end():]
    return testo


def uniforma(testo, voci):
    if not voci:
        return testo
    mappa = {t.casefold(): t for t in voci}
    pattern = (
        r"(?<![\w-])(?:"
        + "|".join(re.escape(t) for t in sorted(voci, key=len, reverse=True))
        + r")(?![\w-])"
    )
    return re.sub(pattern, lambda m: mappa.get(m[0].casefold(), m[0]), testo, flags=re.I)
