"""Dialogo del mittente autorizzato. Il diario locale non è la cronologia del modello."""
import re
import time
from urllib.parse import urlsplit

import aree_lettura
import comprensione
import diario_jarvis
import fascicoli
import lettura_progetti
import ricerca_pubblica

_GIORNI = {"oggi": "oggi", "domani": "domani", "dopodomani": "dopodomani",
           "today": "oggi", "tomorrow": "domani", "the day after tomorrow": "dopodomani"}
_GIORNO = "(?:" + "|".join(_GIORNI) + ")"
_PRIVATO = re.compile(
    r"\b(?:my|our|private|customer|client|project|folder|invoice|quote|calendar|meeting|appointment|"
    r"address|phone|account|diario|archivio|appuntament\w*|riunion\w*|soldi|stipendio|saldo|"
    r"contratt\w*|budget|scheda|accordi|contatt\w*|anagrafica|aziendali|pagamenti|mac|computer)\b", re.I)
_CERCA = re.compile(
    r"^(?:(?:puoi|potresti|mi puoi|mi|per favore) )?(?:cerca(?:mi)?|trova(?:mi)?|verifica|"
    r"informati|documentati|fai una ricerca|search(?: the web)?|look up)"
    r"(?: (?:sul web|in rete|su internet|online|on the web))?(?: (?:su|for|about))?(?:[\s,:]+|$)", re.I)
_FATTO = re.compile(
    r"^(?:come si |come fare |chi |che (?:cos|cosa (?:è|sono|significa|succede))|cos è |cosa (?:è|sono|significa|succede) |"
    r"quando |dove |qual è |quanto (?:è|dista|misura|dura) |parlami di |spiegami |"
    r"who |when |where |what (?:is|are|was|were|s) |how (?:many|much|does|did) |tell me about )")
_IDEE = re.compile(
    r"^(?:dammi|fammi|mi dai|aiutami|mi aiuti|suggerisci\w*|consiglia\w*|proponi\w*|"
    r"racconta\w*|scrivi\w*|crea\w*|inventa\w*|prepara\w*|traduci|riscrivi|give me|write|create|suggest|draft|translate)\b")
_SEGUITO = re.compile(
    r"(?:(?:e|ma|ok|and) )?(?:ancora|ancora un[oa]|un altr[oa]|altre idee|altr[oi]|"
    r"(?:fammel[oa] |rendil[oa] |fall[oa] )?più (?:breve|cort[oa]|chiaro|semplice|formale|creativ[oa])|"
    r"spiegamelo meglio|spiegami meglio|puoi farmi un esempio|fammi un esempio|continua il ragionamento|"
    r"fammi un altro esempio|un altr[ao] (?:versione|esempio|proposta)|parliamone ancora|e se volessi (?:il|la) (?:prim|second|terz)[oa]|"
    r"(?:come ti dicevo )?meglio per (?:bambini|ragazzi|adulti)|"
    r"in inglese|in italiano|shorter|another one|more ideas|make it shorter)")
_FONTE = re.compile(r"\n\[FONTE: (https://[^\s\]]+)\]$")


def contesto(dati):
    prima = dati.get("dialogo") or {}
    return prima if isinstance(prima, dict) else {}


def tema(tipo, **campi):
    return {"tipo": tipo, "ora": time.monotonic(), **campi}


def contiene_cliente(testo, env):
    """Verifica solo i nomi delle cartelle locali prima di proporre una località."""
    if not env:
        return False
    parti = [lettura_progetti._norm(p) for p in re.findall(r"[^\W_]+", testo)]
    ngrammi = {"".join(parti[i : i + n]) for i in range(len(parti)) for n in range(1, 9)}
    radici = (("Second Brain", aree_lettura.vault(env)),)
    return any(
        lettura_progetti._norm(rel.name) in ngrammi
        for _, _, rel in fascicoli._catalogo(radici)
        if len(rel.parts) == 3 and rel.parts[1] in ("clienti", "prospect")
    )


