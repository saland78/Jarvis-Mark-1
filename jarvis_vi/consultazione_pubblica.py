"""Letture pubbliche esplicite. Alla rete non arrivano mai cronologia o note."""
import re
from urllib.parse import urlsplit

import comprensione
import fonti_strategia as web
import ricerca_pubblica
from jarvis_vi.aziende_locali import _Pagina, _leggi, pagine

_SITO = re.compile(
    r"(?:(?:per favore|puoi) )?(?:analizza|esamina|leggi|controlla|visita)(?: il)?(?: sito(?: web)?)? "
    r"(?:https://)?((?:www\.)?[a-z0-9][a-z0-9-]{0,62}\.[a-z]{2,20})/?(?:[ ,]+(.+))?", re.I)
_MESI = "gennaio febbraio marzo aprile maggio giugno luglio agosto settembre ottobre novembre dicembre".split()
_MESE = "(?:" + "|".join(_MESI) + ")"
_ORARI = re.compile(
    r"(?:cerca|trova|verifica|controlla)(?: sul web| online| in rete| su internet)? (?:gli )?"
    r"orari(?: di apertura)? (?:del|di) (museo|parco|teatro|palazzo|castello) "
    r"([a-zà-ù]+(?: [a-zà-ù]+){0,4}?) (?:di|a) ([a-zà-ù]+) (?:a|in|per) ("+_MESE+r")"
    r"(?: e (?:indicami|dammi|mostrami) (?:anche )?il sito ufficiale)?", re.I)
_PERIODO = re.compile(
    rf"da ({_MESE}) (?:a|ad) ({_MESE})[ :]+(?:tutti i giorni )?dalle "
    r"([0-2]?\d[.:][0-5]\d) alle ([0-2]?\d[.:][0-5]\d)", re.I)
_CHIUSO = re.compile(rf"\bchius[oi] (?:il )?(\d{{1,2}}°? {_MESE}(?: e (?:il )?\d{{1,2}}°? {_MESE})*)", re.I)


def _risposta(titolo, corpo, *fonti):
    testo = corpo + "".join("\n" + fonte for fonte in fonti)
    sintesi = corpo.split("\n",1)[0]
    return testo, dict(pannello="ricerca", voce=sintesi, _sintesi_pubblica=sintesi,
                       dati_pannello=dict(titolo=titolo, testo=corpo, fonti=list(fonti)))


def _azienda(host, richiesta):
    url = "https://" + host.lower()
    dominio = web._dominio(url)
    if not dominio or not ricerca_pubblica.consentita(dominio):
        return
    servizi = ("progettazione", "installazione", "manutenzione", "riparazione", "ammodernamento",
               "collaudo", "assistenza", "noleggio", "produzione", "consulenza", "stampa", "formazione")
    prodotti = ("ascensori", "montacarichi", "scale mobili", "serramenti", "macchinari",
                "impianti elettrici", "software", "siti web", "insegne", "motori", "arredamenti")
    for fonte, testo in pagine(url, web._ESCLUDI):
        if urlsplit(fonte).query:
            continue
        def presenti(voci):
            return [v for v in voci if re.search(r"\b"+re.escape(v)+r"\b", testo, re.I)]
        attivita, oggetti = presenti(servizi), presenti(prodotti)
        if not attivita:
            continue
        frase = "Sul sito di " + dominio + " ho trovato " + ", ".join(attivita[:6]) + "."
        if oggetti:
            frase += " Tra i prodotti citati figurano " + ", ".join(oggetti[:3]) + "."
        if re.search(r"\b(?:automazion[ei]|ai|ia|intelligenza artificiale)\b", richiesta, re.I):
            if "manutenzione" in attivita or "riparazione" in attivita:
                idea = ("trasformare le richieste di manutenzione ordinaria in schede per i tecnici, "
                        "con luogo, modello e problema segnalato. Le emergenze restano agli operatori")
            elif "produzione" in attivita or "stampa" in attivita:
                idea = "estrarre quantità e specifiche dalle richieste di preventivo e segnalare i dati mancanti"
            else:
                idea = "classificare le richieste per servizio e preparare una risposta da far verificare al personale"
            frase += " Proporrei di usare l’intelligenza artificiale per " + idea + "."
        return _risposta("Servizi sul sito", frase, fonte)
    return _risposta("Analisi sito", "Non ho potuto verificare i servizi sul sito di " + dominio + ".")


