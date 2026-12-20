"""Registro degli strumenti: contratto di ogni voce e stato reale della sessione."""

import unittest
from unittest.mock import Mock

import registro_strumenti


class RegistroStrumenti(unittest.TestCase):
    def costruisci(self, **varianti):
        parametri = dict(env={}, mark_iv=None, mark_v=None, ollama=lambda modello=None: True)
        parametri.update(varianti)
        return registro_strumenti.costruisci(**parametri)

    def test_ogni_strumento_dichiara_il_contratto(self):
        for s in self.costruisci(mark_iv=Mock(), mark_v=Mock()):
            with self.subTest(s=s.nome):
                self.assertTrue(s.descrizione and s.esempi and s.rischio in {"basso", "medio", "alto"})
                self.assertIn(s.stato, registro_strumenti.STATI)
        promo = next(s for s in self.costruisci(mark_iv=Mock(), mark_v=Mock()) if s.nome == "promozione")
        self.assertEqual("alto", promo.rischio)
        self.assertIn("codice", promo.conferma)

    def test_risposta_distingue_gli_stati(self):
        testo, dati = registro_strumenti.risposta(self.costruisci(mark_iv=Mock(), mark_v=Mock()))
        self.assertIn("promozione", testo.casefold())
        self.assertIn("memoria episodica", testo.casefold())
        self.assertNotEqual("Posso conversare, dirle l'ora e prendere appunti.", testo)
        testo, dati = registro_strumenti.risposta(
            self.costruisci(env={"OLLAMA_MODEL": "qwen3:4b"}, ollama=lambda modello=None: False))
        self.assertIn("non configurat", testo)
        self.assertIn("non disponibil", testo)
        self.assertEqual({"operativo", "non configurato", "non disponibile"},
                         {v["stato"] for v in dati["strumenti"]} & {"operativo", "non configurato", "non disponibile"})

    def test_prompt_elenca_solo_cio_che_esiste(self):
        testo = registro_strumenti.per_prompt(self.costruisci(mark_iv=Mock(), mark_v=Mock()))
        self.assertIn("Non dire che non hai accesso", testo)
        self.assertIn("promozione", testo)
        self.assertNotIn("promozione", registro_strumenti.per_prompt(self.costruisci()).split("Non operativi")[0])


if __name__ == "__main__":
    unittest.main()
