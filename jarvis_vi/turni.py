"""Atti di conversazione che non devono riempire un campo di lavoro."""
import re

AZZERA = frozenset(("inizia una nuova conversazione", "nuova conversazione",
                    "cambia argomento", "azzera il contesto", "ripartiamo da zero"))
AIUTO = frozenset(("stato mark", "cosa fa mark", "mark vi", "mark 6",
                   "stato mark vi", "stato mark sei", "stato mark 6", "cosa fa mark vi"))
INDICE = re.compile(r"(?:(?:il|la|numero) )?([1-8]|prim[oa]|second[oa]|terz[oa]|quart[oa]|quint[oa]|sest[oa]|settim[oa]|ottav[oa])")
_ATTESA = re.compile(
    r"(?:(?:e|ma|dai|allora|quindi|ora|ancora|senti|per favore|scusa|dimmi|mi dici) )*"
    r"(?:(?:sto |sono )?(?:ancora )?(?:aspettando|aspettando ancora|in attesa)|"
    r"cosa (?:devo|dovrei) (?:ancora )?fare|qual e il prossimo passo|a che punto eravamo|dove eravamo rimasti|aspetto|attendo|a che punto (?:sei|siamo|si e|e)|come procede il lavoro|"
    r"hai (?:gia |poi )?(?:finito|terminato|fatto)|quanto (?:ci )?(?:vuole|manca)|"
    r"(?:ci sono|hai) (?:delle )?novita|non mi hai (?:piu |ancora )?(?:risposto|detto (?:nulla|niente)))"
    r"(?: (?:ancora|adesso|per favore|da prima|la risposta|i risultati|il risultato|"
    r"con (?:il lavoro|la richiesta|l analisi|la ricerca)|la tua risposta|di una risposta))*"
)
_NEUTRO = re.compile(
    r"(?:(?:direi|penso|credo) di )?(?:si|no|va bene|certo|ok|okay|perfetto|grazie|"
    r"capito|d accordo|procedi|prosegui|continua|confermo|vai avanti|e quindi|e allora|"
    r"e poi|quindi|allora|tutto qui|come mai|in che senso|non ho capito|spiegati meglio)"
    r"(?: (?:grazie|pure|per favore|cosi|ancora|confermo))*"
)


def sollecito(c):
    return bool(_ATTESA.fullmatch(c))


def non_valore(c):
    return (not c or c in AZZERA or c in AIUTO or sollecito(c) or bool(_NEUTRO.fullmatch(c))
            or bool(INDICE.fullmatch(c)) or bool(re.fullmatch(r"(?:il |la )?(?:prim|second|terz|quart|quint)[oa] (?:opzione|scelta)",c)))


def preferenza_libera(c):
    """Una regola non riconosciuta non è un valore per il lavoro in corso."""
    return c.startswith((
        "nuova regola ", "da ora in poi preferisco ", "ricorda che voglio sempre ",
        "ricorda che preferisco ", "impara che preferisco ", "da ora preferisco ",
        "d ora in poi preferisco ", "preferisco che ", "preferisco un tono ",
        "preferisco uno stile ", "preferisco risposte ", "preferisco le risposte ",
        "preferisco frasi ", "preferisco le frasi ",
    ))


def regola(c, token=None, proposta=None):
    """Solo classificazione. Il gestore della proposta verifica identità e conferma."""
    import direzione
    import vi_correzioni
    from . import apprendimento
    if (isinstance(token, str) and token.startswith(("vi-", "stile-", "regola-"))
            or isinstance(proposta, str) and proposta.startswith("alias-")):
        if c in {"si", "sì", "si confermo", "sì confermo", "confermo", "ok", "va bene",
                 "salva la regola", "procedi", "no", "annulla", "lascia perdere"}:
            return True
    return bool(
        vi_correzioni._INIZIO.match(c) or direzione._preferenza(c)
        or apprendimento._COMANDO.fullmatch(c)
        or c in apprendimento._LEGGI | apprendimento._REVOCA
        or preferenza_libera(c)
        or c.startswith(("quando dico ", "ricorda che quando dico ", "dimentica alias ",
                         "dimentica l alias ", "confermo la preferenza"))
        or c in {"mostrami gli alias", "mostrami la formazione", "cosa ti ho insegnato"}
        or re.fullmatch(r"(?:revoca|dimentica|rimuovi) (?:la )?correzione (?:numero )?[0-9]{1,8}", c)
        or re.fullmatch(r"(?:mostrami |elenca |quali sono )?(?:le )?(?:mie )?(?:correzioni|regole apprese|regole commerciali)(?: salvate| confermate)?", c)
    )
