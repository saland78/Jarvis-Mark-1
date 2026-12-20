"""Riconosce le formulazioni naturali e le porta a un intento o al comando canonico.

Lavora sul testo già normalizzato e ridotto da comprensione.parole (minuscole, senza
punteggiatura). Non esegue nulla: le azioni sensibili restano ai gestori esistenti,
che le accettano solo con la frase canonica e, per la promozione, con il codice.
"""

import re
from dataclasses import dataclass

from aree_lettura import SINONIMI

_SALUTO = r"^(?:(?:ok|ehi|senti|allora|ciao)\s+)*"
_CORTESIA = r"(?:(?:per favore|per piacere|grazie)\s*)?$"


@dataclass(frozen=True)
class Intento:
    nome: str
    comando: str | None = None
    argomento: str | None = None
    motivo: str = ""


def _frase(schema):
    return re.compile(_SALUTO + schema + r"\s*" + _CORTESIA)


_CAPACITA = _frase(
    r"(?:(?:che )?cosa (?:puoi|sai|riesci a|potresti) fare(?: per me)?(?: oggi)?|"
    r"(?:che )?cosa sei in grado di fare(?: per me)?(?: oggi)?|"
    r"quali sono le tue (?:funzionalit[aà]|capacit[aà]|funzioni)|quali (?:strumenti|funzioni|funzionalit[aà]) hai|"
    r"quali moduli sono attivi|che moduli sono attivi|(?:a )?(?:che )?cosa hai accesso|aiuto|comandi)"
)
_AREE = _frase(
    r"(?:a (?:quali|che) cartelle (?:hai|ha) accesso|quali cartelle (?:puoi|riesci a|sai) (?:vedere|leggere)|"
    r"quali sono le cartelle (?:autorizzate|abilitate))"
)
_ULTIME_NOTE = _frase(
    r"(?:mostrami|mostra|elenca|dammi|dimmi|leggimi|quali sono) (?:le )?(?:ultime|più recenti) note"
    r"(?: (?:del|nel|dal) (?:mio )?second brain)?|note recenti"
)
_DIAGNOSTICA = _frase(
    r"(?:mostra(?:mi)?|dammi|leggimi|apri) (?:la )?diagnostica(?: del(?:l ultimo| comando)?(?: comando)?)?|"
    r"diagnostica dell ultimo comando|perch[eé] hai risposto cos[iì]"
)
_CONFERMA_GENERICA = _frase(r"(?:s[iì]|ok|okay|va bene|confermo|conferma|procedi|vai|certo|esatto|s[iì] procedi)")

# Il nome dell'area arriva dalla configurazione; le cartelle di sistema servono a spiegare un rifiuto.
CARTELLE_DI_SISTEMA = ("scrivania", "desktop", "download", "downloads", "immagini", "musica", "filmati",
                       "applicazioni", "libreria", "home", "cartella home")
_SINONIMI = SINONIMI
_VERBO_VEDI = (r"(?:(?:puoi|può|vuoi|vuole|riesci a|riesce a|sai|potresti) )?(?:vedere|guardare|aprire|leggere|consultare|"
               r"accedere a|accedere al|controllare)")
_ACCESSO = (r"(?:(?:sei|è) collegat[oa]|hai accesso|ha accesso|puoi accedere|riesci ad accedere|"
            r"puoi entrare|riesci a entrare)")

