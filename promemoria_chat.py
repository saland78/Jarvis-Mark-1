"""Interpreta una bozza locale. La registrazione richiede la chat personale verificata."""

import re
from datetime import datetime

import calendario_jarvis as cal
import numeri_parlati
import promemoria_wa
import proposta_agenda as agenda

_INIZIO = re.compile(
    r"^(?:(?:lasciamo stare|cambia argomento|altra cosa|allora|per favore|puoi|mi|invece|ok) )*"
    r"(?:ricordami|ricordarmi|(?:crea|imposta\w*|mettimi|segna\w*|fammi|prepara\w*) (?:un |il )?promemoria)\b"
)
_SEGUI = re.compile(r"^(?:(?:no|anzi|meglio|invece|facciamo|volevo dire|intendevo|allora|per|sì|si) )+")
_RICORDA = re.compile(
    r"(?:a che ora (?:è|era)|quando (?:è|era)|riprendi|mostra(?:mi)?) (?:il )?promemoria"
)
_BLOCCA = re.compile(
    r"\b(?:conferma\w*|esegu\w*|autorizz\w*|invi\w*|manda\w*|annulla|cancella|non|elimina|salva)\b"
)


def interpreta(c, prima, adesso=None, *, personale=False):
    inizio = _INIZIO.match(c)
    seguito = not inizio and prima.get("tipo") == "promemoria_chat"
    if not (inizio or seguito) or (_BLOCCA.search(c) and not (personale and inizio)):
        return
    testo = c[inizio.end() :].strip() if inizio else c
    stato = {} if inizio else {k: prima[k] for k in ("titolo", "data", "ora") if k in prima}
    adesso = adesso or datetime.now(cal.ROMA)
    ripresa = seguito and _RICORDA.fullmatch(testo)
    if ripresa:
        testo = ""
    if seguito and not ripresa:
        testo = _SEGUI.sub("", testo)
    giorni = list(agenda._GIORNO.finditer(testo))
    ore = [m for m in agenda._ORA.finditer(testo) if agenda._ora(m)]
    titolo_mancante = (
        seguito
        and not ripresa
        and not stato.get("titolo")
        and re.match(r"^(?:di )?\w+(?:are|ere|ire)\b", testo)
    )
    if seguito and not ripresa and not titolo_mancante:
        residuo = agenda._GIORNO.sub("", agenda._ORA.sub("", testo)).strip()
        if (not giorni and not ore) or residuo:
            return
    if not giorni and not ore and inizio and inizio[0].endswith(("ricordami", "ricordarmi")):
        if not testo.startswith("di ") or testo.startswith(("di chi ", "di cosa ")):
            return
    if (
        len(giorni) > 1
        or len(ore) > 2
        or (
            len(ore) == 2
            and not re.fullmatch(
                r"(?:anzi|meglio|volevo dire|intendevo)(?: facciamo)?",
                testo[ore[0].end() : ore[1].start()].strip(),
            )
        )
        or re.search(r"\b(?:sera|notte|pomeriggio|mattina|settimana|prossim\w*|tra|fra|meno)\b", testo)
    ):
        return (
            "mi indichi un solo giorno e un orario in formato 24 ore. Nessun avviso attivo.",
            stato,
            seguito,
        )
    if giorni:
        stato["data"] = cal.intervallo(giorni[0][0], adesso)[0].date().isoformat()
    if ore:
        h, m = agenda._ora(ore[-1])
        stato["ora"] = f"{h:02d}:{m:02d}"
        testo = testo[: ore[0].start()] + " " + testo[ore[-1].end() :]
    if inizio or titolo_mancante:
        titolo = " ".join(agenda._GIORNO.sub(" ", testo).split())
        titolo = re.sub(r"^(?:(?:per|di|che|devo) )+", "", titolo).strip()
        if titolo not in ("per", "di", "che") and 2 <= len(titolo) <= 180:
            stato["titolo"] = re.sub(r"\bkdp\b", "KDP", titolo)
    if not stato.get("titolo"):
        return "che cosa devo ricordarle? Nessun avviso attivo.", stato, seguito
    titolo = stato["titolo"]
    if not stato.get("data") or not stato.get("ora"):
        domanda = "che giorno e a che ora" if not stato.get("data") else "a che ora"
        if stato.get("ora"):
            domanda = "che giorno"
        return f"per «{titolo}», {domanda}? Nessun avviso attivo.", stato, seguito
    giorno = datetime.fromisoformat(stato["data"] + "T" + stato["ora"]).replace(tzinfo=cal.ROMA)
    if not ripresa and (giorno <= adesso or giorno.utcoffset() != giorno.replace(fold=1).utcoffset()):
        stato.pop("data")
        return (
            "l’orario è passato o ambiguo. Quale giorno e ora intende? Nessun avviso attivo.",
            stato,
            seguito,
        )
    if personale:
        stato["quando"] = int(giorno.timestamp())
    return (
        f"bozza del promemoria per {cal.GIORNI[giorno.weekday()]} {giorno:%d/%m} alle {giorno:%H:%M} "
        f"· {titolo}. Nessun avviso attivo. Per attivarlo usi il Mac.",
        stato,
        seguito,
    )


