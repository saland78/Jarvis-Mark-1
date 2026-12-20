"""Revisioni locali della sola bozza testuale attiva. Non tocca file, accordi o invii."""
from datetime import date
import re
import secrets

import archivio_locale
import lingua_jarvis
import vi_dialoghi

_MESI = "gennaio febbraio marzo aprile maggio giugno luglio agosto settembre ottobre novembre dicembre".split()
_DATA = re.compile(r"\b\d{1,2} (?:" + "|".join(_MESI) + r")(?: \d{4})?\b", re.I)
_GIORNO = re.compile(r"\b(?:(?:luned|marted|mercoled|gioved|venerd)[iì]|sabato|domenica)\b", re.I)
_ORA = re.compile(r"\b(?:alle|ore|all[’']) ?(?:[01]?\d|2[0-3])(?:[:.][0-5]\d)?\b(?![:.]\d)", re.I)
_IMPORTO = re.compile(r"(?<![\w.,+/−-])(?:\d{1,3}(?:\.\d{3})+|\d+)(?:,\d{1,2})?\s*(?:euro\b|€)", re.I)
_VALORE = re.compile(
    r"(?:(?:anzi|invece|no|nella bozza)[, ]+)*"
    r"(?:(?:porta|correggi|cambia|fissa|rettifica) )?"
    r"(?P<campo>(?:l['’ ]|il )?(?:importo|prezzo|costo|totale)|(?:la )?(?:data|consegna|scadenza)) "
    r"(?:a|al|ad|diventa|sarà|è|per il) (?:il )?(?P<valore>.+)", re.I)
_CORTESIA = (
    (r"(?<!non )\b(?:attendo|aspetto) (?:una |la sua )?risposta\b", "Resto in attesa di un suo cortese riscontro"),
    (r"(?<!cordiali )\b(?:distinti saluti|saluti)\b", "Cordiali saluti"),
)
_ESCLUSIONE = re.compile(r"(?:no )?(?:lascia fuori|escludi|togli|rimuovi|ometti|(?:resta|lascia) senza) "
                          r"(?:(?:il|l) )?(?:allegato|pdf)(?: dalla bozza)?")
_RIPRISTINO = re.compile(r"(?:rimetti|reinserisci|ripristina|includi|allega) (?:(?:il|l) )?(?:pdf|allegato)")
_ALLEGATO = re.compile(
    r"(?im)(?:^|(?<=[.!?])[ \t]+)(?:in allegato (?:trova|trovi|le invio)|allego|le allego) "
    r"(?:(?:il|la|un|una) )?(?:pdf|documento|file)(?: aggiornato)?(?:[.!]|$)")
_STATO = {"a che punto siamo", "cosa ti ricordi", "riassumimi il contesto", "dove eravamo rimasti"}


def _lettura(dati, messaggio):
    dati["_consulta"] = True
    return messaggio, {}


def _riepilogo(testo, escluso):
    dati, stile = [], []
    for schema in (_GIORNO, _DATA, _ORA, _IMPORTO):
        valori = schema.findall(testo)
        if len(valori) == 1:
            dati.append(valori[0])
    if re.search(r"\b(?:cortese riscontro|cordiali saluti)\b", testo, re.I):
        stile.append("tono cordiale")
    if escluso:
        stile.append("senza allegato")
    nome = re.match(r"(?i)(?:buongiorno|buonasera|gentile) ([^,\n.!?]{2,45}),", testo)
    t = "Stiamo rivedendo la bozza" + (" per " + nome[1] if nome else "") + "."
    if dati:
        t += "\nNel testo ho mantenuto " + ", ".join(dati) + "."
    if stile:
        t += "\n" + ", ".join(stile).capitalize() + "."
    return t + "\nManca la revisione finale. Nessun invio."


def _sostituisci(testo, campo, valore):
    data = campo.casefold().endswith(("data", "consegna", "scadenza"))
    schema = _DATA if data else _IMPORTO
    if not schema.fullmatch(valore):
        return None
    if data:
        giorno, mese, *anno = valore.lower().split()
        try:
            date(int(anno[0]) if anno else 2000, _MESI.index(mese)+1, int(giorno))
        except ValueError:
            return None
    valori = list(schema.finditer(testo))
    if len(valori) != 1:
        return None
    vecchio = valori[0]
    if data and len(vecchio[0].split()) == 3 and len(valore.split()) == 2:
        return None  # Non perdere l'anno già esplicito.
    return testo[:vecchio.start()] + valore + testo[vecchio.end():]


