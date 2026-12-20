"""Bozze interne, senza numerazione fiscale, scritture nel vault o trasmissione."""
from datetime import date
from decimal import Decimal
import hashlib
import re
import archivio_locale
import fonti_vault as f
from . import sintesi

_SCHEMA = ("""CREATE TABLE IF NOT EXISTS vi_bozze_fattura (
    id TEXT PRIMARY KEY, spazio TEXT NOT NULL, testo TEXT NOT NULL,
    aggiornato INTEGER NOT NULL DEFAULT 1)""",)
_CAMPI = {
    "ragione sociale":"ragione sociale", "denominazione":"ragione sociale",
    "partita iva":"partita IVA", "p iva":"partita IVA", "piva":"partita IVA",
    "codice destinatario":"codice destinatario", "codice sdi":"codice destinatario",
    "sede legale":"sede legale", "causale":"causale", "importo":"importo",
    "compenso":"importo", "pagamento":"pagamento", "condizioni di pagamento":"pagamento",
    "stato":"stato", "valido fino al":"fine", "data fine":"fine", "scadenza":"fine", "data scadenza":"fine", "valido fino":"fine", "scade il":"fine", "valido dal":"inizio",
}
_ANAG = ("ragione sociale","partita IVA","codice destinatario","sede legale")
_TERMINI = ("causale","importo","pagamento")
_COMANDO = re.compile(r"(?:(?:prepara(?:mi)?|crea(?:mi)?|genera(?:mi)?) (?:la |una )?(?:bozza di )?)?"
                      r"fattura (?:a|ad|per) (.+)",re.I)
_SOMMA = r"(?:€\s*)?(\d{1,3}(?:\.\d{3})+|\d+)(?:,(\d{1,2}))?\s*(?:euro|eur|€)?"
_DATI = re.compile(r"(.+?)(?:\s+(?:per|di|da)\s+("+_SOMMA+r"))?(?:\s+(?:con )?causale[: ]+(.+))?",re.I)

def _euro(t):
    m=re.fullmatch(_SOMMA,t.strip(),re.I)
    if m and len(m[1])<=15:
        n=Decimal(m[1].replace(".","")+"."+(m[2] or "0"))
        if n>0:
            return format(n,",.2f").translate(str.maketrans(",.",".,"))+" euro"

def _campi(root,p):
    d={}
    for _,riga in f._righe(root,p):
        linea=riga.strip("| ").replace("**","")
        m=re.fullmatch(r"([^:|]{1,42})[:|]\s*([^|]{0,200})",linea)
        if not m:
            continue
        k=_CAMPI.get(f.norm(m[1]))
        v=m[2].strip(" \t\"'")
        fiscale=(k=="partita IVA" and re.fullmatch(r"(?:IT)?[0-9]{11}",v,re.I)
                 or k=="codice destinatario" and re.fullmatch("[A-Za-z0-9]{7}",v))
        data=k in ("inizio","fine")
        if data and not re.fullmatch(r"\d{4}-\d{2}-\d{2}",v):
            d[k]=""
            continue
        if k and v and (data or fiscale or sintesi.sicura(v)) and f.norm(v) not in ("","null","nd","n d","da definire","da compilare","tbd"):
            d[k]=v if d.get(k,v)==v else ""
        elif k:
            d[k]=""
    return d

def _valido(d):
    if f.norm(d.get("stato","")) not in ("accettato","firmato","attivo","approvato"):
        return False
    try:
        return (date.fromisoformat(d.get("inizio","0001-01-01"))<=date.today()
                <=date.fromisoformat(d.get("fine","9999-12-31")))
    except ValueError:
        return False

def _pannello(testo,ident):
    return {"bozza_id":ident,"pannello":"lettura","dati_pannello":{
        "titolo":"Bozza interna di fattura · da verificare","testo":testo}}

