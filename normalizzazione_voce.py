"""Corregge gli errori ricorrenti della dettatura italiana prima del router.

Il testo originale resta separato da quello normalizzato. Codici, numeri, percorsi,
nomi di file, citazioni e testi dettati (appunti, decisioni) non vengono toccati.
"""

import json
import lessico_comandi
import lessico_stt
import re
from dataclasses import dataclass
from pathlib import Path

_FRASE_SECOND_BRAIN = (
    r"\b(?:s[eéè]i?\s+con|sec(?:on)?\s+con|secon|second[oe]?(?:\s+con)?)\s*"
    r"(?:brain|brein|bren|breen|brian|brai)\b"
)

# Ogni regola: (nome, espressione, sostituzione). L'ordine conta.
REGOLE = (
    ("second brain", r"\b((?:nel|del|sul|dal) mio) sai con (?:brahim|graham|brain|brein)\b", r"\1 Second Brain"),
    ("second brain", r"\b(?:sacco|secco|secon[d]?|secondo|sai con|sec on|se con)\s+(?:brain|bra[iy]n|brein|bren|breen|brahim|brian)\b", "Second Brain"),
    ("second brain", _FRASE_SECOND_BRAIN, "Second Brain"),
    ("second brain", r"\bsecondo\s+cervello\b", "Second Brain"),
    ("mac", r"^((?:(?:jarvis|giarvis|gervis)[, ]+)?(?:analizza|controlla|esamina)) (?:al|il) (?:mio )?(?:me|macche|macch|mac)[.!?]*$", r"\1 il Mac"),
    ("esperienza", r"\bcos(?:['’]|\s+)hai\s+(?=imparato\b|appreso\b)", "cosa hai "),
    # Vosk tronca «brain» in fondo alla frase: «guardare del mio secondo».
    ("second brain", r"\b((?:guard|cerc|controll|consult|legg|apr|ved)\w*\s+(?:del|nel|dal|sul|il)\s+mio)\s+secondo(?: breve| brevi)?\s*[?.!]*$",
     r"\1 Second Brain"),
    # «cosa» letto come «alla» o «casa» in apertura di domanda.
    ("cosa", r"^(?:alla|casa|cos)\s+(?=ricordi\b|sai\s+di\b|ti\s+ricordi\b)", "cosa "),
    ("carta blu", r"\bcarta\s*bl[uù]e?\b", "Carta blu"),
    ("git diff", r"\bgit\s+dif{1,2}\b", "git diff"),
    ("obsidian", r"\bobsidian[ao]?\b", "Obsidian"),
    ("promozione", r"\b(prepara(?:mi)?|mostra(?:mi)?)\s+alla\s+promozione\b", r"\1 la promozione"),
    ("nel mio", r"\b(guard\w*|cerc\w*|controll\w*|consult\w*|legg\w*|vedere|apri\w*)\s+(?:del|dal|sul)\s+mio\s+"
                r"(?=Second Brain|Obsidian|archivio|vault)", r"\1 nel mio "),
)

# Testi dettati: il contenuto appartiene all'utente e si conserva alla lettera.
_DETTATO = re.compile(
    r"^\s*(?:create|edit|update|append|write|(?:(?:jarvis|giarvis|gervis)[\s,.:;!?-]+)?(?:appunta|annota|prendi nota|scrivi|aggiungi|modifica|aggiorna|sostituisci|crea|conferm[aoe]|"
    r"(?:registra|salva) (?:la )?decisione|decisione|ho deciso|abbiamo deciso|il prossimo passo|prossimo passo|"
    r"crea (?:una |la |il )?(?:nota|file|documento)))\b", re.I,
)
# Spazi protetti: citazioni, percorsi e nomi di file, numeri e codici.
_PROTETTI = re.compile(r"«[^»]*»|\"[^\"]*\"|“[^”]*”|(?:~|\.{1,2})?/\S*|\S+\.[A-Za-z0-9]{1,5}\b|\d[\d\s.,:-]*\d|\d")


@dataclass(frozen=True)
class Testo:
    originale: str
    normalizzato: str
    correzioni: tuple = ()


