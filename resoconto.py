"""Primo ingresso del giorno a Roma. Nessun testo di Mail arriva al modello."""
import saluto_jarvis
import re
import sqlite3
import time
from datetime import datetime
import calendario_jarvis as agenda
import posta_mac
from archivio_locale import connessione

SCHEMA=("CREATE TABLE IF NOT EXISTS avvii_giornalieri(giorno TEXT PRIMARY KEY, ora INTEGER)",)
_ESCLUDI=re.compile(r"newsletter|unsubscribe|disiscriv|annulla (?:l.iscrizione|iscrizione)|view in browser|"
    r"preferenze (?:email|di comunicazione)|offerta (?:speciale|limitata)|codice sconto|% di sconto|"
    r"aggiornamento settimanale|webinar gratuito|digest|promozione esclusiva|ricevi questa (?:e-?mail|comunicazione)",re.I)
_MITTENTE=re.compile(r"no[-_.]?reply|do[-_.]?not[-_.]?reply|newsletter|mailer-daemon|notifications?@|"
                     r"marketing@|noreply|postmaster@|bounce[+@-]|promotions?@",re.I)
_INTENTO=re.compile(r"\b(?:richiest[ae]|preventivo|quotazione|chiedo|chiediamo|vorre[mi]\w*|avremmo bisogno|"
    r"ho bisogno|potre(?:sti|bbe|ste)|puoi|potete|interessat[ioa]|ci servirebbe|mi serve|mi servirebbe|"
    r"non funziona|non riesco|problema|disponibilit[aà]|appuntamento|quanto costa|mi richiami|ci sentiamo|"
    r"looking for|need help|would like|could you|can you|request|quote|estimate|proposal|meeting)\b",re.I)
_LAVORO=re.compile(r"\b(?:preventiv\w*|sito|web|modific\w*|aggiorn\w*|dominio|seo|landing|grafica|"
    r"gestionale|consulenza|assistenza|supporto|progetto|e-?commerce|app|logo|automazion\w*|"
    r"collaborazione|incontro|appuntamento|riunione|bozza|materiale|consegna|contratto|offerta|"
    r"contatto|website|design|software|proposal|quote|estimate|project|meeting|support|changes)\b",re.I)


def cliente(mittente,oggetto,corpo):
    testo=f"{oggetto or ''} {corpo or ''}"
    if not mittente or _ESCLUDI.search(testo) or _MITTENTE.search(mittente):
        return False
    return bool(_INTENTO.search(testo) and _LAVORO.search(testo))


def posta(ora, giorni=7):
    _, indice=posta_mac._archivi()
    with posta_mac._apri(indice) as db:
        caselle=db.execute("SELECT count(*) FROM mailboxes WHERE lower(url) LIKE '%/inbox'").fetchone()[0]
        if not caselle:
            raise OSError("Nessuna casella locale")
        righe=db.execute("""WITH caselle AS (SELECT rowid AS id FROM mailboxes WHERE lower(url) LIKE '%/inbox'),
        inbox AS (SELECT rowid AS id FROM messages WHERE mailbox IN (SELECT id FROM caselle)
        UNION SELECT message_id FROM labels WHERE mailbox_id IN (SELECT id FROM caselle))
        SELECT m.rowid,a.address,s.subject,r.summary,m.date_received FROM inbox i JOIN messages m ON m.rowid=i.id
        LEFT JOIN addresses a ON a.rowid=m.sender LEFT JOIN subjects s ON s.rowid=m.subject
        LEFT JOIN summaries r ON r.rowid=m.summary
        WHERE m.deleted=0 AND m.read=0 AND m.date_received BETWEEN ? AND ? ORDER BY m.date_received DESC""",
        (ora-86400*giorni,ora)).fetchall()
    return caselle, len(righe), [r for r in righe if cliente(*r[1:4])]


def messaggi(ora):
    try:
        caselle,n,richieste=posta(ora)
    except (OSError,sqlite3.Error):
        return "Non riesco a verificare la posta.", ["Mail non accessibile."]
    frase=(f"Ho individuato {len(richieste)} possibili richieste di clienti da leggere." if len(richieste)>1
           else "C’è una possibile richiesta di un cliente da leggere." if richieste else
           "Non ho individuato richieste di clienti tra i messaggi non letti degli ultimi sette giorni.")
    righe=[f"Mail sul Mac · {caselle} caselle in arrivo · {n} non lette in 7 giorni · copia locale",
           "Filtro su mittente, oggetto e anteprima. Le newsletter sono escluse."]
    for _,da,oggetto,_,ts in richieste[:12]:
        righe.append(f"{datetime.fromtimestamp(ts,agenda.ROMA):%d/%m %H:%M} · {da[:100]} · {(oggetto or 'senza oggetto')[:170]}")
    return frase,righe


