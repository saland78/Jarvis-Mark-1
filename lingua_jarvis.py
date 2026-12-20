"""Comandi italiani e inglesi. Solo intenzioni di lettura equivalenti, senza promuovere consensi."""
import saluto_jarvis
import re
import archivio_nome
import aree_lettura
import diario_jarvis

_ARCH = r"(?:second(?:o)? brain|secondo cervello|obsidian(?: vault)?|vault|banca dati)"
_GIORNO = {"today":"oggi","tomorrow":"domani","the day after tomorrow":"dopodomani"}
_SALUTO = re.compile(r"^(?:(?:(?:ciao|salve|buon ?giorno|buona ?sera|ehi)[ ,]+mark(?=[ ,!?.]+(?:come |ci sei|mi |puoi |vorrei |che |cosa ))|"
                     r"ok|okay|salve|ciao|hello|hi|hey|ehi|buon ?giorno|buon pomeriggio|buona ?sera|jarvis|gervis|giarvis|jervis|causarvi se|darby|darbi|giarvi|jarvi|"
                     r"per favore|please|could you|would you|can you|will you|kindly|senti)[\s,.:;!?-]+){1,6}",re.I)
_SCRITTURA = re.compile(r"^(?:create|update|edit|append to)\s+(?:the |a )?note\s+(.+?)\s+in (?:my )?"+_ARCH+
                        r"\s+(?:with (?:the )?text|with content|saying)\s*:?\s*(.+)$",re.I|re.S)


def senza_saluto(testo):
    frase = _SALUTO.sub("", testo.strip()).strip()
    return frase or testo


def cortesia(testo):
    import comprensione
    f = comprensione.parole(senza_saluto(testo)) or comprensione.parole(testo)
    if re.fullmatch(r"(?:(?:io )?non (?:riesco (?:a vederti|a vedere jarvis)|ti vedo|vedo jarvis)|dove (?:sei|ti trovo))(?: sul mac| sullo schermo)?", f):
        return "Signore, sul Mac può aprire Jarvis da qui. http://127.0.0.1:8773/"
    f = re.sub(r" (?:jarvis|giarvis|mark|grazie|please)$", "", f)
    if re.fullmatch(r"(?:(?:tu|lei|e tu|e lei|allora) )?(?:come (?:stai|sta|va|ti senti|si sente|te la passi)|"
                    r"tutto (?:bene|ok|a posto)|stai bene|come va la vita|come va la giornata|come procede|come va oggi|how (?:are you(?: doing)?|s it going|do you feel))"
                    r"(?: oggi| adesso| today| stamattina)?", f):
        return "Bene, grazie, Signore. E Lei, come sta?"
    if f in ("cosa fai", "che fai", "cosa stai facendo", "che stai facendo", "what are you doing"):
        return "Sono qui per Lei, Signore. Da dove cominciamo?"
    if f in ("chi sei", "come ti chiami", "who are you"):
        return "Sono Jarvis, il suo assistente personale, Signore."
    if f in ("bene", "bene grazie", "tutto bene grazie", "sto bene", "molto bene", "i m fine", "i am fine"):
        return "Mi fa piacere, Signore."
    if f in ("non tanto bene", "non sto bene", "male", "così così", "non troppo bene"):
        return "Mi dispiace, Signore. Vuole raccontarmi che cosa è successo?"
    if f in ("bene e tu", "bene grazie e tu", "e tu", "e lei", "and you"):
        return "Sto bene, grazie, Signore."
    if f in ("grazie", "grazie mille", "ti ringrazio", "thanks", "thank you"):
        return "È un piacere, Signore."
    if f in ("mark", "jarvis", "giarvis", "gervis", "ciao", "buongiorno", "buon giorno", "buon pomeriggio",
             "buonasera", "buona sera", "salve", "hello", "hi", "hey"):
        return saluto_jarvis.formula()+", Signore. Sono qui per Lei."
    if f in ("mi senti", "riesci a sentirmi", "mi hai sentito", "mi capisci", "mi leggi"):
        return "Sì, Signore. Ho ricevuto il suo messaggio."
    if f == "ci sei":
        return "Sono qui, Signore. Mi dica pure."


