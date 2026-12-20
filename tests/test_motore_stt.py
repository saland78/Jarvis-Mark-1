import os
import unittest
from unittest.mock import patch

import numpy as np

import audio_bilingue as audio
import dettatura_locale as det


class Motore(unittest.TestCase):
    def setUp(self):
        self.pcm = np.full(9000, 900, dtype="<i2").tobytes()
        self.enterContext(patch.dict(os.environ, JARVIS_STT_PARAKEET="/nonpresente"))
        self.enterContext(patch("subprocess.run", return_value=type("Dati", (), {"stdout": self.pcm})))

    def test_stesso_pcm_mac_e_whatsapp(self):
        with patch("motore_stt.riconosci", return_value="Buongiorno") as ascolta:
            self.assertEqual(det.trascrivi(b"x", "audio/webm", dettagli=True), ("Buongiorno", False))
            self.assertEqual(audio.trascrivi(b"x", "audio/ogg", "auto"), "Buongiorno")
            self.assertEqual([x.args[0] for x in ascolta.call_args_list], [self.pcm, self.pcm])

    def test_fallback_locale(self):
        with (
            patch("motore_stt.riconosci", side_effect=RuntimeError),
            patch.object(det, "_riconosci", return_value="testo locale"),
        ):
            self.assertEqual(det.trascrivi(b"x", "audio/webm"), "testo locale")
            self.assertEqual(audio.trascrivi(b"x", "audio/ogg", "auto"), "testo locale")

    def test_silenzio(self):
        import motore_stt

        with self.assertRaises(ValueError):
            motore_stt.riconosci(bytes(32000))