def appuntamenti(ora):
    esito=agenda.consulta(*agenda.intervallo("oggi",ora)) if agenda.APP.is_dir() else {}
    if esito.get("stato")!="ok":
        errore={"permesso":"Manca il permesso di lettura del calendario.", "account":"Il calendario principale non è visibile."}
        return errore.get(esito.get("stato"),"L’agenda non è verificabile."),["Agenda non verificata."]
    parziale=esito.get("principale") is False
    eventi=[e for e in esito["eventi"] if e["fine"]>ora.timestamp()]
    dettagli=[f"Calendari locali · {esito.get('calendari','profilo configurato')}"]
    if esito.get("principale"):
        dettagli.append("Google · calendario principale incluso, tramite Calendario sul Mac")
    for e in eventi[:12]:
        orario="Tutto il giorno" if e["tuttoIlGiorno"] else datetime.fromtimestamp(e["inizio"],agenda.ROMA).strftime("%H:%M")
        dettagli.append(f"{orario} · {e['titolo'][:130]}")
    prossimi=[e for e in eventi if not e["tuttoIlGiorno"] and e["inizio"]>=ora.timestamp()]
    frase=f"Appuntamenti ancora in agenda oggi, {len(eventi)}." if eventi else "Non vedo altri impegni oggi nei calendari consultati."
    from jarvis_vi.regole import parlato
    if parlato():
        frase=("Oggi resta un appuntamento." if len(eventi)==1 else
               f"Oggi restano {len(eventi)} appuntamenti." if eventi else
               "Per il resto della giornata l’agenda sul Mac è libera.")
    if prossimi:
        frase+=" Il prossimo è alle "+datetime.fromtimestamp(prossimi[0]["inizio"],agenda.ROMA).strftime("%H:%M")+"."
    if parziale:
        frase+=" Non ho potuto verificare il calendario principale."
    return frase,dettagli


def macchina(kernel):
    import psutil
    m=kernel.telemetria.ultime() if kernel else {}
    if not m:
        ram=psutil.virtual_memory()
        disco=psutil.disk_usage("/")
        m={"cpu_pct":psutil.cpu_percent(interval=.25),"ram_disponibile_pct":100*ram.available/ram.total,
           "disco_libero_pct":100*disco.free/disco.total}
    cpu,ram,disco=(m[k] for k in ("cpu_pct","ram_disponibile_pct","disco_libero_pct"))
    avvisi=[x for x,v in [("processore molto occupato",cpu>90),("poca memoria disponibile",ram<10),
                           ("poco spazio libero",disco<10)] if v]
    return ("Sul computer rilevo "+", ".join(avvisi)+"." if avvisi else "Processore, memoria e disco sono nella norma.",
            [f"CPU {cpu:.0f}% · memoria disponibile {ram:.0f}% · disco libero {disco:.0f}%"])


def prepara(servizi,kernel,*,solo_posta=False,adesso=None,commerciale=None):
    ora=adesso or datetime.now(agenda.ROMA)
    voci=[]
    def sezione(nome,risultato):
        frase,righe=risultato
        voci.append({"nome":nome,"valore":frase+"\n"+"\n".join(righe)})
        return frase
    parti=["Signore,"]
    if not solo_posta:
        nomi={"Cervello":"conversazione","WhatsApp":"messaggi sul telefono","Telegram":"secondo canale di messaggistica",
              "Obsidian":"archivio degli appunti","Posta":"posta","Sentinella":"sentinella"}
        attivi=[nomi.get(s["nome"],s["nome"]) for s in servizi if s["ok"]]
        inattivi=[nomi.get(s["nome"],s["nome"]) for s in servizi if not s["ok"]]
        if attivi:
            parti.append("servizi disponibili o configurati, "+", ".join(attivi)+".")
        if inattivi:
            parti.append("Da verificare, "+", ".join(inattivi)+".")
        voci.extend({"nome":s["nome"],"valore":s["nota"]} for s in servizi)
        try:
            parti.append(sezione("Mac",macchina(kernel)))
        except (OSError,ImportError,KeyError,AttributeError,TypeError):
            parti.append("Non ho misure affidabili sul computer.")
        parti.append(sezione("Agenda",appuntamenti(ora)))
        if commerciale:
            parti.append(sezione("CRM",commerciale))
    parti.append(sezione("Posta",messaggi(ora.timestamp())))
    return " ".join(parti),{"pannello":"diagnostica","dati_pannello":{"titolo":f"Resoconto · {ora:%d/%m/%Y}","voci":voci}}


def primo(db,crea,adesso=None):
    ora=adesso or datetime.now(agenda.ROMA)
    giorno=ora.date().isoformat()
    with connessione(db,SCHEMA) as c:
        if c.execute("SELECT 1 FROM avvii_giornalieri WHERE giorno=?",(giorno,)).fetchone():
            return {}
    risposta,extra=crea()
    with connessione(db,SCHEMA) as c:
        if not c.execute("INSERT OR IGNORE INTO avvii_giornalieri VALUES (?,?)",(giorno,int(ora.timestamp()))).rowcount:
            return {}
    if risposta.startswith("Signore,"):
        risposta = saluto_jarvis.formula(ora)+", "+risposta
    return {"reply":risposta,**extra}
