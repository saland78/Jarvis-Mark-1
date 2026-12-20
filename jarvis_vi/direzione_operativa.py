"""Direzione AndreaDesign. Sono disponibili letture e bozze, nessun invio."""
import re
from impostazioni import PORTA
import lingua_jarvis
from . import assist, bollettino, fatturazione, posta_esecutiva

_BRIEF=re.compile(r"(?:(?:fammi|dammi|preparami|mostrami) (?:un |il )?)?(?:aggiornami|briefing|bollettino|priorita)(?: di oggi| del giorno| della giornata| sulle priorita)?")
_INVIO=re.compile(r"^(?:invia|manda|inoltra|spedisci|trasmetti|emetti|pubblica|confermo l invio)\b.*\b(?:e mail|mail|email|fattura|sdi|messaggio)\b")
_ACCORDI=re.compile(r"^(?:cambia|modifica|aggiorna|riduci|aumenta|cancella|elimina)\b.*\b(?:accord[io]|prezz[io]|compenso|tariff[ae]|contratt[oi]|condizioni economiche|listino)\b")

def gestisci(env,db,spazio,testo,c,turno):
    if any(turno.get(k) for k in (*assist.BLOCCHI,"_solo_promemoria") if k!="direzione_id"):
        return
    locale=turno.get("locale") is True and turno.get("canale")!="whatsapp"
    turno["_consulta"]=True
    from . import limiti_permanenti
    limite = limiti_permanenti.gestisci(c, locale)
    if limite:
        return limite
    if locale:
        from . import registro
        esito=registro.comando(c)
        if esito:
            return esito,{}
    if locale and c in ("mostrami le regole di jarvis","regole di jarvis","mostrami le regole"):
        from . import regole
        righe=[k+" · "+(", ".join(v) if isinstance(v,tuple) else v) for k,v in regole.leggi().items()]
        testo="\n".join(righe)
        return testo,{"voce":"Le impostazioni sono sullo schermo.","pannello":"lettura","dati_pannello":{"titolo":"Regole di Jarvis","testo":testo}}
    if c in ("chi sei","qual e il tuo ruolo","che ruolo hai","qual e il tuo compito"):
        return ("Sono Jarvis, direttore operativo e Chief of Staff di AndreaDesign per Andrea Salardi. "
                "Organizzo le priorità, segnalo rischi e preparo bozze. Le decisioni finali spettano a Lei.",{
                "voce":"Sono Jarvis, il suo direttore operativo. Organizzo le priorità, segnalo i rischi e preparo le bozze. Le decisioni finali spettano a Lei."}) if locale else ("Sono Jarvis, il suo assistente operativo.",{})
    if (not locale and re.search(r"\b(?:ha|hanno) (?:gia )?risposto\b", c)
            and (re.search(r"\b(?:preventivo|cliente|offerta|proposta|email|mail|e mail|richiesta)\b", c)
                 or c.endswith("ha risposto") or c.endswith("hanno risposto"))
            and not re.search(r"\b(?:bozza|scrivi|traduci|riassumi|correggi|riscrivi)\b", c)):
        return ("Non ho verificato la risposta. Se intende una mail, la posta si consulta sul Mac. "
                "Il fascicolo da solo non conferma che il cliente abbia risposto."), {"_limite_wa":"mail"}
    if _BRIEF.fullmatch(c):
        return bollettino.prepara(env,PORTA==8773) if locale else ("Apra il briefing sulla scrivania del Mac.",{"_limite_wa":"briefing"})
    if locale and (c in ("apri invii","apri gli invii","nuova mail","nuova email","nuova fattura","apri fatture e corrispettivi","prepara invio mail")
                   or _INVIO.search(c) and re.search(r"\b(?:sdi|fattura|mail|email)\b",c)):
        if re.search(r"\b(?:fattura|fatture|sdi)\b",c):
            tipo="fattura"
            frase="Per l’invio allo SDI prepari il documento e confermi sul portale dell’Agenzia. Nessuna trasmissione."
            voce="Prepari il documento e confermi sul portale dell’Agenzia. Nessun invio eseguito."
        else:
            tipo="mail"
            frase=voce="Per l’invio apra il pannello, verifichi il testo e confermi sul Mac. Nessun invio eseguito."
        from . import regole,risposte
        if tipo=="mail" and "invio email" in regole.piano().blocchi:
            frase=voce="Invio email sospeso dalle regole locali. Posso preparare una bozza."
        elif tipo=="fattura" and "esportazione XML" in regole.piano().blocchi:
            frase=voce="Esportazione XML sospesa dalle regole locali. Posso preparare una bozza."
        elif risposte.profilo("posta" if tipo=="mail" else "fatture").get("tu"):
            if tipo=="mail":
                frase=voce="Per l’invio apri il pannello, verifica il testo e conferma sul Mac. Nessun invio eseguito."
            else:
                frase=voce="Per l’invio allo SDI prepara il documento e conferma sul portale dell’Agenzia. Nessuna trasmissione."
        return frase,{"voce":voce,"pannello":"lettura","dati_pannello":{"titolo":"Invii","testo":frase,"invii":tipo}}
    if _INVIO.search(c):
        return "Invio a terzi non collegato. Posso preparare una bozza sul Mac. Nessuna operazione eseguita.",{}
    if (_ACCORDI.search(c) and not re.search(r"\b(?:vault|second brain|banca dati|obsidian)\b",c)
            and re.search(r"\b(?:accord[io]|contratt[oi]|cliente|fornitore|condizioni economiche|listino)\b",c)):
        return ("Prima servono l’accordo vigente, il nuovo valore, l’impatto sul margine e la sua conferma. "
                "Nessuna modifica eseguita.",{})
    posta=posta_esecutiva.gestisci(env,db,spazio,c,turno,locale)
    if posta is not None:
        return posta
    return fatturazione.gestisci(env,db,spazio,lingua_jarvis.senza_saluto(testo),c,locale)
