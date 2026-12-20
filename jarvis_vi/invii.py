"""Conferma locale monouso. Le anteprime non costituiscono mai un ordine di invio."""
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import re
import secrets
import subprocess
from threading import Lock
import time
import unicodedata
import archivio_locale
import posta_mac
from . import fattura_xml, fatturazione

_SCHEMA=("""CREATE TABLE IF NOT EXISTS vi_consegne_mail(
 impronta TEXT PRIMARY KEY,istante INTEGER NOT NULL,stato TEXT NOT NULL)""",)
_EMAIL=re.compile(r"[A-Za-z0-9_+%-]+(?:\.[A-Za-z0-9_+%-]+)*@(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z]{2,63}")
_BLOCCHI={
    "smtp_rifiutata":"Il server aziendale ha rifiutato il messaggio.",
    "smtp_accesso":"Verifichi la connessione SMTP e la password aziendale nel Portachiavi.",
    "permesso":"macOS ha negato l’accesso a Mail. Verifichi Privacy e sicurezza, Automazione.",
    "account":"Mail non ha restituito un unico account aziendale attivo.",
    "smtp":"Server di uscita aziendale assente o disabilitato in Mail.",
    "utente":"Il nome utente del server in uscita non coincide con la casella aziendale.",
    "creazione":"Mail non ha creato il messaggio.",
    "destinatario":"Mail non ha confermato il solo destinatario previsto.",
    "oggetto":"Mail ha restituito un oggetto diverso.",
    "mittente":"Mittente effettivo non verificato in Mail.",
    "testo":"Testo differente in Mail. Controlli anche la firma automatica.",
}
_ESITI={**{k:"Invio bloccato. "+v for k,v in _BLOCCHI.items()},
    "annullata":"Conferma annullata. Nessun invio.",
    "smtp_senza_copia":"Mail inviata. Non ho potuto verificare la copia in Posta inviata.",
    "smtp_accettata":"Il server aziendale ha accettato la mail. La consegna al destinatario non è ancora verificata.",
    "accettata":"Apple Mail ha accettato il messaggio. Controlli la posta inviata. La consegna al destinatario non è verificata.",
    "bloccata":"Invio bloccato. Verifichi il mittente, le impostazioni di Mail e il permesso Automazione di macOS.",
    "incerto":"Esito non verificabile. Nessun nuovo tentativo automatico. Controlli la posta in uscita e quella inviata prima di procedere.",
}

def mittente(env):
    s=env.get("JARVIS_CRM_IMAP","").strip().lower()
    return s if _EMAIL.fullmatch(s) and s.endswith("@andreadesign.it") else ""

def disponibile(da):
    if not da:
        return False
    try:
        account,indice=posta_mac._archivi()
        with posta_mac._apri(account) as con:
            righe=con.execute("""SELECT a.ZIDENTIFIER FROM ZACCOUNT a
                JOIN ZACCOUNTTYPE t ON a.ZACCOUNTTYPE=t.Z_PK
                LEFT JOIN ZACCOUNT p ON a.ZPARENTACCOUNT=p.Z_PK
                WHERE a.ZACTIVE=1 AND t.ZIDENTIFIER='com.apple.account.IMAP'
                AND lower(coalesce(a.ZUSERNAME,p.ZUSERNAME))=?""",(da,)).fetchall()
        if len(righe)!=1:
            return False
        with posta_mac._apri(indice) as con:
            return bool(con.execute("SELECT 1 FROM mailboxes WHERE url=? COLLATE NOCASE",
                                    ("imap://"+righe[0][0]+"/INBOX",)).fetchone())
    except archivio_locale.ERRORI:
        return False

def trasmetti(d, *, riscontro=None):
    # Il pannello locale non può passare parametri di conferma remota.
    import os
    script=Path(__file__).with_name("Posta.swift")
    dati=json.dumps(d,ensure_ascii=False).encode()
    args=["/usr/bin/swift",str(script)]
    opzioni=dict(input=dati,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=195)
    if riscontro is not None:
        if not secrets.compare_digest(riscontro,_impronta(d)):
            return "bloccata"
        from .posta_testo import consegna
        return consegna(d)
    p=subprocess.run(args,**opzioni)
    esito=p.stdout.decode("ascii","ignore").strip()
    return esito if p.returncode==0 and esito in _ESITI else "incerto"

