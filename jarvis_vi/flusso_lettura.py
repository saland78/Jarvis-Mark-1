"""Sintesi progressiva in memoria, una sola consegna Opus per lettura."""

import hashlib
import json
import re
import sqlite3
import time

import canale_whatsapp as wa
import vi_ripresa
from archivio_locale import connessione
from . import archivio_bozze, conferma_whatsapp, letture_integrali as lib
from . import bollettino, posta_whatsapp

_SCHEMA = ("""CREATE TABLE IF NOT EXISTS parti_vocali_wa(
 ingresso TEXT, parte INTEGER, totale INTEGER, ora INTEGER, durata_ms INTEGER,
 sintesi_ms INTEGER, opus_ms INTEGER, upload_ms INTEGER, invio_ms INTEGER,
 trascorsi_ms INTEGER, campioni INTEGER, pcm TEXT, ogg TEXT, ricevuta TEXT,
 PRIMARY KEY(ingresso,parte))""",
    """CREATE TABLE IF NOT EXISTS fasi_letture_wa(
    ingresso TEXT PRIMARY KEY, ora INTEGER, fonte_ms INTEGER, prepara_ms INTEGER)""",)
_STOP = re.compile(r"(?:jarvis )?(?:ferma|fermati|interrompi|basta|stop|smetti)(?: pure| di leggere| la lettura| il vocale)?$")


class Controllo:
    def __init__(self):
        self.hash = hashlib.sha256()
        self.campioni = 0

    def update(self, pcm):
        self.hash.update(pcm)
        self.campioni += len(pcm)//2


def _audio(testo, controllo):
    tempi = {}
    audio = wa._codifica(testo, tempi, time.perf_counter(), controllo=controllo)
    return audio, tempi, controllo.hash.hexdigest(), controllo.campioni


def _misura(db, ingresso, parte, totale, inizio, risultato):
    audio, t, pcm, campioni = risultato
    with connessione(db, _SCHEMA) as c:
        c.execute("DELETE FROM parti_vocali_wa WHERE ora<?",(time.time()-7*86400,))
        c.execute("INSERT INTO parti_vocali_wa VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                  (ingresso, parte, totale, int(time.time()), t["durata_ms"], t["sintesi_ms"],
                   t["opus_ms"],t["upload_ms"],t["invio_ms"],round(1000*(time.perf_counter()-inizio)),
                   campioni,pcm,hashlib.sha256(audio).hexdigest(),t["impronta"]))


def _fermati(db, numero, ingresso):
    with connessione(db, ()) as c:
        for r in c.execute("select id,dati from ingressi_wa where esito='in coda' and rowid>(select rowid from ingressi_wa where id=?) order by ora,rowid",(ingresso,)):
            m=json.loads(r["dati"])
            if (m.get("from")==numero and not m.get("inoltrato") and not m.get("in_risposta_a") and m.get("type")=="text"
                    and _STOP.fullmatch(lib.mail.norm(m["text"]["body"]))):
                c.execute("update ingressi_wa set esito='interruzione lettura',dati=NULL where id=?",(r["id"],))
                return True
    return False


def _ricorda(db,profilo,ingresso,fonte,uscite):
    if fonte["tipo"]=="mail":
        m=bollettino.Mail(fonte["id"],fonte["mittente"],fonte["oggetto"],"",fonte["ora"],3)
        k=posta_whatsapp.impronta(m)
        stato=dict(lista=[k],scelta=0,controlli=[],pagina=0,riferimenti={k:m.ident},periodo="in arrivo",parti=uscite)
        posta_whatsapp.registra(db,profilo,ingresso,uscite[-1],stato)
    with archivio_bozze.sessione(db,profilo,"whatsapp",copia=True) as ar:
        stato = {"fonte":fonte,"ora":time.time(),"uscite":uscite}
        recenti = ar.mem.get("letture_recenti",{})
        recenti = {tipo:voce for tipo,voce in recenti.items() if time.time()-voce["ora"]<=900}
        recenti[fonte["tipo"]] = stato
        recenti[lib.categoria(fonte)] = stato
        ar.mem.update(topic="lettura",last_tool=fonte["tipo"],lettura_attiva=stato,letture_recenti=recenti)


