"""Le regole restringono le procedure. Non possono creare azioni o consensi."""
from dataclasses import dataclass,field
import re
import unicodedata
from .italiano_regole import VOCI,preferenze

def norm(s):
    s=unicodedata.normalize("NFD",s.casefold())
    return " ".join(re.findall("[a-z0-9]+","".join(c for c in s if not unicodedata.combining(c))))

AMBITI={
    "briefing":r"briefing|bollettino|aggiornami|resoconto|priorita",
    "posta":r"posta|mail|email|e mail|casella|messaggi di posta",
    "agenda":r"agenda|calendari[oi]|appuntament[oi]|impegn[oi]",
    "fatture":r"fattur[ae]|fatturazione|sdi|xml",
    "clienti":r"client[ei]|crm|commess[ae]|preventiv[oi]|commerciale",
    "ricerca":r"ricerc[ah]e?|cerca|web|notizie|mercato|competitor",
    "file":r"file|document[oi]|cartell[ae]|archivio|vault|appunt[oi]|note",
    "meteo":r"meteo|previsioni|tempo fa",
    "orario":r"ora|ore|orario|data di oggi",
    "progetti":r"progett[oi]|compit[oi]|attivita|lavoro",
    "avvisi":r"avvis[oi]|notific[ah]e?|promemoria",
    "saluto":r"salut[oi]|salutami|buongiorno|buonasera|ciao|avvio|rientro",
}
NO=r"\b(non|mai|senza|nessun[ao]?|evita|ometti|escludi|salta|togli|vietato|niente|blocca)\b"
def temi(t):
    return {k for k,v in AMBITI.items() if re.search(r"\b(?:"+v+r")\b",t)}

