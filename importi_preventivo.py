"""Lettura locale di totali espliciti. Nessuna somma inferita da rate o voci di spesa."""
from dataclasses import dataclass
from decimal import Decimal
import re
from hashlib import sha256
from threading import Lock

from azioni_file import _estrai

_TOTALE = re.compile(
    r"(?:importo )?totale(?: complessivo| finale| preventivo| da pagare)?"
    r"(?:\s*[:|=]\s*|\s+)(?:€\s*|eur(?:o)?\s+)?"
    r"(?P<cifra>(?:\d{1,3}(?:\.\d{3})+|\d+)(?:,\d{1,2})?|\d+\.\d{1,2})"
    r"\s*(?:€|eur(?:o)?)?\.?", re.I)
_STATO = re.compile(r"(?:stato|status)\s*:\s*['\"]?(.+)", re.I)
_FIRMATO = re.compile(r"(?:firmat[oa]|sottoscritt[oa]|accettat[oa]|approvat[oa])\b", re.I)
_ESCLUSO = re.compile(r"\b(?:bozza|annullat[oa]|superat[oa]|revocat[oa]|rifiutat[oa]|scadut[oa]|"
                      r"non (?:ancora )?(?:inviat[oa]|firmat[oa]|accettat[oa]|approvat[oa]))\b", re.I)


@dataclass(frozen=True)
class Totale:
    cifra: Decimal
    riga: int
    approvato: bool

    def euro(self):
        numero = f"{self.cifra:,.2f}".translate(str.maketrans(".,", ",.")).removesuffix(",00")
        return f"{numero} euro."


def _sezioni(testo):
    # Lo stato vale solo nella sezione o nel blocco YAML che contiene la cifra.
    sezione = []
    blocco = None
    for numero, linea in enumerate(testo.splitlines(), 1):
        riga = linea.strip()
        if riga.startswith("~~~") or riga.startswith("```"):
            yield sezione
            sezione = []
            blocco = None if blocco is not None else riga[3:].strip().lower()
        elif blocco is None and (riga.startswith("#") or riga == "---"):
            yield sezione
            sezione = []
        elif blocco in (None, "yaml", "yml", ""):
            sezione.append((numero, riga.strip("| ").replace("**", "").strip()))
    yield sezione


def estrai(testo):
    for sezione in _sezioni(testo):
        stati = [m[1] for _, r in sezione if (m := _STATO.fullmatch(r))]
        if any(_ESCLUSO.search(s) for s in stati):
            continue
        if any(re.match(r"valuta\s*:", r, re.I) and not re.fullmatch(
                r"valuta\s*:\s*(?:eur|euro|€)", r, re.I) for _, r in sezione):
            continue
        approvato = len(stati) == 1 and bool(_FIRMATO.match(stati[0]))
        for numero, riga in sezione:
            # Una seconda frase può descrivere un acconto. Non confonderlo con il totale
            # e non interpretare righe con alternative, sconti o più totali.
            riga = re.sub(r"(?i)\.\s+acconto (?:ricevuto|versato) (?:di )?[\d.,]+ (?:euro|€)\.?$", "", riga)
            m = _TOTALE.fullmatch(riga)
            if not m or len(m["cifra"]) > 20:
                continue
            cifra = m["cifra"]
            if "," in cifra or re.search(r"\.\d{3}$", cifra):
                cifra = cifra.replace(".", "").replace(",", ".")
            yield Totale(Decimal(cifra), numero, approvato)


def ordine(testo, domanda):
    """I dati di sintesi del preventivo vanno riscontrati con la riga in euro dell'ordine."""
    righe=testo.splitlines()
    if any(_ESCLUSO.search(r) for r in righe if _STATO.fullmatch(r.strip())):
        return None
    if re.search(r"(?im)^\s*valuta\s*:\s*(?!(?:eur|euro|€)\s*$)\S",testo):
        return None
    blocchi = [s for _,s in re.findall(r"(?ms)^(\x60{3}|~{3})ya?ml[ \t]*\n(.*?)^\1[ \t]*$",testo)
               if re.search(r"(?m)^valore_contratto:",s)]
    if len(blocchi)!=1:
        return None
    dati=blocchi[0]
    stati=re.findall(r"(?im)^stato:[ \t]*(.+)$",dati)
    if len(stati)!=1 or not _FIRMATO.match(stati[0]) or _ESCLUSO.search(stati[0]):
        return None
    valori={}
    for campo in ("valore_contratto","scontato","canone_dominio_provider"):
        v=re.findall(rf"(?m)^{campo}:[ \t]*(.*)$",dati)
        if len(v)!=1 or not re.fullmatch(r"\d{1,8}(?:[.,]\d{1,2})?",v[0].strip()):return None
        valori[campo]=Decimal(v[0].strip().replace(",","."))
    totale=valori["valore_contratto"]
    sito=valori["scontato"]
    if totale<=0 or sito<=0 or sito+valori["canone_dominio_provider"]!=totale:
        return None
    riferimenti=[(i,r.strip()) for i,r in enumerate(righe,1) if re.match(r"\s*valore contrattuale\b",r,re.I)]
    if len(riferimenti)!=1 or any(x.cifra!=totale for x in estrai(testo)):
        return None
    numero,riga=riferimenti[0]
    m=re.fullmatch(r"valore contrattuale[^=\n]{0,135}=\s*€\s*((?:\d{1,3}(?:\.\d{3})+|\d+)(?:,\d{1,2})?)",riga,re.I)
    if not m or Decimal(m[1].replace(".","").replace(",","."))!=totale:
        return None
    # Verifica indipendente dell'offerta scontata.
    conferme=[(i,r) for i,r in enumerate(righe,1) if re.search(r"scontat[oaie] a\s*€",r,re.I)]
    if len(conferme)!=1:return None
    linea,offerta=conferme[0]
    match=re.search(r"scontat[oaie] a\s*€\s*((?:\d{1,3}(?:\.\d{3})+|\d+)(?:,\d{1,2})?)\s*\**$",offerta,re.I)
    if not match or Decimal(match[1].replace(".","").replace(",","."))!=sito:return None
    prezzo=Totale(sito,linea,True).euro()
    if re.search(r"\b(?:solo il sito|il sito da solo|senza (?:il )?dominio)\b",domanda,re.I):
        return f"Solo sito, {prezzo}",f"riga {linea}"
    return (f"Ordine con il dominio, {Totale(totale,numero,True).euro()} Solo sito scontato, {prezzo}",
            f"riga {numero} per l’ordine e riga {linea} per il sito")


_cache = {}
_lock = Lock()


def da_documento(tipo, dati):
    """Rilegge i byte a ogni richiesta. Memorizza solo i totali dei file invariati."""
    chiave = tipo, sha256(dati).digest()
    with _lock:
        if chiave in _cache:
            return _cache[chiave]
    totali = tuple(estrai(_estrai(tipo, dati)))
    with _lock:
        if len(_cache) >= 32:
            _cache.pop(next(iter(_cache)))
        _cache[chiave] = totali
    return totali