_LUOGO = re.compile(
    rf"(?:(?P<prima>{_GIORNO})[, ]+)?(?:(?:se (?:invece )?)?(?:vado|andassi|andiamo|mi sposto|sono) )?"
    rf"(?:a|ad|in) (?P<citta>[^\W\d_]+(?:[ ,’'-]+[^\W\d_]+){{0,7}}?)"
    rf"(?:[, ]+(?P<dopo>{_GIORNO}))?",
    re.I,
)
_NON_LUOGO = re.compile(
    rf"\b(?:{_GIORNO}|luned[iì]|marted[iì]|mercoled[iì]|gioved[iì]|venerd[iì]|sabato|domenica|"
    r"chi|che|cosa|quale|quanto|dove|quando|come|proposito|invece|poi|anche|ma|se|solo|"
    r"ho|ha|devo|serve|abbiamo|sono|con|per|impegn\w*|dimm\w*|manda\w*|scriv\w*|invi\w*|leggi\w*|"
    r"apri\w*|cerca\w*|trova\w*|azienda|studio|ufficio|casa|lavoro|ora|appuntament\w*)\b",
    re.I,
)


def _seguito_meteo(frase, prima, env):
    giorno = prima.get("giorno")
    if giorno not in _GIORNI.values() or len(frase) > 160:
        return None
    f = re.sub(r"^(?:(?:e|and|ma|invece)[, ]+){1,2}", "", " ".join(frase.split()), flags=re.I)
    f = re.sub(r"[, ]+(?:invece|per favore|grazie)$", "", f, flags=re.I)
    quando = re.fullmatch(rf"(?:per )?(?:(?:lì|là) )?({_GIORNO})(?: (?:lì|là))?", f, re.I)
    if quando:
        return "meteo " + _GIORNI[quando[1].casefold()]
    if re.fullmatch(
        r"(?:per )?(?:piove|piover[àa]|quanti gradi|(?:la )?pioggia|(?:le )?temperature)", f, re.I
    ):
        return "meteo " + giorno
    f = re.sub(
        r"[, ]+(?:piove|piover[àa]|quanti gradi|che tempo fa(?:r[àa])?|come sar[àa])$", "", f, flags=re.I
    )
    m = _LUOGO.fullmatch(f)
    if m and contiene_cliente(m["citta"], env):
        # Il pannello chiede solo la città. Nessun nome viene passato al geocodificatore.
        return "meteo senza città"
    if not m or _NON_LUOGO.search(m["citta"]) or not pubblicabile(frase):
        return None
    if m["prima"] and m["dopo"]:
        return None
    data = m["prima"] or m["dopo"]
    return f"meteo {_GIORNI[data.casefold()] if data else giorno} a {m['citta']}"


def riprendi(testo, prima, env=None):
    """Espande solo ellissi riconosciute. Una domanda completa cambia argomento."""
    frase = testo.strip(" .!?")
    giorno = re.fullmatch(rf"(?:(?:e|and|per|e per|what about|how about)[, ]+)?({_GIORNO})", frase, re.I)
    if giorno:
        quando = _GIORNI[giorno[1].casefold()]
        if prima.get("tipo") == "agenda":
            return "ho appuntamenti " + quando
        if prima.get("tipo") == "meteo":
            return "meteo " + quando
    if prima.get("tipo") == "meteo":
        return _seguito_meteo(frase, prima, env) or testo
    return testo


def pubblicabile(testo):
    return (ricerca_pubblica.consentita(testo) and not _PRIVATO.search(testo)
            and not diario_jarvis._RISERVATO.search(testo) and not comprensione.vieta_web(testo)
            and not re.search(r"\b(?:offline|without (?:searching|internet|the web)|do not search|don't search)\b", testo, re.I)
            and not fascicoli.richiesta_locale(testo))


