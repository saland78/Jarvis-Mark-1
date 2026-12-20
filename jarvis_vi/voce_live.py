"""Resa italiana locale. Non interpreta comandi né legge il contenuto privato di pannelli."""
from datetime import date
import re
from .voce_strumenti import data_italiana
from .voce_sicura import sanitizza

_RISERVATO = "Per riservatezza, controlla il testo sullo schermo."
_ERRORE = "Non sono riuscito a completare la verifica."
_INCOMPLETO = "Non ho dati sufficienti per darti una risposta sicura."
_TECNICO = re.compile(
    r"(?im)\b(?:traceback|stack trace|tool_call(?:_id)?|event_id|widget|call_id|"
    r"payload|debug|exception|[a-z.]+error|calendar_list|calendar_events|get_weather|search_mail)\b"
    r"|^\s*(?:\{[\s\S]*\}|\[\s*\{|file [\"']/|at \w+\()")
_PREFISSO = re.compile(
    r"(?im)^[ \t]*(?:\[(?:crm|agenda|posta|meteo|commesse|mail|jarvis)[\w. -]*\]"
    r"|(?:crm|agenda|posta|meteo|commesse|mail)[._][\w.-]+\s*[:·]|(?:osta|genda|eteo)\.\s+)[ \t]*")
_DATA = re.compile(r"(?<![\w/.-])(\d{4}-\d{2}-\d{2})(?![\w/-]|\.\w)")
_ORA_POSTA = re.compile(r"(?m)^(\d+\. )(\d\d)/(\d\d) (\d\d:\d\d)(?= · )")
_EMAIL_LINK = re.compile(r"(?i)(?:https?://|www\.)\S+|[\w.+%-]+@[\w.-]+|(?:/Users/|/home/|/Volumes/|~/)\S+")
_SOMMA = r"(?:\d{1,3}(?:\.\d{3})+|\d+)(?:,\d{1,2})?"
_EURO = re.compile(r"(?i)(?<![\w.,])(?:€[ \t]*("+_SOMMA+r")(?!\d|[.,]\d)|("+_SOMMA+r")[ \t]*(?:€|eur\b|euro\b))")
_PROTETTE = ("anteprima","anteprima_in_attesa","_anteprima_wa","bozza_id","_privata_wa",
             "fonti_preventivo","operazione_vault","rapporto","proposta_progetto_id","integrale")


def _giorno(m):
    try:
        return data_italiana(date.fromisoformat(m[1]))
    except ValueError:
        return _INCOMPLETO


def _posta(m):
    try:
        giorno = data_italiana(date(2000, int(m[3]), int(m[2]))).rsplit(" ",1)[0]
    except ValueError:
        return m[0]
    return f"{m[1]}{giorno} alle {m[4]}"


def _euro(m):
    unita, _, resto = (m[1] or m[2]).replace(".","").partition(",")
    centesimi = int(resto.ljust(2,"0"))
    if not centesimi:
        return unita+" euro"
    frazione = "un centesimo" if centesimi==1 else f"{centesimi} centesimi"
    return f"{unita} euro e {frazione}"


def _prosa(testo, *, per_voce=True):
    testo = _PREFISSO.sub("", testo)
    if _TECNICO.search(testo):
        return _ERRORE
    testo = _DATA.sub(_giorno, testo)
    if _INCOMPLETO in testo:
        return _INCOMPLETO
    testo = _ORA_POSTA.sub(_posta, testo)
    if per_voce:
        testo = _EURO.sub(_euro, testo)
    if per_voce:
        testo = re.sub(r"(?m)^[ \t]*[•·][ \t]*","",testo)
        testo = re.sub(r"[ \t]*[·•|]+[ \t]*",", ",testo)
    return testo


def _visibile(testo):
    # Non riscrivere URL, indirizzi, riferimenti locali o nomi di file.
    if _TECNICO.search(_PREFISSO.sub("",_EMAIL_LINK.sub("",testo))):
        return _ERRORE
    parti=[]
    ultimo=0
    for m in _EMAIL_LINK.finditer(testo):
        parti.extend([_prosa(testo[ultimo:m.start()], per_voce=False), m[0]])
        ultimo=m.end()
    return "".join(parti)+_prosa(testo[ultimo:], per_voce=False)


def parlato(testo):
    """Solo prosa già autorizzata. Il motore TTS continua a verificare la lingua."""
    if not isinstance(testo,str) or not testo.strip():
        return _INCOMPLETO
    testo=re.sub(r"(?im)^\s*fonte\s*[·:,]\s*https?://\S+\s*$","",testo)
    testo=_EMAIL_LINK.sub("il riferimento scritto",testo)
    testo=_prosa(testo)
    testo=re.sub(r"(?<=\d)\s*mm\b"," millimetri",testo)
    testo=re.sub(r"(?<=[.!?])\s*\n+\s*", " ", testo)
    testo=re.sub(r"\s*\n+\s*", ". ", testo)
    try:
        return sanitizza(testo)
    except ValueError:
        return _INCOMPLETO


def presenta(testo,extra,*,riservata=False):
    """Accetta prosa oppure payload con campi pubblici sintesi, risposta o testo."""
    dati=dict(extra or {})
    if isinstance(testo,dict):
        testo=next((testo[k] for k in ("sintesi","risposta","testo") if isinstance(testo.get(k),str)),
                   _ERRORE if testo.get("errore") else _INCOMPLETO)
    if not isinstance(testo,str):
        testo=_INCOMPLETO
    pannello=dati.get("dati_pannello")
    pannello=pannello if isinstance(pannello,dict) else {}
    blocco=(any(dati.get(k) for k in _PROTETTE) or pannello.get("invii")
            or pannello.get("titolo")=="Regole di Jarvis" or testo==pannello.get("testo")
            or testo.startswith(("Bozza email","Mail inviata","Estratto dal documento","Estratto dall’allegato"))
            or (dati.get("testo_integrale") and not dati.get("_lettura_posta_wa")))
    if riservata:
        dati["voce"]=_RISERVATO
        dati.pop("_audio_posta",None)
        dati.pop("_annuncio_mail",None)
    if blocco:
        return testo,dati
    for chiave in ("voce","_audio_posta"):
        if isinstance(dati.get(chiave),str) and dati[chiave].strip():
            dati[chiave]=parlato(dati[chiave])
    return _visibile(testo),dati
