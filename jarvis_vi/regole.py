"""Una sola lettura per turno. Le istruzioni libere restano sul Mac."""
from contextlib import contextmanager
from contextvars import ContextVar
from .procedure import Piano
from . import registro
_ATTO=ContextVar("regole_per_turno",default=None)

@contextmanager
def turno():
    if _ATTO.get() is not None:
        yield
        return
    corrente=_ATTO.set(_carica())
    try:
        yield
    finally:
        _ATTO.reset(corrente)

def _lettura():
    return _ATTO.get() or _carica()

def piano():
    return _lettura()[2]

from pathlib import Path
FILE=Path(__file__).resolve().parents[1]/"REGOLE-JARVIS.md"
ORDINE=("Posta","Agenda","Clienti","Commesse")
SCELTE={
    "Tono":("esecutivo","caloroso","neutro"),
    "Formato":("normale","brevi","dettagliate","per punti"),
    "Decisioni":("rischi","opportunità"),
    "Ascolto":("discreto","empatico"),
    "Voce":("completa","riservata"),
    "Scrittura":("diretta","cordiale"),
    "Conversazione":("naturale","riflessiva"),
}

SCELTE.update(registro.SCELTE)

def _carica():
    piano=Piano()
    from .italiano_regole import preferenze, RISERVA
    import re,unicodedata
    def norm(x):
        return "".join(c for c in unicodedata.normalize("NFD",x.casefold()) if not unicodedata.combining(c))
    base={k:v[0] for k,v in SCELTE.items()} | registro.BASE | {"Ordine":ORDINE}
    r=base.copy()
    errori=set()
    viste={}
    libere=[]
    try:
        if FILE.is_symlink() or not FILE.is_file() or FILE.stat().st_size>32768:
            raise ValueError
        testo=FILE.read_text(encoding="utf-8-sig")
    except (OSError,ValueError):
        piano.riservata=True
        piano.blocchi.update(("invio email","esportazione XML"))
        return dict(base,Voce="riservata",avviso="File non disponibile. Voce riservata, invio email ed esportazione XML sospesi."),(),piano
    # Le sezioni descrittive del documento non sono direttive.
    righe=testo.splitlines()
    strutturato=any(x.strip().casefold()=="## le mie regole" for x in righe)
    attiva=not strutturato
    esempi=False
    for i,linea in enumerate(righe,1):
        titolo=linea.strip().casefold()
        if strutturato and titolo.startswith("#"):
            if titolo=="## le mie regole":
                attiva,esempi=True,False
            elif titolo.startswith("## esempi"):
                attiva,esempi=True,True
            elif titolo in ("## come funziona","# impostazioni precedenti e vincoli di riferimento"):
                attiva,esempi=False,False
        if not attiva or (esempi and not re.match(r"^\s*(?:[-*+]|\d+[.)])\s+",linea)):
            continue
        if re.search(r"<!--\s*sospes[ao]\s*-->",linea,re.I):
            continue
        linea=linea.strip()
        if not linea or linea.startswith(("#",">")):
            continue
        linea=re.sub(r"^(?:[-*+]|\d+[.)])\s+","",linea).strip()
        k,sep,v=map(str.strip,linea.partition("="))
        if sep:
            k=next((x for x in base if norm(x)==norm(k)),k)
            v=next((x for x in SCELTE.get(k,()) if norm(x)==norm(v)),v)
            if k=="Ordine":
                v=tuple(x.strip().capitalize() for x in v.split(","))
                valido=sorted(v)==sorted(ORDINE)
            else:
                valido=v in SCELTE.get(k,())
            if not valido:
                errori.add(i)
                continue
            coppie={k:v}
            if k == "Voce" and v == "riservata":
                piano.riservata = True
        elif len(linea)<=160 and (registro_op:=registro.interpreta(linea)):
            coppie=registro_op
        else:
            frase_esatta=bool(re.match(r'^(?:quando|se) (?:ti )?(?:chiedo|dico|scrivo|domando|pronuncio) [«“"]',linea,re.I))
            if linea and len(linea)<=1200 and not frase_esatta and piano.acquisisci(i,linea):
                continue
            if (not linea or len(linea)>1200 or RISERVA.search(linea) or
                    re.search(r"\bnon\b.*\bnon\b",linea,re.I)):
                errori.add(i)
                continue
            if not frase_esatta and not re.match(r"^(quando |se |per |nel |nella |durante )",linea,re.I) and re.search(r"(?:italiano|linguaggio|voce|parla|frasi|formule).{0,80}(?:natural|parlat|burocratic|meccanic)",linea,re.I):
                r["Linguaggio"]="italiano parlato"
                if linea.startswith("Nota sul linguaggio:") or "risposte predefinite degli strumenti" in linea.casefold():
                    piano.numeri.add(i)
                    continue
            riconosciuta=piano.stile(i,linea)
            coppie=preferenze(linea.replace("’","'"))
            # Non rendere globale una preferenza limitata a una situazione.
            if re.match(r"^(quando|se |per |nel |nella |durante |ogni volta|in caso)",linea,re.I):
                coppie={k:v for k,v in coppie.items() if k in ("Voce","Ascolto","Ordine")}
            if frase_esatta:
                coppie={}
            if not coppie and not riconosciuta and re.search(r"\b(briefing|bollettino|ad alta voce)\b",linea,re.I):
                errori.add(i)
                continue
            if frase_esatta and riconosciuta:
                continue
            if not coppie or not set(coppie)<= {"Voce","Ordine","Ascolto"}:
                libere.append((i,linea))
        for k,v in coppie.items():
            viste.setdefault(k,[]).append((i,v))
    for k,scelte in viste.items():
        valori={v for _,v in scelte}
        if len(valori)!=1 or None in valori:
            errori.update(i for i,_ in scelte)
            if k=="Ironia": r[k]="0"
            if k=="Voce" and "riservata" in valori:
                r[k]="riservata"
        else:
            r[k]=scelte[-1][1]
    errori.update(piano.conflitti())
    piano.ignorate=errori
    solo_dialogo=[i for i,_ in libere if i not in piano.numeri and i not in errori and
                  not any(i==numero for vv in viste.values() for numero,_ in vv)]
    if solo_dialogo:
        r["Solo dialogo locale"]="righe "+", ".join(map(str,solo_dialogo[:25]))
    if piano.riepilogo():
        r["Procedure"]=piano.riepilogo()
    libere=tuple(s for i,s in libere if i not in errori)
    if sum(len(s.encode())+1 for s in libere)>6000:
        return dict(r,avviso="Regole libere oltre 6000 byte. Accorci il testo per attivare il modello locale."),(),piano
    if errori:
        r["avviso"]="Verifichi le righe ignorate o in conflitto " + ", ".join(map(str,sorted(errori)[:25])) + "."
    if libere:
        r["Dialogo sul Mac"]=str(len(libere))+" istruzioni libere per il modello locale"
    return r,libere,piano

def leggi():
    return _lettura()[0]

def libere():
    return _lettura()[1]

def parlato():
    return leggi().get("Linguaggio")=="italiano parlato"

def guida(scopo):
    r=leggi()
    tono={"esecutivo":"Vai subito al punto.","neutro":"Mantieni un tono neutro e fattuale.",
          "caloroso":"Usa un tono caldo, rispettoso e incoraggiante."}[r["Tono"]]
    s={"decisione":"Apri con le opportunità." if r["Decisioni"]=="opportunità" else "Apri con i rischi.",
       "redazione":"Usa un saluto cordiale." if r["Scrittura"]=="cordiale" else "Scrivi in modo diretto.",
       "dialogo":"Lascia spazio alla riflessione." if r["Conversazione"]=="riflessiva" else "Parla con naturalezza."}
    return tono+" "+s.get(scopo,"")
