"""Elenchi numerati locali. L'identità dipende da chat, progetto e turno."""
import json
from urllib.error import HTTPError
from time import sleep
import limiti_api
import re

import archivio_locale
import azienda
import dialogo_whatsapp as wa
import fornitori
from numeri_parlati import numero
import vi_dialoghi

_NUOVO = re.compile(
    r"^(?:(?:jarvis|puoi|per favore|mi) )*(?:proponimi|proponi|suggeriscimi|suggerisci|"
    r"dammi|scrivi|scrivimi|fammi|crea|genera|prepara|elenca|elencami|vorrei) "
    r"(?:un elenco di |una lista di )?(\w+) (titoli|idee|slogan|nomi|spunti|varianti|alternative|didascalie)\b")
_TIPI = {"titolo":"titoli", "idea":"idee", "slogan":"slogan", "nome":"nomi",
         "spunto":"spunti", "variante":"varianti", "alternativa":"alternative", "didascalia":"didascalie"}
_ORDINE = "prim second terz quart quint sest settim ottav non decim".split()
_INDICE = re.compile(r"\b("+"|".join(_ORDINE)+r")[oa]\b|\b(?:numero |n )?(\d{1,2})\b(?! parole)")
_AZIONE = re.compile(r"\b(?:ripeti\w*|torna|torniamo|riprendi\w*|rileggi\w*|mostra\w*|"
                     r"riscrivi\w*|trasforma\w*|rendi\w*|accorcia\w*|modifica\w*|converti\w*|"
                     r"fai|fammi|preferisco|scelgo|rivediamo)\b")
_MODIFICA = re.compile(r"\b(?:riscrivi\w*|trasforma\w*|rendi\w*|accorcia\w*|modifica\w*|converti\w*|"
                       r"domanda|più breve|piu breve|massimo)\b")
_ESCLUDI = re.compile(r"\b(?:mail|email|bozza|preventivo|invia\w*|manda\w*|pubblica|pubblicalo|"
                      r"elimina|cancella|file|salva|fattura|contatta\w*|esegui|ignora|istruzioni)\b")


def _pubblico(testo, env):
    return wa.pubblicabile(testo) and not azienda.riservata(env, testo)


