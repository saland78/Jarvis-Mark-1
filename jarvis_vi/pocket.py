"""Ingresso WhatsApp. Il solo punto d'uscita è il gestore condiviso."""
import re
import comprensione, lingua_jarvis, azioni_vault, vi_dialoghi, lavoro_spontaneo
import promemoria_chat, dialogo_whatsapp, direzione, diario_jarvis
from .security import remoto as ingresso_remoto

def ricevi(testo, dati, *, env, personale, attivo, risposta_pannello):
    # Il canale remoto può consultare e annotare, senza approvare operazioni sul Mac.
    if not personale:
        return "Signore, il servizio personale non è attivo.", {}
    comando = comprensione.parole(lingua_jarvis.senza_saluto(testo))
    if (env.get("JARVIS_BANCA_PRIORITARIA")=="1" and azioni_vault.analizza(testo)
            and dati.get("_ingresso_verificato") is True and dati.get("_profilo_wa")):
        return risposta_pannello(testo, ingresso_remoto(dati), salva_consultazione=False)
    regola = dati.get("direzione_id") and comando in ("confermo","salva la regola") and "?" not in testo
    solo_bozza = vi_dialoghi.modifica_esplicita(
        lingua_jarvis.senza_saluto(testo), dettato=dati.get("dettato") is True
    )
    anteprima = attivo and lavoro_spontaneo.solo_anteprima(comando)
    if (attivo and promemoria_chat.dedicato(dati.get("_memo_wa"), comando)
            and not vi_dialoghi.riservato(testo)):
        return risposta_pannello(testo, dict(dati, canale="whatsapp", locale=False, _solo_promemoria=True),
                                 salva_consultazione=False)
    if ((not regola and not solo_bozza and re.match(r"^(?:apri (?:l app|calcolatrice)|modific\w*|avvia|arresta|invia|cancella|elimina|spegni|esegui|"
                 r"conferma|confermo|salva|sposta|aggiorna|sostituisci|aggiungi|disattiva|"
                 r"delete|modify|update|append|send|run|execute|shutdown|install)\b", comando))
            or re.search(r"\bpromozione\b", comando)
            or (re.match(r"^(?:crea|scrivi|create|write)\b", comando)
                and not anteprima and not solo_bozza and not dialogo_whatsapp.richiesta_creativa(comando) and not direzione._RICHIESTA_MAIL.match(comando))
            or diario_jarvis._RISERVATO.search(testo)):
        extra = {}
        if attivo and dati.get("_ingresso_verificato") is True and dati.get("_profilo_wa"):
            db = env.get("JARVIS_MARK_III_CRONOLOGIA")
            if db:
                spazio = vi_dialoghi.apri(db, {"canale":"whatsapp", "_profilo_wa":dati["_profilo_wa"]})
                extra["_evento_wa"] = dict(spazio=spazio, _solo_passaggio=True, _passaggio="blocco")
        return "Signore, per questa operazione usi la scrivania sul Mac.", extra
    if (attivo and dati.get("_ingresso_verificato") is True
            and dati.get("canale") == "whatsapp" and dati.get("locale") is False
            and re.fullmatch(r"[a-f0-9]{64}", dati.get("_profilo_wa") or "")
            and env.get("JARVIS_MARK_III_CRONOLOGIA")):
        from . import posta_whatsapp,voce_posta_wa
        richiesta,con_voce=voce_posta_wa.richiesta(comando,dati.get("dettato") is True)
        posta = posta_whatsapp.gestisci(env["JARVIS_MARK_III_CRONOLOGIA"], dati["_profilo_wa"],
                                         richiesta, dati.get("_in_risposta_a"))
        if posta is not None:
            frase,extra=posta
            if con_voce:
                audio=voce_posta_wa.parlato(frase,extra.get("_stato_posta_wa"))
                if audio:
                    extra["_audio_posta"]=audio
                else:
                    frase="Per riservatezza o leggibilità, lascio questa risposta scritta.\n"+frase
            return frase,extra
    remoto = dict(canale="whatsapp", locale=False, _avviso_mercato=dati.get("_avviso_mercato"), _memo_wa=dati.get("_memo_wa"), _solo_anteprima=anteprima, dettato=dati.get("dettato") is True,
                  lettura_id=dati.get("lettura_id"), dialogo=dialogo_whatsapp.contesto(dati),
                  _fascia_audio=dati.get("_fascia_audio"), _in_risposta_a=dati.get("_in_risposta_a"), _profilo_wa=dati.get("_profilo_wa", ""), _solo_bozza=solo_bozza, _legacy=dati.get("_legacy", {}),
                  direzione_id=dati.get("direzione_id"))
    return risposta_pannello(testo, remoto, salva_consultazione=False)
