import unittest
from unittest.mock import patch

import voce_scelta as voce


class VoceSceltaSicurezza(unittest.TestCase):
    def test_filtro_mancante_non_interrompe_la_chat(self):
        with patch.object(voce, "_carica_filtro", side_effect=RuntimeError("filtro mancante")):
            self.assertEqual(voce.filtra("Hello, this is a test."), voce._AVVISO_RISERVA)
            self.assertEqual(voce.avviso(), voce._AVVISO_RISERVA)

    def test_filtro_mancante_non_legge_il_contenuto_non_verificato(self):
        with patch.object(voce, "_carica_filtro", side_effect=RuntimeError("filtro mancante")):
            with self.assertRaises(voce.TestoNonPronunciabile):
                voce.prepara_testo("Hello, this is a test.", integrale=True)
            self.assertEqual(voce.lettura_mac("Hello, this is a test."), voce._AVVISO_SCHERMO)


if __name__ == "__main__":
    unittest.main()
