"""Orchestratore Mark 5. Agenti logici, dati locali e nessun canale di invio."""
from decimal import Decimal
from jarvis_vi import ricerca_clienti
import saluto_jarvis
import re
import secrets
import threading
import time

import archivio_locale
import comprensione
import diagnostica
import dialogo_whatsapp
import diario_jarvis
import lingua_jarvis
import profilo_esecutivo as profilo
import sviluppo_clienti as sviluppo
import vi_correzioni
import vi_ripresa

_SCHEMA = ("CREATE TABLE IF NOT EXISTS regole_direzione (ambito TEXT PRIMARY KEY, stile TEXT, data INTEGER)",)
_STILI = {"breve":"email brevi", "call":"chiusura con una proposta di chiamata", "domanda":"chiusura con una domanda aperta"}
_SESSIONI = {}
_LOCK = threading.Lock()
_PROATTIVA = "\n\n💡 Analisi Proattiva Mark 5\n"
_RICHIESTA_MAIL = re.compile(r"^(?:(?:mi |puoi |potresti |mi puoi |vorrei )*)(?:scrivi\w*|prepara\w*|redigi|rivedi|"
                              r"analizza|controlla|migliora|correggi|riscrivi|draft|write|review) "
                              r"(?:(?:una|un|la|questa|l|bozza|di|per|a|an|this|the|mia) )*(?:e mail|mail|email|cold email)\b")


def _memorizza(chiave, stato):
    ora = time.monotonic()
    with _LOCK:
        for t in list(_SESSIONI):
            if _SESSIONI[t][1] <= ora or len(_SESSIONI) >= 60:
                del _SESSIONI[t]
        prefisso = "bozza-" if stato.get("mail") else "regola-" if stato.get("proposta") else ""
        token = prefisso + secrets.token_urlsafe(24)
        _SESSIONI[token] = (chiave, ora + 900, stato)
        return token


def scarta(token):
    """Chiude la proposta in memoria, lasciando intatte le bozze conservate."""
    with _LOCK:
        _SESSIONI.pop(token, None)


def _precedente(chiave, token):
    if not isinstance(token, str):
        return {}
    with _LOCK:
        voce = _SESSIONI.get(token)
        if voce and voce[0] == chiave and voce[1] > time.monotonic():
            del _SESSIONI[token]
            return voce[2]
    return {}


def _stile(db):
    with archivio_locale.connessione(db, _SCHEMA) as c:
        r = c.execute("SELECT stile FROM regole_direzione WHERE ambito='email'").fetchone()
        return r[0] if r and r[0] in _STILI else "domanda"


def _preferenza(comando):
    if not re.match(r"^(?:da ora |d ora in poi |ricorda che |impara che )?(?:preferisco|voglio|usa|scrivi sempre|chiudi sempre)\b", comando):
        return None
    if not re.search(r"\b(?:email|mail|e mail|bozze commerciali)\b", comando):
        return None
    if re.search(r"\b(?:brevi|più corte|concise|più brevi)\b", comando):
        return "breve"
    if re.search(r"\b(?:telefonata|chiamata|call)\b", comando):
        return "call"
    if "domanda aperta" in comando:
        return "domanda"


def _economia(testo):
    def numero(m):
        return Decimal(m.replace(",", "."))
    valori = [numero(n) for n in re.findall(r"(?<![\d.,-])(\d{1,7}(?:[.,]\d{1,2})?)\s*(?:euro\b|€)", testo, re.I)]
    ore = re.findall(r"(?<![\d.,-])(\d{1,4}(?:[.,]\d{1,2})?)\s*(?:ore\b|ora\b|h\b)", testo, re.I)
    if len(valori) != 2 or len(ore) != 1 or not numero(ore[0]) or not re.search(r"\bcost[io]\b", testo, re.I):
        return "Qual è il compenso in euro? Quante ore richiede, incluse le revisioni? Quali sono i costi diretti in euro?"
    if not valori[0] or re.search(r"(?:\d{1,3}[.,]\d{3}|meno \d|-\s*\d|oltre iva|lord[oi]|al mese)", testo, re.I):
        return "Indichi due importi comparabili senza separatori delle migliaia, prima il compenso e poi i costi diretti."
    if not re.search(r"(?:euro|€).*?(?:costi? (?:diretti )?(?:di )?\d|\d[\d,.]*\s*(?:euro|€) (?:di )?cost[io])", testo, re.I):
        return "Mi indichi il compenso e poi i costi diretti in euro, separatamente."
    ricavo, costi = valori
    durata = numero(ore[0])
    margine = ricavo - costi
    def fmt(x):
        return f"{x:.2f}".replace(".", ",")
    base = (f"Compenso {fmt(ricavo)} €, costi diretti {fmt(costi)} €, {ore[0]} ore.\n"
            f"Restano {fmt(margine)} € ({fmt(100*margine/ricavo)}%), pari a {fmt(margine/durata)} €/ora "
            "prima di imposte, costi fissi e compenso del suo lavoro.")
    rischio = ("I costi diretti assorbono tutto il compenso. Riveda prezzo o perimetro prima di accettare."
               if margine <= 0 else
               f"Con due ore di revisioni extra scenderebbe a {fmt(margine/(durata+2))} €/ora. "
               "Definisca quante revisioni sono incluse.")
    return base + _PROATTIVA + rischio


