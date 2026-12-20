"""Risposte dettate nella chat personale. Anteprime in RAM, monouso e per profilo."""
import hashlib
import re
import secrets
import sqlite3
import time
from threading import Lock, Timer
import diario_jarvis
import lingua_jarvis
from . import dettatura_posta_wa as libera
from . import invii, regole, posta_whatsapp as posta, lettura_posta_wa as lettura
from .allegati_wa import nome_visibile

_lock = Lock()
_attese = {}
_DETTA = re.compile(r"^(?:puoi\s+|per favore\s+)?(?:rispondi(?:gli|le)?(?:\s+(?:a questa (?:e-?mail|mail)|alla (?:e-?mail|mail)|al mittente))?(?:\s+(?:cos[iì]|dicendo|con questo testo))?|"
                    r"(?:ti )?detto (?:la |una )?risposta|(?:scrivi|prepara|correggi|riscrivi) (?:la |una )?risposta(?: (?:alla (?:e-?mail|mail)|cos[iì]))?)\b[\s:,.!–-]*(.*)$",re.I|re.S)
# Corrispondenza dell'intero messaggio originale, prima di normalizzazioni o saluti.
_INVIA = re.compile(
    r"(?:(?:jarvis|ok|s[iì]|va bene|per favore)[, ]+){0,2}"
    r"(?:(?:manda|mandala|invia|inviala|spedisci|spediscila|puoi (?:mandare|inviare|spedire))"
    r"(?: pure)?(?: (?:la (?:mail|bozza|risposta)|l['’]e-?mail|il messaggio))?"
    r"|(?:ti )?confermo(?:,? (?:l['’]?)?invio|,? (?:invia|manda|inviala|mandala))"
    r"|(?:procedi|vai) con l['’]invio|autorizzo l['’]invio)"
    r"(?:,? (?:adesso|ora|subito|pure|grazie|per favore))?[.!]?",re.I)


def comando(testo):
    frase=" ".join(testo.strip().split())
    if _INVIA.fullmatch(frase):
        return "invio"
    if re.fullmatch("apri sul mac[.!]?",frase,re.I):
        return "mac"


_ANNULLA = {"annulla bozza","annulla la bozza","annulla risposta","annulla la risposta","annulla invio","non inviare","non inviarla","annulla"}

def _ritira(profilo, codice=None):
    with _lock:
        d = _attese.get(profilo)
        if d and (codice is None or d["codice"]==codice):
            return _attese.pop(profilo)

def pubblicata(profilo, d, uscita, testo):
    if not uscita or not secrets.compare_digest(d["anteprima"], hashlib.sha256(testo.encode()).digest()):
        return
    d.update(uscita=uscita, pubblicata=time.time())
    with _lock:
        _attese[profilo] = d
    timer=Timer(max(0,d["scade"]-time.monotonic()),_ritira,(profilo,d["codice"]))
    timer.daemon=True
    timer.start()

def _esito(s,stato=None):
    frase,extra=posta._esito(s,stato)
    extra["_privata_wa"]=True
    return frase,extra

def _valida(stato):
    if stato.get("diretta"):
        from types import SimpleNamespace
        if not invii._EMAIL.fullmatch(stato["a"]):
            return
        return SimpleNamespace(mittente=stato["a"],oggetto=stato["oggetto"],anteprima="")
    pos=stato.get("scelta")
    if pos is None:
        return
    k=stato["lista"][pos]
    m=posta.ritrova(stato,k)
    if not m or lettura.riservato(m) or not invii._EMAIL.fullmatch(m.mittente):
        return
    if regole.piano().solo_urgenti and not any(posta.impronta(x)==k and x.livello==0 for x in posta.bollettino.non_lette()):
        return
    if re.search(r"(?i)^(?:no[._-]?reply|do[._-]?not[._-]?reply|mailer-daemon|postmaster)@",m.mittente):
        return
    return m

def _stato_bozza(stato):
    # La raccolta termina per qualsiasi ingresso, anche se il dettato arriva scritto.
    return {k:v for k,v in stato.items() if k!="dettatura_fino"}


