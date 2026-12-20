"""Ricerca pubblica limitata al settore e al territorio. Nessun invio."""
from datetime import datetime
import saluto_jarvis
import re
import sqlite3

import archivio_note
import fonti_strategia as fonti
import posta_mac
import ricerca_pubblica

_INTENTO = re.compile(r"^(?:puoi |mi puoi |vorrei )?(?:trovami|trova|cercami|cerca|trovare|cercare|individua) "
                      r"(?:(?:dei|altri|nuovi|potenziali|possibili|alcuni|per me|\d+|uno|due|tre|quattro|cinque|dieci) )*"
                      r"(?:clienti|prospect|lead)\b")
_SETTORI = {"ristoranti":"ristorante","ristorante":"ristorante","hotel":"hotel","alberghi":"hotel",
            "palestre":"palestra","dentisti":"studio dentistico","pasticcerie":"pasticceria",
            "centri estetici":"centro estetico","agenzie immobiliari":"agenzia immobiliare",
            "studi professionali":"studio professionale","aziende":"azienda","officine":"officina"}


def storico():
    _, indice = posta_mac._archivi()
    with posta_mac._apri(indice) as db:
        return {r[0].lower().rsplit("@",1)[-1] for r in db.execute(
            """SELECT DISTINCT a.address FROM recipients r JOIN messages m ON m.ROWID=r.message
               JOIN addresses a ON a.ROWID=r.address JOIN mailboxes b ON b.ROWID=m.mailbox
               WHERE lower(b.url) LIKE '%sent%' OR lower(b.url) LIKE '%inviata%'""") if r[0] and "@" in r[0]}


def fonti_preventive(env, reale):
    """Verifica le esclusioni prima di avviare qualsiasi ricerca pubblica."""
    import crm
    try:
        inviati = None
        if reale:
            inviati = crm.esclusioni(env) if env.get("JARVIS_CRM_GMAIL") else storico()
            if inviati is None:
                raise OSError("Posta non verificabile")
        note = None
        if env.get("JARVIS_VAULT_LETTURA") or env.get("JARVIS_OBSIDIAN_VAULT"):
            note = archivio_note.note(env)
        return inviati, note
    except crm.ERRORI as e:
        raise OSError("Impossibile verificare lo storico locale") from e


def cerca(comando, env, annuncia, reale):
    m = _INTENTO.match(comando)
    if not m:
        return None
    resto = comando[m.end():].strip()
    numeri = {"uno":1, "due":2, "tre":3, "quattro":4, "cinque":5, "dieci":10}
    limite = next((int(t) if t.isdigit() else numeri[t] for t in m[0].split()
                   if t in numeri or (t.isdigit() and len(t) < 4)), 5)
    settore = next((v for k,v in _SETTORI.items() if re.search(r"\b"+k+r"\b",resto)), None)
    if not settore and any(p in resto for p in ("siti web","gestionali","seo")):
        settore = "azienda"
    zona = re.search(r"\b(?:a|ad|in provincia di|nella provincia di|zona) ([a-zà-ù ]{2,48}?)(?: per | nel settore | tra |$)", resto)
    if not settore or not zona or not ricerca_pubblica.consentita(resto) or re.search(r"\b(?:non|senza|poi|anche)\b",resto):
        return "Non ho cercato né contattato nessuno. Indichi settore e città, per esempio ristoranti a Modena.", {}
    luogo = zona[1].strip()
    if len(luogo.split()) > 4 or re.search(r"\b(?:di|il|che|cliente|mio|con|cerca|leggi|invia)\b", luogo):
        return "Mi indichi soltanto la città e il settore.", {}
    annuncia("Controllo i siti pubblici e i contatti precedenti.", "ricerca")
    try:
        inviati, note = fonti_preventive(env, reale)
    except (OSError, sqlite3.Error, ValueError):
        return "Signore, controllo dello storico incompleto. Ricerca sospesa.", {}
    siti, _ = fonti.cerca(settore, luogo)
    righe, visti, esclusi = [], set(), 0
    for s in siti:
        if len(righe) >= limite:
            break
        dominio = fonti._dominio(s["fonte"])
        if not dominio or dominio in visti:
            continue
        visti.add(dominio)
        if (any(d == dominio or d.endswith("."+dominio) or dominio.endswith("."+d) for d in (inviati or ()))
                or any(dominio in nota[2] for nota in (note or {}).values())):
            esclusi += 1
            continue
        evidenza = " ".join(s["evidenza"].split())
        if not evidenza or not re.search(r"\b"+re.escape(luogo)+r"\b", (s["nome"]+" "+evidenza).casefold()):
            continue
        if settore != "azienda" and settore[:5] not in (s["nome"]+" "+evidenza).casefold():
            continue
        segnale = re.search(r"\b(prenot\w+|preventiv\w+|ordini|appuntamenti|richieste|consegne|contatti)\b",evidenza,re.I)
        domanda = ("Come gestite oggi le richieste di prenotazione che arrivano dal sito?"
                   if segnale and segnale[1].lower().startswith("prenot") else
                   "Come seguite le richieste che arrivano dal sito fino al primo contatto?")
        bozza = (saluto_jarvis.formula()+", sono Andrea Salardi di AndreaDesign. " + domanda +
                 " Potrei mostrarvi come organizzarle in un unico gestionale.\nAndrea Salardi · andreadesign.it")
        righe.append(f"{s['nome']}\n{s['fonte']}\nEstratto · {evidenza}\nBozza da personalizzare · {bozza}")
    stato = ["Consultazione del " + datetime.now().strftime("%d/%m/%Y %H:%M"),
             "Controllo per dominio · " + ("posta inviata locale" if inviati else "posta non verificata") +
             (" · note locali" if note else " · note non verificate"),
             f"Esclusi {esclusi} domini già presenti. Storico incompleto, verificare Gmail e le anagrafiche prima di scrivere."]
    risposta = (f"Ho trovato {len(righe)} possibili contatti da verificare. Nessun invio." if righe else
                "Non ho trovato aziende con riscontri sufficienti. Nessun invio.")
    return risposta, {"pannello":"lettura", "dati_pannello":{"titolo":"Ricerca commerciale · "+luogo.title(),
                      "testo":"\n".join(stato)+"\n\n"+"\n\n".join(righe), "candidati":len(righe)}}