def _pagina(url, parole):
    finale, html = _leggi(url)
    if not finale or web._dominio(finale) != web._dominio(url) or urlsplit(finale).query:
        return None
    parser = _Pagina()
    parser.feed(html)
    testo = " ".join(" ".join(parser.testo).lower().split())
    if not parole <= set(re.findall(r"[a-zà-ù]+", testo[:150])):
        return None
    return finale, html, testo


def _visita(m, cerca_web):
    tipo, nome, citta, mese = (s.lower() for s in m.groups())
    parole = set((tipo+" "+nome+" "+citta).split()) - {"di", "a", "del"}
    # Solo schede dell'ente locale. Il collegamento alla struttura deve provenire
    # dalla pagina letta, con denominazione verificata su entrambi i siti.
    enti = {"visit"+citta+".it", "comune."+citta+".it", citta+"turismo.it", "turismo"+citta+".it"}
    query = f"orari apertura {tipo} {nome} di {citta} {mese} sito ufficiale"
    for r in cerca_web(query) or []:
        url = r.get("url", "")
        if web._dominio(url) not in enti or urlsplit(url).query:
            continue
        if not parole <= set(re.findall(r"[a-zà-ù]+", url.lower()+" "+r.get("title","").lower())):
            continue
        scheda = _pagina(url, parole)
        if not scheda:
            continue
        pagina, html, testo = scheda
        for periodo in _PERIODO.finditer(testo):
            da, a, apre, chiude = periodo.groups()
            if (_MESI.index(mese)-_MESI.index(da)) % 12 > (_MESI.index(a)-_MESI.index(da)) % 12:
                continue
            chiusura = _CHIUSO.search(testo, max(0,periodo.start()-300), periodo.end()+500)
            frase = (f"{tipo.title()} {nome.title()} di {citta.title()}. A {mese} "
                     f"l’orario indicato è dalle {apre} alle {chiude}.")
            if chiusura:
                frase += " Chiuso il " + re.sub(r"\b1 (?=[a-z])", "1° ", chiusura[1].replace(" e ", " e il ")) + "."
            for link in dict.fromkeys(re.findall(r'href="(https://[a-zA-Z0-9./_-]{6,250})"', html)):
                host = web._dominio(link)
                if host and host not in enti and any(w in host for w in nome.split() if len(w)>3):
                    ufficiale = _pagina(link, parole)
                    if ufficiale:
                        return _risposta("Orari di apertura", frase+"\nSito ufficiale", ufficiale[0], pagina)
            return _risposta("Orari di apertura", frase+" Fonte turistica locale.", pagina)
    return _risposta("Orari di apertura", "Non ho verificato gli orari del mese su una fonte istituzionale.")


def gestisci(testo, env, cerca_web):
    frase = " ".join(testo.strip().rstrip(".?!").split())
    if (len(frase)>250 or comprensione.vieta_web(frase) or
            re.search(r"\b(?:offline|riservato|senza (?:internet|rete|web)|non (?:consultare|aprire|cercare))\b",frase,re.I)):
        return
    sito, visita = _SITO.fullmatch(frase), _ORARI.fullmatch(frase)
    try:
        if sito and ricerca_pubblica.consentita(sito[2] or "") and (not sito[2] or re.search(r"\b(?:servizi|automazion[ei]|attività|offre|prodotti)\b", sito[2], re.I)):
            return _azienda(sito[1], sito[2])
        if visita and ricerca_pubblica.consentita(frase):
            return _visita(visita, cerca_web)
    except (ValueError, OSError, TypeError, LookupError, web.http.client.HTTPException, AssertionError):
        return _risposta("Consultazione", "Non ho potuto verificare la pagina pubblica.")
