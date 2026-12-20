"""Webhook separato dalla scrivania. Accetta solo gli eventi firmati del mittente personale."""
import hashlib
import hmac
import json
import re
import secrets
import sqlite3
import tunnel_whatsapp
import rinnovo_whatsapp
import threading
import time
from urllib.error import HTTPError
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit, urlencode
from urllib.request import Request, build_opener

import audio_bilingue
import pause_vocali
import promemoria_wa
import eta_lettori
import canale_whatsapp as wa
import dialogo_whatsapp
import vi_ripresa
import vi_dialoghi
import normalizzazione_voce
import lingua_jarvis
import diario_jarvis as diario
from archivio_locale import connessione
from collega_ricezione import BASE, APP
from configura_servizi import leggi, salva, modifica_whatsapp
from fornitori import richiesta, _Diretto

SCHEMA = ("""CREATE TABLE IF NOT EXISTS tempi_vocali_wa(
             id TEXT PRIMARY KEY, ora INTEGER, ingresso_ms INTEGER, elaborazione_ms INTEGER,
             risposta_ms INTEGER, totale_ms INTEGER, ricevuta TEXT)""",
          """CREATE TABLE IF NOT EXISTS fasi_vocali_wa(
             id TEXT PRIMARY KEY, ora INTEGER, download_ms INTEGER, sintesi_ms INTEGER,
             durata_ms INTEGER, opus_ms INTEGER, upload_ms INTEGER, invio_ms INTEGER)""",
          "CREATE TABLE IF NOT EXISTS ingressi_wa(id TEXT PRIMARY KEY, ora INTEGER, dati TEXT, esito TEXT)",
          "CREATE TABLE IF NOT EXISTS ricevute_wa(id TEXT, ora INTEGER, esito TEXT, PRIMARY KEY(id,esito))")
stato = "ricezione non collegata"


def _valori(payload, cfg, ricezione):
    if (payload.get("object") != "whatsapp_business_account" or not wa.pronto(cfg)
            or cfg["numero"] != leggi("destinatario").get("numero")):
        return
    for voce in payload.get("entry", []):
        if voce.get("id") != ricezione["waba"]:
            continue
        for cambio in voce.get("changes", []):
            v = cambio["value"]
            if cambio["field"] != "messages" or v.get("metadata",{}).get("phone_number_id") != cfg["mittente"]:
                continue
            yield v


def eventi(payload, cfg, ricezione):
    for v in _valori(payload,cfg,ricezione):
        for m in v.get("messages", []):
            if (m.get("from") != cfg["numero"] or not m.get("id")
                    or not -60 <= time.time()-int(m["timestamp"]) < wa.FINESTRA):
                continue
            if m.get("type") in ("text","audio"):
                yield m
            elif m.get("type")=="image" and isinstance(m.get("image"),dict):
                yield dict(m,type="document",document=m["image"])
            elif m.get("type") == "document":
                # WhatsApp Desktop può allegare un Ogg come documento.
                # scarica_vocale ricontrolla tipo, origine, dimensioni e impronta.
                doc = m.get("document")
                if (isinstance(doc, dict) and str(doc.get("mime_type")).split(";")[0] == "audio/ogg"
                        and re.fullmatch(r"[0-9]{6,24}", str(doc.get("id")))):
                    yield dict(m, type="audio", audio={"id": str(doc["id"])})
                elif isinstance(doc,dict) and str(doc.get("mime_type")).split(";")[0] != "audio/ogg":
                    yield m


def ricevute(db, payload, cfg, r):
    # Solo impronta dell'identificativo e stato, mai il contenuto o il numero.
    with connessione(db,SCHEMA) as c:
        c.execute("DELETE FROM ricevute_wa WHERE ora<?",(time.time()-7*86400,))
        for v in _valori(payload,cfg,r):
            for x in v.get("statuses",[]):
                if (x.get("recipient_id")==cfg["numero"] and x.get("id")
                        and x.get("status") in ("sent","delivered","read","failed")
                        and -60 <= time.time()-int(x["timestamp"]) < 7*86400):
                    c.execute("INSERT OR IGNORE INTO ricevute_wa VALUES (?,?,?)",
                              (hashlib.sha256(x["id"].encode()).hexdigest(),int(x["timestamp"]),x["status"]))


