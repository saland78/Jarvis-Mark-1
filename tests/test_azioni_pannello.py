import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import azioni_file
import meteo_pannello
import server


class AzioniPannello(unittest.TestCase):
    def setUp(self):
        area = tempfile.TemporaryDirectory()
        self.addCleanup(area.cleanup)
        self.radice = Path(area.name)
        self.vault = self.radice / "vault"
        self.lavoro = self.radice / "progetto"
        self.copie = self.radice / "copie"
        self.vault.mkdir()
        self.lavoro.mkdir()

    def prova(self, comando):
        return azioni_file.proponi(comando, self.lavoro, self.vault)

    def test_creazione_aggiunta_e_copia_nel_vault(self):
        file = self.vault / "Piano.md"
        anteprima = self.prova("Jarvis, crea una nota Piano nel Second Brain con il testo Consegna giovedì.")
        self.assertFalse(file.exists())
        self.assertEqual("Piano.md", anteprima["file"])
        azioni_file.conferma(anteprima["id"], self.copie, esegui=True)
        self.assertEqual("Consegna giovedì.\n", file.read_text())
        with self.assertRaises(azioni_file.AzioneFile):
            azioni_file.conferma(anteprima["id"], self.copie, esegui=True)
        anteprima = self.prova("Aggiungi al file Piano.md negli appunti con testo Controlla l'orario.")
        azioni_file.conferma(anteprima["id"], self.copie, esegui=True)
        self.assertEqual("Consegna giovedì.\n\nControlla l'orario.\n", file.read_text())
        self.assertEqual(["Consegna giovedì.\n"], [c.read_text() for c in self.copie.glob("*.md")])

    def test_conflitto_dopo_anteprima_e_annullamento(self):
        file = self.lavoro / "Piano.txt"
        file.write_text("originale", encoding="utf-8")
        anteprima = self.prova("Aggiorna il file Piano nel progetto con il testo Revisione.")
        file.write_text("aggiornato da un altro programma", encoding="utf-8")
        with self.assertRaises(azioni_file.AzioneFile):
            azioni_file.conferma(anteprima["id"], self.copie, esegui=True)
        anteprima = self.prova("Aggiorna il file Piano nel progetto con il testo Altra revisione.")
        azioni_file.conferma(anteprima["id"], self.copie, esegui=False)
        self.assertEqual("aggiornato da un altro programma", file.read_text())

    def test_rifiuta_uscite_dall_area_e_link(self):
        with self.assertRaises(azioni_file.AzioneFile):
            self.prova("Crea il file ../Piano.txt nel progetto con testo Prova.")
        (self.lavoro / "esterno").symlink_to(self.vault, target_is_directory=True)
        with self.assertRaises(OSError):
            self.prova("Crea il file esterno/Piano.txt nel progetto con testo Prova.")
        (self.lavoro / "Piano.txt").symlink_to(self.vault / "Piano.md")
        with self.assertRaises(OSError):
            self.prova("Crea il file Piano.txt nel progetto con testo Prova.")

    def test_bozza_non_e_eseguita_e_attende_conferma(self):
        genera = Mock(return_value='print("Prova")')
        anteprima = azioni_file.proponi(
            "Crea il file esempio.py nel progetto con queste istruzioni stampa Prova",
            self.lavoro, self.vault, genera,
        )
        genera.assert_called_once_with(".py", "stampa Prova")
        self.assertEqual('print("Prova")\n', anteprima["dopo"])
        self.assertFalse((self.lavoro / "esempio.py").exists())
        azioni_file.conferma(anteprima["id"], self.copie, esegui=False)

    def test_meteo_chiede_la_citta_senza_fare_una_ricerca(self):
        annuncia = Mock()
        risposta, dati = meteo_pannello.rispondi("Mostrami il meteo.", None, "IT", {}, annuncia)
        self.assertIn("quale città", risposta)
        self.assertIsNone(dati)
        annuncia.assert_not_called()

    def test_ricerca_annuncia_prima_della_prima_fonte(self):
        passi = []
        token = server._EVENTO_CHAT.set(lambda evento: passi.append(evento["tipo"]))
        try:
            def google(*_):
                passi.append("fonte")
                return "Risposta di prova."
            with patch.object(server, "OLLAMA_MODELLO", ""), \
                    patch.object(server.ricerca_pubblica, "google", side_effect=google):
                self.assertEqual("Risposta di prova.", server.prova_ricerca("Cerca Alessandro Manzoni"))
        finally:
            server._EVENTO_CHAT.reset(token)
        self.assertEqual(["ricerca", "fonte"], passi)

    def test_ricerca_con_ollama_locale_non_usa_un_modello_cloud(self):
        fonti = [("Manzoni", "Scrisse I promessi sposi.", "https://it.wikipedia.org/?curid=123")]
        with patch.multiple(server, CERVELLO_CLOUD=False, OLLAMA_MODELLO="modello-locale"), \
                patch.object(server.ricerca_pubblica, "google") as google, \
                patch.object(server.ricerca_pubblica, "enciclopedia", return_value=fonti), \
                patch.object(server.ollama_locale, "rispondi", return_value="Scrisse I promessi sposi. [FONTE: 1]"), \
                patch.object(server, "cerca_web", return_value=[]), patch.object(server, "prova_gemini") as gemini:
            risposta = server.chiedi("Cerca Manzoni")
            self.assertIn("I promessi sposi", risposta)
            self.assertIn(fonti[0][2], risposta)
            google.assert_not_called()
            gemini.assert_not_called()

    def test_scoperta_servizio_senza_installazione_automatica(self):
        with patch.object(server, "prova_ricerca", return_value="Documentazione individuata.") as ricerca:
            risposta, extra = server.risposta_pannello("Collega Figma", {})
        self.assertIn("connettore dedicato", risposta)
        self.assertEqual("ricerca", extra["pannello"])
        self.assertIn("sito ufficiale", ricerca.call_args.args[0])
        self.assertIn("Figma", ricerca.call_args.args[0])
