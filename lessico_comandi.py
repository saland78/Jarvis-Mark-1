"""Lessici su disco per l'ingresso vocale. Non modificano il filtro della voce in uscita."""
import re
from functools import lru_cache


@lru_cache(maxsize=2)
def lessico(lingua):
    try:
        from spellchecker import SpellChecker
        return SpellChecker(language=lingua, distance=1)
    except (ImportError, OSError, ValueError):
        return None


def consulta(comando):
    richiesta = re.fullmatch(r"(?:controlla|cerca) (?:la parola )?([a-zàèéìòù]+) nel vocabolario (italiano|inglese)", comando)
    if not richiesta and comando not in ("mostrami i vocabolari", "quali vocabolari hai"):
        return None
    if richiesta:
        parola, lingua = richiesta.groups()
        diz = lessico("it" if lingua == "italiano" else "en")
        if diz is None:
            return "Il vocabolario richiesto non è disponibile."
        if parola in diz:
            return f"Ho trovato la parola nel vocabolario {lingua}."
        suggerimento = diz.correction(parola) if 2 <= len(parola) <= 24 else None
        return ("Non la trovo in questo vocabolario." +
                (f" Forse intendeva «{suggerimento}»?" if suggerimento and lingua == "italiano" else ""))
    it, en = lessico("it"), lessico("en")
    if it is None or en is None:
        return "I due vocabolari locali non sono entrambi disponibili."
    return (f"Ho {it.word_frequency.unique_words} voci nel vocabolario italiano "
            f"e {en.word_frequency.unique_words} in quello inglese.")


# Si correggono solo le due posizioni grammaticali. Mai il nome o il corpo del documento.
_TESTATA = re.compile(
    r"^(?:(?:jarvis|giarvis|gervis)[, ]+)?(?:per favore )?(?:crea(?:mi)?|salva) "
    r"(?:(?:un|il) )?(?P<tipo>[a-z]{3,12}) (?P<formato>[a-z]{3,7}) "
    r"(?P<nome>[\w '’-]{1,100}?) (?:nei documenti|in documenti|nella cartella [\w '’-]{1,100}?)"
    r"\s*[,.:]?\s*(?:contesto|con (?:il )?testo|testo)\b\s*:?\s*(?P<corpo>.+)", re.I | re.S)
_ALIAS_WORD = {"howard", "uord", "vord"}


def _vicino(parola, termine, lingua):
    if parola == termine:
        return True
    it, en = lessico("it"), lessico("en")
    return (it is not None and en is not None and parola not in it and parola not in en
            and termine in lessico(lingua) and termine in lessico(lingua).edit_distance_1(parola))


def documento(testo):
    m = _TESTATA.fullmatch(testo)
    if not m:
        return testo, ()
    tipo, formato = m["tipo"].casefold(), m["formato"].casefold()
    if not _vicino(tipo, "documento", "it"):
        return testo, ()
    if formato not in _ALIAS_WORD and not _vicino(formato, "word", "en"):
        return testo, ()
    correzioni = []
    # «Confermo» in coda non autorizza mai il salvataggio. Si propone l'anteprima.
    finale = re.fullmatch(r"(.+?)\s+confermo[.!]?", m["corpo"], re.I | re.S)
    if finale and not re.search(r"\b(?:non|io|le|lo|ti|vi|che|e|mi|la|li|ne|si|sì|se)$", finale[1], re.I):
        testo = testo[:m.start("corpo")] + finale[1]
        correzioni.append("confermo finale")
    if (tipo, formato) != ("documento", "word"):
        testo = testo[:m.start("tipo")] + "documento Word" + testo[m.end("formato"):]
        correzioni.append("formato Word")
    return testo, tuple(correzioni)


def salvataggio_concorde(testo, alternative):
    """Il secondo passaggio deve riprodurre la frase senza altri Word plausibili."""
    m = _TESTATA.fullmatch(testo)
    if not m or not testo.startswith("salva ") or m["formato"] != "word":
        return False
    if m["nome"] in {"trova", "crea", "salva", "annulla", "apri"}:
        return False
    compatibili = set()
    for variante in alternative:
        frase, _ = documento(variante)
        candidato = _TESTATA.fullmatch(frase)
        if candidato and candidato["formato"].casefold() == "word":
            compatibili.add(variante)
    return compatibili == {testo}
