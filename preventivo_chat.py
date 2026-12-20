"""Preventivi in chat. Una bozza ha dati propri, separati dai documenti storici."""

import json
import re
from decimal import ROUND_HALF_UP, Decimal

import archivio_locale
import filo_documenti
import proposta_agenda
from comprensione import parole

_SOLO_BOZZA = re.compile(
    r"(?:[.,!;\s]+(?:solo (?:una )?bozza|(?:non|senza) (?:inviare|mandare|spedir[el]a?)"
    r"(?: niente| nulla| a nessuno)?))+[.!?\s]*$",
    re.I,
)
_CANONE = re.compile(
    r"(?<![\d.,-])(?P<prezzo>\d{1,2}(?:\.\d{3})|\d{1,5})(?P<cent>[.,]\d{1,2})?"
    r"\s*(?:euro|€)?\s*(?:al mese|mensili|/mese)\b",
    re.I,
)
_DURATA = re.compile(
    r"\b(?:per |durata (?:di )?)?(\d{1,2}|un|uno|due|tre|quattro|cinque|sei|sette|otto|nove|dieci|undici|dodici) (?:di )?mes[ei]\b"
)
_RITORNO = re.compile(
    r"^(?:torniamo|torna|ritorniamo|riprendiamo) (?:alla|la) bozza "
    r"(?:(.+?) )??(?:per|di) (.+?)((?: (?:facciamo|mettiamo|anzi|meglio|quanto|cambiamo|portiamo) .+)?)$"
)


def solo_bozza(frase):
    return _SOLO_BOZZA.sub("", frase) if "preventivo" in frase.lower() else frase


# L'apertura indica la creazione di una bozza. Una domanda sui prezzi passati
# o un semplice riferimento a un documento non devono entrare in questo flusso.
_APERTURA = re.compile(
    r"^(?:(?:allora|per favore|senti|avrei bisogno|ho bisogno di|ho bisogno che|mi serve|mi occorre|vorrei|voglio|potresti|puoi|che|tu|mi|di)[,\s]+)*"
    r"(?:faccia|facessi|fare|farmi|fai|fammi|crei|creassi|crea|creare|crearmi|prepari|preparassi|prepara|preparami|preparare|prepararmi|rediga|redigi)"
    r"\s+(?:un |il )?(?:nuovo )?preventivo\b"
    r"|^(?:mi serve|mi occorre|vorrei|ho bisogno di|avrei bisogno di) (?:un |il )(?:nuovo )?preventivo\b",
    re.I,
)
_STORICO = re.compile(
    r"\b(?:vecchio|precedente|storico|avev\w*|inviato|scors\w*|già|fatto|passato|quanto cost\w*)\b"
)
_RACCORDO = re.compile(
    r"^(?:e\s+)?(?:(?:per quanto riguarda|riguardo a|relativo a|per|su)\s+)?(?:il |la |lo |l['’]?)?"
    r"(?=posizionamento\b|seo\b|ottimizzazione\b)",
    re.I,
)


def richiesta(frase):
    m = _APERTURA.match(frase)
    if not m or _STORICO.search(parole(frase)):
        return
    resto = frase[m.end() :].strip(" ,.!?")
    if not resto or re.fullmatch(r"per (?:un|una) cliente", resto, re.I):
        return "Prepara un preventivo"
    if re.match(r"^(?:per|ad?|al|di)\s+", resto, re.I):
        return "Prepara un preventivo " + resto


def descrizione(testo):
    testo = testo.strip(" ,.!?")
    return re.sub(r"^seo\b", "SEO", _RACCORDO.sub("", testo), flags=re.I)


def _vicini(a, b):
    # Al massimo una lettera diversa, in più o in meno, su nomi lunghi.
    if min(len(a), len(b)) < 8 or abs(len(a) - len(b)) > 1:
        return False
    if len(a) == len(b):
        return sum(x != y for x, y in zip(a, b)) == 1
    lungo, corto = sorted((a, b), key=len, reverse=True)
    return any(lungo[:i] + lungo[i + 1 :] == corto for i in range(len(lungo)))


