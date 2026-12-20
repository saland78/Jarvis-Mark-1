"""Domande di sola lettura su una cartella cliente. Nessun testo delle note va al modello."""

import re
from pathlib import Path

import aree_lettura
import fascicoli
import indice_documenti
import lettura_documenti
import vi_dialoghi

_STATO = re.compile(
    r"\b(?:a che punto (?:siamo|eravamo|è|sta)|dove (?:siamo|eravamo) rimasti|"
    r"come (?:procede|va) (?:il progetto|il lavoro|il sito)|stato (?:del progetto|del sito|dei lavori)|"
    r"cosa (?:ci )?manca(?: ancora)? per)\b"
)
_SCHEDA = re.compile(r"\bscheda (?:cliente )?(?:di |per )?")
_ELENCA = re.compile(
    r"(?:(?:s[iì]|ok|va bene|certo|volentieri|grazie|pure|allora|per favore) )*"
    r"(?:s[iì]|ok|va bene|certo|volentieri|grazie|fammi vedere|mostram[ie]li|vediamol[ie]|elencam[ei]li|aprili|"
    r"(?:fammi vedere|mostrami|dimmi|elenca|vediamo|quali sono)(?: pure)?"
    r"(?: i (?:file|documenti)| (?:che )?cosa c [eè]| cosa contiene| l elenco)?)"
    r"(?: pure| grazie| per favore| un attimo| un momento)*"
)
_NOTA = re.compile(r"\b(?:progett[oi]|cliente|lead|stato|avanzamento|riepilogo)\b", re.I)
_FATTO = re.compile(
    r"^(?:stato\s*[:·]|(?:prossim[oi] pass[oi]|da fare)\s*[:·]|(?:siamo )?in attesa di |"
    r"mancano? |(?:il cliente|la cliente) ha (?:approvato|confermato|richiesto) )",
    re.I,
)


def cartelle(env, nome):
    return [
        rel
        for area, _, rel in fascicoli._catalogo(aree_lettura.radici(env))
        if area == "Second Brain" and len(rel.parts) == 3 and rel.name == nome
    ]


def _voci(env, nome, cartella):
    risultati = indice_documenti.cerca(env, [nome], limite=200, area="Second Brain")
    voci = [
        v
        for v in risultati
        if Path(v["relativo"]).is_relative_to(cartella)
        and not vi_dialoghi.riservato(v["nome"])
        and "@" not in v["nome"]
    ]
    return sorted(voci, key=lambda v: v["relativo"].casefold()), risultati.parziale


def _stato(env, voci):
    note = [
        v
        for v in voci
        if v["nome"].lower().endswith((".md", ".txt")) and _NOTA.search(v["nome"].replace("_", " "))
    ]
    esiti = []
    for v in note[:8]:
        try:
            _, _, testo = lettura_documenti._carica(env, v)
        except (OSError, ValueError, RuntimeError):
            continue
        if lettura_documenti._PRIVATO.search(testo):
            continue
        frasi = []
        for riga in re.split(r"[\r\n]+|(?<=[.!?])\s+", testo[:12000]):
            frase = riga.strip(" \t-*")
            if (
                _FATTO.match(frase)
                and 8 <= len(frase) <= 165
                and frase.isprintable()
                and not vi_dialoghi.riservato(frase)
                and not re.search(r"[@/<>{}\[\]$€]|https?:|(?:\d\D*){6}", frase, re.I)
            ):
                frasi.append(frase)
        if frasi:
            esiti.append((" ".join(frasi[:3]), v["nome"]))
    # Una data di modifica non basta a stabilire quale nota rappresenti lo stato attuale.
    if len(esiti) == 1:
        testo, fonte = esiti[0]
        return f"«{testo}» Fonte · {fonte}."
    if esiti:
        return "Ho trovato più note di avanzamento. Serve scegliere quella di riferimento."
    return "Non trovo uno stato verificabile nelle note di progetto."


def richiesta(c):
    return bool(_STATO.search(c) or _SCHEDA.search(c))


def gestisci(env, dati, c, prima, cliente, ripresa_stato=False):
    if dati.get("canale") != "whatsapp":
        return
    elenco = prima.get("attesa") == "elenco" and prima.get("cliente")
    if elenco and re.fullmatch(r"(?:no|lascia stare|non ora)(?: grazie)?", c):
        dati["_selezione"] = None
        return "Signore, va bene. Non apro i documenti.", {}
    mostra = elenco and c != "grazie" and _ELENCA.fullmatch(c)
    if re.search(r"\bnon\b", c):
        return
    if not mostra and not ripresa_stato and not richiesta(c):
        return
    stato = ripresa_stato or bool(_STATO.search(c))
    if mostra:
        cliente = prima["cliente"]
    if not cliente:
        if not stato or not re.search(r"\b(?:sito|lavoro|progetto|cliente|con|per)\b", c):
            return
        dati["_documenti"] = dict(
            tipo="documenti", attesa="stato_cliente", cliente="", voci=[], chiavi=[]
        )
        return "Signore, per quale cliente devo verificare lo stato del lavoro?", {}
    radici = cartelle(env, cliente)
    if len(radici) != 1:
        return f"Signore, non trovo un fascicolo univoco per {cliente}. Può precisare la cartella?", {}
    voci, parziale = _voci(env, cliente, radici[0])
    tema = dati["_documenti"] = dict(
        tipo="documenti", cliente=cliente, chiavi=[], voci=[], area="Second Brain"
    )
    if mostra:
        dati["_seguito_lettura"] = True
        tema.update(voci=voci[:8], parziale=parziale or len(voci) > 8)
        if not voci:
            return f"Signore, non trovo documenti leggibili nel fascicolo di {cliente}.", {}
        elenco = "\n".join(f"{n}. {v['nome']}" for n, v in enumerate(tema["voci"], 1))
        limite = " Elenco parziale." if tema["parziale"] else ""
        return f"Signore, ecco i documenti di {cliente}.{limite}\n{elenco}\nQuale apro?", {}
    if stato:
        sintesi = _stato(env, voci)
    else:
        schede = [
            v
            for v in voci
            if v["nome"].lower().startswith(("cliente-", "lead-")) and v["nome"].lower().endswith(".md")
        ]
        if len(schede) == 1:
            sintesi = f"Ho trovato la scheda «{schede[0]['nome']}». Il testo completo resta sul Mac."
        else:
            sintesi = "Non trovo una scheda cliente univoca."
    if voci:
        tema["attesa"] = "elenco"
        sintesi += " Vuole vedere i documenti?"
    return f"Signore, ho consultato il fascicolo di {cliente}. {sintesi}", {}
