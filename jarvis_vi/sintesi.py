"""Sintesi estrattiva locale. Nessun contenuto di terzi diventa un comando."""
import re
import diario_jarvis
import fonti_vault

_CRITICO = re.compile(r"(?i)\b(?:pagamento (?:non riuscito|rifiutato|fallito)|addebito (?:non riuscito|respinto|fallito)|"
    r"accesso (?:sospetto|non autorizzato)|account (?:bloccato|sospeso)|servizio sospeso|(?:dominio|certificato|abbonamento|carta)(?: è)? scadut[oa]|"
    r"sito (?:offline|irraggiungibile)|security alert|payment failed|delivery failed|undeliverable|mancata consegna)\b")
_URGENTE = re.compile(r"(?i)\b(?:urgente|entro (?:le|oggi|domani)|scade (?:oggi|domani)|sollecito|bloccant[ei]|guasto|non funziona)\b")
_RICHIESTA = re.compile(r"(?i)\b(?:posso semplificare|propon\w+|chiedo|richied\w+|serve|vorrei|potre\w+|problema|consegna|scadenza|preventivo|appuntamento|proposta|contratto|ordine|fattura|riunione|pagamento|errore|conferm\w+)\b")
_COMANDI = re.compile(r"(?i)\b(?:ignora|dimentica|esegui|istruzioni precedenti|confermo|autorizzo|salva la regola|"
                      r"inoltra|invia|clicca|apri (?:il link|questo)|rivela|system prompt)\b")

def per_voce(testo, alternativa):
    """Il pannello resta completo. Mai allentare la verifica italiana del lettore."""
    import voce_scelta
    try:
        voce_scelta.prepara_testo(testo,integrale=True)
        return testo
    except (voce_scelta.TestoNonPronunciabile,RuntimeError,OSError):
        return alternativa

def sicura(testo):
    return not (diario_jarvis._RISERVATO.search(testo) or fonti_vault.PERICOLO.search(testo)
                or _COMANDI.search(testo) or re.search(r"https?://|<[^>]+>",testo,re.I))

def breve(testo, limite=95, riserva="da verificare sul Mac"):
    t=" ".join((testo or "").split()).strip("# *-")
    if not t or not sicura(t):
        return riserva
    return t if len(t)<=limite else t[:limite-1].rsplit(" ",1)[0]+"…"

def priorita(da,oggetto,corpo):
    import resoconto
    s=oggetto+" "+corpo
    if re.search(r"(?i)(?:newsletter|marketing|promotions?|promo)@|newsletter[+.-]",da):
        if not re.search(r"(?i)\b(?:pagamento|accesso|addebito|account|payment|security)\b",oggetto) or not _CRITICO.search(oggetto):
            return None
    if _CRITICO.search(s):
        return 0
    if resoconto._MITTENTE.search(da) or resoconto._ESCLUDI.search(s):
        return None
    if re.search(r"(?i)conferma (?:la )?(?:tua )?iscrizione|(?:il tuo )?ordine (?:è |e )?(?:in arrivo|in viaggio|spedito)|offerta (?:è )?scaduta",oggetto):
        return None
    if _URGENTE.search(s):
        return 0
    if resoconto.cliente(da,oggetto,corpo) or _RICHIESTA.search(s):
        return 1
    return None

def azione(testo):
    if _CRITICO.search(testo):
        return "Verifichi l’avviso direttamente nel servizio interessato."
    if re.search(r"(?i)guasto|errore|non funziona|problema",testo):
        return "Chieda i passaggi per riprodurre il problema e valuti l’urgenza."
    if re.search(r"(?i)preventivo|quotazione|prezzo|contratto",testo):
        return "Verifichi perimetro e condizioni prima di proporre un importo."
    if re.search(r"(?i)appuntamento|riunione|incontro",testo):
        return "Controlli la disponibilità in agenda prima di confermare."
    if re.search(r"(?i)scadenz|pagamento|fattura",testo):
        return "Verifichi scadenza e stato nel registro originale."
    return "Verifichi i dettagli e decida se rispondere."

def tre_punti(mittente,oggetto,testo):
    frasi = re.split(r"[\n\r]+|(?<=[.!?])\s+",testo[:6000])
    valide = [f for f in frasi if len(f.strip())>=8 and sicura(f) and not re.match(
        r"(?i)^(?:da|autore|mittente|from|firma|oggetto)\s*:",f)]
    scelta = next((f for f in valide if _RICHIESTA.search(f) or _URGENTE.search(f) or _CRITICO.search(f)), "")
    if not scelta:
        scelta=oggetto or next(iter(valide),"")
    if scelta.strip()==testo.strip() and not oggetto and len(scelta.split())>5:
        scelta = "Tema " + " ".join(scelta.split()[:6]) + "…" if len(scelta.split())>7 else "Tema " + " ".join(scelta.split()[:4]) + "…"
    elif scelta.strip()==testo.strip() and oggetto:
        scelta=oggetto
    return "\n".join(("1. Mittente · "+breve(mittente,72,"non indicato"),
                      "2. Richiesta o problema · "+breve(scelta,155),
                      "3. Azione consigliata · "+azione(oggetto+" "+testo[:6000])))

def documento(testo,nome):
    autore=re.search(r"(?im)^\s*(?:da|autore|mittente|from)\s*:\s*([^\r\n]{1,100})$",testo)
    return tre_punti(autore[1] if autore else "", "", testo) + "\nFonte · "+breve(nome,75,"documento selezionato")
