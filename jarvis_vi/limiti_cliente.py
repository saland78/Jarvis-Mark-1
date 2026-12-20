"""Budget concordati in chat. Solo lettura e correzione di vincoli locali, mai di contratti."""
from decimal import Decimal
import re
import archivio_locale
import fonti_vault
from .memoria_attiva import WorkingMemoryState

_NOME = r"(?P<nome>[a-zà-ÿ][a-zà-ÿ '&’.-]{1,63}?)"
_SOMMA = r"(?P<valore>(?:[0-9]{1,3}(?:\.[0-9]{3})+|[0-9]{1,9})(?:,[0-9]{1,2})?)\s*(?:euro|€)"
_LIMITE = r"(?:budget(?: massimo)?|limite(?: di spesa)?|tetto(?: di spesa)?)"
_LEGGI = re.compile(r"(?:qual (?:era|e)|quanto era|mi ricordi|ricordi|quanto e) (?:il )?"+_LIMITE+r" (?:di|per) "+_NOME)
_DECIDI = re.compile(r"(?:per "+_NOME+r" (?:il )?"+_LIMITE+r" (?:è|e|sarà|di|è di) )"+_SOMMA,re.I)
_CORREGGI = re.compile(r"(?:correggo|rettifico|correggi|rettifica|modifico) (?:il )?"+_LIMITE+
                       r" (?:di|per) "+_NOME+r" (?:a|in) "+_SOMMA,re.I)
_IPOTESI = re.compile(r"(?:e )?se (?:proponessimo|offrissimo|proponessi|chiedessimo) "+_SOMMA+r" (?:a|per) "+_NOME,re.I)


def euro(n):
    return str(n//100) + (f",{n%100:02d}" if n%100 else "") + " euro"


def gestisci(db, spazio, testo, c, d):
    if not spazio or d.get("_in_risposta_a") or d.get("_citazione_assente"):
        return
    q = testo.strip(" .!?")
    lettura = _LEGGI.fullmatch(c)
    ipotesi = _IPOTESI.fullmatch(q)
    rettifica = _CORREGGI.fullmatch(q)
    modifica = rettifica or _DECIDI.fullmatch(q)
    match = lettura or ipotesi or modifica
    if not match:
        if (re.match(r"^(?:qual |quanto |ricordi |mi ricordi )", c) and
                re.search(r"\b"+_LIMITE+r"$", c)):
            d["_consulta"] = True
            return "Di quale cliente vuole conoscere il limite?", {}
        if re.match(r"^(?:e )?se (?:proponessimo|offrissimo|proponessi|chiedessimo) .*?\d",c):
            d["_consulta"] = True
            return "Quale importo e quale cliente vuole confrontare?", {}
        # Non lasciare che una formulazione privata incompleta passi a un fornitore.
        if (re.search(r"\b"+_LIMITE+r" (?:di|per) ",c) and
                re.match(r"^(?:qual |quanto |ricordi |mi ricordi |corregg|rettific)", c)):
            d["_consulta"] = True
            return "Quale cliente e quale limite di spesa intende?", {}
        return
    d["_consulta"] = True
    nome = fonti_vault.norm(match["nome"])
    if not 2 <= len(nome) <= 64 or re.search(r"\b(?:per|oppure|e|o|sono|euro|invia|salva)\b",nome):
        return "A quale singolo cliente si riferisce?", {}
    etichetta = nome.title()
    with archivio_locale.connessione(db, ()) as con:
        m = WorkingMemoryState.leggi(con,spazio)
    prima = m.budget(nome)
    if modifica and "?" in testo:
        if prima:
            return f"Per {etichetta} ho un limite di {euro(prima)}. Vuole correggerlo?", {}
        return f"Non ho un limite confermato per {etichetta}. Quale importo conferma?", {}
    if lettura or ipotesi:
        if not prima:
            return f"Non ho un limite confermato per {etichetta}. Quale importo devo tenere presente?", {}
        if lettura:
            return f"Per {etichetta} il limite concordato è {euro(prima)}.", {}
    n = int(Decimal(match["valore"].replace(".","").replace(",","."))*100)
    if n <= 0 or n > 99999999999:
        return "Mi conferma un importo positivo in euro?", {}
    if ipotesi:
        esito = "supera" if n > prima else "rispetta"
        return f"Per {etichetta} la proposta di {euro(n)} {esito} il limite di {euro(prima)}. Il limite resta invariato.", {}
    if prima and prima != n and not rettifica:
        return f"Per {etichetta} avevamo fissato {euro(prima)}. Vuole correggere il limite a {euro(n)}?", {}
    if prima is None and len(m.vincoli) + sum('cliente' in x for x in m.recenti) >= 64:
        return "Ci sono già molti limiti attivi. Quale progetto vuole usare?", {}
    d["_budget_locale"] = (nome,n)
    return f"Per {etichetta} terrò presente il limite di {euro(n)}. Nessuna modifica agli accordi.", {}
