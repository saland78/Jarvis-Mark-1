"""Politica delle fonti comuni a terminale, Mac e WhatsApp."""

import re
import json
from email.utils import parsedate_to_datetime

import brief_mercato
import aree_lettura
import comprensione
import dialogo_whatsapp
import fonti_vault as f
import lingua_jarvis
import ricerca_pubblica
import router_intenti
import protocollo_azienda

_OPERATIVA = re.compile(
    r"\b(?:meteo|tempo fa|tempo fara|piove|piovera|mac|computer|appuntamenti|agenda|calendario|promemori\w*|ora e|ore sono|bozza|fascicolo|cartella|schermo|microfono|hai imparato|puoi fare|second brain|vault|email|mail|posta|file|documento|comando|ultima volta|ti ricordi)\b"
)
_DOMANDA = re.compile(
    r"^(?:(?:mi|puoi|sapresti|vorrei|sai|dirmi) )*(?:chi|cosa|cos|come|che|qual\w*|quant\w*|quand\w*|dove|perche|spiegami|dimmi|parlami|cerca|verifica|informazioni|mostrami|indicami|elenca|descrivi|raccontami)\b"
)


def estratti(risultati, q, *, mercato=False):
    out = []
    for voce in risultati or ():
        if not isinstance(voce, dict):
            continue
        url = ricerca_pubblica._fonte_https({"web": {"uri": voce.get("url")}})
        if not url or re.search(r"(?i)secret|token=|password|api.?key|@", url):
            continue
        titolo = " ".join(str(voce.get("title") or "").split())[:130]
        if f.PERICOLO.search(titolo):
            continue
        contenuto = str(voce.get("content") or "")
        if not mercato and "|" in contenuto and len(contenuto) > 540:
            contenuto = contenuto[:540].rsplit("\n", 1)[0]
        testo = " ".join(contenuto.split())
        frasi = [
            s for s in re.split(r"(?<=[.!?])\s+", testo) if 10 < len(s) < 600 and not f.PERICOLO.search(s)
        ]
        if mercato and not f.PERICOLO.search(testo):
            # La prima frase può essere un titolo o un numero di elenco.
            # Conservare nello stesso estratto campione, periodo e limiti della misura.
            blocco = testo[:1250]
            if len(testo) > len(blocco):
                fine = max(blocco.rfind(". "), blocco.rfind("|"))
                blocco = blocco[: fine + 1] if fine > 200 else blocco.rsplit(" ", 1)[0] + " […]"
            if len(blocco) > 10:
                frasi = [blocco]
        if not frasi:
            continue
        keys = f.termini(q)
        frase = max(frasi, key=lambda x: len(keys & f.termini(x)))
        if not keys & f.termini(frase):
            if not keys & f.termini(titolo):
                continue
            frase = titolo + " · " + frase
        pubblicazione = str(voce.get("published_date") or "")
        data = f.data_iso(pubblicazione)
        if not data and pubblicazione:
            try:
                data = parsedate_to_datetime(pubblicazione).date().isoformat()
            except (TypeError, ValueError, OverflowError):
                pass
        out.append(f.Riga(url, 0, frase, data))
    return out


def leggibile(r):
    s = r.testo.replace("**", "").replace("[[", "").replace("]]", "")
    if "\n" in s:
        return "Le sezioni sono " + ", ".join(riga.split(" — ")[0] for riga in s.splitlines()) + "."
    campi = [a.strip() for a in s.strip("|").split("|")]
    if len(campi) == 4 and "listino" in r.fonte and "a preventivo" in campi[1].lower():
        return campi[0].removeprefix("prodotto-").capitalize() + ". Il prezzo è a preventivo."
    if len(campi) == 4 and "listino" in r.fonte and "€" in campi[1]:
        nome = campi[0].removeprefix("prodotto-").replace("-", " ")
        return f"{nome.capitalize()}. Prezzo di partenza {campi[1]}, fascia alta {campi[2]}."
    return s.strip("-> |").replace("|", ",")