def _crea(env,db,spazio,richiesta):
    root=f.radice(env)
    f.guida(root,{"clienti","prezzi","fatture","accordi"})
    m=_DATI.fullmatch(richiesta)
    if not m:
        return "Per quale cliente preparo la fattura?",{}
    nome,importo,_,_,causale=m.groups()
    clienti=[p for p in f.clienti(root) if p.parent.name=="clienti" and f.norm(p.name)==f.norm(nome)]
    if len(clienti)!=1:
        return "Cliente non identificato in modo univoco. Qual è il nome esatto della scheda clienti?",{}
    cliente=clienti[0]
    dati={}
    fonti=[]
    for p in f._percorsi(root,cliente/"00-anagrafica"):
        campi=_campi(root,p)
        for k in _ANAG:
            if k in campi:
                if k in dati and dati[k]!=campi[k]:
                    return f"Dati discordanti per {k}. Qual è la scheda valida?",{}
                dati[k]=campi[k]
                if p not in fonti:
                    fonti.append(p)
    accordi=[]
    for p in f._percorsi(root,cliente/"02-preventivi-e-accordi"):
        campi=_campi(root,p)
        if _valido(campi) and (not causale or f.norm(campi.get("causale",""))==f.norm(causale)):
            accordi.append((p,campi))
    if len(accordi)>1:
        return "Più accordi compatibili. Quale causale identifica l’accordo da fatturare?",{}
    if accordi:
        p,campi=accordi[0]
        fonti.append(p)
        dati.update({k:campi.get(k,"") for k in _TERMINI})
    if not re.fullmatch(r"(?:IT)?[0-9]{11}",dati.get("partita IVA",""),re.I):
        dati.pop("partita IVA",None)
    if not re.fullmatch("[A-Za-z0-9]{7}",dati.get("codice destinatario","")):
        dati.pop("codice destinatario",None)
    cifra=dati["importo"]=_euro(dati.get("importo",""))
    if importo and not _euro(importo):
        return "Importo non valido. Qual è la cifra concordata?",{}
    if importo and cifra and cifra!=_euro(importo):
        return f"Importi discordanti. Accordo di {cifra}, richiesta di {importo}. Quale accordo è valido?",{}
    mancanti=[k for k in _ANAG+_TERMINI if not dati.get(k)]
    if mancanti:
        return "Mancano dati verificati. Può confermare nella scheda e nell’accordo accettato "+", ".join(mancanti)+"?",{}
    testo="\n".join(["Bozza interna · nessuna emissione",*(k.capitalize().replace("iva","IVA")+" · "+dati[k] for k in _ANAG+_TERMINI),
        "Verificare imponibile, regime e imposte prima dell’emissione.","Fonti",*map(str,fonti)])
    ident=hashlib.sha256((spazio+"\n"+testo).encode()).hexdigest()
    with archivio_locale.connessione(db,_SCHEMA) as con:
        con.execute("""INSERT INTO vi_bozze_fattura VALUES (?,?,?,
            (SELECT coalesce(max(aggiornato),0)+1 FROM vi_bozze_fattura))
            ON CONFLICT(id) DO UPDATE SET aggiornato=excluded.aggiornato""",(ident,spazio,testo))
    extra=_pannello(testo,ident)
    from . import regole,risposte
    if "esportazione XML" in regole.piano().blocchi:
        extra["voce"]=f"Ho preparato la bozza di fattura di {cifra}. Esportazione XML sospesa dalle regole locali."
        return f"Ho preparato la bozza per {dati['ragione sociale']} di {cifra}. Esportazione XML sospesa. Nessuna trasmissione.",extra
    if risposte.profilo("fatture").get("tu"):
        extra["voce"]=f"Ho preparato la bozza di fattura di {cifra}. Verifica il documento. Per trasmetterlo dovrai confermare sul portale dell’Agenzia."
        return (f"Ho preparato la bozza di fattura per {dati['ragione sociale']} di {cifra}. "
                "Per l’invio allo SDI controlla i dati e conferma sul portale dell’Agenzia."),extra
    extra["voce"]=f"Ho preparato la bozza di fattura di {cifra}. Verifichi il documento. Per trasmetterlo dovrà confermare sul portale dell’Agenzia."
    return (f"Ho preparato la bozza di fattura per {dati['ragione sociale']} di {cifra}. "
            "Per l’invio allo SDI controlli i dati e confermi sul portale dell’Agenzia."),extra

def gestisci(env,db,spazio,testo,c,locale):
    ultima=c in ("mostrami l ultima bozza di fattura","ultima bozza di fattura","apri l ultima bozza di fattura")
    richiesta=_COMANDO.fullmatch(testo.strip().rstrip(".!?"))
    if not richiesta and not ultima:
        return
    if not locale:
        return "Per le bozze di fattura apra la scrivania sul Mac.",{}
    if ultima:
        with archivio_locale.connessione(db,_SCHEMA) as con:
            r=con.execute("SELECT testo,id FROM vi_bozze_fattura WHERE spazio=? ORDER BY aggiornato DESC LIMIT 1",(spazio,)).fetchone()
        if r:
            return "Ultima bozza salvata. Ricontrolli gli accordi prima dell’uso.",_pannello(*r)
        return "Nessuna bozza di fattura in questo progetto.",{}
    try:
        return _crea(env,db,spazio,richiesta[1])
    except (OSError,ValueError,RuntimeError):
        return "Non riesco a verificare scheda e accordi o a salvare la bozza sul Mac.",{}
