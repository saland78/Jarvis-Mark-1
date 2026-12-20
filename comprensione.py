"""Interpreta varianti del parlato prima di scegliere una fonte o un'azione."""

import re
import unicodedata


_INTRODUZIONE = re.compile(r"^\W*(?:(?:jarvis|giarvis|gervis)\W+)?", re.I)
_SENZA_ARGOMENTO = re.compile(
    r"(?:cerca(?:lo|la)?|ricerca|approfondisci|verifica|controlla|trova)"
    r"(?: (?:per favore|qualcosa|per me|in rete|sul web|su internet))*"
)
_ARCHIVIO_SENZA_ARGOMENTO = re.compile(
    r"(?:cerca|ricerca|controlla|guarda|consulta|leggi|trova)"
    r"(?: (?:per favore|per me|qualcosa))* (?:in|nel|nei|nelle|il|i|le)?\s*"
    r"(?:(?:mio|miei|mie) )?(?:secondo cervello|obsidian|banca dati|appunti|note)"
)
_MAI_IN_RETE = re.compile(
    r"\b(?:non|senza) (?:cercare|cercarlo|usare|consultare|andare) "
    r"(?:(?:la |su )?internet|(?:sul |il )?web|in rete|online)\b"
)
_FATTO_PUBBLICO = re.compile(
    r"^(?:chi (?:è|era|ha|vinse|scrisse|inventò)|quando (?:è|fu|nacque|morì|scade|esce)|"
    r"quanto (?:costa|vale|pesa)|qual (?:è|era) (?:il|la|lo|l) (?:prezzo|data|capitale|tasso|risultato)|"
    r"qual è (?:l ultimo|la ultima)|è (?:vero|corretto) che)\b"
)
_VERIFICA = re.compile(r"^(?:mi puoi dire |mi dici |dimmi |per favore )?(?:cerca|ricerca|verifica|approfondisci)\b")
_INVIO_TELEGRAM = re.compile(
    r"^(?:per favore )?(?:mandami|mandalo|mandamelo|inviami|inviamelo|scrivimi|scrivimelo|"
    r"manda|invia|spediscimi|spedisci)\b[^.!?]*\bsu telegram(?:\s+[^.!?]+)?[.!]?$", re.I
)
_NEGATO_O_IPOTETICO = re.compile(r"\b(?:non|senza|se|potessi|come)\b", re.I)
_ANNULLA_INVIO = re.compile(r"^\s*non (?:mandare|inviare|spedire|scrivere)\b.*\btelegram\b")


def parole(testo):
    testo = _INTRODUZIONE.sub("", unicodedata.normalize("NFC", testo.casefold()))
    return " ".join(re.sub(r"[^\w\s]", " ", testo).split())


def chiarimento(testo):
    comando = parole(testo)
    if _ARCHIVIO_SENZA_ARGOMENTO.fullmatch(comando):
        return "Quale argomento o progetto devo cercare nei suoi appunti?"
    if _SENZA_ARGOMENTO.fullmatch(comando):
        return "Quale informazione vuole che verifichi?"
    return None


def ricerca_richiesta(testo):
    return _VERIFICA.search(parole(testo)) is not None


def fatto_pubblico(testo):
    return _FATTO_PUBBLICO.search(parole(testo)) is not None


def vieta_web(testo):
    return _MAI_IN_RETE.search(parole(testo)) is not None


def invio_esplicito(testo):
    comando = _INTRODUZIONE.sub("", testo).strip()
    return bool(_INVIO_TELEGRAM.fullmatch(comando) and not _NEGATO_O_IPOTETICO.search(comando))


def esclude_invio(testo):
    return _ANNULLA_INVIO.search(parole(testo)) is not None


def conferma_invio(testo):
    return parole(testo) in {"confermo invio telegram", "confermo l invio su telegram"}
