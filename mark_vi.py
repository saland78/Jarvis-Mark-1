"""Estensioni del profilo personale. Il router non dispone di strumenti di invio."""

import re

import crm
import diagnostica
import lingua_jarvis
import memoria_progetti
import vi_commercio
import vi_correzioni
import vi_formazione
import vi_memoria
import vi_revisione
import vi_ripresa
from comprensione import parole


def gestisci(env, db, testo, dati, reale):
    frase = lingua_jarvis.senza_saluto(testo)
    c = parole(frase)
    remoto = dati.get("canale") == "whatsapp"
    progetto = None
    spazio_mac = None

    def ambito():
        nonlocal progetto, spazio_mac
        if progetto is None:
            r = memoria_progetti.MemoriaProgetti(db).attivo()
            progetto = r["nome"] if r is not None else ""
            # Identica separazione di vi_dialoghi.apri. Non usare dati forniti dal navigatore.
            if not remoto:
                spazio_mac = vi_ripresa.impronta("mac", "", r["id"] if r else None)
        return progetto

    def correzioni():
        if (
            str(dati.get("direzione_id")).startswith("vi-")
            or vi_correzioni._INIZIO.match(frase)
            or re.search(r"\b(?:correzion[ei]|regole apprese)\b", c)
            or c.startswith(("no ", "non "))
        ):
            return vi_correzioni.gestisci(db, ambito(), frase, dati)

    def memoria():
        if "memoria" in c or vi_memoria._STATO.match(c):
            nome = ambito()
            esito = vi_memoria.cerca(env, db, nome, frase, reale, remoto, spazio_mac=spazio_mac)
            # Come un elenco di bozze, questa consultazione lascia attivo il lavoro precedente.
            if esito is not None and "memoria" in c.split():
                dati["_consulta"] = True
            return esito

    def stato():
        if c in ("stato mark", "cosa fa mark", "mark vi", "mark 6", "stato mark vi", "stato mark sei", "stato mark 6", "cosa fa mark vi"):
            if remoto:
                from jarvis_vi.continuita_whatsapp import COMANDI
                return "Signore, ecco alcuni comandi. " + COMANDI, {"_aiuto_mark": True}
            return vi_correzioni.mostra(
                "Jarvis · Mark",
                "I sei livelli del cervello sono integrati. Le mostro i comandi sul Mac.",
                "Personalità e ascolto\nVorrei solo parlare\n"
                "Comprensione e contesto\nQuello di prima\nRiprendiamo l’analisi di mercato\n"
                "Ragionamento\nVorrei aumentare il mio fatturato\nDevo scegliere tra due progetti\n"
                "Ho 30 minuti, come mi organizzo?\n"
                "Operatività\nNon salvare\n"
                "Apprendimento\nRicorda che preferisco risposte per punti\n"
                "Mostrami le mie preferenze di risposta\nRevoca la preferenza di risposta\n\n"
                "Correzioni personali\nCorrezione, quando dico vetrina intendo sito aziendale\n"
                "Mostrami le correzioni\n\nAnalisi commerciale\nAnalisi commerciale\n"
                "Quali opportunità sono aperte?\n\nMemoria locale\nA che punto siamo con Neta?\n"
                "Cerca nella memoria semantica tempi di consegna\n"
                "Di cosa parlavamo?\nCronologia delle bozze\nRiprendi l’ultima bozza\n\nProcedure con collaudo\n"
                "Impara a controllare una sitemap\nVerifica il file catalogo.csv nei Documenti\n\n"
                "Revisione giornaliera\nMostrami la revisione di ieri\n\nNessun invio automatico ai clienti.",
            )

    for nome, esegui in (
        ("Correzioni personali", correzioni),
        ("Mark", stato),
        ("Revisione giornaliera", lambda: vi_revisione.gestisci(c, env, db, reale, remoto)),
        ("Analisi commerciale", lambda: vi_commercio.gestisci(c, env, reale, remoto)),
        ("Procedure verificate", lambda: vi_formazione.gestisci(env, db, frase, remoto)),
        ("Memoria locale", memoria),
    ):
        try:
            r = esegui()
        except crm.ERRORI:
            diagnostica.segna(intento=nome, strumento=nome, esito_strumento="errore", fallback="")
            return "Signore, fonte o archivio non disponibile. Non posso verificare il risultato.", {}
        if r is not None:
            diagnostica.segna(intento=nome, strumento=nome, fallback="")
            return r
