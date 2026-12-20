"""Resa locale per la voce. Nessuna modifica al documento o alla sua firma."""
import re

_GIORNI = r"luned|marted|mercoled|gioved|venerd"
_MESI = r"gennaio|febbraio|marzo|aprile|maggio|giugno|luglio|agosto|settembre|ottobre|novembre|dicembre"


def righe(t):
    # Nelle scansioni distinguere righe di tabella, titoli e ritorni a capo.
    t = re.sub(r"(?<=\d)(?=(?:alle\b|(?:"+_MESI+r")\b))", " ", t, flags=re.I)
    t = re.sub(r"(?<=\d:\d\d) +(?=dalle\b)", ", ", t, flags=re.I)
    out = []
    for r in t.splitlines():
        r = r.strip()
        if not r:
            continue
        if out and out[-1][-1].isalnum() and (r[0].isupper() or r[0].isdigit()):
            prev = out[-1]
            if not re.search(r"\b(?:a|di|da|e|o|il|per|con|che|la|in|un|una|del|al|alle|dalle)$", prev, re.I):
                breve = len(prev) < 56
                if re.search(r"\b(?:"+_MESI+r")$", prev, re.I) or prev.isdigit():
                    out[-1] += ","
                elif breve or prev.isupper() or re.match(r"(?:"+_GIORNI+r")[iì]\b", r, re.I):
                    out[-1] += "."
        out.append(r)
    return " ".join(out)


def pronuncia(t):
    # Solo dopo il controllo della lingua. Evitare accenti arbitrari sui nomi.
    t = re.sub(r"\b("+_GIORNI+r")i\b", lambda m: m[1]+("Ì" if m[0].isupper() else "ì"), t, flags=re.I)
    t = re.sub(r"\b(perch|poich|affinch|finch|anzich|purch)e['’]?(?!\w)",
               lambda m: m[1]+("É" if m[1].isupper() else "é"), t, flags=re.I)
    for sigla, voce in (("SMTP","esse emme ti pi"), ("HTML","acca ti emme elle"),
                         ("PDF","pi di effe"), ("IVA","ìva"), ("Gmail","gi mèil"),
                         ("WhatsApp","uòts app"), ("WHATAPP","uòts app")):
        t = re.sub(r"\b"+sigla+r"\b", voce, t)
    # Giorni consecutivi di un calendario e intervalli orari con il separatore perso.
    giorno = r"(?:0?[1-9]|[12]\d|3[01])"
    t = re.sub(r"(?<![\d.,])("+giorno+r"),\s*("+giorno+r")[ ,]+("+giorno+r") (?=(?:"+_MESI+r")\b)",
               r"\1, \2 e \3 ", t, flags=re.I)
    orario = r"(?:[01]?\d|2[0-3]):[0-5]\d"
    t = re.sub(r"\b(?:da|dalle) ("+orario+r") (?:a |alle )?("+orario+r")\b",
               lambda m: "dalle "+m[1]+" alle "+m[2]
               if all(int(v.split(':')[0])!=1 for v in m.groups()) else m[0], t, flags=re.I)
    # I numeri di cellulare non sono quantità.
    cifre = "zero uno due tre quattro cinque sei sette otto nove".split()
    t = re.sub(r"(?<![\w.,])3\d{9}(?!\w)", lambda m: ", ".join(
        " ".join(cifre[int(d)] for d in m[0][i:j]) for i,j in ((0,3),(3,6),(6,10))), t)
    return re.sub(r"(?<![:\w])([01]?\d|2[0-3]):30(?![:\w])", lambda m: ("una" if int(m[1]) == 1 else str(int(m[1])))+" e mezza", t)