def interpreta(testo):
    frase = _SALUTO.sub("",testo.strip())
    if not frase or re.match(r"^(?:crea|modifica|appunta|scrivi|annota|conferma|salva|sostituisci|aggiungi|aggiorna)\b",frase,re.I):
        return testo
    m = _SCRITTURA.fullmatch(frase)
    if m:
        azione = {"create":"crea", "append":"aggiungi alla"}.get(frase.split()[0].lower(),"aggiorna")
        return f"{azione} nota {m[1]} nel Second Brain con testo {m[2]}"
    f = re.sub(r"[, ]+(?:please|thanks|per favore|grazie)[.!?]*$", "",frase,flags=re.I).strip(" .?!").casefold()
    f = re.sub(r"\s+", " ", f.replace("’","'"))
    if f in {"hello","hi","hey","are you there","ci sei"}:
        return "ci sei"
    if re.fullmatch(r"is (?:my |the )?"+_ARCH+r" (?:available|connected|accessible|online)",f):
        return "accesso al second brain"
    if re.fullmatch(r"(?:(?:look (?:in|at)|check|access|see|read|open|browse|search) (?:in )?(?:my |the )?"+_ARCH+
                    r"|(?:(?:se )?riesc[ei] a |sei in grado di |puoi |può |potresti |mi |poi )?(?:vedere|guardare|consultare|accedere a|vedi|guardi|guarda|controlli|controllare|aprire)"
                    r" (?:il |al |nel )?(?:mio )?"+_ARCH+r")",f) or archivio_nome.richiesta_stato(archivio_nome.normalizza_richiesta(f)):
        return "accesso al second brain"
    m = re.fullmatch(r"(?:search for|find|look up|look for|show me|read|what did i write about) (.+?) (?:in|from|on) (?:my |the )?"+_ARCH, f)
    if m and "folder" not in m[1]:
        return "cerca nel second brain "+m[1]
    m = re.fullmatch(r"(?:search|find|look up|check|look for|look in|search in) (?:my |the )?"+_ARCH+
                     r" (?:for |about |on )?(.+)", f)
    if m:
        return "cerca nel second brain "+m[1]
    m = re.fullmatch(r"(?:show me|open|check|find|look (?:in|at)) (?:the )?(?:folder (?:of |for )?)?(.+?)"
                     r"(?:'s)? folder(?: in (?:my )?"+_ARCH+r")?", f)
    if m:
        return "apri la cartella di "+m[1]+(" nel second brain" if "brain" in f or "obsidian" in f else "")
    m = re.fullmatch(r"(?:tell me |show me |what(?:'s| is| was) )?(?:(?:just|only) )?(?:the )?"
                     r"(?:(?:total|amount|total amount) (?:of|on|for) (?:the )?(?:quote|estimate|proposal)|"
                     r"(?:quote|estimate|proposal) (?:amount|total)|total)(?: (?:for|of) (.+))?",f)
    if m:
        return "dimmi solo il totale del preventivo"+(" di "+m[1] if m[1] else "")
    if re.fullmatch(r"(?:show me |give me |read |what is |what's |fammi |mostrami |leggi |dammi )?(?:my |the |il |un )?"
                    r"(?:daily briefing|morning briefing|daily report|briefing|resoconto|riepilogo)(?: for today| di oggi| del giorno| della giornata)?",f):
        return "resoconto del giorno"
    if re.fullmatch(r"(?:check|show me|read|do i have any|what are|what's on) (?:my )?(?:appointments|calendar|meetings|schedule)(?: (today|tomorrow))?",f):
        return "ho appuntamenti "+("domani" if f.endswith("tomorrow") else "oggi")
    if re.fullmatch(r"(?:check |show me |do i have any |ho |ci sono )?(?:my |delle )?(?:important emails?|client requests?|email importanti|richieste (?:dei |di )?clienti)(?: da leggere)?",f):
        return "richieste dei clienti"
    if f in ("check my mac","analyze my mac","mac status","system status","how is my computer"):
        return "analizza il mac"
    if f in ("what can you do","what can you do for me","what can you do for me today"):
        return "cosa puoi fare"
    tempo = re.fullmatch(r"(?:tell me |check |show me |what(?:'s| is| will) |how(?:'s| is) )?(?:the )?"
                         r"(weather|forecast|weather forecast|will it rain|is it raining)(?: be)?(?: like)?(?: (.+))?",f)
    if tempo:
        luogo = tempo[2] or ""
        giorni = re.findall(r"\b(?:the day after tomorrow|today|tomorrow)\b",luogo)
        if len(set(giorni))>1 or re.search(r"\b(?:my|next|week|on|at home|monday|tuesday|wednesday|thursday|friday|saturday|sunday|then|private|customer|project|folder|client|email|address|offline|without)\b",luogo):
            return "meteo settimana"
        giorno = _GIORNO.get(giorni[0],"oggi") if giorni else "oggi"
        if giorni:
            luogo = luogo.replace(giorni[0],"").strip()
        luogo = re.sub("^(?:in|for|at) ","",luogo)
        return "meteo "+giorno+(" a "+luogo if luogo else "")
    return testo