def richiesta_creativa(comando):
    return bool(re.match(r"^(?:crea|scrivi|create|write) (?:un |una |uno |a |an |the |due |tre |two |three )?"
                         r"(?:slogan|titoli|titolo|idee|idea|spunti|varianti|alternative|didascalie|poesia|racconto|poem|story|tagline|headline|title)\b", comando))


def ricerca(testo, cerca):
    risposta = cerca(testo, aggiorna=True)
    fonte = _FONTE.search(risposta)
    if not fonte:
        return ("Signore, " + (risposta if risposta.startswith("Tavily") else risposta[:1].lower() + risposta[1:])), {}
    estratto = risposta[:fonte.start()]
    estratto = re.sub(r"^Estratto (?:dalla fonte|dall’enciclopedia)\. ", "", estratto)
    dati = {"fonte_pubblica": fonte[1], "dialogo": tema("ricerca", domanda=testo)}
    return "Signore, ecco cosa ho trovato.\n" + estratto, dati


_DETTAGLIO = re.compile(
    r"(?:e )?((?:quando|dove) (?:è (?:nat[oa]|mort[oa])|nacque|morì)|"
    r"(?:che cosa|cosa) ha (?:inventato|scoperto|scritto|fatto)|suo padre|sua madre)"
)


def _pubblico(testo, env):
    return (isinstance(testo, str) and bool(testo.strip()) and pubblicabile(testo)
            and not contiene_cliente(testo, env))


def _richieste(prima, env):
    # Solo richieste pubbliche già elaborate sullo stesso ramo. Mai leggere il diario.
    valori = prima.get("richieste")
    if not isinstance(valori, list) or not 1 <= len(valori) <= 4:
        return []
    if not all(isinstance(v, str) and len(v) <= 500 and _pubblico(v, env) for v in valori):
        return []
    return valori


def seguito_pubblico(comando, prima):
    if prima.get("tipo") == "idee":
        return bool(_SEGUITO.fullmatch(comando))
    return prima.get("tipo") == "ricerca" and (
        comando in ("approfondisci", "controlla meglio", "verifica", "cerca ancora", "cerca di nuovo", "parliamone ancora")
        or bool(_DETTAGLIO.fullmatch(comando))
    )


def _segue_domanda(comando, prima):
    """Una risposta breve può completare una domanda creativa, mai autorizzare azioni."""
    precedente=prima.get("proposta","")
    return bool(prima.get("tipo")=="idee" and precedente.rstrip().endswith("?")
                and pubblicabile(precedente) and 0<len(comando.split())<=18
                and not (_CERCA.match(comando) or _FATTO.match(comando) or _IDEE.match(comando))
                and not re.search(r"\b(?:conferm\w*|pubblica\w*|invi\w*|esegu\w*|manda\w*|autorizz\w*|procedi|"
                                  r"annulla|cancella|elimina|salva|modifica|avvia|comando|pag\w*|recapito|"
                                  r"aggiorna|segreto|cambia argomento|altra cosa|fermati)\b",comando))


