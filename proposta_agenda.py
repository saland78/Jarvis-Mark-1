"""Verifica gli appuntamenti in sola lettura e prepara una proposta importabile sul Mac."""

import re
from datetime import datetime, timezone

import calendario_jarvis as cal
from comprensione import parole

_ORE = [
    "zero",
    "una",
    "due",
    "tre",
    "quattro",
    "cinque",
    "sei",
    "sette",
    "otto",
    "nove",
    "dieci",
    "undici",
    "dodici",
    "tredici",
    "quattordici",
    "quindici",
    "sedici",
    "diciassette",
    "diciotto",
    "diciannove",
    "venti",
    "ventuno",
    "ventidue",
    "ventitré",
]
_NUMERI = {v: i for i, v in enumerate(_ORE)}
_NUMERI.update(uno=1, ventitre=23, mezza=30, mezzo=30, trenta=30, quarto=15, quarantacinque=45)
_ORA = re.compile(
    r"\b(?:alle|all|ore|le) (?:ore )?(\w+)(?:(?: e)? (\d{1,2}|mezz[ao]|trenta|un quarto|quarantacinque|quindici))?\b"
)
_GIORNO = re.compile(r"\b(?:oggi|domani|dopodomani|" + "|".join(cal.GIORNI) + r")\b")
_EVENTO = re.compile(r"\b(?:appuntamento|call|riunione|incontro|telefonata|videocall)\b")
_CREAZIONE = re.compile(
    r"\b(?:segna\w*|crea\w*|fissa\w*|metti|inserisc\w*|aggiungi|prenota\w*|registra\w*|pianifica\w*)\b"
)
_SEGUITO = re.compile(
    r"(?:(?:no|anzi|invece|sì|si|facciamo|spostala|mettila|meglio|volevo dire|ma) )*(?:(?:alle|ore|all) .+|a che ora (?:era|è)(?: (?:la call|la riunione|l appuntamento|l incontro|la telefonata))?|(?:per )?(?:oggi|domani|dopodomani|"
    + "|".join(cal.GIORNI)
    + r")(?: alle .+)?|mostra la bozza|riprendi (?:la call|l appuntamento)|(?:confermo|salva|sì|si))"
)


def numero(s):
    return int(s) if s.isdecimal() and len(s) <= 2 else _NUMERI.get(s, -1)


def _ora(match):
    h = numero(match[1])
    m = numero((match[2] or "0").removeprefix("un "))
    return (h, m) if 0 <= h < 24 and 0 <= m < 60 else None


def _titolo(c, ora):
    # Il titolo è un dato locale. I servizi esterni e i partecipanti non ricevono nulla.
    parte = c[ora.end() :].strip() if ora else ""
    parte = re.sub(r"^(?:per |e )?(?:una |un |la |il )?", "", parte)
    tipo = re.search(r"\b(?:call|riunione|telefonata|incontro|videocall)\b", c)
    if not parte:
        prefisso = c[: ora.start()] if ora else c
        m = re.search(
            r"\b(?:call|riunione|appuntamento|incontro|telefonata|videocall) (?:con|per) .+", prefisso
        )
        if m:
            parte = m[0]
    parte = " ".join(_GIORNO.sub("", parte).split())
    if not _EVENTO.search(parte):
        parte = ((tipo[0] if tipo else "appuntamento") + " " + parte).strip()
    return re.sub(r"\bl ([aeiou])", r"l’\1", parte[:85]).capitalize()


def _verifica(inizio, titolo):
    esito = cal.consulta(*cal.intervallo("oggi", inizio))
    if esito.get("stato") != "ok":
        return "Non riesco a verificare l’agenda.", False
    avviso = "" if esito.get("principale") else " Calendario principale non verificato."
    stessa = []
    for e in esito["eventi"]:
        if int(e["inizio"]) <= inizio.timestamp() < e["fine"] and not e["tuttoIlGiorno"]:
            stessa.append(e)
    chiavi = set(parole(titolo).split()) - {
        "con",
        "la",
        "lo",
        "il",
        "le",
        "l",
        "per",
        "un",
        "una",
        "appuntamento",
        "call",
        "riunione",
    }
    if chiavi and any(
        chiavi <= set(parole(e["titolo"]).split()) and abs(e["inizio"] - inizio.timestamp()) < 60
        for e in stessa
    ):
        return "Trovo già un appuntamento corrispondente." + avviso, True
    if stessa:
        return "A quell’ora vedo un altro impegno. Verifichi la sovrapposizione." + avviso, True
    return "Non vedo un appuntamento corrispondente a quell’ora." + avviso, False