def accoda(db, messaggi):
    with connessione(db,SCHEMA) as c:
        for m in messaggi:
            tipo = m["type"]
            dati = {"type":tipo,"from":m["from"]}
            citazione = m.get("context")
            if isinstance(citazione,dict) and (citazione.get("forwarded") or citazione.get("frequently_forwarded")):
                dati["inoltrato"]=True
            if isinstance(citazione, dict) and citazione.get("id"):
                dati["in_risposta_a"] = hashlib.sha256(str(citazione["id"]).encode()).hexdigest()
            if tipo=="document":
                dati["document"]={k:v for k,v in m["document"].items() if k in ("id","sha256","filename","mime_type","caption")}
            elif tipo == "text":
                dati["text"] = {"body":m["text"]["body"]}
            else:
                dati["audio"] = {"id":m["audio"]["id"]}
                # I file Ogg inoltrati come documenti restano leggibili, senza autorizzazioni.
                dati["nota_diretta"] = "document" not in m and m["audio"].get("voice",True) is True
            c.execute("INSERT OR IGNORE INTO ingressi_wa VALUES (?,?,?,?)",
                      (hashlib.sha256(m["id"].encode()).hexdigest(),int(m["timestamp"]),json.dumps(dati),"in coda"))


def handler(db, verifica, r, sveglia=None):
    class Ricevitore(BaseHTTPRequestHandler):
        def log_message(self,*a):
            pass

        def setup(self):
            super().setup()
            self.connection.settimeout(8)

        def fine(self,codice,corpo=b""):
            self.send_response(codice)
            self.send_header("Content-Type","text/plain")
            self.send_header("Content-Length",str(len(corpo)))
            self.end_headers()
            self.wfile.write(corpo)

        def do_GET(self):
            url=urlsplit(self.path)
            q=parse_qs(url.query)
            if (url.path=="/whatsapp" and q.get("hub.mode")==["subscribe"]
                    and hmac.compare_digest(q.get("hub.verify_token",[""])[0].encode(),verifica.encode())
                    and re.fullmatch(r"\d{1,40}",q.get("hub.challenge",[""])[0])):
                return self.fine(200,q["hub.challenge"][0].encode())
            return self.fine(403)

        def do_POST(self):
            try:
                n=int(self.headers.get("Content-Length",0))
                if self.path!="/whatsapp" or not 0<n<=512000:
                    return self.fine(400)
                corpo=self.rfile.read(n)
                firma="sha256="+hmac.new(r["secret"].encode(),corpo,"sha256").hexdigest()
                if not hmac.compare_digest(firma.encode(),self.headers.get("X-Hub-Signature-256","").encode()):
                    return self.fine(403)
                payload, cfg = json.loads(corpo), leggi("whatsapp")
                nuovi=list(eventi(payload,cfg,r))
                accoda(db,nuovi)
                if nuovi and sveglia is not None:
                    sveglia.set()
                ricevute(db,payload,cfg,r)
            except (TypeError,KeyError,AttributeError,ValueError):
                return self.fine(400)
            except Exception:
                return self.fine(503)
            self.fine(200)
    return Ricevitore


