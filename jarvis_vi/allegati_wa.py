"""Trasferimento di allegati tra Meta e la sola chat personale autenticata."""
import base64
import hashlib
import hmac
import io
import json
import re
import secrets
import time
import unicodedata
import zipfile
from urllib.parse import urlsplit
from urllib.request import Request, build_opener

import canale_whatsapp as wa
from fornitori import _Diretto, richiesta
from . import conferma_whatsapp

LIMITE = 8 * 1024 * 1024
TIPI = {
    "application/pdf": ("pdf",),
    "text/plain": ("txt",),
    "image/jpeg": ("jpg", "jpeg"),
    "image/png": ("png",),
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ("docx",),
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": ("xlsx",),
}


def _mime(tipo):
    valore = tipo.partition(";")[0].strip().lower()
    if valore not in TIPI:
        raise ValueError("Tipo di allegato non ammesso")
    return valore


def _nome(nome, mime):
    if nome in (None,""):
        return None
    if (not isinstance(nome, str) or not 1 <= len(nome) <= 180
            or len(nome.encode()) > 240 or not nome.strip() or nome.startswith(".")
            or any(c in '/\\:"<>|?*' or unicodedata.category(c)[0] == "C" for c in nome)):
        raise ValueError("Nome di allegato non valido")
    return nome


def nome_visibile(file):
    nome=file.get("nome")
    if nome:
        return nome
    return "Foto senza nome" if file["mime"].startswith("image/") else "File senza nome"


def _valida(raw, mime):
    if not 0 < len(raw) <= LIMITE:
        raise ValueError("Dimensione non ammessa")
    est = TIPI[mime][0]
    if est == "txt":
        ok = b"\x00" not in raw and bool(raw.decode("utf-8-sig").strip())
    elif est in ("docx", "xlsx"):
        indice = "word/document.xml" if est == "docx" else "xl/workbook.xml"
        try:
            with zipfile.ZipFile(io.BytesIO(raw)) as z:
                nomi = set(z.namelist())
                ok = (raw.startswith(b"PK\x03\x04") and indice in nomi
                      and "[Content_Types].xml" in nomi
                      and not any(n.lower().endswith("vbaproject.bin") for n in nomi))
        except zipfile.BadZipFile as exc:
            raise ValueError("Archivio Office non leggibile") from exc
    else:
        ok = raw.startswith({"pdf": b"%PDF-", "jpg": b"\xff\xd8\xff",
                             "png": b"\x89PNG\r\n\x1a\n"}[est])
    if not ok:
        raise ValueError("Il contenuto non corrisponde al tipo dichiarato")


def _digest(valore):
    if re.fullmatch(r"[a-fA-F0-9]{64}", valore):
        return bytes.fromhex(valore)
    return base64.b64decode(valore, validate=True)


def ricevi(cfg, doc):
    """Solo da eventi già autenticati dal ricevitore personale."""
    media = doc["id"]
    if not wa.pronto(cfg) or not re.fullmatch(r"[0-9]{6,24}", media):
        raise ValueError("Identificativo media non valido")
    mime = _mime(doc["mime_type"])
    nome = _nome(doc.get("filename"), mime)
    dati = richiesta("https://graph.facebook.com/v27.0/" + media +
                     "?phone_number_id=" + cfg["mittente"], cfg["chiave"])
    url = urlsplit(dati["url"])
    misura = int(dati["file_size"])
    if (dati["id"] != media or url.scheme != "https" or url.netloc != "lookaside.fbsbx.com"
            or _mime(dati["mime_type"]) != mime or not 0 < misura <= LIMITE):
        raise ValueError("Sorgente non verificabile")
    req = Request(dati["url"], headers={"Authorization": "Bearer " + cfg["chiave"]})
    with build_opener(_Diretto()).open(req, timeout=20) as risposta:
        raw = risposta.read(misura + 1)
    digest = hashlib.sha256(raw).digest()
    if (len(raw) != misura or not hmac.compare_digest(digest, _digest(dati["sha256"]))
            or not hmac.compare_digest(digest, _digest(doc["sha256"]))):
        raise ValueError("Impronta allegato non verificata")
    _valida(raw, mime)
    return dict(nome=nome, mime=mime, base64=base64.b64encode(raw).decode("ascii"))