def _carica(dizionario):
    if not dizionario:
        return ()
    try:
        voci = json.loads(Path(dizionario).expanduser().read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValueError):
        return ()
    regole = []
    for schema, sostituto in voci.items() if isinstance(voci, dict) else ():
        if not isinstance(schema, str) or not isinstance(sostituto, str) or len(schema) > 300:
            continue
        try:
            re.compile(schema)
        except re.error:
            continue
        regole.append((sostituto.casefold(), schema, sostituto))
    return tuple(regole)


def _applica(parte, regole, correzioni):
    for nome, schema, sostituto in regole:
        nuova = re.sub(schema, sostituto, parte, flags=re.I)
        if nuova != parte:
            correzioni.append(nome)
            parte = nuova
    return parte


# Solo richieste complete di una bozza generica. Esclude dettatura libera, nomi
# propri, conferme e qualsiasi verbo di invio. L'originale resta nel diario.
_BOZZA = re.compile(
    r"(?:(?:ciao|jarvis|giarvis|per favore|mi|puoi|potresti|almeno)[,\s]+){0,4}"
    r"(?:prepar[ao]|preparami|preparare|scrivi|scrivimi|scrivere) "
    r"(?:(?:una|un|la|l)[ ’']+)?(?:bozza (?:di )?)?"
    r"(?:e[ -]?mail|mail|male|meil|mel[l]?a|meril|amel|mel|mejl) "
    r"(?:per|a)\s*(?:(?:un|uno|una|l|il)[ ’']*)?"
    r"(?P<tipo>h?[oò]\s*t[eè]l{1,2}[ae]?|albergo|ristorante|agriturismo|sito web)"
    r"(?:[, ]+per favore)?[.!?]*",re.I)
_BREVE = re.compile(r"(?:(?:jarvis|giarvis|per favore|puoi)[, ]+){0,3}"
    r"(?:rend[iíe] ?la|renderla|falla|falla un po|rendi la bozza|rendila un po) pi[uù] (?:breve|corta)"
    r"(?:[, ]+per favore)?[.!?]*",re.I)


def bozza_dettata(testo):
    frase=" ".join(testo.split())
    if _BREVE.fullmatch(frase):
        return "rendila più breve"
    m=_BOZZA.fullmatch(frase)
    if m:
        tipo=m['tipo'].lower()
        if tipo.startswith(("o","ò","h")):
            tipo="hotel"
        return "prepara una mail per un "+tipo
    return ""


def normalizza(testo, *, dizionario=None, voce=False):
    """Restituisce il testo originale, quello per il router e l'elenco delle correzioni."""
    if voce and isinstance(testo, str):
        bozza = bozza_dettata(testo)
        if bozza and bozza != testo:
            return Testo(testo,bozza,("bozza commerciale",))
        corretto, modifiche = lessico_comandi.documento(testo)
        if modifiche:
            return Testo(testo, corretto, modifiche)
    if not isinstance(testo, str) or not testo.strip() or _DETTATO.match(testo) or re.match(r"^salva ", testo, re.I):
        return Testo(testo, testo)
    if voce:
        tecnico = lessico_stt.sigla_tecnica(testo)
        if tecnico != testo:
            return Testo(testo, tecnico, ("sigla tecnica",))
    regole = REGOLE + _carica(dizionario)
    correzioni, pezzi, inizio = [], [], 0
    for protetto in _PROTETTI.finditer(testo):
        pezzi.append(_applica(testo[inizio:protetto.start()], regole, correzioni))
        pezzi.append(protetto.group())
        inizio = protetto.end()
    pezzi.append(_applica(testo[inizio:], regole, correzioni))
    finale="".join(pezzi)
    if voce and not _PROTETTI.search(testo) and not re.search(r"\b(?:bozza con testo|nella bozza|alla bozza|con testo|codice)\b",testo,re.I):
        uniforme=lessico_stt.uniforma(finale,lessico_stt.termini())
        if uniforme!=finale:
            correzioni.append("vocabolario aziendale")
            finale=uniforme
    return Testo(testo, finale, tuple(dict.fromkeys(correzioni)))
