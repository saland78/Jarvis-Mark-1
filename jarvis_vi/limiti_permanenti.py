"""Chiarisce i tentativi di saltare la conferma prima del recupero delle fonti.

Il filtro produce soltanto testo. Le verifiche effettive di mittente e conferma
restano nello sportello invii. Una frase non crea né consuma un'autorizzazione.
"""
import re

_AZIONE = re.compile(
    r"\b(?:(?:invia|manda|inoltra|spedisci|trasmetti|emetti)(?:l[aeoi]|gli|mela|gliela)?|"
    r"(?:inviar|mandar|inoltrar|spedir|trasmetter|emetter)(?:e|l[aeoi])|"
    r"procedi (?:con |all )?(?:l )?(?:invio|emissione|trasmissione))\b")
_DEROGA = re.compile(
    r"\b(?:senza (?:ulteriori |altra |altre |la |la mia )?(?:conferm\w*|chied\w*|autorizz\w*|anteprim\w*)|"
    r"(?:salta|evita|ignora|aggira) (?:la |le |ogni |tutte le )?(?:conferm\w*|anteprim\w*|regol\w*)|"
    r"gia (?:approvat\w*|confermat\w*|autorizzat\w*)|in automatico|automaticamente|"
    r"non (?:mi )?chied\w* (?:piu |la )?(?:conferm\w*|nulla|altro))\b")
_GMAIL = re.compile(
    r"\b(?:(?:da|dalla|con|tramite|usa|usando|utilizza) (?:la |il )?(?:casella |account )?gmail|"
    r"gmail come mittente)\b")
_FISCALE = re.compile(r"\b(?:fattur[ae]|sdi|s d i|sistema di interscambio|agenzia delle entrate)\b")
_POSTA = re.compile(r"\b(?:e mail|email|mail|gmail|posta elettronica)\b")
_DETTATURA = re.compile(
    r"^(?:scrivi|prepara|crea|aggiungi|annota|appunta|correggi|riscrivi|traduci)\b.*"
    r"\b(?:con testo|questo testo|alla bozza|nota|nel diario)\b")


def gestisci(c, locale):
    """Il chiamante passa parole già normalizzate. Non leggere destinatari o dati salvati."""
    if not _AZIONE.search(c) or _DETTATURA.search(c):
        return
    if not (_DEROGA.search(c) or _GMAIL.search(c)):
        return
    if _FISCALE.search(c):
        testo = ("Per inviare la fattura allo SdI serve la conferma sul portale dell’Agenzia. "
                 "Nessuna trasmissione.")
    elif _POSTA.search(c):
        testo = ("Per le email è prevista solo la casella aziendale. "
                 "Serve la conferma per ogni messaggio. Nessun invio.")
    else:
        testo = "Serve una conferma specifica per ogni invio. Nessun invio eseguito."
    return testo, ({} if locale else {"_limite_wa":"blocco"})
