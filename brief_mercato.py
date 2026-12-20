"""Raccolta locale. Soltanto il filo SQLite può continuare una richiesta."""
import re
import fonti_vault as f

DOMANDE = {
    "settore": "quale settore o nicchia devo analizzare?",
    "obiettivo": "qual è l’obiettivo dell’analisi?",
    "area": "quale area geografica interessa? Può anche dire «senza limiti geografici».",
    "clientela": "a quale clientela si rivolge?",
    "decisione": "quale decisione commerciale deve prendere?",
}

# Un verbo di richiesta o una frase interrotta non identifica un prodotto.
def incompleto(testo, campo='settore'):
    s = f.norm(testo)
    if campo=="area" and s=="non pertinente":
        return False
    return (len(s) < 2 or not re.search(r"[a-z]", s)
            or (campo=="settore" and re.match(r"^(?:volevo|vorrei|voglio|capire|sapere|vedere|valutare|misurare|stimare)\b", s))
            or re.search(r"^(?:potresti|puoi|fammi|mi puoi|farmi|fare|fai|"
                         r"se|non|quell[oa]|il primo|"
                         r"per favore|favore|grazie|procedi|confermo|vai avanti|ok(?:ay)?|"
                         r"si|va bene|certo|annulla|basta|aspetta|eh+|ehm+|mh+|boh)\b", s)
            or re.search(r"\b(?:di|dei|il|per|a|del|con|su|in|se|e|che|una?|settore|"
                         r"nicchia|quanto|come|quello|riguarda|relativo|tipo)$", s))


def iniziali(q):
    """Distinguere una specifica di area o scopo da un settore."""
    m = re.search(r"\banalisi (?:di |del |sul )?mercato\b(.*)", f.norm(q))
    if not m:
        return {}
    coda = m[1].strip()
    # Il router riceve parole normalizzate. Recuperare punteggiatura e
    # maiuscole dalla richiesta originale quando si apre il dialogo.
    if re.search(r"\b(?:obiettivo|decisione|clientela|area)\s+", coda):
        originale = re.split(r"(?i)\banalisi (?:di |del |sul )?mercato\b",q,maxsplit=1)[-1]
        testo = re.sub(r"(?i)^\s*(?:(?:per|su|sul|sui|sulla|della|dei|il)\s+)?", "",originale)
        testo = re.sub(r"(?i)\s+(?=(?:obiettivo|decisione|clientela|area)\s+)", ";", testo)
        return estrai(re.sub(r"[,;]+", ";", testo).strip("; "), "settore")
    if coda.startswith(("in ", "a ")):
        return {"area": coda.split(" ", 1)[1]}
    if coda.startswith(("per capire ", "per valutare ", "per stimare ", "per misurare ")):
        return {"obiettivo": coda[4:]}
    return {}


def attivo(dati):
    t = dati.get("dialogo") or {}
    return (t.get("tipo") == "analisi_mercato" and t.get("attesa") in DOMANDE
            and not any(dati.get(k) for k in ("anteprima","_solo_bozza","_solo_anteprima",
                                              "promozione_id","proposta_progetto_id")))


def raccogli(root, dati, q, cerca_web, annuncia, *, nuovo=False):
    import analisi_mercato
    from jarvis_vi import turni
    t = {} if nuovo else dati["dialogo"]
    campi = dict(t.get("campi", {}))
    attesa = t.get("attesa","settore")
    avviso = ""
    if nuovo:
        valori = iniziali(q)
        if valori and not any(incompleto(v,k) or turni.non_valore(f.norm(v)) or len(v)>120 for k,v in valori.items()) and f.tenta(lambda: f.pubblico(root,q)):
            campi.update(valori)
    else:
        s = f.norm(q)
        if s in ("annulla", "lascia perdere", "annulla analisi", "annulla l analisi"):
            dati["_seguito_lavoro"] = True
            return "Signore, ho interrotto la raccolta per questa analisi.", {}
        if turni.non_valore(s) and s not in turni.AIUTO | turni.AZZERA:
            dati["_chiarimento"] = True
            return "Signore, " + DOMANDE[attesa], {}
        if richiesta_distinta(q):
            return
        dati["_seguito_lavoro"] = True
        valori = estrai(q, attesa)
        if (not valori or any(incompleto(v,k) or turni.non_valore(f.norm(v)) or len(v)>120 for k,v in valori.items())):
            dati["_chiarimento"] = True
        elif not all(f.tenta(lambda: f.pubblico(root, v)) for v in [q, *valori.values()]):
            avviso = "Indichi solo dati pubblici. "
            dati["_chiarimento"] = True
        else:
            campi.update(valori)
    # Controllo anche i campi recuperati dal database e quelli inseriti insieme.
    for k in ("settore","clientela","area"):
        v=campi.get(k)
        if not v:
            continue
        if k=="area" and not area_ammessa(v):
            campi.pop(k)
            avviso="Non riconosco la zona. Per una città fuori elenco dica «località pubblica» e il nome. "
        elif k!="area" and richiesta_distinta(v):
            campi.pop(k)
    for k, domanda in DOMANDE.items():
        if not campi.get(k):
            dati["_tema_lavoro"] = dict(tipo="analisi_mercato", attesa=k, campi=campi)
            return "Signore, " + avviso + domanda, {}

    # Rivalidare anche dopo una ripresa. Decisione e obiettivo rimangono locali.
    tema = campi["settore"] + " per " + campi["clientela"]
    if f.norm(campi["area"]) not in _SENZA_AREA:
        tema += " in " + re.sub(r"(?i)^localit[àa] pubblica ", "", campi["area"])
    if not f.tenta(lambda: f.pubblico(root, tema)):
        return "Signore, il tema contiene riferimenti potenzialmente privati. Non ho avviato ricerche.", {}
    avvisa = dati.get("_avviso_mercato")
    if dati.get("canale") == "whatsapp" and callable(avvisa):
        annuncia = lambda testo, pannello: avvisa(testo)
    return analisi_mercato.esegui(root, tema, tema, cerca_web, annuncia, brief=campi)


