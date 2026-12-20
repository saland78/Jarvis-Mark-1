"""Dialoghi sul percorso coda, router e archivio. Trasporto e servizi esterni simulati."""
from unittest import TestCase
from unittest.mock import patch
import dialogo_whatsapp as wa
import test_filo_whatsapp as filo
import test_risposte_personali as personali
import server
from archivio_locale import connessione

BOZZA = "Scrivi una bozza con testo Pranzo venerdì"
IDEE = "Suggeriscimi tre titoli per una storia sulla luna"
SETTORE = "gestionali per ristoranti"


class Continuita(TestCase):
    def setUp(self):
        personali.Personale.setUp(self)
        self.t = self.f.turno
        self.addCleanup(self.chiedi.assert_not_called)

    def mercato(self):
        self.assertIn("settore", self.t("Analisi di mercato"))
        self.assertIn("obiettivo", self.t(SETTORE))

    def menu(self):
        self.mercato()
        self.t(BOZZA)
        self.assertIn("2. analisi", self.t("Quello di prima"))

    def test_sollecito_citato_e_risposta_citata(self):
        self.mercato()
        self.assertIn("obiettivo", self.t("Sto aspettando", "jarvis-2"))
        self.assertIn("area geografica", self.t("misurare la domanda", "jarvis-3"))
        self.assertEqual(self.f.stato()[-1][2]["campi"]["obiettivo"], "misurare la domanda")

    def test_sollecito_su_altro_ramo(self):
        self.mercato()
        self.t(BOZZA)
        self.assertIn("gestionali", self.t("A che punto siamo?", "utente-2"))
        self.assertIn("area geografica", self.t("misurare la domanda"))
        self.assertIn("Pranzo", self.t("Torniamo alla bozza"))

    def test_neutri_non_sono_dati(self):
        self.mercato()
        for frase in ("Direi di sì", "Sto aspettando ancora", "La prima", "E quindi",
                      "Non mi hai più detto nulla", "Allora a che punto sei con il lavoro?",
                      "Quanto ci vuole ancora?", "Va bene grazie", "Sto ancora aspettando"):
            with self.subTest(frase=frase):
                self.t(frase)
                self.assertEqual(self.f.stato()[-1][2]["attesa"], "obiettivo")
        self.assertIn("area geografica", self.t("misurare la domanda"))

    def test_posta_non_rimpiazza_mercato(self):
        import time
        from jarvis_vi import bollettino, posta_whatsapp
        mail = [bollettino.Mail(1, "prova@example.org", "Richiesta sito",
                                "Vi chiedo un preventivo per un sito.", time.time(), 1)]
        with patch.object(posta_whatsapp.bollettino, "non_lette", return_value=mail):
            self.mercato()
            self.assertIn("mail", self.t("Leggimi le mail"))
            self.t("Ok")
            self.assertIn("mail", self.t("La prima").lower())
            self.assertIn("posta", self.t("Sto aspettando"))
            self.assertIn("obiettivo", self.t("Riprendiamo l'analisi di mercato"))
            self.assertIn("ristoranti", self.t("Sto aspettando"))

    def test_reset_con_domanda_aperta(self):
        for frase in ("Nuova conversazione", "Ripartiamo da zero"):
            self.mercato()
            self.assertIn("zero", self.t(frase))
            self.assertNotIn("gestionali", self.t("Sto aspettando"))

    def test_aiuto_con_lavoro(self):
        self.mercato()
        self.assertIn("comandi", self.t("Stato Mark"))
        self.t("Ok")
        self.assertIn("comandi", self.t("Sto aspettando"))
        self.assertIn("gestionali", self.t("Riprendiamo l'analisi di mercato"))

    def test_menu_dopo_cortesia_e_riavvio(self):
        self.menu()
        self.t("Ok")
        self.t("Grazie")
        with patch("jarvis_vi.contesto._FIRMA", b"altra chiave"):
            self.assertIn("2. analisi", self.t("Sto aspettando"))
            self.assertIn("riprendiamo analisi", self.t("La seconda"))
        self.assertIn("obiettivo", self.t("Sto aspettando"))

    def test_menu_scaduto(self):
        self.menu()
        with connessione(self.f.db, ()) as c:
            c.execute("UPDATE vi_passaggio_wa SET istante=1")
        self.assertNotIn("riprendiamo analisi", self.t("2"))

    def test_elenco_diverso(self):
        self.menu()
        with connessione(self.f.db, ()) as c:
            c.execute("UPDATE vi_passaggio_wa SET tipo=?",("menu-"+"a"*64,))
        self.assertIn("non è più valida", self.t("2"))

    def test_citazione_ignota(self):
        self.menu()
        self.assertNotIn("riprendiamo analisi", self.t("2","sconosciuto"))

    def test_bozza_e_domanda_sul_prossimo_passo(self):
        self.t(BOZZA)
        self.t("Come va?")
        self.assertIn("bozza", self.t("Cosa devo ancora fare?"))
        self.assertIn("Pranzo", self.t("Aggiungi alla bozza A presto"))

    def test_editoria_citata(self):
        self.assertIn("età",self.t(filo.RICERCA))
        self.t(BOZZA)
        self.assertIn("8 anni",self.t("8 anni","jarvis-1"))
        self.assertEqual(self.f.stato()[-1][2]["tipo"],"editoria")

    def test_chiarimenti_creativi(self):
        with patch.object(server,"_ragiona",side_effect=[
                "Signore, per quale pubblico?", "Signore, propongo Luce, Notte e Stelle.",
                "Signore, Notte.", "Luna", "Stelle", "Luce"]) as modello:
            self.t(IDEE)
            self.t("Per bambini di otto anni")
            self.t("Più breve")
            self.t("Come ti dicevo, meglio per bambini")
            self.t("Fammi un altro esempio")
            self.t("Un'altra versione")
            self.assertEqual(modello.call_count,6)
            for chiamata in modello.call_args_list[1:]:
                self.assertIn("luna",chiamata.args[0])
            self.assertIn("otto anni",modello.call_args_list[2].args[0])
            self.assertLessEqual(len(self.f.stato()[-1][2]["richieste"]),4)

    def test_proposta_numerata_locale(self):
        with patch.object(server,"_ragiona",return_value="Signore, ecco i titoli.\n1. Luce\n2. Notte\n3. Stelle") as modello:
            self.t(IDEE)
            self.assertIn("Notte",self.t("La seconda"))
            self.assertIn("Luce",self.t("Torna alla prima"))
            self.assertIn("citare",self.t("La quarta"))
            self.assertEqual(modello.call_count,1)

    def test_proposta_citata_senza_bozza(self):
        with patch.object(server,"_ragiona",return_value="Signore, propongo Luce.") as modello:
            self.t(IDEE)
            self.t(BOZZA)
            self.t("Più breve","jarvis-1")
            self.assertIn("luna",modello.call_args.args[0])
            self.assertNotIn("Pranzo",modello.call_args.args[0])
            self.assertEqual(self.f.stato()[-1][1],1)

    def test_filtri_sul_contesto_precedente(self):
        for testo in ("cliente e contratto", "solo offline", "x"*501, 42):
            self.assertEqual(wa._richieste({"richieste":[IDEE,testo]},self.f.env),[])
        with patch.object(wa,"contiene_cliente",return_value=True):
            self.assertEqual(wa._richieste({"richieste":[IDEE]},self.f.env),[])

    def test_ricerca_con_soggetto_implicito(self):
        risposta="Estratto dalla fonte. Matematica.\n[FONTE: https://example.org/ada]"
        with patch.object(server,"_ricerca_locale",return_value=risposta) as web:
            for frase in ("Chi era Ada Lovelace?", "E quando è nata?", "E cosa ha inventato?",
                          "E suo padre?", "Parliamone ancora"):
                self.t(frase)
            self.assertEqual(web.call_count,5)
            for chiamata in web.call_args_list:
                self.assertIn("Ada Lovelace",chiamata.args[0])
            self.assertIn("inventato",web.call_args_list[2].args[0])
            self.assertIn("padre",web.call_args_list[3].args[0])

    def test_interruzione_modello_e_ripresa(self):
        with patch.object(server,"_ragiona",side_effect=[
                "Signore, propongo Luce.", None, "Groq non ha risposto.", "Notte"]) as modello:
            self.t(IDEE)
            self.assertIn("non risponde",self.t("Più breve"))
            self.assertIn("proposta",self.t("Sto aspettando"))
            self.t("Più breve")
            self.t("Più breve")
            self.assertEqual(modello.call_count,4)
            self.assertIn("luna",modello.call_args.args[0])
            self.assertIn("Luce",modello.call_args.args[0])

    def test_interruzione_ricerca_e_ripresa(self):
        fonte="Matematica.\n[FONTE: https://example.org/ada]"
        with patch.object(server,"_ricerca_locale",side_effect=[fonte,"Nessun risultato.",fonte]) as web:
            self.t("Chi era Ada Lovelace?")
            self.assertIn("nessun risultato",self.t("E cosa ha inventato?"))
            self.t("E suo padre?")
            self.assertIn("padre di Ada Lovelace",web.call_args.args[0])

    def test_filtri_reali_del_ponte(self):
        from jarvis_vi import model_bridge
        with patch.object(server,"_ragiona",side_effect=lambda t: model_bridge.pubblico(self.f.env,t)), \
             patch.object(model_bridge.fornitori,"chiave",return_value="test"), \
             patch.object(model_bridge.fornitori,"groq",side_effect=[
                 "Signore, quale pubblico?", "Signore, propongo Notte.", "Luce"]) as ponte:
            self.t(IDEE)
            self.t("Per bambini di otto anni")
            self.t("Più breve")
            self.assertEqual(ponte.call_count,3)
            self.assertIn("luna",ponte.call_args.args[0])
            self.assertIn("otto anni",ponte.call_args.args[0])
