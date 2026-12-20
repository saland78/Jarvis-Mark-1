"""Verifica degli assensi con audio sintetico. Nessuna chiamata di rete."""
import io
import subprocess
import unittest
import wave
from unittest.mock import Mock, patch

import numpy as np
import motore_stt as st
from pause_vocali import Pausa


class Assensi(unittest.TestCase):
    def setUp(self):
        self.pcm = np.full(8000, 620, dtype="<i2").tobytes()
        self.enterContext(patch.object(st, "attivo", return_value=True))
        self.pk = self.enterContext(patch.object(st, "riconosci"))
        self.vosk = Mock()
        self.terzo = self.enterContext(patch("subprocess.run"))
        self.enterContext(patch("pathlib.Path.is_file", return_value=True))
        self.enterContext(patch("assensi_voce.shutil.which", return_value="/usr/local/bin/whisper-cli"))
        self.enterContext(patch("assensi_voce.os.access", return_value=True))

    def prova(self, primo, secondo, terzo=""):
        self.pk.return_value = primo
        self.vosk.return_value = secondo
        self.terzo.return_value = Mock(stdout=terzo.encode())
        try:
            return st.trascrivi(self.pcm, self.vosk)
        except Pausa:
            return ""

    def test_si_richiede_due_letture_italiane(self):
        self.assertEqual(self.prova("C.", "sì", "Sì."), "Sì.")
        self.assertEqual(self.prova("S", "si", "si"), "Sì.")
        self.assertEqual(self.prova("C.", "sì", "Ci."), "C.")
        self.assertEqual(self.prova("C.", "ci", "sì"), "C.")
        self.assertEqual(self.prova("C.", "", "sì"), "C.")

    def test_okay_passa_se_vosk_non_ha_parole(self):
        self.assertEqual(self.prova("Okay.", "", "Ok."), "Okay.")
        self.assertEqual(self.prova("Okay.", "", "O che?"), "")
        self.assertEqual(self.prova("Okay.", "", "No."), "")
        self.assertEqual(self.prova("Okay.", "", "Okay?"), "")

    def test_dissenso_esplicito_non_si_supera(self):
        for diverso in ("m", "Ehm", "no", "ci", "luoghi", "o che", "non farlo"):
            self.assertEqual(self.prova("Okay.", diverso, "ok"), "")
        self.terzo.assert_not_called()

    def test_microfono_di_andrea_e_alfabeti(self):
        for primo,secondo,terzo,atteso in (
            ("Окей.", "ok", "Ok.", "Okay."), ("Окей.", "m", "ok", ""),
            ("С", "sì", "sì", "Sì."), ("Sí", "sì", "sì", "Sì."),
            ("Si", "sì", "", "Sì."), ("Chee", "c", "ci", "Ci."),
            ("Gee.", "c", "ci", "Ci."), ("S", "c", "ci", "Ci."),
            ("See", "c", "ci", "Ci."), ("See", "sì", "sì", "See"),
            ("C", "sì", "ci", "C"), ("C", "c", "Sì", "C"),
            ("Окей.", "ok", "no", ""), ("Chee", "sì", "sì", "Chee"),
        ):
            with self.subTest(primo=primo, secondo=secondo):
                self.assertEqual(self.prova(primo,secondo,terzo),atteso)

    def test_assenso_non_si_ricava_da_un_altro_comando(self):
        for t in ("Ci", "Sito", "C'è", "Ok ma non inviare", "Окей domani", "C. Milano", "Che"):
            self.assertEqual(self.prova(t, "sì", "sì"), t)
        self.terzo.assert_not_called()

    def test_pausa_digitale_del_microfono(self):
        interno = self.pcm + bytes(8000) + self.pcm
        self.pcm = bytes(6400) + interno + bytes(33920)
        self.assertEqual(self.prova("No", "no"), "No")
        self.assertEqual(self.pk.call_args.args[0], interno + bytes(960))

    def test_non_taglia_voce_debole_ne_pausa_interna(self):
        self.pcm = bytes(20) + self.pcm + bytes(33920) + self.pcm + b"\x01\0"
        self.assertEqual(self.prova("Fermati", ""), "Fermati")
        self.assertEqual(self.pk.call_args.args[0], self.pcm)

    def test_silenzio_ai_lati_non_cambia_la_regola(self):
        self.pcm = bytes(22400) + self.pcm + bytes(40000)
        self.assertEqual(self.prova("Okay.", "m", "ok"), "")
        self.assertEqual(self.prova("C.", "sì", "sì"), "Sì.")
        self.assertEqual(self.prova("Okay.", "", "Ok."), "Okay.")

    def test_domanda_lettera_negazione_e_frase_non_riscritte(self):
        for t in ("C?", "La lettera C.", "Ci vediamo", "S di Savona", "No", "Scrivi sì", "Sì ma non ora"):
            self.assertEqual(self.prova(t, "sì", "sì"), t)
        self.assertEqual(self.prova("Sì.", "si"), "Sì.")
        self.assertEqual(self.prova("Okay.", "ok"), "Okay.")
        self.terzo.assert_not_called()

    def test_verifica_in_memoria_solo_italiano(self):
        self.prova("C.", "sì", "sì")
        self.terzo.assert_called_once()
        cmd = self.terzo.call_args.args[0]
        self.assertEqual(cmd[cmd.index("-l")+1], "it")
        self.assertEqual(cmd[cmd.index("-f")+1], "-")
        self.assertNotIn("--prompt", cmd)
        with wave.open(io.BytesIO(self.terzo.call_args.kwargs["input"])) as audio:
            self.assertEqual((audio.getframerate(),audio.getnchannels(),audio.getsampwidth()), (16000,1,2))
            self.assertIn(self.pcm, audio.readframes(audio.getnframes()))

    def test_timeout_modello_assente_e_riserva_non_autorizzano(self):
        self.terzo.side_effect = subprocess.TimeoutExpired("whisper-cli", 4)
        self.assertEqual(self.prova("Okay.", ""), "")
        self.assertEqual(self.prova("C.", "sì"), "C.")
        self.terzo.reset_mock()
        with patch("pathlib.Path.is_file", return_value=False):
            self.assertEqual(self.prova("Okay.", ""), "")
        self.terzo.assert_not_called()
        self.pk.side_effect = ValueError("nessuna parola")
        self.assertEqual(self.prova("", "sì", "ci"), "")
        self.assertEqual(self.prova("", "no"), "no")

    def test_assenso_incerto_non_e_un_mugugno(self):
        for primo,secondo,doppia in (("Confermo.","con fermo",True),("Sì.","sì",False),
                                     ("Va bene.","va bene",False),("Ok","no",True),
                                     ("Esegui","esegui",False),("Procedi","procedi",False)):
            with self.subTest(primo=primo), self.assertRaises(Pausa) as r:
                st.assensi_voce.verifica(primo, self.pcm, lambda _:secondo, doppia=doppia)
            self.assertEqual(type(r.exception).__name__, "AssensoIncerto")

    def test_eseguibile_anche_senza_path_del_terminale(self):
        with patch("shutil.which", return_value=None), patch("os.access", return_value=True):
            self.assertEqual(self.prova("Okay.", "", "Ok."), "Okay.")
        self.assertIn(self.terzo.call_args.args[0][0], ("/usr/local/bin/whisper-cli","/opt/homebrew/bin/whisper-cli"))
