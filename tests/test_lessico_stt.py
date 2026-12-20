import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


class Lessico(unittest.TestCase):
    def setUp(self):
        self.f = Path(self.enterContext(tempfile.TemporaryDirectory())) / "voci.json"
        self.f.write_text(
            json.dumps(dict(termini=["Jarvis", "Vault", "Second Brain", "mail", "Prova Verdi"]))
        )
        self.enterContext(patch.dict(os.environ, JARVIS_LESSICO_AZIENDA=str(self.f)))

    def test_suggerimenti(self):
        import lessico_stt as l

        self.assertIn("▁J ar vis", l.suggerimenti(l.termini(), frozenset(["▁J", "ar", "vis"])))
        self.assertNotIn("▁X", l.suggerimenti(("X",), frozenset(["y"])))

    def test_testo_protetto(self):
        import normalizzazione_voce as n

        self.assertIn("Prova Verdi", n.normalizza("cerca nel vault prova verdi", voce=True).normalizzato)
        for t in [
            "Appunta prova verdi",
            "mi fa male il piede",
            "la casa è nuova",
            "Crea il file prova.txt con testo prova verdi",
            "«prova verdi»",
        ]:
            self.assertEqual(t, n.normalizza(t, voce=True).normalizzato)

    def test_lessico_non_e_un_comando(self):
        import lessico_stt as l

        self.f.write_text(json.dumps(dict(termini=["Vault", "invia /file", "a\nb", "chiave:segreta"])))
        self.assertEqual(l.termini(), ("Vault",))
