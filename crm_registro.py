"""Registro locale. I valori economici mancanti non equivalgono a zero."""
from datetime import date, datetime, time, timedelta
from decimal import Decimal, ROUND_HALF_UP
import json
import re
import secrets

from archivio_locale import connessione
from calendario_jarvis import ROMA
from crm_fonti import EMAIL, DOMINIO, CONDIVISI
import diario_jarvis

SCHEMA = (
    "CREATE TABLE IF NOT EXISTS crm_schede(id TEXT PRIMARY KEY, rev INTEGER, dati TEXT)",
    "CREATE TABLE IF NOT EXISTS crm_modifiche(id TEXT, rev INTEGER, ora TEXT, dati TEXT, PRIMARY KEY(id,rev))",
)
FASI = ("opportunità","in trattativa","preventivo inviato","in attesa","cliente","conclusa","persa","esclusa")
CANALI = ("email","telefono","WhatsApp","LinkedIn","Instagram","incontro","altro")
ESITI = ("contatto","risposta utile","appuntamento","preventivo inviato","preventivo accettato","rifiuto")
ORARI = {"":"Ore e agenda separate", "14":"Lun–ven 9–13 e 14–18","15":"Lun–ven 9–13 e 15–18"}
CHIUSE = ("conclusa","persa","esclusa")
NUMERI = ("compenso","costi","previste","ore","residue")
OPZIONI = {"soglia":None,"orario":""}


def valore(x, limite=9999999):
    if x is None or x=="":
        return None
    if not re.fullmatch(r"\d{1,7}(?:[.,]\d{1,2})?",str(x)):
        raise ValueError("Usi numeri positivi senza separatori delle migliaia, con al massimo due decimali.")
    n = Decimal(str(x).replace(",","."))
    if n > limite:
        raise ValueError("Valore fuori intervallo.")
    return float(n)


def stringa(x, limite, obbligo=False):
    if (not isinstance(x,str) or len(x)>limite or (not x.strip() and obbligo)
            or re.search(r"[\x00-\x1f<>[\]{}|]",x)):
        raise ValueError("Controlli lunghezza e caratteri dei campi di testo.")
    return x.strip()


def giorno(x):
    return date.fromisoformat(x).isoformat() if x else ""


def scelta(x, scelte):
    if x not in scelte:
        raise ValueError("Scelta non prevista.")
    return x


def commessa(d):
    if not isinstance(d,dict):
        raise ValueError("Commessa non valida.")
    dati = {k:valore(d.get(k), 99999 if k in ("previste","ore","residue") else 9999999) for k in NUMERI}
    dati.update(nome=stringa(d.get("nome",""),85,True), fine=giorno(d.get("fine")),
                stato=scelta(d.get("stato"),("stima","in corso","conclusa")))
    if dati["stato"]=="conclusa" and dati["residue"] not in (0,None):
        raise ValueError("Una commessa conclusa non può avere ore residue.")
    return dati


def profilo(d):
    r = dict(fase=scelta(d["fase"],FASI),azione=stringa(d.get("azione",""),160), data=giorno(d.get("data")),
             canale=scelta(d.get("canale",""),("",*CANALI)))
    if r["data"] and not r["azione"]:
        raise ValueError("Specifichi la prossima azione.")
    if r["fase"] in CHIUSE:
        r.update(azione="",data="")
    dominio = stringa(d.get("dominio",""),150).casefold().removeprefix("www.")
    if dominio and (not DOMINIO.fullmatch(dominio) or dominio in CONDIVISI):
        raise ValueError("Inserisca il dominio aziendale, senza percorso o protocollo.")
    email = sorted(set(x.casefold() for x in re.split(r"[\s,;]+",d.get("email","")) if x))
    if len(email)>10 or not all(EMAIL.fullmatch(x) and len(x)<=200 for x in email):
        raise ValueError("Indirizzo email non valido.")
    lavori = [commessa(j) for j in d.get("lavori",[])]
    if len(lavori)>40 or len({j["nome"].casefold() for j in lavori})!=len(lavori):
        raise ValueError("Usi nomi diversi per le commesse, fino a 40 per scheda.")
    return dict(r,email=email,dominio=dominio,lavori=lavori)