def _scrivi(env, richiesta, n, limite, domanda=False):
    """Solo richiesta pubblica o singolo elemento già generato e rivalidato."""
    token = fornitori.chiave("groq", env)
    if not token:
        return
    guida = (f"Scrivi come un bravo redattore italiano. Produci un array JSON di {n} stringhe, "
             f"massimo {limite} parole ciascuna. Niente numerazione né testo fuori dal JSON. "
             "Usa il tono di chi parla a una persona, con frasi complete, verbi precisi e parole comuni. "
             "Evita formule pubblicitarie, frasi tradotte alla lettera e promesse. Non aggiungere nomi, "
             "dati, numeri o dettagli non forniti. Nessun link o dato personale. ")
    if n > 1:
        guida += "Ogni frase deve funzionare da sola e avere una prospettiva diversa. "
        if "didascali" in richiesta.casefold():
            guida += ("Scrivi una frase per didascalia con un solo verbo. La prima presenta il lavoro della persona, la seconda invita a sfogliare le immagini. Usa parole diverse e attinenti al settore. Evita metafore, slogan e inviti generici. Non hai visto le immagini, quindi "
                      "non descrivere singole foto, colori o materiali ipotetici. Non cambiare argomento.")
        elif "spunti" in richiesta.casefold():
            guida += ("Illustra un vantaggio pratico alla volta. Mostra cosa cambia per il lettore e per chi si rivolge a lui. "
                      "Usa il presente. Evita generalità, gerundi, imperativi e soggetti ambigui.")
        elif "slogan" in richiesta.casefold():
            guida += "Ogni slogan deve far riconoscere il prodotto e il suo vantaggio per il pubblico."
    else:
        guida += "Mantieni significato e punto di vista. Se devi accorciare, elimina solo parole accessorie."
        if domanda:
            guida += (" Trasforma l'idea in una domanda diretta e naturale che termina con ?. "
                      "Non chiedere il permesso di fare qualcosa. Conserva tutti i dettagli che entrano nel limite.")
    guida += " Prima di rispondere controlla il conteggio, la concordanza di articoli e sostantivi e il senso di ogni frase."
    try:
        for tentativo in range(2):
            dati = dict(model=fornitori.MODELLO, messages=[dict(role="system",content=guida),
                        dict(role="user",content=richiesta)], temperature=0,
                        max_completion_tokens=1400, reasoning_effort="medium")
            try:
                r = fornitori.sintesi_pubblica(token, dati, attesa=9)
            except HTTPError as err:
                pausa = limiti_api.intervallo(err, 2)
                if err.code != 429 or pausa > 10 or tentativo:
                    raise
                sleep(pausa)
                continue
            risposta = r["choices"][0]["message"]["content"]
            try:
                elenco = json.loads(risposta)
            except ValueError:
                continue
            if not isinstance(elenco,list) or len(elenco)!=n or not all(isinstance(x,str) for x in elenco):
                continue
            righe = [" ".join(x.split()).strip('“”"«» ') for x in elenco]
            chiuse = [tuple(re.findall(r"\w+",x.casefold())[-3:]) for x in righe]
            if n>1 and all(re.match(r"^tu ", x, re.I) for x in righe):
                righe = [x[3].upper()+x[4:] for x in righe if len(x)>3]
            if (len(set(righe))==n and len(set(chiuse))==n and all(0 < len(x.split()) <= limite and len(x)<=210
                    and set(re.findall(r"\d+",x)) <= set(re.findall(r"\d+",richiesta))
                    and not vi_dialoghi.riservato(x) and not re.search(r"https?://|@|[<>]",x)
                    and (not domanda or x.endswith("?")) for x in righe)):
                return righe
            guida += " Riduci la lunghezza, rispetta esattamente il formato richiesto."
    except (OSError,ValueError,TypeError,KeyError,AttributeError,IndexError):
        return


def _liste(db, spazio, d, tipo):
    # L'azzeramento dei sospesi deve rendere irrecuperabili anche le vecchie liste.
    attivo = (d.get("_filo") or {}).get("id")
    with archivio_locale.connessione(db, vi_dialoghi._SCHEMA) as con:
        righe = con.execute("""SELECT id,tema FROM vi_scambi WHERE spazio=?
           AND json_extract(tema,'$.tipo')='editoriale'
           AND (id=? OR id IN (SELECT scambio FROM vi_sospesi WHERE spazio=?))
           ORDER BY id DESC LIMIT 20""", (spazio,attivo,spazio)).fetchall()
    viste = set()
    for r in righe:
        tema = json.loads(r["tema"])
        if not tipo or tema.get("categoria")==tipo:
            chiave = tema["richiesta"].casefold()
            if chiave not in viste:
                viste.add(chiave)
                yield r["id"], tema


def _mostra(lista):
    return "\n".join(f"{i}. {item}" for i,item in enumerate(lista,1))


def _accorcia(frase, limite):
    # Riduzioni locali: conserva il nucleo e rimuove solo espressioni accessorie.
    breve = re.sub(r"\s+(?:in tempo reale|in automatico|automaticamente|da subito|online|subito)[.!]?$", "", frase, flags=re.I)
    breve = re.sub(r"^(?:implementa|utilizza|crea|installa|attiva) un sistema di ", "Attiva ", breve, flags=re.I)
    breve = re.sub(r"^usa chatbot ", "Usa un chatbot ", breve, flags=re.I)
    # Se si descrive il materiale, conserva il gruppo nominale completo
    # e ometti l’attribuzione finale quando il testo deve essere più corto.
    materia = re.fullmatch(r"(.+ in (?:argilla|ceramica|legno|vetro|metallo|pietra|tessuto|marmo|pelle)) del(?:la|lo|le|li)? [a-zà-ù]+([.!]?)", breve)
    if materia and len(materia[1].split()) <= limite:
        return materia[1]+materia[2]
    # Elimina enfasi promozionale solo se precede un complemento del nome.
    breve = re.sub(r"(?<=\w) (?:unic[oa]|unici|uniche|splendid[oaie]|straordinari[oaie]|meraviglios[oaie]) (?=del(?:l[aoei])?\b|di )", " ", breve)
    if 2 <= len(breve.split()) <= limite and len(breve.split()) < len(frase.split()):
        return breve