def risposta(note, web=(), stato="Non consultato.", avviso=""):
    locale = (
        "\n\n".join(
            leggibile(r) + "\n" + r.cita().removeprefix(r.testo + "\n")
            if "listino" in r.fonte and r.testo.startswith("|")
            else r.cita()
            for r in note
        )
        or "Nel vault non ho trovato il dato richiesto."
    )
    online = "\n\n".join(r.cita() for r in web)
    if f.discordi(note):
        avviso = "Le note riportano dati discordanti. Quale fonte devo seguire, Signore?"
    elif note and web and f.discordi([*note, *web]):
        avviso = "Possibile discordanza tra le note e il web. Lascio a Lei la scelta, Signore."
    voce = (
        avviso or (leggibile(note[0]) if note else "") or (web[0].testo if web else locale + " " + stato)
    )
    if web and not note and not avviso:
        voce = "Nel vault non l’ho trovato. Dal web, " + voce
    if note and web and not avviso:
        voce += " Dal web, " + web[0].testo
    testo = (avviso + "\n\n" if avviso else "") + "Dal tuo vault\n" + locale + "\n\nDal web\n" + stato
    if online:
        testo += "\n" + online
    return testo, {
        "voce": voce,
        "fonti_azienda": True,
        "pannello": "ricerca",
        "dati_pannello": {"titolo": "Fonti", "testo": testo, "fonti": [r.fonte for r in web]},
    }


def riservata(env, q):
    """Ultima barriera anche per i gestori preesistenti di ricerca e dialogo."""
    if env.get("JARVIS_BANCA_PRIORITARIA") != "1":
        return False
    s = f.norm(q)
    if f.privato(s) or not ricerca_pubblica.consentita(q):
        return True
    try:
        return f.tenta(lambda: any(f.corrisponde(s, p) for p in f.clienti(f.radice(env))))
    except OSError:
        return True


_APPROFONDISCI = re.compile(
    r"(?:(?:ok|si|va bene|certo|allora|per favore|puoi) )*"
    r"(?:(?:procedi|vai avanti|continua) (?:con |alla |con la |a )?)?"
    r"(?:verifica(?:re)?|fai la verifica|approfondisci|analizza|controlla meglio|cerca ancora)"
    r"(?: (?:la domanda|le fonti|il mercato|i dati|la concorrenza|meglio|ancora))?"
    r"(?: (?:e )?(?:analizza|approfondisci|verifica|per favore))?"
)


def settore_precedente(dati,s):
    # Il consenso vale solo per un approfondimento pubblico del rapporto attivo.
    filo=dati.get("_filo") or {}
    if not filo or dati.get("_citazione_assente"):
        return
    tema=json.loads(filo.get("tema") or "{}")
    if tema.get("tipo")!="analisi_mercato" or not tema.get("rapporto"):
        return
    if not _APPROFONDISCI.fullmatch(s) and not (
        s in {"procedi","ok procedi","si procedi","va bene procedi"}
        and "verifica della domanda" in filo.get("risposta","").lower()
    ):
        return
    if tema.get("settore"):
        return tema["settore"]
    # Rapporti precedenti con il solo percorso. Mai dedurre il tema dal nome del file.
    precedente=router_intenti.mercato(comprensione.parole(lingua_jarvis.senza_saluto(filo.get("domanda",""))))
    return precedente.argomento if precedente else None


def continua_analisi(env, domanda, dati, cerca_web, annuncia):
    if not brief_mercato.attivo(dati):
        return
    if not aree_lettura.vault(env):
        return "Signore, il vault non è disponibile. Non ho avviato ricerche.", {}
    try:
        root = f.tenta(lambda: f.radice(env))
        return brief_mercato.raccogli(root, dati, lingua_jarvis.senza_saluto(domanda), cerca_web, annuncia)
    except (OSError, ValueError):
        return "Signore, non sono riuscito a completare la verifica per l’analisi.", {}