def trascrivi(m, cfg):
    if m["type"]=="text":
        return m["text"]["body"]
    avvio_download=time.perf_counter()
    audio=wa.scarica_vocale(cfg,m["audio"])
    m["_download_ms"]=round((time.perf_counter()-avvio_download)*1000)
    try:
        testo=audio_bilingue.trascrivi(audio,"audio/ogg","auto")
        from jarvis_vi.risposta_posta_wa import comando
        if comando(testo) and m.get("nota_diretta") and not m.get("inoltrato"):
            try:
                seconda=audio_bilingue.trascrivi(audio,"audio/ogg","it",durata=8)
                m["_voce_verificata"]=comando(seconda)==comando(testo)
            except (audio_bilingue.it.ErroreDettatura,pause_vocali.Pausa):
                m["_voce_verificata"]=False
        # Verifica le fasce numeriche corte con una seconda decodifica locale.
        # L'ipotesi non altera il testo e vale solo per una domanda di età già aperta.
        if eta_lettori.estrai(testo) and re.search(r"\b(?:et[aà]|anni)\b",testo,re.I):
            try:
                varianti=audio_bilingue.alternative_brevi(audio)
                ipotesi=eta_lettori.doppia_lettura(testo,varianti)
                if ipotesi:
                    m["_fascia_audio"]=ipotesi
            except (OSError, ValueError, RuntimeError):
                pass
        # Una seconda lettura può recuperare solo una richiesta di bozza senza
        # destinatario, mai una conferma, una scrittura o un invio.
        if (len(testo.split()) <= 12 and not normalizzazione_voce.bozza_dettata(testo)
                and not vi_dialoghi.modifica_esplicita(lingua_jarvis.senza_saluto(testo), dettato=True)
                and re.match(r"^(?:(?:ciao|jarvis|giarvis|per favore|puoi|mi)[, ]+){0,4}"
                             r"(?:prepar\w*|scrivi\w*|rendi\w*|render\w*)\b",testo,re.I)
                and not re.search(r"\b(?:non|invi\w*|mand\w*|sped\w*|conferm\w*)\b|[@:/\d]",testo,re.I)):
            try:
                italiano=audio_bilingue.trascrivi(audio,"audio/ogg","it")
                if normalizzazione_voce.bozza_dettata(italiano):
                    return italiano
            except audio_bilingue.it.ErroreDettatura:
                pass
        # Sui saluti brevissimi Whisper può rilevare lo spagnolo. Ammettere
        # la seconda lettura locale solo per cortesia, mai per un comando.
        if len(testo.split()) <= 8 and re.search(r"\bc[oó]mo\s+(?:est|sta)",testo,re.I):
            try:
                italiano=audio_bilingue.trascrivi(audio,"audio/ogg","it")
                if lingua_jarvis.cortesia(italiano):
                    return italiano
            except audio_bilingue.it.ErroreDettatura:
                pass
        return testo
    except audio_bilingue.it.ErroreDettatura:
        return audio_bilingue.trascrivi(audio,"audio/ogg","it")