def _testo(v,multilinea=False):
    if not isinstance(v,str) or len(v)>(10000 if multilinea else 512):
        raise ValueError("Testo assente o troppo lungo.")
    if multilinea:
        v=v.replace("\r\n","\n")
    if any((unicodedata.category(c).startswith("C") or c in "\u2028\u2029") and
           not (multilinea and c=="\n") for c in v):
        raise ValueError("Il testo contiene caratteri non ammessi.")
    return v.strip()

def _impronta(d):
    return hashlib.sha256(json.dumps(d,sort_keys=True).encode()).hexdigest()

def leggi_bozza(db,ident):
    if not re.fullmatch("[a-f0-9]{64}",ident):
        raise ValueError("Riapra la bozza originale.")
    with archivio_locale.connessione(db,fatturazione._SCHEMA) as con:
        r=con.execute("SELECT testo,spazio FROM vi_bozze_fattura WHERE id=?",(ident,)).fetchone()
    if not r or hashlib.sha256((r["spazio"]+"\n"+r["testo"]).encode()).hexdigest()!=ident:
        raise ValueError("Bozza non trovata o modificata.")
    righe=r["testo"].splitlines()
    campi={k.lower():v for k,v in (s.split(" · ",1) for s in righe[1:8] if " · " in s)}
    nomi={"ragione sociale":"cliente","partita iva":"piva","codice destinatario":"codice",
           "sede legale":"sede","causale":"causale","importo":"importo","pagamento":"pagamento"}
    if not set(nomi)<=campi.keys():
        raise ValueError("Bozza incompleta. La rigeneri dal fascicolo.")
    d={v:campi[k] for k,v in nomi.items()}
    d["piva"]=d["piva"].upper().removeprefix("IT")
    d["importo"]=d["importo"].removesuffix(" euro").replace(".","")
    d["codice"]=d["codice"].upper()
    sede=re.fullmatch(r"(.+?)[,\s-]+([0-9]{5})[,\s-]+(.+?)[,\s-]+(?:\()?([a-zA-Z]{2})\)?",d["sede"])
    if sede:
        d.update(sede=sede[1],capCliente=sede[2],comuneCliente=sede[3],provinciaCliente=sede[4].upper())
    return dict(d,bozza=ident)

