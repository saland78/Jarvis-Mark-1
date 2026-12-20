"""Cloud API per un unico destinatario locale. Nessun numero proviene dalle note."""
from contextlib import contextmanager
from contextvars import ContextVar
from http.client import HTTPException, HTTPSConnection
from urllib.request import getproxies
import hashlib
import io
import json
import re
import secrets
import subprocess
import time
from urllib.error import HTTPError
from urllib.request import Request, build_opener

from fornitori import _Diretto
from jarvis_vi import conferma_whatsapp
import voce_locale
import voce_scelta
from configura_servizi import leggi, salva


def pronto(cfg):
    return bool(cfg.get("abilitato") and cfg.get("chiave")
                and re.fullmatch(r"[1-9][0-9]{7,14}", cfg.get("numero", ""))
                and re.fullmatch(r"[0-9]{6,24}", cfg.get("mittente", "")))


FINESTRA = 23 * 3600 + 50 * 60


def formato(testo, urgente, cfg, ora):
    if not pronto(cfg) or (cfg.get("scadenza") and ora >= cfg["scadenza"]):
        return "locale"
    if not 0 <= ora - cfg.get("ultimo_ingresso", 0) < FINESTRA:
        return "attesa"
    return "vocale" if not urgente and len(testo) >= 145 else "testo"


_connessione_vocale = ContextVar("connessione_vocale", default=None)


@contextmanager
def _trasporto(modo):
    # Solo per le due richieste dello stesso vocale. Con un proxy resta urllib.
    if modo != "vocale" or {"https", "all"}.intersection(getproxies()):
        yield
        return
    conn = HTTPSConnection("graph.facebook.com", timeout=9)
    token = _connessione_vocale.set(conn)
    try:
        yield
    finally:
        _connessione_vocale.reset(token)
        conn.close()


