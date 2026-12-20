"""Dettatura italiana: correzioni ricorrenti, testo originale conservato, parti protette."""

import os
import tempfile
import unittest

import normalizzazione_voce as nv


class NormalizzazioneVoce(unittest.TestCase):
    def test_sigle_tecniche_solo_in_contesto(self):
        for frase, sigla in (
            ("Preventivo se io per autom.", "SEO"),
            ("Progetto esse e o per Sole", "SEO"),
            ("Preventivo s e o da 800 euro al mese", "SEO"),
            ("Servizio ci erre emme per Sole", "CRM"),
            ("Integrazione a pi i per Sole", "API"),
            ("Progetto gi e o per Sole", "GEO"),
        ):
            with self.subTest(frase=frase):
                risultato = nv.normalizza(frase, voce=True)
                self.assertEqual(frase, risultato.originale)
                self.assertIn(sigla, risultato.normalizzato)
                self.assertEqual(frase, nv.normalizza(frase).normalizzato)

    def test_se_io_e_una_frase(self):
        for t in ("Se io fossi lì", "Il preventivo se io fossi un cliente",
                  "Preventivo se io per esempio decidessi di cambiare",
                  "Preventivo se io per favore", "Preventivo se io per ora non accetto",
                  "Preventivo se io per lavoro viaggio",
                  "In una nota scrivi preventivo se io per Sole",
                  "Invia il preventivo se io per Sole", "Appunta preventivo se io",
                  "Preventivo «se io» per Sole", "Crea una nota con testo preventivo se io",
                  "Come va se io uso il CRM?", "Preventivo se io pago 600 euro"):
            with self.subTest(t=t):
                self.assertEqual(t, nv.normalizza(t, voce=True).normalizzato)

    def test_errori_ricorrenti_della_dettatura(self):
        casi = {
            "prepara alla promozione di carta blu": "prepara la promozione di Carta blu",
            "puoi guardare del mio sé con brain": "puoi guardare nel mio Second Brain",
            "cerca nel mio se con brain": "cerca nel mio Second Brain",
            "apri il mio sei con brain": "apri il mio Second Brain",
            "cerca nel second brein": "cerca nel Second Brain",
            "apri il mio secondo cervello": "apri il mio Second Brain",
            "analizza carta blue": "analizza Carta blu",
            "analizza cartablu": "analizza Carta blu",
            "fammi il git dif": "fammi il git diff",
            "apri obsidiana": "apri Obsidian",
            # Trascrizioni reali di Vosk dal collaudo vocale del 15 dicembre 2026
            "vuoi guardare del mio secondo": "vuoi guardare nel mio Second Brain",
            "alla ricordi di carta blu": "cosa ricordi di Carta blu",
        }
        for detto, atteso in casi.items():
            with self.subTest(detto=detto):
                self.assertEqual(atteso, nv.normalizza(detto).normalizzato)

    def test_conserva_originale_e_correzioni(self):
        testo = nv.normalizza("guarda del mio sé con brain")
        self.assertEqual("guarda del mio sé con brain", testo.originale)
        self.assertIn("second brain", testo.correzioni)

    def test_non_altera_codici_percorsi_e_testo_dettato(self):
        intatti = (
            "conferma codice 123 456",
            "apri il file /tmp/cartablu/note-carta-blue.md",
            "appunta: domani provo il sé con brain di carta blue",
            "registra la decisione: usare cartablu come nome",
            "leggi «carta blue» alla lettera",
        )
        for frase in intatti:
            with self.subTest(frase=frase):
                self.assertNotIn("Carta blu", nv.normalizza(frase).normalizzato.replace("carta blu", ""))
        self.assertEqual("conferma codice 123 456", nv.normalizza("conferma codice 123 456").normalizzato)
        self.assertIn("/tmp/cartablu/note-carta-blue.md", nv.normalizza(intatti[1]).normalizzato)

    def test_dizionario_estendibile(self):
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
            f.write('{"\\\\bgiarvis\\\\b": "Jarvis", "[": "rotta"}')
        self.addCleanup(os.unlink, f.name)
        self.assertEqual("ciao Jarvis", nv.normalizza("ciao giarvis", dizionario=f.name).normalizzato)


if __name__ == "__main__":
    unittest.main()
