"""Orchestratore commerciale locale. Il canale WhatsApp riceve solo conteggi."""
from datetime import datetime, timedelta, time
import re
import sqlite3
import threading
import time as clock

import calendario_jarvis as calendario
import crm_fonti as fonti
import crm_registro as registro
import crm_vault
import diario_jarvis
import diagnostica
import comprensione

_LOCK = threading.RLock()
_CACHE = {}
ERRORI = (OSError,sqlite3.Error,ValueError,diario_jarvis.AzioneFile)


def attivo(env):
    return bool(env.get("JARVIS_CRM_GMAIL") and env.get("JARVIS_MARK_III_CRONOLOGIA"))


def caselle(env):
    gmail=env["JARVIS_CRM_GMAIL"].lower()
    altra=env.get("JARVIS_CRM_IMAP","").strip().lower()
    return (gmail,altra) if altra and altra!=gmail else (gmail,)


def contatti(root, account, personalizzati):
    origine, problemi = fonti.schede(root,account)
    for c in origine:
        c["canale"]=next((x for x in registro.CANALI if re.search(r"\b"+x+r"\b",c["canale"],re.I)), "")
        c["origine"]={k:c[k] for k in ("email","dominio","canale","fase")}
    indice = {c["id"]:c for c in origine}
    if len(indice)!=len(origine):
        raise ValueError("Identificativo duplicato nel vault.")
    for ident, dati in personalizzati.items():
        if ident not in indice:
            if not dati.get("manuale"):
                problemi+=1
                continue
            indice[ident]=dict(nome=dati["manuale"],id=ident,nota="",stato_fonte="",preventivi=[])
        c=indice[ident]
        c.update(dati)
        if c.get("origine",{}).get("fase")=="persa":
            c.update(fase="persa",azione="",data="")
    for c in indice.values():
        for k,v in dict(rev=0,lavori=[],azione="",data="",attivita=[],messaggi=None,scambi=[]).items():
            c.setdefault(k,v)
    try:
        fonti.importi_storici(root,indice.values())
    except ERRORI:
        problemi+=1
    return list(indice.values()),problemi


def valuta(c,oggi,soglia):
    termine=(oggi+timedelta(days=6)).isoformat()
    data=oggi.isoformat()
    avvisi=[]
    if c["fase"] not in registro.CHIUSE:
        if c["data"] and c["data"]<=termine:
            avvisi.append((c["data"],c["azione"],"azione"))
        if c["fase"] in ("opportunità","in trattativa","in attesa","preventivo inviato"):
            for p in c["preventivi"]:
                scade=p["scadenza"]
                if scade and scade<=termine:
                    avvisi.append((scade,"Verificare validità dell’offerta"+(" (data calcolata)" if p["calcolata"] else ""),"offerta"))
        if c["scambi"]:
            s = c["scambi"][0]
            if s["tipo"]=="ricevuta" and not s["letta"] and s["criterio"]=="indirizzo":
                avvisi.append((s["quando"][:10],"Email da verificare prima di un sollecito","risposta"))
    for j in c["lavori"]:
        j.update(registro.calcola(j,soglia))
        if j["stato"]=="in corso" and j["fine"] and j["fine"]<=termine:
            avvisi.append((j["fine"],"Consegna · "+j["nome"],"commessa"))
    c["avvisi"]=[dict(data=d,testo=t,tipo=k,oggi=d<=data) for d,t,k in sorted(avvisi)]


def agenda(ora):
    fine=datetime.combine(ora.date()+timedelta(days=7),time.min,calendario.ROMA)
    return calendario.consulta(ora,fine)


def risultati(elenco):
    kpi={}
    def riga(canale):
        return kpi.setdefault(canale or "non indicato",dict(schede=0,clienti=0,ore=None,senza_ore=0,proposta="",
                                  **dict.fromkeys(registro.ESITI,0)))
    for c in elenco:
        k=riga(c["canale"])
        k["schede"]+=1
        k["clienti"]+=int(c["fase"]=="cliente")
        for evento in c["attivita"]:
            k=riga(evento["canale"])
            k[evento["esito"]]+=1
            if evento["ore"] is not None:
                k["ore"]=round((k["ore"] or 0)+evento["ore"],2)
            else:
                k["senza_ore"]+=1
    for k in kpi.values():
        if k["preventivo inviato"] and not k["preventivo accettato"]:
            k["proposta"]="Verificare gli esiti delle offerte prima di preparare altre proposte"
        elif k["risposta utile"] and not k["appuntamento"]:
            k["proposta"]="Valutare una domanda più chiara per concordare un appuntamento"
        elif k["contatto"]>=3 and not (k["risposta utile"] or k["appuntamento"] or k["preventivo accettato"]):
            k["proposta"]="Verificare le risposte e rivedere la selezione dei destinatari"
    return kpi