def _pdf(nome):
    from pathlib import Path
    import base64
    cartella=Path(__file__).resolve().parents[1]/"Allegati"
    if cartella.is_symlink() or not re.fullmatch(r"[\w][\w .()-]{0,100}\.pdf",nome,re.I):
        raise ValueError("Nome non valido")
    p=cartella/nome
    if p.is_symlink() or not p.is_file() or p.stat().st_size>8*1024*1024:
        raise ValueError("File non disponibile")
    raw=p.read_bytes()
    if not raw.startswith(b"%PDF-"):
        raise ValueError("PDF non valido")
    return dict(nome=nome,mime="application/pdf",base64=base64.b64encode(raw).decode())


def _prepara(env,stato,corpo,allegato=None):
    from .decisione_posta import senza_comando
    if not stato.get("diretta"):
        corpo=senza_comando(corpo)
    stato=dict(stato)
    nome=stato.pop("pdf_locale",None)
    if nome and not allegato:
        allegato=_pdf(nome)
    stato=_stato_bozza(stato)
    if not corpo.strip() or len(corpo)>2500 or diario_jarvis._RISERVATO.search(corpo):
        return _esito("Testo assente, troppo lungo o riservato. Nessun invio.")
    if "invio email" in regole.piano().blocchi:
        return _esito("Invio sospeso dalle regole personali.")
    m=_valida(stato)
    if not m:
        return _esito("Selezioni una mail disponibile con un mittente a cui è possibile rispondere.")
    titolo=re.sub(r"^(?:re|r|rif)\s*:\s*","",m.oggetto,flags=re.I)
    sportello=invii.locale(env)
    oggetto=m.oggetto if stato.get("diretta") else "Re: "+titolo
    dati=sportello._verifica_email(dict(a=invii._testo(m.mittente),oggetto=invii._testo(oggetto),corpo=invii._testo(corpo,True)))
    from .etichette_allegati import etichetta, nomi_per_invio
    descrizione="Nessun allegato"
    etichette=[]
    files=[]
    if allegato:
        files=allegato if isinstance(allegato,list) else [allegato]
        etichette=[etichetta(f) for f in files]
        pronti=nomi_per_invio(files,etichette)
        dati["allegati"]=pronti
        righe=[]
        for i,(originale,pronto,etichetta_file) in enumerate(zip(files,pronti,etichette),1):
            nome=nome_visibile(pronto)
            if originale.get("nome")!=pronto["nome"]:
                nome+=" (da "+nome_visibile(originale)+")"
            righe.append(f"{i}. {nome} · {etichetta_file}")
        descrizione="Allegati\n"+"\n".join(righe)
    sportello._prenota(dati,False)
    codice=secrets.token_hex(16)  # Identifica solo il timer locale.
    # Segnala un possibile scambio di destinatario senza riscrivere il dettato.
    parole = lettura.parole(corpo) - {"grazie","buongi","cordia","saluti","andrea","buonas","questa","questo","vorrei","riguar","suo","sua","alla","per","delle","della","dalla","nella"}
    avviso = ""
    if not stato.get("diretta") and len(parole)>=4 and not parole.intersection(lettura.parole(m.oggetto+" "+m.anteprima)):
        avviso = "Verifichi il destinatario. Il dettato potrebbe riguardare un altro argomento.\n"
    testo=(f"Bozza email · nessun invio\n{avviso}Da {dati['da']}\nA {dati['a']}\nOggetto · {dati['oggetto']}\n"
           f"\n{dati['corpo']}\n\nFine della bozza. {descrizione}. Nessun destinatario in copia.\n"
           "Per spedire, scriva o dica «invia» qui in chat. La conferma vale 5 minuti. La bozza resta salvata.\n"
           "Per scartarla dica «annulla».")
    if len(testo)>3600 or diario_jarvis._RISERVATO.search(testo):
        return _esito("Anteprima non pubblicabile. Verifichi la risposta sul Mac.")
    _,extra=_esito(testo,dict(lista=[],scelta=None) if stato.get("diretta") else stato)
    extra["_anteprima_wa"]=dict(codice=codice,dati=dati,stato=stato,impronta=invii._impronta(dati),
        etichette=etichette,file_originali=files,compatibili=set(),scade=time.monotonic()+300,creata=time.time(),anteprima=hashlib.sha256(testo.encode()).digest())
    return testo,extra

