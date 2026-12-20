"""Messaggio personale solo testo. Nessuna firma o citazione automatica."""
from email.message import EmailMessage
import base64
from email.parser import BytesParser
from email.policy import SMTP
from email.utils import formatdate, make_msgid

MITTENTE = "info@andreadesign.it"
SERVER = "ams19.siteground.eu"


def componi(d):
    if d["da"] != MITTENTE:
        raise ValueError("Mittente diverso")
    m = EmailMessage(policy=SMTP)
    m["From"],m["To"],m["Subject"] = MITTENTE,d["a"],d["oggetto"]
    m["Date"] = formatdate(localtime=True)
    m["Message-ID"] = make_msgid(domain="andreadesign.it")
    m.set_content(d["corpo"], charset="utf-8", cte="base64")
    if d.get("allegato") is not None and "allegati" in d:
        raise ValueError("Specificare un solo elenco di allegati")
    files=d.get("allegati", [d["allegato"]] if d.get("allegato") is not None else [])
    if not isinstance(files,list) or len(files)>8:
        raise ValueError("Massimo otto allegati")
    totale=0
    limite=8*1024*1024
    for file in files:
        if not isinstance(file,dict) or not all(isinstance(file.get(k),str) and file[k]
                                                for k in ("mime","base64")) or "nome" not in file:
            raise ValueError("Allegato incompleto")
        if len(file["base64"])>4*((limite+2)//3):
            raise ValueError("Allegato troppo grande")
        raw=base64.b64decode(file["base64"], validate=True)
        totale+=len(raw)
        if not 0<len(raw)<=limite or totale>2*limite:
            raise ValueError("Superato il limite di 8 MiB per file o 16 MiB complessivi")
        from .allegati_wa import _mime, _nome, _valida
        mime=_mime(file["mime"])
        nome=_nome(file["nome"],mime)
        _valida(raw,mime)
        tipo,sub=mime.split("/")
        m.add_attachment(raw,maintype=tipo,subtype=sub,filename=nome)
    dati = m.as_bytes()
    copia = BytesParser(policy=SMTP).parsebytes(dati)
    parti=list(copia.iter_attachments())
    if len(parti)!=len(files):
        raise ValueError("Numero di allegati difforme")
    for parte,file in zip(parti,files):
        if (parte.defects or parte.get_content_disposition()!="attachment"
                or parte.get_content_type()!=file["mime"] or parte.get_filename()!=file["nome"]
                or parte.get_payload(decode=True)!=base64.b64decode(file["base64"],validate=True)):
            raise ValueError("Allegato difforme")
    corpo=copia.get_body(preferencelist=("plain",))
    if (not corpo or copia.get_body(preferencelist=("html",)) is not None
        or corpo.get_content().replace("\r\n","\n").removesuffix("\n") != d["corpo"]
        or str(copia["To"]) != d["a"] or str(copia["Subject"]) != d["oggetto"]):
        raise ValueError("Messaggio difforme")
    return dati


def consegna(d):
    import smtplib
    import ssl
    import subprocess
    from pathlib import Path
    client = None
    iniziato = False
    try:
        dati = componi(d)
        client = smtplib.SMTP_SSL(SERVER,465,timeout=25,context=ssl.create_default_context())
        accesso = Path(__file__).with_name("AccessoPosta")
        segreto = subprocess.check_output([str(accesso),"--smtp"],stdin=subprocess.DEVNULL,
                                          stderr=subprocess.DEVNULL,timeout=20)
        client.login(MITTENTE,segreto.decode("utf-8"))
        from .archivio_inviata import salva
        iniziato = True
        client.sendmail(MITTENTE,[d["a"]],dati)
        return "smtp_accettata" if salva(dati,segreto) else "smtp_senza_copia"
    except (smtplib.SMTPRecipientsRefused,smtplib.SMTPSenderRefused,smtplib.SMTPDataError):
        return "smtp_rifiutata"
    except (OSError,ValueError,subprocess.SubprocessError,smtplib.SMTPException):
        return "incerto" if iniziato else "smtp_accesso"
    finally:
        if client:
            client.close()
