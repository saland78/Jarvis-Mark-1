"""Letture richieste nella chat personale. Il catalogo locale contiene riferimenti, mai corpi."""
import hashlib
import json
import os
import re
import stat
import time
import unicodedata
from pathlib import Path

import indice_documenti
import lettura_documenti
import voce_locale
import voce_scelta
from . import bollettino, lettura_posta_wa as mail, regole, sintesi
from .voce_sicura import sanitizza

CATALOGO = Path(__file__).resolve().parents[1] / ".venv" / "letture-personali.json"
_LEGGI = re.compile(
    r"\b(?:(?:ri)?leggi(?:mi|mela|melo|la|lo)?|(?:ri)?legger(?:e|mi|mela|melo|la|lo)|"
    r"ascolta(?:re|rla|rlo)|sentir(?:e|la|lo)|lettura|"
    r"dimmi(?= (?:tutt[oaie]|esattamente)\b))\b"
)
_TUTTO = re.compile(
    r"\b(?:integral\w*|tutt[oaie]|per interr?o|dall inizio(?: (?:alla fine|fino in fondo))?|"
    r"dal principio alla fine|parola per parola|complet[oaie]|dalla prima all ultima riga|"
    r"fino in fondo|riga per riga|per filo e per segno)\b"
)
_VOCE = re.compile(r"\b(?:a voce|ad alta voce|in un vocale|vocale|vocalmente|audio|ascoltare|sentire)\b")
_NEGATO = re.compile(r"\b(?:non|senza|evita|evitare|smetti|mai|interrompi|basta|fermati|evitiamo|aspetta|invia|manda|inviare|mandare|inoltra|rispondi|allega|annulla|cancella|scrivi|stop|ferma|escludi|tranne|solo)\b")
_SENZA_SINTESI = re.compile(
    r"\b(?:senza (?:fare )?(?:un |una )?(?:riassunto|sintesi|tagli)|"
    r"senza (?:riassumerl[ao]|riassumere|saltare niente|saltare nulla)|"
    r"non (?:mi serve|voglio) (?:un |una )?(?:riassunto|sintesi))\b"
)
_FINE = re.compile(
    r"(?:(?:e |ma )?(?:come (?:finisc[ea]|finiva|finito|si conclude|termina)|"
    r"qual (?:e|era) (?:l ultima frase|il finale)|"
    r"(?:ripeti(?:mi)?|ridimmi|mi ridici|rileggi(?:mi)?|mi rileggi) l ultima frase))"
    r"(?: (?:del|della|di|dell|nel|nella|nell|la|il|l) "
    r"(?:capitolo|documento|mail|email|newsletter|pdf|foto|immagine|scansione))?"
)
_RIPETI = re.compile(
    r"(?:(?:e |ok )?(?:ricomincia|riparti|riprendi) (?:pure )?(?:da capo|dall inizio)|"
    r"(?:e |ok )?(?:ri)?leggi(?:mela|melo|la|lo)(?: (?:ancora|di nuovo|da capo|dall inizio))?)"
)
_RIFERIMENTO = re.compile(r"\b(?:quell[ao](?! che\b)|l[ao] stess[ao]|di prima|precedente|appena lett[ao])\b")
_TIPI = re.compile(
    r"\b(?:(?P<mail>e ?mail|mail|newsletter)|"
    r"(?P<documento>file|capitolo|documento|articolo|pdf|foto|immagine|scansione))\b"
)
_PREAMBOLO = re.compile(
    r"^(?:(?:che (?:parla|riguarda|contiene|dice)|che hai appena letto|sull?|sulle?|di|dei|degli|del|dell|"
    r"della|delle|dal|dalla|chiamat[ao]|intitolat[ao]|con oggetto|con scritto|a proposito di) )+"
)
_CORTESIA = re.compile(r"\b(?:per favore|per piacere|se puoi|quando puoi|grazie)$")


# La lettura privata distingue dati di lavoro, codici documento e contatti
# da valori che permettono l'accesso a un account o servizio.
_SEGRETI = re.compile(
    r"(?im)-----BEGIN [^\n]{0,40}PRIVATE KEY-----[\s\S]*?(?:-----END [^\n]{0,40}PRIVATE KEY-----|\Z)"
    r"|\b(?:sk-[\w-]{15,}|AIza[\w-]{25,}|gh[pousr]_[\w-]{10,}|xox[baprs]-[\w-]{10,})"
    r"|\bBearer[ \t]+[\w.+/~=-]{10,}"
    r"|\b(?:password|passphrase|api[ _-]?key|token di accesso|codice di sicurezza|codice di verifica|"
    r"codice temporaneo|codice monouso|otp|pin)[ \t]*(?:(?:è|is)[ \t]*)?[:=]?[ \t\n]*"
    r"(?:[0-9](?:[ \t-]?[0-9]){3,15}(?![A-Z0-9])|[A-Z0-9][A-Z0-9._+/=-]{2,})"
)
_FONTI_ITALIANE = re.compile(
    r"\b(?:il|lo|la|le|gli|dei|delle|del|della|dell|nel|nella|dalla|con|per|che|una|"
    r"sono|questa|questo|anche|oppure|come|dopo|prima)\b",re.I
)