_RELATIVO = re.compile(r"\b(?:tra|fra)\s+([^,]{1,48}?)\s+(minut[oi]|or[ae])\b")
_ANNULLA = re.compile(
    r"^(?:annulla|disattiva|togli|rimuovi) (?:il |l |questo |quel |ultimo |mio )*promemoria(?: grazie)?$"
)
_ELENCO = re.compile(
    r"^(?:(?:mostrami|elenca|quali sono|leggi|ricordami) )?(?:i |miei )*promemoria(?: attivi)?$"
)
_CORREGGI = re.compile(r"^(?:sposta|cambia|rimanda) (?:il |questo |l ultimo )?promemoria (?:a )?")


_FRAZIONI = {"mezz": 30, "mezza": 30, "un quarto": 15, "tre quarti": 45}
_DURATA = re.compile(
    r"\b(tra|fra) (mezz|mezza|un quarto|tre quarti|\w+)(?: d)? or[ae]\b"
    r"(?: e (un quarto|tre quarti|\w+)(?: minut[oi])?)?"
)


def _durata(m):
    ore = numeri_parlati.numero(m[2])
    if ore is None:
        if m[3] or m[2] not in _FRAZIONI:
            return m[0]
        totale = _FRAZIONI[m[2]]
    else:
        minuti = _FRAZIONI.get(m[3], numeri_parlati.numero(m[3] or "0"))
        if minuti is None or minuti >= 60 or not 1 <= ore <= 1440:
            return m[1] + " imprecisati minuti"
        totale = ore * 60 + minuti
    return f"{m[1]} {totale} minuti"


def dedicato(ctx, comando):
    """Verbi condivisi con il Mac: ammetti solo il percorso isolato dei promemoria."""
    return isinstance(ctx, promemoria_wa.Ingresso) and bool(
        re.match(r"^(?:crea|sposta|disattiva) (?:un |il |questo |l ultimo )?promemoria\b", comando)
    )