def leggi(db):
    with connessione(db,SCHEMA) as c:
        schede = {r[0]:dict(json.loads(r[2]),rev=r[1]) for r in c.execute("SELECT id,rev,dati FROM crm_schede")}
    return schede.pop("opzioni",dict(OPZIONI,rev=0)),schede


def salva(db, dati, elenco, adesso, utenti):
    ident = dati.get("id","")
    precedente = elenco.get(ident,{})
    if ident=="opzioni":
        nuovo = dict(orario=scelta(dati["orario"],ORARI), soglia=valore(dati["soglia"],99999))
    else:
        if ident and not precedente:
            raise ValueError("Scheda non disponibile, aggiorni la vista.")
        if precedente.get("nota") and precedente["origine"]!=dati.get("origine"):
            raise ValueError("Scheda modificata in Obsidian. Aggiorni la vista.")
        nuovo = profilo(dati)
        if precedente.get("origine",{}).get("fase")=="persa" and nuovo["fase"]!="persa":
            raise ValueError("Scheda chiusa in Obsidian. Per riaprirla aggiorni prima la nota.")
        if set(utenti).intersection(nuovo["email"]) or any(m.endswith("@andreadesign.it") for m in nuovo["email"]):
            raise ValueError("Indirizzo personale o interno non ammesso.")
        if not ident:
            ident = secrets.token_hex(10)
            nome = stringa(dati["nome"],100,True)
            if any(c["nome"].casefold()==nome.casefold() for c in elenco.values()):
                raise ValueError("Nome già presente, apra la scheda esistente.")
            nuovo["manuale"] = nome
        elif precedente.get("manuale"):
            nuovo["manuale"] = precedente["manuale"]
        for k,r in elenco.items():
            if k!=ident and set(nuovo["email"]).intersection(r["email"]) - set(precedente.get("email",[])):
                raise ValueError("Questo indirizzo è già collegato a un’altra scheda.")
        cronologia = list(precedente.get("attivita",[]))
        if dati.get("evento"):
            e = dati["evento"]
            nota = stringa(e["nota"],200,True)
            if diario_jarvis._RISERVATO.search(nota):
                raise ValueError("Non registri credenziali o codici nelle attività.")
            data = giorno(e["data"])
            if not data or data>adesso.date().isoformat():
                raise ValueError("Le attività già svolte richiedono una data non futura.")
            cronologia.insert(0,dict(nota=nota,data=data,canale=scelta(e["canale"],CANALI),
                                     esito=scelta(e.get("esito","contatto"),ESITI),ore=valore(e.get("ore"),24)))
            cronologia.sort(key=lambda x:x["data"], reverse=True)
        nuovo["attivita"] = cronologia
        if precedente.get("nota"):
            # Solo i campi modificati sul Mac prevalgono sulla fonte.
            for campo, valore_fonte in precedente["origine"].items():
                if nuovo[campo]==valore_fonte:
                    del nuovo[campo]
    with connessione(db,SCHEMA) as c:
        c.execute("BEGIN IMMEDIATE")
        r = c.execute("SELECT rev FROM crm_schede WHERE id=?",(ident,)).fetchone()
        rev = r[0] if r else 0
        if dati.get("rev")!=rev:
            raise ValueError("Scheda già aggiornata. Ricarichi prima di salvare.")
        corpo = json.dumps(nuovo,ensure_ascii=False)
        c.execute("INSERT OR REPLACE INTO crm_schede VALUES (?,?,?)",(ident,rev+1,corpo))
        c.execute("INSERT INTO crm_modifiche VALUES (?,?,?,?)",(ident,rev+1,adesso.isoformat(),corpo))
    return ident