class Sportello:
    def __init__(self,env):
        self.env=env
        self.db=env["JARVIS_MARK_III_CRONOLOGIA"]
        self.lock=Lock()
        self.attese={}

    def _ricorda(self,tipo,d):
        with self.lock:
            ora=time.monotonic()
            self.attese={k:v for k,v in self.attese.items() if v[0]>ora}
            if len(self.attese)>=64:
                raise ValueError("Troppe anteprime aperte. Attenda cinque minuti.")
            codice=secrets.token_urlsafe(32)
            self.attese[codice]=(ora+300,tipo,d.copy())
            return codice

    def _consuma(self,token,tipo):
        with self.lock:
            voce=self.attese.pop(token,None)
        if not voce or voce[0]<=time.monotonic() or voce[1]!=tipo:
            raise ValueError("Anteprima scaduta, già usata o non valida. Prepari una nuova anteprima.")
        return voce[2]

    def collegamento(self,tipo,dati):
        return self._ricorda("apri",dict(tipo=tipo,dati=dati.copy()))

    def _verifica_email(self,d):
        if set(d)!={"a","oggetto","corpo"} or not all(d.values()):
            raise ValueError("Servono un destinatario, un oggetto e il messaggio.")
        if len(d["oggetto"])>160:
            raise ValueError("Massimo 160 caratteri per l’oggetto.")
        if not _EMAIL.fullmatch(d["a"]) or len(d["a"])>254 or len(d["a"].split("@")[0])>64:
            raise ValueError("Indichi un solo indirizzo email valido.")
        da=mittente(self.env)
        if not da or not disponibile(da):
            raise ValueError("La casella aziendale configurata non è disponibile in Mail.")
        return dict(da=da,**d)

    def _prenota(self,d,prenota):
        with archivio_locale.connessione(self.db,_SCHEMA) as con:
            con.execute("BEGIN IMMEDIATE")
            chiave=_impronta(d)
            r=con.execute("SELECT stato FROM vi_consegne_mail WHERE impronta=?",(chiave,)).fetchone()
            if r and r[0] not in ("annullata","bloccata",*_BLOCCHI):
                raise ValueError("Messaggio identico già affidato a Mail o con esito incerto. Controlli la casella.")
            if prenota:
                con.execute("INSERT OR REPLACE INTO vi_consegne_mail VALUES (?,?,?)",
                            (chiave,int(time.time()),"in corso"))

    def _conferma(self,d,*,riscontro=None):
        from .guardia_live import invio
        invio(self.env,d,riscontro)
        if not mittente(self.env) or d["da"]!=mittente(self.env) or not disponibile(d["da"]):
            raise ValueError("Mittente cambiato o non disponibile. Nessun invio.")
        self._prenota(d,True)
        try:
            stato=trasmetti(d.copy()) if riscontro is None else trasmetti(d.copy(),riscontro=riscontro)
            if stato not in _ESITI:
                stato="incerto"
        except (OSError,TimeoutError,subprocess.SubprocessError):
            stato="incerto"
        try:
            with archivio_locale.connessione(self.db,_SCHEMA) as con:
                con.execute("UPDATE vi_consegne_mail SET stato=? WHERE impronta=?",(stato,_impronta(d)))
        except archivio_locale.ERRORI:
            stato="incerto"
        messaggio=_ESITI[stato]
        if stato in ("smtp_accettata","smtp_senza_copia","accettata"):
            nome=d["a"]
            if nome.casefold()==self.env.get("JARVIS_CRM_GMAIL","").strip().casefold():
                nome="Andrea Salardi"
            else:
                try:
                    with posta_mac._apri(posta_mac._archivi()[1]) as con:
                        nomi=con.execute("SELECT DISTINCT comment FROM addresses WHERE lower(address)=? AND comment IS NOT NULL AND comment!='' LIMIT 2",(nome.lower(),)).fetchall()
                        if len(nomi)==1 and re.fullmatch(r"[a-zA-ZÀ-ÿ .’'-]{2,60}",nomi[0][0]):
                            nome=nomi[0][0]
                except Exception:
                    pass
            from .allegati_wa import nome_visibile
            files=d.get("allegati") or ([d["allegato"]] if d.get("allegato") else [])
            if files:
                allegato=("Allegato " if len(files)==1 else "Allegati ")+", ".join(map(nome_visibile,files))
            else:
                allegato="Nessun allegato"
            preposizione="ad" if nome.lower().startswith("a") else "a"
            messaggio=f"Mail inviata Signore, {preposizione} {nome}. Oggetto {d['oggetto']}. {allegato}."
            if stato=="smtp_senza_copia":
                messaggio+=" Non ho potuto verificare la copia in Posta inviata."
        return dict(stato="bloccata" if stato in _BLOCCHI else stato,messaggio=messaggio)

    def _documento(self,d, *, verifica=True):
        titolare=fattura_xml.venditore(self.env).get("iva")
        if not titolare or titolare!=d.get("iva"):
            raise ValueError("Partita IVA emittente assente o diversa dal Second Brain. Verifichi la scheda fiscale.")
        xml=fattura_xml.crea(d,verifica=verifica)
        if d["bozza"]:
            precedente=leggi_bozza(self.db,d["bozza"])
            if "capCliente" not in precedente:
                raise ValueError("Sede incompleta nella bozza. Aggiorni la scheda con via, CAP, comune (provincia) e rigeneri la bozza.")
            for k,v in precedente.items():
                if k=="importo" and Decimal(v.replace(",","."))==Decimal(d[k].replace(",",".")):
                    continue
                if v!=d[k]:
                    raise ValueError("Dati discordanti con la bozza. Verifichi il fascicolo e la rigeneri.")
        return xml

    def esegui(self,richiesta):
        azione=richiesta.get("azione")
        # Controllo nuovo al clic. Una bozza aperta prima della restrizione non la elude.
        if azione in ("conferma_mail","esporta"):
            from .regole import piano
            limite="invio email" if azione=="conferma_mail" else "esportazione XML"
            if limite in piano().blocchi:
                if isinstance(richiesta.get("id"),str):
                    with self.lock:
                        self.attese.pop(richiesta["id"].strip(),None)
                raise ValueError("Operazione bloccata dalle regole locali. Nessun invio o download.")
        if azione in ("conferma_mail","esporta") and set(richiesta)!={"azione","id"}:
            if isinstance(richiesta.get("id"),str):
                with self.lock:
                    self.attese.pop(richiesta["id"].strip(),None)
            raise ValueError("Anteprima invalidata. Controlli di nuovo i dati.")
        d={k:_testo(v,k=="corpo") for k,v in richiesta.items() if k!="azione"}
        if azione=="stato" and not d:
            da=mittente(self.env)
            return dict(da=da,disponibile=disponibile(da),titolare=fattura_xml.venditore(self.env))
        if azione=="mail":
            dati=self._verifica_email(d)
            self._prenota(dati,False)
            return dict(id=self._ricorda("mail",dati),dati=dati,
                        domanda=f"Ho preparato la mail per {dati['a']} con oggetto «{dati['oggetto']}». Confermi l’invio?")
        if azione=="fattura":
            doc=self._documento(d,verifica=False)
            return dict(id=self._ricorda("fattura",dict(dati=d,sha=_impronta(doc))),dati=d,
                        schema=doc["schema"],totale=doc["totale"],
                        domanda=f"Fattura per {d['cliente']} di {doc['totale'].replace('.',',')} euro. Confermi il download per il portale? Nessun invio allo SdI.")
        if set(d)=={"id"}:
            if azione=="annulla":
                with self.lock:
                    self.attese.pop(d["id"],None)
                return dict(stato="annullata")
            if azione=="apri":
                return self._consuma(d["id"],"apri")
            if azione=="conferma_mail":
                return self._conferma(self._consuma(d["id"],"mail"))
            if azione=="esporta":
                v=self._consuma(d["id"],"fattura")
                doc=self._documento(v["dati"])
                if v["sha"]!=_impronta(doc):
                    raise ValueError("Documento cambiato. Prepari una nuova anteprima.")
                return dict(doc,messaggio="Fattura non trasmessa. Importi il file nel portale, controlli i dati e confermi lì l’invio.")
        raise ValueError("Richiesta non valida. Nessun invio.")


