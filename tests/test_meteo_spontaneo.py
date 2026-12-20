"""Seguiti geografici e temporali con richieste spontanee, senza accesso alla rete."""

import tempfile
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

import dialogo_whatsapp as dialogo
import meteo_pannello
import server


class SeguitiMeteo(TestCase):
    def setUp(self):
        base = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.env = {
            "JARVIS_MARK_III_CRONOLOGIA": str(base / "db"),
            "JARVIS_VAULT_LETTURA": str(base),
            "JARVIS_CITTA_METEO": "Modena",
        }
        (base / "projects/clienti/Rosa-Bianchi").mkdir(parents=True)
        self.prima = dict(tipo="meteo", citta="Modena", giorno="domani")

    def test_frasi_libere(self):
        for frase, esito in (
            ("E se invece vado a Bologna?", "meteo domani a Bologna"),
            ("E se vado a Bologna?", "meteo domani a Bologna"),
            ("E a Milano invece?", "meteo domani a Milano"),
            ("E per la pioggia?", "meteo domani"),
            ("E per domani lì?", "meteo domani"),
            ("E a Milano oggi?", "meteo oggi a Milano"),
            ("A Milano domani come sarà?", "meteo domani a Milano"),
            ("E a Reggio Emilia, piove?", "meteo domani a Reggio Emilia"),
            ("E lì dopodomani?", "meteo dopodomani"),
            ("E invece, oggi a Roma?", "meteo oggi a Roma"),
            ("E se andassi a Reggio Emilia, dopodomani?", "meteo dopodomani a Reggio Emilia"),
            ("A San Lazzaro di Savena, invece?", "meteo domani a San Lazzaro di Savena"),
            ("And in Paris tomorrow?", "meteo domani a Paris"),
        ):
            with self.subTest(frase=frase):
                self.assertEqual(dialogo.riprendi(frase, self.prima), esito)

    def test_altro_argomento(self):
        for frase in (
            "E a che ora ho il prossimo appuntamento?",
            "A cosa serve il calendario?",
            "E a chi devo rispondere?",
            "In quale cartella sono i preventivi?",
            "E se vado a Milano ho impegni?",
            "E se vado a Bologna sabato?",
            "In che senso?",
            "A domani!",
            "A proposito di Roma",
            "A che punto siamo?",
        ):
            with self.subTest(frase=frase):
                self.assertEqual(dialogo.riprendi(frase, self.prima), frase)
        for t in (dict(tipo="agenda"), dict(tipo="documenti"), {}):
            self.assertEqual(dialogo.riprendi("E a Milano invece?", t), "E a Milano invece?")
        self.assertEqual(dialogo.riprendi("E domani?", {"tipo": "agenda"}), "ho appuntamenti domani")

    def test_no_geocodifica_di_cliente(self):
        for frase in ("E a Rosa Bianchi?", "E se vado a Rosa Bian chi?", "E a Bologna con Rosa Bianchi?"):
            with (
                self.subTest(frase=frase),
                patch.object(meteo_pannello, "_localita", side_effect=AssertionError),
            ):
                seguito = dialogo.riprendi(frase, self.prima, self.env)
                self.assertNotIn("Rosa", seguito)
                _, dati = meteo_pannello.rispondi(seguito, "Modena", "IT", {}, lambda *_: None)
                self.assertIsNone(dati)

    def test_due_canali_indipendenti(self):
        def locale(testo, citta, *_):
            import re

            m = re.fullmatch(r"meteo (oggi|domani|dopodomani)(?: a (.+))?", testo)
            if not m:
                return None
            luogo = m[2] or citta
            return f"{luogo} · {m[1]}", dict(localita=luogo, quando=m[1])

        self.enterContext(patch.multiple(server, env=self.env, PERSONALE=True, MARK_V=True))
        self.enterContext(patch.object(meteo_pannello, "rispondi", side_effect=locale))
        for nome in ("chiedi", "_ragiona", "_ricerca_locale"):
            self.enterContext(patch.object(server, nome, side_effect=AssertionError))
        self.enterContext(patch("canale_whatsapp.invia", side_effect=AssertionError))

        def mac(t):
            return server.risposta_pannello(t, {})[0]

        def whatsapp(t):
            return server.risposta_whatsapp(t, {})[0]

        self.assertEqual(mac("meteo domani"), "Modena · domani")
        self.assertEqual(whatsapp("meteo dopodomani"), "Modena · dopodomani")
        self.assertEqual(mac("E se vado a Bologna?"), "Bologna · domani")
        self.assertEqual(whatsapp("E a Milano invece?"), "Milano · dopodomani")
        self.assertEqual(mac("E per la pioggia?"), "Bologna · domani")
        self.assertEqual(whatsapp("E per domani lì?"), "Milano · domani")
