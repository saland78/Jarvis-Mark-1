"""Percorsi locali riprendibili. Conti sui soli valori espliciti del turno o del suo tema."""
import json
from decimal import Decimal
from numeri_parlati import con_unita
import re
from . import contesto, personalita, apprendimento

_INIZIO = re.compile(
    r"(?:(?:come (?:posso|faccio a|potrei)|aiutami a|vorrei|voglio|mi piacerebbe|dobbiamo|devo) )?"
    r"(?:aumentare|alzare|far crescere|incrementare|migliorare) (?:il |i )?(?:mio |miei |nostro )?"
    r"(?:fatturato|ricavi|incassi)(?: (?:mensili|mensile|della mia attivita))?"
    r"(?: di ([1-9]\d{0,4}) euro(?: in piu)? al mese(?: con ([1-9]\d{0,4}) euro (?:a|per) progetto)?)?")
_TEMPO = re.compile(r"(?:oggi )?ho (?:solo |a disposizione )?(\d{1,3}) minuti(?: liberi| di tempo| a disposizione)?"
                    r"(?: aiutami a organizzarmi| come mi organizzo| organizzami il tempo| da dove comincio| cosa mi consigli)")
_CORREZIONE = re.compile(r"^(?:(?:anzi|correggo|intendevo|volevo dire|no intendevo|rettifica) )")
_RIPRESA = re.compile(r"(?:riprendi|riprendiamo|continuiamo|a che punto siamo con) (?:il )?(piano di crescita|piano fatturato|piano del tempo|confronto progetti|confronto tra progetti)")

def _numero(n):
    return f"{n:,}".replace(",", ".")

def _confronta(valori, stile):
    if not valori:
        return ("Signore, mi indichi il ricavo e le ore per ciascun progetto. "
                "Ad esempio, il primo 600 euro in 10 ore, il secondo 800 euro in 20 ore.")
    a,b,c,d = valori
    def fmt(x):
        return format(x,".2f").removesuffix(".00").replace(".",",")
    primo, secondo = Decimal(a)/b, Decimal(c)/d
    scelta = "i due si equivalgono" if primo==secondo else ("conviene il primo" if primo>secondo else "conviene il secondo")
    totale = "I ricavi complessivi coincidono." if a==c else "Il ricavo complessivo maggiore è quello del "+("primo." if a>c else "secondo.")
    return personalita.componi(
        f"il primo rende {fmt(primo)} euro all’ora e il secondo {fmt(secondo)} euro all’ora. "
        f"A parità di costi orari {scelta}.", [totale, "Verifichi anche tempi di revisione, rischio di ritardo e continuità del lavoro."],
        "", stile)

