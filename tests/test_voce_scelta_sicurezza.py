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

    def test_fixture_rifiuta_testo_inglese_e_nomi_fittizi(self):
        for testo in (
            "Hello, this is a test.",
            "Il preventivo di TechWorks è di 740 euro.",
            "Il preventivo è di 600 euro. Non include ExampleCorp.",
        ):
            with self.subTest(testo=testo), self.assertRaises(voce.TestoNonPronunciabile):
                voce.prepara_testo(testo, integrale=True)

    def test_fixture_non_legge_indirizzi_o_collegamenti(self):
        risultato = voce.prepara_testo(
            "Il contatto è prova_privata@example.test. Apri https://example.test/privato123.",
            integrale=True,
        )
        self.assertNotIn("prova_privata", risultato)
        self.assertNotIn("example.test", risultato)
        self.assertNotIn("privato123", risultato)


if __name__ == "__main__":
    unittest.main()
