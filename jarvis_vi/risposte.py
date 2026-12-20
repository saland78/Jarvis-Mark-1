"""Presentazione dopo l'esecuzione, separata dai payload e dai consensi."""
import re
from . import regole
from .procedure import norm, temi

_NATURALE={
    "Nessuna scadenza segnalata nelle schede consultate.":"Le schede disponibili non segnalano scadenze.",
    "Nessun allarme nelle commesse consultate.":"Le commesse che ho controllato non segnalano problemi.",
    "Scadenze CRM non verificate.":"Non ho potuto controllare le scadenze dei clienti.",
    "CRM non configurato.":"L’archivio clienti non è configurato.",
    "Margini non verificati.":"Non ho potuto controllare i margini.",
    "Margini e carico non verificati.":"Non ho potuto verificare i margini e il carico di lavoro.",
    "Compiti non verificati.":"Non ho potuto controllare i compiti.",
    "L’agenda non è verificabile.":"Non riesco ad accedere all’agenda.",
    "Agenda non verificata.":"Non ho potuto controllare l’agenda.",
    "Dati CRM parziali.":"Mancano alcuni dati dei clienti.",
    "Registro compiti parziale.":"Ho potuto controllare solo parte dei compiti.",
    "Registro compiti non verificato.":"Non ho potuto controllare i compiti.",
    "Non vedo altri impegni oggi nei calendari consultati.":"Per oggi l’agenda sul Mac è libera.",
    "Non risultano appuntamenti nei calendari consultati.":"Per il periodo richiesto l’agenda sul Mac è libera.",
    "La copia locale di Mail non è disponibile.":"Non riesco ad accedere a Mail sul Mac.",
    "Verifichi l’elenco sullo schermo.":"Trova l’elenco sullo schermo.",
    "Verifichi gli impegni sullo schermo.":"Gli impegni sono sullo schermo.",
    "Controlli le scadenze dei clienti sullo schermo.":"Le scadenze dei clienti sono sullo schermo.",
    "Verifichi le commesse sullo schermo.":"Le commesse sono sullo schermo.",
    "Non sono riuscito a completare la richiesta.":"Non ho potuto completare la richiesta.",
}
_TU={
    "mi dica":"dimmi","mi indichi":"indicami","può":"puoi","controlli":"controlla",
    "verifichi":"verifica","prepari":"prepara","riapra":"riapri","ricontrolli":"ricontrolla","importi il file":"importa il file","apra":"apri","scelga":"scegli",
    "selezioni":"seleziona","riprovi":"riprova","consulti":"consulta","indichi":"indica",
    "proceda":"procedi","attenda":"attendi","trova l’elenco":"trovi l’elenco","vuole":"vuoi",
    "preferisce":"preferisci","desidera":"desideri","ha chiesto":"hai chiesto","la ascolto":"ti ascolto",
    "le suggerisco":"ti suggerisco","le consiglio":"ti consiglio","le mostro":"ti mostro",
    "le serve":"ti serve","si prenda":"prenditi","la sua conferma":"la tua conferma",
    "sono qui per lei":"sono qui per te","e lei, come sta":"e tu, come stai",
    "gestisca":"gestisci","chiuda":"chiudi","dica":"di’","provi":"prova","ha ricevuto":"hai ricevuto",
    "per quale vuole":"per quale vuoi","sul mac può":"sul Mac puoi",
    "il suo direttore":"il tuo direttore","il suo assistente":"il tuo assistente",
}
_APPELLO=re.compile(r"^(?:(Buongiorno|Buonasera|Buon pomeriggio|Bentornato a casa|Sono qui), )?Signore([,!.?])\s*",re.I)
_FRASI=re.compile(r"(?<=[.!?]) +(?=[A-ZÀÈÉÌÒÙ])")
_INIZIO=re.compile(r"(?i)^(?:"+"|".join(re.escape(s) for s in _TU)+r")\b")
_LETTURA=re.compile(r"\b(parola per parola|testo integrale|per intero|integralmente|alla lettera|testualmente)\b")
_VINCOLI=re.compile(r"\b(conferm\w*|annull\w*|non|mai|nessun\w*|senza|salvo|esclus\w*|solo|attenzione|manca\w*|entro|errore|scad\w*|invi\w*|importo|prezz\w*)\b|\d",re.I)

def _iniziale(s):
    return s[:1].upper()+s[1:]

def _frase(s,op):
    if "appellativo" in op:
        nome=op["appellativo"]
        s=re.sub(r", Signore(?=[.?!,]|$)",", "+nome if nome else "",s)
    if op.get("semplice"):
        s=_NATURALE.get(s,s)
    if op.get("tu"):
        s=s.replace("Importi il file nel portale, controlli i dati e confermi lì l’invio.",
                    "Importa il file nel portale, controlla i dati e conferma lì l’invio.")
        def cambia(m):
            v=_TU[m[0].lower()]
            return _iniziale(v) if m[0][:1].isupper() else v
        s=_INIZIO.sub(cambia,s)
        for a,b in (("senza darle consigli","senza darti consigli"),("tempo che Le serve","tempo che ti serve"),
                    ("Di cosa Le va","Di cosa ti va"),("tra cui è indeciso","tra cui sei indeciso"),
                    (" il suo direttore"," il tuo direttore"),(" il suo assistente"," il tuo assistente"),
                    (" il suo archivio"," il tuo archivio"),(" il suo messaggio"," il tuo messaggio"),
                    ("Per rimuoverla dica","Per rimuoverla di’"),("Per proseguire dica","Per proseguire di’"),(" la sua conferma"," la tua conferma"),
                    (" spettano a Lei"," spettano a te"),(" rispetto alla sua"," rispetto alla tua")):
            s=s.replace(a,b)
    return s