def _revisione(testo):
    rilievi = []
    if re.search(r"\b(?:noi|nostr[aoie]|siamo|offriamo|possiamo|proponiamo|facciamo|team|agenzia|abbiamo)\b", testo, re.I):
        rilievi.append("La bozza parla a nome di un gruppo. Usi «mi occupo di» o «posso aiutarvi» in prima persona.")
    if re.search(r"\b(?:garant\w+|sicuro al|raddopp\w+|scont\w*|imperdibile|imbattibile)\b|100/100", testo, re.I):
        rilievi.append("La promessa è troppo forte. Proponga una misurazione iniziale e un obiettivo verificabile.")
    if "?" not in testo and not re.search(r"\b(?:prenoti|mi indichi|mi scriva|mi faccia sapere|risponda)\b", testo, re.I):
        rilievi.append("Manca un invito all’azione. Chiuda con «Qual è il passaggio che oggi vi richiede più tempo?»")
    if testo.count("?") > 1:
        rilievi.append("Riduca le domande a una sola per facilitare la risposta.")
    if not rilievi:
        rilievi.append("Non ho rilevato plurali aziendali, promesse assolute o un invito all’azione mancante.")
    if re.search(r"\b(?:sito|web|prenotazioni)\b",testo,re.I) and re.search(r"\b(?:manual\w+|ripetitiv\w+|a mano)\b",testo,re.I):
        rilievi.append(_PROATTIVA + "Ha indicato un lavoro manuale. Prima di proporre l’automazione, chieda quante richieste gestiscono ogni settimana.")
    return "\n".join(rilievi)


def _mail(comando, stile, tu=False):
    categoria = vi_ripresa.categoria(comando)
    if categoria == "hotel":
        tema, domanda = "la richiesta di soggiorno dal sito", "Come gestisce oggi le richieste di disponibilità?"
    elif categoria == "ristorante":
        tema, domanda = "la prenotazione dei tavoli", "Come aggiorna la disponibilità quando arriva una prenotazione dal sito?"
    elif categoria == "sito":
        tema, domanda = "il percorso dal sito alla prima richiesta", "Quale servizio vorrebbe far trovare più facilmente sul sito?"
    else:
        return "A chi è destinata la bozza? Quale esigenza ha rilevato e quale passo vuole proporre?"
    if stile == "call":
        domanda = "Ha dieci minuti per parlarne questa settimana?"
    if tu:
        domanda = (domanda.replace("gestisce ", "gestisci ").replace("aggiorna ", "aggiorni ")
                   .replace("vorrebbe ", "vorresti ").replace("Ha dieci ", "Hai dieci "))
    apertura = saluto_jarvis.formula()+", sono Andrea Salardi di AndreaDesign."
    if stile != "breve":
        apertura += " Progetto siti e strumenti su misura per le imprese."
    proposta = f"Posso semplificare {tema}"
    if vi_ripresa.automazione(comando):
        proposta += " e automatizzare le risposte ricorrenti"
    return f"{apertura}\n{proposta}. {domanda}\n\nAndrea Salardi · andreadesign.it"


