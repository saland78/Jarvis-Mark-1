import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import resoconto
import saluto_jarvis as saluto
import server
import voce_scelta


class Saluti(unittest.TestCase):
    def setUp(self):
        self.db = str(Path(self.enterContext(tempfile.TemporaryDirectory())) / "archivio")
        self.enterContext(
            patch.multiple(server, PERSONALE=True, MARK_V=True, env={"JARVIS_MARK_III_CRONOLOGIA": self.db})
        )
        self.enterContext(patch("canale_whatsapp.invia", side_effect=AssertionError))
        self.enterContext(patch.object(server, "_ragiona", side_effect=AssertionError))

    def test_confini(self):
        for ora, minuti, atteso in (
            (0, 0, "Buonasera"),
            (4, 59, "Buonasera"),
            (5, 0, "Buongiorno"),
            (12, 59, "Buongiorno"),
            (13, 0, "Buon pomeriggio"),
            (17, 59, "Buon pomeriggio"),
            (18, 0, "Buonasera"),
            (23, 59, "Buonasera"),
        ):
            with self.subTest(ora=ora, minuti=minuti):
                momento = datetime(2026, 12, 15, ora, minuti, tzinfo=saluto.ROMA)
                self.assertEqual(saluto.formula(momento), atteso)
                self.assertEqual(saluto.formula(momento.astimezone(timezone.utc)), atteso)

    def test_ora_legale(self):
        self.assertEqual(saluto.formula(datetime(2026, 7, 10, 11, tzinfo=timezone.utc)), "Buon pomeriggio")
        self.assertEqual(saluto.formula(datetime(2026, 1, 10, 11, tzinfo=timezone.utc)), "Buongiorno")

    def test_entrambi_i_canali_e_bozze(self):
        for h, atteso in ((9, "Buongiorno"), (14, "Buon pomeriggio"), (22, "Buonasera")):
            with patch.object(saluto, "datetime") as orologio:
                orologio.now.return_value = datetime(2026, 12, 15, h, tzinfo=saluto.ROMA)
                for frase in ("ciao jarvis", "buongiorno", "buon pomeriggio Jarvis", "buonasera", "salve"):
                    wa = server.risposta_whatsapp(frase, dict(dettato=True))[0]
                    self.assertTrue(wa.startswith(atteso + ", Signore."), wa)
                    self.assertEqual(voce_scelta.filtra(wa), wa)
                    self.assertEqual(server.risposta_pannello(frase, {})[0], wa)
                self.assertTrue(server.risposta_pannello("prova la voce", {})[0].startswith(atteso))
                bozza = server.risposta_whatsapp("Prepara una mail per un hotel", {})[0]
                self.assertIn(atteso + ", sono Andrea", bozza)
                self.assertIn("Bene, grazie", server.risposta_whatsapp("Buon pomeriggio, come stai?", {})[0])

    def test_primo_avvio(self):
        for g, ora, atteso in ((1, 9, "Buongiorno"), (2, 14, "Buon pomeriggio"), (3, 19, "Buonasera")):
            data = datetime(2026, 12, g, ora, tzinfo=saluto.ROMA)

            def crea():
                return "Signore, ho controllato la posta.", {}

            self.assertTrue(resoconto.primo(self.db, crea, data)["reply"].startswith(atteso + ", Signore,"))
            self.assertEqual(resoconto.primo(self.db, crea, data), {})
