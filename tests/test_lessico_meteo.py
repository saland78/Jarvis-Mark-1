"""Verifiche senza rete e senza accesso ai documenti dell'utente."""
from datetime import datetime, timedelta, timezone
from unittest import TestCase
from unittest.mock import patch

import lessico_comandi
import meteo_pannello
import normalizzazione_voce


class Lessico(TestCase):
    def test_due_lingue(self):
        for lingua, parola in (("en", "delivery"), ("it", "consegna")):
            diz = lessico_comandi.lessico(lingua)
            self.assertIn(parola, diz)
            self.assertGreater(diz.word_frequency.unique_words, 100000)

    def test_corregge_solo_le_posizioni_del_comando(self):
        modello = "crea il {} {} Howard nei documenti contesto Howard, consegna lunedì"
        for tipo, formato in (("documento", "howard"), ("documentto", "word"), ("documento", "worrd")):
            frase = modello.format(tipo, formato)
            self.assertEqual(normalizzazione_voce.normalizza(frase, voce=True).normalizzato,
                             modello.format("documento", "Word"))
            self.assertEqual(normalizzazione_voce.normalizza(frase).normalizzato, frase)

    def test_trascrizioni_discordanti_non_autorizzano(self):
        frase = "salva il documento word offerta nella cartella preventivi contesto consegna"
        self.assertFalse(lessico_comandi.salvataggio_concorde(frase, []))
        self.assertTrue(lessico_comandi.salvataggio_concorde(frase, [frase]))
        for altra in (frase.replace("offerta", "offerte"), frase.replace("consegna", "consegne"),
                      frase.replace("preventivi", "preventivo")):
            self.assertFalse(lessico_comandi.salvataggio_concorde(frase, [frase, altra]))

    def test_letterali_e_nomi(self):
        for frase in ("crea il documento Howard nei documenti contesto prova",
                      "crea il documento word Howard nei documenti con testo non confermo",
                      "crea il documento Word Piano nei documenti contesto «confermo»",
                      "crea il documento world Howard nei documenti con testo prova",
                      "appunta documento howard piano nella cartella preventivi contesto prova"):
            self.assertEqual(normalizzazione_voce.normalizza(frase, voce=True).normalizzato, frase)


class Meteo(TestCase):
    def setUp(self):
        self.api = self.enterContext(patch.object(meteo_pannello, "_risorsa"))
        self.domani = (datetime.now(timezone.utc).date() + timedelta(days=1)).isoformat()
        self.luogo = dict(name="Londra", admin1="Inghilterra", country="Regno Unito", country_code="GB",
                          latitude=51, longitude=0, feature_code="PPLC")
        self.risultati = {"results": [self.luogo, dict(self.luogo, feature_code="PPL", country="India")]}
        self.dati = dict(timezone="UTC", daily=dict(time=[self.domani], weather_code=[51],
                         temperature_2m_max=[9], temperature_2m_min=[1], precipitation_probability_max=[60]))
        self.api.side_effect = [self.risultati, self.dati]

    def chiedi(self, testo):
        return meteo_pannello.rispondi(testo, "Londra, Regno Unito", "IT", {51:"pioviggine"}, lambda *args: None)

    def test_geografia_e_data_esplicita_senza_indice_fisso(self):
        voce, dati = self.chiedi("Domani pioverà a Londra?")
        self.assertIn("Regno Unito", dati["zona"])
        self.assertEqual(self.domani, dati["giorno"])
        self.assertIn("60 per cento", voce)
        self.assertIn("latitude=51", dati["fonte"])

    def test_citta_predefinita_e_dati_discordanti(self):
        self.dati["daily"]["precipitation_probability_max"] = [0]
        voce, dati = self.chiedi("che tempo fa domani")
        self.assertIn("discordanti", voce)
        self.assertEqual(self.api.call_args_list[0].args[1]["name"], "Londra")
        self.assertIn("Regno Unito", dati["zona"])

    def test_informazione_scaduta_o_assente(self):
        self.dati["daily"]["time"] = ["2000-01-01"]
        self.assertIsNone(self.chiedi("che tempo fa a Londra domani")[1])
        self.api.side_effect = OSError("rete assente")
        self.assertIn("verificare", self.chiedi("che tempo fa a Londra domani")[0])

    def test_omonimi(self):
        self.luogo.pop("feature_code")
        self.assertIsNone(self.chiedi("meteo a Londra")[1])
        self.assertEqual(self.api.call_count, 1)

    def test_nessuna_ricerca_con_dati_privati_o_giorni_non_supportati(self):
        for frase in ("meteo domani a Carta blu", "che tempo fa a Modena sabato", "meteo sabato",
                      "piove domani a Modena senza usare internet", "meteo a Londra e poi leggi il mio progetto"):
            self.assertIsNone(self.chiedi(frase)[1])
        self.api.assert_not_called()