_LOCK=Lock()
_attivo=None

def locale(env):
    global _attivo
    with _LOCK:
        if _attivo is None or _attivo.env is not env:
            _attivo=Sportello(env)
        return _attivo

def collega(env,turno,extra):
    if (turno.get("locale") is not True or turno.get("canale")=="whatsapp"
            or not env.get("JARVIS_MARK_III_CRONOLOGIA") or not mittente(env)):
        return
    pannello=extra.get("dati_pannello")
    if not isinstance(pannello,dict):
        return
    link=pannello.get("invii")
    if extra.get("bozza_id"):
        tipo="fattura"
        try:
            dati=leggi_bozza(env["JARVIS_MARK_III_CRONOLOGIA"],extra["bozza_id"])
        except (ValueError,KeyError):
            return
    elif extra.get("_risposta_mail"):
        tipo,dati="mail",extra.pop("_risposta_mail")
    elif turno.get("_bozza") and not extra.get("fonti_preventivo") and not turno.get("_serie"):
        tipo,dati="mail",{"corpo":turno["_bozza"]}
    elif link in ("mail","fattura"):
        tipo,dati=link,{}
    else:
        return
    pannello["invii"]=tipo
    pannello["apertura"]=locale(env).collegamento(tipo,dati)


def autorizzato(headers,ip,porta,personale,mark):
    host=headers.get("Host","")
    return (personale and mark is not None and ip=="127.0.0.1"
            and host in ("127.0.0.1:"+str(porta),"localhost:"+str(porta))
            and headers.get("Origin")=="http://"+host
            and headers.get("Sec-Fetch-Site","same-origin")=="same-origin"
            and headers.get("Content-Type","").split(";")[0].lower()=="application/json"
            and headers.get("X-Jarvis-Invii")=="1")