# Mark IV e Mark V: formulazioni naturali → frase canonica dei gestori esistenti.
_CANONICI = (
    (r"(?:prepara(?:mi)?|mostra(?:mi)?) (?:l )?(?:anteprima (?:della|di) )?(?:la )?promozione(?: (?:di|del progetto|per) carta blu)?",
     None),
    (r"(?:mostra(?:mi)?|fammi vedere) (?:il )?risultato (?:di|della prova di) carta blu", "mostra il risultato di carta blu"),
    (r"(?:a che punto sei|a che punto è) (?:con )?(?:il |la )?(?:report|prova|correzione)(?: di carta blu)?",
     "stato prova carta blu"),
    (r"(?:analizza|guarda|mostra(?:mi)?) (?:il )?(?:git )?diff (?:di|della prova di) carta blu", "analizza il diff di carta blu"),
    (r"(?:esegui|avvia|lancia|fai partire) (?:il )?report di prova (?:di|su) carta blu", "esegui il report di prova di carta blu"),
    (r"(?:quali|che) decisioni abbiamo preso|(?:che )?cosa abbiamo deciso|quali sono le decisioni(?: prese)?",
     "mostrami le decisioni"),
)
_ANTEPRIMA = re.compile(r"(?:prepara(?:mi)?|mostra(?:mi)?) (?:l )?(anteprima (?:della|di) )?(?:la )?promozione"
                        r"(?: (?:di|del progetto|per) carta blu)?")
_EPISODICA = re.compile(_SALUTO + r"(?:(?:che )?cosa (?:ricordi|sai|ti ricordi) (?:di|su|riguardo a|riguardo)|"
                        r"cerca (?:in|nella) memoria|cerca nei ricordi|cosa c è in memoria su) (?P<q>.+)")

# Riferimenti al progetto attivo ("lo", "ne", "le modifiche"): valgono solo con un progetto in sandbox.
_RIFERITI = (
    (r"(?:correggilo|correggila|correggi(?: il problema| l errore)?|sistemalo|riparalo|prova a correggerlo)"
     r"(?: (?:nella|in) sandbox)?|avvia la correzione(?: (?:nella|in) sandbox)?|esegui il report di prova",
     "esegui il report di prova di carta blu"),
    (r"a che punto sei|come sta andando(?: la prova| il report)?|hai finito|stato della prova",
     "stato prova carta blu"),
    (r"(?:mostra(?:mi)?|fammi vedere) (?:le )?modifiche|(?:mostra(?:mi)?|fammi vedere) il diff|analizza il diff",
     "analizza il diff di carta blu"),
    (r"preparane la promozione|prepara la promozione|promuovilo|promuovi la correzione", "prepara la promozione di carta blu"),
    (r"(?:mostra(?:mi)?) (?:il )?risultato", "mostra il risultato di carta blu"),
)


# Una trascrizione che finisce con un articolo o una preposizione è stata interrotta.
_INTERROTTA = re.compile(r"(?:\S+ ){0,4}(?:il|lo|la|i|gli|le|l|un|una|di|del|della|dei|delle|nel|nella|nei|al|alla|"
                         r"ai|a|da|dal|dalla|per|con|su|sul|sulla|in|e|che)")


def _progetto_sandbox(progetto):
    return bool(progetto) and "carta blu" in str(progetto).casefold()


def _alias_richiesto(comando, alias):
    nomi = sorted({*alias, *CARTELLE_DI_SISTEMA, *_SINONIMI}, key=len, reverse=True)
    gruppo = "|".join(re.escape(n) for n in nomi)
    schemi = (
        rf"{_VERBO_VEDI} (?:dentro )?(?:(?:nel(?:la)?|in|nei|ai|al|alla|la|le|il|i|del|dei) )?(?:cartella )?"
        rf"(?:(?:del|dei|nel|il|la|i|le) )?(?:mio |mia |miei )?(?P<a>{gruppo})(?: cartella)?",
        rf"{_ACCESSO} (?:a |al |alla |ai |alle |nel |nella )?(?:mio |mia |miei )?(?:cartella )?(?P<a>{gruppo})",
        rf"(?:apri|aprimi|mostra(?:mi)?|elenca|fammi vedere|guarda) (?:dentro )?(?:la |le |il |i )?(?:cartella |cartelle )?"
        rf"(?:del |nel )?(?:mio |mia |miei )?(?P<a>{gruppo})(?: cartella)?",
        rf"(?:che )?cosa (?:contiene|c è (?:dentro|in|nel(?:la)?)) (?:la cartella |il |la |i )?(?:mio |mia |miei )?(?P<a>{gruppo})",
        rf"(?:che )?cosa (?:c è|contiene) (?:dentro )?(?:la cartella )?(?P<a>{gruppo})",
    )
    for schema in schemi:
        trovato = re.fullmatch(_SALUTO + schema + r"\s*" + _CORTESIA, comando)
        if trovato:
            nome = trovato["a"]
            return _SINONIMI.get(nome, nome)
    return None