@dataclass
class Piano:
    stili:list=field(default_factory=list)
    escluse:set=field(default_factory=set)
    blocchi:set=field(default_factory=set)
    riservata:bool=False
    solo_urgenti:bool=False
    urgenti_briefing:bool=False
    frasi:dict=field(default_factory=dict)
    limite:int=4
    automatico:bool=True
    senza_annunci:bool=False
    numeri:set=field(default_factory=set)
    ignorate:set=field(default_factory=set)

    def acquisisci(self,i,linea):
        """Restituisce True per istruzioni operative che non devono entrare nei prompt."""
        t=norm(linea)
        a=temi(t)
        no=bool(re.search(NO,t))
        def attiva():
            self.numeri.add(i)
            return True
        if no and not re.search(r"\b(senza conferma|senza chiedere|non chiedere|non serve|non richiedere|non confermare)\b",t):
            if re.search(r"\b(?:non|mai|vietato|blocca|evita) (?:devi |di |mai |piu |assolutamente )*(?:inviare|spedire|mandare|invia|spedisci|manda|l invio|gli invii|invio)\b",t) and ("posta" in a or "invii" in t):
                self.blocchi.add("invio email")
                return attiva()
            if "fatture" in a and re.search(r"\b(?:non |blocca |vietato |evita )(?:(?:l|mai|di|piu) )*(?:esportare|scaricare|esportazione|download|esportare mai)\b",t):
                self.blocchi.add("esportazione XML")
                return attiva()
            if ("briefing" in a and re.search(r"\b(avvio|apertura|automatico|automaticamente|all inizio)\b",t)
                    and not re.search(r"\b(nomi|voce|dettagli|mittenti|riservat[oa]|posta|agenda|commesse|clienti)\b",t)):
                self.automatico=False
                return attiva()
            if "ricerca" in a and re.search(r"\b(annunciare|annunciare mai|annunciare le ricerche|annunci|avvisarmi|annunciare la ricerca)\b",t):
                self.senza_annunci=True
                return attiva()
        if "briefing" in a and not re.search(r"\b(voce|pronunciare|nomi|mittenti|dettagli|riservat[oa])\b",t):
            if no and re.search(r"\b(?:escludi|salta|ometti|niente|togli|senza|non (?:consultare|controllare|includere|leggere|mostrare|leggere mai|voglio))\b",t):
                parti={VOCI[w] for w in t.split() if w in VOCI}
                if parti:
                    self.escluse.update(parti)
                    return attiva()
            m=re.search(r"\b(?:massimo|solo|limita a|limitati a|al massimo|massimo di|non piu di) (un|uno|due|tre|quattro|[1-4]) (?:punt[oi]|voc[ei]|priorita|sezioni)\b",t)
            if m:
                self.limite=min(self.limite,dict(un=1,uno=1,due=2,tre=3,quattro=4).get(m[1],int(m[1]) if m[1].isdigit() else 4))
                return attiva()
        if "posta" in a and not no and re.search(r"\b(solo|soltanto|esclusivamente)\b.*\burgenti\b",t):
            if "briefing" in a:
                self.urgenti_briefing=True
            else:
                self.solo_urgenti=True
            return attiva()
        if (no and re.search(r"\b(voce|pronunciare|pronunciare mai|pronunciare piu|leggere i nomi|leggere le cifre)\b",t)
                and re.search(r"\b(nomi|mittenti|clienti|dettagli|importi|dati|cifre|privat[ei]|indirizzi|appuntamenti|contenuto|oggetti|sensibili)\b",t)):
            if "briefing" not in a:
                self.riservata=True
        return False

    def stile(self,i,linea):
        t=norm(linea)
        scopi=temi(t) if re.search(r"\b(?:quando|se|nei|nel|nella|nelle|sulle|sulla|su|per|durante|con|riguarda)\b",t) else set()
        if "briefing" in scopi:
            scopi={"briefing"}
        specifica=re.match(r"""^(?:quando|se) (?:ti )?(?:chiedo|dico|scrivo|domando|pronuncio) [«“"]([^»”"]{1,100})[»”"]\s*[,.:]?\s*(.+)$""",linea,re.I)
        if specifica and norm(specifica[1]):
            scopi={"frase-"+str(i)}
            self.frasi[i]=norm(specifica[1])
            linea=specifica[2]
            t=norm(linea)
        if not scopi and re.match(r"^(quando |se |per |nel |nella |durante |ogni volta|in caso)",t) and not re.search(
                r"\b(?:risposte|rispondi|parli con me|sempre|tutto|ogni risposta|strumenti)\b",t):
            return False
        op={}
        if re.search(r"\b(?:non chiamarmi|non dire|senza|evita|niente|non usare|non rivolgerti).{0,30}\b(?:signore|titoli|appellativi|saluti|saluto)\b",t):
            op["appellativo"]=""
        if re.search(r"\b(?:chiamami|rivolgiti a me come|chiamare|usa il nome|usa il mio nome) (?:sempre |solo |pure )?andrea\b",t) and "non chiamarmi andrea" not in t:
            op["appellativo"]="Andrea"
        if re.search(r"\b(?:dammi|darmi|parlami|rivolgiti a me|usa|diamo?ci) (?:sempre |pure |usando )?(?:del |il )?tu\b",t) and not re.search(r"\bnon (?:dammi|darmi|usare)\b",t):
            op["tu"]=True
        if re.search(r"\b(?:prima|apri con|inizia con|parti da).{0,26}\b(?:azione|prossimo passo|cosa devo fare|consiglio|cosa fare)\b",t):
            op["azione"]=True
        if re.search(r"\b(?:senza|niente|evita|salta|elimina)\b.{0,18}\b(?:premesse|preamboli|convenevoli|introduzioni|giri di parole)\b",t):
            op["diretto"]=True
        if re.search(r"\b(?:parlato|naturale|burocratiche|meccaniche|semplice|tecnicismi)\b",t):
            op["semplice"]=True
        if re.search(r"\b(?:brevemente|telegrafico|stringato|stringi al massimo|vai al sodo|vai dritto al punto|in due parole|in breve|sii conciso|in sintesi)\b",t) and not re.search(NO,t):
            op["Formato"]="brevi"
        if re.search(r"\b(?:dammi del lei|usa il lei|non darmi del tu|non usare il tu)\b",t):
            op["tu"]=False
        if re.search(r"\bchiamami (?:sempre )?signore\b",t) and not re.search(NO,t):
            op["appellativo"]="Signore"
        if re.search(r"\b(?:lista|una voce per riga|una riga per punto|a elenco)\b",t) and not re.search(NO,t):
            op["Formato"]="per punti"
        if "=" not in linea:
            op.update({k:v for k,v in preferenze(linea.replace("’","'")).items() if k in ("Formato","Tono")})
        if op:
            self.stili.append((i,scopi,op))
            self.numeri.add(i)
        return bool(op)

    def conflitti(self):
        gruppi={}
        for i,scopi,op in self.stili:
            for k,v in op.items():
                gruppo=self.frasi.get(i,frozenset(scopi))
                gruppi.setdefault((gruppo,k),[]).append((i,v))
        return {i for gruppo in gruppi.values() if len({v for _,v in gruppo})>1 for i,_ in gruppo}

    def opzioni(self,ambiti,config,remoto=False,domanda=""):
        if not remoto and self.frasi:
            richiesta=norm(domanda)
            ambiti=ambiti|{"frase-"+str(i) for i,v in self.frasi.items() if richiesta==v}
        result={"Formato":config["Formato"],"Tono":config["Tono"],"semplice":"Linguaggio" in config}
        for livello in range(3):
            valori={}
            for i,scopi,op in self.stili:
                priorita=2 if i in self.frasi else int(bool(scopi))
                if i in self.ignorate or priorita!=livello or (scopi and not scopi & ambiti):
                    continue
                for k,v in op.items():
                    if remoto and k=="appellativo" and v:
                        continue
                    valori.setdefault(k,set()).add(v)
            for k,scelte in valori.items():
                if len(scelte)==1:
                    result[k]=next(iter(scelte))
        if result["Tono"]=="neutro":
            result.setdefault("appellativo","")
        if result.get("tu"):
            result.setdefault("appellativo","")
        return result

    def sezioni(self,ordine):
        return [s for s in ordine if s not in self.escluse][:self.limite]

    def riepilogo(self):
        descr=[]
        if self.escluse or self.limite<4:
            descr.append("briefing fino a "+str(self.limite)+" punti"+(" senza "+", ".join(sorted(self.escluse)) if self.escluse else ""))
        if self.blocchi:
            descr.append("blocco di "+", ".join(sorted(self.blocchi)))
        if not self.automatico: descr.append("briefing solo su richiesta")
        if self.riservata: descr.append("dettagli solo a schermo")
        if self.solo_urgenti: descr.append("solo mail urgenti")
        elif self.urgenti_briefing: descr.append("solo mail urgenti nel briefing")
        if self.senza_annunci: descr.append("ricerche senza annuncio")
        if self.numeri-self.ignorate:
            descr.append("righe attive "+", ".join(map(str,sorted(self.numeri-self.ignorate)[:25])))
        return ". ".join(descr)
