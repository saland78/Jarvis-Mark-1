"""Contratti dei moduli locali. Il primo esito conclude il turno."""
from copy import deepcopy
from dataclasses import dataclass

import azienda
import azioni_vault
import dialogo_vi
import fonti_vault as fonti
import lingua_jarvis
import vi_dialoghi
from . import limiti_cliente, confronto_fonti, registro_emotivo
from . import turni, continuita_whatsapp, assist, deals, missions, operativita, direzione_operativa

# Un modulo può vedere i vincoli ma non riscriverli. Il contesto è per turno,
# mai globale. Non è un isolamento di processo per codice di terze parti.
VINCOLI = frozenset(assist.BLOCCHI) | {"_solo_promemoria", "canale", "dettato"}
LETTURA = frozenset({"_consulta", "_chiarimento", "_selezione"})
LAVORO = LETTURA | {"_tema_lavoro", "_seguito_lavoro"}
TESTI = LAVORO | {"_bozza", "_revisione", "_serie", "_risposta_testuale", "_cambio_cliente"}


@dataclass(frozen=True)
class Contratto:
    ingresso: frozenset
    uscita: frozenset

    def prova(self, turno, esegui):
        locale = {k: deepcopy(turno[k]) for k in VINCOLI | self.ingresso
                  if k in turno and k != "_avviso_mercato"}
        if "_avviso_mercato" in self.ingresso and "_avviso_mercato" in turno:
            locale["_avviso_mercato"] = turno["_avviso_mercato"]
        risposta = esegui(locale)
        if risposta is not None:
            turno.update({k: locale[k] for k in self.uscita if k in locale})
        return risposta


CONVERSAZIONE = Contratto(frozenset({"dialogo"}), LETTURA)
DIREZIONE = Contratto(frozenset({'locale'}), LETTURA)
CERVELLO = Contratto(frozenset({"dialogo","locale","lettura_id"}), LAVORO | {"_parentesi_personale"})
STATO = Contratto(frozenset(), LETTURA)
BUDGET = Contratto(frozenset(), LETTURA | {"_budget_locale"})
RIFERIMENTI = Contratto(frozenset({"dialogo", "_filo", "lettura_id"}), TESTI)
DIALOGO = Contratto(frozenset({"dialogo", "_filo"}), TESTI | {"_parentesi_personale"})
MERCATO = Contratto(frozenset({"dialogo", "_avviso_mercato"}), LAVORO)
VAULT = Contratto(frozenset({"locale", "_ingresso_verificato", "_profilo_wa", "_filo"}), LETTURA)
PREVENTIVI = Contratto(frozenset({"dialogo", "_filo"}), TESTI)
AZIENDA = Contratto(frozenset({"_filo", "_avviso_mercato", "dialogo"}), TESTI)
MEMORIA = Contratto(frozenset({"_filo", "dialogo", "_profilo_wa", "_documenti"}), TESTI)


def gestisci(env, db, spazio, testo, normalizzato, turno, cerca, annuncia):
    c = fonti.norm(lingua_jarvis.senza_saluto(testo))
    q = normalizzato if "sigla tecnica" in turno.get("correzioni_voce", ()) else testo
    regola = turni.regola(c, turno.get("direzione_id"), turno.get("proposta_progetto_id"))
    # Prima dei moduli che raccolgono dati, senza passare testi di archivio o consensi.
    if not regola and not any(turno.get(k) for k in ("anteprima","promozione_id","proposta_progetto_id",
                                     "_solo_promemoria","_solo_bozza","_solo_anteprima","_citazione_assente")):
        if c in turni.AZZERA:
            return MEMORIA.prova(turno, lambda d: vi_dialoghi.gestisci(db, spazio, testo, d))
        from . import ricerca_clienti
        ripresa = MEMORIA.prova(turno, lambda d: ricerca_clienti.ripresa(db, spazio, c, d))
        if ripresa:
            return ripresa
        if not turno.get("_in_risposta_a") and not turno.get("_consulta"):
            from . import consultazione_pubblica
            pubblico = consultazione_pubblica.gestisci(testo, env, cerca)
            if pubblico is not None:
                return pubblico
        if c in turni.AIUTO:
            return None
        from . import correzioni_bozza, riferimenti_clienti, ripresa_lavoro
        if not str(turno.get("direzione_id") or "").startswith(("posta-", "vi-", "scelta-")):
            limite = BUDGET.prova(turno, lambda d: limiti_cliente.gestisci(db, spazio, testo, c, d))
            if limite:
                return limite
            for gestore in (
                lambda d: confronto_fonti.gestisci(env, c, d)
                    if turno.get("locale") is True and turno.get("canale") != "whatsapp" else None,
                lambda d: riferimenti_clienti.gestisci(db, spazio, c, d),
                lambda d: correzioni_bozza.gestisci(db, spazio, testo, c, d),
                lambda d: ripresa_lavoro.gestisci(db, spazio, d, c),
            ):
                esito = RIFERIMENTI.prova(turno, gestore)
                if esito is not None:
                    return esito
        ident = (turno.get("_filo") or {}).get("id") if isinstance(turno.get("_filo"),dict) else None
        esito = CONVERSAZIONE.prova(turno, lambda d: continuita_whatsapp.gestisci(db, spazio, c, d, ident))
        if esito:
            return esito
    preferenze = (CERVELLO, lambda d: operativita.valuta(env, db, spazio, testo, c, d,
                                                        solo_preferenze=regola))
    # Non passare una regola ai moduli che attendono un cliente, un settore o un importo.
    # I gestori originali mantengono le proprie conferme e invalidano i token usati.
    percorsi = (preferenze,) if regola else (
        (DIREZIONE, lambda d: direzione_operativa.gestisci(env, db, spazio, testo, c, d)),
        (CERVELLO, lambda d: registro_emotivo.gestisci(env, db, spazio, c, d)),
        preferenze,
        (STATO, lambda d: assist.riepilogo(db, spazio, c, d)),
        (DIALOGO, lambda d: dialogo_vi.gestisci(db, spazio, testo, d)),
        (MERCATO, lambda d: missions.continua(env, testo, c, d, cerca, annuncia)),
        (VAULT, lambda d: azioni_vault.gestisci(env, db, testo, d)),
        (PREVENTIVI, lambda d: deals.preventivo(env, q, d)),
        (AZIENDA, lambda d: azienda.rispondi(env, testo, d, cerca, annuncia)),
        (MEMORIA, lambda d: vi_dialoghi.gestisci(db, spazio, testo, d)),
    )
    for contratto, esegui in percorsi:
        risposta = contratto.prova(turno, esegui)
        if risposta is not None:
            # Una risposta del nuovo livello sostituisce le proposte del turno
            # precedente. L'invalidazione deve valere anche fuori dal browser.
            token = turno.get("direzione_id")
            if contratto in (CERVELLO, DIREZIONE) and isinstance(token, str) and token:
                import vi_correzioni
                import direzione
                from . import apprendimento, posta_esecutiva
                apprendimento.scarta(token)
                posta_esecutiva.scarta(token)
                vi_correzioni.scarta(token)
                direzione.scarta(token)
            return risposta
    if regola:
        turno["_consulta"] = True