def possibile_cliente(env, destinatario, servizio):
    """Solo una proposta. Mai selezione, lettura del fascicolo o associazione automatica."""
    from aree_lettura import radici
    from fascicoli import _catalogo

    parti = re.split(
        r"\s+(?:e )?(?:per quanto riguarda|per|riguardo a|relativo a)\s+", destinatario, maxsplit=1
    )
    nome = re.sub(r"^(?:il |la )?(?:cliente )?", "", parti[0])
    lavoro = descrizione(parti[1]) if len(parti) > 1 else ""
    if lavoro and not servizio.fullmatch(lavoro.lower()):
        return None
    if len(nome.split()) > 5 or not re.fullmatch(r"[a-zà-ù ]{8,60}", nome):
        return None
    chiave = filo_documenti._identita(nome)
    candidati = [
        p.name
        for area, _, p in _catalogo(radici(env))
        if area == "Second Brain"
        and p.parts[:2] == ("projects", "clienti")
        and _vicini(chiave, filo_documenti._identita(p.name))
    ]
    if len(candidati) == 1:
        return candidati[0], lavoro


def inizia(env, c, servizio):
    """Il destinatario può precedere sia il lavoro sia il verbo della richiesta."""
    if not re.search(
        r"\b(?:fare|preparare|creare|scrivere|redigere|fammi|preparami|prepara) "
        r"(?:un |il )?(?:nuovo )?preventivo\b",
        c,
    ):
        return
    if re.search(r"\b(?:non|vecchio|precedente|cerca\w*|trov\w*|avevo|quello|già|costava)\b", c):
        return
    parte = c.split("preventivo", 1)[0]
    residuo, cliente = filo_documenti._cliente(env, parte)
    if not cliente:
        return
    if filo_documenti._cliente(env, residuo)[1]:
        return ""
    # Estrae il servizio dal segmento descrittivo, senza includere la domanda successiva.
    parte = re.split(r"\b(?:mi dai|mi aiuti|puoi|fammi|prepara\w*|crea\w*|fare)\b", residuo)[0]
    m = re.search(r"\b" + servizio.pattern, parte)
    lavoro = re.sub(r"\bseo\b", "SEO", m[0].strip()) if m else ""
    return f"Prepara un preventivo per {cliente.replace('-', ' ')}" + (" per " + lavoro if lavoro else "")


def riprendi(env, dati, c):
    """Solo versioni della stessa chat e dello stesso progetto, mai l'ultimo file letto."""
    m = _RITORNO.fullmatch(c)
    filo = dati.get("_filo") or {}
    if not m or dati.get("_in_risposta_a"):
        return
    if not filo:
        return False
    residuo, nome = filo_documenti._cliente(env, m[2])
    if not nome or residuo.strip() not in ("", "la", "il", "il cliente"):
        return False
    db = env.get("JARVIS_MARK_III_CRONOLOGIA") or archivio_locale.PERCORSO
    with archivio_locale.connessione(db, ()) as con:
        righe = con.execute(
            """SELECT * FROM vi_scambi WHERE spazio=? AND id<=? AND bozza<>''
               AND json_extract(tema,'$.tipo')='offerta' AND json_extract(tema,'$.cliente')=?
               ORDER BY id DESC LIMIT 50""",
            (filo["spazio"], filo["id"], nome.replace("-", " ").title()),
        ).fetchall()
    for r in righe:
        tema = json.loads(r["tema"])
        if m[1] and not set(m[1].split()) <= set(parole(tema.get("servizio", "")).split()):
            continue
        dati["_filo"] = dict(r)
        dati["dialogo"] = tema
        return tema, m[3].strip()
    return False


def euro(numero):
    return f"{numero:,.2f}".translate(str.maketrans(".,", ",.")).removesuffix(",00")


def numero(prezzo):
    return Decimal(prezzo.replace(".", "").replace(",", "."))


