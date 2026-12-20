"""Nomi con cui Andrea indica il proprio archivio di appunti."""
import re
from difflib import SequenceMatcher

ALIAS = re.compile(r"\b(?:(?:vault|volt)\s+(?:del\s+)?(?:mio\s+)?(?:secondo?\s*brain|secondo cervello)|secondo?\s*brain)\b", re.I)
ARCHIVIO = re.compile(r"\b(?:secondo cervello|obsidian|banca dati)\b", re.I)
DETTATURA_ALIAS = re.compile(r"\b(?:volt|volte|volta)\s+(?:second|secondo|con)\s+(?:brain|brein|line|brahimi)\b", re.I)
VAULT_PERSONALE = re.compile(r"\b(?:mio\s+(?:vault|volte)|vault\s+di\s+obsidian)\b", re.I)
_NOME_PERSONALE = re.compile(r"\b(mio\s+)(\w{5,12})\b", re.I)
_NOMI_FONTE = ("vault", "obsidian")
_SORGENTE_DISTORTA = re.compile(r"\bsecondo?\s+(?:brein|breaking|line|bren)\b", re.I)
_DESTINAZIONE = (
    r"(?:(?:a|al|ai|alle|nel|nei|nelle|il|i|le|all|nell|l)\s+)?(?:(?:mio|mia|miei|mie)\s+)?"
    r"(?:secondo cervello|obsidian|banca dati|archivio (?:di appunti|delle note)|appunti|note)"
)
_VERBO = r"(?:guardare|vedere|controllare|consultare|accedere|leggere|aprire)"
_STATO = re.compile(
    r"(?:(?:mi puoi dire|mi dici|potresti dirmi|dimmi|sai|volevo sapere) se )?"
    rf"(?:(?:hai accesso|(?:puoi|può|vuoi|riesci a|riesce a|sei in grado di) {_VERBO}) "
    rf"{_DESTINAZIONE}(?: (?:cioè )?{_DESTINAZIONE})?"
    rf"|{_DESTINAZIONE} (?:è )?(?:ancora |già )?(?:collegat[oa]|conness[oa]|attiv[oa]|configurat[oa])"
    r"(?: a jarvis)?)"
)
EQUIVALENZA = re.compile(
    r"\W*(?:jarvis\W+)?"
    r"(?:(?:ARCHIVIO_ALIAS\W+(?:e\W+)?secondo cervello|secondo cervello\W+e\W+ARCHIVIO_ALIAS)"
    r"\s+(?:sono sinonimi|sono la stessa cosa|hanno lo stesso significato|indicano lo stesso archivio)"
    r"|ARCHIVIO_ALIAS\W+(?:significa|vuol dire)\W+secondo cervello)\W*",
    re.I,
)


def normalizza(testo):
    if ARCHIVIO.search(testo) or re.search(r"\b(?:appunti|archivio|mie note)\b", testo, re.I):
        testo = DETTATURA_ALIAS.sub("secondo cervello", testo)
    testo = ALIAS.sub("secondo cervello", testo)
    return VAULT_PERSONALE.sub("secondo cervello", testo)


def normalizza_richiesta(testo):
    """Recupera refusi brevi nei nomi di un archivio personale, senza toccare il contenuto."""
    def correggi(corrispondenza):
        nome = corrispondenza[2].casefold()
        candidati = [base for base in _NOMI_FONTE
                     if SequenceMatcher(None, nome, base, autojunk=False).ratio() >= 0.8]
        if len(candidati) == 1:
            return "mio " + candidati[0]
        return corrispondenza[0]

    return normalizza(_NOME_PERSONALE.sub(correggi, testo))


def spiegazione(testo):
    con_alias = DETTATURA_ALIAS.sub("ARCHIVIO_ALIAS", ALIAS.sub("ARCHIVIO_ALIAS", testo))
    if EQUIVALENZA.fullmatch(con_alias):
        return "Ricevuto. È lo stesso archivio di appunti."
    return None


def richiesta_stato(testo):
    comando = re.sub(r"^\W*(?:(?:jarvis|giarvis)\W+)?", "", testo.casefold())
    comando = " ".join(re.sub(r"[^\w\s]", " ", comando).split())
    return _STATO.fullmatch(comando) is not None


def dubbio_accesso(testo):
    parole = testo.casefold().split()
    return (len(parole) <= 13 and "mio" in parole and "non" not in parole
            and bool(re.search(rf"\b{_VERBO}\b", testo, re.I) and _SORGENTE_DISTORTA.search(testo))
            and not richiesta_stato(normalizza_richiesta(testo)))


def intesa_alternativa(testi):
    conferme = [testo for testo in dict.fromkeys(testi)
                if richiesta_stato(normalizza_richiesta(testo))]
    return conferme[0] if len(conferme) >= 2 else None
