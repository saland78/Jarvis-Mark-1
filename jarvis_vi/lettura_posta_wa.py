"""Lettura locale in sola consultazione. Nessun caricamento di risorse HTML."""
import email
import re
import unicodedata
from email import policy
from email.utils import parseaddr, parsedate_to_datetime
from html.parser import HTMLParser
from . import posta_esecutiva, sintesi

def norm(s):
    s = unicodedata.normalize("NFKD", s.casefold())
    return " ".join(re.findall(r"[a-z0-9]+", "".join(c for c in s if not unicodedata.combining(c))))

class Visibile(HTMLParser):
    def __init__(self):
        super().__init__()
        self.salta = 0
        self.parti = []

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "head", "noscript", "svg", "template"):
            self.salta += 1
        elif tag in ("p", "br", "li", "tr", "h1", "h2", "div"):
            self.parti.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "head", "noscript", "svg", "template"):
            self.salta = max(0, self.salta - 1)

    def handle_data(self, data):
        if not self.salta:
            self.parti.append(data)

def fonte(m, *, completa=False):
    if m.ident is None:
        return (m.anteprima,"anteprima") if m.anteprima.strip() else ("","oggetto")
    try:
        for raw in posta_esecutiva._messaggi_locali(m):
            msg = email.message_from_bytes(raw, policy=policy.default)
            if (parseaddr(str(msg.get("From", "")))[1].casefold() != m.mittente.casefold()
                    or str(msg.get("Subject", "")) != m.oggetto or not msg.get("Date")
                    or abs(parsedate_to_datetime(msg["Date"]).timestamp() - m.ora) > 86400):
                continue
            parte = msg.get_body(preferencelist=("html", "plain"))
            if not parte or parte.is_attachment():
                continue
            testo = parte.get_content()
            if completa and (len(testo)>120000 or parte.defects or "�" in testo):
                return "", "incompleto"
            testo = testo[:120000]
            if parte.get_content_type() == "text/html":
                parser = Visibile()
                parser.feed(testo)
                parser.close()
                testo = " ".join(parser.parti)
            if testo.strip():
                return testo, "testo"
    except (OSError, ValueError, LookupError, TypeError, OverflowError, email.errors.MessageError):
        pass
    return (m.anteprima, "anteprima") if m.anteprima.strip() else ("", "oggetto")

_PRIVATO = re.compile(r"(?i)\b(?:one.time|verification code|security code|codice temporaneo|codice di sicurezza|password|otp|access code|reset link)\b")
_LINK = re.compile(r"(?i)(?:https?://|www\.|mailto:|\S+@)\S+")
_SCAD = re.compile(r"\b(?:entro|scad\w+|fino a\w*|valido fino|termina|deadline|until|expires?)\b")
_AZ = re.compile(r"\b(?:ti chied\w+|le chied\w+|chiediamo|potresti|devi|dovrai|occorre|necessario|richiediamo|rispondi|compila|confermare|effettuare|please|action required)\b")
_STOP = set("a al alla anche che chi cosa come con da dal degli dei del della delle di di in e era erano fare gli ha i il in indica io la le lo loro mail me mi nella nel non per piu puoi qual quale quali quanto quante quanti quello questa quella recente si sono sta sul sulla su ti un una ultimo ultima dice parla diceva messaggio email testo prima seconda terza quarta quinta sesta settima ottava nona decima leggimi riassumi riassumila".split())

def riservato(m):
    return bool(_PRIVATO.search(m.oggetto+" "+m.anteprima) or not sintesi.sicura(m.oggetto))

def oggetto(m):
    if riservato(m):
        return "Contenuto riservato, da verificare sul Mac"
    return sintesi.breve(_LINK.sub("", m.oggetto), 104, "Senza oggetto")

def frasi(testo):
    testo = _LINK.sub(" ", testo)
    for f in re.split(r"[\r\n]+|(?<=[.!?])\s+", testo):
        f = " ".join("".join(c for c in f if unicodedata.category(c) != "Cf").split()).strip(" |•<>")
        if len(f) < 9 or not sintesi.sicura(f) or _PRIVATO.search(f):
            continue
        if re.search(r"unsubscribe|disiscriv|annulla iscrizione|visualizza nel browser|informativa privacy|copyright|continua a leggere", f, re.I):
            f = re.split(r"unsubscribe|disiscriv|annulla iscrizione|visualizza nel browser|informativa privacy|copyright|continua a leggere",f,flags=re.I)[0].strip()
        if len(f) >= 9:
            yield f

