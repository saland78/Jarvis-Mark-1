"""Sezioni canoniche del vault, lette per riga. Nessun testo locale nel prompt esterno."""

import re
from pathlib import Path

import fonti_vault as f


def righe(root, p):
    p = Path(p)
    try:
        for i, s in f._righe(root, p):
            if i <= 80 and re.match(r"(?i)^(status|stato):.*(?:superseded|sostituit)", s):
                return
            if len(s) < 800 and not f.PERICOLO.search(s):
                yield i, s
    except FileNotFoundError:
        return


def righe_tabella(root, p, tipo):
    risultati = []
    sezione = ""
    for i, s in righe(root, p):
        if s.startswith("#"):
            sezione = f.norm(s)
        campi = [c.strip().replace("**", "") for c in s.strip("|").split("|")]
        if tipo == "servizi":
            if m := re.match(r"^\|\s*\[\[prodotto-([^\]|]+)", s):
                risultati.append((i, m[1].replace("-", " ")))
        elif tipo == "processo" and len(campi) > 2 and campi[0].isdigit():
            risultati.append((i, campi[1]))
        elif tipo == "social":
            if s.startswith(("cadenza:", "produzione:")):
                risultati.append((i, s))
            if (
                s.startswith("|")
                and len(campi) > 1
                and re.match(
                    r"^(?:lunedi|martedi|mercoledi|giovedi|venerdi|sabato|domenica|una volta a settimana)\b",
                    f.norm(campi[0]),
                )
                and "settiman" in sezione
            ):
                risultati.append((i, " · ".join(campi[:3]).strip(" ·")))
    if risultati:
        return f.Riga(str(p), risultati[0][0], "; ".join(v for _, v in risultati[:16]) + ".")


def _righe_profilo_servizi(root, p):
    sezione = []
    attiva = False
    for i, s in righe(root, p):
        if s.startswith("#"):
            if attiva:
                break
            attiva = f.norm(s).strip() in {"offerta", "l offerta", "mia offerta", "la mia offerta"}
            continue
        if attiva and s.strip():
            sezione.append((i, s))
    prodotti = [
        (i, m[1].replace("-", " "))
        for i, s in sezione
        if (m := re.match(r"^\|\s*\[\[prodotto-([^\]|]+)", s))
    ]
    if prodotti:
        return f.Riga(str(p), prodotti[0][0], "; ".join(v for _, v in prodotti[:16]) + ".")
    for i, s in sezione:
        if not s.startswith("|"):
            return f.Riga(str(p), i, s)


def consulta(root, s):
    if (
        re.search(r"\b(?:quali|che|elenca|mostrami|dimmi|descrivi|cosa)\b", s)
        and re.search(r"\b(?:servizi|prodotti|offro)\b", s)
        and not re.search(r"\b(?:prezz\w*|cliente|contratto|attiva\w*|costa\w*)\b", s)
    ):
        if any(f.corrisponde(s, p) for p in f.clienti(root)):
            return
        tipo = "servizi"
        percorsi = [
            p
            for p, d in f._figli(root, Path("data"))
            if not d and p.suffix == ".md" and "listino" in p.stem
        ]
    elif re.search(r"\b(?:processo di lavoro|fasi (?:di lavoro|del progetto))\b", s):
        tipo = "processo"
        percorsi = [Path("docs/processo-di-lavoro.md")]
    elif re.search(r"\b(?:social|instagram|facebook)\b", s) and re.search(
        r"\b(?:procedura|routine|piano editoriale|cadenza|frequenza|giorni|quando pubblico)\b", s
    ):
        tipo = "social"
        clienti = [p for p in f.clienti(root) if f.corrisponde(s, p)]
        if len(clienti) > 1:
            return []
        if clienti:
            percorsi = [
                p
                for p in f._percorsi(root, clienti[0])
                if "social" in str(p) and re.search("routine|piano-editoriale", p.stem)
            ]
        elif re.search(r"\b(?:cliente|per il|per la|social di)\b", s) and not re.search(
            r"\b(?:andreadesign|andrea)\b", s
        ):
            return []
        else:
            percorsi = [Path("projects/interni/progetto-piano-editoriale-social.md")]
    else:
        return
    risultati = [r for p in percorsi if (r := righe_tabella(root, p, tipo))]
    if tipo == "servizi" and not risultati:
        candidati = sorted(
            f._percorsi(root, Path("Self")),
            key=lambda p: (p.name != "self-identita-andrea-salardi.md", p.as_posix()),
        )
        for p in candidati:
            if "superat" in p.stem.casefold():
                continue
            if r := _righe_profilo_servizi(root, p):
                risultati.append(r)
    return risultati


