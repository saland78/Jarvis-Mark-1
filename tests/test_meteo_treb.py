"""Verifiche locali della lettura pubblica, senza richieste a Internet."""

from datetime import datetime, timedelta
from unittest import TestCase
from unittest.mock import patch

import meteo_pannello
import meteo_treb

ORA = datetime(2026, 12, 15, 23, 45, tzinfo=meteo_treb.ROMA)
PAGINA = """
<h1 data-location-day="1" data-location-stato="Italia" data-location-canonical="modena">Meteo</h1>
<h3> La previsione per mercoledì, 16 dicembre </h3>
<div>Redazione 3BMeteo</div>
<div class="data">15 dicembre ore 22:40</div>
<div>Nubi e piogge in serata. Durante la giornata di domani la temperatura massima registrata sar&agrave; di 7&deg;C,
la minima di -1&deg;C, altre informazioni.</div>
"""


class MeteoTreB(TestCase):
    def setUp(self):
        self.luogo = dict(
            name="Modena",
            country_code="IT",
            timezone="Europe/Rome",
            admin1="Emilia-Romagna",
            country="Italia",
        )
        self.risolvi = self.enterContext(
            patch.object(meteo_pannello, "_localita", return_value=[self.luogo])
        )
        self.scarica = self.enterContext(patch.object(meteo_treb, "_pagina", return_value=(PAGINA, ORA)))
        self.enterContext(patch.object(meteo_treb, "datetime", wraps=datetime)).now.return_value = ORA

    def chiedi(self, testo):
        return meteo_pannello.rispondi(testo, "Modena, Emilia-Romagna", "IT", {}, lambda *_: None)

    def test_domani(self):
        for frase in (
            "Che tempo fa domani?",
            "Ciao Jarvis E che tempo fa domani a Modena?",
            "Allora, per domani a Modena piove?",
            "E invece, che tempo farà domani a Modena?",
            "Ma scusa, domani piove a Modena?",
            "Domani mi serve l'ombrello?",
            "Che tempo fa a domani a Modena?",
            "mi dici se domani pioverà a Modena?",
            "Che tempo farà domani secondo 3B Meteo?",
            "Secondo tre bi meteo che tempo farà domani?",
            "Le previsioni per domani a Modena",
            "Ciao Jarvis, mi sai dire se domani pioverà?",
        ):
            with self.subTest(frase=frase):
                voce, dati = self.chiedi(frase)
                self.assertIn("3B Meteo", voce)
                self.assertEqual(dati["giorno"], "2026-12-16")
                self.assertEqual(dati["fonte"], "https://www.3bmeteo.com/meteo/modena/1")
                self.assertEqual((dati["minima"], dati["massima"]), (-1, 7))
                self.assertIn("piogge in serata", dati["condizioni"])
                self.assertIsNone(dati["pioggia"])
                self.scarica.assert_called_with(dati["fonte"])

    def test_non_spaccia_un_bollettino_per_un_altro(self):
        for prima, dopo in (
            ("mercoledì", "venerdì"),
            ("16 dicembre", "17 dicembre"),
            ("15 dicembre", "13 dicembre"),
            ("modena", "roma"),
            ('day="1"', 'day="2"'),
            ("Italia", "Spagna"),
            ("7&deg;C", "-3&deg;C"),
            ("7&deg;C", ""),
            ("Nubi", "<script>"),
            ("Redazione", "Testo"),
        ):
            with self.subTest(caso=prima):
                self.scarica.return_value = PAGINA.replace(prima, dopo), ORA
                voce, dati = self.chiedi("Che tempo fa domani?")
                self.assertIsNone(dati)
                self.assertIn("verificare", voce)

    def test_mancanza_di_rete_o_risposta_vecchia(self):
        self.scarica.return_value = PAGINA, ORA - timedelta(days=1)
        self.assertIsNone(self.chiedi("meteo domani")[1])
        self.scarica.side_effect = OSError
        self.assertIsNone(self.chiedi("meteo domani")[1])

    def test_data_a_cavallo_del_capodanno(self):
        ora = datetime(2027, 1, 1, 0, 10, tzinfo=meteo_treb.ROMA)
        pagina = PAGINA.replace("mercoledì, 16 dicembre", "sabato, 2 gennaio").replace(
            "15 dicembre", "31 dicembre"
        )
        data, *_ = meteo_treb._analizza(pagina, ora, "Modena", "domani", ora)
        self.assertEqual(data.isoformat(), "2027-01-02")

    def test_privato_o_ambiguo(self):
        for t in (
            "Domani piove a Modena e poi leggi il mio file?",
            "meteo a Carta blu su 3B Meteo",
            "che tempo fa domani senza internet?",
            "oggi che tempo fa domani a Modena",
        ):
            self.assertIsNone(self.chiedi(t)[1])
        self.risolvi.assert_not_called()
        self.risolvi.return_value = [self.luogo] * 2
        self.assertIsNone(self.chiedi("che tempo fa domani")[1])
        self.scarica.assert_not_called()

    def test_fonte_esplicita_senza_localita_italiana(self):
        self.risolvi.return_value = [dict(name="Londra", country_code="GB", timezone="Europe/London")]
        self.assertIsNone(self.chiedi("Che tempo fa domani a Londra su 3B Meteo?")[1])
        self.scarica.assert_not_called()

    def test_ordini_naturali(self):
        for frase in (
            "Secondo 3b meteo domani a Modena come sarà il tempo?",
            "Per domani, a Modena, sai se mi serve l'ombrello?",
            "Mi guardi un attimo che tempo farà domani per piacere?",
            "Domani a Modena pioverà?",
            "Ciao Jarvis, guarda un attimo su 3B Meteo che tempo farà domani",
            "A Modena domani piove?",
            "Cosa dice 3B Meteo per domani a Modena?",
        ):
            with self.subTest(frase=frase):
                voce, dati = self.chiedi(frase)
                self.assertEqual(dati["giorno"],"2026-12-16")
                self.assertEqual(dati["localita"],"Modena" if "Modena" in frase else "Modena, Emilia-Romagna")