def elabora(db,env,rispondi,contesto):
    with connessione(db,SCHEMA) as c:
        r=c.execute("SELECT * FROM ingressi_wa WHERE esito='in coda' ORDER BY ora,rowid LIMIT 1").fetchone()
        if not r:
            return False
        if not c.execute("UPDATE ingressi_wa SET esito='lettura' WHERE id=? AND esito='in coda'",(r['id'],)).rowcount:
            return False
    m=json.loads(r["dati"])
    cfg=leggi("whatsapp")
    esito="scartato"
    in_invio=False
    try:
        if (not wa.pronto(cfg) or m["from"]!=cfg["numero"] or m["from"]!=leggi("destinatario").get("numero")
                or not -60<=time.time()-r["ora"]<wa.FINESTRA):
            return True
        with modifica_whatsapp():
            aggiornato=leggi("whatsapp")
            if (not wa.pronto(aggiornato) or aggiornato["numero"]!=m["from"]
                    or aggiornato["mittente"]!=cfg["mittente"]):
                return True
            cfg=aggiornato
            cfg["ultimo_ingresso"]=max(cfg.get("ultimo_ingresso",0),min(time.time(),r["ora"]))
            salva("whatsapp",cfg)
        # Il canale determina il destinatario prima di interpretare testo o voce.
        origine = m["from"]
        vocale=m["type"]=="audio"
        avvio=time.perf_counter()
        try:
            testo="Documento WhatsApp" if m["type"]=="document" else trascrivi(m,cfg).strip()
            if vocale:
                testo, _ = pause_vocali.filtra(testo)
            if not testo:
                raise ValueError
        except pause_vocali.AssensoIncerto as dubbio:
            # Come per le pause preserva il contesto, ma segnala il dubbio una volta.
            # Il destinatario è già verificato. Nessun accesso al router o al diario.
            in_invio=True
            from jarvis_vi.decisione_posta import chiarisci
            profilo=vi_ripresa.impronta(cfg["mittente"],m["from"])
            esito=wa.invia(chiarisci(profilo) or dubbio.avviso,True,cfg,vocale=False,risposta_a=origine)
            return True
        except pause_vocali.Pausa:
            esito="ignorato"
            return True  # finally elimina i dati dalla coda, senza consumare la ripresa
        except Exception:
            testo=""
        ascoltato=time.perf_counter()
        # Dopo il controllo del mittente, recupera solo il tema descrittivo.
        riferimento=vi_ripresa.impronta(cfg["mittente"],m["from"])
        from jarvis_vi import domande_sospese as sospese,voce_richiesta
        precedente={}
        if contesto.get("riferimento")!=riferimento:
            precedente=vi_ripresa.consuma(db,"whatsapp",riferimento)
            contesto.clear()
            contesto.update(numero=m["from"],riferimento=riferimento,dialogo=sospese.tema(db,riferimento) or precedente)
        ora=datetime.fromtimestamp(r["ora"],diario.ROMA)
        audio_chiesto=richiamo=False
        personale=m['type'] in ('text','audio') and not (m.get("inoltrato") or m.get("in_risposta_a"))
        if personale:
            testo,audio_chiesto=voce_richiesta.estrai(testo)
            richiamo=audio_chiesto and not testo
            if richiamo:testo='Rispondi con un vocale.'
        originale=testo
        audit=[]
        if testo:
            try:
                if contesto.get("numero") != m["from"]:
                    contesto.clear()
                # La citazione vale per questo solo turno. Non eredita conferme o selezioni.
                citazione = m.get("in_risposta_a")
                if citazione:
                    contesto.clear()
                    contesto.update(numero=m["from"],riferimento=riferimento)
                    precedente={}
                memo = None
                if env.get("JARVIS_RICEZIONE")=="1" and env.get("JARVIS_SENTINELLA")=="1":
                    memo=promemoria_wa.Ingresso(db,riferimento,r["id"],int(min(time.time(),r["ora"])),
                                               int(cfg["ultimo_ingresso"]+wa.FINESTRA))
                diretta=None
                if env.get("JARVIS_PERSONALE")=="1" and env.get("JARVIS_MARK_V")=="1":
                    from jarvis_vi import risposta_posta_wa,regole
                    with regole.turno():
                        try:
                            from jarvis_vi import ponte_live
                            from jarvis_vi import avvisi_chat,conferma_whatsapp
                            if personale and conferma_whatsapp.modalita(cfg,origine)=="automatica":
                                diretta=voce_richiesta.ripeti(db,riferimento) if richiamo else sospese.prima(db,riferimento,testo,env,audio_chiesto)
                            if diretta is None and m['type']!='document':
                                diretta=avvisi_chat.turno(env,db,riferimento,testo,cfg,citazione,m.get("inoltrato",False))
                            if diretta is None and personale and conferma_whatsapp.modalita(cfg,origine)=="automatica":
                                from jarvis_vi import posta_whatsapp
                                diretta=posta_whatsapp.assenso_avviso(db,riferimento,testo)
                            if diretta is not None and not richiamo:
                                ponte_live.cambio_consultazione(db,riferimento)
                            if diretta is None:diretta=ponte_live.turno(env,db,riferimento,testo,vocale=vocale,
                                citazione=citazione,ora=r["ora"],inoltrato=m.get("inoltrato",False),
                                verificata=m.get("_voce_verificata",False),audit=audit,
                                m=m if m["type"]=="document" else None,cfg=cfg,direzione_id=contesto.get("direzione_id"))
                            if diretta is None:
                                testo=ponte_live.per_strumenti(testo,audit)
                        except (ValueError,OSError,sqlite3.Error,LookupError,TypeError):
                            from jarvis_vi.decisione_posta import chiarisci
                            diretta=risposta_posta_wa._esito(chiarisci(riferimento) or "Non posso verificare la risposta. Controlli Mail sul Mac prima di riprovare.")
                if diretta is not None:
                    risposta,extra=diretta
                else:
                    from jarvis_vi import regole
                    def avviso(msg):
                        piano=regole.piano()
                        if not piano.senza_annunci:
                            return wa.invia("Sto controllando." if piano.riservata else msg,piano.riservata,cfg,
                                            vocale=vocale and not piano.riservata,risposta_a=origine)
                    def in_attesa():
                        try:avviso("Sto verificando, ti aggiorno appena ho il risultato.")
                        except Exception:pass
                    timer=None
                    if re.search(r"(?i)\b(?:meteo|tempo fa|previsioni|agenda|non lette)\b",testo):
                        timer=threading.Timer(7,in_attesa)
                        timer.daemon=True
                        timer.start()
                    try:
                        risposta,extra=rispondi(testo,{"_ingresso_verificato":True,"_avviso_mercato":avviso,
                                                      "_memo_wa":memo,"lettura_id":contesto.get("lettura_id"),"_in_risposta_a":citazione,"_fascia_audio":m.get("_fascia_audio"),"dettato":vocale,
                                                      "dialogo":dialogo_whatsapp.contesto(contesto),
                                                      "direzione_id":contesto.get("direzione_id"),
                                                      "canale":"whatsapp","locale":False,"_profilo_wa":riferimento,"_legacy":precedente})
                    finally:
                        if timer:timer.cancel()
                if personale and not diretta and not extra.get('_privata_wa') and not extra.get('_anteprima_wa'):
                    recupero=sospese.dopo(db,riferimento,originale,env,audio_chiesto,risposta)
                    if recupero:risposta,extra=recupero
                if not richiamo:
                    sospese.tema(db,riferimento,extra.get('dialogo') or {})
                    contesto.update(numero=m["from"],direzione_id=extra.pop("direzione_id",None),lettura_id=extra.get("lettura_id"),dialogo=extra.pop("dialogo", None))
            except Exception as errore:
                print("Risposta WhatsApp",type(errore).__name__,flush=True)
                risposta,extra="Signore, non sono riuscito a elaborare questa richiesta. Può riprovare?",{}
                contesto.clear()
        else:
            contesto.clear()
            from jarvis_vi.decisione_posta import chiarisci
            risposta,extra=chiarisci(riferimento) or "Signore, non sono riuscito a leggere il vocale. Può ripeterlo?",{}
        from jarvis_vi import ponte_live,voce_live
        avviso_richiesto=extra.pop("_avviso_richiesto",None)
        documento=extra.pop("_file_diretto",None)
        risposta,extra,riservata=ponte_live.presenta(risposta,extra,audit)
        lunga=extra.pop('_lettura_lunga',None)
        esplicito=extra.pop('_parla_live',False)
        previsione=risposta if originale and ponte_live.meteo_verificato(extra) else None
        if previsione:
            if ponte_live.nlu.VOCE.search(originale) and not riservata and not extra.get('_lettura_posta_wa'):
                risposta=voce_live.parlato(risposta)
                extra.pop('fonte_pubblica',None)
                esplicito=True
        posta = extra.pop("_lettura_posta_wa", False) is True
        stato_posta = extra.pop("_stato_posta_wa", None)
        anteprima=extra.pop("_anteprima_wa",None)
        compatibile=extra.pop("_mail_turno_compatibile",None)
        annuncio=extra.pop("_annuncio_mail",False)
        privata=extra.pop("_privata_wa",False)
        audio_posta=extra.pop("_audio_posta",None)
        evento=extra.pop("_evento_wa",None)
        ricevuta_memo = extra.pop("_ricevuta_memo", False) is True
        nota="Lettura privata richiesta" if lunga else "Gestione privata della risposta email" if privata else testo or "Vocale non trascritto"
        if not diario.registra(env,nota,"WhatsApp vocale" if vocale else "WhatsApp",
                              extra,quando=ora,identita=r["id"]):
            raise OSError
        if vocale and extra.get("rapporto") and extra.get("voce"):
            risposta=extra["voce"]
        if posta and audio_posta and not privata:
            risposta=audio_posta
        if audio_chiesto and not (riservata or anteprima or ricevuta_memo or documento or lunga or compatibile) and (not privata or (posta and stato_posta)):
            esplicito=True
            extra.pop('fonte_pubblica',None)
            risposta=voce_richiesta.parlato(risposta)
        risposta=dialogo_whatsapp.formato(risposta,extra)
        if documento or lunga:
            voce_richiesta.ricorda(db,riferimento,None)
        with connessione(db,SCHEMA) as c:
            c.execute("UPDATE ingressi_wa SET esito='invio', dati=NULL WHERE id=?",(r["id"],))
        in_invio=True
        ricevuta={}
        tracciabile = evento and ("tema" in evento or evento.get("selezione") is not None)
        preparato=time.perf_counter()
        # Le ricevute restano consultabili senza attendere la sintesi o il caricamento.
        # I riferimenti devono restare leggibili. Per le analisi vocali va alla voce
        # solo la conclusione, mai il nome del rapporto o il suo contenuto completo.
        solo_testo=riservata or posta or ricevuta_memo or bool(extra.get("fonti_azienda") and not (vocale and extra.get("rapporto")))
        if anteprima and anteprima["dati"].get("allegati"):
            try:
                from jarvis_vi import allegati_wa
                anteprima["file_wa"]=[allegati_wa.mostra(cfg,origine,f) for f in anteprima["dati"]["allegati"]]
            except Exception:
                risposta="Non ho potuto inviarle il documento su WhatsApp. Bozza sospesa, nessuna email inviata."
                anteprima=None
        if documento:
            from jarvis_vi import allegati_wa
            try:
                provenienza=documento.pop("_riferimento",None)
                allegati_wa.diretto(leggi("whatsapp"),origine,documento)
                esito="accettato documento"
                if provenienza:
                    from jarvis_vi import archivio_bozze
                    try:
                        with archivio_bozze.sessione(db,riferimento,"whatsapp",copia=True) as ar:
                            ar.mem["ultimo_file_chat"]=provenienza
                    except (OSError,sqlite3.Error):
                        print("Riferimento documento non salvato",flush=True)
                return True
            except Exception as errore:
                print("Consegna documento",type(errore).__name__,flush=True)
                risposta="Non posso confermare la consegna del file. Controlla la chat prima di riprovare."
                solo_testo=True
        if lunga:
            from jarvis_vi import flusso_lettura
            esito=flusso_lettura.esegui(env,db,r["id"],riferimento,origine,cfg,lunga,riservata)
            return True
        esito=wa.invia(risposta[:3800],solo_testo,cfg,vocale=not riservata and (esplicito or annuncio or bool(posta and audio_posta and not privata) or (vocale and not solo_testo)),risposta_a=origine,ricevuta=ricevuta)
        fine=time.perf_counter()
        if vocale or esplicito or esito=="accettato vocale" or "sintesi_ms" in ricevuta:
            try:
                # Nessuna registrazione audio né testo nella telemetria.
                with connessione(db,SCHEMA) as c:
                    limite=time.time()-7*86400
                    c.execute("DELETE FROM tempi_vocali_wa WHERE ora<?",(limite,))
                    c.execute("DELETE FROM fasi_vocali_wa WHERE ora<?",(limite,))
                    c.execute("INSERT OR REPLACE INTO fasi_vocali_wa VALUES (?,?,?,?,?,?,?,?)",(
                        r["id"],r["ora"],m.get("_download_ms"),ricevuta.get("sintesi_ms"),
                        ricevuta.get("durata_ms"),ricevuta.get("opus_ms"),ricevuta.get("upload_ms"),ricevuta.get("invio_ms")))
                    c.execute("INSERT OR REPLACE INTO tempi_vocali_wa VALUES (?,?,?,?,?,?,?)",(
                        r["id"],r["ora"],round(1000*(ascoltato-avvio)),round(1000*(preparato-ascoltato)),
                        round(1000*(fine-preparato)),round(1000*(fine-avvio)),ricevuta.get("impronta")))
            except (OSError, sqlite3.Error):
                pass
        if esito in ("accettato testo","accettato vocale"):
            try:
                voce_richiesta.ricorda(db,riferimento,None if riservata or privata or anteprima or ricevuta_memo or stato_posta or annuncio or compatibile else risposta)
                pubblico_fino = previsione and ponte_live.ricorda_pubblico(db,riferimento,originale,previsione,extra)
                if compatibile:
                    with risposta_posta_wa._lock:
                        corrente=risposta_posta_wa._attese.get(riferimento)
                        if corrente and corrente["codice"]==compatibile:
                            corrente["compatibili"].add(r["id"])
                if anteprima and esito=="accettato testo":
                    risposta_posta_wa.pubblicata(riferimento,anteprima,ricevuta.get("impronta"),risposta)
                if avviso_richiesto:
                    from jarvis_vi import avvisi_chat
                    avvisi_chat.registra(db,cfg,ricevuta.get("impronta"),avviso_richiesto)
                if posta and stato_posta is not None:
                    from jarvis_vi import posta_whatsapp
                    posta_whatsapp.registra(db, riferimento, r["id"], ricevuta.get("impronta"), stato_posta)
                if tracciabile:
                    evento["riferimenti_wa"]=(r["id"],ricevuta.get("impronta"))
                vi_dialoghi.salva(db,evento)
                if pubblico_fino and not (riservata or privata or posta or anteprima) and (not esplicito or esito=="accettato vocale"):
                    try:
                        wa.anticipa_meteo(previsione, pubblico_fino)
                    except Exception:
                        # Ottimizzazione facoltativa, successiva all'invio e al salvataggio.
                        pass
            except (OSError, sqlite3.Error):
                print("Ripresa WhatsApp non disponibile",flush=True)
        else:
            contesto.clear()
    except Exception as errore:
        contesto.clear()
        esito="esito incerto" if in_invio else "in coda"
        print("Elaborazione WhatsApp",type(errore).__name__,flush=True)
    finally:
        with connessione(db,SCHEMA) as c:
            c.execute("UPDATE ingressi_wa SET esito=?, dati=? WHERE id=?",
                      (esito,r["dati"] if esito=="in coda" else None,r["id"]))
        if esito in ("accettato testo","accettato vocale","accettato documento") and "riferimento" in locals() and not locals().get("richiamo"):
            from jarvis_vi import posta_whatsapp, turni
            import comprensione
            comando = comprensione.parole(lingua_jarvis.senza_saluto(locals().get("originale", "")))
            neutro = (comando not in turni.AZZERA and comando not in turni.AIUTO
                      and turni.non_valore(comando) and not turni.INDICE.fullmatch(comando))
            if not neutro or (locals().get("posta") and locals().get("stato_posta") is not None):
                posta_whatsapp.ultimo_turno(db,riferimento,r["id"])
    if esito=="in coda":
        time.sleep(5)
    return True