def _autorizza(cfg, origine):
    if (not wa.pronto(cfg) or not origine or origine != cfg["numero"]
            or conferma_whatsapp.modalita(cfg, origine) != "automatica"
            or wa.formato("", True, cfg, time.time()) != "testo"):
        raise PermissionError("Chat personale non autorizzata o finestra chiusa")


def mostra(cfg, origine, allegato):
    return _trasferisci(cfg, origine, allegato, originale=False)


def diretto(cfg, origine, file):
    """Invia nella sola chat personale il documento originale, anche per foto."""
    return _trasferisci(cfg, origine, dict(file), originale=True)


def _verifica_originale(allegato):
    mime = _mime(allegato["mime"])
    nome = _nome(allegato["nome"], mime)
    # Le note Markdown UTF-8 viaggiano come testo semplice senza conversioni.
    estensioni = TIPI[mime] + (("md",) if mime == "text/plain" else ())
    if not nome or "." not in nome or nome.rsplit(".", 1)[1].lower() not in estensioni:
        raise ValueError("Nome originale assente o incompatibile")
    return mime, nome


def _trasferisci(cfg, origine, allegato, *, originale):
    cfg = dict(cfg)
    _autorizza(cfg, origine)
    if originale:
        mime, nome = _verifica_originale(allegato)
    else:
        mime = _mime(allegato["mime"])
        nome = _nome(allegato["nome"], mime)
    if len(allegato["base64"]) > 4 * ((LIMITE + 2) // 3):
        raise ValueError("Allegato troppo grande")
    raw = base64.b64decode(allegato["base64"], validate=True)
    _valida(raw, mime)
    # Il campo multipart richiede un nome di trasporto. Per un file senza
    # nome dichiarato non lo riportiamo nel messaggio o nell'allegato email.
    nome_upload=nome or ("upload."+TIPI[mime][0])
    if originale and mime == "image/jpeg" and len(raw) > 5_000_000:
        from .foto_pdf import pagina
        raw = pagina(raw)
        mime = "application/pdf"
        nome_upload = nome = _nome(nome+".pdf", mime)
    b = secrets.token_hex(18)
    corpo = (f'--{b}\r\nContent-Disposition: form-data; name="messaging_product"\r\n\r\nwhatsapp\r\n'
             f'--{b}\r\nContent-Disposition: form-data; name="file"; filename="{nome_upload}"\r\n'
             f'Content-Type: {mime}\r\n\r\n').encode() + raw + f'\r\n--{b}--\r\n'.encode()
    # Ripetere solo il caricamento prima di ottenere un ID, mai il messaggio.
    from urllib.error import URLError, HTTPError
    for tentativo in range(2):
        try:
            media = wa._api(cfg, "/media", corpo, "multipart/form-data; boundary=" + b)["id"]
            break
        except HTTPError:
            raise
        except (URLError, TimeoutError, ConnectionError) as errore:
            causa = getattr(errore, "reason", errore)
            if tentativo or not isinstance(causa, (TimeoutError, ConnectionError)):
                raise
            _autorizza(cfg, origine)
    if not re.fullmatch(r"[0-9]{6,24}", media):
        raise ValueError("Caricamento non verificabile")
    foto = not originale and mime.startswith("image/") and len(raw) <= 5_000_000
    tipo = "image" if foto else "document"
    msg = {"messaging_product": "whatsapp", "recipient_type": "individual",
           "to": origine, "type": tipo, tipo: {"id": media}}
    if nome:
        msg[tipo]["caption" if foto else "filename"]=nome
    _autorizza(cfg, origine)
    ident = wa._api(cfg, "/messages", json.dumps(msg).encode())["messages"][0]["id"]
    if not isinstance(ident, str) or not ident:
        raise ValueError("Esito non verificabile")
    return hashlib.sha256(ident.encode()).hexdigest()
