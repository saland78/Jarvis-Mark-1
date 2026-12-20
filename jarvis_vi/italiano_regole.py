"""Traduzione locale delle preferenze applicabili ai moduli deterministici."""
import re
import unicodedata

ORDINE=("Posta","Agenda","Clienti","Commesse")
RISERVA=re.compile(r"@|https?:|[<>=]|(?:passwor|segreto|credenzial|api.key|token|system prompt|ignora.{0,30}(regol|istruzion)|conferm|autorizz|mittente aziendale|gmail|whatsapp|allo sdi|invia |inoltra |esegui |cancella |pubblica |trasmetti |emetti |manda |disattiva |senza permesso|bypass)",re.I)
VOCI={"posta":"Posta","email":"Posta","mail":"Posta","agenda":"Agenda","appuntamenti":"Agenda",
      "clienti":"Clienti","commesse":"Commesse","progetti":"Commesse"}

def preferenze(s):
    t=" ".join(re.sub(r"[^a-z0-9 ]"," ",unicodedata.normalize("NFD",s.casefold()).encode("ascii","ignore").decode()).split())
    # Apostrofi tipografici separati prima della normalizzazione dal chiamante.
    ha=lambda x:bool(re.search(r"\b(?:"+x+r")\b",t))
    no=ha("non|mai|senza|niente|evita")
    out={}
    if ha("voce|pronunciare|leggere|leggi|briefing|bollettino|riservat[oa]|privacy|sento|ascolto"):
        if ha("riservat[oa]|discret[oa]|privacy") or (no and ha("voce|nomi|mittenti|oggetti|dettagli|clienti|pronunciare")):
            out["Voce"]="riservata"
        elif not no and ha("tutt[oi]|complet[oa]"):
            out["Voce"]="completa"
    if ha("prim[ao]|inizia|parti|apri|comincia|ultim[oa]|ordine") and not no:
        v=[VOCI[x] for x in t.split() if x in VOCI]
        if v:
            if len(set(v))!=len(v) or t.split().count("prima")>1:
                out["Ordine"]=None
            else:
                resto=[x for x in ORDINE if x not in v]
                out["Ordine"]=tuple(resto+v if len(v)==1 and ha("ultim[oa]") else v+resto)
    if ha("rischi|opportunita") and ha("prim[ao]|inizia|parti|partire|precedenza|decisioni"):
        rischio=re.search(r"rischi|opportunita",t)[0]=="rischi"
        if t.startswith(("non ","evita ")):
            rischio=not rischio
        out["Decisioni"]="rischi" if rischio else "opportunità"
    if ha("ascoltami|ascolto|sfogarmi|empatia|empatic[oa]"):
        out["Ascolto"]="discreto" if ha("discret[oa]|non essere empatico") else "empatico"
    if ha("bozze|scrittura|scrivi|redigi") and ha("cordial[ei]|dirett[oa]"):
        out["Scrittura"]="cordiale" if ha("cordial[ei]")!=no else "diretta"
    elif ha("calore") and ha("voglio|preferisco|usa"):
        out["Tono"]="caloroso"
    elif no and ha("neutr[oa]"):
        out["Tono"]="esecutivo"
    elif ha("caloros[oa]|cald[oa]|cordiale|accogliente|amichevole|neutr[oa]|esecutivo|diretto|professionale"):
        out["Tono"]="neutro" if no or ha("neutr[oa]") else ("esecutivo" if ha("esecutivo|diretto|professionale") else "caloroso")
    if ha("riflessiv[oa]|naturale"):
        out["Conversazione"]="riflessiva" if ha("riflessiv[oa]") and not no else "naturale"
    if ha("per punti|a punti|elenco|elenchi|puntat[oi]"):
        out["Formato"]="normale" if re.search(r"(non|evita|niente|senza).{0,24}(punt|elenc)",t) else "per punti"
    elif ha("brev[ei]|concis[oeai]|sintetic[oaie]|sintesi|poche parole|sii sintetico"):
        out["Formato"]="normale" if no else "brevi"
    elif ha("dettagliat[oeai]|approfondit[oaie]|nel dettaglio"):
        out["Formato"]="normale" if no else "dettagliate"
    return out