def collega(r,url,verifica):
    cfg=leggi("whatsapp")
    token=APP+"|"+r["secret"]
    path=BASE+APP+"/subscriptions"
    attuali=richiesta(path,token)["data"]
    for s in attuali:
        if s.get("object")=="whatsapp_business_account" and s.get("callback_url") not in (url,r.get("callback")):
            raise ValueError("Callback diverso già configurato")
    corpo=urlencode(dict(object="whatsapp_business_account",fields="messages",callback_url=url,
                          verify_token=verifica,include_values="true")).encode()
    req=Request(path,corpo,{"Authorization":"Bearer "+token})
    with build_opener(_Diretto()).open(req,timeout=22) as risposta:
        if not json.load(risposta).get("success"):
            raise ValueError("Callback non confermato")
    r["callback"]=url
    salva("ricezione",r)
    if cfg.get("utente_sistema"):
        # L’utente tecnico verifica il legame con il numero senza cambiare gli abbonamenti.
        if cfg.get("waba_verificato")!=r["waba"] or cfg.get("mittente_verificato")!=cfg["mittente"]:
            raise ValueError("È cambiato il collegamento al numero")
        app=richiesta(path,token)["data"]
        if not any(x.get("object")=="whatsapp_business_account" and x.get("active")
                   and x.get("callback_url")==url and any(f["name"]=="messages" for f in x["fields"]) for x in app):
            raise ValueError("Sottoscrizione non verificata")
        rinnovo_whatsapp.verifica_associazione(cfg["chiave"],cfg,r)
        return
    path=BASE+r["waba"]+"/subscribed_apps"
    if not any(x["whatsapp_business_api_data"]["id"]==APP for x in richiesta(path,cfg["chiave"])["data"]):
        if not richiesta(path,cfg["chiave"],{}).get("success"):
            raise ValueError("Account non abbonato")
    account=richiesta(path,cfg["chiave"])["data"]
    if not any(x["whatsapp_business_api_data"]["id"]==APP for x in account):
        raise ValueError("Collegamento non verificato")