def _pertinente(db,profilo,d,citazione,ora):
    # La conferma deve seguire la consegna Meta, anche con messaggi arrivati fuori ordine.
    with posta.connessione(db,()) as con:
        # Una foto o un documento in coda può cambiare l'anteprima.
        if con.execute("""SELECT 1 FROM ingressi_wa WHERE esito='in coda'
            AND json_extract(dati,'$.type')='document' LIMIT 1""").fetchone():
            return False
        r=con.execute("""SELECT p.ingresso FROM vi_posta_wa p
            JOIN ricevute_wa r ON r.id=p.uscita
            WHERE p.profilo=? AND p.uscita=? AND r.esito IN ('delivered','read')
            AND r.ora<=? LIMIT 1""",(profilo,d["uscita"],ora)).fetchone()
        if not r:
            return False
        ids=d.get("file_wa",[])
        if len(ids)!=len(d["dati"].get("allegati",[])):
            return False
        for ident in ids:
            if not con.execute("SELECT 1 FROM ricevute_wa WHERE id=? AND esito IN ('delivered','read') AND ora<=?",(ident,ora)).fetchone():
                return False
        if citazione:
            return secrets.compare_digest(citazione,d["uscita"])
        turni=list(con.execute("""SELECT id FROM ingressi_wa
            WHERE (ora,rowid) >= (SELECT ora,rowid FROM ingressi_wa WHERE id=?)
            AND esito NOT IN ('in coda','lettura','invio','ignorato') ORDER BY ora,rowid""",(r[0],)))
        return bool(turni and turni[0][0]==r[0] and
                    all(t[0] in d["compatibili"] for t in turni[1:]))



def pronuncia_esito(frase):
    frase=frase.replace("Oggetto Re: ","Oggetto, risposta a ")
    frase=re.sub(r"(?i)\.pdf\.", " in formato PDF.",frase)
    return frase.replace("-SMTP"," SMTP")


def _conferma(env,db,profilo,modo,citazione,ora):
    with _lock:
        d=_attese.get(profilo)
    if not d or d["scade"]<=time.monotonic():
        return _esito("Non ci sono bozze attive. Nessun invio.")
    if (not int(d["pubblicata"]) < ora <= d["creata"]+300
            or not _pertinente(db,profilo,d,citazione,ora)):
        return _esito("Non posso collegare la conferma alla bozza. Nessun invio. Controlli la bozza. Se nel frattempo ha cambiato argomento, confermi rispondendo direttamente all’anteprima.")
    if _ritira(profilo,d["codice"]) is not d:
        return _esito("La bozza è cambiata o è scaduta. Nessun invio.")
    with regole.turno():
        if "invio email" in regole.piano().blocchi:
            return _esito("Invio sospeso dalle regole personali.")
        m=_valida(d["stato"])
        dati=d["dati"]
        if (not m or m.mittente!=dati["a"] or time.monotonic()>=d["scade"]
                or not secrets.compare_digest(invii._impronta(dati), d["impronta"])):
            return _esito("Il messaggio originale non è più verificabile. Nessun invio.")
        remoto=modo=="invio"
        if dati.get("allegati") and not remoto:
            return _esito("Con allegato serve la conferma in WhatsApp. Nessun invio.")
        risultato=invii.locale(env)._conferma(dati,riscontro=d["impronta"] if remoto else None)
        frase,extra=_esito(risultato["messaggio"],None if d["stato"].get("diretta") else d["stato"])
        if risultato["stato"] in ("smtp_accettata","smtp_senza_copia","accettata"):
            if d["etichette"]:
                frase=frase.rstrip(".")+" Contenuto: "+", ".join(d["etichette"])+"."
            if not regole.piano().riservata:
                extra["_annuncio_mail"]=True
        return frase,extra

