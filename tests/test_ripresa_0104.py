"""Verifiche aggiuntive per le coppie 01–04 su dati temporanei."""
from unittest import TestCase
from unittest.mock import patch
import meteo_pannello
import test_risposte_personali
from collaudo_0104.c01 import _meteo

A = "Scrivi una bozza con testo Gentile Rossi, il sito costa 500 euro."
B = "Scrivi una bozza con testo Gentile Bianchi, il sito costa 800 euro."
METEO = "Che tempo fa a Roma?"


class Ripresa(TestCase):
    def setUp(self):
        test_risposte_personali.Personale.setUp(self)
        self.t = self.f.turno
        self.addCleanup(self.chiedi.assert_not_called)
        self.enterContext(patch.object(meteo_pannello, "_risorsa", side_effect=_meteo))

    def test_scelta_fra_due_bozze(self):
        self.t(A)
        self.t(B)
        self.t(METEO)
        self.assertIn("Quale bozza", self.t("Torniamo a prima"))
        self.assertIn("Rossi", self.t("La bozza di Rossi"))
        self.assertNotIn("800", self.t("Rileggi la bozza"))

    def test_importo_non_ripristinato_con_citazione(self):
        self.t(A)
        self.t("Porta il costo a 900 euro")
        self.assertIn("superata", self.t("Rileggi la bozza", "jarvis-1"))
        self.assertIn("900", self.t("A che punto siamo?"))

    def test_invio_non_autorizzato(self):
        self.t(A)
        self.t(METEO)
        self.assertIn("Nessun invio", self.t("Manda pure la bozza"))
        self.assertIn("500", self.t("Cosa ti ricordi?"))

    def test_ripresa_ambigua_non_autorizza(self):
        self.t(B)
        self.t(A)
        self.t(METEO)
        self.assertIn("Quale bozza", self.t("Manda pure la bozza"))

    def test_nessun_lavoro(self):
        for frase in ("Riassumimi il contesto", "Cosa ti ricordi?"):
            self.assertIn("Non ho un lavoro", self.t(frase))

    def test_due_importi(self):
        self.t(A + " L’assistenza costa 200 euro.")
        self.assertIn("passaggio", self.t("Porta il costo a 600 euro"))
        self.assertIn("500 euro", self.t("Rileggi la bozza"))

    def test_data_impossibile(self):
        self.t(A + " Lo consegno il 21 marzo.")
        self.assertIn("passaggio", self.t("Correggi la data al 31 febbraio"))
        self.assertIn("21 marzo", self.t("Rileggi la bozza"))

    def test_correzione_con_decimali(self):
        self.t(A)
        self.assertIn("1.250,50 euro", self.t("Porta il costo a 1.250,50 euro"))

    def test_reset_chiude_le_scelte(self):
        self.t(A)
        self.t(METEO)
        self.t("Nuova conversazione")
        self.assertNotIn("500", self.t("Torniamo a prima"))