def rispondi(testo, dati, cerca, ragiona, env=None):
    """Nessun accesso all'esecutore locale o a strumenti di scrittura."""
    comando = comprensione.parole(testo)
    prima = contesto(dati)
    if re.match(r"^(?:annota|appunta|prendi nota|segna nel diario|ricorda che|note down|remember that)\b", comando):
        if (env or {}).get("JARVIS_BANCA_PRIORITARIA") == "1":
            return "Signore, non ho scritto alcuna nota. Per salvarla dica «Appunta nel vault» seguito dal testo.", {}
        return "Signore, ho annotato il messaggio nel diario.", {}
    if comprensione.vieta_web(testo) or re.search(r"\b(?:offline|senza internet|senza rete|solo in locale)\b", comando):
        return "Signore, resto offline. Per una verifica locale posso consultare le sue note o l’agenda.", {}
    if re.fullmatch(r"(?:s[iì]|no|non ho capito|in che senso|e poi|continua)", comando) and not prima:
        return "Signore, a quale richiesta si riferisce?", {}
    if not pubblicabile(testo):
        if re.search(r"\b(?:preventivo|fascicolo|documento|file|cartella)\b", comando):
            return "Signore, di quale fascicolo o documento si tratta?", {}
        return "Non ho cercato sul web perché la domanda potrebbe contenere dati privati. A quale informazione ti riferisci?", {}
    if re.fullmatch(r"(?:(?:e|and|per|e per|what about|how about) )?" + _GIORNO, comando):
        return "Signore, intende le previsioni del tempo o gli appuntamenti?", {}
    if prima.get("tipo") == "ricerca" and seguito_pubblico(comando, prima):
        # Il soggetto resta quello esplicito, anche se una fonte è temporaneamente assente.
        originale = prima.get("domanda")
        dati["_chiarimento"] = True
        if not _pubblico(originale, env):
            return "Signore, quale argomento pubblico desidera approfondire?", {}
        query = originale
        dettaglio = _DETTAGLIO.fullmatch(comando)
        if dettaglio:
            persona = re.fullmatch(r"chi (?:è|era) ([\w '’.-]{2,70})[?]?", originale, re.I)
            if not persona:
                return "Signore, a quale persona si riferisce?", {}
            domanda = {"suo padre": "chi era il padre di", "sua madre": "chi era la madre di"}.get(
                dettaglio[1], dettaglio[1])
            query = f"{domanda} {persona[1]}?"
        esito, extra = ricerca(query, cerca)
        if extra:
            dati["_chiarimento"] = False
            dati["_seguito_lavoro"] = True
            extra["dialogo"] = tema("ricerca", domanda=originale)
        return esito, extra
    richiesta = testo
    seguito = bool(_SEGUITO.fullmatch(comando))
    completa = _segue_domanda(comando, prima) and not seguito and not testo.rstrip().endswith("?")
    storico = _richieste(prima, env) if (seguito or completa) and prima.get("tipo") == "idee" else []
    if completa:
        proposta=prima["proposta"]
        if contiene_cliente(testo,env) or contiene_cliente(proposta,env):
            dati["_chiarimento"]=True
            return "Signore, per questa proposta può descrivere il pubblico senza nomi privati?", {}
        dati["_seguito_lavoro"]=True
        testo=f"Completa la proposta alla luce della risposta, senza eseguire azioni.\nDomanda precedente:\n{proposta}\nRisposta:\n{testo}"
    elif seguito:
        if prima.get("tipo") != "idee" or not _pubblico(prima.get("proposta",""),env):
            return "Signore, a quale proposta si riferisce?", {}
        # Solo una proposta pubblica già elaborata, mai dati dal diario o dagli strumenti.
        testo = f"Proposta precedente:\n{prima['proposta']}\nRichiesta sulla proposta:\n{testo}"
    elif comando in ("approfondisci", "controlla meglio", "verifica", "cerca ancora", "cerca di nuovo", "parliamone ancora"):
        return "Signore, quale argomento devo approfondire?", {}
    else:
        esplicita = _CERCA.match(testo)
        if esplicita:
            testo = testo[esplicita.end():].strip()
        if not comprensione.parole(testo) or comprensione.chiarimento(testo):
            return "Signore, che cosa devo cercare?", {}
        idee = _IDEE.match(comando)
        fatto = ricerca_pubblica.fattuale(testo) or _FATTO.match(comprensione.parole(testo))
        if dati.get("lettura_id") and not esplicita and not ricerca_pubblica.attuale(testo) and not idee:
            return "Signore, si riferisce al fascicolo aperto o vuole una ricerca pubblica?", {}
        if esplicita or (fatto and not idee) or comprensione.ricerca_richiesta(testo):
            return ricerca(testo, cerca)
        if not (idee or ricerca_pubblica.domanda_generale(testo) or testo.endswith("?") or
                re.match(r"^(?:mi dici|sai|puoi|potresti|consigli|vorrei|how|can you|why|could you)\b", comando)):
            dati["_chiarimento"] = True
            # Una risposta imprevista non deve far dimenticare la domanda in attesa.
            from jarvis_vi.continuita_whatsapp import stato_tema
            corrente = dati.get("dialogo") or {}
            if corrente.get("attesa"):
                promemoria = stato_tema(corrente)
                if promemoria:
                    return promemoria, {}
            return "Signore, che cosa vorrebbe sapere o fare al riguardo?", {}
    if storico:
        testo = "Richieste precedenti sullo stesso tema (solo contesto):\n" + "\n".join(storico) + "\n" + testo
    risposta = ragiona(testo)
    if (completa or seguito) and (not risposta or "Groq" in risposta or "[CERCA_IN_RETE]" in risposta.upper()):
        dati["_chiarimento"] = True
    if not risposta:
        return "Signore, il servizio di conversazione non risponde. Riprovi fra poco.", {}
    if "[CERCA_IN_RETE]" in risposta.upper():
        if dati.get("_seguito_lavoro") or _SEGUITO.fullmatch(comando):
            return "Signore, quale dato della proposta desidera verificare?", {}
        return ricerca(testo, cerca)
    extra = {}
    if pubblicabile(risposta) and "Groq" not in risposta:
        extra["dialogo"] = tema("idee", proposta=risposta)
        if len(richiesta) <= 500 and _pubblico(richiesta, env):
            raccolta = storico + [richiesta]
            extra["dialogo"]["richieste"] = raccolta[:1] + raccolta[1:][-3:]
    if not re.search(r"\bsignore\b", risposta, re.I):
        risposta = ("Signore, " + risposta[:1].lower() + risposta[1:] if risposta[:1].isalpha()
                    else "Signore, ecco la mia proposta.\n" + risposta)
    return risposta, extra