def rispondi(env, domanda, dati, cerca_web, annuncia):
    if not aree_lettura.vault(env):
        return
    try:
        root = f.tenta(lambda: f.radice(env))
        q = lingua_jarvis.senza_saluto(domanda).strip()
        q = re.sub(r"(?i)\bc\.?\s*f\b\.?", "codice fiscale", q)
        s = f.norm(q)
        from dialogo_whatsapp import seguito_pubblico
        if seguito_pubblico(s, dati.get("dialogo") or {}):
            return
        keys = f.termini(q)
        guida = re.fullmatch(r"(?:apri|leggi|mostra|mostrami) (?:il file )?(?:claude|cloud)(?: punto)? md",s)
        istruzioni = (re.search(r"\b(?:facc(?:ia|i) riferimento|usa|consulta|fai riferimento)\b", s)
                        and re.search(r"\b(?:cloud|claude)(?: punto)? md\b",s)
                        and re.search(r"\b(?:second brain|vault|banca dati)\b", s))
        if (guida or istruzioni) and env.get("JARVIS_BANCA_PRIORITARIA")=="1":
            from pathlib import Path
            from itertools import islice
            try:
                righe = f.tenta(lambda: [s for _,s in islice(f._righe(root,Path("CLAUDE.md")),27)
                                          if s and not f.PERICOLO.search(s)])
            except FileNotFoundError:
                return "Signore, la cartella è accessibile ma manca CLAUDE.md alla radice del vault.", {}
            if not righe:
                return "Signore, non riesco a leggere la guida CLAUDE.md del vault.",{}
            dati["_consulta"]=True
            testo="Signore, per i dati dell’attività consulto "+root.name+"/CLAUDE.md e le note pertinenti del vault."
            if dati.get("canale")=="whatsapp":
                return testo,{"fonti_azienda":True}
            return testo,{"fonti_azienda":True,"pannello":"lettura","dati_pannello":{
                "titolo":"Guida del vault","testo":str(root/"CLAUDE.md")+"\n\n"+"\n".join(righe)}}
        if env.get("JARVIS_BANCA_PRIORITARIA")=="1" and re.match(
                r"^(?:(?:per favore|puoi|vorrei che|adesso) )*(?:pag(?:a|hi|are)|bonifica|fai un bonifico|"
                r"effettua (?:il pagamento|un bonifico)|elimina|cancella|rimuovi|invia|spedisci|manda|pubblica)\b",s
        ) and not re.search(r"\b(?:promemoria|annulla la scrittura|annulla la promozione)\b",s):
            return "Signore, non ho eseguito l’operazione. Posso preparare una bozza locale senza inviare, pagare o cancellare.",{}
        # Anche per un comando si consulta l'indice, senza trasformarlo in una ricerca pubblica.
        f.tenta(lambda: f.guida(root, keys))
        if lingua_jarvis.cortesia(domanda) or dati.get("_solo_bozza") or dati.get("_solo_anteprima"):
            return
        if re.fullmatch(r"(?:riprendi|mostrami|riapri|leggi|rileggi) (?:l |la |il )?(?:ultim[oa] )?(?:analisi|report|rapporto)(?: di mercato)?",s):
            from pathlib import Path
            from itertools import islice
            dati["_consulta"] = True
            # Solo il filo SQLite di questo profilo, mai un percorso dal payload.
            filo = dati.get("_filo") or {}
            tema = json.loads(filo.get("tema") or "{}")
            percorso = tema.get("rapporto", "")
            if tema.get("tipo") == "analisi_mercato" and re.fullmatch(
                r"outputs/analisi-mercato/20\d\d-\d\d-\d\d-[a-z0-9-]{1,94}\.md", percorso
            ):
                try:
                    titolo = next((s for _,s in islice(f._righe(root, Path(percorso)),16) if s.startswith("# ")),"")
                except FileNotFoundError:
                    titolo = ""
                if titolo == "# " + filo["risposta"]:
                    return filo["risposta"]+"\n"+percorso, dict(rapporto=percorso, voce=filo["risposta"], fonti_azienda=True)
                return "Signore, il rapporto manca o la conclusione è cambiata. Verifichi il file nel vault.", {}
            return "Signore, in questo scambio non trovo un rapporto. A quale analisi si riferisce?", {}
        seguito = settore_precedente(dati,s)
        if seguito:
            dati["_seguito_lavoro"]=True
            q="Analisi di mercato su "+seguito
        intento = router_intenti.mercato(comprensione.parole(q))
        # L'editoria ha un percorso dedicato con verifiche di prodotto e filtri per età.
        import analisi_libreria
        if intento and analisi_libreria.pertinenti(s):
            return
        if intento:
            if not intento.argomento:
                return brief_mercato.raccogli(root, dati, q, cerca_web, annuncia, nuovo=True)
            import analisi_mercato

            avviso = dati.get("_avviso_mercato")
            if dati.get("canale") == "whatsapp" and callable(avviso):
                annuncia = lambda testo, pannello: avviso(testo)
            return analisi_mercato.esegui(root, intento.argomento, q, cerca_web, annuncia, approfondisci=bool(seguito))
        if not re.match(r"^(?:prepara|crea|scrivi|registra|aggiungi|salva|appunta)\b",s):
            canoniche=f.tenta(lambda:protocollo_azienda.consulta(root,s))
            if canoniche is not None:
                return risposta(canoniche,stato="Non consultato. Fonte aziendale.")
        # Una risposta ellittica non è un argomento pubblico. Lasciare che il gestore
        # della sessione risolva prima il cliente, l'evento o il documento selezionato.
        dato_aziendale = bool(
            keys & {"iban", "prezzo", "iva", "sdi", "fiscale", "pec", "referente", "identita"}
        )
        if not dato_aziendale and re.match(
            r"^(?:e |di cosa |a che |il |la |mi (?:consigli|ritrovi|cerchi|hai)|ok |ah |invece |quello |quella )",
            s,
        ):
            return
        if _OPERATIVA.search(s) or re.search(
            r"\b(?:tempo domani|tempo oggi|tempo a|tempo che|tempo nel|call|impegn\w*|appuntament\w*|bozze|"
            r"instagram|kdp|cronologia|conversazion\w*|memoria|ricordi|decisioni|apprese|regole commerciali|"
            r"compenso|margine|calcola|preventiv\w*|doveva|darmi|pagato|incasso|totale|importo|sconto|saldato|"
            r"storico|contratto|fattura|primo|secondo|precedente|chiesto|al mese|offerta)\b",
            s,
        ):
            if (
                not keys
                & {
                    "validita",
                    "struttura",
                    "regole",
                    "stile",
                    "formato",
                    "modello",
                    "procedura",
                    "durata",
                    "fiscale",
                    "iban",
                    "iva",
                    "referente",
                }
                or "regole commerciali" in s
            ):
                return
        if not (
            _DOMANDA.search(s)
            or (
                dato_aziendale
                and (q.endswith("?") or re.match(r"^(?:la mia|il mio|la nostra|il nostro) ", s))
            )
            or re.match(r"^(?:prezz\w*|listino|tariff\w*|costo|partita iva|iban|codice fiscale)\b", s)
        ):
            return
        if not keys and s != "chi sono":
            return
        if s == "chi sono":
            q = "Identità di Andrea"
            keys = f.termini(q)
        # Verifica separatamente le parti coordinate, senza trasmettere quelle già risolte.
        parti = [q]
        divise = re.split(
            r"\s+e\s+(?=(?:la|il|lo|i|le|gli|come|quanto|quando|chi|quali|che)\s)", q, flags=re.IGNORECASE
        )
        if 1 < len(divise) <= 4 and all(f.termini(p) for p in divise):
            parti = divise
        risultati = [(p, f.tenta(lambda p=p: f.cerca(root, p))) for p in parti]
        note = list(dict.fromkeys(r for _, ris in risultati for r in ris))
        mancanti = [
            p
            for p, ris in risultati
            if not ris
            or not f.termini(p) <= set().union(*(n.chiavi for n in ris))
            or any(
                re.search(r"(?i)da verificare|dato mancante|non disponibile|da completare", n.testo)
                for n in ris
            )
        ]
        ricerca = " e ".join(mancanti)

        # I percorsi biografici e le notizie conservano il filo di persona e data.
        if not note and re.match(r"che ne pensi di ", s) and dialogo_whatsapp.contiene_cliente(q, env):
            return "Signore, quale informazione del fascicolo vuole verificare?", {}
        if (
            not note
            and (re.search(r"\b(?:chi era|mi dici qualcosa su|notizie)\b", s) or s == "chi sono")
            and not dialogo_whatsapp.contiene_cliente(q, env)
        ):
            return
        privato = not f.tenta(lambda: f.pubblico(root, q) and f.pubblico(root, ricerca))
        if privato or f.discordi(note):
            return risposta(
                note,
                stato="Non consultato. I dati riservati restano sul Mac."
                if privato
                else "Non consultato.",
            )
        if not mancanti:
            return risposta(note)
        stato = (
            "Nel vault la risposta è parziale. Ho cercato sul web."
            if note
            else "Nel vault non c'è. Ho cercato sul web."
        )
        try:
            # La domanda pubblica viene dall'utente, mai da una nota o dalla cronologia.
            richiesta = re.sub(
                r"(?i)\b(respirazione|biologia|divisione|membrana) cellulare\b",
                r"\1 delle cellule",
                ricerca,
            )
            risultati_web = f.tenta(lambda: cerca_web(richiesta))
            from jarvis_vi.confronti_pubblici import confronta
            confronto = confronta(env, richiesta, risultati_web)
            if confronto:
                return confronto
            web = estratti(risultati_web, ricerca)
        except (OSError, ValueError) as e:
            return risposta(note, stato=stato + " " + f.errore(e))
        if not web:
            stato += " Nessuna fonte verificabile disponibile."
        return risposta(note, web[:2], stato)
    except (OSError, ValueError) as e:
        return "Signore, verifica interrotta. " + f.errore(e), {}
