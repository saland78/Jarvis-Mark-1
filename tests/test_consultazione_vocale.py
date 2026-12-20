"""Richieste dettate, fonti locali e risposte circoscritte alla domanda."""
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

import diagnostica
import fascicoli
import importi_preventivo
import meteo_pannello
import normalizzazione_voce
import ricerca_pubblica
import server


class MeteoParlato(TestCase):
    def setUp(self):
        self.api = self.enterContext(patch.object(meteo_pannello, "_risorsa"))
        ora = datetime.now(timezone.utc).replace(tzinfo=None)
        self.date = [(ora.date() + timedelta(days=n)).isoformat() for n in range(3)]
        self.luogo = dict(name="Modena", latitude=44.6, longitude=10.9, country_code="IT")
        self.dati = dict(timezone="UTC", daily=dict(time=self.date, weather_code=[0, 1, 2],
                         temperature_2m_max=[9, 8, 7], temperature_2m_min=[1, 2, 3],
                         precipitation_probability_max=[60, 10, 0]),
                         current=dict(time=ora.isoformat(), weather_code=0, temperature_2m=4,
                                      relative_humidity_2m=60, wind_speed_10m=9))

    def test_varianti(self):
        for frase, giorno in (("jarvis che tempo fa domani a modena", 1),
                              ("oggi che tempo fa modena", 0), ("oggi che tempo fa a modena", 0),
                              ("oggi che tempo fa e modena", 0), ("Ciao Jervis, meteo Modena domani?", 1),
                              ("casa jarvis che tempo fa, domani a Modena per favore", 1),
                              ("Che tempo fa dopodomani Modena", 2)):
            with self.subTest(frase=frase):
                self.api.side_effect = [{"results": [self.luogo]}, self.dati]
                r = meteo_pannello.rispondi(frase, "Roma", "IT", server.METEO_PAROLE, lambda *a: None)
                self.assertEqual(self.api.call_args_list[-2].args[1]["name"].casefold(), "modena")
                self.assertEqual(r[1]["giorno"], self.date[giorno])
                self.assertEqual(r[1]["citta"], "Modena")

    def test_non_spedire_testo_privato_o_date_incerte(self):
        for frase in ("oggi che tempo fa domani Modena", "meteo sabato Modena",
                      "che tempo fa Modena preventivo cliente", "meteo Modena e poi leggi il mio file"):
            self.assertIsNone(meteo_pannello.rispondi(frase, "Roma", "IT", {}, lambda *a: None)[1])
        self.api.assert_not_called()


FRASE = ("guarda guardami il preventivo che le avevo che le avevo fatto per favore "
         "e dimmi li solamente l'importo totale")
CARTELLA = "casa jarvis mi guardi la cartella di lucia rossi nel mio sai con brahim"


def revisione(importo, stato="firmato"):
    return f"~~~yaml\ntotale: {importo}\nstato: {stato}\n~~~\n"