def _api(cfg, percorso, corpo=None, tipo="application/json"):
    url = "https://graph.facebook.com/v27.0/" + cfg["mittente"] + percorso
    req = Request(url, corpo, {"Authorization": "Bearer " + cfg["chiave"], "Content-Type": tipo})
    conn = _connessione_vocale.get()
    if conn is not None and percorso in ("/media", "/messages"):
        # TLS verificato da HTTPSConnection. Nessun redirect o retry dei POST.
        try:
            conn.request("POST", req.selector, body=corpo, headers=dict(req.header_items()))
            with conn.getresponse() as r:
                body = r.read()
                if not 200 <= r.status < 300:
                    raise HTTPError(url, r.status, r.reason, r.headers, io.BytesIO(body))
                return json.loads(body)
        except HTTPException as errore:
            raise OSError("Risposta WhatsApp incompleta") from errore
    timeout = min(60, 9 + len(corpo)//150000) if percorso == "/media" and corpo else 9
    with build_opener(_Diretto()).open(req, timeout=timeout) as r:
        return json.load(r)


def verifica_mittente(cfg):
    """Solo lettura. Non attiva il canale, non apre la finestra e non manda messaggi."""
    if not pronto(cfg):
        return "Mittente non collegato."
    if cfg["numero"] != leggi("destinatario").get("numero"):
        return "Destinatario diverso da quello autorizzato. Invii bloccati."
    try:
        risposta = _api(cfg, "?fields=id,display_phone_number")
        numero = re.sub(r"\D", "", risposta.get("display_phone_number", ""))
        if risposta.get("id") != cfg["mittente"] or not numero or numero == cfg["numero"]:
            return "Identità del mittente non confermata."
    except HTTPError as err:
        if err.code in (400, 401, 403):
            return "Meta non autorizza la verifica. Controlli la scadenza del collegamento e i permessi."
        return "Verifica con Meta temporaneamente non disponibile."
    except (OSError, ValueError, TypeError, AttributeError):
        return "Verifica con Meta temporaneamente non disponibile."
    if cfg.get("utente_sistema"):
        return "Mittente di prova verificato." if cfg.get("prova") else "Mittente verificato."
    return ("Mittente di prova verificato. Autorizzazione temporanea." if cfg.get("prova")
            else "Mittente verificato da Meta.")


def abilita(cfg):
    risposta = _api(cfg, "?fields=id,display_phone_number")
    numero = re.sub(r"\D", "", risposta.get("display_phone_number", ""))
    if risposta.get("id") != cfg["mittente"] or not numero or numero == cfg["numero"]:
        return False
    cfg["abilitato"] = True
    salva("whatsapp", cfg)
    return True


def anticipa_meteo(testo, valido_fino):
    # La richiesta effettiva attraversa nuovamente tutti i filtri in opus().
    from jarvis_vi import voce_live
    pulito = voce_scelta.prepara_testo(voce_live.parlato(testo), integrale=True)
    voce_locale.anticipa_pubblico(pulito, valido_fino)


def opus(testo, tempi=None):
    # Canale gratuito: nessuna chiamata a sintetizzatori a consumo.
    inizio = time.perf_counter()
    pulito = voce_scelta.prepara_testo(testo, integrale=True)
    return _codifica(pulito, tempi, inizio)


def _codifica(pulito, tempi, inizio, *, controllo=None, campioni=None):
    # Il caricamento di FFmpeg si sovrappone al calcolo di Kokoro. Nessun file
    # temporaneo e nessuna rete. I campioni arrivano solo dopo il filtro integrale.
    comando = ["ffmpeg", "-nostdin", "-loglevel", "error", "-f", "s16le", "-ar", "24000",
               "-ac", "1", "-i", "pipe:0", "-ac", "1", "-ar", "48000", "-c:a", "libopus",
               "-b:a", "32k", "-f", "ogg", "pipe:1"]
    with subprocess.Popen(comando, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL) as processo:
        try:
            pcm = campioni if campioni is not None else voce_locale.pcm_whatsapp(pulito, lettura=controllo is not None)
            fine_pcm = time.perf_counter()
            if tempi is not None:
                tempi["sintesi_ms"] = round((fine_pcm - inizio) * 1000)
                tempi["durata_ms"] = round(len(pcm) / 48)
            if not pcm:
                raise ValueError("Sintesi non disponibile")
            if controllo is not None:
                controllo.update(pcm)
            ogg, _ = processo.communicate(pcm, timeout=max(8, len(pcm)//960000+8))
            if processo.returncode or not ogg:
                raise RuntimeError("Conversione vocale non disponibile")
        finally:
            if processo.poll() is None:
                processo.kill()
                processo.communicate()
    if tempi is not None:
        tempi["opus_ms"] = round((time.perf_counter() - fine_pcm) * 1000)
    return ogg


def _carica(cfg, audio):
    if not audio.startswith(b"OggS") or b"OpusHead" not in audio[:100] or len(audio) > 16000000:
        raise ValueError
    b = secrets.token_hex(18)
    dati = (f'--{b}\r\nContent-Disposition: form-data; name="messaging_product"\r\n\r\nwhatsapp\r\n'
            f'--{b}\r\nContent-Disposition: form-data; name="file"; filename="avviso.ogg"\r\n'
            'Content-Type: audio/ogg; codecs=opus\r\n\r\n').encode() + audio + f'\r\n--{b}--\r\n'.encode()
    return _api(cfg, "/media", dati, "multipart/form-data; boundary=" + b)["id"]


def invia(testo, urgente, cfg, *, vocale=False, ricevuta=None, risposta_a=None):
    cfg = dict(cfg)  # La destinazione dell’anteprima resta invariata.
    modo = formato(testo, urgente, cfg, time.time())
    if modo in ("locale", "attesa"):
        return modo
    msg = {"messaging_product": "whatsapp", "to": cfg["numero"], "recipient_type": "individual"}
    if ("https://" in testo or "andreadesign.it" in testo or "Mostrami la bozza" in testo
            or re.search(r"https?://|\b[\w.+-]+@[\w.-]+|\x60{3}|(?:/Users/|/home/|/Volumes/|~/)", testo, re.I)):
        modo = "testo"  # La fonte resta apribile anche in risposta a un messaggio vocale.
    elif modo == "vocale" or vocale:
        # Sintesi solo locale. Se il filtro rifiuta il parlato, si propone
        # il testo integrale prima di qualunque autorizzazione o caricamento.
        try:
            parlato = testo
            if testo.startswith("Mail inviata Signore,"):
                from jarvis_vi.risposta_posta_wa import pronuncia_esito
                parlato = pronuncia_esito(testo)
            audio = opus(parlato, ricevuta) if ricevuta is not None else opus(parlato)
            modo = "vocale"
        except (OSError, RuntimeError, ValueError, KeyError, subprocess.SubprocessError):
            modo = "testo"
    permesso = conferma_whatsapp.modalita(cfg, risposta_a)
    if permesso == "bloccata":
        return "scartato"
    if permesso == "manuale" and not conferma_whatsapp.chiedi(cfg["numero"], modo, testo):
        return "annullato"
    stato = formato(testo, urgente, cfg, time.time())
    if stato in ("locale", "attesa"):
        return stato
    # Riconferma anche prima di trasferire i byte dopo una sintesi lunga.
    if modo == "vocale" and permesso == "automatica" and conferma_whatsapp.modalita(cfg, risposta_a) != permesso:
        return "scartato"
    with _trasporto(modo):
        return _consegna(cfg, msg, modo, testo, urgente, permesso, risposta_a, ricevuta,
                         audio if modo == "vocale" else None)


def _consegna(cfg, msg, modo, testo, urgente, permesso, risposta_a, ricevuta, audio, *, consenti=None):
    if modo == "vocale":
        try:
            inizio = time.perf_counter()
            if consenti is not None and not consenti():
                return "scartato"
            msg.update(type="audio", audio={"id": _carica(cfg, audio), "voice": True})
            if ricevuta is not None:
                ricevuta["upload_ms"] = round((time.perf_counter() - inizio) * 1000)
        except (OSError, RuntimeError, ValueError, KeyError, subprocess.SubprocessError):
            return "vocale non disponibile"  # Il testo non è stato autorizzato.
    if modo == "testo":
        msg.update(type="text", text={"body": testo, "preview_url": False})
    if permesso == "automatica" and conferma_whatsapp.modalita(cfg, risposta_a) != permesso:
        return "scartato"
    if consenti is not None and not consenti():
        return "scartato"
    # L'audio può aver richiesto tempo. Mai usare template, neppure con vecchi profili.
    stato = formato(testo, urgente, cfg, time.time())
    if stato in ("locale", "attesa"):
        return stato
    try:
        inizio = time.perf_counter()
        risposta = _api(cfg, "/messages", json.dumps(msg).encode())
        ident = risposta["messages"][0]["id"]
        if not isinstance(ident, str) or not ident:
            return "esito incerto"
        if ricevuta is not None:
            ricevuta["invio_ms"] = round((time.perf_counter() - inizio) * 1000)
            ricevuta["impronta"] = hashlib.sha256(ident.encode()).hexdigest()
        return "accettato " + modo
    except HTTPError as err:
        return "rifiutato " + str(err.code) if 400 <= err.code < 500 else "esito incerto"
    except (OSError, ValueError, KeyError, TypeError, IndexError):
        return "esito incerto"


def scarica_vocale(cfg, audio):
    import hashlib
    import hmac
    from urllib.parse import urlsplit
    from fornitori import richiesta
    media = audio["id"]
    if not re.fullmatch(r"[0-9]{6,24}", media) or not pronto(cfg):
        raise ValueError("Identificativo media non valido")
    dati = richiesta("https://graph.facebook.com/v27.0/" + media + "?phone_number_id=" + cfg["mittente"],
                      cfg["chiave"])
    url = urlsplit(dati["url"])
    if (url.scheme != "https" or url.hostname != "lookaside.fbsbx.com" or url.username or url.port
            or dati["mime_type"].split(";")[0] != "audio/ogg" or not 0 < int(dati["file_size"]) <= 16000000):
        raise ValueError("Sorgente non valida")
    req = Request(dati["url"], headers={"Authorization": "Bearer " + cfg["chiave"]})
    with build_opener(_Diretto()).open(req, timeout=15) as risposta:
        contenuto = risposta.read(16000001)
    if (len(contenuto) != int(dati["file_size"]) or not contenuto.startswith(b"OggS")
            or not hmac.compare_digest(hashlib.sha256(contenuto).hexdigest(), dati["sha256"])):
        raise ValueError("Audio non verificato")
    return contenuto
