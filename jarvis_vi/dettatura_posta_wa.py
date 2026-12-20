"""Separa la scelta della conversazione dal contenuto vocale. Non autorizza invii."""
import re
import time
from . import posta_whatsapp as posta, invii, regole
from .lettura_posta_wa import norm

def richiesta(c):
    parole = set(c.split())
    # Intento, non una frase obbligatoria. Senza mail scelta si chiede quale.
    if parole.intersection({"non","evita","evitare","perche","come","esempio","annulla","invece"}):
        return False
    risposta = any(p.startswith(("rispond","replic","ribatt","dettar")) for p in parole)
    if parole.intersection({"cosa","quando","chi","quanto","quale","dove","quanti","quante"}):
        return False
    testo = bool(parole.intersection({"testo","vocale","risposta","dettatura","bozza","messaggio","mail","email","gmail"}))
    scrivere = any(p.startswith(("dett","scriv","compon","prepar","registr")) for p in parole)
    return risposta or (testo and scrivere) or bool(parole.intersection({"digli","dille","scrivigli","scrivile","rispondiamogli"}))

def solo_istruzione(c):
    """Una richiesta senza contenuto lascia aperto il turno di dettatura."""
    return bool(re.fullmatch(
        r"(?:(?:ok|allora|per favore|puoi|potresti|vorrei|voglio|adesso|ora) )*"
        r"(?:(?:rispondi(?:gli|le|amo)?|rispondere|replica|replicare|scrivigli|scrivile)"
        r"(?: (?:a questa (?:mail|email)|alla (?:mail|email)|al mittente|cosi|dicendo))?"
        r"|(?:ti )?(?:detto|dettare|scrivi|prepara|correggi|riscrivi) (?:la |una )?risposta)"
        r"(?: per favore)?", c))


def assenso_vocale(c):
    # Nessuna trascrizione, anche se contiene il codice, può autorizzare un invio.
    return bool(re.fullmatch(
        r"(?:(?:si|ok|va bene|certo|allora|ora|puoi|per favore|ti) )*"
        r"(?:conferm\w*|invi(?:a|ala|o|are)|mand(?:a|ala|are)|spedisc\w*|procedi|approvo|apri sul mac)(?: (?:l |la |il )?(?:invio|bozza|risposta|mail|email|messaggio|ora|pure|subito|per favore|[a-z]{7}))*", c))


def personale(c):
    return bool(re.search(r"\b(?:mia (?:casella |posta |email |mail )?g ?mail|g ?mail (?:personale|mia))\b", c))

def dalla_casella(env, frase):
    """Cerca un messaggio reale da cui ricavare il destinatario. Mai recapiti dal parlato."""
    c = norm(frase)
    indirizzi = invii._EMAIL.findall(frase)
    if personale(c):
        mittente = env.get("JARVIS_CRM_GMAIL","").strip().casefold()
        if not mittente.endswith("@gmail.com") or any(a.casefold()!=mittente for a in indirizzi):
            return None
    elif len(indirizzi)==1:
        mittente = indirizzi[0].casefold()
    else:
        return None
    if regole.piano().solo_urgenti:
        messaggi = [m for m in posta.bollettino.non_lette() if m.livello==0]
    else:
        messaggi = posta.ricevute(300)
    trovati = [m for m in messaggi if m.mittente.casefold()==mittente]
    if len(trovati)>1:
        # Non selezionare un messaggio a caso se il mittente ha più conversazioni.
        specifici = [m for m in trovati if norm(m.oggetto) and " "+norm(m.oggetto)+" " in " "+c+" "]
        if len(specifici)==1:
            trovati=specifici
        elif re.search(r"\b(?:ultima|piu recente)\b", c):
            trovati.sort(key=lambda m:-m.ora)
            if trovati[0].ora>trovati[1].ora:
                trovati=trovati[:1]
    if len(trovati)!=1:
        return None
    m=trovati[0]
    k=posta.impronta(m)
    return dict(lista=[k],scelta=0,controlli=[],pagina=0,riferimenti={k:m.ident},periodo="in arrivo")

def invita(stato,m):
    copia=dict(stato,dettatura_fino=time.time()+600)
    return (f"Risposta a {m.mittente}\nOggetto · {m.oggetto}\n"
            "Detti direttamente il testo nel prossimo vocale, entro dieci minuti. "
            "Le mostrerò l’anteprima prima dell’invio."),copia

def diretto(frase):
    # L'introduzione resta facoltativa. Se si sta già dettando non si taglia alcuna parola.
    r=re.match(r"^(?:(?:allora|ok|senti|per favore|puoi|vorrei|voglio|potresti|mi piacerebbe)[, ]+)*"
               r"(?:digli|dille|scrivigli|scrivile|fagli sapere|falle sapere|rispondiamogli|rispondiamole|rispondergli|risponderle)"
               r"(?: (?:che|questo|così))?\b[\s:,.!–-]*(.*)$",frase,re.I|re.S)
    return r[1].strip() if r else None
