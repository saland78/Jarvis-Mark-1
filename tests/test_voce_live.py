import unittest

from jarvis_vi import voce_live


class VoceLive(unittest.TestCase):
    def test_importi_visibili_non_vengono_convertiti(self):
        casi = (
            ("Totale · da 3.600 euro", "3.600 euro"),
            ("Totale: 2.024 euro", "2.024 euro"),
            ("Importo 451,50 euro", "451,50 euro"),
        )
        for testo, importo in casi:
            with self.subTest(testo=testo):
                visibili, _ = voce_live.presenta(testo, {})
                self.assertIn(importo, visibili)

    def test_voce_converte_importi_per_la_lettura(self):
        self.assertIn("451 euro e 50 centesimi", voce_live.parlato("Importo 451,50 euro"))

    def test_testo_visibile_conserva_numeri_e_decimali(self):
        visibili, _ = voce_live.presenta("Totale · da 3.600 euro e 451,50 euro", {})
        self.assertIn("3.600 euro", visibili)
        self.assertIn("451,50 euro", visibili)


if __name__ == "__main__":
    unittest.main()