_MERCATO = re.compile(
    r"\b(?:analizza (?:il |i |la )?(?:mercato|competitors?|concorrenti|concorrenza)|analisi (?:di |del |sul )?mercato|competitors?|concorrenti|nicchi[ae]|"
    r"conviene entrare (?:in|nel|nella)|quanto vale il mercato|prezzi (?:dei concorrenti|della concorrenza))\b"
)


def mercato(comando):
    comando = " ".join(re.findall(r"\w+", comando.casefold()))
    if re.search(r"\b(?:non|annulla|interrompi|riprendi|mostra|leggi|invia|salva|elimina)\b", comando):
        return
    m = _MERCATO.search(comando)
    if not m or re.match(r"^(?:cos [eè]|che cos [eè]|cosa significa|come si fa|che cosa [eè]|spiegami cos [eè]) ", comando):
        return
    tema = re.sub(r"^(?:(?:su|sul|sui|sugli|sulle|sulla|dei|degli|delle|per|del|della|di|nel|in|il|i|la|le|una|un) )+",
                  "", comando[m.end():].strip())
    if m.group().startswith(("analisi","analizza")):
        from brief_mercato import incompleto, iniziali
        if incompleto(tema) or iniziali(comando):
            tema = ""
    elif not tema:
        tema = re.sub(r"^(?:fammi|analizza|cerca|trova|quali sono|chi sono|i|una|un|fai|per) ", "", comando[:m.start()]).strip()
    return Intento("analisi_mercato", argomento=tema)


def classifica(comando, progetto=None, alias=()):
    """Restituisce l'intento riconosciuto o None per lasciare la frase ai gestori esistenti."""
    comando = " ".join((comando or "").split())
    if not comando or len(comando) > 300:
        return None
    if analisi := mercato(comando):
        return analisi
    if _CAPACITA.fullmatch(comando):
        return Intento("capacita")
    if _AREE.fullmatch(comando):
        return Intento("aree")
    if _ULTIME_NOTE.fullmatch(comando):
        return Intento("ultime_note")
    if _DIAGNOSTICA.fullmatch(comando):
        return Intento("diagnostica")
    if _CONFERMA_GENERICA.fullmatch(comando):
        return Intento("conferma_generica")
    if _INTERROTTA.fullmatch(comando) and len(comando.split()) >= 2:
        return Intento("chiarimento", motivo="Mi sembra che la frase si sia interrotta. Può ripeterla per intero?")
    area = _alias_richiesto(comando, tuple(a.casefold() for a in alias))
    if area:
        return Intento("esplora", argomento=area)
    episodica = _EPISODICA.fullmatch(comando)
    if episodica and "memoria episodica" not in comando:
        return Intento("canonico", "cerca nella memoria episodica " + episodica["q"].strip())
    anteprima = _ANTEPRIMA.fullmatch(comando)
    if anteprima:
        if anteprima[1]:
            return Intento("canonico", "mostrami l anteprima della promozione di carta blu")
        return Intento("canonico", "prepara la promozione di carta blu")
    for schema, canonico in _CANONICI[1:]:
        if re.fullmatch(_SALUTO + schema + r"\s*" + _CORTESIA, comando):
            return Intento("canonico", canonico)
    for schema, canonico in _RIFERITI:
        if re.fullmatch(_SALUTO + schema + r"\s*" + _CORTESIA, comando):
            if _progetto_sandbox(progetto):
                return Intento("canonico", canonico)
            motivo = (f"La sandbox è configurata solo per Carta blu, non per {progetto}." if progetto else
                      "Non c'è un progetto attivo.")
            return Intento("chiarimento", motivo=motivo + " Dica «Riprendiamo il progetto Carta blu» oppure "
                           "nomini il progetto nella richiesta.")
    return None
