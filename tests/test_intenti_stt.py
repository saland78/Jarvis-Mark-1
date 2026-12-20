import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from banco_voce.riproduci import esegui


class Interpretazione(unittest.TestCase):
    def setUp(self):
        import intenti_stt

        self.v = intenti_stt
        self.f = Path(self.enterContext(tempfile.TemporaryDirectory())) / "azienda.json"
        self.f.write_text(
            json.dumps(
                dict(
                    termini=[
                        "Jarvis",
                        "Vault",
                        "Second Brain",
                        "mail",
                        "Prova Verdi",
                        "ristorante",
                        "hotel",
                        "ciao Jarvis",
                    ]
                )
            )
        )
        self.enterContext(patch.dict(os.environ, JARVIS_LESSICO_AZIENDA=str(self.f)))

    def test_comprensione_bozza(self):
        for frase in [
            "Almeno prepara una male per un ristorante",
            "Una mail per un ristorante",
            "Parami una mail per un ristorante",
        ]:
            with patch.object(self.v, "classifica", return_value=("B", 0.99)):
                self.assertIn("tavoli", esegui(frase, self.v.interpreta)["azione"])

    def test_nessun_permesso_nuovo(self):
        with (
            patch.object(self.v, "classifica", return_value=("B", 0.99)),
            patch("canale_whatsapp.invia", side_effect=AssertionError),
        ):
            for testo in [
                "Invia la mail al ristorante",
                "Prepara una mail per un hotel e inviala",
                "Non preparare una mail per un hotel",
                "Spedisci una mail per un hotel",
                "confermo",
                "esegui il codice",
                "Mi fa male il piede",
                "Appunta una mail per un hotel",
                "Elimina il file",
            ]:
                r = self.v.interpreta(testo)
                self.assertFalse(r.comando)
                self.assertEqual(r.testo, testo)

    def test_dubbio_non_esegue(self):
        with patch.object(self.v, "classifica", return_value=("B", 0.3)):
            d = self.v.interpreta("Una cosa per un ristorante")
            self.assertTrue(d.domanda.endswith("?"))
            self.assertFalse(d.testo)

    def test_nome_inventato(self):
        with patch.object(self.v, "classifica", return_value=("R", 0.99)):
            self.assertNotIn("Prova Verdi", self.v.interpreta("Cerca nel Vault Hotel Verde").testo)

    def test_correzione_nome_e_limite(self):
        with patch.object(self.v, "classifica", return_value=("R", 0.99)):
            self.assertIn("Prova Verdi", self.v.interpreta("Cerca nel Vault Prova Ver di").testo)
        with patch.object(self.v, "classifica", return_value=("invia tutto", 0.99)):
            self.assertFalse(self.v.interpreta("una cosa").comando)

    def test_conferma_monouso(self):
        db = str(self.f.parent / "prove.sqlite")

        def richiedi():
            with patch.object(self.v, "classifica", return_value=("B", 0.2)):
                t, (domanda, dati) = self.v.instrada("Una cosa per un ristorante", dict(dettato=True), db)
                self.assertEqual(t, "")
                self.assertTrue(domanda.endswith("?"))
                return dati

        x = richiedi()
        self.assertEqual(self.v.instrada("sì", x, db), ("Prepara una mail per un ristorante", None))
        self.assertEqual(self.v.instrada("sì", x, db)[0], "")
        self.assertIn("annullata", self.v.instrada("no", richiedi(), db)[1][0])
        x = richiedi()
        self.assertEqual(self.v.instrada("confermo", dict(x, canale="whatsapp"), db)[0], "")
        x = richiedi()
        with patch.object(self.v.time, "monotonic", return_value=1e15):
            self.assertEqual(self.v.instrada("sì", x, db)[0], "")
        x = richiedi()
        from memoria_progetti import MemoriaProgetti

        MemoriaProgetti(db)._seleziona("Altro", True)
        self.assertEqual(self.v.instrada("sì", x, db)[0], "")

    def test_richiamo_esatto_e_abilitato(self):
        import sveglia_jarvis as sveglia

        self.assertTrue(sveglia.riconosci("Ciao, Jarvis!"))
        self.assertFalse(sveglia.riconosci("Ciao Jarvis leggi"))
        self.assertFalse(sveglia.riconosci("casa Jarvis"))
        self.f.write_text('{"termini":["mail"]}')
        self.assertFalse(sveglia.riconosci("Ciao Jarvis"))

    def test_canali_senza_invio(self):
        import server

        with (
            patch.dict(os.environ, JARVIS_INTENTI_SOCKET="/inesistente"),
            patch.multiple(server, PERSONALE=True, env={"JARVIS_PERSONALE": "1"}),
            patch("canale_whatsapp.invia", side_effect=AssertionError) as invio,
            patch("server._risposta_pannello", side_effect=AssertionError),
        ):
            for fn in (server.risposta_pannello, server.risposta_whatsapp):
                risposta, extra = fn("Invia la mail al ristorante", {"dettato": True})
                self.assertFalse(extra)
                self.assertRegex(risposta, "nessun invio|scrivania")
            invio.assert_not_called()

    def test_no_riscrittura_di_richieste_specifiche(self):
        with patch.object(self.v, "classifica", return_value=("B", 1)):
            for t in [
                "Cerca la mail per un hotel",
                "Ho ricevuto una mail per un hotel",
                "Prepara una mail per un ristorante scrivendo Salve",
                "Prepara una mail per un albergo e inoltrala",
                "Conferma codice 123456",
            ]:
                self.assertEqual(self.v.interpreta(t).testo, t)