def quadro(env, *, reale, forza=False, esporta=False, modifica=None):
    if not attivo(env):
        raise ValueError("CRM non configurato.")
    db=env["JARVIS_MARK_III_CRONOLOGIA"]
    utenti=caselle(env)
    account=utenti[0]
    root=diario_jarvis.lettura(env)
    if not root or not root.is_dir():
        raise OSError("Vault non disponibile.")
    ora=datetime.now(calendario.ROMA)
    chiave=(str(db),str(root),utenti,reale)
    with _LOCK:
        cache=_CACHE.get(chiave)
        if not forza and modifica is None and cache and (not esporta or cache[1]["vault"]=="sincronizzato") and clock.monotonic()-cache[0]<60 and cache[1]["giorno"]==ora.date().isoformat():
            return cache[1]
        opzioni,extra=registro.leggi(db)
        elenco,problemi=contatti(root,account,extra)
        salvato=None
        if modifica is not None:
            if not modifica:
                raise ValueError("Mancano i campi.")
            salvato=registro.salva(db,modifica,{c["id"]:c for c in elenco},ora,utenti)
            _CACHE.pop(chiave,None)
            opzioni,extra=registro.leggi(db)
            elenco,problemi=contatti(root,account,extra)
        prova=dict(stato="prova",richieste=[],associati=None)
        posta=dict(prova,caselle={u:prova for u in utenti})
        cal={}
        if reale:
            posta=fonti.unisci(elenco,utenti)
            try:
                cal=agenda(ora)
            except ERRORI:
                pass
        for c in elenco:
            valuta(c,ora.date(),opzioni["soglia"])
        elenco.sort(key=lambda c:(c["avvisi"][0]["data"] if c["avvisi"] else "9999",c["nome"].casefold()))
        lavori=[l for c in elenco for l in c["lavori"]]
        carico=registro.carico(ora,lavori,opzioni,cal)
        kpi=risultati(elenco)
        q=dict(contatti=elenco, posta=posta, gmail=posta["caselle"][account], giorno=ora.date().isoformat(), account=account, opzioni=opzioni,
               carico=carico, kpi=kpi, problemi=problemi, salvato=salvato, vault="lettura",
               esiti=registro.ESITI,fasi=registro.FASI,canali=registro.CANALI,orari=registro.ORARI)
        if (esporta or modifica) and diario_jarvis.radice(env) == root:
            try:
                crm_vault.pubblica(root,q)
                q["vault"]="sincronizzato"
            except ERRORI:
                q["vault"]="aggiornamento sospeso · verificare le note CRM"
        _CACHE[chiave]=(clock.monotonic(),dict(q,salvato=None))
        return q


def sintesi(q):
    cont=q["contatti"]
    azioni=[(c,a) for c in cont for a in c["avvisi"]]
    urgenti=sum(a["oggi"] for c,a in azioni)
    rischi=sum(bool(l["allarmi"]) for c in cont for l in c["lavori"] if l["stato"]=="in corso")
    voce="una scheda" if len(cont)==1 else f"{len(cont)} schede"
    breve=f"CRM, {voce}. Verifiche entro oggi, {urgenti}. Commesse da controllare, {rischi}."
    righe=[a["data"]+" · "+c["nome"]+" · "+a["testo"] for c,a in azioni]
    for c in cont:
        for j in c["lavori"]:
            if j["stato"]=="in corso" and j["allarmi"]:
                righe.append(c["nome"]+" · "+j["nome"]+" · "+", ".join(j["allarmi"]))
    righe.extend(q["carico"]["rischi"])
    if q["posta"]["stato"]!="ok":
        breve+=" Storico di posta incompleto."
    return breve,righe