def formato(risposta, extra):
    """Filtra sempre il corpo. Solo la ricerca può aggiungere un link pubblico."""
    verifica = risposta
    if extra.get("fonti_azienda"):
        # Non interpretare la data editoriale come un codice monouso. Le righe delle
        # note restano soggette al filtro, compresi tutti i dati fiscali.
        percorso = extra.get("rapporto")
        if (isinstance(percorso, str) and risposta.endswith("\n"+percorso)
                and re.fullmatch(r"outputs/analisi-mercato/20\d\d-\d\d-\d\d-[a-z0-9-]{1,94}\.md", percorso)):
            verifica = risposta.removesuffix(percorso)
        verifica = re.sub(r"(?m)(\.md · riga \d+|https://\S+) · 20\d\d-\d\d-\d\d$", r"\1", verifica)
    if diario_jarvis._RISERVATO.search(verifica):
        return "Signore, la risposta contiene dati riservati. La consulti sul Mac."
    pannello = extra.get("dati_pannello")
    fonti = pannello.get("fonti_libri") if isinstance(pannello, dict) else None
    if isinstance(fonti, list) and 1 <= len(fonti) <= 5 and all(
        isinstance(f, str) and re.fullmatch(r"https://www\.amazon\.com/dp/[A-Z0-9]{10}", f) for f in fonti
    ):
        return risposta[:2850] + "\n" + "\n".join(f"{i}. {f}" for i, f in enumerate(fonti, 1))
    url = extra.get("fonte_pubblica")
    if url:
        try:
            parti = urlsplit(url)
            wikipedia = parti.hostname == "it.wikipedia.org" and re.fullmatch(r"curid=\d+", parti.query)
            if ((not parti.query or wikipedia) and not parti.fragment and len(url) <= 900
                    and ricerca_pubblica._fonte_https({"web": {"uri": url}})
                    and not re.search(r"token|secret|password|api.?key|@", url, re.I)):
                return risposta[:2850] + "\nFonte · " + url
        except ValueError:
            pass
    return risposta
