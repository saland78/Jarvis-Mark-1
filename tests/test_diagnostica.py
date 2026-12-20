"""Diagnostica del routing: campi, riservatezza, file solo se attivo."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import diagnostica
import normalizzazione_voce as nv


class Diagnostica(unittest.TestCase):
    def test_traccia_senza_codici_ne_testo_privato(self):
        diagnostica.inizia(nv.normalizza("conferma codice 123456"))
        diagnostica.segna(intento="canonico", strumento="promozione")
        diagnostica.chiudi("ok")
        ultima = diagnostica.ultima()
        self.assertEqual("promozione", ultima["strumento"])
        self.assertNotIn("123456", str(ultima))
        self.assertNotIn("originale", ultima)
        for campo in ("ora", "normalizzato", "intento", "esito", "tempi_ms"):
            self.assertIn(campo, ultima)

    def test_registro_su_file_solo_se_attivo(self):
        with tempfile.TemporaryDirectory() as cartella:
            file = Path(cartella) / "diag.jsonl"
            with patch.dict(os.environ, {}, clear=False):
                diagnostica.configura({"JARVIS_DIAGNOSTICA": "1", "JARVIS_DIAGNOSTICA_FILE": str(file)})
                self.addCleanup(diagnostica.configura, {})
                diagnostica.inizia(nv.normalizza("cosa puoi fare"))
                diagnostica.chiudi("ok")
            self.assertEqual(1, len(file.read_text().splitlines()))
            self.assertEqual(0o600, file.stat().st_mode & 0o777)


if __name__ == "__main__":
    unittest.main()
