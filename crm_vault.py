"""Cruscotto in Obsidian. Nessuna riscrittura delle schede originali."""
from hashlib import sha256
import os
import re
import diario_jarvis as diario

NOME="jarvis-crm"
_FINE="<!-- fine registro Jarvis -->"


def _testo(x):
    return re.sub(r"[\n\r<>[\]{}|!#\x00-\x1f]"," ",str(x)).strip()


def _rapporto(q):
    carico=q["carico"]
    posta=q["posta"]
    righe=["## Direzione commerciale","",
           "Aggiornamento del "+q["giorno"]+" · [Apri il CRM sul Mac](http://127.0.0.1:8773/crm.html)",
           f"Posta · {posta['stato']} · {posta.get('ultimo') or 'ultima email non verificata'}",
           "Le date calcolate dai giorni di validità vanno confermate sul documento. Nessun invio automatico.",
           "", "## Azioni e scadenze",""]
    azioni=sorted((a["data"],c["nome"],a["testo"]) for c in q["contatti"] for a in c["avvisi"])
    righe.extend(f"- {d} · {_testo(nome)} · {_testo(a)}" for d,nome,a in azioni[:55])
    if not azioni:
        righe.append("Nessuna scadenza registrata entro sette giorni.")
    righe.extend(["","## Commesse","",f"Ore residue note per consegne entro il {carico['fino']} · {carico['ore']}",
                  f"Stime incomplete · {carico['incompleti']}"])
    if carico["disponibili"] is not None:
        righe.append(f"Ore disponibili secondo il calendario · {carico['disponibili']}")
    if q["opzioni"]["soglia"] is not None:
        righe.append(f"Soglia di resa · {q['opzioni']['soglia']} €/ora")
    if not any(c["lavori"] for c in q["contatti"]):
        righe.append("Nessuna commessa registrata. Margini da determinare.")
    registri=sorted({x["fonte"] for c in q["contatti"] for x in c.get("storico",[])},reverse=True)
    if registri:
        righe.append("Riferimenti storici in "+", ".join(f"[[{s}]]" for s in registri)+". Gli importi non determinano il margine.")
    righe.extend(carico["rischi"])
    for c in q["contatti"]:
        for j in c["lavori"]:
            resa=f"{j['resa']} €/ora" if j["resa"] is not None else "dati insufficienti"
            righe.append(f"- {_testo(c['nome'])} · {_testo(j['nome'])} · {j['stato']} · {j['tipo']} · {resa}")
        if len(righe)>125:
            break
    righe.extend(["","## Risultati registrati per canale",""])
    for canale,k in q["kpi"].items():
        ore=k["ore"] if k["ore"] is not None else "da rilevare"
        righe.append(f"- {canale} · risposte utili {k['risposta utile']} · appuntamenti {k['appuntamento']} · preventivi accettati {k['preventivo accettato']} · ore commerciali {ore}")
    righe.extend(["","## Relazioni",""])
    for c in q["contatti"][:120]:
        nome=f"[[{c['nota']}|{_testo(c['nome'])}]]" if c["nota"] else _testo(c["nome"])
        messaggi=c["messaggi"] if c["messaggi"] is not None else "da verificare"
        if messaggi and c["messaggi"] is not None:
            messaggi=f"{messaggi} ({c['diretti']} per indirizzo, {messaggi-c['diretti']} per dominio)"
        ultimo=""
        if c["scambi"]:
            scambio=c["scambi"][0]
            fonte="Gmail" if scambio["casella"]==q["account"] else "professionale"
            ultimo=f" · {scambio['quando']} · {scambio['tipo']} · {fonte}"
        offerte=" ".join(f"[[{x['nota']}]]" for x in c["preventivi"][:3])
        righe.append(f"- {nome} · {c['fase']} · Email {messaggi}{ultimo} {offerte}".rstrip())
    righe+=["", "Registro sintetico. La vista completa e le modifiche sono disponibili sul Mac."]
    return "\n".join(righe)+"\n"


def pubblica(root,q):
    giorno=q["giorno"]
    corpo=_rapporto(q)
    controllo=sha256(corpo.encode()).hexdigest()
    blocco=f"<!-- registro Jarvis {controllo} -->\n{corpo}{_FINE}"
    with diario._LOCK:
        for i,d in enumerate(diario.CARTELLA):
            with diario._directory(root,diario.CARTELLA[:i]) as fd:
                try:
                    os.mkdir(d,0o700,dir_fd=fd)
                except FileExistsError:
                    pass
        with diario._directory(root,diario.CARTELLA) as fd:
            prima=diario._file(fd,NOME)
            indice=diario._file(fd,diario.INDICE)
            if not prima:
                legami=[diario.INDICE]+[n for n in ("area-prevendita","procedura-catalogazione-clienti")
                                       if any((root/d/(n+".md")).is_file() for d in ("areas","docs"))]
                intestazione=diario._nuova("Registro commerciale di Jarvis",giorno,legami)
                intestazione=re.sub(r"(?m)^summary: .*","summary: Stato di relazioni, commesse e prossime azioni sul Mac.",intestazione)
                intestazione=intestazione.replace("jarvis, conversazioni","jarvis, crm")
                dopo=intestazione+blocco+"\n\n## Appunti personali\n\nQuesta sezione rimane modificabile. Per cambiare i dati usi il CRM sul Mac.\n"
            else:
                m=re.search(r"<!-- registro Jarvis ([a-f0-9]{64}) -->\n(.*?)"+re.escape(_FINE),prima,re.S)
                if not m or sha256(m[2].encode()).hexdigest()!=m[1]:
                    raise OSError("Sezione modificata manualmente")
                dopo=prima[:m.start()]+blocco+prima[m.end():]
                dopo=re.sub(r"(?m)^updated: \d{4}-\d\d-\d\d$", "updated: "+giorno,dopo,count=1)
            if dopo!=prima:
                diario._salva(fd,NOME,prima,dopo)
            if "[[jarvis-crm]]" not in indice:
                nuovo=indice or diario._nuova("Conversazioni con Jarvis",giorno,[NOME])
                if "[[jarvis-crm]]" not in nuovo:
                    nuovo+="\n- Direzione commerciale · [[jarvis-crm]]\n"
                diario._salva(fd,diario.INDICE,indice,nuovo)