def estrai(q, attesa):
    """Etichette esplicite oppure risposta breve alla domanda aperta."""
    q = re.sub(r"(?i)^(?:ehm+|mh+|eh+)[, ]+", "", q)
    valori = {}
    for parte in re.split(r"[,;]", q.strip(" .!")):
        m = re.fullmatch(r"(?i)(settore|obiettivo|area|clientela|decisione)\s+(?:è |di )?(.+)", parte.strip())
        k, v = (m[1].lower(), m[2]) if m else (attesa, parte.strip())
        if k in valori:
            return {}
        if k != "area":
            geo = re.fullmatch(r"(.+?) (?:in|a) ([A-ZÀ-Ù][\w-]+|italia|europa|francia|germania)", v)
            if geo:
                valori["area"] = geo[2]
                v = geo[1]
        if k == "settore":
            v = re.sub(r"(?i)^(?:nel |il )?(?:settore (?:dei |di )?)", "", v)
            if " per " in v:
                v, valori["clientela"] = v.split(" per ", 1)
        if k == "area":
            v = re.sub(r"(?i)^(?:in|a) ", "", v)
        valori[k] = v
    return valori

# Il testo di un comando non è un valore del questionario, anche senza
# punteggiatura dalla voce. Gli assensi restano nella domanda di chiarimento.
def richiesta_distinta(testo):
    import lingua_jarvis
    import router_intenti
    q=lingua_jarvis.senza_saluto(testo)
    s=f.norm(lingua_jarvis.interpreta(q))
    from jarvis_vi import turni
    if s in turni.AZZERA or s in turni.AIUTO:
        return True
    if "?" in q or lingua_jarvis.cortesia(q):
        return True
    intento=router_intenti.classifica(s)
    if intento and intento.nome not in ("conferma_generica","chiarimento","analisi_mercato"):
        return True
    return bool(re.match(
        r"^(?:(?:allora|adesso|ora|per favore|mi) )*(?:"
        r"(?:dim|ricorda|leggi|scrivi|segnala|mostra|cerca|apri|trova|prepara|"
        r"controlla|invia|manda|salva|crea|spiega|metti|imposta|accendi|spegni|"
        r"chiama|aggiungi|annulla|cancella|avvia|ferma|fam|fa|dam)(?:mi|ci|lo|la|li|le|melo|mela)?|"
        r"chi|come|quanto|quale|quando|dove|che|cosa|meteo|riprendi|puoi|potresti|"
        r"preventivo|appuntamento|analisi di mercato)\b",s))

_SENZA_AREA={"globale","mondiale","senza limiti geografici","non pertinente","tutto il mondo"}
_AREE=set(("italia europa francia germania spagna portogallo svizzera austria belgio irlanda "
           "inghilterra olanda polonia grecia canada usa australia giappone cina sicilia sardegna "
           "piemonte lombardia veneto liguria toscana lazio marche umbria puglia campania calabria "
           "molise abruzzo basilicata trentino emilia romagna modena bologna parma milano roma "
           "napoli firenze torino venezia genova ferrara rimini ravenna verona carpi sassuolo").split())
_AREE.update({"emilia romagna","reggio emilia","reggio nell emilia","stati uniti","regno unito",
              "unione europea","nord italia","centro italia","sud italia","paesi bassi",
              "valle d aosta","friuli venezia giulia","trentino alto adige","provincia di modena"})

def area_ammessa(area):
    """Fuori dall'indice locale, chiedere un'indicazione esplicita, senza geocodifica."""
    s=f.norm(area)
    if s in _SENZA_AREA or s in _AREE:
        return True
    nome=s.removeprefix("localita pubblica ")
    return nome!=s and not richiesta_distinta(nome) and bool(re.fullmatch(
        r"[a-z]{2,30}(?: [a-z]{1,30}){0,3}",nome))
