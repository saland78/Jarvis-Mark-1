"""Comandi fuori copione e insensibilità alle classificazioni spurie."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import archivio_note
import intenti_stt as stt
from comprensione import parole


class ParlatoSpontaneo(unittest.TestCase):
    def setUp(self):
        self.enterContext(
            patch.object(stt.lessico_stt, "termini", return_value=("Prova Verdi", "hotel", "ristorante"))
        )
        self.modello = self.enterContext(patch.object(stt, "classifica", return_value=("V", 0.99)))

    def test_argomento_prima_e_dopo_archivio(self):
        for frase in (
            "Mi cerchi Prova Ver di nel mio Vault?",
            "Senti, puoi cercare nel Second Brain Prova Verdi?",
            "Mi trovi Prova Verdi in Obsidian?",
            "Cerca Prova Verdi nel Vault",
        ):
            with self.subTest(frase=frase):
                r = stt.interpreta(frase)
                self.assertEqual(archivio_note.argomento(parole(r.testo)), "prova verdi")
        self.modello.assert_not_called()

    def test_non_perde_oggetto_e_filtro(self):
        for frase in (
            "Cerca i listini nel mio Second Brain di Prova Verdi",
            "Ritroviamo il contratto di Prova Verdi nel Vault?",
            "Leggi il preventivo nel Second Brain di Prova Verdi",
            "Apri la cartella di Prova Verdi nel Vault",
        ):
            with self.subTest(frase=frase):
                self.assertEqual(stt.interpreta(frase).testo, frase)

    def test_non_trasforma_comandi_brevi_in_saluti(self):
        self.modello.return_value = ("S", 0.99)
        for frase in (
            "Che tempo fa Jarvis?",
            "Piove Jarvis?",
            "Il secondo Jarvis",
            "Quanto era Jarvis?",
            "Il totale Jarvis",
            "Domani?",
            "Il più vecchio",
            "E a Roma?",
        ):
            self.assertEqual(stt.interpreta(frase).testo, frase)
        self.modello.assert_not_called()
        self.assertEqual(stt.interpreta("Chao Jarvis").classe, "S")

    def test_un_ordine_di_lettura_non_e_una_bozza(self):
        self.modello.return_value = ("B", 0.99)
        for frase in (
            "Rileggi una mail per un hotel",
            "Recuperami una mail per un ristorante",
            "Quando hai scritto una mail per un ristorante?",
            "Quanto costa una notte per un hotel?",
        ):
            self.assertEqual(stt.interpreta(frase).testo, frase)

    def test_menzione_di_un_settore_non_basta(self):
        self.modello.return_value = ("O", 0.98)
        t = "Una prenotazione per un ristorante"
        self.assertEqual(stt.interpreta(t).testo, t)

    def test_dettatura_integra(self):
        self.modello.return_value = ("G", 0.99)
        for frase in (
            "Aggiungi alla bozza controlli nel Vault!",
            "Nella bozza aggiungi il riferimento al Vault",
            "Ritorna alla bozza di ieri",
            "Torna alla bozza precedente",
        ):
            self.assertEqual(stt.interpreta(frase).testo, frase)

    def test_chiarimento_bozza_con_cortesia(self):
        self.modello.return_value = ("B", 0.2)
        with tempfile.TemporaryDirectory() as d:
            db = str(Path(d) / "db")

            def chiedi():
                _, (domanda, dati) = stt.instrada("Una cosa per un ristorante", dict(dettato=True), db)
                self.assertTrue(domanda.endswith("?"))
                return dati

            self.assertEqual(
                stt.instrada("Sì, per favore.", chiedi(), db), ("Prepara una mail per un ristorante", None)
            )
            self.assertNotEqual(
                stt.instrada("Sì, e inviala", chiedi(), db)[0], "Prepara una mail per un ristorante"
            )
            self.assertEqual(stt.instrada("Sì?", chiedi(), db)[0], "")
