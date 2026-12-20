"""Intestazioni per il vault aziendale. Nessuna espansione di istruzioni o modelli."""

import json
import re
from datetime import datetime
from itertools import islice
from pathlib import Path

import fonti_vault as f
from diario_jarvis import ROMA

PROCEDURA = "docs/procedura-aggiornamento-vault.md"
INDICE = "sources/00 - Indice azienda.md"
IDENTITA = "Self/self-identita-andrea-salardi.md"
PROCESSO = "docs/processo-di-lavoro.md"
LISTINO = "data/dati-listino-2026.md"


def _esiste(root, nome):
    try:
        return next(f._righe(root, Path(nome)), None) is not None
    except (NotADirectoryError, FileNotFoundError):
        return False


def attivo(root):
    try:
        return any(
            "frontmatter completo" in r.casefold()
            for _, r in islice(f._righe(root, Path(PROCEDURA)), 120)
        )
    except (NotADirectoryError, FileNotFoundError):
        return False


def corpo(testo):
    if testo.startswith("---\njarvis: 1\n") and "\n---\n" in testo:
        return testo.split("\n---\n", 1)[1].lstrip("\n")
    return testo


def nota(root, p, tipo, testo, prima=""):
    p = Path(p)
    if p.suffix.lower() != ".md" or not attivo(root):
        return testo
    candidati = []
    if tipo == "analisi":
        candidati.extend([LISTINO, IDENTITA, INDICE])
    elif tipo == "bozza" or testo.startswith("Preventivo per "):
        if testo.startswith("Preventivo per "):
            candidati.extend(["docs/formato-preventivo-ufficiale.md", LISTINO])
        candidati.extend(["docs/regole-di-scrittura.md", IDENTITA])
    if p.parts[:2] in (("projects", "clienti"), ("projects", "prospect")) and len(p.parts) > 3:
        soggetto = Path(*p.parts[:3])
        if p.parts[1] == "clienti":
            soggetto = soggetto / "00-anagrafica"
        schede = [
            n
            for n, d in f._figli(root, soggetto)
            if not d and n.suffix == ".md" and n.name.startswith(("cliente-", "lead-"))
        ]
        if len(schede) == 1:
            candidati.insert(0, str(schede[0]))
    links = []
    for nome in dict.fromkeys(candidati + [PROCESSO, INDICE, PROCEDURA, IDENTITA]):
        stem = Path(nome).stem
        if stem != p.stem and re.fullmatch(r"[\w .'-]+", stem) and _esiste(root, nome):
            links.append("[[" + stem + "]]")
        if len(links) == 3:
            break
    if len(links) < 3:
        raise ValueError("Non trovo tre note di riferimento per i collegamenti del vault.")
    oggi = datetime.now(ROMA).date().isoformat()
    creata = (
        re.search(r"(?m)^created: (\d{4}-\d{2}-\d{2})$", prima)
        if prima.startswith("---\njarvis: 1\n")
        else None
    )
    titolo = p.stem
    tag = p.parts[0].lower() if len(p.parts) > 1 else "jarvis"
    dati = {
        "title": titolo,
        "summary": " ".join(testo.lstrip("# ").split())[:160],
        "tags": [tag, "jarvis", tipo],
        "status": "active",
        "related": links,
    }
    righe = [
        "---",
        "jarvis: 1",
        *(k + ": " + json.dumps(v, ensure_ascii=False) for k, v in dati.items()),
        "created: " + (creata[1] if creata else oggi),
        "updated: " + oggi,
        "---",
        "",
        testo,
    ]
    nota = "\n".join(righe)
    if len(nota.splitlines()) > 300:
        raise ValueError("La nota supera il limite del vault di 300 righe.")
    return nota