def stile(root, comando, preventivo=False):
    fonti = []
    tu = False
    for p, pattern in (
        ("CLAUDE.md", "prima persona singolare|lei di default"),
        ("docs/regole-di-scrittura.md", "email ai clienti|prezzi nel corpo|registro|prima persona"),
    ):
        for i, s in righe(root, p):
            if re.search(pattern, s, re.I):
                fonti.append(f"{p} · riga {i}")
                break
    if preventivo:
        for p in ("docs/struttura-preventivo.md", "docs/formato-preventivo-ufficiale.md"):
            for i, s in righe(root, p):
                if re.search(r"(?i)sezioni|ogni preventivo|validità", s):
                    fonti.append(f"{p} · riga {i}")
                    break
    nomi = [p for p in f.clienti(root) if f.corrisponde(f.norm(comando), p)]
    if len(nomi) == 1:
        registri = set()
        for p in f._percorsi(root, nomi[0]):
            if "00-anagrafica" not in p.parts and "prospect" not in p.parts:
                continue
            for i, s in righe(root, p):
                m = re.fullmatch(r"(?:registro|tono|trattamento|dare del) (tu|lei)", f.norm(s))
                if m:
                    registri.add(m[1])
                    fonti.append(f"{p} · riga {i}")
        tu = registri == {"tu"}
    return tu, fonti


def completa_preventivo(env, dati, risultato):
    """Applica solo condizioni esplicite delle note ufficiali, senza inferire importi."""
    corpo = dati.get("_bozza") or ""
    if not corpo.startswith("Preventivo per ") or env.get("JARVIS_BANCA_PRIORITARIA") != "1":
        return risultato
    risposta, extra = risultato

    def leggi():
        root = f.radice(env)
        _, fonti = stile(root, corpo.splitlines()[0], preventivo=True)
        giorni = set()
        for p in ("docs/struttura-preventivo.md", "docs/formato-preventivo-ufficiale.md"):
            for i, s in righe(root, p):
                m = re.match(r"^validita (?:del preventivo )?(?:di )?(\d{1,3}) giorni\b", f.norm(s))
                if m:
                    giorni.add(int(m[1]))
                    fonti.append(f"{p} · riga {i}")
        return giorni, list(dict.fromkeys(fonti))

    try:
        giorni, fonti = f.tenta(leggi)
    except (OSError, ValueError, TypeError) as err:
        return risposta + " Regole del preventivo non verificate. " + f.errore(err), extra
    if fonti:
        extra["fonti_preventivo"] = fonti
    if giorni and "\nValidità ·" not in corpo:
        validita = (
            str(next(iter(giorni))) + " giorni"
            if len(giorni) == 1
            else "da confermare, indicazioni discordanti"
        )
        testo = corpo.replace("\n\nAndrea Salardi", "\nValidità · " + validita + "\n\nAndrea Salardi", 1)
        dati["_bozza"] = testo
        if extra.get("dati_pannello", {}).get("testo") == corpo:
            extra["dati_pannello"]["testo"] = testo
        risposta = risposta.replace(corpo, testo)
    return risposta, extra