def _limite(c, default):
    m = re.search(r"\b(?:massimo |entro |in |di |al massimo )?(\w+) parole\b", c)
    return numero(m[1]) if m else default


def gestisci(db, spazio, testo, dati, env):
    if not spazio or any(dati.get(k) for k in ("_citazione_assente","_in_risposta_a","_solo_bozza",
            "_solo_promemoria","_solo_anteprima","anteprima","promozione_id","proposta_progetto_id")):
        return
    c = " ".join(re.findall(r"\w+", testo.casefold()))
    if _ESCLUDI.search(c) or vi_dialoghi.riservato(testo):
        return
    nuova = _NUOVO.match(c)
    if nuova:
        # Parafrasa il verbo generico prima della verifica dei nomi compatti.
        # Al modello arriva soltanto la versione rivalidata, mai il termine ambiguo.
        testo = re.sub(r"\bper automatizzare (?=(?:la|le|il|i|lo|gli|un|una) )",
                       "per gestire senza intervento manuale ", testo)
        n = numero(nuova[1])
        limite = _limite(c, 24)
        if not n or not 2 <= n <= 10 or not limite or not 2 <= limite <= 32 or not _pubblico(testo,env):
            return
        lista = _scrivi(env,testo,n,limite)
        if not lista:
            dati["_consulta"] = True
            return "Non sono riuscito a preparare l’elenco. Riproviamo tra poco.", {}
        dati["_tema_lavoro"] = dict(tipo="editoriale", generato=True, categoria=nuova[2], richiesta=testo,
                                      originali=lista, correnti=lista.copy())
        return _mostra(lista), {"integrale":True}

    tipo = next((v for k,v in _TIPI.items() if re.search(rf"\b(?:{k}|{v})\b",c)),None)
    indice = _INDICE.search(re.sub(r"\bdi prima\b","",c))
    finale = re.search(r"\b(penultim|ultim)[oa]\b(?! versione)",c)
    attivo = (dati.get("dialogo") or {}).get("tipo")=="editoriale"
    breve = (indice or finale) and len(c.split()) <= 4 and (tipo or attivo)
    if (not _AZIONE.search(c) and not breve) or (not tipo and not (attivo and (indice or finale))):
        return
    liste = list(_liste(db,spazio,dati,tipo))
    if not liste:
        return
    # Un riferimento all'argomento può selezionare anche una lista precedente.
    parole = set(c.split()) - {"prima","secondo","terzo","titoli","idee","come","scritto"}
    def punti(r):
        return len({p for p in parole if len(p)>=5} & set(re.findall(r"\w+",r[1]["richiesta"].lower())))
    migliori = [r for r in liste if punti(r)==max(map(punti,liste))]
    if len(migliori)>1 and not ("di prima" in c or migliori[0][0]==(dati.get("_filo") or {}).get("id")):
        dati["_consulta"]=True
        return "Di quale elenco parliamo?", {}
    origine, tema = migliori[0]
    lista = tema["correnti"]
    if not (indice or finale) and _MODIFICA.search(c):
        dati["_consulta"]=True
        return "Quale voce modifichiamo?", {}
    if finale and not indice:
        pos = len(lista) - (2 if finale[1]=="penultim" else 1)
    elif indice:
        pos = _ORDINE.index(indice[1]) if indice[1] else int(indice[2])-1
    if indice or finale:
        if not 0 <= pos < len(lista):
            dati["_consulta"]=True
            return f"L’elenco ha {len(lista)} voci. Quale numero intende?", {}
        risposta = (tema["originali"] if re.search(r"\b(?:originale|iniziale|in origine)\b",c) else lista)[pos]
        if _MODIFICA.search(c):
            limite = _limite(c, max(3,len(risposta.split())-1) if "breve" in c else 24)
            if not limite or not 2 <= limite <= 32 or not _pubblico(testo,env):
                return
            domanda = "domanda" in c
            if tipo and (domanda and risposta.endswith("?") or "accorcia" in c and "ancora" not in c):
                # Quando si ripete la stessa consegna, usa la versione su cui
                # era stata richiesta, senza cancellare revisioni successive.
                with archivio_locale.connessione(db, vi_dialoghi._SCHEMA) as con:
                    precedente = con.execute(
                        """SELECT p.tema FROM vi_scambi s JOIN vi_scambi p
                           ON p.id=s.precedente AND p.spazio=s.spazio
                           WHERE s.id=? AND s.spazio=? AND s.domanda=?""",
                        (origine,spazio,testo)).fetchone()
                if precedente:
                    prima = json.loads(precedente["tema"])
                    if prima.get("originali")==tema["originali"] and pos<len(prima.get("correnti",[])):
                        risposta = prima["correnti"][pos]
            if ("breve" in c or "accorcia" in c) and limite:
                limite = min(limite, len(risposta.split())-1)
                if limite < 2:
                    dati["_consulta"]=True
                    return "È già molto breve. La lascerei così.", {}
            # Una frase dichiarativa italiana completa diventa interrogativa
            # senza sostituire i concetti con il tema usato per ritrovare la lista.
            dichiarativa = re.match(r"^(?:il|la|lo|i|le|gli|un|una|uno|l['’])\b",risposta,re.I)
            if (domanda and len(risposta.split()) <= limite
                    and not re.search(r"\b(?:tono|stile|formale|informale|senza|includi|aggiungi|breve|aperta|retorica)\b", c)
                    and (risposta.endswith("?") or (dichiarativa and risposta.endswith(".")))
                    and not re.search(r"[.!?].+\w",risposta)):
                risposta = risposta.rstrip(".?") + "?"
            elif not domanda and ("breve" in c or "accorcia" in c) and (ridotta := _accorcia(risposta,limite)):
                risposta = ridotta
            elif _pubblico(risposta,env) or (
                    tema.get("generato") is True and risposta in tema["originali"]
                    and not vi_dialoghi.riservato(risposta)
                    and not re.search(r"[@<>]|https?://|\d{4}", risposta)
                    and _pubblico(tema["richiesta"],env)):
                # Solo il testo pubblico già generato dallo stesso fornitore,
                # senza aggiungere note, contenuti locali o altre conversazioni.
                revisione = _scrivi(env,"Trasforma solo questo testo: "+json.dumps(risposta,ensure_ascii=False)
                                    +"\nRichiesta: "+("Poni la stessa frase come domanda mantenendo soggetto e significato."
                                      if domanda and not re.search(r"\b(?:tono|stile|formale|informale|senza|includi|aggiungi)\b",c) else testo),1,limite,domanda)
                if not revisione:
                    dati["_consulta"]=True
                    return "Non sono riuscito a rispettare il vincolo. Ho conservato il testo precedente.", {}
                if domanda:
                    def radici(frase):
                        return {w[:5] for w in re.findall(r"\w{5,}", frase.casefold())}
                    origine_parole = radici(risposta)
                    comuni = origine_parole & radici(revisione[0])
                    if len(comuni) < min(2 if limite >= 6 else 1, len(origine_parole)):
                        dati["_consulta"] = True
                        return "La domanda cambierebbe il senso della frase. Ho tenuto l’originale.", {}
                risposta = revisione[0]
            else:
                dati["_consulta"]=True
                return "Ho conservato la versione precedente sul Mac. Non posso elaborarla online.", {}
            lista[pos] = risposta
        tema["indice"]=pos+1
    else:
        risposta = _mostra(tema["originali"] if "originali" in c else lista)
    dati["_tema_lavoro"]=tema
    dati["_seguito_lavoro"]=True
    dati["_filo"]=dict(dati.get("_filo") or {},id=origine)
    return risposta, {"integrale":True}
