"""Fattura ordinaria italiana di una ditta individuale, una prestazione. Solo esportazione.
Schemi di www.fatturapa.gov.it/it/norme-e-regole/documentazione-fattura-elettronica/formato-fatturapa/
Import XMLDSig W3C risolto sul Mac. Nessun XML esterno è accettato.
"""
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo
import re
import subprocess
from xml.etree import ElementTree as ET
import fonti_vault

NS="http://ivaservizi.agenziaentrate.gov.it/docs/xsd/fatture/v1.2"
CAMPI=set("""nome cognome iva indirizzo cap comune provincia cliente piva sede capCliente
comuneCliente provinciaCliente codice pec numero data progressivo causale importo regime
natura riferimento bollo pagamento bozza""".split())
SCHEMI=Path(__file__).parent/"schemi"
SCADENZA=date(2027,1,11)

def venditore(env):
    """Solo la partita IVA del titolare, se univoca nella fonte. Niente deduzioni dai clienti."""
    try:
        root=fonti_vault.radice(env)
        fonti_vault.guida(root,{"fatture","fiscali"})
        fonte=Path("sources/06 - Dati fiscali e amministrativi.md")
        valori={m for _,s in fonti_vault._righe(root,fonte)
                if "partita iva" in s.lower() and not fonti_vault.PERICOLO.search(s)
                for m in re.findall(r"(?<!\d)([0-9]{11})(?!\d)",s) if valida_iva(m)}
        return {"iva":valori.pop()} if len(valori)==1 else {}
    except (OSError,ValueError,TypeError):
        return {}

def valida_iva(s):
    if not re.fullmatch("[0-9]{11}",s) or s=="00000000000":
        return False
    return sum(int(x) if i%2==0 else (int(x)*2-9 if int(x)>4 else int(x)*2)
               for i,x in enumerate(s))%10==0

def oggi():
    return datetime.now(ZoneInfo("Europe/Rome")).date()

def schema_attuale():
    return "124" if oggi()>=SCADENZA else "123"


def controlla(xml):
    versione=schema_attuale()
    schema=SCHEMI/("ordinaria"+versione+".xsd")
    try:
        esito=subprocess.run(["/usr/bin/xmllint","--nonet","--noout","--schema",str(schema),"-"],
                            input=xml,capture_output=True,timeout=8,env={"XML_CATALOG_FILES":""})
    except (OSError,subprocess.TimeoutExpired):
        raise ValueError("Validatore XML non disponibile. Esportazione bloccata.") from None
    if esito.returncode:
        # Non restituire gli errori libxml perché possono includere il contenuto fiscale.
        m=re.search(rb"Element '([A-Za-z]+)'",esito.stderr)
        campo=" Controlli il campo "+m[1].decode()+"." if m else ""
        raise ValueError("Verifica dello schema XML non superata."+campo)
    return "1.2."+versione[-1]

