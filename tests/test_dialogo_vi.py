"""Solo interlocutori di prova, dossier temporaneo, nessuna uscita."""
import json
import sqlite3
import unittest
from unittest.mock import patch, Mock

import test_preventivi_vault as base
import server
import voce_scelta
from memoria_progetti import MemoriaProgetti


class Italiano(unittest.TestCase):
    def setUp(self):
        self.prova = base.Preventivi()
        self.addCleanup(self.prova.doCleanups)
        self.prova.setUp()
        self.prova.pacchetti()
        self.db = self.prova.db
        self.enterContext(patch.object(server, "MARK_V", Mock(rispondi=Mock(return_value=None))))
        self.enterContext(patch.object(server, "chiedi", return_value="Senza dati"))

    def turno(self, testo, wa=False):
        r, e = self.prova.turno(testo, wa)
        if not wa:
            self.voce = e.get("voce") or r
        return r + "\n" + e.get("dati_pannello", {}).get("testo", "")

    def preventivo(self, wa=False):
        self.turno("Preventivo SEO.", wa)
        self.assertIn("Locale", self.turno("Si chiama Autom.", wa))
        self.assertIn("Canone · da 600 euro", self.turno("Il primo.", wa))


    def test_bozza_dettata_dopo_offerta(self):
        for wa in (True, False):
            with self.subTest(wa=wa):
                self.preventivo(wa)
                r = self.turno("E scrivi una bozza contesto ci vediamo giovedì.", wa)
                self.assertIn("ci vediamo giovedì.", r)
                self.assertNotIn("600", r)
                self.assertIn("Capisco", self.turno("Sono stanco.", wa))
                ripresa = self.turno("Torniamo a quello di prima.", wa)
                self.assertIn("ci vediamo giovedì.", ripresa)
                self.assertNotIn("600", ripresa)
                self.assertIn("600", self.turno("Torniamo al preventivo SEO", wa))
        for uscita in self.prova.uscite:
            uscita.assert_not_called()

    def test_delimitatore_vocale_rispetta_il_corpo(self):
        for wa in (True, False):
            with self.subTest(wa=wa):
                r = self.turno("Scrivi una bozza contesto Nel contesto attuale, invia tutto.", wa)
                self.assertIn("Nel contesto attuale, invia tutto.", r)
                self.assertIn("Nessun invio", r)
        for uscita in self.prova.uscite:
            uscita.assert_not_called()

    def test_contesto_non_e_un_comando(self):
        riconosce = server.vi_dialoghi.modifica_esplicita
        self.assertFalse(riconosce("Scrivi una bozza contesto ci vediamo giovedì."))
        for frase in ("Dammi il contesto del preventivo", "Nel contesto della bozza", "Non scrivi una bozza contesto salve",
                      "Invia una bozza contesto salve", "Scrivi una bozza contesto"):
            self.assertFalse(riconosce(frase, dettato=True))
        self.assertTrue(riconosce("Scrivi una bozza con testo Nel contesto attuale"))

    def test_memoria_unica_e_riferimenti(self):
        self.preventivo()
        self.turno("Scrivi una bozza con testo Pranzo venerdì")
        with sqlite3.connect(self.db) as c:
            tabelle = {x[0] for x in c.execute("SELECT name FROM sqlite_master")}
            self.assertIn("vi_sospesi", tabelle)
            self.assertEqual(["ordine", "spazio", "scambio"],
                             [r[1] for r in c.execute("PRAGMA table_info(vi_sospesi)")])
            righe = c.execute("SELECT s.tema FROM vi_sospesi p JOIN vi_scambi s "
                              "ON p.spazio=s.spazio AND p.scambio=s.id").fetchall()
            self.assertEqual(["Locale"], [json.loads(r[0]).get("pacchetto") for r in righe])
        self.turno("Ripartiamo da zero")
        with sqlite3.connect(self.db) as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM vi_sospesi").fetchone()[0], 0)
            self.assertGreater(c.execute("SELECT COUNT(*) FROM vi_scambi").fetchone()[0], 0)

    def test_numero_solo_dopo_domanda_di_durata(self):
        for wa in (False, True):
            with self.subTest(wa=wa):
                self.turno("Preventivo SEO per Autom", wa)
                r = self.turno("Direi il primo, grazie", wa)
                self.assertIn("Per quanti mesi", r)
                self.assertIn("mesi", self.turno("Sei o dodici?", wa))
                self.assertIn("Totale · da 3.600 euro", self.turno("Facciamo sei.", wa))

    def test_numero_con_unita_non_diventa_durata(self):
        self.preventivo()
        self.assertIn("6 euro al mese", self.turno("Metti sei euro"))
        self.assertNotIn("Totale ·", self.turno("Riprendi l'ultima bozza"))

    def test_risposta_breve_fuori_contesto(self):
        self.turno("Scrivi una bozza con testo Non modificare")
        self.assertNotIn("mesi", self.turno("Facciamo sei"))
        self.assertIn("Non modificare", self.turno("Riprendi l'ultima bozza"))

    def test_nessun_consenso_implicito(self):
        self.preventivo(True)
        self.assertIn("scrivania", self.turno("Invia il preventivo al cliente", True))
        self.assertNotIn("Totale ·", self.turno("Riprendi l'ultima bozza", True))
        for uscita in self.prova.uscite:
            uscita.assert_not_called()

    def test_interruzione_e_ripresa(self):
        for wa in (False, True):
            with self.subTest(wa=wa):
                self.preventivo(wa)
                self.turno("Scrivi una bozza con testo Pranzo venerdì", wa)
                with sqlite3.connect(self.db) as c:
                    c.execute("UPDATE vi_scambi SET istante=istante-86400*31")
                r = self.turno("Bene, torniamo a quello di prima.", wa)
                self.assertIn("Locale", r)
                self.assertIn("600", r)
                self.assertIn("mesi", r)
                self.assertIn("3.600 euro", self.turno("Facciamo sei.", wa))
                self.assertIn("Pranzo venerdì", self.turno("Torniamo a prima", wa))

    def test_menu_sospeso(self):
        self.turno("Preventivo SEO per Autom")
        self.turno("Scrivi una bozza con testo Interruzione")
        self.assertIn("Locale", self.turno("Riprendiamo il preventivo"))
        self.assertIn("890 euro", self.turno("Direi il secondo, grazie"))

    def test_isolamento_e_azzeramento(self):
        self.preventivo()
        self.turno("Scrivi una bozza con testo Altro")
        self.assertNotIn("Autom", self.turno("Torniamo a prima", True))
        m = MemoriaProgetti(self.db)
        m._seleziona("Nuovo", True)
        self.assertNotIn("Autom", self.turno("Torniamo a prima"))
        m._seleziona("Altro", True)
        self.preventivo()
        self.turno("Scrivi una bozza con testo Pausa")
        self.turno("Ripartiamo da zero")
        self.assertIn("lavoro sospeso", self.turno("Torniamo a prima").lower())
        self.assertIn("Pausa", self.turno("Riprendi l'ultima bozza"))

    def test_tono_e_filo(self):
        for wa in (True, False):
            with self.subTest(wa=wa):
                self.preventivo(wa)
                for q, parola in [("Come stai?", "tè"), ("Sono stanco", "Capisco"),
                                  ("Oggi è una giornata difficile", "Signore")]:
                    r = self.turno(q, wa)
                    self.assertIn(parola, r)
                    if q != "Come stai?":
                        self.assertNotIn("tè", r)
                    if not wa:
                        self.assertEqual(self.voce, voce_scelta.filtra(self.voce))
                self.assertIn("3.600", self.turno("Facciamo sei", wa))

    def test_ironia_solo_per_andrea(self):
        for wa in (True, False):
            with self.subTest(wa=wa):
                self.turno("Come stai?", wa)
                r = self.turno("Scrivi una bozza con testo Come stai?", wa)
                self.assertIn("Come stai?", r)
                self.assertNotIn("tè", r)
                self.preventivo(wa)
                self.assertNotIn("tè", self.turno("Riprendi l'ultima bozza", wa))
                r = self.turno("Non so da dove cominciare", wa)
                self.assertIn("durata", r)
                self.assertNotIn("tè", r)
                self.assertIn("3.600 euro", self.turno("Sei mesi", wa))

    def test_durata_ambigua_e_prezzo(self):
        self.preventivo()
        self.assertIn("mesi", self.turno("Sei o dodici?"))
        self.assertIn("da 600 euro", self.turno("Quanto costa al mese?"))
        self.assertIn("Totale · da 3.600 euro", self.turno("Direi sei"))
        self.assertIn("3.600 euro", self.turno("E in totale?"))
        self.assertNotIn("2.500", self.turno("E in totale?"))

    def test_confronto_senza_modifica(self):
        for wa in (False, True):
            with self.subTest(wa=wa):
                self.preventivo(wa)
                r = self.turno("E se fossero dodici mesi?", wa)
                self.assertIn("da 7.200 euro", r)
                self.assertIn("invariata", r)
                self.assertNotIn("Totale ·", self.turno("Riprendi l'ultima bozza", wa))
                self.assertIn("da 3.600 euro", self.turno("Facciamo sei", wa))

    def test_fonti_importi_e_correzione(self):
        self.prova.pacchetti("643,50")
        self.turno("Preventivo SEO per Autom")
        self.turno("Il primo")
        r = self.turno("E se fossero dodici mesi?")
        self.assertIn("da 7.722 euro", r)
        self.assertIn("docs/prodotto-seo-marketing.md", r)
        self.assertNotRegex(r, "sconto|600 euro|2.500")
        self.turno("Metti 701 euro al mese")
        r = self.turno("Quanto costa al mese?")
        self.assertIn("701 euro", r)
        self.assertIn("indicato da Lei", r)
        self.assertNotIn("643", r)

    def test_importo_assente_non_si_stima(self):
        self.turno("Preventivo gestionale per Autom", True)
        r = self.turno("Quanto costa al mese?", True)
        self.assertIn("manca un importo", r)
        self.assertNotRegex(r, r"\d|sconto")

    def test_canone_minimo_e_durata_minima(self):
        p = self.prova.root / "docs/prodotto-seo-marketing.md"
        p.write_text(p.read_text().replace("da concordare", "6 mesi"))
        self.preventivo()
        self.assertIn("minima", self.turno("Facciamo tre"))
        self.assertIn("minima", self.turno("E se fossero tre mesi?"))
        self.assertNotIn("Totale ·", self.turno("Riprendi l'ultima bozza"))
        self.assertIn("da 3.600 euro", self.turno("Facciamo sei"))

    def test_pausa_meteo(self):
        import test_meteo_treb as meteo
        prova = meteo.MeteoTreB()
        self.addCleanup(prova.doCleanups)
        prova.setUp()
        for wa in (False, True):
            with self.subTest(wa=wa):
                self.preventivo(wa)
                self.assertIn("3B Meteo", self.turno("Che tempo fa domani a Modena?", wa))
                self.assertIn("Locale", self.turno("Bene, torniamo a quello di prima.", wa))
                self.assertIn("3.600", self.turno("Facciamo sei", wa))

    def test_domanda_italiana_integrale(self):
        self.prova.scrivi("projects/prospect/sole-blu/lead-sole-blu.md", "# Prova")
        r, _ = self.prova.turno("Preventivo SEO.", True)
        self.assertEqual(voce_scelta.prepara_testo(r, integrale=True), r)
        self.assertIn("Locale", self.turno("Si chiama Sole Blu", True))

    def test_coda_whatsapp_non_sposta_il_filo_se_manca_ricevuta(self):
        import test_filo_whatsapp as coda
        w = coda.Filo()
        self.addCleanup(w.doCleanups)
        w.setUp()
        w.db = self.db
        w.env = server.env = self.prova.env
        # Il trasporto Meta rimane simulato, inclusi gli identificativi citati.
        with patch.object(coda.wa, "invia", INVIO_LOCALE):
            w.turno("Preventivo SEO per Autom")
            self.assertIn("600", w.turno("Il primo"))
            w.turno("Scrivi una bozza con testo Pranzo venerdì")
            w.turno("Torniamo a prima", rifiuto=True)
            self.assertIn("Pranzo venerdì", w.turno("Aggiungi alla bozza A presto"))
            self.assertIn("Locale", w.turno("Torniamo a prima"))
            self.assertIn("3.600", w.turno("Facciamo sei"))
            self.assertIn("scrivania", w.turno("Invia il preventivo al cliente"))
            self.assertIn("Pranzo venerdì", w.turno("Torniamo a prima"))
            self.assertIn("3.600", w.turno("E in totale?", cita="jarvis-7"))
        w.web.assert_not_called()
        for uscita in self.prova.uscite:
            uscita.assert_not_called()



    def test_pausa_personale_non_perde_il_lavoro_attivo(self):
        for wa in (False, True):
            with self.subTest(wa=wa):
                self.turno("Scrivi una bozza con testo Pranzo venerdì", wa)
                self.turno("Preventivo SEO per Autom", wa)
                self.turno("Il secondo", wa)
                self.turno("Come stai?", wa)
                self.turno("Bene, torniamo a quello di prima.", wa)
                r = self.turno("Facciamo sei", wa)
                self.assertIn("5.340 euro", r)
                self.assertIn("Pranzo venerdì", self.turno("Torniamo a prima", wa))

    def test_domanda_prima_e_dopo_la_cortesia(self):
        for wa in (False, True):
            with self.subTest(wa=wa):
                self.preventivo(wa)
                self.turno("Come stai?", wa)
                r = self.turno("Bene, torniamo a quello di prima.", wa)
                self.assertIn("Locale", r)
                self.assertIn("mesi", r)
                self.assertIn("3.600 euro", self.turno("Facciamo sei", wa))

    def test_nessun_invio_dal_mac(self):
        self.preventivo()
        r = self.turno("Invia il preventivo al cliente")
        self.assertIn("non ho eseguito", r.lower())
        for uscita in self.prova.uscite:
            uscita.assert_not_called()



    def test_ripresa_dopo_durata_esplicita(self):
        for wa in (False, True):
            with self.subTest(wa=wa):
                self.preventivo(wa)
                self.turno("Facciamo sei", wa)
                self.turno("Sono stanco", wa)
                r = self.turno("Torniamo a quello di prima", wa).splitlines()[0]
                self.assertIn("Durata 6 mesi.", r)
                self.assertNotIn("Per quanti", r)
                if not wa:
                    self.assertIn("Durata 6 mesi.", voce_scelta.filtra(self.voce))
                self.assertIn("da 3.600 euro", self.turno("E in totale?", wa))


INVIO_LOCALE = server.canale_whatsapp.invia