def gestisci(db, spazio, richiesta, c, dati):
    prima = dati.get("_filo") or {}
    tema = dati.get("dialogo") or {}
    testo = prima.get("bozza")
    if (not testo or tema.get("tipo") != "testo" or not spazio or vi_dialoghi.riservato(richiesta)
            or dati.get("lettura_id") or dati.get("_citazione_assente")):
        return
    escluso = tema.get("senza_allegato") is True
    # Non riportare al centro una revisione vecchia quando si cita una risposta.
    if dati.get("_in_risposta_a") and (c in _STATO or "bozza" in c or c == "rileggimela"
            or _VALORE.fullmatch(lingua_jarvis.senza_saluto(richiesta).strip(" .!"))
            or _ESCLUSIONE.fullmatch(c) or _RIPRISTINO.fullmatch(c) or "cordiale" in c):
        with archivio_locale.connessione(db, vi_dialoghi._SCHEMA) as con:
            if con.execute("SELECT 1 FROM vi_scambi WHERE spazio=? AND precedente=? AND bozza<>''",
                           (spazio, prima["id"])).fetchone():
                return _lettura(dati, "Sta citando una versione superata. Vuole rileggere l’ultima bozza?")
    if c in _STATO:
        dati["_selezione"] = prima["id"]
        return _riepilogo(testo, escluso), {}
    if c in ("rileggi la bozza", "rileggi la bozza attuale", "rileggimela"):
        dati["_selezione"] = prima["id"]
        return vi_dialoghi.pannello(dati, "Bozza", "ecco la bozza. Nessun invio.", testo)
    if _RIPRISTINO.fullmatch(c) and escluso:
        return _lettura(dati, "Avevamo escluso l’allegato. Quale frase vuole aggiungere alla bozza?")
    m = _VALORE.fullmatch(lingua_jarvis.senza_saluto(richiesta).strip(" .!"))
    avviso = "bozza aggiornata."
    if m:
        nuovo = _sostituisci(testo, m["campo"], m["valore"])
        if not nuovo:
            return _lettura(dati, "Quale passaggio esatto devo sostituire nella bozza?")
        avviso = "ho cambiato solo la " + ("data" if _DATA.fullmatch(m["valore"]) else "cifra") + " nella bozza."
    elif _ESCLUSIONE.fullmatch(c):
        if escluso:
            return _lettura(dati, "La bozza resta senza allegato.")
        nuovo, n = _ALLEGATO.subn("", testo)
        nuovo = nuovo.strip()
        if n != 1 or re.search(r"\b(?:allegat\w*|pdf)\b", nuovo, re.I):
            return _lettura(dati, "Quale frase sull’allegato devo togliere dalla bozza?")
        escluso = True
        avviso = "ho tolto il riferimento all’allegato dal testo."
    elif re.fullmatch(r"(?:(?:usa|adotta|metti|passa a) (?:un |il )?tono |(?:rendila|falla) )"
                      r"(?:piu )?cordiale", c):
        if re.search(r"\b(?:cortese riscontro|cordiali saluti)\b", testo, re.I):
            return _lettura(dati, "Il tono della bozza è già cordiale.")
        nuovo = testo
        for schema, sostituto in _CORTESIA:
            nuovo, n = re.subn(schema, sostituto, nuovo, count=1, flags=re.I)
            if n:
                break
        if nuovo == testo:
            return _lettura(dati, "Quale frase della bozza vuole rendere più cordiale?")
    else:
        return
    if not nuovo or len(nuovo) > 16000 or vi_dialoghi.riservato(nuovo):
        return _lettura(dati, "Non posso archiviare questa versione della bozza.")
    dati.update(_bozza=nuovo, _revisione=True, _tema_lavoro={"tipo": "testo"})
    if escluso:
        dati["_tema_lavoro"]["senza_allegato"] = True
    risposta, extra = vi_dialoghi.pannello(dati, "Bozza", avviso+" Nessun invio.", nuovo)
    extra.update(dialogo=tema, direzione_id="bozza-" + secrets.token_urlsafe(24))
    return risposta, extra