def _sintesi(tema, stile):
    if tema["tipo"]=="confronto_progetti":
        return _confronta(tema.get("valori"),stile)
    if tema["tipo"] == "tempo_personale":
        durata = tema["minuti"]
        pausa = max(1,min(10,durata//8))
        verifica = max(1,min(8,durata//10))
        lavoro = durata-pausa-verifica
        dettagli = ["Scelga un solo risultato che possa controllare allo scadere del tempo."]
        if stile == "dettagliate":
            dettagli.append("Se qualcosa la blocca, annoti il dato mancante e passi alla parte che può concludere da solo.")
        return personalita.componi(
            f"su {durata} minuti dedicherei {lavoro} minuti al compito principale, {pausa} di pausa e {verifica} alla verifica.",
            dettagli, "", stile)
    dati = tema.get("campi", {})
    delta, medio = dati.get("incremento"), dati.get("medio")
    if not delta:
        return personalita.componi("partiamo dal fatturato mensile.", [
            "Separerei le entrate ricorrenti dai nuovi incarichi per valutare il tempo disponibile."],
            "Quanto vuole fatturare in più al mese, in euro?", stile)
    if not medio:
        return personalita.componi(f"l’obiettivo è {_numero(delta)} euro in più al mese.",
            ["Confrontiamo il numero di nuovi incarichi con le ore che ha disponibili."],
            "Qual è il ricavo medio in euro per progetto?", stile)
    n = (delta + medio - 1) // medio
    quantita = "1 progetto" if n==1 else f"{_numero(n)} progetti"
    dettagli = [f"Con un incarico in meno mancherebbero {_numero(delta-(n-1)*medio)} euro.",
                "È una stima dei ricavi. Prima di scegliere, verifichi ore e costi diretti."]
    if stile=="dettagliate":
        dettagli.append("In alternativa divida l'obiettivo fra canoni e nuovi incarichi. Confronti poi il margine per ora delle due strade.")
    verbo = "servirebbe" if n==1 else "servirebbero"
    totale = f", per {_numero(n*medio)} euro" if n*medio < 100000 else ", superando l’obiettivo"
    return personalita.componi(
        f"per {_numero(delta)} euro mensili in più {verbo} {quantita} al mese da {_numero(medio)} euro{totale}.",
        dettagli, "", stile)

def _importo(testo, c, attesa):
    # Niente date, decimali o segni negativi convertiti implicitamente in interi.
    if re.search(r"[-−+/]|\d[.,]\d|[%?]", testo):
        return
    prefisso = _CORREZIONE.match(c)
    c = _CORREZIONE.sub("", c)
    m = re.fullmatch(r"(?:di |direi |circa |in media )?([1-9]\d{0,4})(?: euro)?"
                     r"( in piu(?: al mese)?| al mese| a progetto| per progetto| per incarico| in media)?", c)
    if not m:
        return
    unita = (m[2] or "").strip()
    chiave = ("medio" if unita in ("a progetto","per progetto","per incarico","in media") else
              "incremento" if unita else attesa)
    if prefisso and not unita:
        chiave = "incremento" if attesa=="medio" else "medio" if not attesa else attesa
    if chiave and (prefisso or chiave == attesa):
        return chiave, int(m[1])

def percorso(env, db, spazio, testo, c, turno):
    attivo = turno.get("dialogo") or {}
    tipo = attivo.get("tipo")
    if re.search(r"\b(?:euro|minuti|al mese|ore)\b",c) and len(c) <= 300:
        c = con_unita(c)
    c = re.sub(r"^((?:oggi )?ho )mezz ora(?: libera)? ",r"\g<1>30 minuti ", c)
    confronto = re.fullmatch(r"(?:(?:devo|vorrei|aiutami a) scegliere (?:tra|fra)|confronta|confrontiamo) (?:due|2) (?:progetti|incarichi)", c)
    ripresa = _RIPRESA.fullmatch(c)
    minuti = _TEMPO.fullmatch(c)
    inizio = _INIZIO.fullmatch(c)
    if not (confronto or ripresa or minuti or inizio or tipo in ("crescita","tempo_personale","confronto_progetti")):
        return
    if not turno.get("locale") or turno.get("canale")=="whatsapp":
        if inizio or confronto or (ripresa and ripresa[1]!="piano del tempo"):
            return "Signore, per il piano di crescita e i dati di lavoro usi la scrivania sul Mac.", {}
        return
    if ripresa:
        modulo = (contesto.TEMPO if ripresa[1]=="piano del tempo" else
                  contesto.CONFRONTO if ripresa[1].startswith("confronto") else contesto.PERCORSI)
        r = modulo.ultimo(db, spazio)
        turno["_consulta"] = True
        if not r:
            return f"Signore, nessun {ripresa[1]} aperto in questo contesto.", {}
        if not c.startswith("a che punto"):
            turno["_selezione"] = r["id"]
        return _sintesi(json.loads(r["tema"]), apprendimento.stile(db, spazio)), {}
    seguito = False
    if tipo in ("crescita","tempo_personale","confronto_progetti"):
        nome = contesto.ETICHETTE[tipo]
        if c in ("annulla il "+nome,"interrompi il "+nome,"chiudi il "+nome):
            turno["_tema_lavoro"] = {"tipo":"concluso"}
            turno["_seguito_lavoro"] = True
            return "Signore, ho interrotto il percorso. Le altre attività restano disponibili.", {}
        if c in ("si","ok","okay","confermo","procedi","continua","no","va bene","non ho capito"):
            turno["_consulta"] = True
            return _sintesi(attivo, apprendimento.stile(db, spazio)), {}
    if confronto:
        tema = dict(tipo="confronto_progetti",attesa="valori")
        seguito = tipo=="confronto_progetti"
    elif tipo=="confronto_progetti" and re.match(r"^(?:il )?primo [0-9]",c):
        valori = re.fullmatch(r"(?:il )?primo ([1-9]\d{0,4}) euro (?:in|per) ([1-9]\d{0,3}) ore (?:e )?(?:il )?secondo ([1-9]\d{0,4}) euro (?:in|per) ([1-9]\d{0,3}) ore",c)
        if not valori or re.search(r"[-−+/]|\d[.,]\d|[%?]",testo):
            turno["_consulta"] = True
            return _confronta(None,"normale"), {}
        tema = dict(tipo="confronto_progetti", valori=list(map(int,valori.groups())))
        seguito = True
    elif minuti or (tipo=="tempo_personale" and (minuti:=re.fullmatch(r"(?:anzi|correggo|invece) (?:ho )?(\d{1,3}) minuti", c))):
        if not 5 <= int(minuti[1]) <= 480 or re.search(r"[-−]|\d[.,]\d",testo):
            turno["_consulta"] = True
            return "Signore, mi indichi un intervallo fra 5 e 480 minuti interi.", {}
        tema = dict(tipo="tempo_personale", minuti=int(minuti[1]))
        seguito = tipo=="tempo_personale"
    elif inizio:
        if inizio[1] and re.search(r"[-−+/]|\d[.,]\d|%",testo):
            turno["_consulta"] = True
            return "Signore, chiarisca l’incremento in euro interi senza separatori.", {}
        campi = {nome:int(v) for nome,v in zip(("incremento","medio"),inizio.groups()) if v}
        tema = dict(tipo="crescita", campi=campi,
                    attesa=next((k for k in ("incremento","medio") if k not in campi), None))
        seguito = tipo=="crescita"
    elif tipo=="crescita":
        attesa = attivo.get("attesa")
        valore = _importo(testo, c, attesa)
        if not valore:
            if re.fullmatch(r"(?:(?:anzi|correggo|intendevo) )?(?:(?:meno )?\d+ )*(?:euro|al mese|a progetto|in piu|per progetto|\d+)(?: (?:al mese|in piu|a progetto))?", c):
                turno["_consulta"] = True
                return "Signore, usi un importo intero da 1 a 99999 euro senza separatori e precisi «in più al mese» o «a progetto». Per rettificare inizi con «correggo».", {}
            return
        campi = dict(attivo.get("campi",{}))
        campi[valore[0]] = valore[1]
        tema = dict(tipo="crescita",campi=campi,
                    attesa=next((k for k in ("incremento","medio") if k not in campi), None))
        seguito = True
    else:
        return
    turno["_tema_lavoro"] = tema
    turno["_seguito_lavoro"] = seguito
    stile = apprendimento.stile(db, spazio)
    risposta = _sintesi(tema, stile)
    if inizio:
        segnale, fonte = contesto.indizi(env)
        seguito_testo = risposta.removeprefix("Signore, ")
        seguito_testo = seguito_testo[0].upper()+seguito_testo[1:]
        if segnale:
            criterio = ("Considererei anche i servizi ricorrenti" if segnale=="ricorrenti"
                        else "Partirei dal valore dei singoli progetti")
            return f"Signore, {criterio[0].lower()+criterio[1:]} ({fonte}). " + seguito_testo, {
                "voce": "Signore, " + criterio.lower() + ". " + seguito_testo,
                "fonti_azienda":[fonte]}
        risposta = "Signore, non ho trovato un riferimento locale sufficiente. " + seguito_testo
    return risposta, {}
