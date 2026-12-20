"""Fonti di lavoro in sola lettura. Non esportare il CRM durante l'apertura della pagina."""
from dataclasses import dataclass
from datetime import datetime
import sqlite3
import registro_vault
import fonti_vault
import re
import time
import crm
import resoconto
import posta_mac
from . import sintesi

@dataclass(frozen=True)
class Mail:
    ident: int
    mittente: str
    oggetto: str
    anteprima: str
    ora: float
    livello: int

def non_lette(*, tutte=False):
    _, indice=posta_mac._archivi()
    ora=time.time()
    with posta_mac._apri(indice) as db:
        caselle=db.execute("SELECT COUNT(*) FROM mailboxes WHERE lower(url) LIKE '%/inbox'").fetchone()[0]
        if not caselle:
            raise OSError("Nessuna casella locale")
        righe=db.execute("""WITH cartelle AS (SELECT rowid FROM mailboxes WHERE lower(url) LIKE '%/inbox'),
                  entrate AS (SELECT rowid AS id FROM messages WHERE mailbox IN cartelle
                              UNION SELECT message_id FROM labels WHERE mailbox_id IN cartelle)
             SELECT m.rowid,a.address,s.subject,r.summary,m.date_received
             FROM entrate i JOIN messages m ON m.rowid=i.id
             LEFT JOIN addresses a ON a.rowid=m.sender LEFT JOIN subjects s ON s.rowid=m.subject
             LEFT JOIN summaries r ON r.rowid=m.summary
             WHERE m.deleted=0 AND m.read=0 AND m.date_received BETWEEN ? AND ?
             ORDER BY m.date_received DESC, m.rowid DESC""",(ora-7*86400,ora))
        elenco=[]
        for ident,da,oggetto,estratto,ts in righe:
            da,oggetto,estratto=da or "",oggetto or "",estratto or ""
            urgenza=sintesi.priorita(da,oggetto,estratto)
            if tutte or urgenza is not None:
                elenco.append(Mail(ident,da,oggetto,estratto,ts,urgenza if urgenza is not None else 3))
    return elenco if tutte else sorted(elenco,key=lambda m:m.livello)

def commerciale(env,reale):
    if not crm.attivo(env):
        return "CRM non configurato.", "Margini non verificati."
    q=crm.quadro(env,reale=reale,esporta=False)
    azioni=[(a["data"],c["nome"],a["testo"]) for c in q["contatti"] for a in c["avvisi"]]
    rischi=[(c["nome"],l["allarmi"]) for c in q["contatti"] for l in c["lavori"]
            if l["stato"]=="in corso" and l["allarmi"]]
    limiti=bool(q["problemi"] or q["posta"]["stato"]!="ok")
    if azioni:
        data,nome,azione=min(azioni)
        punto=f"{sintesi.breve(nome,45)} · {sintesi.breve(azione,80)} entro il {data}."
        if len(azioni)>1:
            punto+=f" Altre verifiche, {len(azioni)-1}."
    else:
        punto="Nessuna scadenza segnalata nelle schede consultate."
    if limiti:
        punto+=" Dati CRM parziali."
    rischio="Nessun allarme nelle commesse consultate."
    if rischi:
        nome,motivi=rischi[0]
        rischio=f"Verifichi {sintesi.breve(nome,40)}. {sintesi.breve(', '.join(motivi),95)}."
    elif q["carico"]["rischi"]:
        rischio=sintesi.breve(q["carico"]["rischi"][0])
    return punto,rischio

def compiti(env):
    if env.get("JARVIS_BANCA_PRIORITARIA")!="1":
        return ""
    try:
        db=env["JARVIS_MARK_III_CRONOLOGIA"]
        root=fonti_vault.radice(env)
        fonti_vault.guida(root,{"compiti","scadenze","clienti"})
        nomi=registro_vault.elenco(root,db,"compito")
        aperti=[]
        limite=len(nomi)>40
        for nome in nomi[:40]:
            try:
                testo=registro_vault.leggi(root,db,registro_vault.percorso(nome))
                aperti.extend(re.findall(r"(?m)^\s*[-*] \[ \] +(.+)$",testo))
            except (OSError,ValueError):
                limite=True
        r=(f" Compiti aperti, {len(aperti)}. {sintesi.breve(aperti[0],72)}." if aperti else "")
        return r+(" Registro compiti parziale." if limite else "")
    except (OSError,ValueError,KeyError,sqlite3.Error):
        return " Compiti non verificati."