def canone(dettagli, prima):
    """Distingue durata da consegna e vecchia tariffa da nuova tariffa."""
    c = parole(dettagli)
    mensile = bool(prima.get("mensile"))
    quote = list(_CANONE.finditer(dettagli))
    durate = list(_DURATA.finditer(c))
    if not quote and not (mensile and durate):
        return
    prezzo = prima.get("prezzo", "")
    mesi = prima.get("mesi")
    if len(quote) > 1 or len(durate) > 1:
        return "mi indichi un solo canone e una durata in mesi."
    if durate:
        mesi = proposta_agenda.numero(durate[0][1])
        if not 1 <= mesi <= 99:
            return "per quanti mesi, in cifre?"
    servizio = prima.get("servizio", "")
    if quote:
        m = quote[0]
        resto = dettagli[m.end() :].strip(" .,!?")
        cambio = re.match(r"^(?:invece di|anziché|al posto di) (\d+(?:[.,]\d{1,2})?)\b", resto, re.I)
        if cambio:
            if not mensile or not prezzo or Decimal(cambio[1].replace(",", ".")) != numero(prezzo):
                return f"la tariffa precedente non coincide. Nella bozza leggo {prezzo or 'un importo non definito'} euro al mese. Quale tariffa uso?"
            resto = resto[cambio.end() :].strip(" .,!?")
        resto = _DURATA.sub("", parole(resto)).strip()
        if resto not in (
            "",
            "quanto viene",
            "quanto viene in tutto",
            "quanto fa",
            "in tutto",
            "in totale",
        ):
            return "mi precisa il canone mensile e la durata? Non ho cambiato la bozza."
        prezzo = euro(Decimal(m["prezzo"].replace(".", "") + (m["cent"] or "").replace(",", ".")))
        prefisso = re.sub(
            r"^(?:(?:per|il|lo|la|da|di|a|un|una|anzi|meglio|facciamo|mettiamo|portiamo) )+",
            "",
            dettagli[: m.start()],
            flags=re.I,
        )
        prefisso = re.sub(r"\s+(?:di|a|da|per)$", "", prefisso.strip(" ,.!?"), flags=re.I)
        if prefisso:
            servizio = prefisso
    if not servizio:
        return "quale servizio vuole quotare con questo canone?"
    riduzione = prima.get("sconto")
    if riduzione and (not mesi or riduzione[0] > mesi):
        return "lo sconto ricadrebbe fuori dalla nuova durata. Per quale mese intende applicarlo?"
    return servizio, prezzo, mesi, riduzione


_ORDINALI = (
    "primo",
    "secondo",
    "terzo",
    "quarto",
    "quinto",
    "sesto",
    "settimo",
    "ottavo",
    "nono",
    "decimo",
)
_PERCENTUALE = re.compile(r"(?<![\d.,-])(\d{1,3})(?:\s*%|\s+per cento\b)", re.I)


def sconto(frase, prima):
    """Modifica soltanto la versione in chat. Una percentuale senza mese richiede chiarimento."""
    c = parole(frase)
    if not prima.get("mensile") or not re.search(r"\bscont\w*\b", c):
        return
    if re.search(r"\b(?:vecchio|precedente|storico)\b", c) and not re.search(
        r"\bsenza (?:toccare|modificare)\b", c
    ):
        return
    if re.search(r"\b(?:senza sconto|togli lo sconto|rimuovi lo sconto)\b", c):
        return prima["servizio"], prima["prezzo"], prima.get("mesi"), None
    mesi = prima.get("mesi")
    durate = list(_DURATA.finditer(c))
    if len(durate) == 1:
        mesi = proposta_agenda.numero(durate[0][1])
    valori = _PERCENTUALE.findall(frase)
    ordinali = [i for i, t in enumerate(_ORDINALI, 1) if t in c.split()]
    if (
        len(valori) != 1
        or not 0 < int(valori[0]) <= 100
        or not mesi
        or not 1 <= mesi <= 99
        or len(ordinali) != 1
        or ordinali[0] > mesi
        or len(durate) > 1
        or re.search(r"\b(?:euro|canone|tutti|ogni|dal|non)\b", c)
    ):
        return "mi specifichi un mese e una sola percentuale di sconto. La bozza resta invariata."
    return prima["servizio"], prima["prezzo"], mesi, (ordinali[0], int(valori[0]))


def piano(prezzo, mesi, riduzione):
    if not mesi:
        return "da definire", ""
    importo = numero(prezzo)
    rate = [importo] * mesi
    if riduzione:
        mese, percentuale = riduzione
        rate[mese - 1] = (importo * (100 - percentuale) / 100).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
    totale = euro(sum(rate)) + " euro"
    if not riduzione:
        return totale, ""
    righe = [
        f"Mese {n} · {euro(importo)} euro" + (f" (sconto {percentuale}%)" if n == mese else "")
        for n, importo in enumerate(rate, 1)
    ]
    return totale, "\n" + "\n".join(righe)