def arrotonda(n):
    return float(n.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def calcola(j, soglia):
    ricavo,costi,previste,ore,residue = (Decimal(str(j[k])) if j[k] is not None else None for k in NUMERI)
    finita = j["stato"]=="conclusa"
    stima = j["stato"]=="stima"
    margine = ricavo-costi if ricavo is not None and costi is not None else None
    if finita:
        durata = ore
    elif stima:
        durata = previste
    else:
        durata = (ore+residue if ore is not None and residue is not None else
                  previste if previste is not None and ore is not None and ore<previste else None)
    allarmi = []
    resa = margine/durata if margine is not None and durata else None
    if margine is not None and margine<=0:
        allarmi.append("Margine diretto non positivo")
    if ore is not None and previste and (ore>previste or not finita and ore==previste):
        allarmi.append("Ore previste esaurite")
    if durata and previste and durata>previste and not allarmi:
        allarmi.append("Stima oltre il piano")
    if soglia is not None and resa is not None and resa<Decimal(str(soglia)):
        allarmi.append("Resa sotto soglia")
    mancanti = [nome for nome,v in (("compenso",ricavo),("costi",costi),("ore a consuntivo",None if finita and not ore else ore)) if v is None and (nome!="ore a consuntivo" or not stima)]
    if not durata and not finita:
        mancanti.append("ore previste" if stima else "stima a finire")
    restano = None
    if j["stato"]=="in corso":
        if residue is not None:
            restano = float(residue)
        elif durata is not None and ore is not None and durata>ore:
            restano = float(durata-ore)
    return dict(margine=arrotonda(margine) if margine is not None else None,
                percentuale=arrotonda(100*margine/ricavo) if margine is not None and ricavo else None,
                resa=arrotonda(resa) if resa is not None else None,
                tipo="consuntivo" if finita else "stima", restano=restano, allarmi=allarmi,mancanti=mancanti)


def ore_libere(ora, fine, orario, eventi):
    """Ore utili dopo gli impegni, unendo sovrapposizioni e tagliando le pause."""
    totale = 0
    data = ora.date()
    while data<=fine:
        if data.weekday()<5:
            for a,b in ((9,13),(int(orario),18)):
                inizio = max(ora.timestamp(),datetime.combine(data,time(a),ROMA).timestamp())
                limite = datetime.combine(data,time(b),ROMA).timestamp()
                for e in sorted(eventi,key=lambda e:e["inizio"]):
                    if e["fine"]<=inizio or e["inizio"]>=limite:
                        continue
                    totale += max(0,e["inizio"]-inizio)
                    inizio = max(inizio,e["fine"])
                totale += max(0,limite-inizio)
        data += timedelta(days=1)
    return round(totale/3600,2)


def carico(ora, lavori, opzioni, agenda):
    fine = ora.date()+timedelta(days=6)
    attivi = [l for l in lavori if l["stato"]=="in corso"]
    in_scadenza = [l for l in attivi if l["fine"] and l["fine"]<=fine.isoformat()]
    ore = round(sum(l["restano"] or 0 for l in in_scadenza),2)
    ok = agenda.get("stato")=="ok" and agenda.get("principale") is True
    eventi = agenda.get("eventi",[]) if ok else []
    orario = opzioni["orario"] if ok else ""
    libere = ore_libere(ora,fine,orario,eventi) if orario else None
    rischi = []
    if orario:
        for giorno in sorted({l["fine"] for l in in_scadenza}):
            richiesta = sum(l["restano"] or 0 for l in in_scadenza if l["fine"]<=giorno)
            spazio = ore_libere(ora,date.fromisoformat(giorno),orario,eventi)
            if richiesta>spazio:
                rischi.append(f"Entro il {giorno} mancano {richiesta-spazio:.2f} ore.")
    return dict(fino=fine.isoformat(), ore=ore, disponibili=libere, eventi=len(eventi) if ok else None,
                incompleti=sum(not l["fine"] or l["restano"] is None for l in attivi),rischi=rischi)
