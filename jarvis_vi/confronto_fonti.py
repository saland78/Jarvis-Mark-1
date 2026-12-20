"""Confronto in sola lettura per una bozza e schede aziendali. Nessun dato va al modello."""
import re
from datetime import date
from pathlib import Path

import fonti_vault as fonti
from .correzioni_bozza import _DATA, _IMPORTO, _MESI

# Il riconoscimento è chiuso. Una frase imperativa o una richiesta composta va al gestore dedicato.
_CAMPI = {
    "sito": (r"(?:quanto costa il sito|qual e il prezzo del sito)", r"(?:sito(?: web)?|prezzo del sito)"),
    "data": (r"qual e la (?:scadenza|data di consegna)", r"(?:scadenza|consegna|data di consegna)"),
    "referente": (r"chi e il referente", r"referente"),
    "partita IVA": (r"qual e la partita iva", r"(?:partita iva|p[.]? iva)"),
    "codice destinatario": (r"(?:(?:qual e )?il codice (?:sdi|destinatario))", r"codice (?:sdi|destinatario)"),
}
_MAIL = re.compile(r"(?:ho|abbiamo) (?:gia )?(?:inviato|mandato|spedito) (?:la mail|l email) a (.+)")
_NOME = re.compile(r"(?i)^(?:gentile|buongiorno|buonasera) ([^,\n.!?]{2,45}),")


def _intento(c):
    if (m := _MAIL.fullmatch(c)):
        return "mail", m[1]
    for campo, (domanda, _) in _CAMPI.items():
        m = re.fullmatch(rf"(?:e )?(?:{domanda}) (?:di|per) (.+)", c)
        if m:
            return campo, m[1]
    return None, None


def _dato(campo, valore):
    """Solo estratti tipizzati. Mai calcolare o completare identificativi mancanti."""
    if campo == "data":
        if _DATA.fullmatch(valore):
            giorno, mese, *anno = valore.lower().split()
            date(int(anno[0]) if anno else 2000, _MESI.index(mese)+1, int(giorno))
            return valore
    elif campo == "sito":
        if _IMPORTO.fullmatch(valore):
            return valore
    elif campo == "partita IVA" and re.fullmatch(r"(?:IT)?[0-9]{11}",valore):
        return valore
    elif campo == "codice destinatario" and re.fullmatch(r"[A-Z0-9]{6,7}",valore):
        return valore
    elif campo == "referente":
        if re.fullmatch(r"[a-zA-ZÀ-ÿ'’ -]{2,45}", valore):
            return valore


def _righe(root, path):
    try:
        # Non usare nemmeno le righe precedenti al marcatore di sostituzione.
        righe = [(n,s) for n,s in fonti._righe(root,path) if len(s)<300]
    except FileNotFoundError:
        return ()
    if any(re.match("(?i)^(status|stato):.*(?:superseded|sostituit|archiviat)", s) for _,s in righe[:80]):
        return ()
    return [(n,s) for n,s in righe if len(s)<300 and not fonti.PERICOLO.search(s)]


def _consulta(root, cliente, campo, testo):
    nome = fonti.norm(cliente.name)
    valori = []
    schema = _CAMPI[campo][1]
    def estrai(etichetta, riga, percorso, numero):
        if not (m := re.fullmatch(rf"(?:[-*] )?{schema}\s*:\s*(.+)", riga, re.I)):
            return
        valore = m[1].strip().rstrip(".")
        if fonti.norm(valore) in {"da verificare","mancante","da confermare","non disponibile","ignoto"}:
            return
        dato = _dato(campo, valore)
        if not dato:
            raise ValueError("Valore non interpretabile")
        valori.append((etichetta,dato,str(percorso),numero))

    guida = Path("CLAUDE.md")
    for n,riga in _righe(root, guida):
        chiave,sep,resto = riga.strip("| ").partition("|")
        if sep and fonti.norm(chiave)==nome:
            estrai("guida", resto.strip(), guida, n)

    # Nessuna ricerca trasversale. Solo anagrafica del cliente selezionato.
    for i,percorso in enumerate(fonti._percorsi(root,cliente/"00-anagrafica")):
        if i >= 12:
            raise ValueError("Troppe schede")
        for n,riga in _righe(root,percorso):
            estrai("scheda",riga,percorso,n)
    if testo and campo in ("data","sito"):
        pattern = (r"\b(?:consegna|scadenza) (?:il |al )?" if campo=="data"
                   else r"\bsito(?: web)? (?:costa |a |da )")
        for m in re.finditer(pattern,testo,re.I):
            valore = (_DATA if campo=="data" else _IMPORTO).match(testo,m.end())
            if valore and _dato(campo, valore[0]):
                valori.append(("bozza", valore[0], "", 0))
    return valori