def gestisci(testo, dati, db, progetto, env, reale, annuncia, ragiona):
    frase = lingua_jarvis.senza_saluto(testo)
    c = comprensione.parole(frase)
    wa = dati.get("canale") == "whatsapp"
    chiave = (str(db), progetto, "whatsapp" if wa else "scrivania")
    token = dati.get("direzione_id")
    prima = _precedente(chiave, token)
    seguito = c in ("più breve","accorciala","rendila più breve","falla più breve","puoi accorciarla",
                    "puoi renderla più breve","rendila più corta","accorcia la bozza")
    ripresa = dialogo_whatsapp.contesto(dati)
    if not wa and not dati.get("_filo") and isinstance(token, str) and token.startswith("bozza-"):
        ripresa = vi_ripresa.consuma(db,"scrivania",vi_ripresa.impronta(token))
    if seguito and not prima and ripresa:
        prima = {"mail": vi_ripresa.comando(ripresa,progetto)}
    sessione = {"stile": prima["stile"]} if prima.get("stile") else {}

    riferimenti = []
    def componi(comando, stile):
        import fonti_vault as f
        import protocollo_azienda
        tu = False
        if env.get("JARVIS_BANCA_PRIORITARIA")=="1":
            tu, fonti = f.tenta(lambda: protocollo_azienda.stile(f.radice(env), comando))
            riferimenti.extend(fonti)
        return _mail(comando, stile, tu)

    def risultato(dominio, agenti, breve, corpo="", **stato):
        diagnostica.segna(intento=dominio, strumento=" → ".join(agenti), fallback="")
        if corpo and ("mail" in stato or stato.get("siti") and agenti==["Copywriter"]):
            corpo = vi_correzioni.applica(db, progetto, corpo, "bozza")
            if "mail" in stato:
                corpo = corpo[:1].upper() + corpo[1:]
        extra = {"dominio":dominio, "agenti":agenti}
        if riferimenti:
            extra["riferimenti"] = riferimenti
        if stato.get("creazione") and dialogo_whatsapp.pubblicabile(corpo):
            stato["proposta_pubblica"] = corpo
            dati["_risposta_testuale"] = corpo
            extra["dialogo"] = dialogo_whatsapp.tema("idee", proposta=corpo)
        if stato or sessione:
            extra["direzione_id"] = _memorizza(chiave, dict(sessione, **stato))
        if stato.get("mail"):
            tema = vi_ripresa.bozza(stato["mail"],progetto)
            extra["dialogo"] = dialogo_whatsapp.tema(**tema)
            dati["_bozza"] = corpo
        if stato.get("siti"):
            if agenti == ["Copywriter"]:
                dati["_bozza"] = corpo
            dati["_serie"] = [
                vi_correzioni.applica(db, progetto, s["nome"] + "\n" + s["fonte"] + "\n\n" +
                    sviluppo.bozza(s, stato["incarico"], sessione.get("stile") or _stile(db)), "bozza")
                for s in stato["siti"][:20]
            ]
        if corpo:
            extra.update(pannello="lettura", dati_pannello={"titolo":dominio + " · " + " → ".join(agenti), "testo":corpo})
            if wa:
                breve = breve + "\n\n" + corpo
        return breve, extra

    if c in ("chi sono", "che lavoro faccio", "di cosa mi occupo", "mostrami il mio profilo", "come è organizzata la mia attività",
             "qual è la mia attività", "qual è il mio profilo", "what do i do", "who am i"):
        return risultato("Profilo", ["Direzione"], "Signore, lavora in proprio su web e SEO, gestionali e automazioni, editoria e musica.", profilo.ASSI)
    if c in ("mostrami le regole commerciali","quali sono le regole commerciali","genera la stringa per claude md"):
        valore = sessione.get("stile") or _stile(db)
        return risultato("Formazione", ["Direzione"], "Signore, la regola per le bozze è attiva.",
                         "Scrivi come Andrea Salardi, in prima persona singolare. Preferenza per " + _STILI[valore] + ".")
    if prima.get("proposta") and c in ("sì","si","confermo","salva la regola","ok","no","annulla"):
        if "?" in testo or any(dati.get(k) for k in ("anteprima","promozione_id","proposta_progetto_id","lettura_id")):
            return risultato("Formazione", ["Direzione"], "Non ho salvato la regola.")
        if c in ("no","annulla"):
            return risultato("Formazione", ["Direzione"], "Signore, la preferenza vale solo per questa sessione.")
        with archivio_locale.connessione(db, _SCHEMA) as conn:
            conn.execute("INSERT OR REPLACE INTO regole_direzione VALUES ('email',?,?)", (prima["proposta"], int(time.time())))
        sessione.clear()
        return risultato("Formazione", ["Direzione"], "Signore, ho salvato la preferenza per le bozze commerciali sul Mac.")
    preferenza = _preferenza(c)
    if preferenza and not diario_jarvis._RISERVATO.search(testo) and "?" not in testo and not re.search(r"\b(?:non|senza|invia)\b",c):
        sessione["stile"] = preferenza
        return risultato("Formazione", ["Direzione"], "Signore, applico la preferenza per " + _STILI[preferenza] +
                         " in questa sessione. Vuole salvarla sul Mac?", proposta=preferenza)
    if sessione:
        dati["stile_sessione"] = _memorizza(chiave, sessione)
    if diario_jarvis._RISERVATO.search(testo):
        return None
    incarico = sviluppo.interpreta(frase)
    if incarico:
        incarico = ricerca_clienti.localizza(incarico, frase)
    attesa = ricerca_clienti.leggi(dati.get("dialogo") or {})
    if not attesa and not dati.get("_profilo_wa"):
        attesa = prima.get("target")
    if attesa and not incarico:
        incarico = ricerca_clienti.integra(frase, attesa)
        if incarico:
            dati["_seguito_lavoro"] = True
    if incarico:
        if comprensione.vieta_web(testo) or re.search(r"\b(?:offline|senza rete|senza internet|non cercare)\b", c):
            return risultato("Commerciale", ["Analista"], "Signore, resto offline. Per verificare nuovi candidati servono fonti pubbliche.")
        if not incarico.zona or not incarico.settore or not 1 <= incarico.quanti <= 20:
            dati["_tema_lavoro"] = ricerca_clienti.tema(incarico)
            return risultato("Commerciale", ["Analista"],
                             "Non ho cercato né contattato nessuno. " + ricerca_clienti.riepilogo(incarico),
                             target=incarico)
        if re.search(r"\b(?:senza|non|escludi|esclusi|tranne|soltanto)\b", c):
            return risultato("Commerciale", ["Analista"], "Signore, devo chiarire il filtro richiesto prima di selezionare le aziende.")
        stile = sessione.get("stile") or _stile(db)
        breve, corpo, siti = sviluppo.esegui(incarico, env, reale, stile, annuncia)
        if wa:
            corpo = "\n".join(f"{i}. {sviluppo.fonti._dominio(s['fonte'])}" for i,s in enumerate(siti,1))
            if incarico.pmi and incarico.automazione:
                corpo = "\n".join(f"{i}. {s['nome']} · {sviluppo.fonti._dominio(s['fonte'])} · {sviluppo.idea(s)}"
                                  for i,s in enumerate(siti,1))
            if siti:
                corpo += "\nPuò chiedermi «Mostrami la bozza 1». Verifichi lo storico prima di scrivere."
        agenti = ["Analista","Sviluppo commerciale"] + (["Copywriter"] if siti else [])
        risposta, extra = risultato("Commerciale",agenti,breve,corpo,siti=siti,incarico=incarico)
        extra["candidati"] = len(siti)
        return risposta, extra
    indice = re.fullmatch(r"(?:mostrami |leggi |fammi vedere )?(?:la )?(?:bozza|candidato) (?:numero )?(\d{1,2})",c)
    if indice:
        n = int(indice[1])
        if not 1 <= n <= len(prima.get("siti", [])):
            return risultato("Commerciale", ["Direzione"], "Signore, non ho una ricerca attiva con quel numero.")
        sito = prima["siti"][n-1]
        corpo = sviluppo.bozza(sito, prima["incarico"], sessione.get("stile") or _stile(db))
        return risultato("Commerciale", ["Copywriter"], f"Signore, bozza {n}. Nessun invio.",
                         f"{sito['nome']}\n{sito['fonte']}\n\n{corpo}", siti=prima["siti"], incarico=prima["incarico"])
    if _RICHIESTA_MAIL.match(c):
        revisione = re.match(r"^(?:rivedi|analizza|controlla|migliora|correggi|riscrivi|review)", c)
        if revisione:
            contenuto = re.split(r"[:\n]",frase,maxsplit=1)
            if len(contenuto) < 2 or not contenuto[1].strip():
                return risultato("Testi", ["Copywriter"], "Signore, mi indichi il testo della bozza da revisionare.")
            return risultato("Testi", ["Copywriter","Analista"], "Signore, ho controllato tono, promesse e invito all’azione.", _revisione(contenuto[1]))
        bozza = componi(c, sessione.get("stile") or _stile(db))
        if bozza.startswith("A chi"):
            return risultato("Testi", ["Copywriter"], bozza)
        return risultato("Testi", ["Sviluppo commerciale","Copywriter"], "Signore, ho preparato la bozza. Nessun invio.", bozza, mail=c)
    if seguito and prima.get("mail"):
        return risultato("Testi", ["Copywriter"], "Signore, ecco una versione più breve.", componi(prima["mail"],"breve"), mail=prima["mail"])
    if re.search(r"\b(?:margine|redditività|conviene|resa oraria|quanto mi resta)\b", c) and re.search(r"\b(?:euro|ore|costi|preventivo|compenso)\b|€", frase, re.I):
        testo_analisi = _economia(frase)
        if "\n" not in testo_analisi:
            return risultato("Strategia", ["Analista"], testo_analisi)
        sintesi = testo_analisi if wa else testo_analisi.split("\n")[1]
        return risultato("Strategia", ["Analista"], "Signore, " + sintesi[:1].lower() + sintesi[1:],
                         "" if wa else testo_analisi)
    if prima.get("creazione") and c in ("più breve","accorciala","rendila più breve","ancora uno","un altro","un altra","altre idee"):
        base = prima["creazione"]
        richiesta = base + "\nAdattamento richiesto: " + c
        proposta_precedente = prima.get("proposta_pubblica")
        if proposta_precedente:
            richiesta += "\nTesto precedente da rielaborare: " + proposta_precedente
        proposta = ragiona(richiesta)
        if proposta and prima["ambito"] == "Testi" and re.search(r"\b(?:noi|nostr[aoie]|siamo|offriamo|possiamo|team|agenzia)\b", proposta, re.I):
            proposta = None
        if proposta and "[CERCA_IN_RETE]" not in proposta and "Groq" not in proposta:
            return risultato(prima["ambito"], [prima["agente"]], "Signore, ecco la variante.", proposta,
                             creazione=base, ambito=prima["ambito"], agente=prima["agente"])
        return risultato(prima["ambito"], [prima["agente"]], "Signore, non ho potuto elaborare la variante.")
    dominio = profilo.dominio(frase)
    if dominio in ("Sviluppo","SEO","Musica","Editoria","Testi") and re.match(
            r"^(?:scrivi|genera|proponi|progetta|disegna|definisci|sviluppa|crea|dammi|prepara|suggerisci|draft|design|write)\b", c):
        if re.search(r"\b(?:file|documento|nota|obsidian|appunto|cartella|salva|invia|esegui|modifica|preventivo|email|mail|codice di conferma)\b",c):
            return None
        if not dialogo_whatsapp.pubblicabile(frase) or (progetto and comprensione.parole(progetto) in c):
            return risultato(dominio, ["Direzione"], "Signore, la richiesta resta sul Mac. Quale parte posso trattare come esempio pubblico?")
        if len(frase) < 15:
            return risultato(dominio, ["Direzione"], "Signore, qual è il risultato desiderato e a chi è destinato?")
        testo_generato = ragiona(frase)
        if not testo_generato or "[CERCA_IN_RETE]" in testo_generato or "Groq" in testo_generato:
            return risultato(dominio, ["Direzione"], "Signore, non ho ottenuto una proposta verificabile. Nessun file modificato.")
        if dominio == "Testi":
            testo_generato = re.sub(r"^(?:(?:certo|certamente|ecco)[, ]+)?signore[,!. ]+\s*", "", testo_generato, flags=re.I)
        if dominio == "Testi" and re.search(r"\b(?:noi|nostr[aoie]|siamo|offriamo|possiamo|team|agenzia)\b", testo_generato,re.I):
            return risultato(dominio, ["Copywriter"], "Signore, ho scartato una bozza incoerente con il suo profilo di professionista singolo.")
        ruoli = {"Sviluppo":"Architetto e sviluppatore","SEO":"SEO e GEO","Musica":"Autore","Editoria":"Editor","Testi":"Copywriter"}
        sintesi = "Signore, ecco la proposta da valutare."
        if dominio == "Sviluppo":
            sintesi = "Signore, ecco la proposta tecnica. Il codice non è stato eseguito."
        return risultato(dominio, [ruoli[dominio]], sintesi, testo_generato,
                         creazione=frase, ambito=dominio, agente=ruoli[dominio])
    return None
