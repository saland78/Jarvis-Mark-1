"""Risolve riferimenti italiani nello spazio attivo, senza accesso alle fonti."""
import json
import re
from contextlib import closing
from pathlib import Path
import sqlite3

# Conservare la grafia del soggetto. Nessun frammento di risposta diventa query.
_NOME = re.compile(r"[A-Za-zÀ-ÖØ-öø-ÿ][A-Za-zÀ-ÖØ-öø-ÿ'’.-]*(?: [A-Za-zÀ-ÖØ-öø-ÿ][A-Za-zÀ-ÖØ-öø-ÿ'’.-]*){0,6}")
_RUOLI = {
    "musica": "tenore soprano baritono cantante musicista compositore compositrice pianista violinista direttore cantautore cantautrice",
    "arte": "artista pittore pittrice scultore scultrice architetto architetta fotografo fotografa",
    "scienza": "scienziato scienziata fisico fisica chimico chimica matematico matematica astronomo astronoma biologo biologa neurobiologo neurobiologa neurologo neurologa medico medica ricercatore ricercatrice inventore inventrice ingegnere ingegnera",
    "letteratura": "scrittore scrittrice poeta poetessa autore autrice romanziere filosofo filosofa",
    "cinema": "attore attrice regista",
    "storia": "re regina imperatore imperatrice presidente esploratore esploratrice",
    "sport": "sportivo sportiva tennista calciatore calciatrice pilota",
}
_FAMIGLIA = {r: k for k, v in _RUOLI.items() for r in v.split()}
_PERSONA = set(_FAMIGLIA) | {"persona", "personaggio", "uomo", "donna"}
_LUOGHI = set("città paese capitale stato regione isola continente fiume monte lago pianeta satellite".split())
_OGGETTI = set("formato linguaggio tecnologia opera libro romanzo film museo monumento".split())
_CLASSI = _PERSONA | _LUOGHI | _OGGETTI
_CLASSE = "|".join(sorted(_CLASSI, key=len, reverse=True))
_RIPRESA = re.compile(
    rf"^(?:(?:ok|bene|ora|adesso)[, ]+)?(?:(?:torniamo|torna|ritorniamo|tornando|ripensando|riguardo|quanto) "
    rf"(?:a|al|alla|all['’]|allo|sul|sulla) *|(?:riprendi|riprendiamo) (?:il|la|lo|l['’]) *)"
    rf"(?P<tipo>{_CLASSE}|lui|lei)(?: di prima| precedente| di cui parlavamo)?[.?!,:; ]+(?P<resto>.+)", re.I)
_BIO = re.compile(
    r"(?:(?:e |ma )?(?:dove|quando|in che (?:anno|città)|in quale [\wà-ù]+|quale [\wà-ù]+|quali [\wà-ù]+|"
    r"per (?:cosa|che cosa)|come|che cosa|cosa|a che età|quanti anni|quanti premi|perché) )"
    r"(?:(?:è|era|fu|ha|aveva|si è|si era|venne) (?:stat[oa] )?(?:nat[oa]|mort[oa]|vissut[oa]|debuttato|esordito|"
    r"scritto|composto|scoperto|inventato|dipinto|vinto|ricevuto|realizzato|famos[oa]|not[oa]|studiato|lavorato|"
    r"pubblicato|interpretato|recitato|cantato|premiat[oa]|sposat[oa]|recat[oa])|nacque|morì|visse|debuttò|"
    r"esordì|scrisse|compose|scoprì|inventò|dipinse|vinse|studiò|lavorò|pubblicò|cantò|recitò)\b", re.I)


def _diretta(q):
    m = re.fullmatch(r"(?:chi (?:è|era|fu|è stat[oa])|parlami di|raccontami di|biografia di) (.+)", q, re.I)
    classe = "persona"
    if not m:
        m = re.fullmatch(r"(?:qual è la capitale (?:della |dello |del |di |dell['’])|dove si trova )(.+)", q, re.I)
        classe = "luogo"
    if not m:
        m = re.fullmatch(r".*?\b(?:cos['’]è|che cos['’]è|cosa è|a cosa serve) (.+)", q, re.I)
        classe = "argomento"
    if not m:
        return
    nome = m[1]
    prefisso = re.match(rf"(?:(?:il |la |lo |l['’]|un |una )?({_CLASSE}) )(.+)$", nome, re.I)
    if prefisso:
        classe, nome = prefisso[1].lower(), prefisso[2]
    if (_NOME.fullmatch(nome) and not re.search(r"\b(?:lui|lei|loro|suo|sua|mio|mia|quella|quello|prima|e|o)\b", nome, re.I)
            and nome.casefold() not in _CLASSI):
        return nome, classe


