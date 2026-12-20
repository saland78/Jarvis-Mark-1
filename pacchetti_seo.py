"""Catalogo SEO locale. Le opzioni mostrate sono legate alla versione della tabella."""

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

import diario_jarvis
import fonti_vault as f
import numeri_parlati
import preventivo_chat

FONTE = "docs/prodotto-seo-marketing.md"
_HEADER = ["pacchetto", "canone mensile", "per chi", "cosa include", "durata minima"]
_ORDINE = ("primo", "secondo", "terzo", "quarto", "quinto", "sesto")


@dataclass(frozen=True)
class Pacchetto:
    nome: str
    prezzo: str
    partenza: bool
    destinatari: str
    voci: tuple
    durata: str

    @property
    def canone(self):
        return ("da " if self.partenza else "") + self.prezzo + " euro al mese"


def _riga(celle, precedenti):
    if len(celle) != 5 or not all(celle):
        return
    nome, costo, target, incluso, durata = celle
    if not re.fullmatch(r"[\w -]{2,36}", nome) or f.norm(nome) in precedenti:
        return
    m = re.fullmatch(r"(da )?(\d{1,5}|\d{1,2}\.\d{3})(,\d\d)?\s*€\s*/\s*mese", costo, re.I)
    if not m or not re.fullmatch(r"da concordare|[1-9]\d? mes[ei]", durata, re.I):
        return
    valore = preventivo_chat.numero(m[2] + (m[3] or ""))
    if valore <= 0 or len(target) > 160:
        return
    voci = [s.strip() for s in incluso.split("·")]
    if not all(voci):
        return
    if voci[0].lower().startswith("tutto il pacchetto "):
        base = precedenti.get(f.norm(voci.pop(0)[len("Tutto il pacchetto "):]))
        if not base:
            return
        voci = list(base.voci) + voci
    if any("tutto il pacchetto" in s.lower() for s in voci) or sum(map(len, voci)) > 2100:
        return
    return Pacchetto(nome, preventivo_chat.euro(valore), bool(m[1]), target, tuple(voci), durata)


def leggi(root):
    """Legge solo la sezione, senza saltare voci malformate e spostare gli ordinali."""
    opzioni = {}
    sezione = False
    fase = 0
    esclusioni = ""
    try:
        for i, r in f._righe(root, Path(FONTE)):
            if i > 250 or re.match(r"(?i)^(status|stato):.*(?:superseded|sostituit)", r):
                return (), ""
            if not sezione:
                sezione = r.casefold() == "## pacchetti"
                continue
            if r.startswith("#"):
                break
            if not r:
                continue
            if not r.startswith("|"):
                if not fase:
                    continue
                if r.startswith("Fuori dal canone:"):
                    esclusioni = r.split(". ", 1)[0].rstrip(".") + "."
                    if f.PERICOLO.search(esclusioni) or diario_jarvis._RISERVATO.search(esclusioni):
                        return (), ""
                break
            if (not r.endswith("|") or f.PERICOLO.search(r) or diario_jarvis._RISERVATO.search(r)
                    or re.search(r"@|https?://|\[\[|�|(?i:\b(?:sviluppo|rifacimento|realizzazione) (?:del )?sito\b)", r)):
                return (), ""
            celle = [c.strip() for c in r[1:-1].split("|")]
            if fase == 0:
                if [f.norm(c) for c in celle] != _HEADER:
                    return (), ""
            elif fase == 1:
                if len(celle) != 5 or not all(re.fullmatch(r":?-{3,}:?", c) for c in celle):
                    return (), ""
            else:
                p = _riga(celle, opzioni)
                if not p or len(opzioni) >= len(_ORDINE):
                    return (), ""
                opzioni[f.norm(p.nome)] = p
            fase += 1
    except FileNotFoundError:
        return (), ""
    return tuple(opzioni.values()), esclusioni


def versione(catalogo):
    return hashlib.sha256(repr(catalogo).encode()).hexdigest()


def esplicito(s, opzioni):
    # Non scambiare il nome di un cliente per quello di un pacchetto.
    return [p for p in opzioni if re.search(
        r"\b(?:seo|pacchetto) " + re.escape(f.norm(p.nome)) + r"\b", s
    )]


def scelta(testo, opzioni):
    """None se cambia argomento, False se la scelta richiede chiarimenti."""
    s = f.norm(testo.replace(".", "").replace("€", " euro "))
    s = re.sub(r"^(?:(?:ok|vorrei|scelgo|prendo|facciamo|usa|preferisco|il|la|numero|pacchetto) )+", "", s)
    for i, p in enumerate(opzioni):
        if s in (f.norm(p.nome), f.norm(p.nome).replace(" ", ""), _ORDINE[i], str(i + 1)):
            return p
    if s in _ORDINE or s.isdigit() and len(s) == 1:
        return False
    m = re.fullmatch(r"(?:(?:quell[oa] )?da )?(.+?)(?: euro)?(?: al mese)?", s)
    if not m:
        return
    n = numeri_parlati.numero(m[1])
    if n is None:
        return False if s.startswith("quello da ") else None
    trovati = [p for p in opzioni if preventivo_chat.numero(p.prezzo) == n]
    return trovati[0] if len(trovati) == 1 else False
