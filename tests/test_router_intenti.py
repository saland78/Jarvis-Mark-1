"""Formulazioni naturali di Andrea → intento o frase canonica dei gestori esistenti."""

import unittest

import comprensione
import normalizzazione_voce as nv
import router_intenti


def canonico(frase, progetto=None, alias=("documenti", "jarvis", "second brain", "progetti", "fascicoli")):
    intento = router_intenti.classifica(comprensione.parole(nv.normalizza(frase).normalizzato), progetto, alias)
    return intento


class RouterIntenti(unittest.TestCase):
    def test_capacita_in_tutte_le_forme(self):
        for frase in ("Cosa puoi fare per me oggi?", "Quali sono le tue funzionalità?", "Quali strumenti hai?",
                      "Quali moduli sono attivi?", "A cosa hai accesso?", "Cosa puoi fare?"):
            with self.subTest(frase=frase):
                self.assertEqual("capacita", canonico(frase).nome)

    def test_cartelle_e_second_brain(self):
        attesi = {
            "Riesci a vedere i documenti?": ("esplora", "documenti"),
            "riesce a vedere dentro la cartella documenti": ("esplora", "documenti"),
            "Apri la cartella Documenti.": ("esplora", "documenti"),
            "Che cosa contiene la cartella Documenti?": ("esplora", "documenti"),
            "Mostrami i miei progetti.": ("esplora", "progetti"),
            "Puoi guardare nel mio Second Brain?": ("esplora", "second brain"),
            "puoi guardare del mio sé con brain": ("esplora", "second brain"),
            "vuoi guardare del mio secondo": ("esplora", "second brain"),
            "Hai accesso a Obsidian?": ("esplora", "second brain"),
            "Sei collegato al mio Second Brain?": ("esplora", "second brain"),
            "A quali cartelle hai accesso?": ("aree", None),
            "Mostrami le ultime note.": ("ultime_note", None),
            "apri la cartella scrivania": ("esplora", "scrivania"),
        }
        for frase, (nome, argomento) in attesi.items():
            with self.subTest(frase=frase):
                intento = canonico(frase)
                self.assertIsNotNone(intento)
                self.assertEqual((nome, argomento), (intento.nome, intento.argomento))

    def test_nomi_di_clienti_restano_ai_fascicoli(self):
        for frase in ("Apri la cartella Monica Verdi", "Cerca il fascicolo di Carta blu", "a che punto eravamo"):
            with self.subTest(frase=frase):
                self.assertIsNone(canonico(frase, None))

    def test_mark_iv_e_v_con_frasi_naturali(self):
        attesi = {
            "Prepara alla promozione di Carta blu.": "prepara la promozione di carta blu",
            "Mostrami l'anteprima della promozione.": "mostrami l anteprima della promozione di carta blu",
            "Mostrami il risultato di Carta blu.": "mostra il risultato di carta blu",
            "A che punto sei con il report?": "stato prova carta blu",
            "Analizza il diff di cartablu": "analizza il diff di carta blu",
            "cosa ricordi di carta blu": "cerca nella memoria episodica carta blu",
            "cerca in memoria la promozione": "cerca nella memoria episodica la promozione",
            "Quali decisioni abbiamo preso?": "mostrami le decisioni",
            "che cosa abbiamo deciso": "mostrami le decisioni",
        }
        for frase, comando in attesi.items():
            with self.subTest(frase=frase):
                intento = canonico(frase)
                self.assertEqual(("canonico", comando), (intento.nome, intento.comando))

    def test_continuita_sul_progetto_attivo(self):
        attesi = {
            "Correggilo nella sandbox.": "esegui il report di prova di carta blu",
            "A che punto sei?": "stato prova carta blu",
            "Mostrami le modifiche.": "analizza il diff di carta blu",
            "Preparane la promozione.": "prepara la promozione di carta blu",
        }
        for frase, comando in attesi.items():
            with self.subTest(frase=frase):
                self.assertEqual(comando, canonico(frase, "Carta blu").comando)
                senza = canonico(frase, None)
                self.assertEqual("chiarimento", senza.nome)
        self.assertEqual("chiarimento", canonico("Correggilo nella sandbox", "Monica Verdi").nome)

    def test_conferma_generica_e_diagnostica(self):
        self.assertEqual("conferma_generica", canonico("sì").nome)
        self.assertEqual("diagnostica", canonico("Jarvis, mostrami la diagnostica dell'ultimo comando.").nome)


if __name__ == "__main__":
    unittest.main()