def accesso(env):
    stato = aree_lettura.stato("second brain",env)
    if stato.codice not in ("ok","vuota"):
        return "Signore, il suo archivio non è accessibile in questo momento."
    if diario_jarvis.radice(env):
        return "Sì, Signore. Posso leggere il suo archivio e modificare le note con la sua conferma."
    return "Sì, Signore. Posso consultare il suo archivio in sola lettura."


def intento_archivio(frase, env):
    """Groq riceve esclusivamente parole funzionali note. La ricerca avviene sul Mac."""
    import fornitori
    if not re.search(r"\b"+_ARCH+r"\b", frase, re.I) or diario_jarvis._RISERVATO.search(frase):
        return None
    lessico = set(("second brain vault obsidian banca dati mio mia il del al in su a con sul nel le la lo un una "
                   "puoi può potresti riusciresti hai ha è se riesci riesce per la consultazione disposizione accesso vedere guardare consultare disponibile "
                   "aprire raggiungere raggiungibile collegato collegarti connesso leggere note appunti verifica controllare "
                   "sai cosa contiene contenuto panoramica riepilogo riassumi riassunto fammi dammi dimmi mostra mostrami "
                   "trovare cercare cerca trova cerca consultami scritto riguardo per di argomento dove "
                   "can could would you please my is there to have access see view open browse reach able read the notes "
                   "look up at for find search check about what do i wrote did write on show me overview summarize summary "
                   "connected available accessible tell give a of from").split())
    parole = re.findall(r"\w+",frase.casefold())
    if not 2 <= len(parole) <= 48:
        return None
    schema = " ".join(p if p in lessico else "[X]" for p in parole)
    token = fornitori.chiave("groq", env)
    if not token:
        return None
    guida = ("Classifica la richiesta al vault. Restituisci solo ACCESSO se chiede se è leggibile, disponibile o collegato, "
             "SINTESI per una panoramica generale, RICERCA per cercare un argomento o ALTRO se ambiguo. "
             "[X] è una parola omessa. Nessun comando operativo.")
    body = {"model":fornitori.MODELLO, "messages":[{"role":"system","content":guida},
            {"role":"user","content":schema}], "reasoning_effort":"low", "max_completion_tokens":256,"temperature":0}
    try:
        r = fornitori.richiesta(fornitori.GROQ+"/chat/completions",token,body,attesa=3)
        scelta = r["choices"][0]["message"]["content"].strip()
        if scelta in {"ACCESSO","SINTESI","RICERCA"}:
            return scelta
    except (OSError,ValueError,TypeError,KeyError,AttributeError,IndexError):
        pass
    return None