def personale(ctx, c, prima):
    """Solo il canale autenticato può passare un Ingresso. Una frase generica non attiva bozze."""
    if not isinstance(ctx, promemoria_wa.Ingresso):
        return
    if _ELENCO.fullmatch(c):
        return promemoria_wa.elenco(ctx), None, False
    inizio = _INIZIO.match(c)
    seguito = not inizio and prima.get("tipo") == "promemoria_chat"
    precedente = prima if seguito else {}
    if _ANNULLA.fullmatch(c) or _RICORDA.fullmatch(c) and precedente.get("memo_id"):
        azione = "annulla" if _ANNULLA.fullmatch(c) else "consulta"
        risposta, stato = promemoria_wa.registra(ctx, precedente, None, None, azione)
        return risposta, stato, seguito
    if not (inizio or seguito):
        return
    adesso = datetime.fromtimestamp(ctx.ora, cal.ROMA)
    if seguito:
        c = _CORREGGI.sub("", c)
    contenuto = c[inizio.end() :].strip() if inizio else _SEGUI.sub("", c)
    if _BLOCCA.search(c) and not inizio:
        return
    if inizio and (re.search(r"\b(?:non|senza|conferma|esegui|autorizza)\b", c) or len(c) > 400):
        return "non ho attivato alcun promemoria. Mi indichi un’unica richiesta.", None, False

    def registra(titolo, quando):
        risposta, stato = promemoria_wa.registra(ctx, precedente, titolo, quando, "registra")
        return risposta, stato, seguito

    def dubbio(titolo):
        stato = dict(precedente, titolo=titolo) if titolo else dict(precedente)
        stato.pop("tipo", None)
        stato.pop("_rif_documento", None)
        stato["attesa"] = "orario"
        return "quale intervallo o orario esatto intende? Non ho cambiato i promemoria.", stato, seguito

    contenuto = _DURATA.sub(_durata, contenuto)
    intervalli = list(_RELATIVO.finditer(contenuto))
    if intervalli:
        primo = intervalli[0]
        if seguito and (primo.start() or primo.end() != len(contenuto)):
            return
        titolo = (
            " ".join((contenuto[: primo.start()] + " " + contenuto[primo.end() :]).split())
            if inizio
            else prima.get("titolo", "")
        )
        titolo = re.sub(r"^(?:di |che devo )", "", titolo)
        cifra = numeri_parlati.numero(primo[1])
        if (
            len(intervalli) != 1
            or not cifra
            or cifra > 1440 * 60
            or contenuto[primo.end() :].startswith(" e ")
            or agenda._GIORNO.search(contenuto)
            or re.search(r"\b(?:alle|ore|oppure|anzi|secondi|domattina)\b", titolo)
            or re.search(r"\b(?:o|oppure) \d", titolo)
        ):
            return dubbio(titolo if len(intervalli) == 1 else "")
        quando = ctx.ora + cifra * (60 if primo[2].startswith("min") else 3600)
        if not titolo:
            return "che cosa devo ricordarle?", dict(scadenza=quando, attesa="titolo"), seguito
        return registra(titolo, quando)
    if (
        seguito
        and prima.get("attesa") == "titolo"
        and prima.get("scadenza")
        and re.match(r"^(?:di )?\w+(?:are|ere|ire)\b", contenuto)
    ):
        return registra(contenuto.removeprefix("di "), prima["scadenza"])
    if inizio and re.search(r"\b(?:tra|fra|settimana|prossim\w*)\b", contenuto):
        return dubbio("")
    if (
        inizio
        and inizio[0].endswith(("ricordami", "ricordarmi"))
        and not (agenda._GIORNO.search(c) or agenda._ORA.search(c) or contenuto.startswith("di "))
    ):
        return
    # Riusa la grammatica degli appuntamenti, mantenendo la data assoluta fra turni.
    if re.search(r"\b(?:alle|all|ore|le) (?:ore )?\d{1,2} e? ?\d{3,}\b", c):
        return dubbio(precedente.get("titolo", ""))
    if re.search(r"\b(?:domani|oggi|dopodomani|alle|ore|all)\b", c) and (
        re.search(r"\b(?:oppure|o|o magari|dalle|fino alle|circa|verso)\b", c)
        or re.search(r"\b(?:alle|ore|all) (?:\w+) (?:e )?(?:[6-9]\d|[1-9]\d{2,})\b", c)
    ):
        return dubbio(precedente.get("titolo", ""))
    if re.search(r"\b(?:alle|ore|all) (?:\w+) (?:e )?(?:\w+)\b", c):
        for m in re.finditer(r"\b(?:alle|ore|all) \w+ (?:e )?(\w+)\b", c):
            minuti = numeri_parlati.numero(m[1])
            if minuti is not None and minuti >= 60:
                return dubbio(precedente.get("titolo", ""))
    c = re.sub(
        r"\b(alle|ore|all|le) (\w+) (?:e )?(\w+)\b",
        lambda m: (
            f"{m[1]} {m[2]} {numeri_parlati.numero(m[3])}"
            if numeri_parlati.numero(m[3]) is not None and m[3] != "un"
            else m[0]
        ),
        c,
    )
    info = interpreta(c, precedente, adesso, personale=True)
    if not info:
        return
    breve, stato, _ = info
    if "quando" not in stato:
        if stato.get("data") and stato.get("ora") and stato.get("titolo"):
            return dubbio(stato["titolo"])
        if precedente.get("memo_id"):
            return "mi indica un orario valido? Resta attivo il promemoria precedente.", None, seguito
        return breve, stato, seguito
    return registra(stato["titolo"], stato["quando"])
