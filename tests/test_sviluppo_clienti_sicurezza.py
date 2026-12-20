import unittest
from unittest.mock import Mock, patch

import sviluppo_clienti as sviluppo


class SviluppoClientiSicurezza(unittest.TestCase):
    def test_record_senza_segnale_non_interrompe_la_ricerca(self):
        incarico = sviluppo.Incarico("pmi", "modena", 1, False, False, True)
        with (
            patch.object(sviluppo.aziende_locali, "cerca", return_value=[{"nome": "Record incomplete"}]),
            patch.object(sviluppo, "_siti", return_value=[]) as siti,
            patch.object(sviluppo.commerciale, "fonti_preventive", return_value=(set(), {})),
        ):
            risposta, _, _ = sviluppo.esegui(incarico, {}, False, "", Mock())
        siti.assert_called_once()
        self.assertIn("Nessun invio", risposta)

    def test_seleziona_ignora_record_non_validi(self):
        incarico = sviluppo.interpreta("Cercami hotel a Toscana")
        siti = [None, {"nome": "Senza campi"}, {"nome": "Hotel", "fonte": "https://hotel.example", "evidenza": ""}]
        scelti, esclusi = sviluppo.seleziona(incarico, siti, set(), {})
        self.assertEqual(scelti, [])
        self.assertEqual(esclusi, 0)


if __name__ == "__main__":
    unittest.main()