def gestisci(env,db,profilo,testo,*,vocale,citazione,ora,inoltrato,voce_verificata=False):
    # Solo dal ricevitore autenticato, mai dalla pagina, dal modello o da testo di terzi.
    modo=comando(testo)
    frase=lingua_jarvis.senza_saluto(testo).strip()
    c=lettura.norm(frase)
    dettato=_DETTA.match(frase)
    with _lock:
        pendente=profilo in _attese
    from . import composizione_wa
    nuovo=composizione_wa.gestisci(env,profilo,testo.strip(),vocale,citazione,inoltrato)
    if nuovo is not None:
        return nuovo
    if modo:
        if inoltrato:
            return _esito("Un inoltro non autorizza la spedizione. Nessun invio.")
        if vocale and not voce_verificata:
            with _lock:
                attiva=_attese.get(profilo)
            if attiva and not citazione and modo=="invio":
                risposta,extra=_esito("Non ho riconosciuto con certezza la conferma. Nessun invio. Verifica l’anteprima e scrivi «invia» qui.")
                extra["_mail_turno_compatibile"]=attiva["codice"]
                return risposta,extra
            return _esito("Non ho riconosciuto la conferma. Nessun invio. Verifica la bozza sul Mac.")
        return _conferma(env,db,profilo,modo,citazione,ora)
    if c.startswith(("confermo invio ","apri sul mac ")) and not pendente:
        return _esito("Nessuna bozza attiva. Nessun invio.")
    if c in _ANNULLA and (pendente or "bozza" in c or "risposta" in c):
        scartata=_ritira(profilo)
        return _esito("Bozza annullata. Nessun invio." if scartata else "Non ci sono bozze di risposta attive. Nessun invio.")
    if pendente and ((vocale and libera.assenso_vocale(c)) or c in ("si","ok","va bene","confermo","procedi","invia","inviala","manda","mandala")
                      or (not vocale and re.match(r"^(?:conferm|invia|manda|spedisc)",c))):
        return _esito("Nessun invio. Per confermare, risponda all’anteprima dicendo o scrivendo «invia».")
    intento=libera.richiesta(c)
    if not (intento or dettato or vocale or pendente):
        return
    stato,attiva=posta.precedente(db,profilo,citazione)
    attesa=attiva and stato.get("dettatura_fino",0)>time.time()
    with _lock:
        d=_attese.get(profilo)
        correzione=bool(d and citazione and citazione==d["uscita"])
    if correzione:
        stato=d["stato"]
    if inoltrato and (attesa or correzione or dettato or intento):
        return _esito("Un inoltro non può diventare una risposta. Nessun invio.")
    if attesa and c in _ANNULLA:
        return _esito("Dettatura annullata. Nessun invio.")
    if (attesa or correzione or (attiva and stato.get("scelta") is not None)) and libera.solo_istruzione(c):
        m=_valida(stato)
        if not m:
            return _esito("Non posso verificare la mail selezionata. Nessun invio.")
        _ritira(profilo)
        return _esito(*libera.invita(stato,m))
    if vocale and attesa and libera.assenso_vocale(c):
        return _esito("Non ho ancora il testo della risposta. Detti il contenuto della mail.",stato)
    if vocale and (attesa or correzione):
        # Il vocale è contenuto letterale, inclusi saluti e parole che sembrano comandi.
        _ritira(profilo)
        return _prepara(env,stato,testo.strip(),d.get("file_originali",d["dati"].get("allegati")) if correzione else None)
    if intento and (libera.personale(c) or invii._EMAIL.search(frase)) and not re.search(r"\b(?:cosi|dicendo|con questo testo)\b",c):
        _ritira(profilo)
        scelta=libera.dalla_casella(env,frase)
        m=_valida(scelta) if scelta else None
        if not m:
            return _esito("Non trovo una sola mail corrispondente. Qual è l’oggetto della mail a cui vuole rispondere?")
        avviso,scelta=libera.invita(scelta,m)
        richiesta=re.search(r"(?i)\ballega(?: anche)?(?: il file)? +(.+?\.pdf)[.! ]*$",frase)
        if richiesta:
            nome=richiesta[1]
            _pdf(nome)
            scelta["pdf_locale"]=nome
            avviso+=" Allegato previsto "+nome+"."
        return _esito(avviso,scelta)
    if pendente and d and d["stato"].get("diretta") and not citazione and not inoltrato and not intento and not dettato:
        if not re.match(r"^(?:correggi|cambia|modifica|riscrivi|aggiungi|sostituisci)\b",c):
            if _ritira(profilo,d["codice"]) is not d:
                return _esito("Bozza scaduta. Nessun invio.")
            s=composizione_wa._da_bozza(d)
            from .decisione_posta import senza_comando
            if testo.strip().endswith("?") or re.match(r"^(?:che tempo|quanto|cerca|mostra|quando|chi |come |dove |perche |quali |qual e |leggi|ricorda|meteo|aggiornami|briefing)",c):
                composizione_wa._salva(profilo,s)
                return
            s["frammento"]=senza_comando(testo)
            return composizione_wa._passo(env,profilo,s)
    if pendente and vocale and not dettato and not intento and not re.match(
            r"^(?:correggi|cambia|modifica|riscrivi|aggiungi|sostituisci)\b", c):
        # Non invalidare la bozza, né inoltrare contenuti privati al dialogo generico.
        return _esito("La bozza è ancora in attesa. Per cambiarla risponda all’anteprima con il testo completo. Per inviarla risponda alla bozza dicendo o scrivendo «invia».")
    if pendente:
        _ritira(profilo)
        if re.match(r"^(?:correggi|cambia|modifica|riscrivi|aggiungi|sostituisci)\b",c) and not dettato:
            m=_valida(stato) if attiva else None
            if m:
                return _esito(*libera.invita(stato,m))
            return _esito("Ho ritirato l’anteprima. Quale mail vuole riprendere?")
    if vocale and citazione and attiva and stato.get("scelta") is not None and libera.assenso_vocale(c):
        return _esito("Nessun invio. Serve una bozza attiva.")
    if not attiva or stato.get("scelta") is None:
        if dettato and re.search(r"\b(?:mail|email|mittente|detto|cosi|dettare)\b",c):
            return _esito("A quale mail vuole rispondere? Mi indichi la mail da riprendere.")
        return
    # Anche una nota vocale in risposta alla lettura della mail è una dettatura.
    if vocale and citazione and not dettato and not intento and not c.startswith(
            ("chi ","di cosa ","quale ","quando ","quanto ","come ","cosa ","legg","riassum")):
        return _prepara(env,stato,testo.strip())
    if not (intento or dettato):
        return
    if not dettato and not re.search(r"\b(?:rispond\w*|replic\w*|dett\w*|mittente|mail|email|risposta|digli|dille|scrivigli|scrivile)\b", c):
        return
    if not dettato and re.search(r"\b(?:cliente|fattura|preventivo|progetto|whatsapp|analisi|promemoria|post|sito|contratto)\b",c) and not re.search(r"\b(?:rispond\w*|mittente|questa mail|dett\w*)\b",c):
        return
    corpo=dettato[1].strip() if dettato else libera.diretto(frase)
    if not corpo:
        m=_valida(stato)
        if not m:
            return _esito("Non posso più verificare la mail selezionata. Nessun invio.")
        return _esito(*libera.invita(stato,m))
    if re.match(r"(?i)^(?:a |alla |al |confermo|invia|manda|senza conferma|annulla|non inviare)",corpo):
        return _esito("Controlli il destinatario. Può dettare il testo rispondendo alla lettura della mail.",stato)
    return _prepara(env,stato,corpo)

from .composizione_wa import documento
