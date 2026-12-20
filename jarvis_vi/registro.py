"""Registro italiano. Il modello riceve solo frasi prestabilite."""
import re
import time
from .procedure import norm

BASE={"Profilo":"maggiordomo","Ironia":"25","Franchezza":"85","Ritmo":"normale"}
PROFILI={
    "maggiordomo":"Parla con calma, precisione e discrezione. Cortesia italiana, niente formule tradotte dall’inglese.",
    "direttore":"Apri con la decisione utile. Indica il rischio concreto e la prossima mossa.",
    "mentore":"Aiuta a ragionare con un esempio concreto e una domanda mirata.",
    "confidente":"Ascolta con calore. Non dare consigli finché non vengono richiesti.",
}
RITMI={"lento":0.94,"normale":1,"rapido":1.06}
SCELTE={"Profilo":tuple(PROFILI),"Ritmo":tuple(RITMI),
        **{k:tuple(map(str,range(101))) for k in ("Ironia","Franchezza")}}
_FINE=0

def interpreta(linea):
    t=norm(linea)
    m=re.fullmatch(r"(?:usa |attiva |adotta )?(?:il )?(?:profilo|stile) (?:da )?(\w+)",t)
    if m and m[1] in PROFILI:
        return {"Profilo":m[1]}
    m=re.fullmatch(r"(?:imposta )?(?:l |la )?(ironia|franchezza) (?:al |a )?(\d{1,3})(?: per cento)?",t)
    if m:
        return {m[1].capitalize():str(int(m[2])) if int(m[2])<=100 else None}
    if re.fullmatch(r"(?:senza|niente|evita|mai|non usare) (?:l )?(?:ironia|battute)",t):
        return {"Ironia":"0"}
    if t in ("sii piu schietto","sii franco","parlami con franchezza"):
        return {"Franchezza":"95"}
    if t in ("parla piu lentamente","parla piu piano","rallenta la voce"):
        return {"Ritmo":"lento"}
    if t in ("parla piu velocemente","parla piu veloce","accelera la voce"):
        return {"Ritmo":"rapido"}
    return {}

def comando(c):
    global _FINE
    if c in ("attiva la modalita franca","attiva modalita franca","sii franco per due minuti"):
        _FINE=time.monotonic()+120
        return "Per due minuti sarò più diretto nei consigli. Le conferme restano obbligatorie."
    if c in ("disattiva la modalita franca","disattiva modalita franca"):
        _FINE=0
        return "Ho ripristinato il registro abituale."

def guida(domanda,locale=False):
    from .regole import leggi
    r=leggi()
    t=norm(domanda)
    franca=locale and time.monotonic()<_FINE
    delicato=franca or re.search(r"\b(?:non|errore|ancora|basta|ripeto|fallit\w*|problem\w*|triste|stanco|paura|dolore|lutto|aiuto|urgente|salute|fattur\w*|soldi|cliente|contratt\w*|scaden\w*|posta|email|mail|preventiv\w*|rischi\w*|ascoltami|difficile|arrabbiat\w*)\b",t)
    i=int(r["Ironia"])
    f=int(r["Franchezza"])
    tono=("Niente ironia. Se qualcosa è andato storto, riconoscilo e indica il rimedio verificabile." if delicato or not i else
          "Solo in conversazioni leggere, ironia sottile e rara." if i<50 else
          "Nelle conversazioni leggere puoi usare una battuta asciutta dopo la risposta, mai a spese di qualcuno.")
    critica=("Esponi subito la principale obiezione motivata e proponi una via migliore." if franca or f>=90 else
             "Se i dati contraddicono una scelta, segnalalo con fermezza." if f>=50 else
             "Esprimi il dissenso con tatto senza omettere fatti o rischi.")
    return " ".join((PROFILI[r["Profilo"]],tono,critica,"Queste preferenze riguardano il dialogo, mai il contenuto delle bozze."))

def cortesia(testo,locale):
    from .regole import leggi
    r=leggi()
    inciso=" Il tè è rimasto virtuale, purtroppo."
    if not int(r["Ironia"]) or (locale and time.monotonic()<_FINE):
        return testo.replace(inciso,"")
    if int(r["Ironia"])>=50:
        return testo.replace(inciso," Il caffè è virtuale, ma la prontezza è autentica.")
    return testo

def pronuncia(testo,alternativa):
    from .sintesi import per_voce
    if re.search(r"@|https?://|www\.|\b(?:id|codice)\s*[:#]?\s*[\w-]+|\d{7,}",testo,re.I):
        return alternativa
    testo=re.sub(r"^Agenda\. (?=Oggi |Per il resto|L’agenda)", "", testo)
    testo=re.sub(r"^Posta\. (\d+) da valutare\. Prima · ",lambda m:
                 ("C’è una mail da valutare. " if m[1]=="1" else "Ci sono "+m[1]+" mail da valutare. La prima riguarda "),testo)
    testo=testo.replace(" · ",", ")
    return per_voce(testo,alternativa)