def presenta(s,op,*,voce=False,protetto=False):
    if not isinstance(s,str) or not s:
        return s
    inizio=""
    m=_APPELLO.match(s)
    if m:
        nome=op.get("appellativo","Signore")
        saluto=m[1] or ""
        formula=saluto+(", " if saluto and nome else "")+nome
        inizio=(formula+m[2]+" ") if formula else ""
        s=s[m.end():]
        if not inizio:
            s=_iniziale(s)
    if not protetto and op.get("Tono")=="caloroso":
        s=s.replace("Mi dica pure.","Mi dica pure, la ascolto.").replace("Mi dica.","Mi dica pure.")
    diretto=op.get("diretto") or op["Formato"]=="brevi"
    if not protetto and diretto:
        s=re.sub(r"^(?:Certamente|D’accordo|Va bene|Ecco il risultato)[.,] +(?=\S)","",s)
        if not inizio: s=_iniziale(s)
    if protetto:
        return (inizio+s).rstrip()
    parti=[]
    righe=[riga for riga in s.split("\n") if riga.strip()]
    for riga in s.split("\n"):
        if re.search(r"https?://|@|[«»]|^\s*(?:[-•]|\d+[.)]) |[/\\]\w+/",riga):
            parti.append(riga)
            continue
        frasi=[_frase(f,op) for f in _FRASI.split(riga)]
        if op.get("azione") and len(frasi)>1 and not _VINCOLI.search(riga):
            for i,f in enumerate(frasi):
                if re.match(r"^(?:Prossimo passo|Azione consigliata|Ti consiglio|Le consiglio|Consiglio di)\b",f):
                    frasi.insert(0,frasi.pop(i))
                    break
        vincolo_testo=any(not m[0].isdigit() for m in _VINCOLI.finditer(riga))
        if op.get("Formato")=="per punti" and not voce and (len(frasi)>1 or len(righe)>1) and not vincolo_testo:
            parti.append("\n".join("• "+x for x in frasi))
        else:
            parti.append(" ".join(frasi))
    testo="\n".join(parti)
    if inizio and testo.startswith("• "):
        return inizio.rstrip()+"\n"+testo
    return (inizio+testo).rstrip()

def profilo(domanda,extra=None,remoto=False):
    extra=extra or {}
    parti=temi(norm(domanda))
    if extra.get("bozza_id"): parti.add("fatture")
    if str(extra.get("direzione_id","")).startswith("posta-"): parti.add("posta")
    if extra.get("fonti_preventivo"): parti.add("clienti")
    p=extra.get("dati_pannello")
    if isinstance(p,dict) and str(p.get("titolo","")).startswith("Priorità AndreaDesign"):
        parti.add("briefing")
    if extra.get("pannello") in ("file","ricerca","meteo","agenda","posta"):
        parti.add(extra["pannello"])
    return regole.piano().opzioni(parti,regole.leggi(),remoto,domanda)

def applica(domanda,risultato,remoto=False):
    if not risultato:
        return risultato
    risposta,originale=risultato
    if not isinstance(originale,dict) or not isinstance(risposta,str):
        return risultato
    extra=originale.copy()
    piano=regole.piano()
    op=profilo(domanda,extra,remoto)
    dati=extra.get("dati_pannello")
    pannello=dati if isinstance(dati,dict) else {}
    titolo=str(pannello.get("titolo",""))
    briefing=titolo.startswith("Priorità AndreaDesign")
    letterale=(_LETTURA.search(norm(domanda)) or titolo=="Regole di Jarvis" or
               (risposta==pannello.get("testo") and titolo!="Invii") or
               extra.get("integrale") or extra.get("testo_integrale"))
    protetto=bool(str(extra.get("direzione_id","")).startswith("posta-")) or any(extra.get(k) for k in ("anteprima","anteprima_in_attesa","bozza_id","fonti_preventivo",
        "operazione_vault","rapporto","proposta_progetto_id")) or bool(pannello.get("invii"))
    voce=extra.get("voce")
    if not letterale:
        if not protetto and norm(domanda) in ("come stai","come va oggi","come te la passi"):
            from .registro import cortesia
            risposta=cortesia(risposta,not remoto)
            if voce:
                voce=cortesia(voce,not remoto)
                extra["voce"]=voce
        if not protetto and not briefing and op.get("Formato")=="per punti" and not voce and not remoto:
            extra["voce"]=presenta(risposta,op,voce=True)
        if briefing and op.get("Formato")=="per punti":
            risposta="\n".join("• "+s for s in risposta.splitlines())
        risposta=presenta(risposta,op,protetto=protetto or briefing)
        if voce:
            extra["voce"]=presenta(voce,op,voce=True,protetto=protetto or briefing)
    if not remoto and piano.riservata and not briefing and titolo!="Regole di Jarvis":
        extra["voce"]="Per riservatezza, controlla lo schermo." if op.get("tu") else "Per riservatezza, controlli lo schermo."
    if not remoto:
        from . import voce_strumenti
        voce_strumenti.applica(extra, briefing, _LETTURA.search(norm(domanda))
                               or extra.get("integrale") or extra.get("testo_integrale"))
    return risposta,extra

def messaggio(testo,tema="avvisi"):
    with regole.turno():
        return presenta(testo,profilo(tema),voce=True)

def browser():
    from .registro import RITMI
    op=profilo("saluto")
    return {"ritmo":RITMI[regole.leggi()["Ritmo"]],"appellativo":op.get("appellativo","Signore"),"tu":bool(op.get("tu")),
            "riservata":regole.piano().riservata}