def gestisci(env, c, d):
    # Le risposte vocali del pannello restano soggette alla modalità riservata.
    if env.get("JARVIS_BANCA_PRIORITARIA")!="1" or d.get("canale")=="whatsapp" or d.get("_in_risposta_a"):
        return
    filo = d.get("_filo") or {}
    if (d.get("dialogo") or {}).get("tipo")!="testo" or not filo.get("bozza"):
        return
    campo, nome = _intento(c)
    if not campo:
        return
    saluto = _NOME.match(filo["bozza"])
    corrisponde = bool(saluto and fonti.norm(saluto[1]) == nome)
    try:
        root = fonti.radice(env)
        clienti = [p for p in fonti.clienti(root) if fonti.norm(p.name)==nome]
        if not clienti:
            return
        d["_consulta"] = True
        if len(clienti)!=1:
            return "Ho trovato più schede. A quale cliente si riferisce?", {}
        cliente = clienti[0]
        if campo=="mail":
            if not corrisponde:
                return
            return f"Per {cliente.name} vedo la bozza. Non ho una conferma di invio.", {}
        valori = _consulta(root, cliente, campo, filo["bozza"] if corrisponde else "")
    except (ValueError,OSError):
        d["_consulta"] = True
        return "Non riesco a verificare le fonti della bozza. Quale scheda devo controllare?", {}
    etichetta = {"data":"la data di consegna","sito":"il prezzo del sito","referente":"il referente",
                 "partita IVA":"la partita IVA","codice destinatario":"il codice destinatario"}[campo]
    if not valori:
        pronome = "la" if etichetta.startswith("la ") else "lo"
        return f"Per {cliente.name} non trovo {etichetta} nelle fonti verificate. Me {pronome} conferma?", {}
    voci = list(dict.fromkeys((k,v) for k,v,_,_ in valori))
    rif = [f"{p} · riga {n}" for _,_,p,n in valori if p]
    if campo in ("partita IVA","codice destinatario"):
        # Gli identificativi trovati restano a schermo, mai letti o proposti come validati.
        dati = "\n".join(f"{k} — {v}" for k,v in voci[:5])
        stato = "Le fonti divergono" if len({v for _,v in voci})>1 else "Ho trovato un dato da verificare"
        frase = f"{stato} per {cliente.name}. Controlli {etichetta} sullo schermo."
        return frase, dict(voce=frase,pannello="lettura",dati_pannello=dict(
            titolo="Dati da controllare",testo=dati+"\n"+"\n".join(rif)))
    if len({v for _,v in voci})>1:
        dettagli = ", ".join(f"{k} {v}" for k,v in voci[:5])
        frase = f"Per {cliente.name} i dati divergono. {dettagli[0].upper()+dettagli[1:]}. Quale dato devo verificare?"
    elif not rif:
        frase = f"Per {cliente.name} leggo {voci[0][1]} solo nella bozza. Può confermare il dato?"
    else:
        articolo = "il " if campo=="data" else ""
        frase = f"Per {cliente.name}, {etichetta} è {articolo}{voci[0][1]}."
    return frase, dict(voce=frase,pannello="lettura",dati_pannello=dict(
        titolo="Confronto delle fonti",testo=frase+"\n"+"\n".join(rif)))