def _storia(db, spazio):
    if not db or not spazio:
        return
    # Il reset della chat rimuove il filo e i sospesi, pur conservando la cronologia.
    query = """SELECT s.tema,s.risposta,s.id=f.corrente
        FROM vi_scambi s JOIN vi_filo f ON f.spazio=s.spazio
        LEFT JOIN vi_sospesi p ON p.spazio=s.spazio AND p.scambio=s.id
        WHERE s.spazio=? AND (s.id=f.corrente OR p.scambio IS NOT NULL)
        AND json_extract(s.tema,'$.tipo') IN ('conoscenza','ricerca')
        ORDER BY s.id=f.corrente DESC,p.ordine DESC LIMIT 20"""
    with closing(sqlite3.connect(Path(db).absolute().as_uri()+'?mode=ro', uri=True, timeout=2)) as con:
        righe = con.execute(query, (spazio,)).fetchall()
    for tema, risposta, attivo in righe:
        t = json.loads(tema)
        nome, classe = t.get('entita'), t.get('classe')
        if not nome and t.get('tipo') == 'ricerca':
            nome, classe = _diretta((t.get('domanda') or '').rstrip('?.! ')) or ('', '')
        if not isinstance(nome,str) or not _NOME.fullmatch(nome):
            continue
        ruoli = set(re.findall(r"\b[\wà-ù]+\b", risposta[:400].casefold())) & _CLASSI
        if re.search(r"\b(?:compose|ha composto|componendo)\b.{0,75}\b(?:concerti|musiche|sinfonie|sonate|opere liriche)\b", risposta, re.I):
            ruoli.add("compositore")
        yield nome, classe, ruoli, attivo


def risolvi(db, spazio, testo):
    """Il chiamante verifica che la singola domanda risolta sia pubblicabile."""
    q = ' '.join(testo.split()).rstrip('?! .')
    richiamo = _RIPRESA.fullmatch(q)
    if not richiamo:
        nuovo = _diretta(q)
        if nuovo:
            return testo, *nuovo
    tipo = richiamo['tipo'].lower() if richiamo else ''
    resto = richiamo['resto'] if richiamo else q
    pronomi = re.search(r"\b(?:lui|lei|su[oaie]|suoi)\b", resto, re.I)
    bio = _BIO.match(resto)
    if not (richiamo or bio or pronomi):
        return
    if not richiamo and bio and not pronomi and not re.fullmatch(
            r"(?: e (?:in (?:che|quale) anno|quando|dove|perché))?", resto[bio.end():], re.I):
        # Un complemento può essere un nuovo soggetto esplicito.
        return
    persone = tipo in _PERSONA or tipo in ('lui','lei') or bio
    possibili, precisi, affini = {}, {}, {}
    for nome, classe, ruoli, attivo in _storia(db, spazio):
        if persone and classe not in _PERSONA:
            continue
        if tipo in _LUOGHI and classe not in _LUOGHI | {'luogo'}:
            continue
        if tipo in _OGGETTI and classe not in _OGGETTI | {'argomento'}:
            continue
        famiglie = {_FAMIGLIA[x] for x in (ruoli | {classe}) if x in _FAMIGLIA}
        if tipo in _FAMIGLIA and famiglie and _FAMIGLIA[tipo] not in famiglie:
            continue
        key = nome.casefold()
        possibili.setdefault(key, (nome, classe))
        if tipo and tipo in ruoli | {classe}:
            precisi.setdefault(key, (nome, classe))
        if tipo in _FAMIGLIA and _FAMIGLIA[tipo] in famiglie:
            affini.setdefault(key, (nome, classe))
        if richiamo and "di prima" in q.casefold() and (key in precisi or key in affini and tipo in {"scienziato","scienziata","artista","musicista","sportivo","sportiva","autore","autrice"}):
            break
        if attivo and not richiamo:
            break
    candidati = list((precisi or affini or possibili).values())
    if not candidati:
        return ('', 'A chi si riferisce?' if persone else 'Quale argomento intende?', 'chiarimento') if richiamo or bio else None
    if len(candidati) > 1:
        return '', f"Intende {candidati[0][0]} o {candidati[1][0]}?", 'chiarimento'
    nome, classe = candidati[0]
    resto = re.sub(r"^(?:e|ma) ", "", resto, flags=re.I)
    resto = re.sub(r"\b(?:lui|lei)\b", nome, resto, flags=re.I)
    if nome.casefold() not in resto.casefold():
        resto = nome + ', ' + resto
    return resto+'?', nome, tipo if tipo in _CLASSI else classe
