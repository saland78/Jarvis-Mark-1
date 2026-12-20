"""Il testo ricevuto dal Mac deve arrivare al sintetizzatore locale senza perdere il meteo."""
import unittest
from unittest.mock import patch

import server
import voce_scelta as voce
from test_voce_streaming_riserva import GestoreFinto


BOLLETTINO = (
    "A Modena, domani 17 dicembre, 3B Meteo prevede da 1 a 6 gradi. "
    "Nubi sparse alternate a schiarite con tendenza a graduale aumento della nuvolosità "
    "fino a cieli coperti con deboli piogge in serata, sono previsti 2mm di pioggia."
)


class Lettura(unittest.TestCase):
    def pronunciato(self, testo):
        with patch.object(server, "PERSONALE", True), patch.object(server, "imposta_interazione"), \
             patch.object(server.voce_locale, "pezzi_locali", return_value=[b"00"]) as sintesi:
            gestore = GestoreFinto([])
            server.invia_voce_streaming(gestore, testo)
            self.assertEqual(gestore.stato, 200)
            sintesi.assert_called_once()
            return sintesi.call_args.args[0]

    def test_bollettino_schermo_e_voce(self):
        atteso = BOLLETTINO.replace("3B Meteo", "tre bi meteo").replace("2mm", "2 millimetri")
        self.assertEqual(self.pronunciato(BOLLETTINO), atteso)
        self.assertEqual(voce.prepara_testo(BOLLETTINO, integrale=True), atteso)

    def test_misure_e_gelo(self):
        for valore, parlato in (("1 mm", "un millimetro"), ("12mm", "12 millimetri"),
                                 ("0,5 mm", "0 virgola 5 millimetri"), ("3 cm", "3 centimetri")):
            with self.subTest(valore=valore):
                t = f"A Torino, oggi 7 gennaio, 3B Meteo prevede da -3 a -1 gradi. Pioggia di {valore}."
                p = self.pronunciato(t)
                self.assertIn("da meno 3 a meno 1 gradi", p)
                self.assertIn(parlato, p)
                self.assertIn("Torino", p)

    def test_filtro_restante_e_avviso_lettura(self):
        for t in ("Hello, your forecast is ready.", "3B Meteo. Your forecast is ready.",
                  "Sigla B mm", "La sigla è bi.", "Rif. A12mm"):
            with self.subTest(t=t), self.assertRaises(voce.TestoNonPronunciabile):
                voce.prepara_testo(t, integrale=True)
        p = self.pronunciato("Hello, your forecast is ready.")
        self.assertIn("schermo", p)
        self.assertNotIn("forecast", p)
        self.assertNotIn("affidabile", p)
        self.assertEqual(self.pronunciato(voce.avviso()), voce.avviso())

    def test_bollettino_non_disponibile(self):
        t = "Non ho potuto verificare il bollettino di 3B Meteo per la data richiesta."
        self.assertEqual(self.pronunciato(t), t.replace("3B Meteo", "tre bi meteo"))