def prepara(env,reale):
    ora=datetime.now(resoconto.agenda.ROMA)
    from . import regole
    config=regole.leggi()
    piano=regole.piano()
    sezioni=piano.sezioni(config["Ordine"])
    if not sezioni:
        return "Tutte le sezioni del briefing sono sospese.",{}
    posta=alternativa=agenda=clienti=rischi=""
    if "Posta" in sezioni:
        try:
            mail=non_lette()
            if piano.solo_urgenti or piano.urgenti_briefing:
                mail=[m for m in mail if m.livello==0]
            alternativa=f"Posta. Messaggi da valutare, {len(mail)}. Urgenti, {sum(m.livello==0 for m in mail)}. Verifichi l’elenco sullo schermo."
            if mail:
                m=mail[0]
                posta=f"{len(mail)} da valutare. Prima · {sintesi.breve(m.oggetto,70)}. "+sintesi.azione(m.oggetto+" "+m.anteprima)
            elif piano.solo_urgenti or piano.urgenti_briefing:
                posta="Nessuna mail urgente tra le non lette sul Mac negli ultimi sette giorni."
            else:
                from .regole import parlato
                posta=("Tra le mail non lette degli ultimi sette giorni sul Mac non ci sono priorità."
                       if parlato() else "Nessuna priorità tra le non lette sincronizzate negli ultimi sette giorni.")
        except (OSError,sqlite3.Error):
            posta=alternativa="Posta non verificata. Controlli la posta sul computer."
    if "Agenda" in sezioni:
        try:
            agenda=resoconto.appuntamenti(ora)[0]
        except (OSError,ValueError,KeyError,sqlite3.Error,TimeoutError):
            agenda="Agenda non verificata."
        agenda+=compiti(env)
    if {"Clienti","Commesse"}.intersection(sezioni):
        try:
            clienti,rischi=commerciale(env,reale)
        except crm.ERRORI+(KeyError,TypeError):
            clienti,rischi="Scadenze CRM non verificate.","Margini e carico non verificati."
    from .risposte import presenta,profilo
    op=profilo("briefing")
    if posta.startswith("Posta non verificata."):
        posta=presenta(posta,op,voce=True)
    if op.get("semplice"):
        if clienti.startswith("Nessuna scadenza segnalata nelle schede consultate."):
            clienti=presenta(clienti,op,voce=True)
        if clienti in ("CRM non configurato.","Scadenze CRM non verificate."):
            clienti=presenta(clienti,op,voce=True)
        if agenda in ("Agenda non verificata.","L’agenda non è verificabile."):
            agenda=presenta(agenda,op,voce=True)
        if rischi in ("Nessun allarme nelle commesse consultate.","Margini non verificati.","Margini e carico non verificati."):
            rischi=presenta(rischi,op,voce=True)
    voci=[{"nome":titolo,"valore":s} for titolo,s in (
        ("Posta",posta),("Agenda",agenda),("Clienti",clienti),("Commesse",rischi))]
    alternative=[alternativa,"Verifichi gli impegni sullo schermo.",
                 "Controlli le scadenze dei clienti sullo schermo.","Verifichi le commesse sullo schermo."]
    tabella={v["nome"]:(v,a) for v,a in zip(voci,alternative)}
    coppie=[tabella[nome] for nome in sezioni]
    voci=[v for v,a in coppie]
    alternative=[presenta(a,op,voce=True) for v,a in coppie]
    from .registro import pronuncia
    voce="\n".join(pronuncia(a if config["Voce"]=="riservata" or piano.riservata else v["valore"] if v["valore"].startswith(v["nome"]+" ") else
                                   v["nome"]+". "+v["valore"],a) for v,a in zip(voci,alternative))
    return "\n".join(v["valore"] if v["valore"].startswith(v["nome"]+" ") else
                     v["nome"]+". "+v["valore"] for v in voci), {
        "voce":voce,"pannello":"diagnostica","dati_pannello":{"titolo":f"Priorità AndreaDesign · {ora:%d/%m %H:%M}","voci":voci}}