class LetturaNonDisponibile(ValueError):
    """Motivo breve che può essere comunicato senza divulgare il contenuto."""



def firma(testo):
    return hashlib.sha256(testo.encode()).hexdigest()


def catalogo(profilo):
    try:
        fd = os.open(CATALOGO, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as f:
            s = os.fstat(fd)
            if (not stat.S_ISREG(s.st_mode) or s.st_nlink != 1 or s.st_uid != os.getuid()
                    or s.st_mode & 0o077 or s.st_size > 65536):
                return []
            config = json.load(f)
        if config["profilo"] != profilo or config["scadenza"] <= time.time():
            return []
        return config["fonti"]
    except (OSError, ValueError, TypeError, KeyError):
        return []



def categoria(fonte):
    if fonte["tipo"] == "mail":
        return "mail"
    estensione = Path(fonte["candidato"]["nome"]).suffix.casefold()
    if estensione == ".pdf":
        return "pdf"
    if estensione in indice_documenti._IMMAGINI:
        return "foto"
    return "documento"

def richiesta(env, frase, memoria, vocale, citazione=None):
    """Restituisce una fonte, una domanda di chiarimento o nessun intento di lettura."""
    from . import ricerca_letture
    titolo = re.search(r'["«“]([^"»”]+)["»”]', frase)
    c = mail.norm(frase[:titolo.start()]+" "+frase[titolo.end():] if titolo else frase)
    c = re.sub(r"\bp d f\b","pdf",c)
    c = _CORTESIA.sub("", c).strip()
    senza_sintesi = bool(_SENZA_SINTESI.search(c))
    c = " ".join(_SENZA_SINTESI.sub(" ", c).split())
    if _NEGATO.search(c):
        return None

    fine = bool(_FINE.fullmatch(c))
    ripeti = bool(_RIPETI.fullmatch(c))
    lettura = _LEGGI.search(c)
    completa = bool(_TUTTO.search(c)) or senza_sintesi
    attiva = memoria.get("lettura_attiva", {})
    recenti = memoria.get("letture_recenti", {})
    menzioni = list(_TIPI.finditer(c))
    tipo = menzioni[0].lastgroup if menzioni else None
    nome_tipo = menzioni[0][0] if menzioni else ""
    specifica = {"pdf":"pdf","scansione":"pdf","foto":"foto","immagine":"foto"}.get(nome_tipo)
    dettagli = c[menzioni[0].end():].strip() if menzioni else ""
    riferimento = (
        not titolo and bool(_RIFERIMENTO.search(c))
        and (not dettagli or bool(_RIFERIMENTO.fullmatch(dettagli)))
    )
    if fine or ripeti or (lettura and completa and riferimento):
        candidati = [attiva, recenti.get(specifica or tipo, {})]
        if citazione:
            candidati.extend(recenti.values())
        for stato in candidati:
            fonte = stato.get("fonte")
            if (fonte and time.time() - stato["ora"] <= 900
                    and (not tipo or fonte["tipo"] == tipo)
                    and (not specifica or categoria(fonte) == specifica)
                    and (not citazione or citazione in stato["uscite"])):
                return fonte, fine
        return "Quale fonte vuoi che riprenda?"

    scelta = memoria.get("scelta_lettura", {})
    risposta = re.fullmatch(r"(?:la |il |numero |opzione )?(prima|seconda|terza|quarta|quinta|[1-5])", c)
    if risposta and scelta.get("fonti") and not citazione and time.time() - scelta["ora"] <= 300:
        valori = dict(zip(("prima", "seconda", "terza", "quarta", "quinta"),range(5)))
        n = risposta[1]
        i = int(n)-1 if n.isdigit() else valori[n]
        if i >= len(scelta["fonti"]):
            return "Quale delle letture elencate vuoi ascoltare?"
        return scelta["fonti"][i], False

    if not lettura or not completa:
        return None
    memoria.pop("scelta_lettura", None)
    if not tipo:
        if attiva.get("fonte") and time.time()-attiva["ora"] <= 900 and re.search(r"leggimel[ao]|rileggil[ao]",c):
            if not citazione or citazione in attiva["uscite"]:
                return attiva["fonte"], False
        return "Quale mail o documento vuoi ascoltare per intero?"
    if any(re.fullmatch(r".*\be (?:poi )?(?:la |il |l )?", c[menzioni[0].end():m.start()])
           for m in menzioni[1:]):
        return "Quale fonte vuoi ascoltare prima?"
    if regole.piano().riservata:
        return "La lettura a voce è riservata. Puoi consultare l’originale sul Mac."

    if titolo:
        query = titolo[1]
    else:
        prima = c[lettura.end():menzioni[0].start()] if lettura.end() <= menzioni[0].start() else ""
        query = c[menzioni[0].end():]
        query = " ".join(_VOCE.sub(" ",_TUTTO.sub(" ",query)).split())
        if not query and re.search(r"ultima|piu recente",prima):
            query = "ultima"
        query = _PREAMBOLO.sub("", query)
        if tipo == "documento":
            query = re.sub(r"\b(?:delle|degli|dei)\b", " ", query)
            query = " ".join(query.split())
    if not query or len(query)>180:
        return "Dimmi il titolo oppure qualche parola per trovare la fonte."
    fonti = ricerca_letture.cerca(env,tipo,query)
    if specifica:
        fonti = [fonte for fonte in fonti if categoria(fonte) == specifica]
    if not fonti:
        return "Non trovo una corrispondenza. Prova con il titolo o con altre parole."
    if len(fonti)>5:
        return "Ho trovato più di cinque risultati. Dimmi qualche parola del titolo per restringere la ricerca."
    if len(fonti)>1:
        memoria["scelta_lettura"] = {"fonti":fonti,"ora":time.time()}
        return "Quale vuoi ascoltare?\n"+"\n".join(
            f"{i}. {ricerca_letture.etichetta(f)}" for i,f in enumerate(fonti,1))
    return fonti[0], False


def originale(env, fonte):
    if fonte["tipo"] == "mail":
        m = bollettino.Mail(fonte["id"], fonte["mittente"], fonte["oggetto"], "", fonte["ora"], 3)
        testo, tipo = mail.fonte(m, completa=True)
        if tipo != "testo":
            raise LetturaNonDisponibile("Ho trovato la mail, ma Apple Mail non ha una copia completa leggibile sul Mac.")
    elif fonte["tipo"] == "documento":
        testo = lettura_documenti._carica(env, fonte["candidato"], completa=True)[2]
    else:
        raise ValueError
    if not testo.strip():
        raise LetturaNonDisponibile("Ho trovato la fonte, ma non contiene testo estraibile.")
    if len(testo) > 18000:
        raise LetturaNonDisponibile("Ho trovato la fonte. Supera il limite di 18 mila caratteri per una lettura WhatsApp.")
    if fonte.get("firma") and firma(testo) != fonte["firma"]:
        raise LetturaNonDisponibile("La fonte è cambiata. Chiedimi di cercarla di nuovo.")
    return testo


def prepara(testo, fonte):
    # Ripristina la punteggiatura Windows presente in alcuni originali di Mail.
    t = unicodedata.normalize("NFC", testo.translate({146:"’",147:"“",148:"”"}))
    t = _SEGRETI.sub(" credenziale omessa ", t)
    if fonte["tipo"] == "mail":
        # I titoli separati dal corpo da una riga vuota richiedono una pausa.
        # Non unire al titolo il paragrafo successivo in una singola inferenza.
        t = re.sub(r"(?<=\w):?\s*\n[ \t\r]*\n\s*(?=[A-ZÀ-Ü])", ". ", t)
    t = re.sub(r"https?://[^\s]+", " collegamento ", t, flags=re.I)
    t = re.sub(r"\b[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}\b", " indirizzo di posta ", t)
    from . import prosodia_lettura
    if categoria(fonte) in ("foto", "pdf"):
        t = prosodia_lettura.righe(t)
    t = " ".join(t.split()).replace("... ", "… ")
    if "```" in t:
        raise LetturaNonDisponibile("Questa fonte contiene blocchi tecnici che la voce non può rendere per intero.")
    t = sanitizza(t)
    # Verifica i nomi propri nel contesto. Un testo in altra lingua continua
    # a dover superare il filtro italiano per tutte le altre parole.
    filtro = voce_scelta._carica_filtro()
    nomi = {x for x in re.findall(r"(?<!\w)[A-ZÀ-Ü][\wÀ-ÿ]{2,35}(?:\.[a-z]{2})?",t)
            if filtro.parole_sconosciute(x)}
    verifica = t
    if len(nomi) <= 16 and len(nomi) * 5 <= len(t.split()):
        for nome in sorted(nomi,key=len,reverse=True):
            verifica = re.sub(r"(?<!\w)"+re.escape(nome)+r"(?!\w)", "nome", verifica, flags=re.I)
    # Verifica di forme italiane flesse e di elisioni, senza alterare la lettura.
    verifica = re.sub(r"\bd['’](?=[aeiou])","di ",verifica,flags=re.I)
    verifica = re.sub(r"\b(\w+ndo)gli\b",r"\1",verifica)
    verifica = re.sub(r"\bmisto\b","misti",verifica)
    verifica = re.sub(r"\bcasi studio\b","casi di esempio",verifica)
    for parola, italiano in (("SEO Audit avanzato","analisi avanzata per i motori di ricerca"),
                             ("SEO Audit","analisi per i motori di ricerca"),
                             ("SEO","esse e o"),("blog","diario in rete"),("funnel","percorso di vendita"),
                             ("guru","esperto"),("ad Internet","alla rete"),("Internet","rete"),("staff","gruppo di lavoro"),
                             ("tantissimi","moltissimi"),("web","in rete"),("Online","in rete")):
        pattern = r"\b"+re.escape(parola)+r"\b"
        verifica = re.sub(pattern,italiano,verifica,flags=re.I)
        t = re.sub(pattern,italiano,t,flags=re.I)
    try:
        voce_scelta.prepara_testo(verifica,integrale=True)
    except voce_scelta.TestoNonPronunciabile:
        # Un testo riconoscibilmente italiano può contenere marchi, sigle e
        # parole tecniche. Il parlato rimane identico e non passa da un modello.
        verifica = filtro.prepara(verifica)
        parole = re.findall(r"[^\W\d_]+",verifica.casefold())
        sconosciute = set(filtro.parole_sconosciute(verifica))
        parole_ignote = sum(x in sconosciute for x in parole)
        if (len(parole)<12 or len(_FONTI_ITALIANE.findall(verifica))<3
                or parole_ignote>max(2, len(parole)*0.12)):
            raise
    return prosodia_lettura.pronuncia(t)


def _blocchi_visivi(testo):
    """Consegna un primo estratto breve e conserva l'ordine di ogni parola."""
    parte = testo
    superfici = []
    while parte:
        # Limita il primo blocco di una scansione, anche se l'OCR ha prodotto
        # un paragrafo unico. Preferisci una pausa naturale quando è vicina.
        massimo = 165 if not superfici else 395
        if len(parte) <= massimo:
            superfici.append(parte)
            break
        minimo = massimo * 3 // 5
        spazi = [m.start() for m in re.finditer(r" ", parte[:massimo+1])]
        plausibili = [i for i in spazi if i >= minimo and parte[i-1] in ".!?…;:,"]
        fine = plausibili[-1] if plausibili else (spazi[-1] if spazi else -1)
        if fine <= 0:
            # Una parola più lunga del bersaglio rimane intera.
            fine = parte.find(" ", massimo)
            if fine < 0:
                superfici.append(parte)
                break
        superfici.append(parte[:fine])
        parte = parte[fine+1:]
    return superfici


def dividi(testo, *, visivo=False):
    if visivo:
        parti = _blocchi_visivi(testo)
        if not parti or " ".join(parti)!=testo or max(map(len,parti))>1500 or len(parti)>64:
            raise LetturaNonDisponibile("Il documento richiede troppi vocali per una lettura completa.")
        try:
            naturali = dividi(testo)
        except ValueError:
            naturali = []
        # Un PDF già suddiviso bene non guadagna da un upload in più. La
        # lettura breve conserva invece il vantaggio del primo blocco rapido.
        if len(naturali)>=3 and len(parti)>len(naturali) and len(naturali[0])<=360:
            return naturali
        return parti
    frasi = []
    for periodo in voce_locale._frasi(testo):
        while len(periodo)>830:
            spazio = periodo.rfind(" ",0,831)
            if spazio<1:
                raise LetturaNonDisponibile("Il testo contiene una sequenza troppo lunga per la sintesi.")
            frasi.append(periodo[:spazio])
            periodo = periodo[spazio+1:]
        frasi.append(periodo)
    parti, gruppo = [], ""
    for f in frasi:
        if gruppo and len(gruppo)+1+len(f) > (410 if not parti else (620 if len(parti)==1 else 835)):
            parti.append(gruppo)
            gruppo = ""
        gruppo = (gruppo+" "+f).strip()
    if gruppo:
        parti.append(gruppo)
    if len(parti)>1 and len(parti[-1])<160:
        parti[-2:] = [" ".join(parti[-2:])]
    if not parti or " ".join(parti)!=testo or max(map(len,parti))>1500 or len(parti)>24:
        raise ValueError
    return parti


def consentita(profilo, fonte):
    piano = regole.piano()
    # Le esclusioni del briefing riguardano il riepilogo automatico.
    return not piano.riservata
