"""Smistamento prima delle consultazioni aziendali. Nessun accesso al vault."""
import re
import comprensione
import diagnostica
import diario_jarvis
import fonti_vault
import lingua_jarvis
import ricerca_pubblica
from . import turni

# Le procedure hanno precedenza sulle domande generali, anche durante una ripresa.
_OPERAZIONI = re.compile(
    r"\b(?:bozz\w*|propost\w*|ordini|incaric\w*|operativ\w*|lavor[oi]|servizi|sito web|"
    r"promemoria|commess\w*|strumenti|pannello|modul[oi]|crm|briefing|jarvis|mark|"
    r"configur\w*|programm\w* di oggi|preferenze|regol[ae]|previsioni|tempo fa\w*|meteo|"
    r"ombrello|piov\w*|nevic\w*|gradi a|temperatura a|scadenze|fornitor\w*|social|"
    r"capacit[aà]|orari|quanto manca|punto siamo|ricordi|ricordi di|rimasti|"
    r"titoli|idee|slogan|notific\w*|fattur\w*|contatt\w*|document\w*|domini[oa]|"
    r"differenz[ae] (?:tra|fra)|confront\w*|seo|strategi\w*|pubblicit\w*|"
    r"messaggi\w*|trattativ\w*|azienda\w*|analisi di mercato|competitor|preventiv\w*|"
    r"appuntamenti|impegni|abbiamo|abbia\w* deciso|parlat\w*|ti ho|ti avevo|tu[oaie]|"
    r"salva|invia|manda|esegui|cancella|apri|chiudi|spegni|senza internet|non cercare)\b", re.I)
_FATTO = re.compile(
    r"^(?:(?:allora|invece|scusa|ok|per favore|mi dici|dimmi|sai|puoi dirmi|cerca(?: sul web| online)?)\s+)*"
    r"(?:qual[ei]? |quant[oaie] |quand[o'] |dove |chi (?:era|fu|ha|sono stati|è stato|è stata) |"
    r"che cos[’' ]|che (?:anno|significa|distanza|differenza|lingua|altezza|dimension\w*|tipo di) |"
    r"cos[’']è |cosa (?:significa|sono|è|vuol dire|si intende)|a cosa serve |come (?:funziona|si forma|si chiama|nasce|mai|si dice) |"
    r"perch[eé] |spiegami |parlami di |in (?:che|quale) |da chi |a (?:quale|che) |"
    r"descrivi |definisci |chi è (?:il|la|lo|l[’'])\b)", re.I)
_SEGUITO = re.compile(r"^(?:(?:e|ma|invece) |(?:torniamo|torna|ritorna|riprendiamo) |"
                      r"(?:lui|lei|quello|quella|del primo|del secondo)\b)", re.I)
_MISURA = re.compile(r"(?<![\w.,])\d{1,3}(?:[. ]?\d{3}){1,3}(?=\s*(?:km|chilometri|metri|kg|milioni|abitanti|anni luce|miglia)\b)",re.I)


_nomi = None


def indicizza(env):
    # All'avvio, solo i nomi delle directory clienti/prospect. Nessuna nota.
    global _nomi
    try:
        _nomi = tuple(fonti_vault.clienti(fonti_vault.radice(env)))
    except (OSError,ValueError,TypeError):
        _nomi = None


def _pubblica(q, biografia=False):
    if (not ricerca_pubblica.consentita(q) or comprensione.vieta_web(q)
            or diario_jarvis._RISERVATO.search(q) or _OPERAZIONI.search(q)
            or fonti_vault.PERICOLO.search(q) or re.search(r"[<>@=]|\w\.\w",q)):
        return False
    s = fonti_vault.norm(q)
    if _nomi is None or any(fonti_vault.corrisponde(s,p) for p in _nomi):
        return False
    if biografia:
        s = re.sub(r"\b(?:nat[oa]|nascita)\b", "", s)
    return not fonti_vault.privato(s)


def _gruppi(m):
    # Separatore tipografico delle migliaia per grandezze fisiche pubbliche.
    cifre = re.sub(r"[. ]", "", m[0])
    return re.sub(r"(?<=\d)(?=(?:\d{3})+$)", " ", cifre)


def gestisci(db, spazio, testo, dati, env):
    if not spazio or any(dati.get(k) for k in (
            "anteprima","promozione_id","proposta_progetto_id","_solo_bozza","_solo_anteprima",
            "_solo_promemoria","_citazione_assente","_in_risposta_a")):
        return
    q = " ".join(lingua_jarvis.senza_saluto(testo).split())
    c = comprensione.parole(q)
    if not q or c in turni.AZZERA or c in turni.AIUTO or turni.regola(c,dati.get("direzione_id")):
        return
    from . import memoria_editoriale
    esito = memoria_editoriale.gestisci(db,spazio,q,dati,env)
    if esito is not None:
        dati["_risposta_tematica"] = True
        diagnostica.segna(intento="scrittura", strumento="Memoria editoriale", fallback="")
        return esito
    if not _pubblica(q,True) or not (_FATTO.match(q) or _SEGUITO.match(q)):
        return
    from . import legami_pubblici
    legame = legami_pubblici.risolvi(db,spazio,q)
    if not legame and not _FATTO.match(q):
        return
    domanda, entita, classe = legame or (q,"","generale")
    if classe == "chiarimento":
        dati["_consulta"] = True
        return entita, {}
    if not _pubblica(domanda, bool(entita and classe != "generale")):
        return
    dati["_risposta_tematica"] = True
    from . import fatti_web
    diagnostica.segna(intento="conoscenza generale", strumento="Lettura web", fallback="")
    try:
        esito = fatti_web.rispondi(domanda,env)
    except (OSError,ValueError,TypeError,KeyError,IndexError,TimeoutError):
        esito = None
    if esito and esito[0] and not esito[1]:
        dati["_consulta"] = True
        return esito[0], {}
    if not esito or not esito[0] or not esito[1]:
        dati["_consulta"] = True
        return "Non ho trovato una risposta verificabile nelle pagine che ho consultato.", {}
    risposta, fonti = esito
    risposta = _MISURA.sub(_gruppi, risposta).strip()
    if diario_jarvis._RISERVATO.search(risposta):
        dati["_consulta"] = True
        return "Non ho potuto isolare una risposta sicura dalla pagina.", {}
    dati["_tema_lavoro"] = dict(tipo="conoscenza", domanda=domanda, entita=entita, classe=classe)
    # Il pannello offre riscontri separati dalla voce e dal messaggio.
    extra = {"voce":risposta}
    if dati.get("canale") != "whatsapp":
        extra.update(pannello="ricerca", dati_pannello=dict(titolo="Risposta",testo=risposta,fonti=fonti[:3]))
    return risposta, extra