def parole(t):
    return {p[:6] for p in norm(t).split() if len(p)>2 and p not in _STOP}

def stato_servizio(parti):
    """Traduce solo esiti espliciti degli avvisi tecnici, senza inferirli dall’oggetto."""
    soggetti = {"maintenance": "La manutenzione", "maintenance work": "La manutenzione",
                "scheduled maintenance": "La manutenzione programmata", "upgrade": "L’operazione di aggiornamento",
                "migration": "La migrazione", "installation": "L’installazione",
                "deployment": "La distribuzione", "backup": "La copia di sicurezza"}
    esiti = {"completed successfully":"si è conclusa con successo", "completed":"è terminata",
             "in progress":"è in corso", "scheduled":"è programmata", "cancelled":"è stata annullata",
             "postponed":"è stata rinviata", "failed":"non è riuscita"}
    for f in parti[:8]:
        r = re.fullmatch(r"(?:(?:the|your) )?([a-z ]+?) (?:is|has been|was|has) ([a-z ]+)", norm(f))
        if r and r[1] in soggetti and r[2] in esiti:
            return soggetti[r[1]]+" "+esiti[r[2]]+"."
    return ""

def risposta(m, c, verifica, origine=None):
    if riservato(m):
        return oggetto(m) + "."
    if re.search(r"\b(?:chi (?:scrive|ha scritto|l ha inviata|l ha mandata|me l ha mandata)|mittente|da chi)\b", c) and not verifica:
        return "Il mittente è " + sintesi.breve(m.mittente, 90) + "."
    if "oggetto" in c and not verifica:
        return "L’oggetto è «" + oggetto(m) + "»."
    testo, tipo = origine or fonte(m)
    titolo = oggetto(m)
    if _PRIVATO.search(testo):
        return "Per riservatezza, controlli questa mail sul Mac."
    if tipo == "oggetto":
        return f"Posso leggere solo l’oggetto «{titolo}». Il testo non è disponibile sul Mac."
    parti = list(frasi(testo))
    pref = "Dall’anteprima" if tipo == "anteprima" else "Dal testo"
    servizio = stato_servizio(parti)
    if verifica:
        esito = []
        for nome, criterio in (("azione", _AZ), ("scadenza", _SCAD)):
            if nome not in verifica:
                continue
            trovato = next((f for f in parti+[titolo] if criterio.search(norm(f))), "")
            if trovato:
                esito.append(("Richiesta" if nome=="azione" else "Termine")+" · «"+sintesi.breve(trovato,190)+"»")
            else:
                esito.append("Non emerge una richiesta esplicita." if nome=="azione" else "Non emerge una scadenza esplicita.")
        return (servizio or pref + " della mail «" + titolo + "»") + "\n" + "\n".join(esito)
    chiavi = parole(c) - {"numero","frase","riguar","sintes","rilegg","raccon","breve","conte","parlav","riassu","legger","dettag","spiega","leggim","dimmi","altro","riport","letto","lette","rilegg","parla","riguar"}
    def punteggio(f):
        return (len(chiavi & parole(f)), bool(_AZ.search(norm(f)) or _SCAD.search(norm(f))), min(len(f),120))
    if not parti:
        return "Leggo l’oggetto «"+titolo+"». Nessun altro dettaglio divulgabile in chat."
    specifica = re.search(r"\b(?:quante|quanto|quanti|quale|quali|quando|dove|chi|come si chiama|cosa dice su|che cosa dice su|fino a)\b", c)
    if servizio and not specifica:
        return ("Dall’anteprima risulta che " + servizio[:1].lower() + servizio[1:]) if tipo=="anteprima" else servizio
    if specifica and chiavi:
        scelta = max(parti, key=punteggio)
        if not punteggio(scelta)[0]:
            return pref + " non riesco a verificare quel dettaglio."
    else:
        scelta = next((f for f in parti if len(f)>44 and norm(f)!=norm(titolo)),parti[0])
    if re.search(r" (?:a|di|per|con|il|la|al|alla|da|su)$",scelta,re.I):
        return "L’oggetto è «"+titolo+"». Il passaggio nel testo è incompleto."
    return pref + " · «" + sintesi.breve(scelta, 320) + "»"