def interpreta(c, prima, adesso=None, *, remoto=False):
    proposta = prima.get("tipo") == "proposta_agenda"
    seguito = proposta and _SEGUITO.fullmatch(c)
    ora = _ORA.search(c)
    quando = _GIORNO.search(c)
    if not seguito and not (_EVENTO.search(c) and (_CREAZIONE.search(c) or (quando and ora))):
        return
    if re.search(
        r"\b(?:non|elimina|annulla|cancella|sposta|disdici|manda|invia|posta|mail|preventivo|meteo)\b", c
    ):
        return
    if not seguito and re.search(r"\b(?:ho|abbiamo) (?:un |degli )?appuntament[oi]\b", c) and not ora:
        return
    if not seguito and not (quando and ora):
        return "Mi indichi il giorno, l’ora e il titolo per la bozza in agenda.", None, None
    if (
        len(_ORA.findall(c)) > 1
        or len(_GIORNO.findall(c)) > 1
        or re.search(
            r"\b(?:prossim\w*|settimana|sera|notte|pomeriggio|mattina|meno|"
            + "|".join(cal.MESI)
            + r")\b",
            c,
        )
    ):
        return "Può precisare un solo giorno e l’ora in formato 24 ore?", None, None
    adesso = adesso or datetime.now(cal.ROMA)
    prima_ora = datetime.fromtimestamp(prima["inizio"], cal.ROMA) if seguito else None
    h_m = _ora(ora) if ora else (prima_ora.hour, prima_ora.minute)
    if not h_m:
        return "Non ho capito l’orario. Può ripeterlo in formato 24 ore?", None, None
    giorno = cal.intervallo(quando[0], adesso)[0] if quando else prima_ora
    inizio = giorno.replace(hour=h_m[0], minute=h_m[1], second=0, microsecond=0)
    titolo = prima["titolo"] if seguito else _titolo(c, ora)
    data = f"{cal.GIORNI[inizio.weekday()]} {inizio.day} {cal.MESI[inizio.month - 1]} alle {inizio:%H:%M}"
    if inizio <= adesso or inizio.utcoffset() != inizio.replace(fold=1).utcoffset():
        return (
            f"Ho capito {data}. La data è passata o l’ora è ambigua. Quale giorno e ora intende?",
            None,
            None,
        )
    stato = {"tipo": "proposta_agenda", "inizio": int(inizio.timestamp()), "titolo": titolo}
    nota, occupata = _verifica(inizio, titolo)
    riepilogo = f"{titolo}, {data}."
    if seguito and "a che ora" in c:
        return f"{riepilogo} {nota}", stato, None
    if occupata:
        return f"{riepilogo} {nota} Non ho aggiunto nulla.", stato, None
    if not seguito and (not _CREAZIONE.search(c) or re.search(r"\b(?:ha|hai|avevi|già) \w*segnato\b", c)):
        return f"{riepilogo} {nota} Vuole preparare la bozza di questo appuntamento?", stato, None
    if remoto:
        return (
            f"Bozza in chat per {riepilogo[:1].lower() + riepilogo[1:]} {nota} Nessuna modifica al calendario.",
            stato,
            None,
        )
    return (
        f"Bozza per {riepilogo[:1].lower() + riepilogo[1:]} {nota} Da importare sul Mac. Nessun invito inviato.",
        stato,
        inizio,
    )


def file_locale(stato, inizio):
    # Senza indirizzi, inviti, durata inventata o chiamate di scrittura EventKit.
    import hashlib

    titolo = stato["titolo"]
    if not re.fullmatch(r"[\w ’]{1,85}", titolo):
        return ""
    ident = hashlib.sha256(f"{inizio.timestamp()} {titolo}".encode()).hexdigest()[:24]

    def utc(t):
        return t.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")

    sommario = "SUMMARY:" + titolo
    parti = []
    while len(sommario.encode()) > 73:
        n = 73
        while len(sommario[:n].encode()) > 73:
            n -= 1
        parti.append(sommario[:n])
        sommario = " " + sommario[n:]
    return "\r\n".join(
        [
            "BEGIN:VCALENDAR",
            "VERSION:2.0",
            "PRODID:-//Jarvis//Agenda//IT",
            "BEGIN:VEVENT",
            "UID:" + ident + "@jarvis.local",
            "DTSTAMP:" + utc(datetime.now(timezone.utc)),
            "DTSTART:" + utc(inizio),
            *parti,
            sommario,
            "END:VEVENT",
            "END:VCALENDAR",
            "",
        ]
    )
