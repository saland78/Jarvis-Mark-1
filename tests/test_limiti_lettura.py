"""Leggere note lunghe senza allargare il limite della scrittura."""
import tempfile
import unittest
from pathlib import Path


class LimitiLetturaScrittura(unittest.TestCase):
    def test_sopra_i_32_kb_si_legge_ma_non_si_modifica(self):
        import os
        import azioni_file
        with tempfile.TemporaryDirectory() as cartella:
            (Path(cartella) / "nota.md").write_text("x" * 40000)
            fd = os.open(cartella, os.O_RDONLY)
            try:
                with self.assertRaises(azioni_file.AzioneFile):
                    azioni_file._leggi(fd, "nota.md")
                dati, _ = azioni_file._leggi(fd, "nota.md", azioni_file._LIMITE_LETTURA)
                self.assertEqual(40000, len(dati))
            finally:
                os.close(fd)



if __name__ == "__main__":
    unittest.main()