def esegui(env,db,ingresso,profilo,numero,cfg,richiesta,riservata):
    fonte, fine = richiesta
    avvio = time.perf_counter()
    interrotta = False
    def consenti():
        nonlocal interrotta
        if (interrotta or riservata or numero != cfg.get("numero")
                or profilo != vi_ripresa.impronta(cfg["mittente"],numero) or not lib.consentita(profilo,fonte)):
            return False
        if conferma_whatsapp.modalita(cfg,numero)!="automatica" or wa.formato("",True,cfg,time.time())!="testo":
            return False
        interrotta = _fermati(db,numero,ingresso)
        return not interrotta

    def avviso(testo):
        if conferma_whatsapp.modalita(cfg,numero)!="automatica":
            return "scartato"
        return wa.invia(testo,True,cfg,risposta_a=numero)

    uscite = []
    try:
        if not consenti():
            return avviso("Ho fermato la lettura.")
        t_estrazione = time.perf_counter()
        originale = lib.originale(env,fonte)
        t_preparazione = time.perf_counter()
        fonte = dict(fonte, firma=lib.firma(originale))
        testo = lib.prepara(originale,fonte)
        visivo = lib.categoria(fonte) in ("foto","pdf")
        if fine:
            ultima = list(lib.voce_locale._frasi(testo))[-1]
            parti = lib.dividi(ultima,visivo=True) if visivo and len(ultima)>395 else [ultima]
        else:
            parti = lib.dividi(testo,visivo=visivo)
        try:
            t_preparato = time.perf_counter()
            with connessione(db,_SCHEMA) as c:
                c.execute("DELETE FROM fasi_letture_wa WHERE ora<?",(time.time()-7*86400,))
                c.execute("INSERT OR REPLACE INTO fasi_letture_wa VALUES (?,?,?,?)",(
                    ingresso,int(time.time()),round((t_preparazione-t_estrazione)*1000),
                    round((t_preparato-t_preparazione)*1000)))
        except (OSError,sqlite3.Error):
            print("Fasi lettura non disponibili",flush=True)
        # Ogni blocco attraversa lo stesso sintetizzatore locale. Una sola
        # codifica evita silenzi di raccordo e troncamenti fra flussi Opus.
        controllo = Controllo()
        inizio = time.perf_counter()
        pcm = bytearray()
        for parte in parti:
            if not consenti():
                return avviso("Ho fermato la lettura.")
            blocco = lib.voce_locale.pcm_whatsapp(parte, lettura=True)
            if not blocco or len(blocco)%2:
                raise ValueError("Sintesi incompleta")
            pcm.extend(blocco)
        tempi = {}
        audio = wa._codifica("",tempi,inizio,controllo=controllo,campioni=pcm)
        if len(audio)>16000000:
            return avviso("La lettura supera il limite di un vocale. Vuoi il file originale?")
        msg={"messaging_product":"whatsapp","to":numero,"recipient_type":"individual"}
        with wa._trasporto("vocale"):
            esito = wa._consegna(cfg,msg,"vocale"," ".join(parti),True,"automatica",numero,
                                 tempi,audio,consenti=consenti)
        if esito!="accettato vocale":
            if esito=="esito incerto":return esito
            return avviso("Ho fermato la lettura." if interrotta else "Non sono riuscito a consegnare il vocale.")
        uscite.append(tempi["impronta"])
        try:
            _misura(db,ingresso,1,1,avvio,(audio,tempi,controllo.hash.hexdigest(),controllo.campioni))
        except (OSError,sqlite3.Error,KeyError):
            print("Misura lettura non disponibile",flush=True)
    except lib.LetturaNonDisponibile as errore:
        return avviso(str(errore))
    except lib.voce_scelta.TestoNonPronunciabile:
        return avviso("Ho trovato il testo, ma non riesco a renderlo per intero con la voce italiana.")
    except Exception as errore:
        print("Lettura personale interrotta",type(errore).__name__,flush=True)
        return avviso("La lettura si è interrotta. Controlla l’ultima parte ricevuta." if uscite else
                      "Non riesco a verificare la lettura completa. Controlla l’originale sul Mac.")
    try:
        _ricorda(db,profilo,ingresso,fonte,uscite)
    except (OSError,sqlite3.Error):
        print("Ripresa lettura non disponibile",flush=True)
    return "accettato vocale"
