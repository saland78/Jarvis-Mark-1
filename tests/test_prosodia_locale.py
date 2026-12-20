import unittest
from unittest.mock import patch

import numpy as np

import voce_locale as voce


class ProsodiaLocale(unittest.TestCase):
    def test_conferma_mancato_invio_solo_come_frase_autonoma(self):
        self.assertEqual(voce._dizione("Nessun invio."), "Non ho inviato nulla.")
        for t in ("Nessun invio automatico.", "È scritto «Nessun invio».", "Nessun invio?"):
            self.assertEqual(voce._dizione(t), t)

    def test_importi_italiani(self):
        for testo, atteso in (
            ("Il totale è 1.655,60 €.", "Il totale è 1655 euro e 60 centesimi."),
            ("1,01 euro.", "un euro e un centesimo."),
            ("0,01 €", "un centesimo"),
            ("1.105,00 euro", "1105 euro"),
            ("0,00 €", "0 euro"),
            ("0,50 euro", "50 centesimi"),
            ("3.000 € e 150 euro", "3000 euro e 150 euro"),
            ("-25,10 €", "-25 euro e 10 centesimi"),
        ):
            self.assertEqual(voce._dizione(testo), atteso)

    def test_orari_e_riferimenti(self):
        self.assertEqual(voce._dizione("Dalle 09:00 alle 12:15."), "Dalle 9 in punto alle 12 e un quarto.")
        self.assertEqual(voce._dizione("All’01:30."), "All’una e mezza.")
        self.assertEqual(voce._dizione("Ore 14:05"), "Ore 14 e 5")
        for t in ("Rapporto 10:30", "Codice 123456", "Ore 14:00:25", "Alle 24:80",
                  "Il 15/12/2026", "Il 3,50 per cento", "Test 3.14 euro"):
            self.assertEqual(voce._dizione(t), t)

    def test_abbreviazioni_e_pause(self):
        t = "Signore, il Dott. Rossi ha risposto. Le leggo la mail?\nGrazie!"
        self.assertEqual(list(voce._frasi(t)), ["Signore, il Dott. Rossi ha risposto.",
                                               "Le leggo la mail?", "Grazie!"])
        self.assertEqual(voce._tono("Signore, vuole ascoltare?")[1], "domanda")
        self.assertLess(voce._tono("Mi dispiace, signore.")[0], voce._tono("Ottimo, signore!")[0])
        self.assertEqual(voce._tono("Attenzione, scade oggi.")[1], "avviso")

    def test_contorni_senza_tagli_o_picchi(self):
        x = np.sin(np.arange(24000) * 2 * np.pi * 140 / 24000)
        for t in ("calmo", "cordiale", "domanda", "normale", "avviso"):
            y = voce._intonazione(x, t)
            self.assertTrue(.92 < len(y) / len(x) < 1.08)
            self.assertLessEqual(np.abs(y).max(), .971)
            self.assertEqual((y[0], y[-1]), (0, 0))
            self.assertTrue(np.all(np.isfinite(y)))
        self.assertFalse(voce._intonazione(np.zeros(24000), "calmo").any())

    def test_stesso_pcm_tra_vocale_e_stream(self):
        with patch.object(voce, "_carica") as carica:
            modello, stile = carica.return_value = (carica.modello, object())
            modello.create.return_value = (np.sin(np.arange(7200)*.05)*.3, 24000)
            t = "Signore, sono le 14:30. Vuole ascoltare?"
            originale = voce.pcm_locale(t)
            self.assertEqual(originale, b"".join(voce.pezzi_locali(t)))
            self.assertEqual(modello.create.call_count, 2)
            voce._AUDIO.clear()
            self.assertEqual(originale, b"".join(voce.pezzi_locali(t)))
            self.assertEqual(modello.create.call_count, 4)
            self.assertEqual(modello.create.call_args_list[0].args[0], "Signore, sono le 14 e mezza.")
            for call in modello.create.call_args_list:
                self.assertEqual(call.kwargs["lang"], "it")
                self.assertIs(call.kwargs["voice"], stile)
