"""Rotazione dei soli token di sistema Meta. Nessun rinnovo basato sul traffico WhatsApp."""
from datetime import datetime
import json
import re
import threading
import time
from urllib.parse import urlencode
from urllib.request import build_opener, Request
from zoneinfo import ZoneInfo

from collega_ricezione import BASE, APP
from configura_servizi import leggi, salva, modifica_whatsapp
from fornitori import richiesta, _Diretto

GIORNO = 86400
ANTICIPO = 14 * GIORNO
PERMESSI = {"whatsapp_business_messaging", "whatsapp_business_management"}
_ROMA = ZoneInfo("Europe/Rome")
_ROTAZIONE = threading.Lock()
stato = ""


def _controlla(condizione):
    if not condizione:
        raise ValueError("Credenziale o associazione WhatsApp non verificata")


def _profilo(cfg, r):
    _controlla(cfg.get("abilitato") and cfg.get("numero") and cfg["numero"] == leggi("destinatario").get("numero"))
    _controlla(r.get("app") == APP and r.get("secret") and re.fullmatch(r"\d+",r.get("waba","")))
    _controlla(re.fullmatch(r"\d+",cfg.get("mittente","")))


def verifica_associazione(token, cfg, r):
    _profilo(cfg,r)
    numeri = richiesta(BASE+r["waba"]+"/phone_numbers?fields=id",token)["data"]
    _controlla(any(n["id"]==cfg["mittente"] for n in numeri))
    apps = richiesta(BASE+r["waba"]+"/subscribed_apps",token)["data"]
    _controlla(any(x["whatsapp_business_api_data"]["id"]==APP for x in apps))


def verifica(token, cfg, r):
    """Controlla tipo, app, identità, durata, permessi e numero con richieste in sola lettura."""
    _profilo(cfg,r)
    d = richiesta(BASE+"debug_token?"+urlencode({"input_token":token}),APP+"|"+r["secret"])["data"]
    _controlla(d["is_valid"] is True and d["type"]=="SYSTEM_USER" and d["app_id"]==APP)
    _controlla(set(d["scopes"])-{"public_profile"} == PERMESSI)
    limite = int(d["expires_at"])
    _controlla(limite > time.time() and (not d.get("data_access_expires_at") or d["data_access_expires_at"] >= limite))
    utente = d["user_id"]
    _controlla(utente and utente == cfg.get("utente_sistema",utente))
    identita = richiesta(BASE+"me?fields=id,name",token)
    _controlla(identita["id"]==utente and identita["name"]=="Jarvis Avvisi")
    numero = richiesta(BASE+cfg["mittente"]+"?fields=id,display_phone_number",token)
    _controlla(numero["id"]==cfg["mittente"] and re.sub(r"\D","",numero["display_phone_number"]) not in ("",cfg["numero"]))
    verifica_associazione(token,cfg,r)
    return {"chiave":token, "utente_sistema":utente, "scadenza":limite, "verificato":int(time.time())}


def _scambia(token, r):
    # Il segreto e il token restano nel corpo POST. Mai includere URL o risposte nei log.
    dati = urlencode(dict(client_id=APP, client_secret=r["secret"], grant_type="fb_exchange_token",
                          fb_exchange_token=token, set_token_expires_in_60_days="true")).encode()
    with build_opener(_Diretto()).open(Request(BASE+"oauth/access_token",dati),timeout=14) as f:
        return json.load(f)["access_token"]


def _sostituisci(cfg, aggiornamenti):
    # Durante le verifiche può essere arrivato un messaggio o cambiato il profilo.
    with modifica_whatsapp():
        corrente = leggi("whatsapp")
        _controlla(all(corrente.get(k)==cfg.get(k) for k in ("chiave","numero","mittente","abilitato","utente_sistema")))
        ricezione = leggi("ricezione")
        _profilo(corrente,ricezione)
        _controlla(ricezione["waba"]==aggiornamenti.get("waba_verificato",corrente.get("waba_verificato")))
        salva("whatsapp",dict(corrente,**aggiornamenti))


def migra(token_sistema):
    """Una tantum. L'utente precedente verifica l'abbonamento, il nuovo prova il rinnovo."""
    cfg, r = leggi("whatsapp"), leggi("ricezione")
    _profilo(cfg,r)
    profilo = verifica(token_sistema,cfg,r)
    _controlla(not cfg.get("utente_sistema"))
    verifica_associazione(cfg["chiave"],cfg,r)
    nuovo = _scambia(token_sistema,r)
    verificato = verifica(nuovo,dict(cfg,**profilo),r)
    _controlla(verificato["scadenza"]>profilo["scadenza"])
    _sostituisci(cfg,dict(verificato,ultimo_rinnovo=int(time.time()),waba_verificato=r["waba"],
                            mittente_verificato=cfg["mittente"]))
    return profilo["scadenza"], verificato["scadenza"]


def esegui(*, ora=None):
    with _ROTAZIONE:
        ora = int(time.time()) if ora is None else ora
        cfg, r = leggi("whatsapp"), leggi("ricezione")
        if not cfg.get("utente_sistema") or not cfg.get("abilitato"):
            return "manuale"
        _profilo(cfg,r)
        _controlla(cfg["waba_verificato"]==r["waba"] and cfg["mittente_verificato"]==cfg["mittente"])
        residuo = cfg["scadenza"]-ora
        if residuo <= 0:
            return "scaduto"
        if residuo > ANTICIPO:
            if ora - cfg.get("verificato",0) < GIORNO:
                return "in attesa"
            aggiornato = verifica(cfg["chiave"],cfg,r)
            _sostituisci(cfg,aggiornato)
            return "verificato"
        token = _scambia(cfg["chiave"],r)
        aggiornato = verifica(token,cfg,r)
        _controlla(aggiornato["scadenza"]>cfg["scadenza"])
        _sostituisci(cfg,dict(aggiornato,ultimo_rinnovo=int(time.time())))
        return "rinnovato"


def ciclo(stop):
    global stato
    tentativi = 0
    while not stop.is_set():
        try:
            stato = esegui()
            tentativi = 0
            pausa = 3600
        except Exception as errore:
            # Una risposta di rete può contenere dati di autenticazione.
            print("Manutenzione WhatsApp",type(errore).__name__,flush=True)
            stato = "verifica in attesa"
            pausa = min(3600, 60 * (2**min(6,tentativi)))
            tentativi += 1
        stop.wait(pausa)


def descrizione(cfg):
    if not cfg.get("utente_sistema"):
        return "Autorizzazione temporanea."
    if cfg["scadenza"]<=time.time():
        return "L’autorizzazione è scaduta. È necessario ricollegare il servizio."
    if stato=="verifica in attesa":
        return "Rinnovo automatico attivo. Verifica non riuscita, riproverò."
    giorno = datetime.fromtimestamp(cfg["scadenza"]-ANTICIPO,_ROMA)
    return f"Rinnovo automatico attivo. Prossimo rinnovo previsto il {giorno:%d/%m/%Y}."
