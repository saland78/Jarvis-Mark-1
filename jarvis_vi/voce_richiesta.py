"""Canale della risposta separato dal tipo del messaggio e dalle autorizzazioni."""
import re
import sqlite3
from contextlib import closing
from .voce_live import parlato as _parlato

def parlato(testo):
    testo=re.sub(r"(?i)\b(dell|all|nell|sull|dall|l)['’]account\b",lambda m:{"dell":"del","all":"al","nell":"nel","sull":"sul","dall":"dal","l":"il"}[m[1].lower()]+" profilo",testo)
    testo=re.sub(r"(?i)\baccount\b","profilo",testo)
    t=re.sub(r"(?i)\bn\.\s*(?=\d)", "numero ", testo)
    t=re.sub(r"(?<=\d)\s*km\b"," chilometri",t,flags=re.I)
    t=re.sub(r"(?<=\d)\s*kg\b"," chilogrammi",t,flags=re.I)
    def gruppo(m):
        a,b=m.groups()
        return ("mille" if int(a)==1 else a+" mila")+(" "+str(int(b)) if int(b) else "")
    t=re.sub(r"(?<![\d.])(\d{1,3})[. \u202f](\d{3})(?= (?:chilometri|chilogrammi|metri)\b)",gruppo,t)
    return _parlato(re.sub(r"(?i)\bmail\b","posta elettronica",re.sub(r"^Mail (\d+)",r"Messaggio numero \1",t)))


_MODO = (r"(?:(?:con|in|tramite|via|come|per)\s+(?:(?:un|il)\s+)?"
         r"(?:messaggio\s+|nota\s+)?(?:vocale|audio)|(?:a|in|ad alta) voce|vocalmente)")
_VERBO = (r"(?:rispondi(?:mi)?|rispondermi|dimmelo|dirmelo|dillo|ripeti(?:melo)?|"
          r"ripetermelo|leggimel[oa]|leggermel[oa]|mandamel[oa]|inviamel[oa]|"
          r"(?:manda(?:mi|rmi)|invia(?:mi|rmi)|fammi|farmi) (?:la )?risposta)")
_RICHIESTA = (r"(?:(?:jarvis|per favore|per piacere|gentilmente|puoi|potresti|mi|"
              r"vorrei che|ti chiedo di|riesci a)[, ]+)*(?:"
              + _VERBO + r"(?: pure| anche| per favore)? " + _MODO +
              r"|(?:manda(?:mi|rmi)?|invia(?:mi|rmi)?|fammi|farmi|vorrei) "
              r"(?:un |una )?(?:messaggio |nota )?(?:vocale|audio)(?: di risposta)?"
              r"|(?:la )?risposta " + _MODO + r"|" + _MODO + r")"
              r"(?: per favore| grazie| per piacere)?")
_FINE = re.compile(r"(?:^|[\s,;:]+)(?:e )?" + _RICHIESTA + r"[.,:; !?]*$", re.I)
_INIZIO = re.compile(r"^" + _RICHIESTA + r"[.,:; !?]+", re.I)
_NON = re.compile(r"\b(?:non|senza|evita|mai|niente|nessun|anzich[eé]|invece di|"
                  r"testualmente|per iscritto|inoltra\w*|allega\w*)\b",re.I)
_AZIONE = re.compile(r"^(?:(?:s[iì]|ok|vai|procedi|manda|invia|confermo|conferma|spedisci|annulla)\b)",re.I)

def estrai(testo):
    if not isinstance(testo,str) or not testo.strip() or _NON.search(re.sub(r"\bnon lett[aeio]\b","",testo,flags=re.I)):
        return testo,False
    t=' '.join(testo.split())
    m=_FINE.search(t)
    if m:
        resto=t[:m.start()].rstrip(' ,;:')
        if re.search(r'\b(?:testo|oggetto|scrivi|detto|rispondi cos[iì]|dettatura)\b',resto,re.I):
            return testo,False
    else:
        m=_INIZIO.match(t)
        if not m:return testo,False
        resto=t[m.end():].strip()
    if re.match(r"^(?:ok|s[iì]|va bene)[ ,]+(?:leggi|rileggi|dimmi|riassumi)",resto,re.I):
        resto=re.sub(r"^(?:ok|s[iì]|va bene)[ ,]+","",resto,flags=re.I)
    if _AZIONE.match(resto) or re.match(r"^(?:a |ad |per |da |di |su WhatsApp)",resto,re.I):
        return testo,False
    return resto,True

def ricorda(db,riferimento,risposta):
    """Una sola risposta autorizzata per mittente, mai materiale di conferma."""
    import diario_jarvis
    if not riferimento:return
    t=risposta if isinstance(risposta,str) else ''
    if len(t)>3800 or diario_jarvis._RISERVATO.search(t) or re.search(
            r'@|/Users/|/Volumes/|\b(?:bozz[ae]|conferm\w*|codice|password|token|pin|otp)\b',t,re.I):
        t=''
    try:
        with closing(sqlite3.connect(db,timeout=2)) as c, c:
            c.execute("create table if not exists ultima_voce_wa(owner text primary key, testo text not null)")
            c.execute("delete from ultima_voce_wa where owner=?",(riferimento,))
            if t:c.execute("insert into ultima_voce_wa values(?,?)",(riferimento,t))
    except sqlite3.Error:
        print("Memoria vocale non disponibile",flush=True)

def ripeti(db,riferimento):
    from . import regole
    with regole.turno():
        if regole.piano().riservata:
            return "La voce è riservata. Ti rispondo per iscritto.",{}
    try:
        with closing(sqlite3.connect(db,timeout=2)) as c:
            r=c.execute("select testo from ultima_voce_wa where owner=?",(riferimento,)).fetchone()
        if r and r[0]:return parlato(r[0]),{'_parla_live':True}
    except sqlite3.Error:
        pass
    return "Quale risposta vuoi ascoltare?",{'_parla_live':True}
