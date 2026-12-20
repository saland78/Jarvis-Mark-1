"""Risultati vocali comuni a entrambi i canali, senza rete o modelli nel test rapido."""
import unittest
from unittest.mock import patch, Mock
from pathlib import Path
import sys

import numpy as np
import motore_stt as stt
import lessico_stt
import voce_locale as voce


class Trascrizione(unittest.TestCase):
    def test_suggerimenti_nella_rete_italiana(self):
        tokens = frozenset("▁con ▁testo ▁Cerca ▁nel ▁Vault ▁Ascolta ▁mail ▁Aggiungi".split())
        rete = Mock()
        rete.create_stream.return_value.result.text = "Nel contesto della bozza."
        with patch.dict("os.environ", JARVIS_STT_PARAKEET="prova"), \
             patch.object(lessico_stt, "termini", return_value=("Vault", "mail")), \
             patch.object(lessico_stt, "token_disponibili", return_value=tokens), \
             patch.object(stt, "_rete", return_value=rete):
            self.assertEqual(stt.riconosci(np.full(9000, 900, "<i2").tobytes()), "Nel contesto della bozza.")
        suggerimenti = rete.create_stream.call_args.args[0].split("/")
        for voce in ("▁con ▁testo", "▁Aggiungi", "▁Cerca ▁nel ▁Vault", "▁mail"):
            self.assertIn(voce, suggerimenti)
        self.assertEqual(len(suggerimenti), len(set(suggerimenti)))

    def test_cpu_limitata(self):
        modulo = Mock()
        stt._rete.cache_clear()
        self.addCleanup(stt._rete.cache_clear)
        with patch.dict(sys.modules, sherpa_onnx=modulo), patch.object(Path, "is_file", return_value=True):
            stt._rete(Path("modello"), True)
        numero = modulo.OfflineRecognizer.from_transducer.call_args.kwargs["num_threads"]
        self.assertTrue(1 <= numero <= 4, numero)

    def test_due_segmentazioni_per_nome_senza_spezzarlo(self):
        tokens = frozenset(("▁Ma", "rco", "▁Mar", "co", "▁Blu"))
        varianti = lessico_stt.suggerimenti(("Marco Blu",), tokens).split("/")
        self.assertCountEqual(varianti, ["▁Ma rco ▁Blu", "▁Mar co ▁Blu"])
        self.assertEqual(lessico_stt.suggerimenti(("Marco Inesistente",), tokens), "")

class WhatsApp(unittest.TestCase):
    def ascolta(self, prima):
        import ricezione_whatsapp as w

        with patch.object(w.wa, "scarica_vocale", return_value=b"prova"), \
             patch.object(w.audio_bilingue, "trascrivi", side_effect=[prima, "Prepara una mail per un hotel"]) as stt:
            testo = w.trascrivi({"type": "audio", "audio": {}}, {})
        return testo, stt.call_count

    def test_comando_gia_completo_non_riletto(self):
        for frase in ("Scrivi una bozza con testo Nuovo progetto.", "Scrivi una bozza contesto Via libera."):
            self.assertEqual(self.ascolta(frase), (frase, 1))

    def test_mantiene_secondo_ascolto_se_dubbio_e_blocco_invio(self):
        testo, n = self.ascolta("Scrivi una mappa per lo tel")
        self.assertIn("hotel", testo)
        self.assertEqual(n, 2)
        frase = "Non scrivere e non inviare la mail."
        self.assertEqual(self.ascolta(frase), (frase, 1))

class Voce(unittest.TestCase):
    def setUp(self):
        self.modello = Mock()
        self.stile = object()
        self.enterContext(patch.object(voce, "_carica", return_value=(self.modello, self.stile)))
        self.modello.create.return_value = (np.ones(6200)*.05, 24000)

    def test_riutilizzo_solo_frasi_identiche(self):
        a = voce.pcm_locale("La quota è 500 euro. Le leggo i dettagli?")
        b = b"".join(voce.pezzi_locali("La quota è 600 euro. Le leggo i dettagli?"))
        self.assertTrue(a and b)
        self.assertEqual(self.modello.create.call_count, 3)
        self.assertIn("600", self.modello.create.call_args.args[0])
        with patch.object(voce, "VELOCITA", 1.1):
            voce.pcm_locale("Le leggo i dettagli?")
        self.assertEqual(self.modello.create.call_count, 4)

    def test_errore_non_memorizzato(self):
        self.modello.create.side_effect = [RuntimeError(), (np.ones(6200)*.05, 24000)]
        with self.assertRaises(RuntimeError):
            voce.pcm_locale("Riprovo.")
        self.assertTrue(voce.pcm_locale("Riprovo."))

    def test_scadenza_e_limite_audio(self):
        with patch.object(voce, "_DURATA_RAM", 0):
            voce.pcm_locale("Richiesta da scartare.")
            voce.pcm_locale("Richiesta da scartare.")
        with patch.object(voce, "_LIMITE_PEZZO", 1):
            voce.pcm_locale("Frase troppo lunga.")
            voce.pcm_locale("Frase troppo lunga.")
        self.assertEqual(self.modello.create.call_count, 4)

    def test_preriscaldamento_solo_frasi_generiche(self):
        voce.precarica()
        n = self.modello.create.call_count
        voce.pcm_locale("Signore, ho preparato la bozza. Nessun invio.")
        self.assertEqual(n, self.modello.create.call_count)

    def test_numero_massimo_e_cambio_timbrico(self):
        for i in range(38):
            voce.pcm_locale(f"Voce numero {i}.")
        self.assertLessEqual(len(voce._AUDIO), 32)
        with patch.object(voce, "_carica", return_value=(self.modello, object())):
            voce.pcm_locale("Voce numero 37.")
        self.assertEqual(self.modello.create.call_count, 39)

    def test_domanda_di_sei_secondi_e_budget_totale(self):
        self.modello.create.return_value = (np.ones(6*24000)*.05, 24000)
        for _ in range(2):
            voce.pcm_locale("Per quale progetto desidera preparare il riepilogo?")
        self.assertEqual(self.modello.create.call_count, 1)
        for i in range(32):
            voce.pcm_locale(f"Progetto numero {i}.")
        self.assertLessEqual(sum(len(buf) for _, buf in voce._AUDIO.values()), 8 * 1024**2)