def crea(d, *, verifica=True):
    if set(d)!=CAMPI or any(not v for k,v in d.items() if k not in ("pec","bozza")):
        raise ValueError("Completi i campi della fattura e verifichi il trattamento fiscale.")
    if not all(valida_iva(d[k]) for k in ("iva","piva")) or d["iva"]==d["piva"]:
        raise ValueError("Verifichi le due partite IVA italiane.")
    for k,regola in (("cap","[0-9]{5}"),("capCliente","[0-9]{5}"),("provincia","[A-Z]{2}"),
        ("provinciaCliente","[A-Z]{2}"),("codice","[A-Z0-9]{7}"),("progressivo","[a-zA-Z0-9]{1,5}"),
        ("numero",r"(?=.*[0-9])[A-Za-z0-9./_-]{1,20}"),("data",r"[0-9]{4}-[0-9]{2}-[0-9]{2}"),
        ("importo",r"[0-9]{1,10}(?:[.,][0-9]{1,2})?")):
        if not re.fullmatch(regola,d[k]):
            raise ValueError("Controlli il campo "+k+".")
    try:
        if date.fromisoformat(d["data"])>oggi():
            raise ValueError
    except ValueError:
        raise ValueError("Controlli la data del documento.") from None
    if d["pec"] and (d["codice"]!="0000000" or not re.fullmatch(r"[a-zA-Z0-9._+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}",d["pec"])):
        raise ValueError("Per il recapito PEC controlli indirizzo e codice 0000000.")
    if d["codice"]=="XXXXXXX" or d["regime"]!="RF19" or d["natura"]!="N2.2" or d["bollo"] not in ("no","assolto","addebitato"):
        raise ValueError("Caso non supportato qui. Completi il documento nel portale dell’Agenzia.")
    cifra=Decimal(d["importo"].replace(",","."))
    if cifra<=0:
        raise ValueError("L’importo deve essere positivo.")
    totale=cifra+(Decimal("2") if d["bollo"]=="addebitato" else Decimal("0"))
    def nodo(parent,nome,valore=None):
        e=ET.SubElement(parent,nome)
        if valore is not None:
            e.text=str(valore)
        return e
    def sede(p,via,suffisso):
        s=nodo(p,"Sede")
        for chiave,campo in (("Indirizzo",via),("CAP","cap"+suffisso),("Comune","comune"+suffisso),
                            ("Provincia","provincia"+suffisso)):
            nodo(s,chiave,d[campo])
        nodo(s,"Nazione","IT")
    def soggetto(h,tipo,piva):
        p=nodo(h,tipo)
        a=nodo(p,"DatiAnagrafici")
        i=nodo(a,"IdFiscaleIVA")
        nodo(i,"IdPaese","IT")
        nodo(i,"IdCodice",piva)
        return p,a,nodo(a,"Anagrafica")
    root=ET.Element("p:FatturaElettronica",{"xmlns:p":NS,"versione":"FPR12"})
    h=nodo(root,"FatturaElettronicaHeader")
    t=nodo(h,"DatiTrasmissione")
    tr=nodo(t,"IdTrasmittente")
    nodo(tr,"IdPaese","IT")
    nodo(tr,"IdCodice",d["iva"])
    nodo(t,"ProgressivoInvio",d["progressivo"])
    nodo(t,"FormatoTrasmissione","FPR12")
    nodo(t,"CodiceDestinatario",d["codice"])
    if d["pec"]:
        nodo(t,"PECDestinatario",d["pec"])
    p,a,x=soggetto(h,"CedentePrestatore",d["iva"])
    nodo(x,"Nome",d["nome"])
    nodo(x,"Cognome",d["cognome"])
    nodo(a,"RegimeFiscale",d["regime"])
    sede(p,"indirizzo","")
    p,a,x=soggetto(h,"CessionarioCommittente",d["piva"])
    nodo(x,"Denominazione",d["cliente"])
    sede(p,"sede","Cliente")
    body=nodo(root,"FatturaElettronicaBody")
    doc=nodo(nodo(body,"DatiGenerali"),"DatiGeneraliDocumento")
    for k,v in (("TipoDocumento","TD01"),("Divisa","EUR"),("Data",d["data"]),("Numero",d["numero"])):
        nodo(doc,k,v)
    if d["bollo"]!="no":
        bollo=nodo(doc,"DatiBollo")
        nodo(bollo,"BolloVirtuale","SI")
        nodo(bollo,"ImportoBollo","2.00")
    nodo(doc,"ImportoTotaleDocumento",f"{totale:.2f}")
    nodo(doc,"Causale","Pagamento - "+d["pagamento"])
    beni=nodo(body,"DatiBeniServizi")
    linee=[(d["causale"],cifra)]
    if d["bollo"]=="addebitato":
        linee.append(("Addebito bollo",Decimal("2.00")))
    for n,(descrizione,valore) in enumerate(linee,1):
        l=nodo(beni,"DettaglioLinee")
        for k,v in (("NumeroLinea",n),("Descrizione",descrizione),("PrezzoUnitario",f"{valore:.2f}"),
                    ("PrezzoTotale",f"{valore:.2f}"),("AliquotaIVA","0.00"),("Natura",d["natura"])):
            nodo(l,k,v)
    riepilogo=nodo(beni,"DatiRiepilogo")
    for k,v in (("AliquotaIVA","0.00"),("Natura",d["natura"]),("ImponibileImporto",f"{totale:.2f}"),
                ("Imposta","0.00"),("RiferimentoNormativo",d["riferimento"])):
        nodo(riepilogo,k,v)
    ET.indent(root)
    raw=ET.tostring(root,encoding="utf-8",xml_declaration=True)
    schema=controlla(raw) if verifica else "1.2."+schema_attuale()[-1]
    return dict(xml=raw.decode(),nome=f"IT{d['iva']}_{d['progressivo']}.xml",
                totale=f"{totale:.2f}",schema=schema)