def avvia(env,db,rispondi,stop):
    global stato
    r=leggi("ricezione")
    if not r or r.get("app")!=APP or env.get("JARVIS_RICEZIONE")!="1" or env.get("JARVIS_TUNNEL_WA")!="localhost.run":
        return
    verifica=secrets.token_urlsafe(32)
    sveglia=threading.Event()
    http=ThreadingHTTPServer(("127.0.0.1",0),handler(db,verifica,r,sveglia))
    threading.Thread(target=http.serve_forever,daemon=True).start()
    def coda():
        contesto={}
        with connessione(db,SCHEMA) as c:
            c.execute("UPDATE ingressi_wa SET esito='in coda' WHERE esito='lettura'")
            c.execute("DELETE FROM ingressi_wa WHERE ora<?",(time.time()-7*86400,))
        while not stop.is_set():
            try:
                if not elabora(db,env,rispondi,contesto):
                    sveglia.wait(1)
                    sveglia.clear()
            except (OSError, sqlite3.Error):
                stop.wait(3)
    threading.Thread(target=coda,daemon=True).start()
    if env.get("JARVIS_PERSONALE")=="1" and env.get("JARVIS_MARK_V")=="1":
        from jarvis_vi import indice_chat,domande_sospese
        domande_sospese.avvia(db,env,stop,wa,leggi,lambda:stato=="ricezione collegata")
        threading.Thread(target=indice_chat.aggiorna,args=(stop,),daemon=True,name="indice-documenti").start()
    def attiva(url):
        global stato
        stato="verifica in corso"
        collega(r,url,verifica)
        stato="ricezione collegata"
    try:
        while not stop.is_set():
            stato="verifica in corso"
            try:
                tunnel_whatsapp.monitora(http.server_port,verifica,attiva,stop)
                stato="ricezione in riconnessione"
            except HTTPError as e:
                try:
                    d=json.load(e).get("error",{})
                    print("Ricezione Meta",e.code,d.get("code"),d.get("error_subcode"),flush=True)
                except (ValueError,TypeError):
                    pass
                stato="ricezione non disponibile · HTTP "+str(e.code)
            except Exception as e:
                stato="ricezione non disponibile · "+type(e).__name__
            stop.wait(12)
    finally:
        http.shutdown()
        http.server_close()