class Consultazione(TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.vault = self.base / "note"
        self.cliente = self.vault / "projects/clienti/lucia-rossi"
        self.cartella = self.cliente / "02-preventivi-e-accordi"
        self.cartella.mkdir(parents=True)
        self.documento = self.cartella / "preventivo-lucia.md"
        self.documento.write_text(revisione("9200.00", "inviato") + "riservato\n" * 800 +
                                  revisione("5210.60", "firmato ieri") + revisione("6500.00", "bozza"))
        self.enterContext(patch.dict(server.env, {"JARVIS_AREA_LETTURA": str(self.base / "altro"),
                                                "JARVIS_VAULT_LETTURA": str(self.vault),
                                                "JARVIS_MARK_III_CRONOLOGIA": str(self.base / "prove.db")}))
        for nome in ("chiedi", "prova_groq", "annuncia_ricerca", "_ricerca_locale", "prova_gemini"):
            self.enterContext(patch.object(server, nome, side_effect=AssertionError(nome)))
        self.token = None

    def chiedi(self, frase):
        r, extra = server.risposta_pannello(frase, dict(lettura_id=self.token, dettato=True),
                                           salva_consultazione=True)
        self.token = extra.get("lettura_id")
        return r, extra.get("dati_pannello")

    def test_dialogo_e_ripresa(self):
        self.assertIn("Lucia Rossi", self.chiedi(CARTELLA)[0])
        for frase in (FRASE, "il preventivo ti ho detto", "solo il totale",
                      FRASE.replace("e dimmi li", "di milik")):
            r, d = self.chiedi(frase)
            self.assertEqual(r, "5.210,60 euro.")
            self.assertIn("riga 806", d["testo"])
            self.assertNotIn("riservato", str(d))
            self.assertNotIn("_consultazione", d)

    def test_ripetizione_semplice_apre_documento(self):
        self.chiedi(CARTELLA)
        self.assertEqual(self.chiedi("il preventivo ti ho detto")[1]["titolo"], self.documento.name)

    def test_importo_senza_fascicolo_e_con_nome(self):
        self.assertIn("quale cliente", self.chiedi(FRASE)[0])
        self.assertEqual(self.chiedi("Quanto costa il preventivo di Lucia Rossi?")[0], "5.210,60 euro.")
        self.assertNotIn("euro", self.chiedi("Dimmi il totale del preventivo di Giulia Verdi")[0])
        self.assertNotIn("euro", self.chiedi("il preventivo ti ho detto")[0])

    def test_modifica_al_documento_e_diniego(self):
        self.chiedi(CARTELLA)
        self.chiedi(FRASE)
        self.documento.write_text("| **Totale** | **€ 809,05** |")
        self.assertEqual(self.chiedi("dimmi solo il totale del preventivo")[0], "809,05 euro.")
        self.assertNotIn("euro", self.chiedi("non dirmi l'importo del preventivo")[0])
        self.assertNotIn("euro", self.chiedi("totale del preventivo firmato")[0])

    def test_nessuna_stima_da_rate_appunti_o_link(self):
        self.chiedi(CARTELLA)
        self.documento.write_text("Rata: 450 euro\nSubtotale: 400\nTotale imponibile: 100\nTotale: 15%\n")
        altro = self.base / "altro.md"
        altro.write_text("Totale: 650")
        (self.cartella / "preventivo-2.md").symlink_to(altro)
        self.assertIn("verificabile", self.chiedi(FRASE)[0])

    def test_due_firmati_scelta_numerica(self):
        self.documento.write_text(revisione("500.00") + revisione("600.00"))
        self.chiedi(CARTELLA)
        r, d = self.chiedi(FRASE)
        self.assertIn("diversi", r)
        self.assertEqual(len(d["elementi"]), 2)
        self.assertEqual(self.chiedi("il secondo")[0], "600 euro.")
        self.chiedi(FRASE)
        self.documento.write_text(revisione("820.00"))
        self.assertIn("cambiati", self.chiedi("il primo")[0])

    def test_privato(self):
        self.assertFalse(ricerca_pubblica.consentita("quanto costa il preventivo di Lucia Rossi"))
        self.assertEqual(diagnostica.maschera(CARTELLA), "[richiesta privata]")
        self.assertIn("Second Brain", normalizzazione_voce.normalizza(CARTELLA).normalizzato)
        frase = "appunta nel mio sai con brahim"
        self.assertEqual(normalizzazione_voce.normalizza(frase).normalizzato, frase)
        self.assertIsNone(fascicoli.consulta("modifica il totale del preventivo", []))

    def test_importi_da_scartare(self):
        for testo in (revisione("200", "firmato poi revocato"), revisione("299", "non firmato"),
                      "valuta: USD\ntotale: 500.00", "Totale: 320 euro + IVA",
                      "Totale: 1.02.03", "Totale: 3 rate da 400"):
            self.assertFalse(list(importi_preventivo.estrai(testo)), testo)