def comando(testo,env,reale,remoto=False):
    c=comprensione.parole(testo)
    perse=bool(re.search(r"\b(?:clienti persi|trattative perse|opportunità perse)\b",c))
    if not (perse or re.search(r"\b(?:risultati per canale|crm|c r m|commesse|redditività|scadenze commerciali|solleciti|opportunità commerciali|carico di lavoro|follow up commerciali)\b",c)
            or re.match(r"^(?:chi devo ricontattare|quali clienti devo ricontattare|quali preventivi scadono)",c)):
        return None
    diagnostica.segna(intento="gestione commerciale",strumento="CRM locale",fallback="")
    if re.search(r"\b(?:invia|manda|scrivi|contatta|spedisci|elimina|cancella|modifica|aggiungi|registra|salva|crea)\b",c):
        return "Signore, nessun invio o modifica. Può aggiornare le schede nel CRM sul Mac.",{}
    if not attivo(env):
        return "Signore, il CRM non è configurato.",{}
    try:
        q=quadro(env,reale=reale,forza="aggiorna" in c,esporta=True)
    except ERRORI:
        return "Signore, il CRM non è accessibile. Controlli il vault e l’archivio locale.",{}
    breve,righe=sintesi(q)
    titolo="CRM · priorità"
    if re.search("commesse|redditività|carico di lavoro",c):
        titolo="Commesse e carico"
        lavori=[(x,j) for x in q["contatti"] for j in x["lavori"]]
        breve=(f"Commesse registrate, {len(lavori)}. Ore residue note con consegna entro sette giorni, {q['carico']['ore']}."
               if lavori else "Nessuna commessa registrata. Per stimare il margine servono compenso, costi e ore.")
        if q["carico"]["disponibili"] is not None:
            breve+=f" Ore disponibili, {q['carico']['disponibili']}."
        righe=[f"{x['nome']} · {j['nome']} · {j['tipo']} · "+
               (f"{j['resa']} €/ora" if j["resa"] is not None else "dati insufficienti") for x,j in lavori]
        righe+=q["carico"]["rischi"]
    elif "risultati per canale" in c:
        titolo="Risultati per canale"
        breve="Mostro gli esiti registrati a mano. Le email ricevute non contano come risposte utili."
        righe=[f"{k} · {r['risposta utile']} risposte utili · {r['appuntamento']} appuntamenti · "
               f"{r['preventivo accettato']} preventivi accettati · {r['proposta']}" for k,r in q["kpi"].items()]
    elif perse:
        titolo="Trattative perse"
        chiuse=[x for x in q["contatti"] if x["fase"]=="persa"]
        breve=f"Trattative perse, {len(chiuse)}. Nessun sollecito previsto per queste schede."
        righe=[x["nome"]+" · "+x["stato_fonte"] if x.get("origine",{}).get("fase")=="persa"
               else x["nome"]+" · persa" for x in chiuse]
    elif "crm" in c and "scadenze" not in c:
        titolo="Registro commerciale"
        nome=re.search(r"\bcrm (?:di |per )?(.+)$",c)
        schede=[x for x in q["contatti"] if not nome or nome[1] in comprensione.parole(x["nome"])]
        righe=[f"{x['nome']} · {x['fase']} · Email {x['messaggi'] if x['messaggi'] is not None else 'non verificato'}"
               +(f" · {x['data']} {x['azione']}" if x["azione"] else "") for x in schede]
        if nome:
            breve=f"Schede corrispondenti, {len(schede)}."
            if len(schede)==1:
                x=schede[0]
                breve+=f" Stato, {x['fase']}."
                if x["fase"]=="persa":
                    breve+=" Nessun sollecito previsto."
                if q["posta"]["stato"]!="ok":
                    breve+=" Storico di posta incompleto."
                if x["messaggi"] is not None:
                    breve+=f" Messaggi associati, {x['messaggi']}, di cui {x['diretti']} per indirizzo."
                else:
                    breve+=" Storico email non verificabile."
                if x["scambi"]:
                    ultimo=x["scambi"][0]
                    righe.append(ultimo["casella"]+" · "+f"Ultima email {ultimo['tipo']} · {ultimo['quando']} · per {ultimo['criterio']}")
                righe.extend(f"{p['nota']} · {p['scadenza'] or 'da verificare'}"+(" (calcolata)" if p["calcolata"] else "") for p in x["preventivi"])
                righe+=[a["data"]+" · "+a["testo"] for a in x["avvisi"]]
    if remoto:
        return "Signore, "+breve+" Dettagli sul Mac.",{}
    return "Signore, "+breve,{"pannello":"lettura","dati_pannello":{"titolo":titolo,
                "testo":"\n".join(righe or ["Nessuna voce da mostrare."])+f"\n\nObsidian · {q['vault']}"}}


def esclusioni(env):
    """Include esclusi e contatti con canali diversi dall'email, oltre alla posta inviata."""
    utenti=caselle(env)
    account=utenti[0]
    root=diario_jarvis.lettura(env)
    if not root:
        raise OSError("Vault non disponibile.")
    _,extra=registro.leggi(env["JARVIS_MARK_III_CRONOLOGIA"])
    schede,problemi=contatti(root,account,extra)
    if problemi:
        raise OSError("Anagrafiche incomplete.")
    if not schede:
        raise OSError("Nessuna anagrafica disponibile per il confronto.")
    domini={c["dominio"] for c in schede if c["dominio"]}
    email={e for c in schede for e in c["email"]}
    for utente in utenti:
        email.update(r[3] for r in fonti.corrispondenza(utente) if r[2] and r[3] and r[3] not in utenti)
    domini.update(e.rsplit("@",1)[1] for e in email if "@" in e)
    return domini-fonti.CONDIVISI


def briefing(env,reale):
    if not attivo(env):
        return None
    try:
        return sintesi(quadro(env,reale=reale,esporta=True))
    except ERRORI:
        return "Controllo CRM incompleto.",["Registro locale non accessibile."]
